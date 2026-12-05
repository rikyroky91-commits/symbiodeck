r"""Modalità Ultron (dal 2026-12-04): "Jarvis, attiva modalità Ultron" e Jarvis resta sempre consapevole di quello che
ha intorno, con microfono e telecamera del tablet sempre aperti. Richiesta dell'utente: il modo più efficiente, senza
sprechi di token. Quindi una cascata a eventi, dove ogni livello si sveglia solo se quello sotto (più economico) ha
visto o sentito qualcosa, e Claude non riceve MAI flussi audio o video:

  1. tablet (Sentinella.java): il confronto leggero del movimento della sentinella e un fotogramma ogni 5 s al PC;
  2. PC, CPU, pochi millisecondi (processi di MediaPipe con le librerie dei gesti):
     - vista (gesti.py + gesti_processo.py, nel pannello): mani, volti e verso dove guardano, persone e animali;
     - udito (qui, Udito + udito_processo.py): YAMNet sull'audio che arriva già per la parola chiave: pianto,
       campanello, bussare, allarme antifumo, vetro rotto, telefono, cane, voci;
     - sensi gratuiti: tastiera e mouse fermi da quanto (secondi_inattivo), telefoni di casa sul Wi-Fi (Telefoni),
       gioco in corso e visore addosso (già noti a Jarvis);
     tutto finisce nella Stanza: uno stato in memoria, mai su disco;
  3. regole locali, zero modelli (principale.py): guardi il tablet e parli = Jarvis ti ascolta senza "Hey Jarvis";
     avvisi dei suoni importanti; stanza vuota = schermi spenti; promemoria tenuti finché torni; tutti fuori casa =
     sentinella;
  4. "Jarvis, cosa vedi?": modello locale che vede le immagini se llama-server lo ha, se no il riassunto della Stanza;
  5. Claude solo quando gli parli: riceve gli eventi successi dall'ultima frase (di solito nessuno: 0 token) e ha lo
     strumento `ambiente` (visore_mcp.py) per chiedere il resto.

Niente trascrizione continua del parlato e niente riconoscimento dei volti (decisi dall'utente il 2026-12-04).
Solo libreria standard (numpy facoltativo): si prova senza Windows né modelli (tests/test_jarvis_ultron.py).
"""
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent
PROCESSO_UDITO = SERVER / "udito_processo.py"
SENZA_FINESTRA = 0x08000000 if os.name == "nt" else 0

