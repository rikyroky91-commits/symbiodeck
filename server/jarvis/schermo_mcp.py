"""Server MCP "schermo" per il Claude Code e il Pilota di Jarvis: vedere lo schermo e usare mouse e tastiera.

Strumenti: schermi, screenshot (anche di una zona o della sola finestra attiva), clic, trascina, scorri, scrivi,
tasti, passi (più azioni in una chiamata), finestre, porta_davanti, controlli / usa_controllo (UI Automation:
idea presa da JARVIS-VORNEX, github.com/VORNEX-01/JARVIS-VORNEX), annota e pulisci_annotazioni (sovrimpressione
trasparente esclusa dalla cattura). Tutte le azioni hanno `guarda=True` per restituire subito lo screenshot
aggiornato (o i controlli UIA) senza sprecare un turno extra, e rilevano se l'utente sposta il mouse per riprendere
il controllo (PRESA_CONTROLLO_UTENTE).

Lo avvia Claude Code (vedi esecutore.py / pilota.py, --mcp-config):  python schermo_mcp.py
"""
import ctypes
import ctypes.wintypes as wt
import io
import json
import math
import os
import queue
import re
import socket
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import webbrowser

import mss
from mcp.server.mcpserver import Image, MCPServer
from PIL import Image as PILImage
from PIL import ImageChops, ImageStat

if not __package__:
    # Avviato come script da Claude Code (--mcp-config): si dichiara parte del pacchetto `jarvis`, se no gli import
    # relativi dentro le funzioni falliscono (controlla_finestra e annulla_azione non hanno mai funzionato così:
    # «attempted relative import with no known parent package», trovato il 2026-12-25)
    import sys as _sys
    _qui = os.path.dirname(os.path.abspath(__file__))
    _sys.path[:] = [p for p in _sys.path if os.path.abspath(p or ".") != _qui]   # `jarvis/` non copra altri moduli
    _sys.path.insert(0, os.path.dirname(_qui))
    __package__ = "jarvis"
    import jarvis  # noqa: F401
from . import rischio, sicurezza, siti, solo_app, sottofondo


def _in_sottofondo() -> bool:
    """Impostazione input_pilota = "sottofondo" (sottofondo.py): niente mouse né tastiera veri."""
    return os.environ.get("JARVIS_INPUT_PILOTA", "guida") == "sottofondo"

user32 = ctypes.windll.user32 if os.name == "nt" else None
if user32 is not None:
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # pixel veri su tutti i monitor
    except (AttributeError, OSError):
        pass

LATO_MASSIMO = 1568   # lato lungo dell'immagine piena
LATO_RAPIDO = 1024    # lato lungo per auto-verifica rapida (guarda=True)
QUALITA_RAPIDA = 72
MAX_PASSI = 25
SOGLIA_PRESA_MOUSE = 80

_ultima = {"sinistra": 0, "alto": 0, "scala": 1.0, "scala_y": None, "larghezza": 0, "altezza": 0, "schermo": 1}
_ultima_pos_jarvis = {"xy": None, "ts": 0.0}

_VELOCITA = {
    "prudente": {"anteprima": 0.28, "settle_ms": 450, "intervallo_ms": 70, "pausa_clic": 0.04},
    "normale": {"anteprima": 0.12, "settle_ms": 350, "intervallo_ms": 60, "pausa_clic": 0.025},
    "razzo": {"anteprima": 0.0, "settle_ms": 160, "intervallo_ms": 45, "pausa_clic": 0.015},
}


class PresaControlloUtente(RuntimeError):
    """L'utente ha spostato il mouse manualmente durante il controllo di Jarvis."""


class FrenoUtente(PresaControlloUtente):
    """Freno tirato (doppio Esc, STOP sulla pillola, «fermati») mentre un'azione lunga era a metà. È una presa di
    controllo: chi chiama si ferma e non riprova, come quando l'utente muove il mouse."""


# Freno delle azioni lunghe (2026-12-17): raffiche, sequenze di tasti, tasti tenuti, percorsi e attese potevano
# durare minuti senza sentire lo stop, che fermava il pilota solo all'azione dopo. Il pilota nello stesso processo
# chiama frena(); il server MCP di Claude Code legge la data del file JARVIS_FRENO, che Jarvis tocca quando ferma.
_freno = {"ts": 0.0}


def frena():
    """Ferma le azioni lunghe in corso (il pilota nello stesso processo la chiama quando viene interrotto)."""
    _freno["ts"] = time.time()


def _freno_tirato(dal: float) -> bool:
    """True se il freno è stato tirato da `dal` (time.time() dell'inizio dell'azione) in poi."""
    if _freno["ts"] >= dal:
        return True
    percorso = os.environ.get("JARVIS_FRENO", "")
    if not percorso:
        return False
    try:
        return os.stat(percorso).st_mtime >= dal
    except OSError:
        return False


def _controlla_freno(dal: float):
    if _freno_tirato(dal):
        raise FrenoUtente("PRESA_CONTROLLO_UTENTE: freno tirato (Esc o STOP), mi fermo subito e lascio il controllo.")


def _attendi_con_freno(secondi: float, dal: float, controlla_presa: bool = False):
    """time.sleep che si interrompe col freno (e, se chiesto, con la presa del mouse) ogni 50 ms al massimo."""
    fine = time.monotonic() + max(0.0, secondi)
    while True:
        _controlla_freno(dal)
        if controlla_presa:
            _controlla_presa_mouse()
        resta = fine - time.monotonic()
        if resta <= 0:
            return
        time.sleep(min(0.05, resta))


def _velocita():
    nome = os.environ.get("JARVIS_VELOCITA_PILOTA", "normale").strip().lower()
    return _VELOCITA.get(nome, _VELOCITA["normale"])


def _lato_schermo(predefinito=LATO_MASSIMO):
    try:
        val = int(os.environ.get("JARVIS_LATO_SCHERMO", "") or 0)
        if 320 <= val <= 4096:
            return val
    except ValueError:
        pass
    return predefinito


class Sguardi:
    """Quante volte di fila si guarda senza fare niente. Il 2026-12-25 «vai su Reddit a cercare Samsung DeX» è diventato
    tre minuti di screenshot, controlli e scorrimenti sulla stessa pagina: dopo un po' lo si dice all'esecutore, che
    conclude con quello che ha invece di continuare a guardare. Conta solo nel server MCP (l'esecutore): il pilota ha già
    la sua guardia (guardia_piano.py)."""
    SOGLIA = 4
    PAUSA_S = 90.0            # fermo così a lungo: è un altro compito, si ricomincia

    def __init__(self, ora=time.monotonic):
        self.attivo, self._ora, self._n, self._quando = False, ora, 0, 0.0

    def agito(self):
        self._n = 0

    def nota(self) -> str:
        """Conta uno sguardo; dalla soglia in poi restituisce la riga da aggiungere alla risposta."""
        ora = self._ora()
        self._n = self._n + 1 if ora - self._quando <= self.PAUSA_S else 1
        self._quando = ora
        if not self.attivo or self._n < self.SOGLIA:
            return ""
        return (f"\n[Hai guardato {self._n} volte di fila senza agire. Se la pagina o la finestra chiesta è già aperta il "
                "compito è finito: fermati e rispondi con quello che hai visto. Se no fai un'azione diversa o chiedi "
                "all'utente. Non aprire altre pagine per rileggere le stesse cose.]")


_sguardi = Sguardi()


def _notifica_overlay(payload: dict):
    """Invia un messaggio UDP non bloccante a sovrimpressione.py (se configurato)."""
    try:
        porta = int(os.environ.get("JARVIS_OVERLAY_PORTA", "") or 0)
    except ValueError:
        return
    token = os.environ.get("JARVIS_OVERLAY_TOKEN", "")
    if porta <= 0 or not token or not isinstance(payload, dict):
        return
    msg = dict(payload)
    msg["token"] = token
    raw = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    if len(raw) > 8192:
        if isinstance(msg.get("forme"), list):
            msg["forme"] = msg["forme"][:12]
        if isinstance(msg.get("testo"), str):
            msg["testo"] = msg["testo"][:200]
        raw = json.dumps(msg, ensure_ascii=False).encode("utf-8")[:8192]
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            sock.sendto(raw, ("127.0.0.1", porta))
    except OSError:
        pass


def rileva_presa_controllo(atteso, attuale, soglia=SOGLIA_PRESA_MOUSE) -> bool:
    """True se il cursore reale si è spostato oltre `soglia` pixel dall'ultima posizione impostata da Jarvis."""
    if not atteso or not attuale:
        return False
    return math.hypot(attuale[0] - atteso[0], attuale[1] - atteso[1]) > soglia


class RilevatorePresa:
    """Mouse FISICO mosso o cliccato dall'utente (Raw Input, mouse_vero.py), non la posizione del cursore.

    Prima si confrontava il cursore con l'ultimo punto dove l'aveva messo Jarvis (soglia 80 px, ricordo di 12 s anche
    tra un comando e l'altro): il 2026-12-16 alle 08:15 il pilota si è fermato per «mouse spostato» dopo il primo
    clic su Firefox senza che si sapesse se l'utente l'avesse toccato. Raw Input vede solo i dispositivi veri
    (SetCursorPos, SendInput e lo streaming da Apollo arrivano senza dispositivo e non contano): niente falsi allarmi
    da DPI, finestre che si spostano o posizioni vecchie. Conta uno spostamento di almeno `soglia` (circa pixel)
    in `finestra` secondi con almeno `min_eventi` eventi (un sensore che trema dà 1-2 conteggi isolati), o un clic
    o la rotellina. Vale solo quello che succede dopo `azzera()` (inizio del compito).

    Tolleranza «assistiva» (dal 2026-12-16, idea da Freefall, MIT): con un controller, un visore o un puntatore che
    trema la deriva lenta non conta; contano solo uno spostamento deciso (TOLLERANZE["assistiva"]) e i clic."""

    TOLLERANZE = {"normale": (35, 0.30, 3), "assistiva": (260, 0.50, 6)}

    def __init__(self, soglia=35, finestra=0.30, min_eventi=3, orologio=time.monotonic):
        self.soglia = soglia
        self.finestra = finestra
        self.min_eventi = min_eventi
        self.orologio = orologio
        self.attivo = False          # il thread di Raw Input è partito e riceve
        self._eventi = []            # (ora, |dx|+|dy|)
        self._presa_ts = 0.0
        self._riferimento = 0.0

    def movimento(self, dx, dy, clic=False):
        ora = self.orologio()
        if clic:
            self._presa_ts = ora
            return
        self._eventi = [e for e in self._eventi if ora - e[0] <= self.finestra] + [(ora, abs(dx) + abs(dy))]
        if len(self._eventi) >= self.min_eventi and sum(e[1] for e in self._eventi) >= self.soglia:
            self._presa_ts = ora

    def azzera(self, ora=None):
        self._riferimento = self.orologio() if ora is None else ora
        self._eventi = []

    def imposta_tolleranza(self, nome):
        self.soglia, self.finestra, self.min_eventi = self.TOLLERANZE.get(str(nome or "normale"),
                                                                          self.TOLLERANZE["normale"])

    def riferimento_almeno(self, ts):
        """Il compito è iniziato a `ts` (monotonic): quello che è successo prima non conta."""
        if ts > self._riferimento:
            self.azzera(ts)

    def presa(self) -> bool:
        return self._presa_ts > self._riferimento


_presa = RilevatorePresa()
_presa_avviata = {"fatto": False}


def _avvia_mouse_fisico():
    """Thread di Raw Input sul mouse fisico, una volta per processo (Jarvis o server MCP). Se non parte resta il
    controllo della posizione del cursore."""
    if _presa_avviata["fatto"] or user32 is None:
        return
    _presa_avviata["fatto"] = True
    try:
        import sys
        cartella_server = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if cartella_server not in sys.path:
            sys.path.append(cartella_server)
        import mouse_vero

        def mosso(dx, dy, clic):
            _presa.attivo = True
            _presa.movimento(dx, dy, clic)

        def pronto():
            _presa.attivo = True     # registrato: anche senza movimenti, i controlli passano da qui

        # attivo solo a registrazione riuscita: se Raw Input non parte resta il confronto della posizione del
        # cursore (prima diventava attivo comunque, e la presa del mouse spariva senza dirlo)
        mouse_vero.avvia(lambda: None, log=lambda *a: None, movimento=mosso, classe_nome="JarvisPresaMouse",
                         pronto=pronto)
    except Exception:
        _presa.attivo = False


def azzera_presa_mouse():
    """Inizio (o fine) di un compito: dimentica la posizione e i movimenti di prima. Senza, una posizione ricordata
    fino a 12 s dal comando precedente poteva fermare subito quello nuovo."""
    _ultima_pos_jarvis.update(xy=None, ts=0.0)
    _presa.azzera()
    _avvia_mouse_fisico()


def _inizio_compito_esterno() -> float:
    """Server MCP avviato da Claude Code: Jarvis tocca il file JARVIS_INIZIO_COMPITO a ogni compito nuovo. Restituisce
    quel momento in tempo monotonic (0 se non c'è)."""
    percorso = os.environ.get("JARVIS_INIZIO_COMPITO", "")
    if not percorso:
        return 0.0
    try:
        eta = time.time() - os.stat(percorso).st_mtime
    except OSError:
        return 0.0
    return time.monotonic() - max(0.0, eta)


