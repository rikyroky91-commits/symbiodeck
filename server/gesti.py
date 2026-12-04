"""Gesti davanti al tablet (dal 2026-11-30): la telecamera davanti del tablet guarda la mano, il PC riconosce il gesto
e fa un'azione: Jarvis in ascolto o risposta sì/no, Claude in primo piano, luci di Alexa, finestre "alla Minority
Report" (tutte davanti, lanciate sull'altro schermo, spazzate via con la spinta), il rapporto di stato di Jarvis,
microfono di Discord, qualsiasi scorciatoia a più passi.

Chi fa cosa (richiesta dell'utente: tutto in locale, zero token, il tablet non deve scaldare):
  - il tablet (Sentinella.java) tiene la telecamera accesa solo se i gesti sono attivi, il PC è acceso (le
    impostazioni arrivano nel flusso del pannello ogni secondo) e la sentinella e il visore non ci sono. A riposo fa
    solo il confronto leggero della sentinella, 5 volte al secondo, e non manda niente; quando qualcosa si muove
    davanti manda al PC ~10 fotogrammi JPEG al secondo per qualche secondo (di più finché il PC vede una mano);
  - il PC riconosce la mano con MediaPipe Gesture Recognizer in un processo a parte (gesti_processo.py, con le sue
    librerie in server/gesti-librerie: non tocca il Python di Jarvis) e decide qui il gesto (Interprete): un gesto
    va TENUTO fermo ~0,5 s (la mano aperta 1 s), poi per rifarlo si abbassa la mano; lo swipe è la mano aperta che
    attraversa l'immagine; la spinta è la mano aperta che si avvicina di colpo al tablet (diventa più grande);
  - le immagini non si salvano da nessuna parte e non escono dal PC.

Modalità Ultron (dal 2026-12-04, "Jarvis, attiva modalità Ultron"): la stessa telecamera diventa anche gli occhi di
Jarvis. La telecamera resta accesa anche coi gesti spenti, ma i gesti fanno qualcosa solo se sono accesi (un pugno
appoggiato al mento non deve spegnere le luci). Il tablet manda un fotogramma ogni
ULTRON_OGNI_MS anche senza movimento (chi sta fermo non si muove) e, finché c'è un volto davanti, uno ogni
ULTRON_RITMO_MS; il processo di MediaPipe guarda anche i volti (verso dove sono girati) e, ogni ULTRON_OGGETTI s, chi
c'è (persone, animali). A Jarvis arriva solo un riassunto (Gesti.scena), quando cambia o ogni 2 s: niente immagini.

Solo libreria standard: si prova senza Windows, senza tablet e senza MediaPipe (tests/test_gesti.py).
"""
import json
import os
import struct
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

QUI = Path(__file__).resolve().parent
LIBRERIE = QUI / "gesti-librerie"          # mediapipe e il modello (fuori da git)
PROCESSO = QUI / "gesti_processo.py"
INSTALLA = r"$env:PIP_USER=0; python -m pip install --upgrade --target server\gesti-librerie -r requirements-gesti.txt"
SENZA_FINESTRA = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW

# i gesti: quelli che MediaPipe riconosce già (modello "canned", nomi suoi), quelli che si capiscono qui dalle dita
# alzate (gesti_processo.py manda quali dita sono alzate) e gli swipe a mano aperta
GESTI = {
    "Open_Palm": "✋ mano aperta",
    "Closed_Fist": "✊ pugno",
    "Thumb_Up": "👍 pollice in su",
    "Thumb_Down": "👎 pollice in giù",
    "Pointing_Up": "☝️ indice in su",
    "Victory": "✌️ vittoria",
    "ILoveYou": "🤟 ti voglio bene",
    "Corna": "🤘 corna",
    "Shaka": "🤙 telefono",
    "Ok_Cerchio": "👌 ok (cerchio)",
    "Tre_Dita": "3️⃣ tre dita",
    "Quattro_Dita": "4️⃣ quattro dita",
    "swipe_destra": "👉 mano aperta verso destra",
    "swipe_sinistra": "👈 mano aperta verso sinistra",
    "swipe_su": "👆 mano aperta verso l'alto",
    "swipe_giu": "👇 mano aperta verso il basso",
    "swipe_avanti": "🫸 spinta verso il tablet",
}
SWIPE = ("swipe_destra", "swipe_sinistra", "swipe_su", "swipe_giu", "swipe_avanti")   # di passaggio: niente tenuta
# dita alzate (pollice, indice, medio, anulare, mignolo) -> gesto, per quelli che il modello di MediaPipe non conosce
DITA = {"01001": "Corna", "10001": "Shaka", "01110": "Tre_Dita", "11100": "Tre_Dita", "01111": "Quattro_Dita"}
JARVIS = "jarvis:ascolta"    # le azioni "jarvis" delle prime prove valgono come questa
PREDEFINITE = {
    "attivi": False,          # la telecamera resta spenta finché non li accendi tu
    "tenuta_ms": 500,         # quanto tenere fermo un gesto prima che valga
    "tenute": {"Open_Palm": 1000, "Quattro_Dita": 1500},   # per gesto, se diversa
    # richieste dell'utente del 2026-11-30: le prime quattro, poi (stessa sera) via i tasti di NVIDIA che non usa, al
    # loro posto gesti "alla Iron Man / Minority Report"; le luci passano dalle routine di Alexa (casa.py)
    "azioni": {
        "Open_Palm": JARVIS,                          # mano aperta 1 s: Jarvis ascolta
        "swipe_destra": "davanti:Claude",             # Claude in primo piano sul desktop
        "Closed_Fist": "alexa:spegni tutte le luci",
        "Thumb_Up": "jarvis:sì",                      # "ok" alla domanda o conferma di Jarvis
        "Thumb_Down": "jarvis:no",
        "Pointing_Up": "jarvis:zitto",                # Jarvis smette di parlare (in partita)
        "swipe_sinistra": "alt+tab",                  # torna alla finestra di prima (il gioco)
        "Victory": "win+tab",                         # tutte le finestre aperte davanti a te (Minority Report)
        "ILoveYou": "jarvis:rapporto",                # Jarvis: rapporto di stato di CPU, GPU, memoria (Iron Man)
        "Corna": "win+shift+right",                   # lancia la finestra davanti sull'altro schermo
        "Shaka": "ctrl+shift+m",                      # Discord: microfono muto/attivo
        "Ok_Cerchio": "win+g",                        # Game Bar: prestazioni, audio, acquisizioni
        "Tre_Dita": "volume_mute",                    # PC muto all'istante (telefono, bambina che dorme)
        "Quattro_Dita": "",                           # libero
        "swipe_su": "alexa:accendi tutte le luci",
        "swipe_giu": "alexa:abbassa la luce",         # luce da partita/film (la routine "Alexa, abbassa la luce")
        "swipe_avanti": "win+d",                      # repulsore: spazza via tutte le finestre (rifallo: tornano)
    },
}
# azioni di serie di prima: salvate in config.json così com'erano (non scelte dall'utente) -> valgono le nuove
VECCHIE = {"Victory": "alt+f10", "ILoveYou": "alt+f1", "Corna": "alt+f9",
           "swipe_giu": "alexa:imposta tutte le luci al 20 per cento"}
LIMITI = {"tenuta_ms": (200, 3000)}
INATTIVO = 600          # secondi senza fotogrammi: il processo di MediaPipe si chiude (libera la memoria)
RIPROVA = 600           # secondi tra un tentativo di avvio fallito e il prossimo
MANO_RECENTE = 1.5      # secondi: il tablet continua a mandare finché il PC ha visto una mano da poco
MAX_FOTOGRAMMA = 1 * 2**20
_SOLO_VOLUME = {"volume_up", "volume_down"}
ULTRON_OGNI_MS = 5000   # Ultron: un fotogramma ogni 5 s anche senza movimento
ULTRON_RITMO_MS = 250   # Ultron: con un volto davanti (e nessuna mano) 4 fotogrammi al secondo invece di 10
ULTRON_OGGETTI = 2.0    # secondi tra due ricerche di persone e animali (la più cara: ~20-40 ms)
ULTRON_VOLTO = 2.0      # secondi: il tablet resta al ritmo del volto finché ne ha visto uno da poco
ULTRON_BATTITO = 2.0    # secondi: il riassunto per Jarvis parte anche senza cambi
CHIEDI_VOLTI, CHIEDI_OGGETTI = 1, 2     # come in gesti_processo.py