# I suoni che contano, dalle classi di YAMNet (nomi di AudioSet). "volte": quante finestre (~1 s l'una) sopra soglia
# servono negli ultimi "entro" secondi (3,5 se non c'è); "pausa": secondi prima di riavvisare; "ritorno": si dice
# quando torni ("Mentre non c'eri: hanno suonato il campanello alle 15:02"); come avvisare:
#   urgente      a voce sempre (anche a stanza vuota) e annuncio su tutti gli Echo;
#   voce         a voce se sei distratto (in gioco o col visore: probabilmente in cuffia), se no solo sul pannello;
#   no_in_gioco  a voce, ma in gioco solo sul pannello (nei giochi i vetri si rompono spesso);
#   muto         solo sul pannello e nella Stanza (per "cosa hai sentito?" e per Claude).
SUONI = {
    # antifumo: provato il 2026-12-05 con YAMNet vero su un bip a 3,1 kHz (anche a schema T3): 0,26-0,67 a
    # finestra. Un allarme vero suona per minuti, quello di un film o di un gioco per qualche secondo: servono 4
    # finestre in 12 s (si avvisa dopo ~5 s), così un allarme in TV non fa gridare Jarvis né gli Echo
    "fumo": {"classi": ("Smoke detector, smoke alarm", "Fire alarm"), "soglia": 0.25, "volte": 4, "entro": 12,
             "pausa": 60, "avviso": "urgente", "ritorno": True,
             "frase": "Attenzione: sento un allarme antifumo!", "passato": "ha suonato un allarme antifumo"},
    "vetro": {"classi": ("Shatter",), "soglia": 0.5, "volte": 1, "pausa": 60, "avviso": "no_in_gioco",
              "ritorno": True, "frase": "Ho sentito un vetro rompersi.", "passato": "si è rotto un vetro"},
    "pianto": {"classi": ("Baby cry, infant cry", "Crying, sobbing"), "soglia": 0.35, "volte": 2, "pausa": 120,
               "avviso": "voce", "ritorno": True, "frase": "Sento piangere.", "passato": "qualcuno piangeva"},
    "campanello": {"classi": ("Doorbell", "Ding-dong"), "soglia": 0.35, "volte": 1, "pausa": 60, "avviso": "voce",
                   "ritorno": True, "frase": "Hanno suonato il campanello.", "passato": "hanno suonato il campanello"},
    "bussano": {"classi": ("Knock",), "soglia": 0.5, "volte": 1, "pausa": 60, "avviso": "voce", "ritorno": True,
                "frase": "Bussano alla porta.", "passato": "hanno bussato alla porta"},
    "telefono": {"classi": ("Telephone bell ringing", "Ringtone", "Telephone"), "soglia": 0.4, "volte": 2,
                 "pausa": 90, "avviso": "muto", "ritorno": True,
                 "frase": "Squilla un telefono.", "passato": "ha squillato un telefono"},
    "cane": {"classi": ("Dog", "Bark"), "soglia": 0.5, "volte": 2, "pausa": 300, "avviso": "muto",
             "frase": "Abbaia un cane.", "passato": "ha abbaiato un cane"},
}
VOCE = ("Speech", "Conversation", "Child speech, kid speaking", "Babbling")   # qualcuno parla: c'è qualcuno
ANIMALI = {"cat": "un gatto", "dog": "un cane", "bird": "un uccello"}
PRESENZA = 180          # secondi: c'è qualcuno se visto, sentito parlare o al PC da meno di 3 minuti
FINESTRA = 3.5          # secondi in cui contare le "volte" di un suono, se il suono non dice "entro"
CIECA = 60              # secondi senza immagini dal tablet: Jarvis non sa se la stanza è vuota e suppone di no
# secondi per cui vale l'ultimo riassunto della vista. Il pannello lo manda quando cambia o, se non cambia niente,
# ogni 2 s (gesti.ULTRON_BATTITO): con te fermo davanti al tablet ne arriva uno ogni 2 s, e vale fino al prossimo.
# (Provato il 2026-12-05 con MediaPipe vero: a 0,8 s, come prima, "mi guardi" era falso per metà del tempo.)
VALE = 2.6
SILENZIO_RMS = 0.004    # sotto (circa -48 dBFS) il pezzo d'audio non si classifica nemmeno