def _controlla_presa_mouse():
    if os.environ.get("JARVIS_PRESA_MOUSE", "1") == "0" or user32 is None or _in_sottofondo():
        return   # in sottofondo il mouse resta tuo: muoverlo non ferma il compito (Esc ×2 sì)
    _avvia_mouse_fisico()
    _presa.imposta_tolleranza(os.environ.get("JARVIS_TOLLERANZA_PUNTATORE", "normale"))
    ts = _ultima_pos_jarvis.get("ts", 0.0)
    ora = time.monotonic()
    if not ts or ora - ts >= 12.0:
        _presa.azzera(ora)   # Jarvis non stava guidando il mouse: si comincia a contare da adesso
        return
    _presa.riferimento_almeno(_inizio_compito_esterno())
    if _presa.attivo:
        presa = _presa.presa()
    else:   # niente Raw Input: confronto della posizione del cursore come prima
        xy = _ultima_pos_jarvis.get("xy")
        pt = wt.POINT()
        presa = bool(xy and user32.GetCursorPos(ctypes.byref(pt)) and rileva_presa_controllo(xy, (pt.x, pt.y)))
    if presa:
        _ultima_pos_jarvis.update(xy=None, ts=0.0)
        _presa.azzera()
        _notifica_overlay({"tipo": "presa_controllo"})
        raise PresaControlloUtente(
            "PRESA_CONTROLLO_UTENTE: l'utente ha spostato il mouse, mi fermo subito e lascio il controllo."
        )


def differenza_immagini(img_a, img_b) -> float:
    """Differenza media (0..255) tra due immagini PIL su griglia 64x36 in scala di grigi."""
    a = img_a.convert("L").resize((64, 36), PILImage.BILINEAR)
    b = img_b.convert("L").resize((64, 36), PILImage.BILINEAR)
    diff = ImageChops.difference(a, b)
    return float(ImageStat.Stat(diff).mean[0])


server = MCPServer("schermo", instructions=(
    "Vedere e controllare lo schermo del PC Windows. Fai uno screenshot prima di cliccare: le coordinate di clic, "
    "trascina, scorri e annota sono in pixel dell'ULTIMO screenshot. Le azioni (clic, trascina, scorri, scrivi, "
    "tasti, passi, usa_controllo) hanno guarda=True di default e restituiscono già lo screenshot aggiornato (o i "
    "controlli UIA aggiornati) del risultato: non fare un screenshot extra se quello ti basta. Usa `passi` per "
    "eseguire più azioni prevedibili in una sola chiamata. Usa `annota` per evidenziare elementi sullo schermo "
    "senza cliccare. Per app normali di Windows (Esplora file, Impostazioni, Blocco note, Office) prova prima "
    "controlli + usa_controllo. Se ricevi PRESA_CONTROLLO_UTENTE fermati subito."))


# ---------------------------------------------------------------- schermo
def _monitor(numero):
    with mss.mss() as m:
        monitor = m.monitors
        if not 1 <= numero < len(monitor):
            raise ValueError(f"schermo {numero} inesistente: ce ne sono {len(monitor) - 1}")
        return monitor[numero]


def _zona_monitor(numero=1):
    s = _monitor(numero)
    return {"left": s["left"], "top": s["top"], "width": s["width"], "height": s["height"]}


def _zona_ultima():
    if _ultima["larghezza"] > 0 and _ultima["altezza"] > 0:
        s = _ultima["scala"] or 1.0
        sy = _ultima.get("scala_y") or s
        return {
            "left": int(_ultima["sinistra"]),
            "top": int(_ultima["alto"]),
            "width": max(8, int(round(_ultima["larghezza"] / s))),
            "height": max(8, int(round(_ultima["altezza"] / sy))),
        }
    return _zona_monitor(_ultima.get("schermo", 1) or 1)


def _attendi_assestamento(zona, massimo_ms=350, intervallo_ms=60):
    """Attende brevemente che lo schermo si assesti dopo un'azione e restituisce l'ultima cattura PIL."""
    scadenza = time.monotonic() + max(0, massimo_ms) / 1000.0
    intervallo = max(20, intervallo_ms) / 1000.0
    with mss.mss() as m:
        grezza = m.grab(zona)
        prec = PILImage.frombytes("RGB", grezza.size, grezza.bgra, "raw", "BGRX")
        cambiato = False
        while time.monotonic() < scadenza:
            time.sleep(intervallo)
            grezza = m.grab(zona)
            curr = PILImage.frombytes("RGB", grezza.size, grezza.bgra, "raw", "BGRX")
            diff = differenza_immagini(prec, curr)
            if diff >= 2.0:
                cambiato = True
            elif cambiato:
                return curr
            prec = curr
        return prec


def _cattura_jpeg(zona, lato_max=LATO_MASSIMO, qualita=80, img=None):
    if img is None:
        with mss.mss() as m:
            grezza = m.grab(zona)
        img = PILImage.frombytes("RGB", grezza.size, grezza.bgra, "raw", "BGRX")
    img = solo_app.applica(img, zona)   # modalità una sola app: il resto dello schermo è nero
    scala = min(1.0 if zona["width"] >= 600 else 2.0, lato_max / max(1, img.width, img.height))
    if scala != 1.0:
        img = img.resize((max(1, int(img.width * scala)), max(1, int(img.height * scala))), PILImage.LANCZOS)
    _ultima.update(sinistra=zona["left"], alto=zona["top"], scala=scala, scala_y=None, larghezza=img.width,
                   altezza=img.height)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=qualita)
    return buf.getvalue(), img.width, img.height, scala


def _risposta_con_guarda(esito: str, guarda: bool, schermata_fn=None):
    if not guarda:
        return esito
    if schermata_fn is not None:
        jpeg, w, h = schermata_fn()
    else:
        vel = _velocita()
        zona = _zona_ultima()
        img = _attendi_assestamento(zona, vel["settle_ms"], vel["intervallo_ms"])
        lato = min(LATO_RAPIDO, _lato_schermo(LATO_RAPIDO))
        jpeg, w, h, _ = _cattura_jpeg(zona, lato_max=lato, qualita=QUALITA_RAPIDA, img=img)
    return [Image(data=jpeg, format="jpeg"),
            f"{esito} — Immagine {w}x{h} (coordinate per il prossimo passo)."]


@server.tool()
def schermi() -> str:
    """Elenca i monitor collegati (numero, risoluzione, posizione). Il numero 1 è il principale."""
    with mss.mss() as m:
        righe = [f"{i}: {s['width']}x{s['height']} in ({s['left']},{s['top']})" for i, s in enumerate(m.monitors) if i]
    return "\n".join(righe)


@server.tool()
def screenshot(schermo: int = 1, x0: int = -1, y0: int = -1, x1: int = -1, y1: int = -1,
               finestra_attiva: bool = False) -> list:
    """Fotografa uno schermo (1 = principale). Con x0,y0,x1,y1 (coordinate dell'ultimo screenshot) fotografa solo
    quella zona, ingrandita. Con finestra_attiva=True fotografa solo la finestra in primo piano."""
    zona = None
    if finestra_attiva and user32 is not None:
        hwnd = user32.GetForegroundWindow()
        rect = wt.RECT()
        if hwnd and user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w >= 20 and h >= 20:
                zona = {"left": rect.left, "top": rect.top, "width": w, "height": h}
    if zona is None:
        zona = _zona_monitor(schermo)
        _ultima["schermo"] = schermo
    if min(x0, y0, x1, y1) >= 0 and x1 > x0 and y1 > y0:
        rx0, ry0 = _vero(x0, y0)
        rx1, ry1 = _vero(x1, y1)
        zona = {"left": rx0, "top": ry0, "width": max(8, rx1 - rx0), "height": max(8, ry1 - ry0)}
    jpeg, w, h, _ = _cattura_jpeg(zona, lato_max=_lato_schermo(LATO_MASSIMO), qualita=80)
    return [Image(data=jpeg, format="jpeg"),
            f"Immagine {w}x{h}: usa queste coordinate per cliccare." + _sguardi.nota()]


def _vero(x, y):
    s = _ultima["scala"] or 1.0
    sy = _ultima.get("scala_y") or s   # diversa da s solo con le coordinate 0-1000 del pilota Live
    return int(round(_ultima["sinistra"] + x / s)), int(round(_ultima["alto"] + y / sy))


def usa_scala_modello(scala_modello=1000):
    """Le coordinate delle prossime azioni sono nella scala 0-scala_modello dell'ultima immagine (come le dà
    Gemini, provato il 2026-12-15: pulsante con centro (160,485) su 1024x576 → clic in (161,843)) invece che in
    pixel dell'immagine. Idempotente finché non arriva un'immagine nuova (_cattura_jpeg rimette scala_y=None)."""
    if _ultima.get("scala_y") is not None or not _ultima["larghezza"] or not _ultima["altezza"]:
        return
    s = _ultima["scala"] or 1.0
    vera_l, vera_a = _ultima["larghezza"] / s, _ultima["altezza"] / s
    _ultima.update(scala=scala_modello / vera_l, scala_y=scala_modello / vera_a,
                   larghezza=scala_modello, altezza=scala_modello)


def allinea_riferimento(sinistra, alto, scala, larghezza, altezza, schermo=1, scala_y=None):
    """Le coordinate delle prossime azioni sono pixel di un'immagine vista altrove (il fotogramma del flusso del
    pilota Live), non dell'ultimo screenshot di questo modulo. Senza, il primo clic usa la scala 1.0: su un 4K il
    punto (512,300) di un fotogramma da 1024 px finiva in (512,300) invece che in (1920,1125)."""
    _ultima.update(sinistra=int(sinistra), alto=int(alto), scala=float(scala) or 1.0,
                   scala_y=float(scala_y) if scala_y else None,
                   larghezza=int(larghezza), altezza=int(altezza), schermo=int(schermo))


# ---------------------------------------------------------------- clic irreversibili (come «Send» nella demo Gmail)
# Prima del clic si legge con UI Automation il pulsante sotto il punto: se è Invia, Elimina, Paga... si chiede conferma
# a voce come per gli altri comandi irreversibili. Qui e non in guardia.py: l'hook di Claude Code vede le coordinate
# del modello ma non la scala dell'ultimo screenshot (vive in questo processo), quindi non saprebbe dove si clicca.
# Le parole e la pulizia del testo (invisibili, lettere sosia) stanno in rischio.py; dal 2026-12-16 conta anche il
# testo del dialogo attorno al pulsante («OK» in «Eliminare definitivamente 5 file?»), idea da Freefall (MIT).
_PAROLE_RISCHIO = rischio.PAROLE_RISCHIO
_TIPI_AZIONABILI = {"ButtonControl", "SplitButtonControl", "MenuItemControl", "HyperlinkControl"}
ATTESA_ETICHETTA = 0.25   # oltre, il clic parte senza controllo (app senza UI Automation, giochi, canvas)


def _senza_accenti(testo: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", testo) if unicodedata.category(c) != "Mn")


def rischio_etichetta(etichetta: str):
    """La parola a rischio nell'etichetta di un pulsante (es. «invia»), o None. Solo etichette brevi: un paragrafo
    che contiene «send» non è un pulsante."""
    return rischio.rischio_etichetta(etichetta)


UIA_IS_DIALOG = 30174          # UIA_IsDialogPropertyId (Windows 10 1703+)
MAX_TESTI_DIALOGO = 40


def _e_dialogo(c) -> bool:
    """Una finestra di dialogo: proprietà IsDialog di UIA, o la classe dei dialoghi Win32 (#32770)."""
    try:
        if c.GetPropertyValue(UIA_IS_DIALOG):
            return True
    except Exception:
        pass
    try:
        return c.ControlTypeName == "WindowControl" and c.ClassName == "#32770"
    except Exception:
        return False


def testo_dialogo(c, profondita=3) -> str:
    """Titolo e testi del dialogo che contiene `c` (risalendo al massimo 8 livelli), "" se non è in un dialogo."""
    finestra = c
    for _ in range(8):
        if finestra is None:
            return ""
        if _e_dialogo(finestra):
            break
        try:
            finestra = finestra.GetParentControl()
        except Exception:     # elemento sparito, o un controllo che non sa risalire: niente dialogo
            return ""
    else:
        return ""
    if finestra is None:
        return ""
    testi = [(finestra.Name or "").strip()]

    def raccogli(nodo, livello):
        if livello > profondita or len(testi) > MAX_TESTI_DIALOGO:
            return
        for figlio in nodo.GetChildren():
            if figlio.ControlTypeName in ("TextControl", "DocumentControl") and (figlio.Name or "").strip():
                testi.append(figlio.Name.strip())
            raccogli(figlio, livello + 1)

    try:
        raccogli(finestra, 1)
    except Exception:
        pass
    return " · ".join(t for t in testi if t)[:rischio.MAX_DIALOGO]


def _nome_al_punto(auto, x, y, con_dialogo=False):
    """Nome del primo pulsante, voce di menu o collegamento sotto (x, y) risalendo al massimo 3 livelli (il testo
    dentro un pulsante è un elemento a sé). Vuoto se non è un elemento cliccabile con un nome. Con con_dialogo=True
    restituisce (nome, testo del dialogo attorno)."""
    c = auto.ControlFromPoint(int(x), int(y))
    for _ in range(4):
        if c is None:
            break
        if c.ControlTypeName in _TIPI_AZIONABILI:
            nome = (c.Name or "").strip()
            if not con_dialogo:
                return nome
            # il testo del dialogo serve solo se il nome da solo non basta già a chiedere
            return nome, ("" if rischio.rischio_etichetta(nome) else testo_dialogo(c))
        c = c.GetParentControl()
    return ("", "") if con_dialogo else ""


class _LettoreUIA:
    """Un thread COM sempre pronto per ElementFromPoint (inizializzarlo a ogni clic costerebbe decine di ms)."""

    def __init__(self):
        self._coda = queue.Queue()
        self._thread = None

    def _ciclo(self):
        auto = _uia()
        with auto.UIAutomationInitializerInThread():
            while True:
                x, y, risposta, scadenza = self._coda.get()
                if time.monotonic() > scadenza:      # richiesta già scaduta (UIA era bloccata): si salta
                    continue
                try:
                    risposta["testo"], risposta["dialogo"] = _nome_al_punto(auto, x, y, con_dialogo=True)
                except Exception:
                    risposta["testo"], risposta["dialogo"] = "", ""
                risposta["ev"].set()

    def leggi(self, x, y, attesa=ATTESA_ETICHETTA, con_dialogo=False):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._ciclo, daemon=True, name="uia-clic")
            self._thread.start()
        risposta = {"ev": threading.Event(), "testo": "", "dialogo": ""}
        self._coda.put((x, y, risposta, time.monotonic() + attesa))
        if not risposta["ev"].wait(attesa):
            return ("", "") if con_dialogo else ""
        return (risposta["testo"], risposta["dialogo"]) if con_dialogo else risposta["testo"]


