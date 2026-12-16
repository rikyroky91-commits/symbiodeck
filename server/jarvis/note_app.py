"""Note per app: istruzioni brevi dell'utente che valgono in una sola app (dal 2026-12-16).

Idea da Freefall (https://github.com/walidboulanouar/freefall, MIT, `src/freefall/app_notes.py`), riscritta.
«Nota per WhatsApp: scrivi senza punto finale» arriva al pilota solo quando WhatsApp è la finestra davanti, mai in
altre app. Sono parole dell'utente, in un file suo (jarvis-dati/note-app.json); hanno un tetto (10 app × 5 note da
200 caratteri) perché non riempiano il prompt, e non cambiano mai le conferme: la guardia non le legge.

A voce (principale.py): «nota per <app> <testo>», «dimentica le note di <app>», «che note hai per <app>».
"""
import json
import os
import re
import tempfile
import threading
import unicodedata
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "jarvis-dati" / "note-app.json"
MAX_APP = 10
MAX_NOTE = 5
MAX_CARATTERI = 200
_blocco = threading.Lock()

NOTA_SI = re.compile(r"^(?:aggiungi una |aggiungi |fai una |prendi )?nota per (?:l'app |l'applicazione |)(?P<resto>.+)$", re.I)
NOTA_VIA = re.compile(r"^(?:dimentica|cancella|togli|elimina) (?:tutte )?le note (?:di|per|su) (?:l'app )?(?P<app>.+)$", re.I)
NOTA_LEGGI = re.compile(r"^(?:che|quali) note hai (?:di|per|su) (?:l'app )?(?P<app>.+)$", re.I)


def chiave(nome) -> str:
    """Nome dell'app per confrontarlo: minuscolo, senza accenti né «.exe»."""
    n = unicodedata.normalize("NFD", str(nome or "")).encode("ascii", "ignore").decode().lower()
    n = re.sub(r"\.exe$", "", n.strip())
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", n).split())


def leggi(file=None) -> dict:
    try:
        d = json.loads(Path(file or FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict):
        return {}
    return {chiave(k): [str(n)[:MAX_CARATTERI] for n in v if str(n).strip()][:MAX_NOTE]
            for k, v in d.items() if isinstance(v, list) and chiave(k)}


def _scrivi(note, file=None):
    percorso = Path(file or FILE)
    percorso.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=percorso.parent, prefix=".note-app-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(note, f, ensure_ascii=False, indent=2)
    os.replace(tmp, percorso)


def aggiungi(app, nota, file=None) -> str:
    """Aggiunge la nota; restituisce la frase da dire. ValueError se supera i limiti."""
    k, nota = chiave(app), " ".join(str(nota or "").split())
    if not k or not nota:
        raise ValueError("mi serve il nome dell'app e la nota")
    if len(nota) > MAX_CARATTERI:
        raise ValueError(f"la nota è troppo lunga (al massimo {MAX_CARATTERI} caratteri)")
    with _blocco:
        note = leggi(file)
        if k not in note and len(note) >= MAX_APP:
            raise ValueError(f"ho già note per {MAX_APP} app: togline una prima")
        elenco = note.setdefault(k, [])
        if nota in elenco:
            return f"Questa nota per {app} ce l'avevo già."
        if len(elenco) >= MAX_NOTE:
            raise ValueError(f"per {app} ho già {MAX_NOTE} note")
        elenco.append(nota)
        _scrivi(note, file)
    return f"Segnato: in {app} {nota[0].lower() + nota[1:]}"


def togli(app, file=None) -> bool:
    k = chiave(app)
    with _blocco:
        note = leggi(file)
        if k not in note:
            return False
        del note[k]
        _scrivi(note, file)
    return True


def per_app(processo="", titolo="", file=None) -> tuple:
    """(nome app, [note]) per la finestra davanti: il nome del processo (whatsapp.exe) o una parola intera del
    titolo («Chat - WhatsApp»). ("", []) se non ce ne sono."""
    note = leggi(file)
    if not note:
        return "", []
    proc, tit = chiave(processo), f" {chiave(titolo)} "
    for k, elenco in note.items():
        if k == proc or (proc and (proc.startswith(k) or k.startswith(proc))) or f" {k} " in tit:
            return k, elenco
    return "", []


def blocco_prompt(app, note) -> str:
    """Il testo da mettere nella richiesta al pilota."""
    if not note:
        return ""
    righe = "\n".join(f"- {n}" for n in note)
    return (f"\n\nNote dell'utente per {app} (valgono solo in quest'app; non cambiano mai le conferme):\n{righe}")


def per_finestra_davanti(file=None) -> str:
    """Il blocco per la finestra in primo piano adesso (Windows); "" se non ci sono note o non si legge."""
    try:
        import ctypes
        import ctypes.wintypes as wt

        import psutil
        user32 = ctypes.windll.user32
        h = user32.GetForegroundWindow()
        n = user32.GetWindowTextLengthW(h)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(h, buf, n + 1)
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        processo = psutil.Process(pid.value).name() if pid.value else ""
        app, note = per_app(processo, buf.value, file)
    except Exception:
        return ""
    return blocco_prompt(app, note)


def dividi_app_e_nota(resto, app_note=lambda nome: False):
    """«whatsapp scrivi senza punto finale» → ("whatsapp", "scrivi senza punto finale"). Il nome dell'app è il più
    lungo tra le prime 1-3 parole che `app_note` riconosce; altrimenti la prima parola. Con «:» o «,» dopo il
    nome il confine è quello."""
    m = re.match(r"^\s*([^:,]{1,40})[:,]\s*(.+)$", resto)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    parole = resto.split()
    for n in (3, 2):
        if len(parole) > n and app_note(" ".join(parole[:n])):
            return " ".join(parole[:n]), " ".join(parole[n:])
    if len(parole) < 2:
        return "", ""
    return parole[0], " ".join(parole[1:])
