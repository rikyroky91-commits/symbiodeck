"""Pilota «in sottofondo»: agisce nelle finestre senza muovere il tuo mouse né rubarti la tastiera (dal 2026-12-16).

Idea da Freefall (https://github.com/walidboulanouar/freefall, MIT, `clients/windows/src/background.rs` e
`uia.rs`), riscritta in Python. Con l'impostazione `input_pilota` = "sottofondo":
- clic: prima UI Automation sull'elemento sotto il punto (Invoke, Toggle, Select: come premere il pulsante senza
  il mouse); se non c'è un elemento utile, messaggi WM_xBUTTONDOWN/UP mandati con PostMessage alla finestra sotto
  il punto, in coordinate della finestra. Il puntatore non si sposta;
- rotellina: WM_MOUSEWHEEL alla finestra sotto il punto;
- testo: WM_CHAR alla finestra con il focus del thread di quella davanti;
- tasti singoli (Invio, Tab, Esc, frecce, F1-F12...): WM_KEYDOWN/UP. Le scorciatoie con Ctrl, Alt o Win non si
  possono mandare così (i messaggi non cambiano lo stato dei tasti premuti): sono rifiutate e serve la guida;
- trascinare non si può: serve la guida.
Molte app (Chrome, Electron, i giochi) ignorano i clic mandati come messaggi: per questo si prova prima UI
Automation. Il tuo mouse mosso non ferma il compito (ci stai lavorando tu); Esc ×2 lo ferma sempre.
"""
import ctypes
import os
import time

WM_KEYDOWN, WM_KEYUP, WM_CHAR = 0x0100, 0x0101, 0x0102
WM_MOUSEWHEEL = 0x020A
PULSANTI = {"sinistro": (0x0201, 0x0202, 0x0001), "destro": (0x0204, 0x0205, 0x0002),
            "centrale": (0x0207, 0x0208, 0x0010)}
MODIFICATORI = {"ctrl", "alt", "win", "shift"}


class NonInSottofondo(ValueError):
    """L'azione chiesta non si può fare in sottofondo."""


def _lparam(x, y):
    return ((int(y) & 0xFFFF) << 16) | (int(x) & 0xFFFF)


def messaggi_clic(cx, cy, pulsante="sinistro", doppio=False):
    """[(msg, wparam, lparam)] per un clic in coordinate client."""
    giu, su, mk = PULSANTI.get(pulsante, PULSANTI["sinistro"])
    lp = _lparam(cx, cy)
    uno = [(giu, mk, lp), (su, 0, lp)]
    return uno * (2 if doppio else 1)


def messaggio_rotella(sx, sy, scatti):
    """WM_MOUSEWHEEL: delta nella parola alta di wparam, coordinate di schermo in lparam."""
    return WM_MOUSEWHEEL, (int(scatti) * 120 & 0xFFFF) << 16, _lparam(sx, sy)


def messaggi_tasti(combinazione, vk):
    """[(msg, wparam, lparam)] per un tasto singolo; NonInSottofondo per le scorciatoie con modificatori."""
    parti = [p for p in str(combinazione).lower().replace(" ", "").split("+") if p]
    if not parti:
        raise ValueError("nessun tasto")
    if len(parti) > 1 or parti[0] in MODIFICATORI:
        raise NonInSottofondo(f"«{combinazione}» in sottofondo non si può (Ctrl, Alt e Win non arrivano con i "
                              "messaggi): serve la guida (input_pilota = guida)")
    if parti[0] not in vk:
        raise ValueError(f"tasto sconosciuto: {parti[0]}")
    codice = vk[parti[0]]
    return [(WM_KEYDOWN, codice, 1), (WM_KEYUP, codice, 1 | (1 << 30) | (1 << 31))]


def messaggi_testo(testo):
    """WM_CHAR per ogni unità UTF-16 (emoji = due); gli a capo come Invio."""
    out = []
    for c in str(testo):
        if c == "\n":
            out.append((WM_CHAR, 0x0D, 1))
            continue
        b = c.encode("utf-16-le")
        for i in range(0, len(b), 2):
            out.append((WM_CHAR, int.from_bytes(b[i:i + 2], "little"), 1))
    return out


# ---------------------------------------------------------------- Windows
class _PUNTO(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _RETT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("flags", ctypes.c_ulong), ("hwndActive", ctypes.c_void_p),
                ("hwndFocus", ctypes.c_void_p), ("hwndCapture", ctypes.c_void_p), ("hwndMenuOwner", ctypes.c_void_p),
                ("hwndMoveSize", ctypes.c_void_p), ("hwndCaret", ctypes.c_void_p), ("rcCaret", _RETT)]