_lettore_uia = _LettoreUIA()


def etichetta_al_punto(vx: int, vy: int) -> str:
    """Nome del pulsante sotto il punto (pixel veri dello schermo), "" se non si legge entro ATTESA_ETICHETTA."""
    if user32 is None:
        return ""
    try:
        return _lettore_uia.leggi(vx, vy)
    except Exception:
        return ""


def contesto_al_punto(vx: int, vy: int):
    """(nome del pulsante, testo del dialogo attorno) sotto il punto; ("", "") se non si legge in tempo."""
    if user32 is None:
        return "", ""
    try:
        return _lettore_uia.leggi(vx, vy, con_dialogo=True)
    except Exception:
        return "", ""


def _chiedi_conferma_http(descrizione: str) -> bool:
    """Server MCP avviato da Claude Code: la conferma la chiede Jarvis (come guardia.chiedi_a_jarvis). Senza Jarvis
    raggiungibile: no."""
    porta = os.environ.get("JARVIS_PORTA", "")
    chiave = os.environ.get("JARVIS_INTERNO", "")
    if not porta or not chiave:
        return False
    richiesta = urllib.request.Request(
        f"http://127.0.0.1:{porta}/jarvis/interno/conferma",
        data=json.dumps({"descrizione": descrizione, "impronta": "", "sempre_ok": False, "alto": False}).encode(),
        headers={"Content-Type": "application/json", "X-Interno": chiave})
    try:
        with urllib.request.urlopen(richiesta, timeout=110) as r:
            return bool(json.loads(r.read()).get("ok"))
    except (OSError, ValueError):
        return False


# Il pilota Live (stesso processo di Jarvis) mette qui la sua funzione di conferma; None = per HTTP
conferma_clic = None


def _finestra_radice(vx: int, vy: int):
    """La finestra principale sotto il punto (0 se non si sa)."""
    if user32 is None:
        return 0
    try:
        user32.WindowFromPoint.restype = ctypes.c_void_p
        user32.WindowFromPoint.argtypes = [_PUNTO]
        h = user32.WindowFromPoint(_PUNTO(int(vx), int(vy)))
        if not h:
            return 0
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        return user32.GetAncestor(h, 2) or h
    except Exception:
        return 0


def impronta_punto(vx: int, vy: int):
    """Cosa c'è sotto il punto: (pulsante, dialogo, finestra). Una conferma vale solo per questo (dal 2026-12-16)."""
    nome, dialogo = contesto_al_punto(vx, vy)
    return nome, dialogo, _finestra_radice(vx, vy)


def bersaglio_cambiato(prima, adesso) -> str:
    """Il motivo se il bersaglio non è più quello mostrato nella richiesta di conferma, "" se è lo stesso.

    Idea da airglide (https://github.com/castor639/airglide, MIT, `ReviewPolicy.swift`, TargetFingerprint): il «sì»
    dell'utente vale per il pulsante che ha visto. Se nel frattempo (fino a 110 s) è arrivata un'altra finestra o
    il pulsante è cambiato, lo stesso clic colpirebbe altro: si richiede invece di cliccare."""
    if not prima or not adesso:
        return ""
    nome_p, dialogo_p, fin_p = prima
    nome_a, dialogo_a, fin_a = adesso
    if fin_p and fin_a and fin_p != fin_a:
        return "sotto quel punto ora c'è un'altra finestra"
    if rischio.normalizza(nome_p) != rischio.normalizza(nome_a):
        return f"il pulsante ora è «{rischio.normalizza(nome_a)[:40] or 'un altro'}»"
    if rischio.normalizza(dialogo_p)[:200] != rischio.normalizza(dialogo_a)[:200]:
        return "il dialogo è cambiato"
    return ""


def controlla_clic_rischioso(etichetta: str, chiedi=None, dialogo: str = "", ricontrolla=None):
    """Se l'etichetta (o il dialogo in cui sta il pulsante) è di un'azione irreversibile chiede conferma; ValueError
    se l'utente non la dà. `ricontrolla`: (impronta di prima, funzione che rilegge quella di adesso): dopo il sì, se
    il bersaglio è cambiato, ValueError invece del clic."""
    if os.environ.get("JARVIS_CONFERME", "irreversibili") == "mai":
        return
    descrizione = rischio.motivo_conferma(etichetta, dialogo)
    if not descrizione:
        return
    etichetta = rischio.normalizza(etichetta) or "il pulsante"
    chiedi = chiedi or conferma_clic or _chiedi_conferma_http
    _notifica_overlay({"tipo": "stato", "testo": f"Conferma: {etichetta[:30]}?", "attivita": "conferma"})
    if not chiedi(descrizione):
        raise ValueError(f"Clic su «{etichetta[:50]}» non eseguito: l'utente non l'ha confermato. Non riprovare in "
                         "altro modo; diglielo in una frase.")
    if ricontrolla:
        prima, rileggi = ricontrolla
        motivo = bersaglio_cambiato(prima, rileggi())
        if motivo:
            raise ValueError(f"Clic su «{etichetta[:50]}» non eseguito: mentre aspettavo il sì dell'utente lo schermo "
                             f"è cambiato ({motivo}). Riguarda lo schermo; se serve ancora, la conferma va richiesta.")


# ---------------------------------------------------------------- mouse
SU_GIU = {"sinistro": (0x0002, 0x0004), "destro": (0x0008, 0x0010), "centrale": (0x0020, 0x0040)}


def _sposta(x, y, attesa=0.025):
    vx, vy = _vero(x, y)
    if user32 is not None:
        user32.SetCursorPos(vx, vy)
    time.sleep(attesa)
    _ultima_pos_jarvis.update(xy=(vx, vy), ts=time.monotonic())
    return vx, vy


def _clic_interno(x: int, y: int, pulsante: str = "sinistro", doppio: bool = False) -> str:
    pulsante = _pulsante_valido(pulsante)
    _controlla_presa_mouse()
    vel = _velocita()
    vx, vy = _vero(x, y)
    solo_app.controlla_punto(vx, vy)
    if pulsante == "sinistro":
        prima = impronta_punto(vx, vy)
        controlla_clic_rischioso(prima[0], dialogo=prima[1], ricontrolla=(prima, lambda: impronta_punto(vx, vy)))
    _notifica_overlay({"tipo": "cursore", "x": vx, "y": vy, "pulsante": pulsante, "doppio": doppio})
    if _in_sottofondo():
        return sottofondo.clic(vx, vy, pulsante, doppio)
    if vel["anteprima"] > 0:
        time.sleep(vel["anteprima"])
    giu, su = SU_GIU[pulsante]
    vx, vy = _sposta(x, y, attesa=vel["pausa_clic"])
    for _ in range(2 if doppio else 1):
        user32.mouse_event(giu, 0, 0, 0, 0)
        time.sleep(0.025)
        user32.mouse_event(su, 0, 0, 0, 0)
        if doppio:
            time.sleep(0.05)
    return f"clic {pulsante}{' doppio' if doppio else ''} in ({vx},{vy})"


@server.tool()
def clic(x: int, y: int, pulsante: str = "sinistro", doppio: bool = False, guarda: bool = True):
    """Clic nel punto (x, y) dell'ultimo screenshot. pulsante: sinistro, destro o centrale.
    Con guarda=True (predefinito) restituisce subito lo screenshot aggiornato."""
    _notifica_overlay({"tipo": "stato", "testo": f"Clic ({x}, {y})", "attivita": "clicca"})
    _sguardi.agito()
    esito = _clic_interno(x, y, pulsante=pulsante, doppio=doppio)
    return _risposta_con_guarda(esito, guarda)


def _trascina_interno(x0: int, y0: int, x1: int, y1: int) -> str:
    _controlla_presa_mouse()
    if _in_sottofondo():
        raise sottofondo.NonInSottofondo("trascinare in sottofondo non si può: serve la guida (input_pilota = guida)")
    vx0, vy0 = _vero(x0, y0)
    solo_app.controlla_punto(vx0, vy0)
    solo_app.controlla_punto(*_vero(x1, y1))
    _notifica_overlay({"tipo": "cursore", "x": vx0, "y": vy0, "pulsante": "sinistro", "doppio": False})
    _sposta(x0, y0, attesa=0.03)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    try:   # il tasto si rilascia sempre: un errore a metà lasciava il sinistro premuto
        passi_n = 10
        for i in range(1, passi_n + 1):
            _sposta(x0 + (x1 - x0) * i / passi_n, y0 + (y1 - y0) * i / passi_n, attesa=0.015)
    finally:
        user32.mouse_event(0x0004, 0, 0, 0, 0)
    return "trascinato"


@server.tool()
def trascina(x0: int, y0: int, x1: int, y1: int, guarda: bool = True):
    """Trascina con il tasto sinistro da (x0,y0) a (x1,y1) (coordinate dell'ultimo screenshot)."""
    _notifica_overlay({"tipo": "stato", "testo": f"Trascino ({x0},{y0}) → ({x1},{y1})", "attivita": "clicca"})
    esito = _trascina_interno(x0, y0, x1, y1)
    return _risposta_con_guarda(esito, guarda)


def _pulsante_valido(pulsante: str) -> str:
    """Nome del pulsante del mouse o ValueError: prima un nome sconosciuto («left», «destra») diventava un clic
    sinistro senza il controllo dei pulsanti a rischio (che si fa solo per «sinistro»)."""
    nome = str(pulsante or "sinistro").strip().lower()
    if nome not in SU_GIU:
        raise ValueError(f"pulsante sconosciuto: {pulsante!r} (usa sinistro, destro o centrale)")
    return nome


def _raffica_clic_interno(x: int, y: int, conteggio: int = 10, intervallo_ms: int = 30,
                          pulsante: str = "sinistro") -> str:
    """Esegue una raffica veloce di clic sul punto (x, y) (es. Click Speed Test o clic rapidi nei giochi)."""
    pulsante = _pulsante_valido(pulsante)
    _controlla_presa_mouse()
    if _in_sottofondo():
        raise sottofondo.NonInSottofondo("raffica_clic richiede la guida attiva (input_pilota = guida)")
    dal = time.time()
    n = max(1, min(int(conteggio), 200))
    pausa_s = max(15, min(int(intervallo_ms), 500)) / 1000.0
    vx, vy = _vero(x, y)
    solo_app.controlla_punto(vx, vy)
    if pulsante == "sinistro":
        prima = impronta_punto(vx, vy)
        controlla_clic_rischioso(prima[0], dialogo=prima[1], ricontrolla=(prima, lambda: impronta_punto(vx, vy)))
    _notifica_overlay({"tipo": "cursore", "x": vx, "y": vy, "pulsante": pulsante, "doppio": False})
    _sposta(x, y, attesa=0.02)
    giu, su = SU_GIU[pulsante]
    t0 = time.monotonic()
    eseguiti = 0
    for i in range(n):
        _controlla_freno(dal)
        if i > 0 and i % 5 == 0:
            _controlla_presa_mouse()
            # il cursore è ancora di Jarvis: senza, dopo 12 s (200 clic a 500 ms) la presa non si sentiva più
            _ultima_pos_jarvis["ts"] = time.monotonic()
        user32.mouse_event(giu, 0, 0, 0, 0)
        try:
            time.sleep(0.008)
        finally:
            user32.mouse_event(su, 0, 0, 0, 0)
        eseguiti += 1
        if i + 1 < n and pausa_s > 0.008:
            _attendi_con_freno(pausa_s - 0.008, dal)
    dt = max(0.001, time.monotonic() - t0)
    return f"raffica di {eseguiti} clic in ({vx},{vy}) ({eseguiti / dt:.1f} clic/s)"