class Stanza:
    """Quello che Jarvis sa di quello che ha intorno. Riceve la vista (riassunti del pannello), i suoni (dall'Udito),
    l'inattività di tastiera e mouse; risponde a: mi stai guardando? c'è qualcuno? cos'è successo?"""

    def __init__(self, orologio=time.time, fronte=0.6):
        # la usano più thread (vista dal pannello, udito, ciclo di ascolto, regole, richieste): un deque cambiato
        # mentre un altro thread lo scorre alza RuntimeError, quindi tutto passa da qui
        self.blocco = threading.RLock()
        self.orologio = orologio
        self.soglia_fronte = fronte
        self.sguardi = deque()          # (t, guarda il tablet)
        self.ultima_vista = 0.0
        self.vista_da = float("inf")    # da quando arrivano immagini senza interruzioni
        self.volti = 0
        self.persone = None
        self.animali = []
        self.ultimo_umano = orologio()  # all'avvio si suppone che ci sia qualcuno (l'ha appena accesa)
        self.inattivo = None            # secondi senza tastiera e mouse, all'ultima lettura
        self.eventi = deque(maxlen=60)  # (t, chiave, frase)
        self.letti_fino = orologio()    # gli eventi dopo questo momento non li ha ancora visti Claude
        self.udito = {k: deque(maxlen=12) for k in SUONI}
        self.avvisato = {}              # chiave -> t dell'ultimo avviso
        self.voce_sentita = 0.0
        self.assenza = None             # (da, a): l'ultima volta che la stanza è rimasta vuota, finché non si legge

    # -- dai sensi
    def vista(self, d, t=None):
        with self.blocco:
            self._vista(d, self.orologio() if t is None else t)

    def _vista(self, d, t):
        if t - self.ultima_vista >= CIECA:
            self.vista_da = t           # le immagini ricominciano ad arrivare adesso
        self.ultima_vista = t
        self.volti = int(d.get("volti") or 0)
        guarda = self.volti > 0 and float(d.get("fronte") or 0) >= self.soglia_fronte
        self.sguardi.append((t, guarda))
        while self.sguardi and t - self.sguardi[0][0] > 120:
            self.sguardi.popleft()
        if d.get("persone") is not None:
            self.persone = int(d["persone"])
        self.animali = [str(a) for a in d.get("animali") or []][:4]
        if self.volti or self.persone or d.get("mano"):
            self.qualcuno(t, "visto")

    def inattivita(self, secondi, t=None):
        if secondi is None:
            return
        with self.blocco:
            t = self.orologio() if t is None else t
            self.inattivo = float(secondi)
            if secondi < 60:
                self.qualcuno(t - secondi, "al PC")

    def qualcuno(self, t, come):
        with self.blocco:
            if t - self.ultimo_umano > PRESENZA * 2 and t > self.ultimo_umano:
                self.eventi.append((t, "arrivo", "è arrivato qualcuno" if come == "visto" else f"qualcuno è {come}"))
            if t - self.ultimo_umano >= PRESENZA and self.vista_da <= self.ultimo_umano + CIECA:
                self.assenza = (self.ultimo_umano, t)       # era vuota, e lo si vedeva: al ritorno si racconta
            self.ultimo_umano = max(self.ultimo_umano, t)

    def suoni(self, classi, t=None):
        """Le classi di YAMNet di un pezzo d'audio -> le chiavi di SUONI da avvisare adesso (di solito nessuna)."""
        with self.blocco:
            return self._suoni(classi, self.orologio() if t is None else t)

    def _suoni(self, classi, t):
        punti = {}
        for nome, p in classi or []:
            punti[str(nome)] = max(float(p), punti.get(str(nome), 0.0))
        if max((punti.get(v, 0.0) for v in VOCE), default=0.0) >= 0.5:
            self.voce_sentita = t
            self.qualcuno(t, "qui a parlare")
        nuovi = []
        for chiave, s in SUONI.items():
            if max(punti.get(c, 0.0) for c in s["classi"]) < s["soglia"]:
                continue
            storia = self.udito[chiave]          # quando l'ha sentito: valgono solo gli ultimi "entro" secondi
            storia.append(t)
            recenti = sum(1 for tt in storia if t - tt <= s.get("entro", FINESTRA))
            if recenti >= s["volte"] and t - self.avvisato.get(chiave, -1e9) >= s["pausa"]:
                self.avvisato[chiave] = t
                storia.clear()
                self.eventi.append((t, chiave, s["passato"]))
                nuovi.append(chiave)
        return nuovi

    def evento(self, chiave, frase, t=None):
        with self.blocco:
            self.eventi.append((self.orologio() if t is None else t, chiave, frase))

    # -- domande
    def guarda_ora(self, entro=VALE, t=None):
        """L'ultimo riassunto della vista (di meno di `entro` s fa) dice che qualcuno guarda dritto il tablet."""
        with self.blocco:
            t = self.orologio() if t is None else t
            return bool(self.sguardi) and self.sguardi[-1][1] and t - self.sguardi[-1][0] <= entro

    def da_solo(self):
        """Davanti al tablet c'è al massimo una persona. Con due o più si parla tra persone: per Jarvis serve
        "Hey Jarvis" (se no ogni frase detta guardando verso il tablet finirebbe a Claude)."""
        with self.blocco:
            return self.volti <= 1 and (self.persone or 0) <= 1

    def sguardo_tra(self, t0, t1):
        """La parte del tempo tra t0 e t1 (mezzo secondo prima compreso) in cui guardavi il tablet. Ogni riassunto
        vale fino al successivo (al massimo VALE s): pesato sul tempo, non sul numero di riassunti, perché il
        pannello ne manda di più quando le cose cambiano. Il tempo senza riassunti validi non conta."""
        a = t0 - 0.5
        if t1 <= a:
            return 0.0
        with self.blocco:
            prima = [x for x in self.sguardi if x[0] <= a][-1:]
            dentro = [x for x in self.sguardi if a < x[0] <= t1]
        punti = prima + dentro
        visto = guardato = 0.0
        for i, (tt, g) in enumerate(punti):
            fine = min(punti[i + 1][0] if i + 1 < len(punti) else t1, tt + VALE, t1)
            durata = fine - max(tt, a)
            if durata > 0:
                visto += durata
                guardato += durata if g else 0.0
        return guardato / visto if visto >= 0.2 else 0.0

    def vede(self, t=None):
        """Arrivano immagini dal tablet (anche solo una ogni 5 s). Se no la telecamera non dice niente."""
        t = self.orologio() if t is None else t
        return t - self.ultima_vista < CIECA

    def presente(self, t=None):
        """C'è qualcuno. Senza immagini dal tablet (spento, staccato, telecamera alla sentinella) non lo si può
        sapere e si suppone di sì: meglio dire un promemoria a una stanza vuota che tenerlo per ore."""
        with self.blocco:
            t = self.orologio() if t is None else t
            return t - self.ultimo_umano < PRESENZA or not self.vede(t)

    def vuota_da(self, t=None):
        with self.blocco:
            t = self.orologio() if t is None else t
            return 0.0 if not self.vede(t) else max(0.0, t - self.ultimo_umano)

    def mentre_via(self):
        """Al ritorno: i suoni da raccontare successi mentre la stanza era vuota (una volta sola), o ""."""
        with self.blocco:
            assenza, self.assenza = self.assenza, None
            if not assenza:
                return ""
            da, a = assenza
            visti = [(tt, f) for tt, k, f in self.eventi
                     if da <= tt <= a and SUONI.get(k, {}).get("ritorno")]
        if not visti:
            return ""
        return "; ".join(f"{f} alle {time.strftime('%H:%M', time.localtime(tt))}" for tt, f in visti[-5:])

    def ultimi_eventi(self, quanti=8):
        """Gli ultimi eventi per il pannello di Jarvis: [{"ora": "15:02", "cosa": "hanno suonato il campanello"}]."""
        with self.blocco:
            return [{"ora": time.strftime("%H:%M", time.localtime(tt)), "cosa": f, "tipo": k}
                    for tt, k, f in list(self.eventi)[-quanti:]][::-1]

    def nota_per_claude(self, t=None):
        """Gli eventi successi da quando Claude ha sentito l'ultima volta, in una riga (vuota quasi sempre)."""
        with self.blocco:
            t = self.orologio() if t is None else t
            nuovi = [(tt, f) for tt, _k, f in self.eventi if tt > self.letti_fino]
            self.letti_fino = t
        if not nuovi:
            return ""
        pezzi = [f"{time.strftime('%H:%M', time.localtime(tt))} {f}" for tt, f in nuovi[-5:]]
        return "(Modalità Ultron, successo intorno a te da prima: " + "; ".join(pezzi) + ".)"

    def riassunto(self, t=None, telefoni=None, gioco=False, vista=True):
        """Quello che sa adesso, detto in italiano (per "cosa vedi?" senza modello e per lo strumento ambiente).
        vista=False: senza la parte della telecamera (l'ha già descritta il modello locale)."""
        with self.blocco:
            return self._riassunto(self.orologio() if t is None else t, telefoni, gioco, vista)

    def _riassunto(self, t, telefoni, gioco, vista):
        pezzi = []
        if not vista:
            pass
        elif t - self.ultima_vista > 30:
            pezzi.append("Non ricevo immagini dal tablet in questo momento.")
        else:
            chi = []
            n = self.persone if self.persone is not None else self.volti
            if n:
                chi.append("una persona" if n == 1 else f"{n} persone")
            chi += [ANIMALI.get(a, a) for a in self.animali]
            if chi:
                frase = "Davanti al tablet vedo " + _elenco(chi)
                if self.guarda_ora(5, t):
                    frase += ", e mi stai guardando"
                pezzi.append(frase + ".")
            else:
                pezzi.append("Davanti al tablet non vedo nessuno.")
        if self.inattivo is not None:
            pezzi.append("Usi il PC in questo momento." if self.inattivo < 30
                         else f"Tastiera e mouse fermi da {_durata(self.inattivo)}.")
        if gioco:
            pezzi.append("Stai giocando.")
        if not self.presente(t):
            pezzi.append(f"Nella stanza non c'è nessuno da {_durata(self.vuota_da(t))}.")
        elif not self.vede(t) and t - self.ultimo_umano >= PRESENZA:
            pezzi.append("Non so se nella stanza c'è qualcuno.")
        sentiti = [(tt, f) for tt, k, f in self.eventi if k != "arrivo" and t - tt < 3600]
        if sentiti:
            pezzi.append("Nell'ultima ora: " + "; ".join(
                f"{f} alle {time.strftime('%H:%M', time.localtime(tt))}" for tt, f in sentiti[-4:]) + ".")
        if telefoni:
            pezzi.append(telefoni)
        return " ".join(pezzi)