def _azione_salvata(testo):
    t = " ".join(str(testo or "").split())
    return JARVIS if t.lower() == "jarvis" else t


def impostazioni(cfg):
    imp = json.loads(json.dumps(PREDEFINITE))
    salvate = cfg.get("gesti") or {}
    for k in ("attivi", "tenuta_ms"):
        if k in salvate:
            imp[k] = salvate[k]
    if "tenute" in salvate:   # salvate tutte insieme: così si può anche togliere una di serie
        imp["tenute"] = {k: v for k, v in (salvate.get("tenute") or {}).items() if k in GESTI}
    imp["azioni"].update({k: _azione_salvata(v) for k, v in (salvate.get("azioni") or {}).items()
                          if k in GESTI and VECCHIE.get(k) != _azione_salvata(v)})
    return imp


def da_salvare(imp):
    """In config.json solo le azioni diverse da quelle di serie: così un'azione di serie cambiata qui arriva anche
    a chi i gesti li ha già accesi."""
    di_serie = PREDEFINITE["azioni"]
    return dict(imp, azioni={k: v for k, v in imp["azioni"].items() if di_serie.get(k) != v})


def _ms(v, cosa):
    lo, hi = LIMITI["tenuta_ms"]
    try:
        v = int(v)
    except (TypeError, ValueError):
        raise ValueError(f"{cosa}: un numero di millisecondi") from None
    if not lo <= v <= hi:
        raise ValueError(f"{cosa}: da {lo} a {hi} millisecondi")
    return v


def correggi(nuove, attuali, valida=None):
    """Valida e unisce. `valida(testo)` -> testo normalizzato o ValueError (le scorciatoie del pannello)."""
    imp = json.loads(json.dumps(attuali))
    nuove = nuove or {}
    if "attivi" in nuove:
        imp["attivi"] = bool(nuove["attivi"])
    if "tenuta_ms" in nuove:
        imp["tenuta_ms"] = _ms(nuove["tenuta_ms"], "tenuta")
    for nome, v in (nuove.get("tenute") or {}).items():
        if nome not in GESTI:
            raise ValueError(f"gesto sconosciuto: {nome}")
        if nome in SWIPE:
            continue                       # lo swipe non si tiene
        if v in (None, ""):
            imp["tenute"].pop(nome, None)  # vuoto: vale quella di tutti
        else:
            imp["tenute"][nome] = _ms(v, GESTI[nome])
    for nome, azione in (nuove.get("azioni") or {}).items():
        if nome not in GESTI:
            raise ValueError(f"gesto sconosciuto: {nome}")
        testo = _azione_salvata(azione)
        if testo:
            try:
                testo = valida(testo) if valida else testo
            except ValueError as e:
                raise ValueError(f"{GESTI[nome]}: {e}") from None
        imp["azioni"][nome] = testo[:300]
    return imp


def da_ripetere(azioni):
    """I gesti che si ripetono tenendoli: quelli che alzano o abbassano soltanto il volume."""
    return {n for n, a in azioni.items()
            if a and {p.strip().lower() for p in a.split(";") if p.strip()} <= _SOLO_VOLUME}


def gesto_di(mano, soglia=0.6):
    """Il gesto di una mano: quello del modello se è sicuro, altrimenti dalle dita alzate. None se nessuno."""
    g = mano.get("gesto")
    if g in GESTI and g not in SWIPE and float(mano.get("p", 0)) >= soglia:
        return g
    dita = str(mano.get("dita") or "")
    if mano.get("pizzico") and dita[2:] == "111":
        return "Ok_Cerchio"
    return DITA.get(dita)