def _u():
    if os.name != "nt":
        raise NonInSottofondo("il sottofondo c'è solo su Windows")
    return ctypes.windll.user32


def _finestra_al_punto(vx, vy):
    u = _u()
    u.WindowFromPoint.restype = ctypes.c_void_p
    u.WindowFromPoint.argtypes = [_PUNTO]
    h = u.WindowFromPoint(_PUNTO(int(vx), int(vy)))
    if not h:
        raise ValueError("nessuna finestra in quel punto")
    return h


def _manda(hwnd, messaggi, pausa=0.0):
    u = _u()
    u.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    for msg, wp, lp in messaggi:
        if not u.PostMessageW(hwnd, msg, wp, lp):
            raise OSError("la finestra non accetta messaggi (forse è di un programma da amministratore)")
        if pausa:
            time.sleep(pausa)


def _uia_al_punto(vx, vy, pulsante, doppio):
    """Clic con UI Automation sull'elemento sotto il punto: testo dell'esito, o None se non c'è niente da premere."""
    if pulsante != "sinistro" or doppio:
        return None
    try:
        import uiautomation as auto
    except ImportError:
        return None
    with auto.UIAutomationInitializerInThread():
        c = auto.ControlFromPoint(int(vx), int(vy))
        for _ in range(4):
            if c is None:
                return None
            nome = (c.Name or "").strip()
            for metodo, fai, detto in (("GetInvokePattern", "Invoke", "premuto"),
                                       ("GetTogglePattern", "Toggle", "cambiato"),
                                       ("GetSelectionItemPattern", "Select", "selezionato")):
                try:
                    pat = getattr(c, metodo)()
                    if pat:
                        getattr(pat, fai)()
                        return f"{detto} «{nome}» in sottofondo (UI Automation)"
                except Exception:
                    continue
            if c.ControlTypeName in ("EditControl", "ComboBoxControl", "DocumentControl"):
                return None      # un campo: il clic come messaggio lo attiva senza portare la finestra davanti
            c = c.GetParentControl()
    return None


_bersaglio = {"hwnd": None}     # la finestra principale dell'ultimo clic: lì vanno poi testo e tasti


def _radice(h):
    u = _u()
    u.GetAncestor.restype = ctypes.c_void_p
    u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    return u.GetAncestor(h, 2) or h    # GA_ROOT


def clic(vx, vy, pulsante="sinistro", doppio=False):
    h = _finestra_al_punto(vx, vy)
    _bersaglio["hwnd"] = _radice(h)
    esito = _uia_al_punto(vx, vy, pulsante, doppio)
    if esito:
        return esito
    u = _u()
    p = _PUNTO(int(vx), int(vy))
    u.ScreenToClient(ctypes.c_void_p(h), ctypes.byref(p))
    _manda(h, messaggi_clic(p.x, p.y, pulsante, doppio), pausa=0.02)
    return f"clic {pulsante}{' doppio' if doppio else ''} in sottofondo in ({vx},{vy})"


def scorri(vx, vy, scatti):
    _manda(_finestra_al_punto(vx, vy), [messaggio_rotella(vx, vy, scatti)])
    return f"scorso di {scatti} in sottofondo"


def _focus():
    """Dove mandare testo e tasti: il controllo con il focus nella finestra dell'ultimo clic in sottofondo (se no in
    quella davanti). Così mentre tu scrivi in un'altra app il testo non finisce lì."""
    u = _u()
    u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    finestra = _bersaglio["hwnd"] if _bersaglio["hwnd"] and u.IsWindow(ctypes.c_void_p(_bersaglio["hwnd"])) \
        else u.GetForegroundWindow()
    tid = u.GetWindowThreadProcessId(finestra, None)
    info = _GUITHREADINFO()
    info.cbSize = ctypes.sizeof(_GUITHREADINFO)
    if u.GetGUIThreadInfo(tid, ctypes.byref(info)) and info.hwndFocus:
        return info.hwndFocus
    return finestra


def tasti(combinazione, vk):
    _manda(_focus(), messaggi_tasti(combinazione, vk), pausa=0.01)
    return f"premuto {combinazione} in sottofondo"


def scrivi(testo):
    _manda(_focus(), messaggi_testo(testo))
    return f"scritto in sottofondo: {len(testo)} caratteri"