@server.tool()
def raffica_clic(x: int, y: int, conteggio: int = 10, intervallo_ms: int = 30, pulsante: str = "sinistro",
                 guarda: bool = True):
    """Esegue una raffica rapida di `conteggio` clic (1-200) sullo stesso punto (x, y) ogni `intervallo_ms` ms."""
    _notifica_overlay({"tipo": "stato", "testo": f"Raffica {conteggio} clic ({x},{y})", "attivita": "clicca"})
    esito = _raffica_clic_interno(x, y, conteggio=conteggio, intervallo_ms=intervallo_ms, pulsante=pulsante)
    return _risposta_con_guarda(esito, guarda)


def _trascina_percorso_interno(punti: list, durata_ms: int = 350, pulsante: str = "sinistro") -> str:
    """Trascina fluidamente il mouse lungo una polilinea `[[x, y], ...]` (disegno a mano libera, rotte curve)."""
    pulsante = _pulsante_valido(pulsante)
    _controlla_presa_mouse()
    dal = time.time()
    if _in_sottofondo():
        raise sottofondo.NonInSottofondo("trascina_percorso richiede la guida attiva (input_pilota = guida)")
    if not isinstance(punti, list) or len(punti) < 2 or len(punti) > 120:
        raise ValueError("punti deve essere una lista tra 2 e 120 coppie [x, y]")
    coppie = []
    for p in punti:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            raise ValueError("ogni punto del percorso deve essere [x, y]")
        coppie.append((float(p[0]), float(p[1])))
    for x, y in coppie:
        solo_app.controlla_punto(*_vero(x, y))
    dur_s = max(50, min(int(durata_ms), 5000)) / 1000.0
    giu, su = SU_GIU[pulsante]
    vx0, vy0 = _vero(*coppie[0])
    _notifica_overlay({"tipo": "cursore", "x": vx0, "y": vy0, "pulsante": pulsante, "doppio": False})
    _sposta(coppie[0][0], coppie[0][1], attesa=0.025)
    user32.mouse_event(giu, 0, 0, 0, 0)
    try:
        sub_per_seg = max(1, min(6, 48 // max(1, len(coppie) - 1)))
        tot_passi = (len(coppie) - 1) * sub_per_seg
        pausa = dur_s / max(1, tot_passi)
        for i in range(len(coppie) - 1):
            x0, y0 = coppie[i]
            x1, y1 = coppie[i + 1]
            for s in range(1, sub_per_seg + 1):
                _controlla_freno(dal)
                _controlla_presa_mouse()
                t = s / sub_per_seg
                _sposta(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, attesa=pausa)
    finally:
        user32.mouse_event(su, 0, 0, 0, 0)
    return f"tracciato percorso di {len(coppie)} punti"


@server.tool()
def trascina_percorso(punti: list, durata_ms: int = 350, pulsante: str = "sinistro", guarda: bool = True):
    """Trascina il mouse lungo una lista di punti [[x,y], ...] (per disegnare in Excalidraw/Paint o tracciare rotte)."""
    _notifica_overlay({"tipo": "stato", "testo": f"Traccio percorso ({len(punti or [])} punti)", "attivita": "clicca"})
    esito = _trascina_percorso_interno(punti, durata_ms=durata_ms, pulsante=pulsante)
    return _risposta_con_guarda(esito, guarda)


def _scorri_interno(x: int, y: int, scatti: int = -3) -> str:
    _controlla_presa_mouse()
    solo_app.controlla_punto(*_vero(x, y))
    if _in_sottofondo():
        return sottofondo.scorri(*_vero(x, y), scatti)
    _sposta(x, y, attesa=0.02)
    user32.mouse_event(0x0800, 0, 0, ctypes.c_uint32(int(scatti) * 120).value, 0)
    return f"scorso di {scatti}"


class _PUNTO(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _RETT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def _puntatore_o_centro():
    """(x, y) veri dove agire «qui»: il puntatore se sta sopra la finestra davanti, se no il centro di quella."""
    p, r = _PUNTO(), _RETT()
    user32.GetCursorPos(ctypes.byref(p))
    h = user32.GetForegroundWindow()
    if h and user32.GetWindowRect(h, ctypes.byref(r)) and r.right > r.left and r.bottom > r.top:
        if not (r.left <= p.x < r.right and r.top <= p.y < r.bottom):
            return (r.left + r.right) // 2, (r.top + r.bottom) // 2
    return p.x, p.y


def scorri_qui(scatti: int) -> str:
    """Comandi istantanei: rotellina sopra la finestra davanti (dove sta il puntatore, se ci sta sopra)."""
    vx, vy = _puntatore_o_centro()
    solo_app.controlla_punto(vx, vy)
    p = _PUNTO()
    user32.GetCursorPos(ctypes.byref(p))
    if (p.x, p.y) != (vx, vy):
        user32.SetCursorPos(vx, vy)
    _notifica_overlay({"tipo": "stato", "testo": f"Scorro ({scatti})", "attivita": "clicca"})
    user32.mouse_event(0x0800, 0, 0, ctypes.c_uint32(int(scatti) * 120).value, 0)
    return f"scorso di {scatti}"


def clic_qui(pulsante: str = "sinistro", doppio: bool = False) -> str:
    """Comandi istantanei: clic dove sta il puntatore, con lo stesso controllo dei pulsanti a rischio."""
    pulsante = _pulsante_valido(pulsante)
    p = _PUNTO()
    user32.GetCursorPos(ctypes.byref(p))
    solo_app.controlla_punto(p.x, p.y)
    if pulsante == "sinistro":
        prima = impronta_punto(p.x, p.y)
        controlla_clic_rischioso(prima[0], dialogo=prima[1], ricontrolla=(prima, lambda: impronta_punto(p.x, p.y)))
    _notifica_overlay({"tipo": "cursore", "x": p.x, "y": p.y, "pulsante": pulsante, "doppio": doppio})
    giu, su = SU_GIU[pulsante]
    for _ in range(2 if doppio else 1):
        user32.mouse_event(giu, 0, 0, 0, 0)
        time.sleep(0.025)
        user32.mouse_event(su, 0, 0, 0, 0)
        if doppio:
            time.sleep(0.05)
    return f"clic {pulsante}{' doppio' if doppio else ''} in ({p.x},{p.y})"


@server.tool()
def scorri(x: int, y: int, scatti: int = -3, guarda: bool = True):
    """Rotellina del mouse sopra (x, y): scatti negativi = giù, positivi = su."""
    _notifica_overlay({"tipo": "stato", "testo": f"Scorro ({scatti})", "attivita": "clicca"})
    esito = _scorri_interno(x, y, scatti=scatti)
    return _risposta_con_guarda(esito + _sguardi.nota(), guarda)


# ---------------------------------------------------------------- tastiera
class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def _invia(vk=0, scan=0, flag=0):
    i = _INPUT(type=1)
    i.ki = _KEYBDINPUT(vk, scan, flag, 0, 0)
    user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(_INPUT))


def _scrivi_interno(testo: str) -> str:
    _controlla_presa_mouse()
    if _in_sottofondo():
        return sottofondo.scrivi(testo)
    solo_app.controlla_davanti()
    for c in testo:
        if c == "\n":
            _premi([0x0D])
            continue
        b = c.encode("utf-16-le")  # emoji e simili sono due unità UTF-16: si mandano entrambe
        for i in range(0, len(b), 2):
            u = int.from_bytes(b[i:i + 2], "little")
            _invia(scan=u, flag=0x0004)            # KEYEVENTF_UNICODE
            _invia(scan=u, flag=0x0004 | 0x0002)   # + KEYUP
        # 12 ms: con 4 ms il Blocco note di Windows 11 perdeva lettere («Prova i Jarvis», «prova Jarvis»), provato
        # il 2026-12-16; a 16 ms nessuna persa. 30 caratteri = ~0,4 s
        time.sleep(0.012)
    return f"scritti {len(testo)} caratteri"


# ---------------------------------------------------------------- testi lunghi: incolla dagli appunti
# 12 ms a carattere: 500 caratteri sono 6 s. Sopra SOGLIA_INCOLLA si incolla (Ctrl+V) e poi si rimettono gli appunti
# com'erano. Solo testo su una riga (un "a capo" digitato è Invio: in una chat manda il messaggio, incollato no) e solo
# se negli appunti c'è testo o niente: un'immagine o dei file copiati dall'utente non si saprebbero rimettere.
SOGLIA_INCOLLA = 60
ATTESA_INCOLLA = 0.3     # l'app legge gli appunti dopo Ctrl+V: rimetterli prima le farebbe incollare quelli vecchi
CF_UNICODETEXT = 13
_FORMATI_TESTO = {1, 7, 13, 16}   # CF_TEXT, CF_OEMTEXT, CF_UNICODETEXT, CF_LOCALE


class _Appunti:
    """Appunti di Windows in sola ctypes, con firme proprie (non tocca quelle di ctypes.windll condivise)."""

    def __init__(self):
        self.u = ctypes.WinDLL("user32")
        self.k = ctypes.WinDLL("kernel32")
        self.u.OpenClipboard.argtypes = [wt.HWND]
        self.u.OpenClipboard.restype = wt.BOOL
        self.u.CloseClipboard.restype = wt.BOOL
        self.u.EmptyClipboard.restype = wt.BOOL
        self.u.GetClipboardData.argtypes = [wt.UINT]
        self.u.GetClipboardData.restype = wt.HANDLE
        self.u.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
        self.u.SetClipboardData.restype = wt.HANDLE
        self.u.EnumClipboardFormats.argtypes = [wt.UINT]
        self.u.EnumClipboardFormats.restype = wt.UINT
        self.u.RegisterClipboardFormatW.argtypes = [wt.LPCWSTR]
        self.u.RegisterClipboardFormatW.restype = wt.UINT
        self.k.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
        self.k.GlobalAlloc.restype = wt.HGLOBAL
        self.k.GlobalLock.argtypes = [wt.HGLOBAL]
        self.k.GlobalLock.restype = ctypes.c_void_p
        self.k.GlobalUnlock.argtypes = [wt.HGLOBAL]
        self.k.GlobalFree.argtypes = [wt.HGLOBAL]
        # fuori dalla cronologia degli appunti (Win+V) e dalla sincronizzazione nel cloud
        self.escludi = self.u.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")
        # proprietaria degli appunti: con OpenClipboard(NULL) EmptyClipboard lascia gli appunti senza proprietario e
        # SetClipboardData può fallire (documentazione di OpenClipboard). Finestra invisibile solo-messaggi.
        self.u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        self.u.CreateWindowExW.restype = wt.HWND
        self.finestra = self.u.CreateWindowExW(0, "STATIC", "Jarvis appunti", 0, 0, 0, 0, 0,
                                               wt.HWND(-3), None, None, None)   # HWND_MESSAGE

    def _apri(self):
        for _ in range(10):             # un altro programma può averli aperti per un attimo
            if self.u.OpenClipboard(self.finestra):
                return True
            time.sleep(0.02)
        return False

    def leggi(self):
        """(ok, testo): ok False se ci sono formati che non sono testo (immagini, file); testo None se vuoti."""
        if not self._apri():
            return False, None
        try:
            formati, f = set(), 0
            while True:
                f = self.u.EnumClipboardFormats(f)
                if not f:
                    break
                formati.add(f)
            if not formati:
                return True, None
            if formati & {2, 3, 8, 14, 15, 17}:     # bitmap, metafile, DIB, file (CF_HDROP)
                return False, None
            if CF_UNICODETEXT not in formati:
                return not (formati - _FORMATI_TESTO), None
            h = self.u.GetClipboardData(CF_UNICODETEXT)
            p = self.k.GlobalLock(h) if h else None
            if not p:
                return False, None
            try:
                return True, ctypes.wstring_at(p)
            finally:
                self.k.GlobalUnlock(h)
        finally:
            self.u.CloseClipboard()

    def scrivi(self, testo, escludi=True):
        if not self._apri():
            return False
        try:
            self.u.EmptyClipboard()
            if testo is None:
                return True
            dati = ctypes.create_unicode_buffer(testo)
            h = self.k.GlobalAlloc(0x0002, ctypes.sizeof(dati))   # GMEM_MOVEABLE
            p = self.k.GlobalLock(h) if h else None
            if not p:
                return False
            ctypes.memmove(p, dati, ctypes.sizeof(dati))
            self.k.GlobalUnlock(h)
            if not self.u.SetClipboardData(CF_UNICODETEXT, h):
                self.k.GlobalFree(h)
                return False
            if escludi and self.escludi:
                vuoto = self.k.GlobalAlloc(0x0002, 4)
                if vuoto and not self.u.SetClipboardData(self.escludi, vuoto):
                    self.k.GlobalFree(vuoto)
            return True
        finally:
            self.u.CloseClipboard()


_appunti = {"api": None}


def _incolla_interno(testo: str, appunti=None, leggi_campo=None, premi=None, attesa=ATTESA_INCOLLA):
    """Scrive `testo` incollandolo. None se non si è potuto (appunti occupati o con immagini/file, incolla rifiutato):
    allora lo si digita."""
    if _in_sottofondo():
        return None      # niente appunti in sottofondo: si digita con i messaggi
    solo_app.controlla_davanti()
    if appunti is None:
        if _appunti["api"] is None:
            _appunti["api"] = _Appunti()
        appunti = _appunti["api"]
    leggi_campo = leggi_campo or _testo_campo_attivo
    premi = premi or (lambda: _premi([0x11, 0x56]))   # ctrl+v
    ok, vecchi = appunti.leggi()
    if not ok:
        return None
    prima = leggi_campo()
    if not appunti.scrivi(testo):
        return None
    try:
        premi()
        time.sleep(attesa)
    finally:
        appunti.scrivi(vecchi, escludi=False)
    dopo = leggi_campo()
    if prima is not None and dopo is not None and dopo == prima:
        return None       # il campo non è cambiato: l'app non accetta l'incolla
    return f"incollati {len(testo)} caratteri"


MAX_CARATTERI_SCRIVI = 20000     # una dettatura o una mail lunga ci stanno; oltre è quasi sempre un errore del modello


def _normalizza_tasti_sicurezza(combinazione: str) -> str:
    parti = [p.strip().lower() for p in str(combinazione or "").split("+") if p.strip()]
    mod = sorted(p for p in parti if p in {"ctrl", "alt", "shift", "win"})
    altri = [p for p in parti if p not in {"ctrl", "alt", "shift", "win"}]
    return "+".join(mod + altri)


_TASTI_VIETATI = {_normalizza_tasti_sicurezza(t) for t in ("win+l", "ctrl+alt+del", "ctrl+alt+delete", "ctrl+alt+canc")}


def _campo_password_attivo() -> bool:
    """True se il controllo UIA con il focus è un campo password (UIA_IsPasswordPropertyId = 30019)."""
    if user32 is None or _in_sottofondo():
        return False
    try:
        auto = _uia()
        with auto.UIAutomationInitializerInThread():
            el = auto.GetFocusedControl()
            return bool(el is not None and el.GetPropertyValue(30019))
    except Exception:
        return False


def _scrivi_veloce(testo: str) -> str:
    """Testi lunghi su una riga incollati (~0,4 s invece di 12 ms a carattere), gli altri digitati."""
    if len(str(testo or "")) > MAX_CARATTERI_SCRIVI:
        raise ValueError(f"testo troppo lungo (massimo {MAX_CARATTERI_SCRIVI} caratteri)")
    if len(testo) > SOGLIA_INCOLLA and "\n" not in testo and user32 is not None:
        _controlla_presa_mouse()
        try:
            esito = _incolla_interno(testo)
        except Exception:
            esito = None
        if esito:
            return esito
    return _scrivi_interno(testo)


@server.tool()
def scrivi(testo: str, guarda: bool = True):
    """Scrive il testo nella finestra attiva (qualsiasi carattere, anche accentato). Per Invio usa tasti("enter")."""
    if len(str(testo or "")) > MAX_CARATTERI_SCRIVI:
        raise ValueError(f"testo troppo lungo (massimo {MAX_CARATTERI_SCRIVI} caratteri)")
    in_password = _campo_password_attivo()
    if in_password:
        _notifica_overlay({"tipo": "stato", "testo": "Scrivo in campo protetto", "attivita": "scrive"})
        if os.environ.get("JARVIS_CONFERME", "irreversibili") != "mai":
            chiedi = conferma_clic or _chiedi_conferma_http
            if not chiedi("scrivere in un campo password"):
                raise ValueError("scrittura in campo password annullata dall'utente")
    else:
        _notifica_overlay({"tipo": "stato", "testo": f"Scrivo: {sicurezza.oscura(testo)[:30]}", "attivita": "scrive"})
    _sguardi.agito()
    esito = _scrivi_veloce(testo)
    controllo = "" if in_password else _controlla_scritto(testo)
    if controllo:
        esito = f"{esito}. {controllo}"
    return _risposta_con_guarda(esito, guarda)


def _scrivi_e_controlla(testo: str) -> str:
    """scrivi dentro passi: stesso controllo del testo dello strumento scrivi."""
    esito = _scrivi_veloce(testo)
    controllo = _controlla_scritto(testo)
    return f"{esito}. {controllo}" if controllo else esito


def _testo_campo_attivo():
    """Il testo del campo con il focus (UI Automation), o None se non si legge. Al massimo ~2000 caratteri."""
    try:
        auto = _uia()
        with auto.UIAutomationInitializerInThread():
            el = auto.GetFocusedControl()
            if el is None:
                return None
            for nome in ("GetTextPattern", "GetValuePattern"):
                try:
                    pat = getattr(el, nome)()
                except Exception:
                    pat = None
                if not pat:
                    continue
                if nome == "GetTextPattern":
                    return pat.DocumentRange.GetText(2000)
                return pat.Value
    except Exception:
        return None
    return None


def _controlla_scritto(testo: str, leggi=None) -> str:
    """Dopo `scrivi`: se il campo attivo si legge e non contiene il testo, lo dice (un'app appena aperta può perdere
    tasti: provato nel Blocco note il 2026-12-16, «Prova i Jarvis» invece di «Prova di Jarvis»). Vuoto = tutto ok
    o non verificabile (campi password, giochi, app senza UI Automation)."""
    if leggi is None and _in_sottofondo():
        return ""        # il campo con il focus è quello dell'utente, non quello dove si è scritto
    atteso = testo.replace("\r", "").strip()
    if not atteso or "\n" in atteso or len(atteso) > 1500:
        return ""
    time.sleep(0.05)
    letto = (leggi or _testo_campo_attivo)()
    if not letto:
        return ""
    if atteso in letto.replace("\r", ""):
        return ""
    finale = letto.replace("\r", " ")[-max(40, len(atteso) + 20):]
    return (f"ATTENZIONE: nel campo attivo il testo non risulta scritto giusto. Si legge: «{finale}». "
            "Correggi (seleziona e riscrivi) prima di dire che è fatto.")


VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "tab": 0x09, "esc": 0x1B, "enter": 0x0D, "invio": 0x0D,
      "space": 0x20, "spazio": 0x20, "backspace": 0x08, "delete": 0x2E, "canc": 0x2E, "home": 0x24, "end": 0x23,
      "pgup": 0x21, "pgdn": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "insert": 0x2D,
      "printscreen": 0x2C, "volume_up": 0xAF, "volume_down": 0xAE, "volume_mute": 0xAD,
      "media_play_pause": 0xB3, "media_next": 0xB0, "media_prev": 0xB1, "plus": 0xBB, "minus": 0xBD}
VK.update({f"f{i}": 0x6F + i for i in range(1, 25)})
VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})
ESTESI = {0x5B, 0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x2C}