def _elenco(cose):
    return cose[0] if len(cose) == 1 else ", ".join(cose[:-1]) + " e " + cose[-1]


def _durata(s):
    s = int(s)
    if s < 90:
        return f"{s} secondi"
    if s < 5400:
        return f"{round(s / 60)} minuti"
    return f"{round(s / 3600)} ore"


def avviso_a_voce(chiave, in_gioco=False, visore=False):
    """Come avvisare per un suono: "urgente" (voce sempre + Echo), "voce" o None (solo pannello)."""
    tipo = SUONI[chiave]["avviso"]
    if tipo == "urgente":
        return "urgente"
    if tipo == "no_in_gioco":
        return None if in_gioco else "voce"
    if tipo == "voce":
        return "voce" if (in_gioco or visore) else None
    return None


# ---------------------------------------------------------------- udito (processo a parte)
class Udito:
    """Il processo di YAMNet (udito_processo.py), avviato con Ultron e chiuso quando si spegne. Riceve pezzi di ~1 s
    del microfono di Jarvis (già filtrati: niente silenzio, niente mentre Jarvis parla) e risponde con le classi."""

    def __init__(self, comando=None, attesa=60):
        self.comando = comando or [sys.executable, str(PROCESSO_UDITO)]
        self.attesa = attesa
        self.p = None
        self.righe = deque()
        self.nuova = threading.Condition()
        self.errore = ""

    def _leggi(self, p, righe):
        try:
            for riga in iter(p.stdout.readline, b""):
                with self.nuova:
                    righe.append(riga)
                    self.nuova.notify_all()
        except (OSError, ValueError):
            pass
        with self.nuova:
            self.nuova.notify_all()

    def _riga(self, attesa):
        fine = time.monotonic() + attesa
        with self.nuova:
            while not self.righe:
                resta = fine - time.monotonic()
                if resta <= 0 or self.p is None or self.p.poll() is not None:
                    break
                self.nuova.wait(min(resta, 0.5))
            return self.righe.popleft() if self.righe else None

    def attivo(self):
        return self.p is not None and self.p.poll() is None

    def avvia(self):
        self.chiudi()
        self.righe = deque()
        self.p = subprocess.Popen(self.comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, cwd=str(SERVER), creationflags=SENZA_FINESTRA)
        threading.Thread(target=self._leggi, args=(self.p, self.righe), daemon=True, name="udito-lettura").start()
        riga = self._riga(self.attesa)
        r = json.loads(riga.decode("utf-8", "replace")) if riga else {}
        if not r.get("pronto"):
            self.chiudi()
            raise RuntimeError(r.get("errore") or "l'udito non è partito")

    def classifica(self, pcm):
        if not self.attivo():
            self.avvia()
        try:
            self.p.stdin.write(struct.pack(">I", len(pcm)) + pcm)
            self.p.stdin.flush()
        except OSError:
            self.chiudi()
            raise RuntimeError("l'udito si è chiuso") from None
        riga = self._riga(5)
        if riga is None:
            self.chiudi()
            raise RuntimeError("l'udito non risponde")
        r = json.loads(riga.decode("utf-8", "replace"))
        return r.get("classi") or []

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


