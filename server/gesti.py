"""Gesti davanti al tablet (dal 2026-11-30): la telecamera davanti del tablet guarda la mano, il PC riconosce il gesto
e fa un'azione (play/pausa, brano dopo o prima, volume, "Hey Jarvis" senza parlare, un comando ad Alexa, una
scorciatoia a più passi).

Chi fa cosa (richiesta dell'utente: tutto in locale, zero token, il tablet non deve scaldare):
  - il tablet (Sentinella.java) tiene la telecamera accesa solo se i gesti sono attivi, il PC è acceso (le
    impostazioni arrivano nel flusso del pannello ogni secondo) e la sentinella e il visore non ci sono. A riposo fa
    solo il confronto leggero della sentinella, 5 volte al secondo, e non manda niente; quando qualcosa si muove
    davanti manda al PC ~10 fotogrammi JPEG al secondo per qualche secondo (di più finché il PC vede una mano);
  - il PC riconosce la mano con MediaPipe Gesture Recognizer in un processo a parte (gesti_processo.py, con le sue
    librerie in server/gesti-librerie: non tocca il Python di Jarvis) e decide qui il gesto (Interprete): un gesto
    va TENUTO fermo ~0,5 s, poi per rifarlo si abbassa la mano; lo swipe è la mano che attraversa l'immagine;
  - le immagini non si salvano da nessuna parte e non escono dal PC.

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
INSTALLA = r"python -m pip install --upgrade --target server\gesti-librerie -r requirements-gesti.txt"
SENZA_FINESTRA = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW

# i gesti che MediaPipe riconosce già (modello "canned") più i due swipe; i nomi sono quelli del modello
GESTI = {
    "Open_Palm": "✋ mano aperta",
    "Closed_Fist": "✊ pugno",
    "Pointing_Up": "☝️ indice in su",
    "Thumb_Up": "👍 pollice in su",
    "Thumb_Down": "👎 pollice in giù",
    "Victory": "✌️ vittoria",
    "ILoveYou": "🤟 ti voglio bene",
    "swipe_destra": "👉 mano verso destra",
    "swipe_sinistra": "👈 mano verso sinistra",
}
JARVIS = "jarvis"    # azione speciale: Jarvis si mette in ascolto come con "Hey Jarvis"
PREDEFINITE = {
    "attivi": False,          # la telecamera resta spenta finché non li accendi tu
    "tenuta_ms": 500,         # quanto tenere fermo un gesto prima che valga
    "azioni": {
        "Open_Palm": "media_play_pause",
        "swipe_destra": "media_next",
        "swipe_sinistra": "media_prev",
        "Thumb_Up": "volume_up; volume_up",
        "Thumb_Down": "volume_down; volume_down",
        "Pointing_Up": JARVIS,
        "Closed_Fist": "",    # il pugno capita spesso per caso (mano sul mouse): niente di serie
        "Victory": "",
        "ILoveYou": "",
    },
}
LIMITI = {"tenuta_ms": (200, 2000)}
INATTIVO = 600          # secondi senza fotogrammi: il processo di MediaPipe si chiude (libera la memoria)
RIPROVA = 600           # secondi tra un tentativo di avvio fallito e il prossimo
MANO_RECENTE = 1.5      # secondi: il tablet continua a mandare finché il PC ha visto una mano da poco
MAX_FOTOGRAMMA = 1 * 2**20


def impostazioni(cfg):
    imp = json.loads(json.dumps(PREDEFINITE))
    salvate = cfg.get("gesti") or {}
    for k in ("attivi", "tenuta_ms"):
        if k in salvate:
            imp[k] = salvate[k]
    imp["azioni"].update({k: v for k, v in (salvate.get("azioni") or {}).items() if k in GESTI})
    return imp


def correggi(nuove, attuali, valida=None):
    """Valida e unisce. `valida(testo)` -> testo normalizzato o ValueError (le scorciatoie del pannello)."""
    imp = json.loads(json.dumps(attuali))
    nuove = nuove or {}
    if "attivi" in nuove:
        imp["attivi"] = bool(nuove["attivi"])
    if "tenuta_ms" in nuove:
        lo, hi = LIMITI["tenuta_ms"]
        try:
            v = int(nuove["tenuta_ms"])
        except (TypeError, ValueError):
            raise ValueError("tenuta: un numero di millisecondi") from None
        if not lo <= v <= hi:
            raise ValueError(f"tenuta: da {lo} a {hi} millisecondi")
        imp["tenuta_ms"] = v
    for nome, azione in (nuove.get("azioni") or {}).items():
        if nome not in GESTI:
            raise ValueError(f"gesto sconosciuto: {nome}")
        testo = " ".join(str(azione or "").split())
        if testo.lower() == JARVIS:
            testo = JARVIS
        elif testo:
            try:
                testo = valida(testo) if valida else testo
            except ValueError as e:
                raise ValueError(f"{GESTI[nome]}: {e}") from None
        imp["azioni"][nome] = testo[:300]
    return imp


class Interprete:
    """Dai risultati di MediaPipe, un fotogramma per volta, ai gesti che contano. Niente scatti per caso:
      - un gesto vale se resta lo stesso, con la mano quasi ferma, per `tenuta` secondi (almeno 3 fotogrammi);
      - poi lo stesso gesto non riscatta finché non lo lasci per un attimo (abbassi la mano, cambi gesto);
        pollice su e giù invece si ripetono tenendoli (il volume sale o scende un passo ogni RIPETI s);
      - dopo un gesto, PAUSA secondi in cui non scatta nient'altro;
      - lo swipe è la mano che si sposta di traverso per almeno SWIPE_DX della larghezza in SWIPE_TEMPO secondi.
    Coordinate 0..1 dell'immagine NON specchiata: con la telecamera davanti la tua destra è a sinistra
    nell'immagine (`davanti` lo dice)."""
    SOGLIA = 0.6
    FERMA = 0.12
    PAUSA = 1.0
    LASCIATO = 0.4
    BUCO = 0.3
    RIPETI = {"Thumb_Up": 0.6, "Thumb_Down": 0.6}
    SWIPE_DX = 0.22
    SWIPE_TEMPO = 0.6
    SWIPE_PAUSA = 0.8

    def __init__(self, tenuta=0.5):
        self.tenuta = tenuta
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

    def passo(self, t, mani, davanti=True):
        """t in secondi (che cresce), mani = [{"gesto", "p", "x", "y"}]. Ritorna il nome del gesto o None."""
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
        g = mano.get("gesto") if float(mano.get("p", 0)) >= self.SOGLIA else None
        if g not in GESTI or g.startswith("swipe_"):
            g = None
        # lasciato abbastanza a lungo: lo stesso gesto può riscattare (dopo la tenuta)
        if self.scattato is not None and self._lasciato(t):
            self.scattato = None
        # lasciato: da quando il gesto visto non è più quello scattato
        if g == self.scattato:
            self.libero_da = None
        elif self.libero_da is None:
            self.libero_da = t

        # swipe
        self.storia.append((t, x, y))
        while self.storia and t - self.storia[0][0] > self.SWIPE_TEMPO:
            self.storia.popleft()
        if t >= self.pausa_fino and len(self.storia) >= 3:
            t0, x0, y0 = self.storia[0]
            dx, dy = x - x0, y - y0
            if abs(dx) >= self.SWIPE_DX and abs(dy) <= 0.7 * abs(dx):
                verso = -dx if davanti else dx
                self.storia.clear()
                self.candidato = None
                self.pausa_fino = t + self.SWIPE_PAUSA
                return "swipe_destra" if verso > 0 else "swipe_sinistra"

        # gesto tenuto
        if g is None:
            self.candidato = None
            return None
        if g != self.candidato or abs(x - self.dove[0]) > self.FERMA or abs(y - self.dove[1]) > self.FERMA:
            self.candidato, self.da, self.dove, self.visti = g, t, (x, y), 1
            return None
        self.visti += 1
        if self.visti < 3 or t - self.da < self.tenuta or t < self.pausa_fino:
            return None
        ripeti = self.RIPETI.get(g)
        if g == self.scattato and not self._lasciato(t):
            if not ripeti or t - self.ultimo_scatto < ripeti:
                return None
        self.scattato, self.ultimo_scatto, self.libero_da = g, t, None
        self.pausa_fino = t + (ripeti or self.PAUSA)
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

    def riconosci(self, jpeg, rotazione=0):
        if not self.attivo():
            self.avvia()
        try:
            self.p.stdin.write(struct.pack(">IHB", len(jpeg), rotazione % 360, 0) + jpeg)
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
                 riconoscitore=None, orologio=time.monotonic):
        self.cfg = cfg
        self.salva_config = salva_config
        self.log = log
        self.esegui = esegui                  # esegui(nome, azione): nel pannello, fuori da questo thread
        self.avvisa = avvisa                  # avvisa(nome, etichetta): il tablet lo fa vedere
        self.valida = valida
        self.riconoscitore = riconoscitore or Riconoscitore()
        self.orologio = orologio
        self.interprete = Interprete(impostazioni(cfg)["tenuta_ms"] / 1000)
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

    # -- impostazioni
    def impostazioni(self):
        return impostazioni(self.cfg)

    def cambia_impostazioni(self, nuove):
        imp = correggi(nuove, self.impostazioni(), self.valida)
        self.cfg["gesti"] = imp
        if self.salva_config:
            self.salva_config(self.cfg)
        self.interprete.tenuta = imp["tenuta_ms"] / 1000
        if not imp["attivi"]:
            self.riconoscitore.chiudi()
        self.log("gesti: impostazioni", "attivi" if imp["attivi"] else "spenti")
        return imp

    def attivi(self):
        return bool(self.impostazioni()["attivi"]) and self.orologio() >= self.riprova_dopo

    def per_flusso(self):
        """Nel flusso del pannello (parte "sentinella"): il tablet tiene la telecamera per i gesti solo se c'è."""
        return {"attivi": self.attivi()}

    def stato(self):
        ora = self.orologio()
        return {"imp": self.impostazioni(), "nomi": GESTI, "errore": self.errore, "installa": INSTALLA,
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
        return {"attivi": attivi, "mano": ora - self.mano_vista < MANO_RECENTE}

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
        try:
            r = self.riconoscitore.riconosci(jpeg, rotazione)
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
            self.visto = {"gesto": mani[0].get("gesto"), "p": round(float(mani[0].get("p", 0)), 2)}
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

    def _esegui(self, nome, azione):
        try:
            self.esegui(nome, azione)
        except Exception as e:
            self.log("gesti:", nome, "non eseguito:", repr(e))
