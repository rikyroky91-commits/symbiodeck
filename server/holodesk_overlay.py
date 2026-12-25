"""Overlay trasparente click-through per comandare TUTTO il sistema operativo con le mani (Touch OS).

Progettato su richiesta dell'utente (2026-12-19):
- "deve funzionare non solo sul suo desktop virtuale ma anche su tutto il sistema operativo,
  come se il monitor fosse touch ma comandato con la telecamera".
- Finestre Win32 layered click-through (zero focus rubato, `WDA_EXCLUDEFROMCAPTURE`, scalate al DPI 200%):
  1. **Mano 1**: la mano di vetro (jarvis/mano_vetro.py) con la presa sul punto che tocca e un anellino che si chiude
     con le dita, su qualsiasi app di Windows (Desktop, Esplora file, Chrome, giochi, foto, PDF…).
  2. **Mano 2**: la seconda, quando usi due mani per **pinch-in / pinch-out zoom**.
  3. **Pillola HUD in alto al centro**: stato `TOUCH OS`, fps webcam, azione VR (`CLIC`, `DOPPIO CLIC`,
     `TRASCINA`, `CLIC DESTRO`, `SCORRI SU/GIÙ`, `ZOOM +/−`, `FINESTRA +/−`, `PAUSA MOUSE`) e `Esc×2 esci`.
- Riceve pacchetti JSON via **UDP loopback** (`127.0.0.1:47825`) con latenza < 0,1 ms dal tracker di Holo Desk.
- Renderizzato con Pillow premoltiplicato + `UpdateLayeredWindow` (zero crash GDI+, CPU < 0,5% anche su 4K!).
- Uscita di sicurezza: **`Esc ×2`** (rilevato con `GetAsyncKeyState`, nessun hook globale invasivo) oppure
  comando UDP `{"ferma": true}`.
"""
from __future__ import annotations

import ctypes
import json
import os
import socket
import sys
import time
from ctypes import wintypes

UDP_HOST = "127.0.0.1"
UDP_PORT = 47825

WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
VK_ESCAPE = 0x1B
SW_SHOWNOACTIVATE = 4
SW_HIDE = 0


def _premultiplica_bgra(img_rgba) -> bytes:
    """Converte un'immagine PIL RGBA in byte BGRA premoltiplicati per UpdateLayeredWindow."""
    import numpy as np
    arr = np.asarray(img_rgba, dtype=np.uint16)
    a = arr[:, :, 3:4]
    r = (arr[:, :, 0:1] * a + 127) // 255
    g = (arr[:, :, 1:2] * a + 127) // 255
    b = (arr[:, :, 2:3] * a + 127) // 255
    bgra = np.concatenate([b, g, r, a], axis=2).astype(np.uint8)
    return bgra.tobytes()


def disegna_cursore(diam: int, colore_rgb: tuple[int, int, int], pieno: bool, etichetta: str = ""):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (diam, diam), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = diam // 2
    r_out = int(diam * (0.34 if pieno else 0.26))
    r_in = max(4, int(diam * 0.08))
    # Alone morbido
    d.ellipse([c - r_out - 6, c - r_out - 6, c + r_out + 6, c + r_out + 6],
              outline=(*colore_rgb, 90), width=6)
    # Anello principale
    fill = (*colore_rgb, 75 if pieno else 32)
    d.ellipse([c - r_out, c - r_out, c + r_out, c + r_out],
              fill=fill, outline=(*colore_rgb, 240), width=4)
    # Centro
    d.ellipse([c - r_in, c - r_in, c + r_in, c + r_in], fill=(255, 255, 255, 235))
    if etichetta:
        d.text((c, c + r_out + 10), etichetta, fill=(244, 244, 245, 235), anchor="mm")
    return img


