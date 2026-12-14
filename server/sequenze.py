"""Scorciatoie a più passi (dal 2026-11-29). Nel campo "Tasti" di una scorciatoia, oltre a una combinazione
(ctrl+shift+m), si possono mettere più passi separati da ";":

    win+d; attendi 500; apri:Steam; alexa:spegni le luci; scrivi:ciao a tutti; invio

Passi:
  ctrl+c                 una combinazione di tasti (gli stessi nomi di sempre)
  attendi 500            una pausa in millisecondi (anche "attendi 2s"; al massimo 10 s per passo)
  apri:<nome>            un'app della griglia del pannello (per nome) oppure un indirizzo http(s)://
  scrivi:<testo>         scrive il testo nella finestra davanti (anche lettere accentate)
  alexa:<comando>        un comando ad Alexa (sezione Casa), es. "alexa:spegni la tv"
  davanti:<nome>         porta in primo piano la finestra di un'app già aperta (nome del programma o parte del
                         titolo, es. "davanti:Claude"); se non è aperta la apre dalla griglia (dal 2026-11-30)
  jarvis:<cosa>          ascolta (come "Hey Jarvis"), sì / no (risponde alla domanda o conferma in corso),
                         zitto (smette di parlare), rapporto (stato di CPU, GPU e memoria detto da Jarvis, senza
                         Claude) (dal 2026-11-30, per i gesti)
Al massimo 16 passi e 15 s di pause in tutto. Idea dalle "sequence" di MacroPads in Homedroid (GPL-3.0), riscritta.
"""
import re

MAX_PASSI = 16
MAX_ATTESA_PASSO = 10_000
MAX_ATTESA_TOTALE = 15_000
_ATTESA = re.compile(r"^(?:attendi|aspetta|pausa|wait)\s+(\d+(?:[.,]\d+)?)\s*(ms|s|sec|secondi?)?$", re.I)
_PREFISSO = re.compile(r"^(apri|open|scrivi|testo|text|alexa|casa|davanti|jarvis)\s*:\s*(.*)$", re.I | re.S)
# jarvis:<cosa> -> l'azione per il pannello
JARVIS = {"ascolta": "ascolta", "ascoltami": "ascolta", "sì": "si", "si": "si", "ok": "si", "conferma": "si",
          "no": "no", "annulla": "no", "zitto": "zitto", "taci": "zitto", "basta": "zitto",
          "rapporto": "rapporto", "stato": "rapporto", "status": "rapporto"}


def e_sequenza(testo):
    """True se il testo usa i passi (più di una combinazione o un passo speciale)."""
    t = str(testo or "")
    return ";" in t or bool(_PREFISSO.match(t.strip())) or bool(_ATTESA.match(t.strip()))


def leggi(testo, leggi_tasti, casa_valida=None):
    """Testo -> [("tasti", [codici]) | ("attendi", ms) | ("apri", nome) | ("scrivi", testo) | ("alexa", comando)].
    `leggi_tasti` è quella del pannello (ValueError per i tasti sconosciuti); `casa_valida` controlla i comandi
    Alexa (casa.pulisci_comando). ValueError con un messaggio chiaro se qualcosa non va."""
    pezzi = [p.strip() for p in str(testo or "").split(";")]
    pezzi = [p for p in pezzi if p]
    if not pezzi:
        raise ValueError("scorciatoia vuota")
    if len(pezzi) > MAX_PASSI:
        raise ValueError(f"troppi passi: al massimo {MAX_PASSI}")
    passi, totale = [], 0
    for n, p in enumerate(pezzi, 1):
        m = _ATTESA.match(p)
        if m:
            valore = float(m[1].replace(",", "."))
            ms = int(valore * 1000) if (m[2] or "ms").lower().startswith("s") else int(valore)
            if not 0 <= ms <= MAX_ATTESA_PASSO:
                raise ValueError(f"passo {n}: pausa da 0 a {MAX_ATTESA_PASSO // 1000} secondi")
            totale += ms
            passi.append(("attendi", ms))
            continue
        m = _PREFISSO.match(p)
        if m:
            tipo, valore = m[1].lower(), m[2].strip()
            if not valore:
                raise ValueError(f"passo {n}: manca cosa {tipo}")
            if tipo in ("apri", "open"):
                passi.append(("apri", valore[:300]))
            elif tipo in ("scrivi", "testo", "text"):
                passi.append(("scrivi", valore[:500]))
            elif tipo == "davanti":
                passi.append(("davanti", valore[:100]))
            elif tipo == "jarvis":
                if valore.lower() not in JARVIS:
                    raise ValueError(f"passo {n}: jarvis:ascolta, jarvis:sì, jarvis:no, jarvis:zitto o jarvis:rapporto")
                passi.append(("jarvis", JARVIS[valore.lower()]))
            else:
                passi.append(("alexa", casa_valida(valore) if casa_valida else valore[:200]))
            continue
        try:
            passi.append(("tasti", leggi_tasti(p)))
        except ValueError as e:
            raise ValueError(f"passo {n} ({p}): {e}") from None
    if totale > MAX_ATTESA_TOTALE:
        raise ValueError(f"troppe pause: al massimo {MAX_ATTESA_TOTALE // 1000} secondi in tutto")
    return passi


