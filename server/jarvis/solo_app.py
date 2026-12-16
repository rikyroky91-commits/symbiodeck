"""Schermo condiviso con il modello: tutto o una sola app (dal 2026-12-16).

Idea da Freefall (https://github.com/walidboulanouar/freefall, MIT, «Private mode»: `privacy.py` e la maschera dei
fotogrammi del client), riscritta per Windows. Con l'impostazione `schermo_condiviso` = "app", a ogni compito del
pilota Jarvis segna il processo della finestra che era davanti (quella su cui hai chiesto di lavorare) nel file
jarvis-dati/solo-app.txt. Finché il compito dura:
- nei fotogrammi e negli screenshot tutto quello che sta fuori dalle finestre di quel processo è nero;
- clic, trascinamenti e rotellina fuori da quelle finestre sono rifiutati, come tasti e testo se davanti c'è
  un'altra app;
- UI Automation legge solo quell'app (`controlli`, `finestre`, `trova`).
Il file lo leggono anche i server MCP avviati da Claude Code (stesso PC), così vale per tutti i motori. Alla fine
del compito il file si svuota.
"""
import ctypes
import os
from pathlib import Path

FILE_PREDEFINITO = Path(__file__).resolve().parent.parent / "jarvis-dati" / "solo-app.txt"


class FuoriApp(ValueError):
    """Azione fuori dall'app condivisa."""


def _file():
    return Path(os.environ.get("JARVIS_SOLO_APP") or FILE_PREDEFINITO)


def imposta(pid, file=None):
    """Condivide solo il processo `pid` (None o 0 = tutto lo schermo)."""
    f = Path(file) if file else _file()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(str(int(pid)) if pid else "", encoding="utf-8")
    except OSError:
        pass


def pid_attivo(file=None):
    try:
        testo = (Path(file) if file else _file()).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return int(testo) if testo.isdigit() and int(testo) > 0 else None


def maschera(img, zona, rettangoli):
    """Copia di `img` (che ritrae `zona` dello schermo) nera fuori dai `rettangoli` (left, top, right, bottom in
    pixel veri). Senza rettangoli visibili l'immagine è tutta nera."""
    from PIL import Image
    sx = img.width / max(1, zona["width"])
    sy = img.height / max(1, zona["height"])
    nera = Image.new(img.mode, img.size, 0)
    for l, t, r, b in rettangoli:
        x0 = max(0, round((l - zona["left"]) * sx))
        y0 = max(0, round((t - zona["top"]) * sy))
        x1 = min(img.width, round((r - zona["left"]) * sx))
        y1 = min(img.height, round((b - zona["top"]) * sy))
        if x1 > x0 and y1 > y0:
            nera.paste(img.crop((x0, y0, x1, y1)), (x0, y0))
    return nera


def dentro(x, y, rettangoli) -> bool:
    return any(l <= x < r and t <= y < b for l, t, r, b in rettangoli)


# ---------------------------------------------------------------- Windows
def _user32():
    return ctypes.windll.user32 if os.name == "nt" else None


def pid_finestra(hwnd) -> int:
    u = _user32()
    if u is None or not hwnd:
        return 0
    pid = ctypes.c_ulong()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def pid_davanti() -> int:
    u = _user32()
    return pid_finestra(u.GetForegroundWindow()) if u is not None else 0


def rettangoli(pid):
    """Rettangoli delle finestre visibili (non ridotte a icona) del processo `pid`, in pixel veri."""
    u = _user32()
    if u is None or not pid:
        return []
    out = []
    PROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long),
                    ("bottom", ctypes.c_long)]

    def visita(hwnd, _):
        if u.IsWindowVisible(hwnd) and not u.IsIconic(hwnd) and pid_finestra(hwnd) == pid:
            r = RECT()
            if u.GetWindowRect(hwnd, ctypes.byref(r)) and r.right > r.left and r.bottom > r.top:
                out.append((r.left, r.top, r.right, r.bottom))
        return True

    u.EnumWindows(PROC(visita), 0)
    return out


def applica(img, zona):
    """La cattura com'è (tutto lo schermo condiviso) o mascherata sull'app condivisa."""
    pid = pid_attivo()
    if pid is None or img is None:
        return img
    return maschera(img, zona, rettangoli(pid))


def controlla_punto(vx, vy):
    """FuoriApp se (vx, vy) in pixel veri sta fuori dall'app condivisa."""
    pid = pid_attivo()
    if pid is not None and not dentro(vx, vy, rettangoli(pid)):
        raise FuoriApp("quel punto è fuori dall'app che mi hai fatto usare (modalità una sola app): non lo tocco")


def controlla_davanti():
    """FuoriApp se tasti o testo andrebbero a un'app diversa da quella condivisa."""
    pid = pid_attivo()
    if pid is not None and pid_davanti() != pid:
        raise FuoriApp("davanti c'è un'altra app (modalità una sola app): non scrivo e non premo tasti lì")


def processo_ammesso(pid_finestra_letta) -> bool:
    pid = pid_attivo()
    return pid is None or pid_finestra_letta == pid