def aperta(mano):
    """Mano aperta (per gli swipe): il modello dice Open_Palm, oppure almeno quattro dita alzate."""
    return mano.get("gesto") == "Open_Palm" or str(mano.get("dita") or "").count("1") >= 4


class Interprete:
    """Dai risultati di MediaPipe, un fotogramma per volta, ai gesti che contano. Niente scatti per caso:
      - un gesto vale se resta lo stesso, con la mano quasi ferma, per la sua tenuta (almeno 3 fotogrammi);
      - poi lo stesso gesto non riscatta finché non lo lasci per un attimo (abbassi la mano, cambi gesto);
        quelli in `ripeti` (il volume) si ripetono tenendoli, uno ogni RIPETI_OGNI s;
      - dopo un gesto, PAUSA secondi in cui non scatta nient'altro;
      - swipe: la mano APERTA si sposta di almeno SWIPE_DX in SWIPE_TEMPO secondi, di lato o in verticale;
      - spinta (swipe_avanti): la mano APERTA diventa SPINTA volte più grande in SWIPE_TEMPO secondi restando
        quasi dov'è (la avvicini di colpo al tablet), come il repulsore di Iron Man.
    Coordinate 0..1 dell'immagine dritta e NON specchiata: con la telecamera davanti la tua destra è a sinistra
    nell'immagine (`davanti` lo dice)."""
    SOGLIA = 0.6
    FERMA = 0.12
    PAUSA = 1.0
    LASCIATO = 0.4
    BUCO = 0.3
    RIPETI_OGNI = 0.6
    SWIPE_DX = 0.22
    SWIPE_TEMPO = 0.6
    SWIPE_PAUSA = 0.8
    SPINTA = 1.4
    SPINTA_FERMA = 0.15

    def __init__(self, tenuta=0.5, tenute=None, ripeti=()):
        self.tenuta = tenuta
        self.tenute = dict(tenute or {})     # nome -> secondi
        self.ripeti = set(ripeti)
        self.candidato = None
        self.da = 0.0
        self.dove = (0.0, 0.0)
        self.visti = 0
        self.scattato = None
        self.ultimo_scatto = -1e9
        self.libero_da = None
        self.ultima_mano = -1e9
        self.pausa_fino = -1e9
        self.storia = deque()

    def _lasciato(self, t):
        return self.scattato is None or (self.libero_da is not None and t - self.libero_da >= self.LASCIATO)

    def _swipe(self, t, x, y, davanti):
        if t < self.pausa_fino or len(self.storia) < 3:
            return None
        t0, x0, y0, _, s0 = self.storia[0]
        s = self.storia[-1][4]
        aperte = sum(1 for _t, _x, _y, a, _s in self.storia if a)
        if aperte * 3 < len(self.storia):       # almeno un terzo dei fotogrammi a mano aperta
            return None
        dx, dy = x - x0, y - y0
        spinta = s0 and s and s >= self.SPINTA * s0
        if spinta and self.storia[-1][3] and abs(dx) <= self.SPINTA_FERMA and abs(dy) <= self.SPINTA_FERMA:
            return "swipe_avanti"
        if abs(dx) >= self.SWIPE_DX and abs(dy) <= 0.7 * abs(dx):
            verso = -dx if davanti else dx
            return "swipe_destra" if verso > 0 else "swipe_sinistra"
        if abs(dy) >= self.SWIPE_DX and abs(dx) <= 0.7 * abs(dy):
            return "swipe_giu" if dy > 0 else "swipe_su"
        return None

    def passo(self, t, mani, davanti=True):
        """t in secondi (che cresce), mani = [{"gesto", "p", "x", "y", "dita", "pizzico", "s"}]. Il gesto o None."""
        mano = mani[0] if mani else None
        if mano is None:
            if t - self.ultima_mano > self.BUCO:
                self.candidato = None
                self.storia.clear()
                if self.libero_da is None:
                    self.libero_da = self.ultima_mano   # lasciato da quando la mano è sparita
            return None
        self.ultima_mano = t
        x, y = float(mano.get("x", 0.5)), float(mano.get("y", 0.5))
        g = gesto_di(mano, self.SOGLIA)
        # lasciato abbastanza a lungo: lo stesso gesto può riscattare (dopo la tenuta)
        if self.scattato is not None and self._lasciato(t):
            self.scattato = None
        # lasciato: da quando il gesto visto non è più quello scattato
        if g == self.scattato:
            self.libero_da = None
        elif self.libero_da is None:
            self.libero_da = t

        # swipe
        try:
            grande = float(mano.get("s") or 0)
        except (TypeError, ValueError):
            grande = 0.0
        self.storia.append((t, x, y, aperta(mano), grande))
        while self.storia and t - self.storia[0][0] > self.SWIPE_TEMPO:
            self.storia.popleft()
        s = self._swipe(t, x, y, davanti)
        if s:
            self.storia.clear()
            self.candidato = None
            self.pausa_fino = t + self.SWIPE_PAUSA
            return s

        # gesto tenuto
        if g is None:
            self.candidato = None
            return None
        if g != self.candidato or abs(x - self.dove[0]) > self.FERMA or abs(y - self.dove[1]) > self.FERMA:
            self.candidato, self.da, self.dove, self.visti = g, t, (x, y), 1
            return None
        self.visti += 1
        if self.visti < 3 or t - self.da < self.tenute.get(g, self.tenuta) or t < self.pausa_fino:
            return None
        ripeti = g in self.ripeti
        if g == self.scattato and not self._lasciato(t):
            if not ripeti or t - self.ultimo_scatto < self.RIPETI_OGNI:
                return None
        self.scattato, self.ultimo_scatto, self.libero_da = g, t, None
        self.pausa_fino = t + (self.RIPETI_OGNI if ripeti else self.PAUSA)
        self.storia.clear()
        return g