def normalizza(testo):
    """Come si salva: le combinazioni in minuscolo, il resto (testo da scrivere, comandi) com'è."""
    fuori = []
    for p in (x.strip() for x in str(testo or "").split(";")):
        if not p:
            continue
        fuori.append(p if _PREFISSO.match(p) else p.lower())
    return "; ".join(fuori)


_PREFISSI_VOCE = re.compile(r"^(?:(?:hey|ehi|ok)\s+)?jarvis\b\s*", re.I)
_VERBI_VOCE = re.compile(r"^(?:attiva|avvia|esegui|lancia|fai|metti|apri)\s+", re.I)


def _norm_voce(testo):
    t = re.sub(r"[^\w\s]", " ", str(testo or "").lower())
    t = " ".join(t.split())
    t = _PREFISSI_VOCE.sub("", t).strip()
    return t


def pulisci_voce(testo):
    """Frase (o più frasi separate da ',' o '|') che attiva la scorciatoia a voce con Jarvis."""
    parti = [" ".join(p.split()) for p in re.split(r"[,|]", str(testo or ""))]
    parti = [p for p in parti if len(_norm_voce(p)) >= 2]
    return ", ".join(parti)[:80]


def cerca_vocale(frase, scorciatoie):
    """Restituisce la scorciatoia configurata la cui frase vocale corrisponde a `frase`, oppure None."""
    norm = _norm_voce(frase)
    if len(norm) < 2:
        return None
    senza_verbo = _VERBI_VOCE.sub("", norm).strip()
    candidati = {norm}
    if len(senza_verbo) >= 2:
        candidati.add(senza_verbo)
    migliore, lunghezza = None, 0
    for s in scorciatoie or ():
        voce = s.get("voce")
        if not voce:
            continue
        for alias in re.split(r"[,|]", str(voce)):
            a = _norm_voce(alias)
            if len(a) < 2:
                continue
            a_sv = _VERBI_VOCE.sub("", a).strip()
            if a in candidati or (len(a_sv) >= 2 and a_sv in candidati):
                if len(a) > lunghezza:
                    migliore, lunghezza = s, len(a)
    return migliore


def esegui(passi, azioni, dormi):
    """Esegue i passi in ordine. `azioni` = {"tasti": f(codici), "apri": f(nome), "scrivi": f(testo),
    "alexa": f(comando), "davanti": f(nome), "jarvis": f(cosa)}; `dormi(secondi)`. Si ferma al primo errore (ValueError con il numero del passo)."""
    for n, (tipo, valore) in enumerate(passi, 1):
        if tipo == "attendi":
            dormi(valore / 1000)
            continue
        try:
            azioni[tipo](valore)
        except ValueError as e:
            raise ValueError(f"passo {n}: {e}") from None
        if tipo == "tasti":
            dormi(0.05)   # la finestra davanti deve vedere i tasti prima del passo dopo
