"""Quota dell'abbonamento Claude (idea da PhoneBox, riscritta): quanto resta della sessione di 5 ore e della settimana,
e quando si azzerano. Con questa Jarvis passa al cervello locale *prima* di sbattere contro il limite (emergenza.py),
così l'abbonamento resta libero anche per le tue sessioni di Claude Code, e il tablet mostra a che punto sei.

Come la legge: lo stesso endpoint del comando /usage di Claude Code (GET api.anthropic.com/api/oauth/usage), con il
token che Claude Code ha già salvato in ~/.claude/.credentials.json (o in CLAUDE_CONFIG_DIR). Non consuma token del
modello: è una lettura di contatori. Il token si legge e basta, non si rinnova mai: se è scaduto si aspetta che Claude
Code (che Jarvis usa spesso) lo rinnovi. Non si manda nient'altro: niente frasi, niente nomi di file.

Gentile col servizio: al massimo una lettura ogni 3 minuti, di più dopo un errore (2, 4, 8 fino a 15 minuti), tutto il
tempo che chiede un 429. Il prossimo momento buono si tiene in un file, così anche un riavvio di Jarvis non lo
anticipa. L'endpoint non è documentato e può cambiare: se la risposta non si capisce, si resta all'ultima lettura e
il passaggio per i limiti resta quello di sempre (l'errore di Claude, emergenza.LIMITE). In modalità privata nessuna
lettura.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

URL = "https://api.anthropic.com/api/oauth/usage"
OGNI = 180                 # s tra due letture andate bene
MAX_ATTESA = 15 * 60       # s di attesa massima dopo gli errori (salvo un Retry-After più lungo)
VECCHIA = 20 * 60          # s dopo cui una lettura non vale più per decidere (meglio niente che un numero vecchio)
NOMI = {"session": "sessione", "five_hour": "sessione", "weekly_all": "settimana", "seven_day": "settimana",
        "weekly_scoped": "settimana_modello", "seven_day_opus": "settimana_modello"}
ETICHETTE = {"sessione": "la sessione di 5 ore", "settimana": "il limite settimanale",
             "settimana_modello": "il limite settimanale del modello"}


def cartella_claude():
    d = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(d) if d else Path.home() / ".claude"


def _iso(t):
    """resets_at in ISO 8601 (o secondi epoch) -> secondi epoch, None se manca o non si capisce."""
    if t is None:
        return None
    if isinstance(t, (int, float)):
        return float(t) / (1000 if t > 1e12 else 1)
    try:
        return datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def leggi_risposta(dati):
    """La risposta di /api/oauth/usage -> elenco di {"nome", "percento", "azzera", "modello"}. Due formati: quello con
    "limits" (kind, percent, resets_at, scope.model) e quello vecchio con five_hour / seven_day (utilization)."""
    limiti = []
    if isinstance(dati, dict) and isinstance(dati.get("limits"), list):
        for l in dati["limits"]:
            if not isinstance(l, dict) or l.get("kind") not in NOMI:
                continue
            scope = l.get("scope") if isinstance(l.get("scope"), dict) else {}
            modello = (scope.get("model") or {}).get("display_name") if isinstance(scope.get("model"), dict) else None
            percento = l.get("percent")
            if isinstance(percento, (int, float)):
                limiti.append({"nome": NOMI[l["kind"]], "percento": float(percento), "azzera": _iso(l.get("resets_at")),
                               "modello": modello})
    if not limiti and isinstance(dati, dict):
        for chiave in ("five_hour", "seven_day", "seven_day_opus"):
            o = dati.get(chiave)
            if isinstance(o, dict) and isinstance(o.get("utilization"), (int, float)):
                limiti.append({"nome": NOMI[chiave], "percento": float(o["utilization"]), "azzera": _iso(o.get("resets_at")),
                               "modello": "Opus" if chiave == "seven_day_opus" else None})
    return limiti



def quando(t, adesso=None):
    """"alle 18:40" oggi, "domani alle 9:00", "lunedì alle 9:00" più in là."""
    if not t:
        return ""
    adesso = adesso or time.time()
    giorni = (datetime.fromtimestamp(t).date() - datetime.fromtimestamp(adesso).date()).days
    ore = time.strftime("%H:%M", time.localtime(t))
    if giorni <= 0:
        return f"alle {ore}"
    if giorni == 1:
        return f"domani alle {ore}"
    nomi = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
    return f"{nomi[datetime.fromtimestamp(t).weekday()]} alle {ore}"


class QuotaClaude:
    def __init__(self, file_stato: Path, log=print, permesso=lambda: True, cambiata=lambda: None, cartella=None):
        self.file_stato = file_stato
        self.log = log
        self.permesso = permesso          # False in modalità privata o con la lettura spenta: niente richieste
        self.cambiata = cambiata          # dopo ogni lettura (per l'emergenza e il tablet)
        self.cartella = cartella or cartella_claude()
        self.blocco = threading.Lock()
        self.limiti, self.letta, self.piano = [], 0.0, ""
        self.errore = ""
        self.prossima, self.errori = 0.0, 0
        self.rifiutato_mtime = None       # token rifiutato (401): non lo si rimanda finché il file non cambia
        self._carica()

    # ---------------------------------------------------------------- stato su disco
    def _carica(self):
        try:
            s = json.loads(self.file_stato.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.limiti = s.get("limiti") or []
        self.letta = float(s.get("letta") or 0)
        self.piano = s.get("piano") or ""
        self.prossima = float(s.get("prossima") or 0)
        self.errori = int(s.get("errori") or 0)
        self.rifiutato_mtime = s.get("rifiutato_mtime")

    def _salva(self):
        try:
            self.file_stato.parent.mkdir(parents=True, exist_ok=True)
            self.file_stato.write_text(json.dumps({"limiti": self.limiti, "letta": self.letta, "piano": self.piano,
                                                   "prossima": self.prossima, "errori": self.errori,
                                                   "rifiutato_mtime": self.rifiutato_mtime}), encoding="utf-8")
        except OSError as e:
            self.log("quota: stato non salvato:", e)

    # ---------------------------------------------------------------- credenziali
    def credenziali(self):
        """(token, scadenza in s, piano, mtime del file) dal login di Claude Code; token "" se non c'è."""
        f = self.cartella / ".credentials.json"
        try:
            mtime = f.stat().st_mtime_ns
            o = json.loads(f.read_text(encoding="utf-8")).get("claudeAiOauth") or {}
        except (OSError, ValueError, AttributeError):
            return "", 0.0, "", None
        token = o.get("accessToken") or ""
        scade = float(o.get("expiresAt") or 0) / 1000
        piano = {"max": "Max", "pro": "Pro", "team": "Team", "enterprise": "Enterprise"}.get(o.get("subscriptionType"), "")
        return (token if isinstance(token, str) else ""), scade, piano, mtime

    # ---------------------------------------------------------------- lettura
    def leggi_ora(self, adesso=None):
        """Una lettura se è il momento. True se ha chiesto al servizio (andata bene o no)."""
        adesso = adesso or time.time()
        if not self.permesso() or adesso < self.prossima:
            return False
        token, scade, piano, mtime = self.credenziali()
        if not token:
            self._esito(adesso, errore="Claude Code non ha un accesso con l'abbonamento su questo PC")
            return False
        if scade and scade < adesso + 30:
            self._esito(adesso, errore="accesso di Claude Code scaduto: si rinnova appena Claude Code lavora",
                        attesa=OGNI)
            return False
        if self.rifiutato_mtime is not None and mtime == self.rifiutato_mtime:
            self._esito(adesso, errore="Anthropic non accetta l'accesso: si riprova quando Claude Code lo rinnova",
                        attesa=OGNI)
            return False
        q = urllib.request.Request(URL, headers={"Authorization": f"Bearer {token}",
                                                 "anthropic-beta": "oauth-2025-04-20",
                                                 "User-Agent": "symbiodeck-jarvis"})
        try:
            with urllib.request.urlopen(q, timeout=15) as r:
                dati = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                self._esito(adesso, errore="troppe letture: si aspetta", attesa=max(self._ritardo(), _ritardo_da(e)))
            elif e.code == 401:
                self.rifiutato_mtime = mtime
                self._esito(adesso, errore="Anthropic non accetta l'accesso: si riprova quando Claude Code lo rinnova")
            else:
                self._esito(adesso, errore=f"quota non letta (HTTP {e.code})")
            return True
        except (OSError, ValueError) as e:
            self._esito(adesso, errore=f"quota non letta: {e}")
            return True
        limiti = leggi_risposta(dati)
        if not limiti:
            self._esito(adesso, errore="risposta della quota non riconosciuta (il servizio è cambiato?)")
            return True
        with self.blocco:
            self.limiti, self.letta, self.piano, self.errore = limiti, adesso, piano, ""
            self.errori, self.prossima, self.rifiutato_mtime = 0, adesso + OGNI, None
        self._salva()
        self.cambiata()
        return True

    def _ritardo(self):
        return min(MAX_ATTESA, 60 * 2 ** max(0, self.errori))   # 2, 4, 8… minuti (errori già contati)

    def _esito(self, adesso, errore, attesa=None):
        with self.blocco:
            self.errori += 1
            self.errore = errore
            self.prossima = adesso + (attesa if attesa is not None else self._ritardo())
        if self.errori == 1 or self.errori % 10 == 0:
            self.log("quota Claude:", errore)
        self._salva()
        self.cambiata()

    def ciclo(self):
        while True:
            try:
                self.leggi_ora()
            except Exception as e:   # mai fermare Jarvis per questo
                self.log("quota Claude:", repr(e))
            time.sleep(15)

    # ---------------------------------------------------------------- per l'emergenza e per il tablet
    def oltre(self, soglia, adesso=None):
        """Il limite più pieno tra sessione e settimana se è a `soglia`% o oltre (e non si è già azzerato), altrimenti
        None. Con una lettura troppo vecchia, None: si decide solo con numeri freschi."""
        adesso = adesso or time.time()
        if not soglia or adesso - self.letta > VECCHIA:
            return None
        pieni = [l for l in self.limiti if l["nome"] in ("sessione", "settimana") and l["percento"] >= soglia
                 and not (l.get("azzera") and l["azzera"] <= adesso)]
        return max(pieni, key=lambda l: l["percento"]) if pieni else None

    def motivo(self, l, adesso=None):
        frase = f"{ETICHETTE.get(l['nome'], 'la quota')} di Claude è al {round(l['percento'])}%"
        return frase + (f", si azzera {quando(l['azzera'], adesso)}" if l.get("azzera") else "")

    def stato(self, adesso=None):
        adesso = adesso or time.time()
        with self.blocco:
            limiti = [dict(l) for l in self.limiti]
            letta, errore, piano = self.letta, self.errore, self.piano
        for l in limiti:
            if l.get("azzera") and l["azzera"] <= adesso:
                l["percento"], l["azzerata"] = 0.0, True   # passato l'orario: si mostra vuota fino alla lettura dopo
            l["quando"] = quando(l.get("azzera"), adesso)
        return {"limiti": limiti, "letta": letta, "eta": round(adesso - letta) if letta else None,
                "errore": errore, "piano": piano, "attiva": bool(self.permesso())}


def _ritardo_da(e):
    """Retry-After (secondi o data) di una risposta 429/503; 5 minuti se manca."""
    v = e.headers.get("Retry-After") if getattr(e, "headers", None) else None
    if not v:
        return 300
    try:
        return max(0, float(v))
    except ValueError:
        try:
            return max(0.0, parsedate_to_datetime(v).timestamp() - time.time())
        except (TypeError, ValueError):
            return 300