def _premi(codici, durata_ms: int = 0):
    dal = time.time()
    premuti = []
    try:   # anche quelli già premuti si rilasciano se qualcosa va storto a metà
        for vk in codici:
            _invia(vk, user32.MapVirtualKeyW(vk, 0), 0x0001 if vk in ESTESI else 0)
            premuti.append(vk)
            time.sleep(0.02)
        if durata_ms > 0:
            # tenuto premuto: si molla subito col freno (Esc/STOP) o se l'utente muove il mouse
            _attendi_con_freno(max(20, min(int(durata_ms), 3000)) / 1000.0, dal, controlla_presa=True)
    finally:
        for vk in reversed(premuti):
            _invia(vk, user32.MapVirtualKeyW(vk, 0), (0x0001 if vk in ESTESI else 0) | 0x0002)


def _tasti_interno(combinazione: str, durata_ms: int = 0) -> str:
    if _normalizza_tasti_sicurezza(combinazione) in _TASTI_VIETATI:
        raise ValueError("combinazione di sistema bloccata per sicurezza")
    _controlla_presa_mouse()
    if _in_sottofondo():
        return sottofondo.tasti(combinazione, VK)
    solo_app.controlla_davanti()
    codici = []
    for p in combinazione.lower().replace(" ", "").split("+"):
        if p not in VK:
            raise ValueError(f"tasto sconosciuto: {p}")
        codici.append(VK[p])
    _premi(codici, durata_ms=durata_ms)
    return f"premuto {combinazione}" + (f" ({int(durata_ms)} ms)" if durata_ms > 0 else "")


@server.tool()
def tasti(combinazione: str, durata_ms: int = 0, guarda: bool = True):
    """Preme una combinazione (es. "ctrl+s", "enter", "d"). Con `durata_ms > 0` tiene premuto fino a 3000 ms."""
    _notifica_overlay({"tipo": "stato", "testo": f"Tasti: {combinazione}", "attivita": "scrive"})
    _sguardi.agito()
    esito = _tasti_interno(combinazione, durata_ms=durata_ms)
    return _risposta_con_guarda(esito, guarda)


def _sequenza_tasti_interno(passi: list) -> str:
    """Esegue una sequenza ritmata di tasti/combo (pianoforte QWERTY, combo RTS, teleoperazione)."""
    if not isinstance(passi, list) or not passi or len(passi) > 80:
        raise ValueError("passi deve essere una lista tra 1 e 80 tasti")
    normalizzati = []
    for idx, p in enumerate(passi, 1):
        if isinstance(p, str):
            combo, dur, pausa = p, 0, 60
        elif isinstance(p, (list, tuple)) and len(p) >= 1:
            combo = str(p[0])
            pausa = int(p[1]) if len(p) >= 2 else 60
            dur = int(p[2]) if len(p) >= 3 else 0
        elif isinstance(p, dict):
            combo = str(p.get("tasti") or p.get("combinazione") or "")
            dur = int(p.get("durata_ms", 0) or 0)
            pausa = int(p.get("pausa_ms", 60) or 0)
        else:
            raise ValueError(f"passo {idx} non valido")
        if not combo.strip():
            raise ValueError(f"passo {idx} senza tasti")
        if _normalizza_tasti_sicurezza(combo) in _TASTI_VIETATI:
            raise ValueError("combinazione di sistema bloccata per sicurezza")
        normalizzati.append((combo, max(0, min(dur, 3000)), max(0, min(pausa, 2000))))
    dal = time.time()
    for i, (combo, dur, pausa) in enumerate(normalizzati):
        _controlla_freno(dal)   # fino a 80 × (3 s + 2 s): senza, lo stop arrivava solo a sequenza finita
        _tasti_interno(combo, durata_ms=dur)
        if i + 1 < len(normalizzati) and pausa > 0:
            _attendi_con_freno(pausa / 1000.0, dal)
    return f"eseguita sequenza di {len(normalizzati)} tasti"


@server.tool()
def sequenza_tasti(passi: list, guarda: bool = True):
    """Esegue in ritmo una sequenza di tasti/combo: lista di stringhe o {tasti, durata_ms, pausa_ms} (max 80)."""
    _notifica_overlay({"tipo": "stato", "testo": f"Sequenza {len(passi or [])} tasti", "attivita": "scrive"})
    esito = _sequenza_tasti_interno(passi)
    return _risposta_con_guarda(esito, guarda)


# ---------------------------------------------------------------- sequenza passi
def _esegui_passi(azioni, esecutori, controlla_presa=None):
    """Esegue una lista di azioni GUI in sequenza. Si ferma al primo errore o presa di controllo.
    Restituisce (eseguiti, totale, errore, presa_controllo)."""
    if not isinstance(azioni, list) or not azioni:
        raise ValueError("azioni deve essere una lista non vuota")
    if len(azioni) > MAX_PASSI:
        raise ValueError(f"troppi passi ({len(azioni)}, massimo {MAX_PASSI})")
    totale = len(azioni)
    eseguiti = []
    dal = time.time()
    for idx, passo in enumerate(azioni, 1):
        if not isinstance(passo, dict):
            return eseguiti, totale, f"passo {idx}/{totale}: formato non valido", False
        tipo = str(passo.get("azione") or passo.get("tipo") or "").strip().lower()
        if tipo not in esecutori and tipo != "attendi":
            return eseguiti, totale, f"passo {idx}/{totale}: azione sconosciuta '{tipo}'", False
        try:
            _controlla_freno(dal)
            if controlla_presa and tipo != "attendi":
                controlla_presa()
            if tipo == "attendi":
                ms = max(0, min(int(passo.get("ms", 300)), 5000))
                _attendi_con_freno(ms / 1000.0, dal)
                eseguiti.append(f"{idx}. attendi {ms}ms")
            else:
                esito = esecutori[tipo](passo)
                eseguiti.append(f"{idx}. {esito}")
        except PresaControlloUtente as e:
            return eseguiti, totale, f"fermato al passo {idx}/{totale}: {e}", True
        except Exception as e:
            return eseguiti, totale, f"errore al passo {idx}/{totale} ({tipo}): {e}", False
    return eseguiti, totale, "", False


