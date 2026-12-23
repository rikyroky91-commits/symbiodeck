"""Il sistema operativo dentro Holo Desk, fatto per le mani e il tocco (richiesta del 2026-12-19: «replica tutte le
funzioni del sistema operativo in modo che sia facilitato con le gesture e il touch»).

Tutto quello che la pagina «Holo Start» mostra a riquadri grandi:
- **app**: le stesse di Start (`Get-StartApps`, comprese quelle dello Store), con l'icona vera; si avviano con
  `explorer shell:AppsFolder\\<AppID>` e solo se l'AppID è nell'elenco;
- **finestre aperte**: davanti, riduci, ingrandisci, ripristina, metà sinistra/destra, chiudi (solo finestre che
  l'elenco ha mostrato);
- **rapide**: volume (Core Audio con comtypes), muto, tema chiaro/scuro, tasti di Windows (visione attività,
  notifiche, appunti, cattura, tastiera touch, copia/incolla, multimediali), pagine di Impostazioni, energia
  (blocca e sospendi subito; riavvia e spegni solo con conferma esplicita della pagina).
Niente qui accetta comandi liberi: azioni, tasti e pagine sono elenchi chiusi.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes

_WIN = sys.platform == "win32"
_SENZA_FINESTRA = 0x08000000 if _WIN else 0

# ── app di Start ─────────────────────────────────────────────────────────────
_app_cache: dict = {"t": 0.0, "lista": []}
_app_lock = threading.Lock()
_SCARTA = ("uninstall", "disinstalla", "readme", "leggimi", "help", "guida", "manual", "website", "sito web",
           "license", "licenza", "release notes", "documentation", "documentazione")


def _id_app(appid: str) -> str:
    return hashlib.sha1(appid.encode("utf-8", "replace")).hexdigest()[:12]


def elenca_app(forza: bool = False) -> list[dict]:
    """[{id, nome, appid}] in ordine alfabetico, dalla cache per 10 minuti."""
    if not _WIN:
        return []
    with _app_lock:
        if not forza and _app_cache["lista"] and time.time() - _app_cache["t"] < 600:
            return _app_cache["lista"]
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                capture_output=True, timeout=20, creationflags=_SENZA_FINESTRA)
            dati = json.loads(out.stdout.decode("utf-8", "replace") or "[]")
        except (OSError, ValueError, subprocess.SubprocessError):
            dati = []
        if isinstance(dati, dict):
            dati = [dati]
        visti, lista = set(), []
        for d in dati:
            nome, appid = str(d.get("Name") or "").strip(), str(d.get("AppID") or "").strip()
            if not nome or not appid or nome.lower() in visti:
                continue
            basso = nome.lower()
            if any(p in basso for p in _SCARTA) or appid.lower().startswith("http"):
                continue
            visti.add(basso)
            lista.append({"id": _id_app(appid), "nome": nome, "appid": appid})
        lista.sort(key=lambda a: a["nome"].lower())
        if lista:
            _app_cache.update(t=time.time(), lista=lista)
        return lista


def _app_da_id(id_app: str) -> dict | None:
    for a in elenca_app():
        if a["id"] == id_app:
            return a
    return None


def avvia_app(id_app: str) -> bool:
    a = _app_da_id(str(id_app))
    if not a or not _WIN:
        return False
    import avvio_normale
    avvio_normale.apri("shell:AppsFolder\\" + a["appid"])
    return True


# ── icone (SHGetFileInfo sul PIDL: vale anche per le app dello Store) ───────
_icone: dict[str, bytes | None] = {}


def _png_da_hicon(hicon, lato: int) -> bytes | None:
    from PIL import Image
    import io
    u, g = ctypes.windll.user32, ctypes.windll.gdi32

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    hdc_s = u.GetDC(None)
    hdc = g.CreateCompatibleDC(hdc_s)
    bih = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), lato, -lato, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    g.CreateDIBSection.restype = wintypes.HBITMAP
    hbm = g.CreateDIBSection(hdc, ctypes.byref(bih), 0, ctypes.byref(bits), None, 0)
    vecchio = g.SelectObject(hdc, hbm)
    try:
        u.DrawIconEx(hdc, 0, 0, hicon, lato, lato, 0, None, 3)
        raw = ctypes.string_at(bits, lato * lato * 4)
    finally:
        g.SelectObject(hdc, vecchio)
        g.DeleteObject(hbm)
        g.DeleteDC(hdc)
        u.ReleaseDC(None, hdc_s)
    img = Image.frombuffer("RGBA", (lato, lato), raw, "raw", "BGRA", 0, 1)
    if not img.getchannel("A").getbbox():
        return None
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _icona_da_nome(nome_shell: str, lato: int = 64) -> bytes | None:
    """Icona grande di un percorso o di «shell:AppsFolder\\AppID» (SHIL_EXTRALARGE = 48 px, ridisegnata a `lato`)."""
    if not _WIN:
        return None
    try:
        sh32 = ctypes.windll.shell32
        ole = ctypes.windll.ole32
        ole.CoInitialize(None)
        pidl = ctypes.c_void_p()
        if sh32.SHParseDisplayName(ctypes.c_wchar_p(nome_shell), None, ctypes.byref(pidl), 0, None) != 0:
            return None

        class SHFILEINFOW(ctypes.Structure):
            _fields_ = [("hIcon", wintypes.HICON), ("iIcon", ctypes.c_int), ("dwAttributes", wintypes.DWORD),
                        ("szDisplayName", ctypes.c_wchar * 260), ("szTypeName", ctypes.c_wchar * 80)]

        info = SHFILEINFOW()
        SHGFI_PIDL, SHGFI_SYSICONINDEX = 0x8, 0x4000
        sh32.SHGetFileInfoW.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.UINT,
                                        wintypes.UINT]
        sh32.SHGetFileInfoW(pidl, 0, ctypes.byref(info), ctypes.sizeof(info), SHGFI_PIDL | SHGFI_SYSICONINDEX)
        ole.CoTaskMemFree(pidl)
        # lista di sistema «jumbo» (256) o «extra large» (48): l'icona viene nitida anche sul 4K
        iid = (ctypes.c_ubyte * 16).from_buffer_copy(_GUID_IIMAGELIST)
        lista = ctypes.c_void_p()
        for shil in (4, 2):                        # SHIL_JUMBO, SHIL_EXTRALARGE
            if sh32.SHGetImageList(shil, ctypes.byref(iid), ctypes.byref(lista)) == 0 and lista.value:
                vt = ctypes.cast(ctypes.cast(lista, ctypes.POINTER(ctypes.c_void_p))[0],
                                 ctypes.POINTER(ctypes.c_void_p))
                GetIcon = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int, wintypes.UINT,
                                             ctypes.POINTER(wintypes.HICON))(vt[10])
                h = wintypes.HICON()
                if GetIcon(lista, info.iIcon, 1, ctypes.byref(h)) == 0 and h:
                    png = _png_da_hicon(h, lato)
                    ctypes.windll.user32.DestroyIcon(h)
                    if png:
                        return png
        return None
    except Exception:
        return None


# IID_IImageList {46EB5926-582E-4017-9FDF-E8998DAA0950}
_GUID_IIMAGELIST = (bytes.fromhex("46eb5926")[::-1] + bytes.fromhex("582e")[::-1] + bytes.fromhex("4017")[::-1]
                    + bytes.fromhex("9fdfe8998daa0950"))


def icona_app(id_app: str) -> bytes | None:
    if id_app in _icone:
        return _icone[id_app]
    a = _app_da_id(id_app)
    png = _icona_da_nome("shell:AppsFolder\\" + a["appid"]) if a else None
    _icone[id_app] = png
    return png


def _exe_della_finestra(pid: int) -> str | None:
    if not _WIN:
        return None
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(1024)
        if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return buf.value
    finally:
        k.CloseHandle(h)
    return None


def icona_finestra(hwnd: int) -> bytes | None:
    f = _finestra(int(hwnd))
    if not f:
        return None
    exe = _exe_della_finestra(f["pid"])
    if not exe or exe.lower().endswith("\\explorer.exe"):
        exe = "shell:AppsFolder\\Microsoft.Windows.Explorer"
    chiave = "exe:" + exe.lower()
    if chiave not in _icone:
        _icone[chiave] = _icona_da_nome(exe)
    return _icone[chiave]


# ── finestre ─────────────────────────────────────────────────────────────────
def finestre() -> list[dict]:
    from jarvis.finestre import elenca_finestre
    out = []
    u = ctypes.windll.user32 if _WIN else None
    for f in elenca_finestre(escludi_proprie=True):
        if f["processo"].lower() in ("textinputhost.exe", "shellexperiencehost.exe", "searchhost.exe",
                                     "startmenuexperiencehost.exe", "lockapp.exe") or f["titolo"] == "Program Manager":
            continue
        if u is not None:
            # come la barra delle applicazioni: niente finestre «strumento» né sovrapposte trasparenti (overlay)
            ex = u.GetWindowLongW(f["hwnd"], -20)
            if (ex & 0x80) or ((ex & 0x20) and (ex & 0x80000)) or ((ex & 0x08000000) and not (ex & 0x40000)):
                continue
            if u.GetWindow(f["hwnd"], 4) and not (ex & 0x40000):
                continue
        out.append({"hwnd": f["hwnd"], "titolo": f["titolo"], "processo": f["processo"], "pid": f["pid"],
                    "attiva": f["attiva"], "minimizzata": f["minimizzata"], "massimizzata": f["massimizzata"]})
    return out


def _finestra(hwnd: int) -> dict | None:
    for f in finestre():
        if f["hwnd"] == hwnd:
            return f
    return None


def _porta_davanti(hwnd: int) -> bool:
    u = ctypes.windll.user32
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
    # Windows dà il primo piano solo a chi ha appena ricevuto input: un Alt finto sblocca SetForegroundWindow
    u.keybd_event(0x12, 0, 0, 0)
    u.keybd_event(0x12, 0, 2, 0)
    u.SetForegroundWindow(hwnd)
    time.sleep(0.08)
    return int(u.GetForegroundWindow() or 0) == hwnd


AZIONI_FINESTRA = ("davanti", "riduci", "massimizza", "ripristina", "sinistra", "destra", "chiudi")


def azione_finestra(hwnd: int, azione: str) -> bool:
    if azione not in AZIONI_FINESTRA or not _WIN:
        return False
    hwnd = int(hwnd)
    if not _finestra(hwnd):
        return False
    u = ctypes.windll.user32
    if azione == "davanti":
        return _porta_davanti(hwnd)
    if azione == "riduci":
        u.ShowWindow(hwnd, 6)
    elif azione == "massimizza":
        u.ShowWindow(hwnd, 3)
        _porta_davanti(hwnd)
    elif azione == "ripristina":
        u.ShowWindow(hwnd, 9)
    elif azione in ("sinistra", "destra"):
        from jarvis.finestre import _area_lavoro, _posiziona
        if u.IsIconic(hwnd) or u.IsZoomed(hwnd):
            u.ShowWindow(hwnd, 9)
        l, t, r, b = _area_lavoro(hwnd)
        m = (l + r) // 2
        _posiziona(hwnd, (l, t, m, b) if azione == "sinistra" else (m, t, r, b))
        _porta_davanti(hwnd)
    elif azione == "chiudi":
        u.PostMessageW(hwnd, 0x0010, 0, 0)
    return True


# ── volume (Core Audio, IAudioEndpointVolume) ───────────────────────────────
def _endpoint():
    import comtypes
    from comtypes import GUID, COMMETHOD, HRESULT
    from ctypes import POINTER, c_float, c_uint

    class IAudioEndpointVolume(comtypes.IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [
            COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(c_uint))),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], c_float), (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float), (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(c_float))),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float))),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], c_uint), (["in"], c_float),
                      (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], c_uint), (["in"], c_float),
                      (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], c_uint), (["out"], POINTER(c_float))),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], c_uint), (["out"], POINTER(c_float))),
            COMMETHOD([], HRESULT, "SetMute", (["in"], ctypes.c_int), (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(ctypes.c_int))),
        ]

    class IMMDevice(comtypes.IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], ctypes.c_uint),
                      (["in"], ctypes.c_void_p), (["out"], POINTER(POINTER(IAudioEndpointVolume)))),
        ]

    class IMMDeviceEnumerator(comtypes.IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], ctypes.c_int), (["in"], ctypes.c_uint),
                      (["out"], POINTER(ctypes.c_void_p))),
            COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], ctypes.c_int), (["in"], ctypes.c_int),
                      (["out"], POINTER(POINTER(IMMDevice)))),
        ]

    comtypes.CoInitialize()
    enum = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), IMMDeviceEnumerator,
                                     comtypes.CLSCTX_ALL)
    dev = enum.GetDefaultAudioEndpoint(0, 1)
    return dev.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)


def volume() -> dict:
    try:
        ep = _endpoint()
        return {"livello": int(round(ep.GetMasterVolumeLevelScalar() * 100)), "muto": bool(ep.GetMute())}
    except Exception:
        return {"livello": None, "muto": None}


def imposta_volume(livello: int | None = None, muto: bool | None = None) -> dict:
    try:
        ep = _endpoint()
        if livello is not None:
            ep.SetMasterVolumeLevelScalar(max(0.0, min(1.0, int(livello) / 100.0)), None)
        if muto is not None:
            ep.SetMute(1 if muto else 0, None)
    except Exception:
        pass
    return volume()


# ── tema chiaro/scuro ────────────────────────────────────────────────────────
_CHIAVE_TEMA = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def tema_scuro() -> bool | None:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CHIAVE_TEMA) as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return None


def imposta_tema_scuro(scuro: bool) -> bool | None:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CHIAVE_TEMA, 0, winreg.KEY_SET_VALUE) as k:
            v = 0 if scuro else 1
            winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, v)
            winreg.SetValueEx(k, "SystemUsesLightTheme", 0, winreg.REG_DWORD, v)
        r = ctypes.c_size_t()
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 2, 300, ctypes.byref(r))
    except OSError:
        pass
    return tema_scuro()


# ── tasti, impostazioni, energia ─────────────────────────────────────────────
_VK = {"win": 0x5B, "shift": 0x10, "ctrl": 0x11, "alt": 0x12, "tab": 0x09, "esc": 0x1B, "invio": 0x0D,
       "a": 0x41, "c": 0x43, "d": 0x44, "e": 0x45, "n": 0x4E, "s": 0x53, "v": 0x56, "x": 0x58, "y": 0x59, "z": 0x5A,
       "play": 0xB3, "succ": 0xB0, "prec": 0xB1, "su": 0xAF, "giu": 0xAE, "muto": 0xAD, "f5": 0x74, "f11": 0x7A,
       "canc": 0x2E, "back": 0x08, "sinistra": 0x25, "destra": 0x27, "alto": 0x26, "basso": 0x28}
TASTI = {
    "visione_attivita": ("win", "tab"), "desktop": ("win", "d"), "start": ("win",), "esplora": ("win", "e"),
    "notifiche": ("win", "n"), "appunti": ("win", "v"), "cattura": ("win", "shift", "s"),
    "copia": ("ctrl", "c"), "incolla": ("ctrl", "v"), "taglia": ("ctrl", "x"), "annulla": ("ctrl", "z"),
    "ripeti": ("ctrl", "y"), "seleziona_tutto": ("ctrl", "a"), "invio": ("invio",), "esc": ("esc",),
    "indietro": ("alt", "sinistra"), "avanti": ("alt", "destra"), "aggiorna": ("f5",), "schermo_intero": ("f11",),
    "chiudi_finestra": ("alt", "f4"), "cambia_app": ("alt", "tab"), "cancella": ("back",),
    "play": ("play",), "successivo": ("succ",), "precedente": ("prec",),
}
_VK["f4"] = 0x73
PAGINE_IMPOSTAZIONI = ("", "display", "sound", "network", "bluetooth", "personalization", "apps", "windowsupdate",
                       "nightlight", "batterysaver", "privacy", "dateandtime", "mousetouchpad", "easeofaccess")


def premi(nome: str) -> bool:
    combo = TASTI.get(nome)
    if not combo or not _WIN:
        return False
    u = ctypes.windll.user32
    for k in combo:
        u.keybd_event(_VK[k], 0, 0, 0)
    for k in reversed(combo):
        u.keybd_event(_VK[k], 0, 2, 0)
    return True


def tastiera_touch() -> bool:
    """La tastiera touch di Windows (TabTip); se manca, la tastiera su schermo classica."""
    if not _WIN:
        return False
    tabtip = os.path.join(os.environ.get("CommonProgramFiles", r"C:\Program Files\Common Files"),
                          "microsoft shared", "ink", "TabTip.exe")
    try:
        if os.path.isfile(tabtip):
            os.startfile(tabtip)
        else:
            subprocess.Popen(["osk.exe"], close_fds=True)
        return True
    except OSError:
        return False


def apri_impostazioni(pagina: str = "") -> bool:
    if pagina not in PAGINE_IMPOSTAZIONI or not _WIN:
        return False
    import avvio_normale
    avvio_normale.apri("ms-settings:" + pagina)
    return True


def energia(azione: str, confermato: bool = False) -> bool:
    if not _WIN:
        return False
    if azione == "blocca":
        return bool(ctypes.windll.user32.LockWorkStation())
    if azione == "sospendi":
        ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
        return True
    if azione in ("riavvia", "spegni") and confermato:
        subprocess.Popen(["shutdown", "/r" if azione == "riavvia" else "/s", "/t", "5"], creationflags=_SENZA_FINESTRA)
        return True
    return False


def rapide() -> dict:
    return {"volume": volume(), "tema_scuro": tema_scuro()}
