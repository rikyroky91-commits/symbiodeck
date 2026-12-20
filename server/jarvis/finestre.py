"""Controllo finestre per nome app: riduci, massimizza, ripristina, affianca, sposta monitor, chiudi.

Idea da Mark-LVIII (actions/window_control.py e core/appidentity.py, CC BY-NC 4.0,
https://github.com/FatihMakes/Mark-LVIII), riscritta da zero in italiano per SymbioDeck (GPLv3).

Caratteristiche chiave:
- Agisce sui PID reali dell'app nominata (mai scorciatoie cieche sulla finestra attiva).
- **Non tocca mai** finestre dell'albero di processi di SymbioDeck/Jarvis (inclusa la shell madre).
- Compensa i bordi invisibili DWM di Windows 10/11 (`DwmGetWindowAttribute` attr 9).
- **Rilegge** lo stato/rettangolo dopo ogni azione e risponde con `esito.fatto` / `non_verificato` / `fallito`.
- Registra azioni reversibili (spostamento/affiancamento/riduzione/massimizzazione) nello stack `AnnullaAzioni`.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time
import unicodedata
from ctypes import wintypes

from . import esito

AZIONI = (
    "elenca", "porta_davanti", "riduci", "massimizza", "ripristina",
    "affianca_sx", "affianca_dx", "sposta_monitor", "chiudi", "chiudi_altre",
)

if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        _dwm = ctypes.WinDLL("dwmapi")
    except OSError:
        _dwm = None

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    _user32.MonitorFromWindow.restype = wintypes.HMONITOR
    _user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    _user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsZoomed.argtypes = [wintypes.HWND]
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, wintypes.UINT]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.GetForegroundWindow.restype = wintypes.HWND
    if _dwm is not None:
        _dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        _dwm.DwmGetWindowAttribute.restype = ctypes.c_long
else:
    _user32 = None
    _dwm = None

_SW_MAXIMIZE, _SW_MINIMIZE, _SW_RESTORE = 3, 6, 9
_SWP_NOZORDER, _SWP_NOACTIVATE = 0x0004, 0x0010
_WM_CLOSE = 0x0010

ALIASES = {
    "edge": ("msedge", "microsoft edge"),
    "chrome": ("chrome", "google chrome"),
    "firefox": ("firefox", "mozilla firefox"),
    "blocco note": ("notepad", "blocco note"),
    "notepad": ("notepad", "blocco note"),
    "esplora risorse": ("explorer", "esplora file", "file explorer"),
    "explorer": ("explorer", "esplora file", "file explorer"),
    "vscode": ("code", "visual studio code"),
    "vs code": ("code", "visual studio code"),
    "calcolatrice": ("calculator", "calc", "calculatorapp"),
    "impostazioni": ("systemsettings", "settings", "impostazioni"),
}


def piega(testo: str) -> str:
    s = unicodedata.normalize("NFKD", str(testo or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join("".join(c if c.isalnum() else " " for c in s.lower()).split())


def pid_propri() -> set[int]:
    """PID di questo processo, figli e antenati (mai chiudere/ridurre Jarvis o il terminale padre)."""
    io = os.getpid()
    ris = {io}
    try:
        import psutil
        p = psutil.Process(io)
        for figlio in p.children(recursive=True):
            ris.add(figlio.pid)
        cur = p.parent()
        salti = 0
        while cur is not None and salti < 8:
            nome = (cur.name() or "").lower()
            if nome in ("explorer.exe", "wininit.exe", "services.exe", "svchost.exe"):
                break
            ris.add(cur.pid)
            cur = cur.parent()
            salti += 1
    except Exception:
        pass
    return ris


def _rett(hwnd) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _rett_normale(hwnd) -> tuple[int, int, int, int] | None:
    class _WP(ctypes.Structure):
        _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                    ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                    ("rcNormalPosition", wintypes.RECT)]
    wp = _WP()
    wp.length = ctypes.sizeof(_WP)
    if not _user32.GetWindowPlacement(hwnd, ctypes.byref(wp)):
        return None
    rc = wp.rcNormalPosition
    return (rc.left, rc.top, rc.right, rc.bottom)


def _margini_dwm(hwnd) -> tuple[int, int, int, int]:
    if _dwm is None:
        return 0, 0, 0, 0
    vis = wintypes.RECT()
    if _dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(vis), ctypes.sizeof(vis)) != 0:
        return 0, 0, 0, 0
    l, t, r, b = _rett(hwnd)
    return vis.left - l, vis.top - t, r - vis.right, b - vis.bottom


def monitor_aree() -> list[tuple[int, int, int, int]]:
    if _user32 is None:
        return []
    trovati: list[tuple[int, int, int, int]] = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HMONITOR, wintypes.HDC,
                              ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def _visita(hmon, _hdc, _rc, _lp):
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if _user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            w = info.rcWork
            trovati.append((w.left, w.top, w.right, w.bottom))
        return True

    _user32.EnumDisplayMonitors(None, None, proc(_visita), 0)
    return sorted(trovati, key=lambda r: (r[0], r[1]))


def _area_lavoro(hwnd) -> tuple[int, int, int, int]:
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(_MONITORINFO)
    _user32.GetMonitorInfoW(_user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    w = info.rcWork
    return w.left, w.top, w.right, w.bottom


def _posiziona(hwnd, area: tuple[int, int, int, int]) -> None:
    if _user32.IsZoomed(hwnd) or _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, _SW_RESTORE)
        time.sleep(0.14)
    for _ in range(2):
        ml, mt, mr, mb = _margini_dwm(hwnd)
        l, t, r, b = area
        _user32.SetWindowPos(
            hwnd, None, l - ml, t - mt, (r - l) + ml + mr, (b - t) + mt + mb,
            _SWP_NOZORDER | _SWP_NOACTIVATE,
        )


def _nome_processo(pid: int) -> str:
    try:
        import psutil
        return psutil.Process(pid).name()
    except Exception:
        return ""


def elenca_finestre(escludi_proprie: bool = True) -> list[dict]:
    """Elenca finestre visibili con titolo, hwnd, pid, processo e rettangolo."""
    if _user32 is None:
        return []
    propri = pid_propri() if escludi_proprie else set()
    davanti = _user32.GetForegroundWindow()
    out: list[dict] = []
    proc_t = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def _visita(hwnd, _lp):
        if not _user32.IsWindowVisible(hwnd):
            return True
        lung = _user32.GetWindowTextLengthW(hwnd)
        if lung <= 0:
            return True
        buf = ctypes.create_unicode_buffer(lung + 1)
        _user32.GetWindowTextW(hwnd, buf, lung + 1)
        titolo = buf.value.strip()
        if not titolo:
            return True
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in propri:
            return True
        if _dwm is not None:
            cloaked = wintypes.DWORD()
            if _dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0:
                if cloaked.value:
                    return True
        l, t, r, b = _rett(hwnd)
        if _user32.IsIconic(hwnd):
            # ridotta a icona: il rettangolo è una barretta a -32000, la misura vera è quella «normale»
            # (prima le finestre ridotte sparivano dall'elenco: 2026-12-19)
            l, t, r, b = _rett_normale(hwnd) or (l, t, r, b)
        if (r - l) < 80 or (b - t) < 60:
            return True
        out.append({
            "hwnd": int(hwnd),
            "titolo": titolo,
            "pid": int(pid.value),
            "processo": _nome_processo(int(pid.value)),
            "attiva": int(hwnd) == int(davanti or 0),
            "minimizzata": bool(_user32.IsIconic(hwnd)),
            "massimizzata": bool(_user32.IsZoomed(hwnd)),
            "rect": (l, t, r, b),
        })
        return True

    _user32.EnumWindows(proc_t(_visita), 0)
    out.sort(key=lambda w: (not w["attiva"], w["minimizzata"], w["titolo"].lower()))
    return out


def punteggio_corrispondenza(richiesta: str, finestra: dict) -> int:
    """Calcola un punteggio tra `richiesta` e una finestra (0 = nessuna corrispondenza)."""
    q = piega(richiesta)
    if not q:
        return 0
    varianti = [q] + [piega(v) for v in ALIASES.get(q, ())]
    proc = piega(str(finestra.get("processo") or "").removesuffix(".exe").removesuffix(".EXE"))
    tit = piega(str(finestra.get("titolo") or ""))
    migliore = 0
    for v in varianti:
        if not v:
            continue
        if proc == v:
            migliore = max(migliore, 100)
        elif proc.startswith(v):
            migliore = max(migliore, 82)
        elif v in proc:
            migliore = max(migliore, 72)
        if tit == v:
            migliore = max(migliore, 95)
        elif v in tit:
            migliore = max(migliore, 68)
    return migliore


def trova_finestre(app: str, finestre: list[dict] | None = None) -> list[dict]:
    elenco = finestre if finestre is not None else elenca_finestre(escludi_proprie=True)
    if not str(app or "").strip():
        return elenco[:1]
    valutate = [(punteggio_corrispondenza(app, f), f) for f in elenco]
    buone = [(p, f) for p, f in valutate if p >= 68]
    buone.sort(key=lambda x: (-x[0], not x[1].get("attiva", False)))
    return [f for _p, f in buone]


def esegui(azione: str, app: str = "", monitor: int = 1, registra_annulla=None) -> str:
    """Esegue un'azione finestra per nome app e restituisce una stringa `esito.*`."""
    az = str(azione or "").strip().lower()
    if az not in AZIONI:
        return esito.fallito("finestra", f"azione non valida: {az}", valide=",".join(AZIONI))
    if sys.platform != "win32":
        return esito.fallito("finestra", "controllo finestre completo disponibile solo su Windows")
    if az == "elenca":
        elenco = elenca_finestre(escludi_proprie=True)
        righe = [f"{'▶ ' if f['attiva'] else ''}{f['processo']}: {f['titolo'][:60]}" for f in elenco[:20]]
        return esito.fatto("finestra_elenca", conteggio=len(elenco), elenco=" | ".join(righe))
    if az == "chiudi_altre":
        da_tenere = {f["hwnd"] for f in trova_finestre(app)} if app else set()
        chiudere = [f for f in elenca_finestre(escludi_proprie=True) if f["hwnd"] not in da_tenere]
        if not chiudere:
            return esito.fatto("finestra_chiudi_altre", chiuse=0)
        for f in chiudere:
            _user32.PostMessageW(f["hwnd"], _WM_CLOSE, 0, 0)
        time.sleep(0.35)
        rimaste = {f["hwnd"] for f in elenca_finestre(escludi_proprie=True)}
        chiuse = sum(1 for f in chiudere if f["hwnd"] not in rimaste)
        if chiuse == len(chiudere):
            return esito.fatto("finestra_chiudi_altre", chiuse=chiuse)
        return esito.non_verificato(
            "finestra_chiudi_altre",
            f"chiuse {chiuse}/{len(chiudere)} (alcune potrebbero chiedere di salvare)",
        )

    trovate = trova_finestre(app)
    if not trovate:
        return esito.fallito(f"finestra_{az}", f"nessuna finestra trovata per '{app or 'finestra attiva'}'")
    bersaglio = trovate[0]
    hwnd = bersaglio["hwnd"]
    titolo = bersaglio["titolo"][:60]
    rect_prima = _rett(hwnd)
    era_max = bool(_user32.IsZoomed(hwnd))
    era_min = bool(_user32.IsIconic(hwnd))

    def _ripristina_prima() -> str:
        if era_min:
            _user32.ShowWindow(hwnd, _SW_MINIMIZE)
        elif era_max:
            _user32.ShowWindow(hwnd, _SW_MAXIMIZE)
        else:
            _posiziona(hwnd, rect_prima)
        return f"ripristinata {titolo}"

    if az == "porta_davanti":
        if era_min:
            _user32.ShowWindow(hwnd, _SW_RESTORE)
        _user32.SetForegroundWindow(hwnd)
        time.sleep(0.08)
        ok = int(_user32.GetForegroundWindow() or 0) == hwnd
        return (esito.fatto("finestra_porta_davanti", app=titolo)
                if ok else esito.non_verificato("finestra_porta_davanti", "Windows non ha cambiato il primo piano", app=titolo))

    if az == "riduci":
        _user32.ShowWindow(hwnd, _SW_MINIMIZE)
        time.sleep(0.12)
        if registra_annulla:
            registra_annulla(f"riduci {titolo}", _ripristina_prima)
        return (esito.fatto("finestra_riduci", app=titolo)
                if _user32.IsIconic(hwnd) else esito.non_verificato("finestra_riduci", "la finestra non risulta ridotta", app=titolo))

    if az == "massimizza":
        _user32.ShowWindow(hwnd, _SW_MAXIMIZE)
        time.sleep(0.12)
        if registra_annulla:
            registra_annulla(f"massimizza {titolo}", _ripristina_prima)
        return (esito.fatto("finestra_massimizza", app=titolo)
                if _user32.IsZoomed(hwnd) else esito.non_verificato("finestra_massimizza", "la finestra non risulta massimizzata", app=titolo))

    if az == "ripristina":
        _user32.ShowWindow(hwnd, _SW_RESTORE)
        time.sleep(0.12)
        ok = not _user32.IsZoomed(hwnd) and not _user32.IsIconic(hwnd)
        return (esito.fatto("finestra_ripristina", app=titolo)
                if ok else esito.non_verificato("finestra_ripristina", "stato invariato", app=titolo))

    if az in ("affianca_sx", "affianca_dx"):
        l, t, r, b = _area_lavoro(hwnd)
        meta = (l + r) // 2
        area = (l, t, meta, b) if az == "affianca_sx" else (meta, t, r, b)
        _posiziona(hwnd, area)
        time.sleep(0.1)
        dopo = _rett(hwnd)
        ok = abs(dopo[0] - area[0]) < 40 and abs(dopo[2] - area[2]) < 40
        if registra_annulla:
            registra_annulla(f"{az} {titolo}", _ripristina_prima)
        return (esito.fatto(f"finestra_{az}", app=titolo)
                if ok else esito.non_verificato(f"finestra_{az}", "la finestra non ha accettato la misura richiesta", app=titolo))

    if az == "sposta_monitor":
        aree = monitor_aree()
        if len(aree) < 2:
            return esito.fallito("finestra_sposta_monitor", "un solo monitor collegato")
        idx = max(0, min(len(aree) - 1, int(monitor) - 1))
        area = aree[idx]
        _posiziona(hwnd, area)
        time.sleep(0.12)
        dopo = _rett(hwnd)
        ok = (dopo[0] >= area[0] - 40) and (dopo[0] <= area[2])
        if registra_annulla:
            registra_annulla(f"sposta {titolo} su monitor {idx + 1}", _ripristina_prima)
        return (esito.fatto("finestra_sposta_monitor", app=titolo, monitor=idx + 1)
                if ok else esito.non_verificato("finestra_sposta_monitor", "la finestra non si è spostata sul monitor richiesto", app=titolo))

    if az == "chiudi":
        _user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
        time.sleep(0.4)
        ancora = any(f["hwnd"] == hwnd for f in elenca_finestre(escludi_proprie=True))
        return (esito.fatto("finestra_chiudi", app=titolo)
                if not ancora else esito.non_verificato("finestra_chiudi", "ancora aperta (forse chiede di salvare)", app=titolo))

    return esito.fallito("finestra", f"azione non gestita: {az}")