@server.tool()
def passi(azioni: list, guarda: bool = True):
    """Esegue più azioni in una sola chiamata, fermandosi al primo errore.
    Ogni elemento è un dict con chiave `azione`:
      - clic: {azione: "clic", x, y, pulsante="sinistro", doppio=False}
      - doppio_clic: {azione: "doppio_clic", x, y}
      - trascina: {azione: "trascina", x0, y0, x1, y1}
      - scorri: {azione: "scorri", x, y, scatti=-3}
      - scrivi: {azione: "scrivi", testo}
      - tasti: {azione: "tasti", combinazione, durata_ms=0}   (durata_ms > 0 = tenuto premuto, max 3000)
      - raffica_clic: {azione: "raffica_clic", x, y, conteggio=10, intervallo_ms=30, pulsante="sinistro"}
      - trascina_percorso: {azione: "trascina_percorso", punti=[[x, y], ...], durata_ms=350}
      - sequenza_tasti: {azione: "sequenza_tasti", passi=[{tasti, durata_ms, pausa_ms}, ...]}
      - attendi: {azione: "attendi", ms=300}
      - porta_davanti: {azione: "porta_davanti", titolo}
      - apri_app: {azione: "apri_app", nome}   (aspetta da solo che l'app sia davanti)
      - apri_sito: {azione: "apri_sito", sito} | cerca_su: {azione: "cerca_su", cosa, sito="google"}
      - usa_controllo: {azione: "usa_controllo", numero, tipo_azione="clic", testo=""}
    """
    _notifica_overlay({"tipo": "stato", "testo": f"Eseguo {len(azioni) if isinstance(azioni, list) else 0} passi",
                       "attivita": "clicca"})
    esecutori = {
        "clic": lambda p: _clic_interno(int(p["x"]), int(p["y"]), str(p.get("pulsante", "sinistro")),
                                        bool(p.get("doppio", False))),
        "doppio_clic": lambda p: _clic_interno(int(p["x"]), int(p["y"]), "sinistro", True),
        "trascina": lambda p: _trascina_interno(int(p["x0"]), int(p["y0"]), int(p["x1"]), int(p["y1"])),
        "scorri": lambda p: _scorri_interno(int(p["x"]), int(p["y"]), int(p.get("scatti", -3))),
        "scrivi": lambda p: _scrivi_e_controlla(str(p.get("testo", ""))),
        "tasti": lambda p: _tasti_interno(str(p.get("combinazione", "")), durata_ms=int(p.get("durata_ms", 0) or 0)),
        "raffica_clic": lambda p: _raffica_clic_interno(int(p["x"]), int(p["y"]), int(p.get("conteggio", 10)),
                                                        int(p.get("intervallo_ms", 30)),
                                                        str(p.get("pulsante", "sinistro"))),
        "trascina_percorso": lambda p: _trascina_percorso_interno(p.get("punti"), int(p.get("durata_ms", 350)),
                                                                  str(p.get("pulsante", "sinistro"))),
        "sequenza_tasti": lambda p: _sequenza_tasti_interno(p.get("passi")),
        "porta_davanti": lambda p: porta_davanti(str(p.get("titolo", ""))),
        "apri_app": lambda p: _apri_app_interno(str(p.get("nome", ""))),
        "apri_sito": lambda p: apri_sito(str(p.get("sito") or p.get("nome") or ""), guarda=False),
        "cerca_su": lambda p: cerca_su(str(p.get("cosa") or p.get("testo") or ""), str(p.get("sito") or "google"),
                                       guarda=False),
        "usa_controllo": lambda p: _usa_controllo_interno(int(p["numero"]), str(p.get("tipo_azione", "clic")),
                                                          str(p.get("testo", ""))),
    }
    eseguiti, totale, errore, presa = _esegui_passi(azioni, esecutori, controlla_presa=_controlla_presa_mouse)
    riepilogo = f"Eseguiti {len(eseguiti)}/{totale} passi" + (f" — {errore}" if errore else ".")
    # gli esiti che contano (finestra aperta, testo non scritto giusto) arrivano al modello, non solo il conteggio
    utili = [e for e in eseguiti if "ATTENZIONE" in e or "davanti:" in e or "ho cercato" in e]
    if utili:
        riepilogo += " " + " ".join(utili)[:600]
    if presa:
        raise PresaControlloUtente(riepilogo)
    return _risposta_con_guarda(riepilogo, guarda)


# ---------------------------------------------------------------- annotazioni
_TIPI_FORME = {"cerchio", "riquadro", "freccia", "evidenzia", "testo", "passo", "tracciato", "lista", "fumetto",
               "pillola", "frecce_gruppo"}


def normalizza_forme(forme, converti_xy=_vero) -> list:
    """Converte una lista di forme in coordinate schermo reali pronte per la sovrimpressione."""
    if not isinstance(forme, list):
        raise ValueError("forme deve essere una lista")
    risultato = []
    for f in forme[:20]:
        if not isinstance(f, dict):
            continue
        tipo = str(f.get("tipo", "")).strip().lower()
        if tipo not in _TIPI_FORME:
            raise ValueError(f"tipo forma non supportato: {tipo}")
        colore = str(f.get("colore", "#39D5FF"))[:16]
        etichetta = str(f.get("etichetta", ""))[:80]
        prima = len(risultato)
        if tipo == "pillola":
            vx, vy = converti_xy(float(f["x"]), float(f["y"]))
            voce = {"tipo": "pillola", "x": vx, "y": vy, "testo": str(f.get("testo", etichetta))[:120], "colore": colore}
            for k in ("sfondo", "colore_testo"):
                if f.get(k):
                    voce[k] = str(f[k])[:16]
            if f.get("sottotitolo"):
                voce["sottotitolo"] = str(f["sottotitolo"])[:120]
            if f.get("dimensione"):
                voce["dimensione"] = max(10, min(int(f["dimensione"]), 28))
            risultato.append(voce)
        elif tipo == "frecce_gruppo":
            vx, vy = converti_xy(float(f["x"]), float(f["y"]))
            bersagli = []
            for pt in (f.get("bersagli") or [])[:20]:
                if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                    bx, by = converti_xy(float(pt[0]), float(pt[1]))
                    bersagli.append([bx, by])
            voce = {"tipo": "frecce_gruppo", "x": vx, "y": vy, "testo": str(f.get("testo", etichetta))[:60],
                    "colore": colore, "bersagli": bersagli,
                    "spessore": max(1, min(int(f.get("spessore", 2)), 10))}
            for k in ("sfondo", "colore_testo"):
                if f.get(k):
                    voce[k] = str(f[k])[:16]
            risultato.append(voce)
        elif tipo in ("cerchio", "testo", "passo"):
            vx, vy = converti_xy(float(f["x"]), float(f["y"]))
            voce = {"tipo": tipo, "x": vx, "y": vy, "colore": colore}
            if tipo == "cerchio":
                voce["raggio"] = max(8, min(int(f.get("raggio", 28)), 300))
                if etichetta:
                    voce["etichetta"] = etichetta
            elif tipo == "testo":
                voce["testo"] = str(f.get("testo", etichetta))[:120]
            elif tipo == "passo":
                voce["numero"] = str(f.get("numero", "1"))[:4]
                if etichetta:
                    voce["etichetta"] = etichetta
            risultato.append(voce)
        elif tipo == "tracciato":
            punti_raw = f.get("punti")
            if not isinstance(punti_raw, list) or len(punti_raw) < 2:
                raise ValueError("tracciato richiede almeno 2 punti")
            punti = []
            for pt in punti_raw[:64]:
                if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                    px, py = converti_xy(float(pt[0]), float(pt[1]))
                    punti.append([px, py])
            if len(punti) < 2:
                raise ValueError("tracciato richiede almeno 2 punti validi")
            voce = {"tipo": "tracciato", "punti": punti, "spessore": max(1, min(int(f.get("spessore", 3)), 12)),
                    "colore": colore}
            if etichetta:
                voce["etichetta"] = etichetta
            risultato.append(voce)
        elif tipo == "lista":
            vx, vy = converti_xy(float(f["x"]), float(f["y"]))
            voci_raw = f.get("voci") or []
            voci = []
            for v in voci_raw[:12]:
                if isinstance(v, dict):
                    voci.append({"testo": str(v.get("testo", ""))[:90], "fatto": bool(v.get("fatto", False))})
                else:
                    voci.append({"testo": str(v)[:90], "fatto": False})
            risultato.append({"tipo": "lista", "x": vx, "y": vy,
                              "titolo": str(f.get("titolo", "Piano"))[:80], "voci": voci, "colore": colore})
        elif tipo == "fumetto":
            vx, vy = converti_xy(float(f["x"]), float(f["y"]))
            risultato.append({"tipo": "fumetto", "x": vx, "y": vy,
                              "testo": str(f.get("testo", etichetta))[:140],
                              "dimensione": max(12, min(int(f.get("dimensione", 18)), 36)),
                              "colore": colore})
        else:
            vx0, vy0 = converti_xy(float(f["x0"]), float(f["y0"]))
            vx1, vy1 = converti_xy(float(f["x1"]), float(f["y1"]))
            voce = {"tipo": tipo, "x0": vx0, "y0": vy0, "x1": vx1, "y1": vy1, "colore": colore}
            if etichetta:
                voce["etichetta"] = etichetta
            risultato.append(voce)
        if f.get("id") not in (None, "") and len(risultato) > prima:
            risultato[-1]["id"] = str(f["id"])[:32]   # per aggiorna_annotazione
    return risultato


def _mappa_monitor(monitor: int):
    """Restituisce una funzione `(x, y) -> (vx, vy)` per disegnare su un monitor specifico (SideDesk).
    Con `monitor == 0` (o un solo monitor disponibile) restituisce `_vero`."""
    try:
        m_req = int(monitor or 0)
    except (TypeError, ValueError):
        return _vero
    if m_req == 0:
        return _vero
    try:
        with mss.mss() as m:
            mons = m.monitors
        idx = 2 if m_req < 0 else m_req
        if not 1 <= idx < len(mons):
            return _vero
        s = mons[idx]
    except Exception:
        return _vero
    lw = max(1, int(_ultima.get("larghezza") or 1000))
    lh = max(1, int(_ultima.get("altezza") or 1000))

    def _su_monitor(x, y):
        rx = max(0.0, min(1.0, float(x) / lw))
        ry = max(0.0, min(1.0, float(y) / lh))
        return int(round(s["left"] + rx * s["width"])), int(round(s["top"] + ry * s["height"]))

    return _su_monitor


@server.tool()
def annota(forme: list, secondi: float = 8.0, pulisci: bool = True, monitor: int = 0) -> str:
    """Disegna forme temporanee in sovrimpressione sullo schermo (cerchio, riquadro, freccia, evidenzia, testo,
    passo, tracciato, lista, fumetto, pillola) in coordinate dell'ultimo screenshot, senza cliccare. Una forma con
    `id` si cambia poi con `aggiorna_annotazione`. Con `monitor >= 2` (o `-1`) disegna sul monitor secondario."""
    mappa = _mappa_monitor(monitor)
    normalizzate = normalizza_forme(forme, mappa)
    durata = max(1.0, min(float(secondi), 60.0))
    _notifica_overlay({"tipo": "annota", "forme": normalizzate, "secondi": durata, "pulisci": bool(pulisci)})
    return f"Mostrate {len(normalizzate)} annotazioni per {durata:.0f} secondi."


def apri_url(url: str) -> str:
    """Apre un indirizzo web http/https sicuro nel browser predefinito."""
    u = str(url or "").strip()
    if not u or any(c.isspace() or ord(c) < 32 for c in u):
        raise ValueError("indirizzo web non valido")
    parsed = urllib.parse.urlparse(u)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("schema non consentito per apertura URL")
    _notifica_overlay({"tipo": "stato", "testo": f"Apro {parsed.netloc[:24]}", "attivita": "clicca"})
    webbrowser.open(u)
    return f"aperto {u}"


def _e_un_browser(hwnd) -> bool:
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, buf, 64)
    return buf.value.startswith(("Chrome_WidgetWin", "MozillaWindowClass", "ApplicationFrameWindow"))


def _apri_e_aspetta(url: str, attesa: float = 4.0) -> str:
    """Apre un indirizzo e aspetta che il browser sia davanti con la pagina nuova (al massimo `attesa` secondi)."""
    if solo_app.pid_attivo() is not None:
        raise solo_app.FuoriApp("in modalità una sola app non apro altre pagine")
    prima = (user32.GetForegroundWindow(), _titolo_davanti()) if user32 else None
    esito = apri_url(url)
    fine = time.monotonic() + attesa
    while user32 and time.monotonic() < fine:
        time.sleep(0.06)
        ora = (user32.GetForegroundWindow(), _titolo_davanti())
        # stessa finestra con un altro titolo conta solo se è un browser (i terminali cambiano titolo da soli)
        if (ora != prima and ora[1] and ora[1] not in ("Start", "Cerca", "Search")
                and (ora[0] != prima[0] or _e_un_browser(ora[0]))):
            return f"{esito}; davanti: «{ora[1][:90]}»"
    return f"{esito}; la pagina non è ancora davanti: guarda lo schermo"


@server.tool()
def apri_sito(sito: str, guarda: bool = True):
    """Apre un sito nel browser in un colpo solo, dal nome («YouTube», «Gmail», «Amazon») o dall'indirizzo
    («github.com»). Usalo sempre invece di cercare il browser e scrivere nella barra degli indirizzi."""
    from .istantanei import url_detto
    url = siti.pagina(sito) or url_detto(sito)
    if not url:
        raise ValueError(f"non conosco il sito «{str(sito)[:60]}»: dammi l'indirizzo (es. nome.it) o usa "
                         "cerca_su(cosa, \"google\")")
    return _risposta_con_guarda(_apri_e_aspetta(url), guarda)


@server.tool()
def cerca_su(cosa: str, sito: str = "google", guarda: bool = True):
    """Cerca `cosa` su un sito e apre subito la pagina dei risultati (Google, YouTube, Amazon, Maps, Wikipedia,
    immagini di Google, eBay, Netflix, Twitch, Reddit, GitHub…). Molto più veloce e sicuro che scrivere a mano."""
    url = siti.ricerca(cosa, sito)
    if not url:
        raise ValueError(f"su «{str(sito)[:40]}» non so cercare direttamente: apri il sito con apri_sito e usa la sua "
                         "barra di ricerca, oppure cerca su google")
    return _risposta_con_guarda(_apri_e_aspetta(url), guarda)