class AvvioFallito(RuntimeError):
    """MediaPipe o il modello mancano: inutile riprovare a ogni fotogramma."""


def _json(riga):
    return json.loads(riga.decode("utf-8", "replace"))


class Riconoscitore:
    """Il processo di MediaPipe (gesti_processo.py). Uno per volta, avviato al primo fotogramma, chiuso se resta
    inattivo. Protocollo su stdin: [4 byte lunghezza][2 byte rotazione][1 byte 0][JPEG]; su stdout una riga JSON
    per fotogramma ({"mani": [...], "ms": 12}). La prima riga è {"pronto": true} oppure {"errore": "..."}."""

    def __init__(self, comando=None, attesa=60):
        self.comando = comando or [sys.executable, str(PROCESSO)]
        self.attesa = attesa
        self.p = None
        self.righe = None

    def _leggi(self, p, righe):
        try:
            for riga in iter(p.stdout.readline, b""):
                righe.append(riga)
                with self._nuova:
                    self._nuova.notify_all()
        except (OSError, ValueError):
            pass
        with self._nuova:
            self._nuova.notify_all()

    def _riga(self, attesa):
        fine = time.monotonic() + attesa
        with self._nuova:
            while not self.righe:
                resta = fine - time.monotonic()
                if resta <= 0 or self.p is None or (self.p.poll() is not None and not self.righe):
                    break
                self._nuova.wait(min(resta, 0.5))
            return self.righe.popleft() if self.righe else None

    def avvia(self):
        self.chiudi()
        self._nuova = threading.Condition()
        self.righe = deque()
        self.p = subprocess.Popen(self.comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, cwd=str(QUI), creationflags=SENZA_FINESTRA)
        threading.Thread(target=self._leggi, args=(self.p, self.righe), daemon=True, name="gesti-lettura").start()
        riga = self._riga(self.attesa)    # la prima volta scarica il modello (~8 MB)
        if riga is None:
            self.chiudi()
            raise AvvioFallito("il riconoscitore non è partito")
        r = _json(riga)
        if not r.get("pronto"):
            self.chiudi()
            raise AvvioFallito(r.get("errore") or "il riconoscitore non è partito")

    def attivo(self):
        return self.p is not None and self.p.poll() is None

    def riconosci(self, jpeg, rotazione=0, richieste=0):
        if not self.attivo():
            self.avvia()
        try:
            self.p.stdin.write(struct.pack(">IHB", len(jpeg), rotazione % 360, richieste & 0xFF) + jpeg)
            self.p.stdin.flush()
        except OSError:
            self.chiudi()
            raise RuntimeError("il riconoscitore si è chiuso") from None
        riga = self._riga(5)
        if riga is None:
            self.chiudi()
            raise RuntimeError("il riconoscitore non risponde")
        return _json(riga)

    def chiudi(self):
        p, self.p = self.p, None
        if p is None:
            return
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(2)
        except subprocess.TimeoutExpired:
            p.kill()