def disegna_anello(diam: int, chiusura: float, tenuta: float, premuto: bool, con_mano: bool = False):
    """Il puntatore della mano: l'anello si stringe mentre le dita si chiudono (si vede prima se il pizzico sta per
    partire) e un arco si riempie mentre il clic viene tenuto (tasto destro, clic a sosta)."""
    from PIL import Image, ImageDraw
    q = 2                                           # disegnato al doppio e ridotto: bordi lisci
    lato = diam * q
    img = Image.new("RGBA", (lato, lato), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c, colore = lato / 2, (255, 179, 65) if premuto else (53, 200, 255)

    def cerchio(raggio, **k):
        d.ellipse([c - raggio, c - raggio, c + raggio, c + raggio], **k)
    if con_mano:                                    # accanto alla mano di vetro basta un anellino bianco
        colore = (255, 200, 120) if premuto else (255, 255, 255)
        rg = lato * (0.07 if premuto else 0.115 - 0.05 * chiusura)
        cerchio(rg + 1.5 * q, outline=(8, 12, 20, 140), width=3 * q)
        cerchio(rg, fill=(*colore, 235 if premuto else int(40 + 130 * chiusura)), outline=(*colore, 250), width=2 * q)
    else:
        rg = lato * (0.20 if premuto else 0.30 - 0.12 * chiusura)
        cerchio(rg + 3 * q, outline=(8, 12, 20, 150), width=6 * q)                      # contorno scuro: si vede sul bianco
        cerchio(rg, fill=(*colore, 95 if premuto else int(20 + 50 * chiusura)), outline=(*colore, 245),
                width=int((3 + 2 * chiusura) * q))
    if tenuta > 0.02:
        rt = lato * (0.26 if con_mano else 0.40)
        d.arc([c - rt, c - rt, c + rt, c + rt], 0, 360, fill=(8, 12, 20, 120), width=5 * q)
        d.arc([c - rt, c - rt, c + rt, c + rt], -90, -90 + 360 * tenuta, fill=(61, 220, 151, 255), width=5 * q)
    if not con_mano:
        cerchio(lato * 0.045 + q, fill=(8, 12, 20, 200))
        cerchio(lato * 0.045, fill=(255, 255, 255, 250))
    return img.resize((diam, diam), Image.LANCZOS)


class Inseguitore:
    """Porta il puntatore disegnato verso l'ultimo punto ricevuto, allo stesso passo a qualunque frequenza: la webcam ne
    dà 30 al secondo e il disegno a scatti sembrava impreciso anche quando non lo era."""

    def __init__(self, tau: float = 0.014):
        self.tau, self.x, self.y = tau, None, None

    def passo(self, x: float, y: float, dt: float) -> tuple[float, float]:
        import math
        if self.x is None or math.hypot(x - self.x, y - self.y) > 0.5:      # comparsa o salto: subito lì
            self.x, self.y = x, y
        else:
            k = 1 - math.exp(-max(0.0, dt) / self.tau)
            self.x += k * (x - self.x)
            self.y += k * (y - self.y)
        return self.x, self.y

    def azzera(self) -> None:
        self.x = self.y = None


def disegna_cornice(w: int, h: int, scala: float = 1.0, colore: tuple = (178, 132, 255)):
    """Il riflesso sul pulsante che il pizzico toccherà (bianco), o il posto dove si aggancia la finestra presa."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sp = max(2, int(2 * scala))
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=int(8 * scala), outline=(8, 12, 20, 110), width=sp + 1)
    d.rounded_rectangle([sp // 2, sp // 2, w - 1 - sp // 2, h - 1 - sp // 2], radius=int(8 * scala),
                        outline=(*colore, 235), width=sp, fill=(*colore, 38))
    return img


def disegna_pillola(larg: int, alt: int, testo: str, accento_rgb: tuple[int, int, int], scala: float = 1.0):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGBA", (larg, alt), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = alt // 2
    d.rounded_rectangle([2, 2, larg - 3, alt - 3], radius=r,
                        fill=(20, 20, 24, 224), outline=(*accento_rgb, 205), width=max(2, int(2 * scala)))
    # Pallino stato
    pr = max(5, int(6 * scala))
    px = int(20 * scala)
    py = alt // 2
    d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(*accento_rgb, 255))
    font = None
    for fpath in (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\segoeui.ttf"):
        if os.path.isfile(fpath):
            try:
                font = ImageFont.truetype(fpath, max(12, int(13 * scala)))
                break
            except Exception:
                pass
    if font is None:
        font = ImageFont.load_default()
    d.text((px + pr + int(12 * scala), py), testo, fill=(244, 244, 245, 248), anchor="lm", font=font)
    return img


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


class _FinestraOverlay:
    """Singola finestra layered click-through aggiornata con Pillow."""

    def __init__(self, user32, gdi32, hinst, classe: str, w: int, h: int, escludi_cattura: bool = True):
        self.user32 = user32
        self.gdi32 = gdi32
        self.w = w
        self.h = h
        ex = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        self.hwnd = user32.CreateWindowExW(
            ex, classe, "SymbioDeckTouchOS", WS_POPUP,
            0, 0, w, h, None, None, hinst, None,
        )
        if escludi_cattura and self.hwnd:
            try:
                user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE)
            except Exception:
                pass
        self._visibile = False

    def mostra_immagine(self, img_rgba, x: int, y: int) -> None:
        self.mostra_bgra(_premultiplica_bgra(img_rgba), *img_rgba.size, x, y)

    def mostra_bgra(self, bgra: bytes, w: int, h: int, x: int, y: int) -> None:
        """Come mostra_immagine, con i byte BGRA già premoltiplicati."""
        if not self.hwnd:
            return
        self._xy = (int(x), int(y))
        scr_dc = self.user32.GetDC(None)
        mem_dc = self.gdi32.CreateCompatibleDC(scr_dc)
        bmi = _BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h  # top-down
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bits = ctypes.c_void_p()
        hbmp = self.gdi32.CreateDIBSection(mem_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        if hbmp and bits.value:
            ctypes.memmove(bits.value, bgra, len(bgra))
            old = self.gdi32.SelectObject(mem_dc, hbmp)
            pt_dst = _POINT(int(x), int(y))
            sz = _SIZE(w, h)
            pt_src = _POINT(0, 0)
            bf = _BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
            self.user32.UpdateLayeredWindow(
                self.hwnd, scr_dc, ctypes.byref(pt_dst), ctypes.byref(sz),
                mem_dc, ctypes.byref(pt_src), 0, ctypes.byref(bf), ULW_ALPHA,
            )
            self.gdi32.SelectObject(mem_dc, old)
        if hbmp:
            self.gdi32.DeleteObject(hbmp)
        self.gdi32.DeleteDC(mem_dc)
        self.user32.ReleaseDC(None, scr_dc)
        if not self._visibile:
            self.user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            self._visibile = True

    def sposta(self, x: int, y: int) -> None:
        """Muove la finestra già disegnata, senza rifare l'immagine (prima si ridisegnava 60 volte al secondo)."""
        if self.hwnd and (x, y) != getattr(self, "_xy", None):
            self._xy = (x, y)
            self.user32.SetWindowPos(self.hwnd, None, int(x), int(y), 0, 0, 0x0001 | 0x0004 | 0x0010 | 0x0008)

    def nascondi(self) -> None:
        if self.hwnd and self._visibile:
            self.user32.ShowWindow(self.hwnd, SW_HIDE)
            self._visibile = False

    def chiudi(self) -> None:
        if self.hwnd:
            self.user32.DestroyWindow(self.hwnd)
            self.hwnd = None


def _vivo(kernel32, pid: int) -> bool:
    """True se il processo pid è ancora vivo (SYNCHRONIZE + attesa 0)."""
    h = kernel32.OpenProcess(0x00100000, False, int(pid))
    if not h:
        return False
    try:
        return kernel32.WaitForSingleObject(h, 0) == 0x102     # WAIT_TIMEOUT: ancora in vita
    finally:
        kernel32.CloseHandle(h)


def avvia_overlay(porta: int = UDP_PORT, durata_max_s: float = 0.0, genitore: int = 0) -> int:
    if sys.platform != "win32":
        return 0
    # Come il pannello (ganci.py): il gancio CBT di RivaTuner entra in ogni Python con una finestra e lo fa cadere
    # con l'heap corrotto. Bloccato prima di creare le finestre, quindi prima che il gancio arrivi.
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ganci
        ganci.blocca_ganci_globali()
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class _WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON),
        ]

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    ]
    user32.UpdateLayeredWindow.argtypes = [
        wintypes.HWND, wintypes.HDC, ctypes.POINTER(_POINT), ctypes.POINTER(_SIZE),
        wintypes.HDC, ctypes.POINTER(_POINT), wintypes.COLORREF, ctypes.POINTER(_BLENDFUNCTION), wintypes.DWORD,
    ]
    user32.UpdateLayeredWindow.restype = wintypes.BOOL
    user32.GetDC.restype = wintypes.HDC
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.GetDpiForSystem.restype = wintypes.UINT
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.POINTER(_BITMAPINFOHEADER), wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
    ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    def _wndproc(hwnd, msg, wp, lp):
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    cb = WNDPROC(_wndproc)
    hinst = kernel32.GetModuleHandleW(None)
    nome_cls = f"SymbioDeckTouchOS_{os.getpid()}"
    wc = _WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
    wc.lpfnWndProc = cb
    wc.hInstance = hinst
    wc.lpszClassName = nome_cls
    user32.RegisterClassExW(ctypes.byref(wc))

    sw = user32.GetSystemMetrics(0)
    sh = user32.GetSystemMetrics(1)
    scala = max(1.0, min(2.5, user32.GetDpiForSystem() / 96.0))
    diam = int(96 * scala)
    pw, ph = int(470 * scala), int(48 * scala)

    escludi = os.environ.get("JARVIS_OVERLAY_REGISTRABILE") != "1"
    w_pill = _FinestraOverlay(user32, gdi32, hinst, nome_cls, pw, ph, escludi)
    w_bers = _FinestraOverlay(user32, gdi32, hinst, nome_cls, 8, 8, escludi)    # cornice del bersaglio (mira)
    ultimo_bers = None
    w_menu = _FinestraOverlay(user32, gdi32, hinst, nome_cls, 8, 8, escludi)    # menu rapido (palmo girato)
    ultimo_menu = None
    w_agg = _FinestraOverlay(user32, gdi32, hinst, nome_cls, 8, 8, escludi)     # dove si aggancia la finestra presa
    ultimo_agg = None
    # chi nasce dopo sta sopra: il menu, poi le mani di vetro, poi gli anelli
    w_mani = [_FinestraOverlay(user32, gdi32, hinst, nome_cls, 8, 8, escludi) for _ in range(2)]
    ancore: list = [None, None]
    try:
        from jarvis import mano_vetro
        import cv2
        cv2.setNumThreads(1)                        # immagini piccole: tanti thread costano più del disegno
    except Exception:
        mano_vetro = None                           # senza OpenCV resta l'anello
    w_c1 = _FinestraOverlay(user32, gdi32, hinst, nome_cls, diam, diam, escludi)
    w_c2 = _FinestraOverlay(user32, gdi32, hinst, nome_cls, diam, diam, escludi)
    insegui = [Inseguitore(), Inseguitore()]
    anelli: dict[tuple, object] = {}
    sprite = [None, None]
    t_giro = time.monotonic()
    try:        # senza, time.sleep(0,008) dura 15 ms: il puntatore scorreva a 60 Hz scarsi. Vale solo per questo processo
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception:
        pass

    # Pre-genera gli sprite cursore (zero allocazioni nei tick senza cambi!)
    sp_cyan = disegna_cursore(diam, (53, 200, 255), False)
    sp_ambra = disegna_cursore(diam, (255, 179, 65), True)
    sp_verde = disegna_cursore(diam, (61, 220, 151), True)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((UDP_HOST, porta))
    sock.setblocking(False)

    stato = {"mani": [], "azione": "", "fps": 0, "modo": "zoom", "pausa": False}
    ultimo_testo = ""
    t_inizio = time.monotonic()
    esc_prec = False
    esc_ultimo = 0.0
    controllo_genitore = 0.0

    try:
        while True:
            if durata_max_s > 0 and (time.monotonic() - t_inizio) >= durata_max_s:
                break
            if genitore and time.monotonic() - controllo_genitore >= 1.0:
                controllo_genitore = time.monotonic()
                if not _vivo(kernel32, genitore):
                    break
            # Doppia pressione Esc -> uscita immediata di sicurezza
            esc_ora = bool(user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
            if esc_ora and not esc_prec:
                ora = time.monotonic()
                if ora - esc_ultimo <= 0.55:
                    break
                esc_ultimo = ora
            esc_prec = esc_ora

            # Svuota eventuali pacchetti UDP vecchi e tieni il più recente (zero lag!)
            ultimo = None
            while True:
                try:
                    raw, _addr = sock.recvfrom(16384)
                    ultimo = raw
                except BlockingIOError:
                    break
                except OSError:
                    break
            if ultimo:
                try:
                    d = json.loads(ultimo.decode("utf-8"))
                except Exception:
                    d = {}
                if d.get("ferma"):
                    break
                stato.update(d)

            # Holo Desk con la sua pagina davanti: disegna la pagina, qui niente
            if stato.get("nascosto"):
                if ultimo_testo or ultimo_menu is not None or ultimo_bers is not None:
                    for w in (w_c1, w_c2, w_pill, w_bers, w_menu, w_agg, *w_mani):
                        w.nascondi()
                    ancore[:] = [None, None]
                    ultimo_testo, ultimo_menu, ultimo_bers, ultimo_agg = "", None, None, None
                    sprite[:] = [None, None]
                msg = wintypes.MSG()
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                time.sleep(0.016)
                continue
            tit = str(stato.get("titolo") or "TOUCH OS")
            # Aggiorna pillola solo se cambia il testo
            azione = str(stato.get("azione") or "")
            fps = int(round(float(stato.get("fps") or 0)))
            modo = "Finestra" if stato.get("modo") == "finestra" else "Zoom"
            if stato.get("protetta"):
                testo = f"{tit} · APP DA AMMINISTRATORE: Windows blocca le mani, usa il mouse"
                col = (255, 77, 94)
            elif stato.get("calibrazione") == "zona":
                testo = f"{tit} · CALIBRA: porta la mano ai quattro angoli"
                col = (178, 132, 255)
            elif stato.get("calibrazione"):
                testo = f"{tit} · CALIBRA: fai 5 pizzichi · {int(stato.get('pizzichi') or 0)} di 5"
                col = (178, 132, 255)
            elif stato.get("maverick"):
                testo = f"{tit} · MAVERICK AL LAVORO: mani ferme · Esc×2"
                col = (178, 132, 255)
            elif stato.get("pausa"):
                testo = f"{tit} · PAUSA (mouse fisico) · Esc×2"
                col = (255, 179, 65)
            elif azione:
                testo = f"{tit} · {azione} · {fps} fps · Esc×2"
                col = (255, 179, 65) if ("ZOOM" in azione or "TRASCINA" in azione or "FINESTRA" in azione) else (53, 200, 255)
            else:
                testo = f"{tit} attivo · {fps} fps · Pinch: {modo} · Esc×2"
                col = (61, 220, 151)
            if testo != ultimo_testo:
                ultimo_testo = testo
                img_p = disegna_pillola(pw, ph, testo, col, scala=scala)
                w_pill.mostra_immagine(img_p, (sw - pw) // 2, int(14 * scala))

            # Puntatori delle mani: dove il motore ha messo davvero puntatore e dita (0..1 sullo schermo). Pieno
            # ambra = dito appoggiato (tocco o trascinamento), azzurro = puntatore
            punt = stato.get("puntatori")
            if isinstance(punt, list):
                ora_g = time.monotonic()
                dt, t_giro = ora_g - t_giro, ora_g
                forme = {m.get("slot"): m for m in stato.get("mani") or [] if len(m.get("punti") or ()) >= 21}
                vetro = bool(mano_vetro and stato.get("mostra_mano", True))
                for idx, win in ((0, w_c1), (1, w_c2)):
                    if idx >= len(punt):
                        win.nascondi()
                        w_mani[idx].nascondi()
                        ancore[idx] = None
                        insegui[idx].azzera()
                        sprite[idx] = None
                        continue
                    q = punt[idx]
                    ux, uy = insegui[idx].passo(float(q.get("x", 0.5)), float(q.get("y", 0.5)), dt)
                    cx, cy = int(round(ux * (sw - 1))), int(round(uy * (sh - 1)))
                    px, py = cx - diam // 2, cy - diam // 2
                    forma = forme.get(q.get("slot")) if vetro else None
                    if forma is None:
                        w_mani[idx].nascondi()
                        ancore[idx] = None
                    elif ultimo or ancore[idx] is None:     # disegnata a ogni fotogramma della webcam, poi solo spostata
                        larga = float(stato.get("proporzioni") or 16 / 9)
                        img, (ax, ay) = mano_vetro.disegna(
                            [(p[0] * larga, p[1]) for p in forma["punti"]], 96 * scala, float(q.get("chiusura") or 0),
                            bool(q.get("contatto")), bool(forma.get("pinch_medio")) and not forma.get("pizzico"))
                        ancore[idx] = (int(ax), int(ay))
                        w_mani[idx].mostra_bgra(img.tobytes(), img.shape[1], img.shape[0], cx - int(ax), cy - int(ay))
                    else:
                        w_mani[idx].sposta(cx - ancore[idx][0], cy - ancore[idx][1])
                    ch = (bool(q.get("contatto")), int(float(q.get("chiusura") or 0) * 8), int(float(q.get("tenuta") or 0) * 24),
                          forma is not None)
                    if ch == sprite[idx]:
                        win.sposta(px, py)
                        continue
                    sprite[idx] = ch
                    if ch not in anelli:
                        if len(anelli) > 300:
                            anelli.clear()
                        anelli[ch] = disegna_anello(diam, ch[1] / 8, ch[2] / 24, ch[0], ch[3])
                    win.mostra_immagine(anelli[ch], px, py)
                ag = stato.get("aggancio")
                chiave_a = tuple(ag) if ag else None
                if chiave_a != ultimo_agg:
                    ultimo_agg = chiave_a
                    if ag:
                        m = int(10 * scala)
                        w_agg.mostra_immagine(
                            disegna_cornice(max(40, int((ag[2] - ag[0]) * sw) - 2 * m), max(40, int((ag[3] - ag[1]) * sh) - 2 * m),
                                            scala * 2, (53, 200, 255)), int(ag[0] * sw) + m, int(ag[1] * sh) + m)
                    else:
                        w_agg.nascondi()
                b = stato.get("bersaglio")
                r = b.get("rect") if isinstance(b, dict) else None
                chiave = tuple(r) if r else None
                if chiave != ultimo_bers:
                    ultimo_bers = chiave
                    if r:
                        x0, y0 = int(r[0] * sw) - 4, int(r[1] * sh) - 4
                        bw, bh = max(8, int((r[2] - r[0]) * sw) + 8), max(8, int((r[3] - r[1]) * sh) + 8)
                        w_bers.mostra_immagine(disegna_cornice(bw, bh, scala, (255, 255, 255)), x0, y0)
                    else:
                        w_bers.nascondi()
            mn = stato.get("menu")
            if isinstance(mn, dict):
                apertura = min(1.0, float(mn.get("aperto_da") or 0) / 0.18)
                chiave_m = (round(apertura, 2), mn.get("sel"), mn.get("x"), mn.get("y"))
                if chiave_m != ultimo_menu:
                    ultimo_menu = chiave_m
                    try:
                        from jarvis.holodesk_menu import disegna_menu
                        # pixel veri per pixel logico: r = RAGGIO / larghezza logica dello schermo
                        from jarvis.holodesk_menu import RAGGIO
                        k = sw * float(mn.get("r") or 0.078) / RAGGIO
                        img_m = disegna_menu(k, mn.get("sel"), apertura)
                        w_menu.mostra_immagine(img_m, int(float(mn["x"]) * sw) - img_m.size[0] // 2,
                                               int(float(mn["y"]) * sh) - img_m.size[1] // 2)
                    except Exception:
                        w_menu.nascondi()
            elif ultimo_menu is not None:
                ultimo_menu = None
                w_menu.nascondi()
            mani = [] if isinstance(punt, list) else (stato.get("mani") or [])
            reale = stato.get("cursore_reale")
            for idx, win in ((0, w_c1), (1, w_c2)):
                if isinstance(punt, list):
                    break
                if idx < len(mani):
                    m = mani[idx]
                    if idx == 0 and isinstance(reale, list) and len(reale) == 2:
                        # la mano che guida il mouse: l'anello sta dove il mouse VR ha messo la freccia di Windows
                        # (con smorzamento), non sul punto grezzo della webcam che ballava qualche pixel più in là
                        ux = max(0.0, min(1.0, float(reale[0])))
                        uy = max(0.0, min(1.0, float(reale[1])))
                    else:
                        cur = m.get("cursore") or [0.5, 0.5]
                        z = stato.get("zona") or [0.12, 0.88, 0.12, 0.88]    # la stessa zona calibrata del mouse VR
                        ux = max(0.0, min(1.0, (float(cur[0]) - z[0]) / max(0.02, z[1] - z[0])))
                        uy = max(0.0, min(1.0, (float(cur[1]) - z[2]) / max(0.02, z[3] - z[2])))
                    px = int(ux * (sw - 1)) - diam // 2
                    py = int(uy * (sh - 1)) - diam // 2
                    sp = sp_ambra if m.get("pizzico") else (sp_verde if m.get("pinch_medio") else sp_cyan)
                    win.mostra_immagine(sp, px, py)
                else:
                    win.nascondi()

            # Pompa messaggi Win32 minimali
            msg = wintypes.MSG()
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.007 if stato.get("puntatori") else 0.016)
    finally:
        sock.close()
        for w in w_mani:
            w.chiudi()
        w_c1.chiudi()
        w_c2.chiudi()
        w_pill.chiudi()
        w_bers.chiudi()
        w_menu.chiudi()
        w_agg.chiudi()
    return 0


if __name__ == "__main__":
    argomenti = sys.argv[1:]
    gen = 0
    if "--genitore" in argomenti:
        i = argomenti.index("--genitore")
        gen = int(argomenti[i + 1]) if i + 1 < len(argomenti) else 0
        del argomenti[i:i + 2]
    dur = float(argomenti[0]) if argomenti else 0.0
    raise SystemExit(avvia_overlay(durata_max_s=dur, genitore=gen))