@server.tool()
def aggiorna_lista(titolo: str = "", indice: int = 0, fatto: bool = True) -> str:
    """Spunta o deseleziona una voce (indice 0-based) di una checklist `lista` già mostrata in sovrimpressione."""
    _notifica_overlay({"tipo": "aggiorna_lista", "titolo": str(titolo)[:80],
                       "indice": int(indice), "fatto": bool(fatto)})
    return f"Voce #{indice} aggiornata ({'fatto' if fatto else 'da fare'})."


@server.tool()
def aggiorna_annotazione(id: str, testo: str = "", colore: str = "", x: float = -1, y: float = -1,
                         secondi: float = 0, sfondo: str = "", colore_testo: str = "",
                         sottotitolo: str = "") -> str:
    """Cambia una forma già mostrata con `annota` (data con un `id`) senza ridisegnare le altre: testo di una pillola
    o di un fumetto (punteggi, contatori), colori, sottotitolo o posizione."""
    msg = {"tipo": "aggiorna_annotazione", "id": str(id)[:32]}
    if testo:
        msg["testo"] = str(testo)[:120]
    if colore:
        msg["colore"] = str(colore)[:16]
    if sfondo:
        msg["sfondo"] = str(sfondo)[:16]
    if colore_testo:
        msg["colore_testo"] = str(colore_testo)[:16]
    if sottotitolo:
        msg["sottotitolo"] = str(sottotitolo)[:120]
    if x >= 0 and y >= 0:
        msg["x"], msg["y"] = _vero(float(x), float(y))
    if secondi and secondi > 0:
        msg["secondi"] = max(1.0, min(float(secondi), 60.0))
    _notifica_overlay(msg)
    return f"Annotazione «{msg['id']}» aggiornata."


@server.tool()
def pulisci_annotazioni() -> str:
    """Cancella subito tutte le annotazioni visive dalla sovrimpressione."""
    _notifica_overlay({"tipo": "pulisci"})
    return "Annotazioni rimosse."


@server.tool()
def sottotitolo(testo: str, lingua: str = "", secondi: float = 6.0) -> str:
    """Mostra una barra sottotitoli in basso al centro sullo schermo (traduzione live, commenti, quiz). Vuoto = pulisce."""
    pulito = str(testo or "").strip()[:240]
    durata = max(1.0, min(float(secondi), 30.0))
    _notifica_overlay({"tipo": "sottotitolo", "testo": pulito, "lingua": str(lingua or "").strip()[:32],
                       "secondi": durata})
    return "Sottotitolo rimosso." if not pulito else f"Sottotitolo mostrato per {durata:.0f} s."


# ---------------------------------------------------------------- finestre
def _elenco():
    """(hwnd, titolo) delle finestre visibili; in modalità una sola app solo quelle dell'app condivisa."""
    trovate = []
    solo_pid = solo_app.pid_attivo()

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def ognuna(hwnd, _):
        if solo_pid is not None and solo_app.pid_finestra(hwnd) != solo_pid:
            return True
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):  # niente finestre "possedute"
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                trovate.append((hwnd, buf.value))
        return True
    user32.EnumWindows(ognuna, 0)
    return trovate


@server.tool()
def finestre() -> str:
    """Elenca le finestre aperte (titolo), la prima è quella davanti."""
    davanti = user32.GetForegroundWindow()
    return "\n".join(("▶ " if h == davanti else "  ") + t for h, t in _elenco()) or "nessuna finestra"


_NOME_APP = re.compile(r"^[\w .,'&+()-]{1,60}$")
_PAGINA_IMPOSTAZIONI = re.compile(r"^ms-settings:[a-z0-9-]{0,60}$")


def _titolo_davanti() -> str:
    h = user32.GetForegroundWindow()
    n = user32.GetWindowTextLengthW(h)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(h, buf, n + 1)
    return buf.value


# ---------------------------------------------------------------- app dal menu Start senza digitare la ricerca
# Prima: tasto Win, 0,45 s, nome digitato, 0,8 s per i risultati, Invio (~2,5-3,5 s). Ora i collegamenti del menu
# Start (di tutti e dell'utente) stanno in un indice fatto in sottofondo all'avvio e l'app si apre direttamente.
# La ricerca con Win resta per quello che nell'indice non c'è (app dello Store, nomi ambigui).
ALIAS_APP = {"blocco note": "notepad.exe", "notepad": "notepad.exe", "calcolatrice": "calc.exe",
             "calculator": "calc.exe", "paint": "mspaint.exe", "esplora file": "explorer.exe",
             "esplora risorse": "explorer.exe", "file explorer": "explorer.exe",
             "impostazioni": "ms-settings:", "settings": "ms-settings:",
             "edge": "msedge.exe", "microsoft edge": "msedge.exe", "ms edge": "msedge.exe", "ms-edge": "msedge.exe",
             "strumento di cattura": "ms-screenclip:", "pannello di controllo": "control.exe",
             # pagine delle Impostazioni chiamate per nome
             "bluetooth": "ms-settings:bluetooth", "impostazioni bluetooth": "ms-settings:bluetooth",
             "wifi": "ms-settings:network-wifi", "wi-fi": "ms-settings:network-wifi",
             "impostazioni wifi": "ms-settings:network-wifi", "impostazioni audio": "ms-settings:sound",
             "impostazioni schermo": "ms-settings:display", "windows update": "ms-settings:windowsupdate",
             "impostazioni stampanti": "ms-settings:printers"}
_ESCLUSI_INDICE = re.compile(r"uninstall|disinstalla|readme|leggimi|license|licenza|help|guida|website|sito web|"
                             r"release notes|note di rilascio", re.I)
_indice_app = {"pronto": threading.Event(), "app": {}}


def normalizza_nome_app(nome: str) -> str:
    return " ".join(_senza_accenti(str(nome or "")).lower().replace("_", " ").split())


def costruisci_indice_app(cartelle=None) -> dict:
    """{nome normalizzato: percorso del collegamento} dai menu Start. Senza programmi di disinstallazione e guide."""
    if cartelle is None:
        cartelle = [os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
                    os.path.expandvars(r"%AppData%\Microsoft\Windows\Start Menu\Programs")]
    indice = {}
    for cartella in cartelle:
        for radice, _dirs, file in os.walk(cartella):
            for f in file:
                base, est = os.path.splitext(f)
                if est.lower() not in (".lnk", ".url") or _ESCLUSI_INDICE.search(base):
                    continue
                indice.setdefault(normalizza_nome_app(base), os.path.join(radice, f))
    return indice


def _prepara_indice_app():
    def lavora():
        try:
            _indice_app["app"] = costruisci_indice_app()
        except Exception:
            _indice_app["app"] = {}
        _indice_app["pronto"].set()
    threading.Thread(target=lavora, daemon=True, name="indice-app").start()


def trova_app(nome: str, indice: dict):
    """Percorso (o alias) da aprire per `nome`, o None: nome esatto, alias, una sola app che contiene il nome come
    parola intera («chrome» → «Google Chrome»), o un nome quasi uguale (errori di trascrizione, soglia 0,82)."""
    import difflib
    n = normalizza_nome_app(nome)
    if not n:
        return None
    if n in ALIAS_APP:
        return ALIAS_APP[n]
    if n in indice:
        return indice[n]
    parola = re.compile(r"\b" + re.escape(n) + r"\b")
    contengono = [k for k in indice if parola.search(k)]
    if len(contengono) == 1:
        return indice[contengono[0]]
    simili = difflib.get_close_matches(n, list(indice), n=2, cutoff=0.82)
    if len(simili) == 1 or (len(simili) == 2 and difflib.SequenceMatcher(None, n, simili[0]).ratio()
                            - difflib.SequenceMatcher(None, n, simili[1]).ratio() > 0.08):
        return indice[simili[0]]
    return None


if os.name == "nt":
    _prepara_indice_app()


def _avvia_diretto(percorso: str):
    """Apre il collegamento lasciando alla nuova finestra il diritto di venire davanti (Windows lo nega ai processi
    che non sono in primo piano: Alt premuto e rilasciato, come in porta_davanti)."""
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 0x0002, 0)
    try:
        user32.AllowSetForegroundWindow(-1)   # ASFW_ANY
    except Exception:
        pass
    os.startfile(percorso)


_IMPOSTAZIONI = ("impostazioni", "settings", "einstellungen", "parametres", "configuracion")


def _e_la_finestra_di(nome: str, titolo: str, impostazioni: bool) -> bool:
    """Il titolo della finestra è quello dell'app chiesta? («Impostazioni» per ms-settings:, se no il nome)"""
    t = normalizza_nome_app(titolo)
    if impostazioni:
        return any(t.startswith(x) for x in _IMPOSTAZIONI)
    n = normalizza_nome_app(nome)
    return bool(n) and n in t


def _aspetta_ferma(hwnd, massimo: float = 0.5):
    """Aspetta che la finestra sia pronta a ricevere input (il suo thread risponde ai messaggi), fino a `massimo`:
    prima erano 0,4 s fissi anche per il Blocco note, che è pronto in 60 ms."""
    time.sleep(0.08)
    esito = ctypes.c_size_t()
    fine = time.monotonic() + massimo
    while time.monotonic() < fine:
        t0 = time.monotonic()
        # WM_NULL con SMTO_ABORTIFHUNG: torna quando il programma ha smaltito la sua coda
        if user32.SendMessageTimeoutW(wt.HWND(hwnd), 0, 0, 0, 0x0002, 150, ctypes.byref(esito)) \
                and time.monotonic() - t0 < 0.03:
            return
        time.sleep(0.05)


def _apri_app_interno(nome: str, attesa: float = 6.0) -> str:
    nome = str(nome or "").strip()
    if solo_app.pid_attivo() is not None:
        raise solo_app.FuoriApp("in modalità una sola app non apro altre app")
    if not (_PAGINA_IMPOSTAZIONI.match(nome.lower()) or _NOME_APP.match(nome)):
        raise ValueError("nome non valido: solo il nome dell'app (es. «Blocco note») o una pagina ms-settings:")
    prima, titolo_prima = user32.GetForegroundWindow(), _titolo_davanti()
    finestre_prima = {h for h, _t in _elenco()}
    diretto = None
    impostazioni = bool(_PAGINA_IMPOSTAZIONI.match(nome.lower()))
    if impostazioni:
        os.startfile(nome.lower())   # solo pagine ms-settings: (niente programmi o percorsi arbitrari)
    else:
        _indice_app["pronto"].wait(1.0)
        diretto = trova_app(nome, _indice_app["app"])
        _controlla_presa_mouse()
        if diretto:
            _avvia_diretto(diretto)
        else:
            _premi([0x5B])               # Win: si apre Start con la ricerca
            time.sleep(0.45)
            _scrivi_interno(nome)
            time.sleep(0.8)              # i risultati della ricerca arrivano dopo qualche centinaio di ms
            _premi([0x0D])
    inizio = time.monotonic()
    fine = inizio + attesa
    portata = False
    while time.monotonic() < fine:   # aspetta che davanti ci sia la finestra dell'app (nuova, o già aperta e riusata)
        time.sleep(0.05)
        h = user32.GetForegroundWindow()
        titolo = _titolo_davanti()
        if diretto and not portata and time.monotonic() - inizio > 1.5:
            # aperta dietro (Windows non le ha dato il primo piano): la finestra nuova si porta davanti
            nuove = [(hw, t) for hw, t in _elenco() if hw not in finestre_prima]
            if nuove and nuove[0][0] != h:
                portata = True
                try:
                    porta_davanti(nuove[0][1])
                except ValueError:
                    pass
                continue
        if not h or not titolo or titolo in ("Start", "Cerca", "Search"):
            continue
        # Era già davanti proprio l'app chiesta (Impostazioni su un'altra pagina, app che riusa la finestra): basta un
        # attimo perché cambi contenuto, niente attesa di una finestra che non arriverà
        passato = time.monotonic() - inizio
        gia_lei = h == prima and _e_la_finestra_di(nome, titolo, impostazioni)
        if h != prima or (gia_lei and (titolo != titolo_prima or passato > 0.35)):
            _aspetta_ferma(h)
            return f"davanti: «{_titolo_davanti() or titolo}»"
        if passato > 2.5:
            break                    # stessa finestra di prima e non è quella chiesta: non si finge che sia aperta
    return (f"ho cercato «{nome}» ma davanti non vedo una finestra nuova (davanti: «{_titolo_davanti()}»): "
            "guarda lo schermo")


@server.tool()
def apri_app(nome: str, guarda: bool = True):
    """Apre un'app dal nome come nel menu Start (es. «Blocco note», «Spotify») o una pagina delle Impostazioni
    (es. «ms-settings:bluetooth», «ms-settings:display», «ms-settings:sound») e aspetta che sia davanti."""
    _notifica_overlay({"tipo": "stato", "testo": f"Apro {str(nome)[:30]}", "attivita": "clicca"})
    return _risposta_con_guarda(_apri_app_interno(nome), guarda)