class Orecchio:
    """Raccoglie i blocchi da 80 ms del microfono in pezzi da ~1 s e li passa all'Udito in un thread a parte (uno
    per volta: se l'Udito è indietro il pezzo si salta). Il ciclo di ascolto di Jarvis non aspetta mai."""
    BLOCCHI = 12          # 12 x 80 ms = 0,96 s (una finestra di YAMNet)
    RIPROVA = 600

    def __init__(self, udito, su_classi, log=print, orologio=time.monotonic):
        self.udito = udito
        self.su_classi = su_classi
        self.log = log
        self.orologio = orologio
        self.pezzo, self.forte = [], 0.0
        self.coda = None
        self.sveglia = threading.Event()
        self.lavoratore = None
        self.riprova_dopo = 0.0
        self.saltati = 0

    def blocco(self, blocco, rms, parla=False):
        """Dal ciclo di ascolto: un blocco int16 e il suo livello. Mentre Jarvis parla non si ascolta (è lui)."""
        if parla:
            self.pezzo, self.forte = [], 0.0
            return
        self.pezzo.append(blocco)
        self.forte = max(self.forte, rms)
        if len(self.pezzo) < self.BLOCCHI:
            return
        pezzo, forte = self.pezzo, self.forte
        self.pezzo, self.forte = [], 0.0
        if forte < SILENZIO_RMS or self.orologio() < self.riprova_dopo:
            return
        if self.coda is not None:
            self.saltati += 1
        self.coda = b"".join(b.tobytes() if hasattr(b, "tobytes") else bytes(b) for b in pezzo)
        if self.lavoratore is None or not self.lavoratore.is_alive():
            self.lavoratore = threading.Thread(target=self._ciclo, daemon=True, name="ultron-udito")
            self.lavoratore.start()
        self.sveglia.set()

    def _ciclo(self):
        while True:
            if not self.sveglia.wait(60):
                continue
            self.sveglia.clear()
            pcm, self.coda = self.coda, None
            if pcm is None:
                continue
            try:
                classi = self.udito.classifica(pcm)
            except (RuntimeError, OSError, ValueError) as e:
                self.udito.errore = str(e)[:200]
                self.riprova_dopo = self.orologio() + self.RIPROVA
                self.log("ultron: udito non disponibile, riprovo fra", self.RIPROVA // 60, "minuti:", e)
                continue
            self.udito.errore = ""
            try:
                self.su_classi(classi)
            except Exception as e:
                self.log("ultron: suoni:", repr(e))

    def ferma(self):
        self.pezzo, self.coda = [], None
        self.udito.chiudi()


# ---------------------------------------------------------------- telefoni di casa sul Wi-Fi
class Telefoni:
    """Chi è in casa dai telefoni sul Wi-Fi (impostazione "ultron_telefoni": [{"nome", "ip", "mac"}]), senza volti.
    Un iPhone che dorme può non farsi sentire per minuti: "uscito" solo dopo ASSENTE secondi senza vederlo."""
    ASSENTE = 1200

    def __init__(self, elenco=(), prova=None, orologio=time.time):
        self.orologio = orologio
        self.prova = prova or prova_telefono
        self.imposta(elenco)

    def imposta(self, elenco):
        ora = self.orologio()
        self.elenco = [dict(nome=str(e.get("nome") or e.get("ip")), ip=str(e.get("ip", "")).strip(),
                            mac=_mac(e.get("mac", ""))) for e in elenco or [] if isinstance(e, dict) and e.get("ip")]
        vecchi = getattr(self, "visto", {})
        self.visto = {e["nome"]: vecchi.get(e["nome"], ora) for e in self.elenco}   # all'inizio: si suppone in casa
        self.dentro = {e["nome"]: True for e in self.elenco} | {k: v for k, v in getattr(self, "dentro", {}).items()
                                                               if k in self.visto}

    def controlla(self):
        """Prova tutti i telefoni. [(nome, "arrivato" | "uscito")] per chi ha cambiato."""
        ora = self.orologio()
        cambi = []
        for e in self.elenco:
            try:
                visto = self.prova(e["ip"], e["mac"])
            except Exception:
                visto = False
            if visto:
                self.visto[e["nome"]] = ora
            dentro = ora - self.visto[e["nome"]] < self.ASSENTE
            if dentro != self.dentro.get(e["nome"], True):
                self.dentro[e["nome"]] = dentro
                cambi.append((e["nome"], "arrivato" if dentro else "uscito"))
        return cambi

    def tutti_fuori(self):
        return bool(self.elenco) and not any(self.dentro.values())

    def in_casa(self):
        return [n for n, d in self.dentro.items() if d]

    def frase(self):
        if not self.elenco:
            return ""
        dentro = self.in_casa()
        return ("In casa, dai telefoni: " + _elenco(dentro) + ".") if dentro else "Dai telefoni, in casa non c'è nessuno."


def _mac(testo):
    t = re.sub(r"[^0-9a-f]", "", str(testo or "").lower())
    return ":".join(t[i:i + 2] for i in range(0, 12, 2)) if len(t) == 12 else ""


def prova_telefono(ip, mac=""):
    """Windows: il telefono risponde? Si toglie la sua voce dalla tabella ARP (Jarvis è amministratore), lo si
    pinga e si guarda se è tornata: un iPhone che non risponde al ping risponde comunque all'ARP se è sulla rete."""
    if os.name != "nt" or not re.fullmatch(r"[0-9.]{7,15}", ip):
        return False
    esegui = lambda *c: subprocess.run(c, capture_output=True, text=True, timeout=5,  # noqa: E731
                                       creationflags=SENZA_FINESTRA, encoding="oem", errors="replace")
    try:
        esegui("arp", "-d", ip)
        ping = esegui("ping", "-n", "1", "-w", "800", ip)
        if "TTL=" in ping.stdout.upper() and not mac:
            return True
        tabella = esegui("arp", "-a", ip).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False
    trovati = {_mac(m) for m in re.findall(r"\b" + re.escape(ip) + r"\s+([0-9a-f]{2}(?:-[0-9a-f]{2}){5})", tabella)}
    trovati.discard("ff:ff:ff:ff:ff:ff")
    return bool(trovati) and (not mac or mac in trovati)


# ---------------------------------------------------------------- Windows: tastiera e mouse, schermi
def secondi_inattivo():
    """Secondi dall'ultimo tasto o movimento del mouse sul PC (None se non si può sapere)."""
    if os.name != "nt":
        return None
    import ctypes
    import ctypes.wintypes as wt

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]
    li = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
        return None
    return max(0.0, ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0)


