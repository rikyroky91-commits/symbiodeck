"""Tocco vero di Windows (InjectTouchInput) per le mani di Holo Desk: ogni mano che pizzica è un dito sullo schermo.

Perché il tocco e non il mouse (2026-12-19, «deve funzionare come un multi touch»): con due contatti Windows fa da sé
pinch-to-zoom, rotazione, scorrimento col dito, tocco/doppio tocco e «tieni premuto = tasto destro», in tutte le app che
conoscono il tocco (browser, Esplora file, Foto, Impostazioni, barre del titolo...). Il mouse resta per il puntatore che
segue la mano (passaggio sopra, tooltip) e come riserva dove il tocco non si può iniettare.

Coordinate: il pannello non è DPI-aware, quindi lavora in pixel «logici» (es. 1920×1080 su uno schermo 4K al 200%).
Misurato sul PC di casa (4K al 200%) con una finestra tk non DPI-aware: InjectTouchInput da un processo non DPI-aware
usa pixel logici, come SetCursorPos (`COORDINATE_FISICHE = False`). `fattore_fisico()` resta per un processo DPI-aware.
"""
from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import wintypes

PT_TOUCH = 2
POINTER_FLAG_NEW = 0x1
POINTER_FLAG_INRANGE = 0x2
POINTER_FLAG_INCONTACT = 0x4
POINTER_FLAG_PRIMARY = 0x2000
POINTER_FLAG_CONFIDENCE = 0x4000
POINTER_FLAG_CANCELED = 0x8000
POINTER_FLAG_DOWN = 0x10000
POINTER_FLAG_UPDATE = 0x20000
POINTER_FLAG_UP = 0x40000
TOUCH_MASK_CONTACTAREA = 0x1
TOUCH_FEEDBACK_DEFAULT = 0x1

# pixel fisici solo se il processo fosse DPI-aware (vedi docstring)
COORDINATE_FISICHE = False


class POINTER_INFO(ctypes.Structure):
    _fields_ = [
        ("pointerType", ctypes.c_uint32),
        ("pointerId", ctypes.c_uint32),
        ("frameId", ctypes.c_uint32),
        ("pointerFlags", ctypes.c_uint32),
        ("sourceDevice", wintypes.HANDLE),
        ("hwndTarget", wintypes.HWND),
        ("ptPixelLocation", wintypes.POINT),
        ("ptHimetricLocation", wintypes.POINT),
        ("ptPixelLocationRaw", wintypes.POINT),
        ("ptHimetricLocationRaw", wintypes.POINT),
        ("dwTime", wintypes.DWORD),
        ("historyCount", ctypes.c_uint32),
        ("InputData", ctypes.c_int32),
        ("dwKeyStates", wintypes.DWORD),
        ("PerformanceCount", ctypes.c_uint64),
        ("ButtonChangeType", ctypes.c_int),
    ]


class POINTER_TOUCH_INFO(ctypes.Structure):
    _fields_ = [
        ("pointerInfo", POINTER_INFO),
        ("touchFlags", ctypes.c_uint32),
        ("touchMask", ctypes.c_uint32),
        ("rcContact", wintypes.RECT),
        ("rcContactRaw", wintypes.RECT),
        ("orientation", ctypes.c_uint32),
        ("pressure", ctypes.c_uint32),
    ]


def fattore_fisico() -> float:
    """Pixel fisici / pixel logici dello schermo principale (2.0 su 4K al 200% visto da un processo non DPI-aware)."""
    if sys.platform != "win32":
        return 1.0
    try:
        u, g = ctypes.windll.user32, ctypes.windll.gdi32
        dc = u.GetDC(0)
        try:
            fis = g.GetDeviceCaps(dc, 118)          # DESKTOPHORZRES
        finally:
            u.ReleaseDC(0, dc)
        log = u.GetSystemMetrics(0)
        return max(1.0, fis / max(1, log)) if fis > 0 else 1.0
    except Exception:
        return 1.0