@server.tool()
def porta_davanti(titolo: str) -> str:
    """Porta davanti la prima finestra il cui titolo contiene il testo dato (anche se ridotta a icona)."""
    for hwnd, t in _elenco():
        if titolo.lower() in t.lower():
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.keybd_event(0x12, 0, 0, 0)          # Alt: Windows permette di cambiare il primo piano
            user32.SetForegroundWindow(hwnd)
            user32.keybd_event(0x12, 0, 0x0002, 0)
            return f"davanti: {t}"
    raise ValueError(f"nessuna finestra con '{titolo}' nel titolo")


# ---------------------------------------------------------------- controlli (UI Automation)
_inventario = {"finestra": "", "cerca": "", "massimo": 150, "nomi": []}
_TIPI_UTILI = {"ButtonControl", "EditControl", "CheckBoxControl", "RadioButtonControl", "ComboBoxControl",
               "ListItemControl", "MenuItemControl", "TabItemControl", "HyperlinkControl", "TreeItemControl",
               "DocumentControl", "SliderControl", "SplitButtonControl", "DataItemControl", "TextControl"}


def _uia():
    try:
        import uiautomation
    except ImportError as e:
        raise RuntimeError("manca il pacchetto uiautomation (pip install uiautomation)") from e
    return uiautomation


def _valore(c):
    try:
        return (c.GetValuePattern().Value or "")[:120]
    except Exception:
        return ""


def _finestra_uia(titolo):
    auto = _uia()
    if titolo:
        for hwnd, t in _elenco():
            if titolo.lower() in t.lower():
                return auto.ControlFromHandle(hwnd), t
        raise ValueError(f"nessuna finestra con '{titolo}' nel titolo")
    hwnd = user32.GetForegroundWindow()
    if not solo_app.processo_ammesso(solo_app.pid_finestra(hwnd)):
        raise solo_app.FuoriApp("davanti c'è un'altra app (modalità una sola app): non la leggo")
    return auto.ControlFromHandle(hwnd), (auto.ControlFromHandle(hwnd).Name or "finestra davanti")


def _chromium(finestra):
    """La finestra è di Chrome, Edge, di un'app Electron (classe Chrome_WidgetWin_*) o di Firefox?"""
    try:
        radice, _t = _finestra_uia(finestra)
        return str(radice.ClassName or "").startswith(("Chrome_WidgetWin", "MozillaWindowClass"))
    except Exception:
        return False


def _finestra_da_leggere(finestra=""):
    """hwnd della finestra davanti (o di quella col titolo dato), con gli stessi limiti di _finestra_uia."""
    if finestra:
        for hwnd, t in _elenco():
            if finestra.lower() in t.lower():
                return hwnd
        raise ValueError(f"nessuna finestra con '{finestra}' nel titolo")
    hwnd = user32.GetForegroundWindow()
    if not solo_app.processo_ammesso(solo_app.pid_finestra(hwnd)):
        raise solo_app.FuoriApp("davanti c'è un'altra app (modalità una sola app): non la leggo")
    return hwnd


def _raccogli(finestra, cerca, massimo, secondi=None):
    """(titolo, [(controllo, tipo, nome, valore, attivo)]) in ordine di lettura. Si rilegge a ogni uso: gli
    oggetti COM non passano bene da un thread all'altro e la finestra può essere cambiata. Con `secondi` la visita
    si ferma lì e restituisce quello che ha trovato: Chrome e le app Electron hanno alberi enormi e lenti (10,6 s
    per niente, misurato il 2026-12-16 sul portatile), e chi cerca un bersaglio fa prima a chiedere a Gemini."""
    radice, titolo = _finestra_uia(finestra)
    trovati, cerca = [], cerca.lower()
    entro = time.monotonic() + secondi if secondi else None

    def visita(c, profondita):
        if len(trovati) >= max(10, min(massimo, 400)) or profondita > 25:
            return
        if entro is not None and time.monotonic() > entro:
            return
        try:
            figli = c.GetChildren()
        except Exception:
            return
        for x in figli:
            try:
                tipo, nome = x.ControlTypeName, (x.Name or "").strip()
                if tipo in _TIPI_UTILI and not x.IsOffscreen:
                    valore = _valore(x)
                    if (nome or valore) and (not cerca or cerca in nome.lower() or cerca in valore.lower()):
                        trovati.append((x, tipo, nome[:80], valore, x.IsEnabled))
            except Exception:
                continue
            visita(x, profondita + 1)
    visita(radice, 0)
    return titolo, trovati


SECONDI_CONTROLLI = 6.0      # oltre, uno screenshot dice di più


def _raccogli_in_blocco(finestra, cerca, massimo, vivi=False):
    """Come _raccogli ma con una domanda sola per tutta la finestra (controlli_veloci): su una pagina web 0,14 s invece
    di 3,1 (misurato il 2026-12-25; sul Firefox dell'utente la visita ne impiegava da 8 a 29). None se non si può."""
    from . import controlli_veloci
    hwnd = _finestra_da_leggere(finestra)
    if vivi:
        try:
            letti = controlli_veloci._leggi_ora(hwnd, tuple(controlli_veloci.TIPI), controlli_veloci.MASSIMO, vivi=True)
        except Exception:     # noqa: BLE001  (qualsiasi guaio COM: si torna alla visita)
            return None
    else:
        letti = controlli_veloci.leggi(hwnd, secondi=SECONDI_CONTROLLI, testi=True)
    if letti is None:
        return None
    ago, crea = cerca.lower(), (_uia().Control.CreateControlFromElement if vivi else (lambda e: e))
    return [(crea(c.get("elemento")), c["tipo"], c["nome"][:80], c["valore"], c["attivo"]) for c in letti
            if (c["nome"] or c["valore"]) and (not ago or ago in c["nome"].lower() or ago in c["valore"].lower())
            ][:max(10, min(massimo, 400))]


@server.tool()
def controlli(finestra: str = "", cerca: str = "", massimo: int = 150) -> str:
    """Legge come testo i controlli di una finestra (quella davanti, o la prima il cui titolo contiene `finestra`):
    pulsanti, campi, caselle, link, voci di elenco e di menu, con un numero, il tipo, il nome e il valore. Con `cerca`
    tiene solo quelli il cui nome o valore contiene quel testo. Poi usa_controllo(numero, ...)."""
    auto = _uia()
    with auto.UIAutomationInitializerInThread():
        titolo, blocco = _finestra_uia(finestra)[1], True
        trovati = _raccogli_in_blocco(finestra, cerca, massimo)
        if trovati is None or (not trovati and not cerca and not _chromium(finestra)):
            blocco = False
            titolo, trovati = _raccogli(finestra, cerca, massimo, SECONDI_CONTROLLI)
        if not trovati and _chromium(finestra):
            # Chrome, Edge, Firefox ed Electron (Discord, VS Code, Spotify) costruiscono l'albero dell'accessibilità
            # solo quando un programma lo chiede: alla prima lettura è vuoto, dopo un attimo c'è (dal 2026-12-11,
            # come la lettura della pagina di Windows-MCP, MIT). Si aspetta un secondo e si rilegge una volta.
            time.sleep(1.0)
            if blocco:
                trovati = _raccogli_in_blocco(finestra, cerca, massimo) or []
            else:
                titolo, trovati = _raccogli(finestra, cerca, massimo, SECONDI_CONTROLLI)
    _inventario.update(finestra=finestra or titolo, cerca=cerca, massimo=massimo, blocco=blocco,
                       nomi=[(t[1], t[2]) for t in trovati])
    nota = _sguardi.nota()
    if not trovati and cerca:
        return f"{titolo}: niente con «{cerca[:60]}» tra i controlli visibili.{nota}"
    if not trovati:
        return (f"{titolo}: nessun controllo leggibile (gioco, app Electron/Chrome o finestra vuota). "
                f"Usa screenshot e clic.{nota}")
    righe = [f"Finestra: {titolo}"]
    for i, (_c, tipo, nome, valore, attivo) in enumerate(trovati, 1):
        righe.append(f"{i}. {tipo.replace('Control', '')} «{nome}»" + (f" = «{valore}»" if valore else "")
                     + ("" if attivo else " (disattivato)"))
    return "\n".join(righe) + nota


def _usa_controllo_interno(numero: int, azione: str = "clic", testo: str = "") -> str:
    nomi = _inventario["nomi"]
    if not 1 <= numero <= len(nomi):
        raise ValueError(f"numero {numero} non valido: rileggi la finestra con controlli")
    auto = _uia()
    with auto.UIAutomationInitializerInThread():
        dove = (_inventario["finestra"], _inventario["cerca"], _inventario["massimo"])
        # riletto nello stesso modo, se no i numeri non corrispondono
        trovati = (_raccogli_in_blocco(*dove, vivi=True) if _inventario.get("blocco") else None)
        if trovati is None:
            trovati = _raccogli(*dove, SECONDI_CONTROLLI)[1]
        if len(trovati) < numero or (trovati[numero - 1][1], trovati[numero - 1][2]) != nomi[numero - 1]:
            raise ValueError("la finestra è cambiata dall'ultima lettura: richiama controlli e riprova")
        c = trovati[numero - 1][0]
        if azione == "scrivi":
            try:
                c.GetValuePattern().SetValue(testo)
            except Exception:
                c.SetFocus()
                auto.SendKeys("{Ctrl}a{Del}", waitTime=0.05)
                auto.SendKeys(testo.replace("{", "{{}").replace("}", "{}}"), interval=0.01, waitTime=0.05)
            return f"scritto in «{c.Name}»: {_valore(c) or testo}"
        if azione == "spunta":
            c.GetTogglePattern().Toggle()
            return f"«{c.Name}» ora è {'spuntato' if c.GetTogglePattern().ToggleState == 1 else 'non spuntato'}"
        if azione == "seleziona":
            c.GetSelectionItemPattern().Select()
            return f"selezionato «{c.Name}»"
        if azione == "espandi":
            c.GetExpandCollapsePattern().Expand()
            return f"aperto «{c.Name}»"
        if c.ControlTypeName in _TIPI_AZIONABILI:
            nome = c.Name or ""
            dialogo = "" if rischio.rischio_etichetta(nome) else testo_dialogo(c)

            def rileggi():     # lo stesso elemento: nome, dialogo e la sua finestra (sparito = cambiato)
                try:
                    attuale = c.Name or ""
                except Exception:
                    return "(sparito)", dialogo, 0
                try:
                    finestra = c.GetTopLevelControl().NativeWindowHandle
                except Exception:
                    finestra = 0
                return attuale, dialogo, finestra
            controlla_clic_rischioso(nome, dialogo=dialogo, ricontrolla=(rileggi(), rileggi))
        try:
            c.GetInvokePattern().Invoke()
        except Exception:
            c.Click(simulateMove=False, waitTime=0.1)
        time.sleep(0.25)
        return f"cliccato «{c.Name}»"


@server.tool()
def usa_controllo(numero: int, azione: str = "clic", testo: str = "", guarda: bool = True):
    """Agisce sul controllo con quel numero (dall'ultimo `controlli`). azione: clic, scrivi, spunta, seleziona,
    espandi. Con guarda=True restituisce subito la lista aggiornata dei controlli (o lo screenshot se non leggibili)."""
    _notifica_overlay({"tipo": "stato", "testo": f"Controllo #{numero} ({azione})",
                       "attivita": "scrive" if azione == "scrivi" else "clicca"})
    _sguardi.agito()
    esito = _usa_controllo_interno(numero, azione=azione, testo=testo)
    if not guarda:
        return esito
    try:
        aggiornati = controlli(_inventario["finestra"], _inventario["cerca"], _inventario["massimo"])
        if "nessun controllo leggibile" not in aggiornati:
            return f"{esito}\n\n{aggiornati}"
    except Exception:
        pass
    return _risposta_con_guarda(esito, True)


@server.tool()
def controlla_finestra(azione: str, app: str = "", monitor: int = 1) -> str:
    """Controlla una finestra per nome app (mai le finestre di Jarvis/SymbioDeck).
    azione: elenca | porta_davanti | riduci | massimizza | ripristina | affianca_sx | affianca_dx | sposta_monitor | chiudi | chiudi_altre.
    Restituisce un esito verificato (stato=fatto | non_verificato | fallito) e registra le azioni reversibili in Annulla."""
    from . import finestre as _fin
    from .annulla import AZIONI_GLOBALI as _ann
    az = str(azione or "").strip().lower()
    if az in ("chiudi", "chiudi_altre"):
        if not _chiedi_conferma_http(f"chiudere {'le altre finestre tranne ' if az == 'chiudi_altre' else ''}{app or 'la finestra attiva'}"):
            return "annullato dall'utente"
    _notifica_overlay({"tipo": "stato", "testo": f"Finestra: {az} {app[:24]}".strip(), "attivita": "clicca"})
    return _fin.esegui(az, app=app, monitor=monitor, registra_annulla=_ann.registra)


@server.tool()
def annulla_azione() -> str:
    """Annulla l'ultima azione reversibile di Maverick/Holo Desk/Finestre (es. spostamento finestra o pannello)."""
    from .annulla import AZIONI_GLOBALI as _ann
    r = _ann.annulla_ultima()
    if r.get("ok"):
        return f"stato=fatto azione=annulla etichetta=\"{r.get('etichetta', '')}\""
    return f"stato=fallito azione=annulla motivo=\"{r.get('errore') or r.get('messaggio', 'niente da annullare')}\""


if __name__ == "__main__":
    _sguardi.attivo = True
    server.run("stdio")