def spegni_schermi():
    """Spegne i monitor (si riaccendono al primo tocco di mouse o tastiera). PostMessage: non aspetta nessuno."""
    if os.name != "nt":
        return False
    import ctypes
    return bool(ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2))   # HWND_BROADCAST, SC_MONITORPOWER


# ---------------------------------------------------------------- comandi a voce (mai a Claude)
_NOME = r"(?:ul|al|ol|hul)\s?[td]r[oòu]n[ea]?"
# per accendere serve il verbo: "Modalità Ultron" da solo può essere Whisper che ripete il suo suggerimento sul rumore
ULTRON_SI = re.compile(r"^(?:(?:attiva|accendi|avvia|entra|passa|vai|inserisci)\w*\b.*\b)(?:la )?(?:modalit[aà] )?"
                       + _NOME + r"(?: per favore| grazie)?$")
ULTRON_NO = re.compile(r"^(?:disattiva|spegni|ferma|togli|esci|chiudi|stacca|basta)\w*\b.*\b" + _NOME
                       + r"(?: per favore| grazie)?$")
# "cosa vedi?" da solo (o "intorno", "nella stanza"): "cosa vedi in questo codice?" resta a Claude
VEDI = re.compile(r"^(?:cosa|che cosa|che) (?:vedi|stai vedendo)(?: (?:adesso|ora|intorno|qui|nella stanza|in giro))?$"
                  r"|^(?:cosa|che cosa) (?:c'è|succede) (?:intorno|qui intorno|nella stanza)$"
                  r"|^chi c'è(?: (?:qui|nella stanza|in casa|davanti))?$"
                  r"|^(?:cosa|che cosa) (?:senti|hai sentito|è successo)(?: (?:intorno|in casa|prima|oggi|mentre ero via"
                  r"|mentre non c'ero))?$"
                  r"|^(?:rapporto|situazione) (?:della stanza|ultron|ambiente)$")