class IniettoreTocco:
    """Fino a 2 contatti. `invia([(id, x, y, fase), ...])` con fase "giu" | "muovi" | "su", coordinate logiche.
    Ogni chiamata deve elencare TUTTI i contatti ancora giù (lo vuole InjectTouchInput)."""

    MAX_CONTATTI = 2

    def __init__(self):
        self.pronto = False
        self.errore = ""
        self._blocco = threading.Lock()
        self._fattore = 1.0
        self._giu: dict[int, tuple[int, int]] = {}      # contatti che Windows crede appoggiati: id -> ultimo punto
        if sys.platform != "win32":
            self.errore = "non Windows"
            return
        try:
            self._u = ctypes.WinDLL("user32", use_last_error=True)
            self._u.InitializeTouchInjection.argtypes = [ctypes.c_uint32, wintypes.DWORD]
            self._u.InitializeTouchInjection.restype = wintypes.BOOL
            self._u.InjectTouchInput.argtypes = [ctypes.c_uint32, ctypes.POINTER(POINTER_TOUCH_INFO)]
            self._u.InjectTouchInput.restype = wintypes.BOOL
            if not self._u.InitializeTouchInjection(self.MAX_CONTATTI, TOUCH_FEEDBACK_DEFAULT):
                self.errore = f"InitializeTouchInjection: errore {ctypes.get_last_error()}"
                return
            self._fattore = fattore_fisico() if COORDINATE_FISICHE else 1.0
            self.pronto = True
        except Exception as e:      # Windows senza tocco iniettabile: si torna al mouse
            self.errore = repr(e)[:160]

    def invia(self, contatti: list[tuple[int, int, int, str]]) -> bool:
        """Tiene il conto dei contatti giù: un «giù» su un id già giù prima lo annulla, un «muovi» o «su» di un id
        che non è giù si salta, e se Windows rifiuta (es. finestra da amministratore sotto il dito) si annullano tutti.
        Prima un rilascio perso lasciava il dito appoggiato e da lì ogni tocco falliva: «ha cominciato a impazzire
        l'input» (2026-12-20)."""
        if not self.pronto or not contatti:
            return False
        if any(f == "giu" and int(c) in self._giu for c, _x, _y, f in contatti):
            self.annulla_tutti()
        contatti = [c for c in contatti if c[3] == "giu" or int(c[0]) in self._giu]
        if not contatti:
            return False
        ok = self._inietta(contatti)
        if ok:
            for cid, x, y, fase in contatti:
                if fase in ("su", "annulla"):
                    self._giu.pop(int(cid), None)
                else:
                    self._giu[int(cid)] = (int(x), int(y))
        else:
            for cid, _x, _y, fase in contatti:
                if fase == "giu":
                    self._giu.pop(int(cid), None)
            self.annulla_tutti()
        return ok

    def annulla_tutti(self) -> None:
        """Solleva (annullando) ogni contatto ancora giù; se anche questo fallisce si dimenticano comunque."""
        if self._giu:
            self._inietta([(cid, x, y, "annulla") for cid, (x, y) in self._giu.items()])
        self._giu.clear()

    def _inietta(self, contatti) -> bool:
        arr = (POINTER_TOUCH_INFO * len(contatti))()
        f = self._fattore
        for i, (cid, x, y, fase) in enumerate(contatti):
            t = arr[i]
            px, py = int(round(x * f)), int(round(y * f))
            t.pointerInfo.pointerType = PT_TOUCH
            t.pointerInfo.pointerId = int(cid)
            t.pointerInfo.ptPixelLocation = wintypes.POINT(px, py)
            if fase == "giu":
                fl = POINTER_FLAG_DOWN | POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT
            elif fase == "su":
                fl = POINTER_FLAG_UP
            elif fase == "annulla":
                fl = POINTER_FLAG_UP | POINTER_FLAG_CANCELED
            else:
                fl = POINTER_FLAG_UPDATE | POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT
            # niente PRIMARY né CONFIDENCE: InjectTouchInput rifiuta il contatto con errore 87 (provato 2026-12-19)
            t.pointerInfo.pointerFlags = fl
            t.touchMask = TOUCH_MASK_CONTACTAREA
            r = max(2, int(4 * f))
            t.rcContact = wintypes.RECT(px - r, py - r, px + r, py + r)
        with self._blocco:
            ok = bool(self._u.InjectTouchInput(len(contatti), arr))
        if not ok:
            self.errore = f"InjectTouchInput: errore {ctypes.get_last_error()}"
        return ok
