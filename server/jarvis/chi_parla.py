"""Chi parla durante l'ascolto di seguito (dopo una risposta Jarvis ascolta senza «Hey Jarvis").

L'utente (2026-12-16): «va bene il microfono aperto per avere una discussione più naturale ma deve capire i contesti e
anche quando parlo io o una voce lontana della stanza». Due filtri, solo sulle frasi senza parola chiave:

1. Voce vicina (`VoceUtente`): il volume del parlato di ogni frase detta dopo «Hey Jarvis» (quindi tua, alla tua
   distanza) fa da riferimento; una frase di seguito molto più bassa (di `margine_db`) è una voce lontana della
   stanza, una TV, un telefono: si scarta senza trascriverla. Il riferimento resta in jarvis-dati/voce-utente.json.
2. Contesto (`per_jarvis`): la frase trascritta, con l'ultima cosa detta da Jarvis, a un modello veloce: «era
   rivolta a Jarvis?». Prima delle regole senza modello: «Jarvis» nella frase → sì; una o due parole a caso o
   un'allucinazione del riconoscimento → no.
"""
import json
import math
import re
from pathlib import Path


def livello_db(rms):
    """dBFS di un rms tra 0 e 1."""
    return 20 * math.log10(max(float(rms), 1e-6))


def livello_frase(livelli):
    """Il volume del parlato di una frase: il 70° percentile dei blocchi con voce (le sillabe forti, non le code)."""
    v = sorted(livelli or [])
    if not v:
        return None
    return v[min(len(v) - 1, int(len(v) * 0.7))]


class VoceUtente:
    def __init__(self, file=None, margine_db=12.0):
        self.file = Path(file) if file else None
        self.margine_db = float(margine_db)
        self.livello = None
        self.n = 0
        if self.file:
            try:
                d = json.loads(self.file.read_text(encoding="utf-8"))
                self.livello, self.n = float(d["livello"]), int(d.get("n", 1))
            except (OSError, ValueError, KeyError, TypeError):
                pass

    def aggiorna(self, db):
        """Una frase detta dopo «Hey Jarvis»: è la tua voce. Media mobile (le prime frasi pesano di più)."""
        if db is None:
            return
        self.n += 1
        peso = max(0.2, 1.0 / self.n)
        self.livello = db if self.livello is None else self.livello + peso * (db - self.livello)
        if self.file:
            try:
                self.file.write_text(json.dumps({"livello": round(self.livello, 1), "n": min(self.n, 50)}),
                                     encoding="utf-8")
            except OSError:
                pass

    def lontana(self, db):
        """True se una frase di seguito è troppo bassa per essere tua. Senza riferimento non si scarta niente."""
        return self.livello is not None and db is not None and db < self.livello - self.margine_db


SISTEMA_CONTESTO = (
    "Sei il filtro dell'ascolto di Jarvis, l'assistente vocale di un PC. Dopo una risposta Jarvis tiene il microfono "
    "aperto e sente anche la stanza: altre persone che parlano tra loro, TV, video, telefonate, frasi in altre "
    "lingue. Ti do l'ultima cosa detta da Jarvis e una frase sentita senza «Hey Jarvis». Decidi se la frase era "
    "rivolta a Jarvis (una risposta alla sua domanda, un seguito della conversazione, una nuova richiesta, un "
    "comando per il PC) oppure no. L'utente parla italiano. Rispondi solo SI o NO.")

_JARVIS = re.compile(r"\b(?:jarvis|jarvi|giarvis|gervis)\b", re.I)


def per_jarvis_senza_modello(testo):
    """True / False quando basta una regola, None quando serve il modello."""
    t = " ".join(str(testo or "").split()).strip(" .,!?")
    if not t:
        return False
    if _JARVIS.search(t):
        return True
    return None


def chiedi_contesto(testo, ultimo_detto=""):
    return f"Ultima cosa detta da Jarvis: «{ultimo_detto or '(niente)'}»\nFrase sentita: «{testo}»"


def leggi_si_no(risposta):
    """True (sì), False (no), None (risposta strana: si tiene la frase)."""
    r = str(risposta or "").strip().strip("*«»\"' .").upper()
    if r.startswith(("SI", "SÌ", "YES")):
        return True
    if r.startswith("NO"):
        return False
    return None


def per_jarvis(testo, ultimo_detto="", chiedi=None):
    """La frase di seguito era per Jarvis? `chiedi(sistema, testo)` → risposta del modello (o None). Nel dubbio sì:
    perdere una tua frase è peggio che rispondere a una frase della stanza."""
    regola = per_jarvis_senza_modello(testo)
    if regola is not None:
        return regola
    if chiedi is None:
        return True
    try:
        esito = leggi_si_no(chiedi(SISTEMA_CONTESTO, chiedi_contesto(testo, ultimo_detto)))
    except Exception:
        esito = None
    return True if esito is None else esito