class Gesti:
    """Impostazioni (config.json, chiave "gesti"), fotogrammi dal tablet, gesti riconosciuti -> azioni."""

    def __init__(self, cfg, salva_config=None, log=print, esegui=None, avvisa=None, valida=None,
                 riconoscitore=None, orologio=time.monotonic, manda_scena=None):
        self.cfg = cfg
        self.salva_config = salva_config
        self.log = log
        self.esegui = esegui                  # esegui(nome, azione): nel pannello, fuori da questo thread
        self.avvisa = avvisa                  # avvisa(nome, etichetta): il tablet lo fa vedere
        self.valida = valida
        self.riconoscitore = riconoscitore or Riconoscitore()
        self.orologio = orologio
        self.interprete = Interprete()
        self._regola(impostazioni(cfg))
        self.blocco = threading.Lock()
        self.sveglia = threading.Event()
        self.prossimo = None                  # (jpeg, rotazione, davanti, t): solo l'ultimo, gli altri si saltano
        self.lavoratore = None
        self.errore = ""
        self.riprova_dopo = 0.0
        self.mano_vista = -1e9
        self.ultimo_fotogramma = -1e9
        self.visto = None                     # l'ultimo gesto visto dal modello (per le impostazioni: provare)
        self.ultimo = None                    # l'ultimo gesto che ha fatto qualcosa
        self.contati, self.contati_da, self.al_secondo = 0, self.orologio(), 0.0
        self.ms = 0
        self.guasti = 0                       # errori di fila del riconoscitore già partito
        # Ultron
        self.manda_scena = manda_scena        # manda_scena(dict): a Jarvis, fuori da questo thread
        self.ultimo_oggetti = -1e9
        self.volto_visto = -1e9
        self.persone = None                   # dall'ultima ricerca di chi c'è (None: mai fatta)
        self.animali = []
        self.scena_mandata = None             # (chiave, t) dell'ultimo riassunto mandato
        self.scena_da_mandare = None
        self.sveglia_scena = threading.Event()
        self.invio_scena = None
        self.ultimo_jpeg = None               # (jpeg, rotazione) in memoria: "Jarvis, cosa vedi?" (mai su disco)

    # -- impostazioni
    def impostazioni(self):
        return impostazioni(self.cfg)

    def _regola(self, imp):
        self.interprete.tenuta = imp["tenuta_ms"] / 1000
        self.interprete.tenute = {k: v / 1000 for k, v in imp["tenute"].items()}
        self.interprete.ripeti = da_ripetere(imp["azioni"])

    def cambia_impostazioni(self, nuove):
        imp = correggi(nuove, self.impostazioni(), self.valida)
        self.cfg["gesti"] = da_salvare(imp)
        if self.salva_config:
            self.salva_config(self.cfg)
        self._regola(imp)
        if not imp["attivi"]:
            self.riconoscitore.chiudi()
        self.log("gesti: impostazioni", "attivi" if imp["attivi"] else "spenti")
        return imp

    def ultron(self):
        return bool((self.cfg.get("ultron") or {}).get("attiva"))

    def imposta_ultron(self, attiva):
        """Ultron accesa o spenta (config.json, chiave "ultron"): la telecamera resta accesa anche coi gesti spenti."""
        attiva = bool(attiva)
        self.cfg["ultron"] = dict(self.cfg.get("ultron") or {}, attiva=attiva)
        if self.salva_config:
            self.salva_config(self.cfg)
        if not attiva:
            self.ultimo_jpeg, self.persone, self.animali, self.volto_visto = None, None, [], -1e9
            if not self.impostazioni()["attivi"]:
                self.riconoscitore.chiudi()
        self.log("ultron:", "accesa" if attiva else "spenta")
        return attiva

    def attivi(self):
        return (bool(self.impostazioni()["attivi"]) or self.ultron()) and self.orologio() >= self.riprova_dopo

    def per_flusso(self):
        """Nel flusso del pannello (parte "sentinella"): il tablet tiene la telecamera per i gesti solo se c'è; con
        Ultron anche un fotogramma ogni `ogni_ms` senza movimento."""
        d = {"attivi": self.attivi()}
        if d["attivi"] and self.ultron():
            d.update(ultron=True, ogni_ms=ULTRON_OGNI_MS)
        return d

    def stato(self):
        ora = self.orologio()
        return {"imp": self.impostazioni(), "nomi": GESTI, "errore": self.errore, "installa": INSTALLA,
                "ultron": self.ultron(),
                "riconoscitore": self.riconoscitore.attivo(), "al_secondo": round(self.al_secondo, 1),
                "ms": self.ms, "ultimo_fotogramma": round(ora - self.ultimo_fotogramma, 1)
                if self.ultimo_fotogramma > 0 else None,
                "visto": self.visto, "ultimo": self.ultimo and dict(self.ultimo, secondi_fa=round(ora - self.ultimo["t"]))}

    # -- fotogrammi dal tablet
    def fotogramma(self, jpeg, rotazione=0, davanti=True):
        if not jpeg or len(jpeg) > MAX_FOTOGRAMMA or jpeg[:2] != b"\xff\xd8":
            raise ValueError("fotogramma non valido")
        ora = self.orologio()
        attivi = self.attivi()
        if attivi:
            with self.blocco:
                self.prossimo = (jpeg, int(rotazione), bool(davanti), ora)
                self.ultimo_fotogramma = ora
                if self.lavoratore is None or not self.lavoratore.is_alive():
                    self.lavoratore = threading.Thread(target=self._ciclo, daemon=True, name="gesti")
                    self.lavoratore.start()
            self.sveglia.set()
        gesti_accesi = attivi and bool(self.impostazioni()["attivi"])
        r = {"attivi": attivi, "mano": gesti_accesi and ora - self.mano_vista < MANO_RECENTE}
        if attivi and self.ultron() and not r["mano"] and ora - self.volto_visto < ULTRON_VOLTO:
            r["ritmo_ms"] = ULTRON_RITMO_MS     # un volto davanti: si continua, ma più piano (il tablet non scalda)
        return r

    def _ciclo(self):
        while True:
            arrivato = self.sveglia.wait(30)
            self.sveglia.clear()
            with self.blocco:
                lavoro, self.prossimo = self.prossimo, None
            if not arrivato or lavoro is None:
                if self.orologio() - self.ultimo_fotogramma > INATTIVO and self.riconoscitore.attivo():
                    self.log("gesti: nessun fotogramma da", INATTIVO // 60, "minuti, chiudo MediaPipe")
                    self.riconoscitore.chiudi()
                continue
            self.elabora(*lavoro)

    def elabora(self, jpeg, rotazione, davanti, t):
        if not self.attivi():
            return None
        ultron = self.ultron()
        richieste = 0
        if ultron:
            richieste = CHIEDI_VOLTI
            if self.orologio() - self.ultimo_oggetti >= ULTRON_OGGETTI:
                richieste |= CHIEDI_OGGETTI
            self.ultimo_jpeg = (jpeg, rotazione)
        try:
            r = self.riconoscitore.riconosci(jpeg, rotazione, richieste) if richieste else \
                self.riconoscitore.riconosci(jpeg, rotazione)
        except (RuntimeError, OSError, ValueError) as e:
            self.errore = str(e)
            self.guasti += 1
            # non parte (librerie o modello mancanti) o cade di continuo: il tablet smette di mandare per un po'
            if isinstance(e, AvvioFallito) or self.guasti >= 3:
                self.riprova_dopo = self.orologio() + RIPROVA
                self.guasti = 0
                self.log("gesti: riconoscitore non disponibile, riprovo fra", RIPROVA // 60, "minuti:", e)
            else:
                self.log("gesti: riconoscitore:", e)
            return None
        self.guasti = 0
        if r.get("errore"):
            self.errore = str(r["errore"])[:300]
            return None
        self.errore = ""
        self.ms = int(r.get("ms") or 0)
        mani = r.get("mani") or []
        ora = self.orologio()
        self.contati += 1
        if ora - self.contati_da >= 2:
            self.al_secondo, self.contati, self.contati_da = self.contati / (ora - self.contati_da), 0, ora
        if mani:
            self.mano_vista = ora
            self.visto = {"gesto": gesto_di(mani[0]) or "None", "p": round(float(mani[0].get("p", 0)), 2),
                          "dita": mani[0].get("dita", "")}
        if ultron:
            self.scena(r, ora)
            if not self.impostazioni()["attivi"]:
                return None                   # solo Ultron: si guarda, ma i gesti non comandano niente
        nome = self.interprete.passo(t, mani, davanti)
        if not nome:
            return None
        azione = self.impostazioni()["azioni"].get(nome, "")
        self.ultimo = {"nome": nome, "azione": azione, "t": ora}
        self.log("gesti:", nome, "->", azione or "(nessuna azione)")
        if azione:
            if self.avvisa:
                try:
                    self.avvisa(nome, GESTI[nome])
                except Exception as e:
                    self.log("gesti: avviso non mandato:", repr(e))
            if self.esegui:
                threading.Thread(target=self._esegui, args=(nome, azione), daemon=True, name="gesto").start()
        return nome

    # -- Ultron: il riassunto di quello che si vede, per Jarvis
    def scena(self, r, ora):
        """Dalla risposta di MediaPipe al riassunto per Jarvis: volti (e quanto guardano il tablet), persone e
        animali (dall'ultima ricerca). Parte solo se è cambiato qualcosa che conta o ogni ULTRON_BATTITO s."""
        volti = [{"fronte": float(v.get("fronte") or 0), "w": float(v.get("w") or 0)} for v in r.get("volti") or []]
        if volti:
            self.volto_visto = ora
        if "oggetti" in r:
            self.ultimo_oggetti = ora
            nomi = [str(o.get("nome", "")) for o in r.get("oggetti") or []]
            self.persone = nomi.count("person")
            self.animali = sorted({n for n in nomi if n and n != "person"})
        if r.get("errore_scena"):
            self.errore = "volti o persone: " + str(r["errore_scena"])[:200]
        fronte = max((v["fronte"] for v in volti), default=0.0)
        s = {"volti": len(volti), "fronte": round(fronte, 2), "persone": self.persone, "animali": self.animali,
             "mano": bool(r.get("mani"))}
        chiave = (s["volti"], round(fronte, 1), s["persone"], tuple(s["animali"]), s["mano"])
        prima = self.scena_mandata
        if prima and prima[0] == chiave and ora - prima[1] < ULTRON_BATTITO:
            return None
        self.scena_mandata = (chiave, ora)
        if self.manda_scena:
            with self.blocco:
                self.scena_da_mandare = s
                if self.invio_scena is None or not self.invio_scena.is_alive():
                    self.invio_scena = threading.Thread(target=self._ciclo_scena, daemon=True, name="ultron-invio")
                    self.invio_scena.start()
            self.sveglia_scena.set()
        return s

    def _ciclo_scena(self):
        while True:
            self.sveglia_scena.wait(60)
            self.sveglia_scena.clear()
            with self.blocco:
                s, self.scena_da_mandare = self.scena_da_mandare, None
            if s is None:
                continue
            try:
                self.manda_scena(s)
            except Exception as e:
                self.log("ultron: riassunto non mandato:", repr(e))

    def _esegui(self, nome, azione):
        try:
            self.esegui(nome, azione)
        except Exception as e:
            self.log("gesti:", nome, "non eseguito:", repr(e))
