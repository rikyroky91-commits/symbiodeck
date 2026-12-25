"""Jarvis e Maverick sanno che cosa sono: funzioni, stato di adesso, come si usa ognuna.

Una sola fonte, `web/funzioni.json`, la stessa che riempie l'app (pagina Scopri, tour, suggerimenti) e la pagina della
repo: una funzione nuova si scrive lì e la conoscono tutti. Prima i prompt descrivevano ognuno un pezzo, e a «cosa sai
fare?» o «come si usa Touch OS?» rispondeva il modello a memoria, inventando.

- `rispondi(testo, imp)`: «chi sei», «cosa sai fare», «come si usa la sentinella», «cosa hai acceso», «dammi un
  consiglio» hanno la risposta pronta, senza modello;
- `identita(imp)` e `elenco()`: i blocchi per i prompt della voce e dell'esecutore;
- `per_pilota(imp)`: quello che serve a Maverick per non confondere le finestre di SymbioDeck con quelle dell'utente.
"""
import json
import random
import re
import unicodedata
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "web" / "funzioni.json"
_cache = {"mtime": None, "dati": {"versione": "", "gruppi": [], "funzioni": []}}
# parole comuni che sono anche nomi alternativi: valgono in «come si usa…», non in «cos'è…» (che può essere una domanda
# qualunque: «cos'è una foto?»)
_COMUNI = {"voce", "schermo", "mouse", "tempo", "tv", "casa", "luci", "foto", "telefono", "gioco", "giochi", "app",
           "note", "notte", "coda", "stop", "timer", "sveglia", "volto", "pin", "lavoro", "compito", "agente", "mani",
           "scheda", "scorri", "monitor", "stanza", "suoni", "frecce", "touch", "veloce", "scrivania", "ricordi",
           "allarme", "telecamera", "tablet", "webcam", "visore", "privacy", "sicurezza", "fps", "temperature",
           "modelli", "profilo", "macro", "meteo", "iphone", "android", "claude", "gemini", "locale", "offline"}


def catalogo():
    """Il catalogo delle funzioni (riletto se il file cambia); vuoto se manca, mai un'eccezione."""
    try:
        m = FILE.stat().st_mtime_ns
        if m != _cache["mtime"]:
            _cache.update(dati=json.loads(FILE.read_text(encoding="utf-8")), mtime=m)
    except (OSError, ValueError):
        pass
    return _cache["dati"]


def _norm(testo) -> str:
    t = unicodedata.normalize("NFD", str(testo or "").lower().replace("’", "'"))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^\w' ]+", " ", t).split())


def _senza_articolo(t) -> str:
    return re.sub(r"^(?:(?:il|lo|la|i|gli|le|un|uno|una|del|della|dei|delle|con|per|quella|quello|modalita|funzione) |"
                  r"l'|un'|dell')+", "", t).strip()


def trova(nome):
    """La funzione con quel nome o soprannome, o None."""
    n = _senza_articolo(_norm(nome))
    if not n:
        return None
    for f in catalogo()["funzioni"]:
        if n in {_senza_articolo(_norm(x)) for x in [f["nome"], f["id"].replace("_", " "), *f["alias"]]}:
            return f
    return None


# ---------------------------------------------------------------- lo stato di adesso
_MOTORI = {"live": "Gemini Live", "gemini": "Gemini", "sonnet": "Claude Sonnet", "haiku": "Claude Haiku"}


def stato(imp) -> str:
    """Una frase su come è messo adesso («Maverick è acceso con Gemini Live, Turbo è spento…»)."""
    imp = imp or {}
    if imp.get("privata"):
        return "Sono in modalità privata: tutto resta su questo PC."
    mav = imp.get("pilota_attivo", True)
    pezzi = [f"Maverick è acceso con {_MOTORI.get(imp.get('modello_pilota'), 'Claude')}" if mav else "Maverick è spento"]
    if mav:
        pezzi.append("Turbo è acceso" if imp.get("turbo") else "Turbo è spento")
    if imp.get("holodesk_attivo"):
        pezzi.append("Holo Desk è acceso")
    voce = str(imp.get("modello_voce") or "haiku")
    pezzi.append("per parlare uso " + ("Gemini" if voce == "gemini" else f"Claude {voce.capitalize()}"))
    return ", ".join(pezzi) + "."


# ---------------------------------------------------------------- domande su di sé, senza modello
_PREMESSA = r"^(?:(?:ehi |hey )?jarvis )?(?:senti |scusa |allora |ma |e |mi (?:dici|spieghi|sai dire) )*"
_CHI = re.compile(_PREMESSA + r"(?:chi sei(?: tu)?|(?:che )?cosa sei|presentati|parlami di te|come ti chiami|"
                              r"che (?:cos'e|cosa e) (?:symbiodeck|simbiodeck))$")
_COSA_SAI = re.compile(_PREMESSA + r"(?:(?:che )?cos(?:a|') ?(?:sai|puoi|riesci a) fare(?: per me)?|"
                                   r"(?:quali sono|dimmi|elencami) (?:le )?(?:tue )?(?:funzioni|capacita)|"
                                   r"(?:che )?cosa (?:ti )?posso (?:chiederti|chiedere|fare con te)|aiuto|help)"
                                   r"(?: (?P<ambito>(?:con|in|sullo|sul|a|per|nel|nella) .{3,30}))?$")
_COME = re.compile(_PREMESSA + r"(?:come (?:si (?:usa|usano|attiva|accende|fa a usare)|funziona(?:no)?|(?:posso )?usare|uso|"
                               r"attivo|accendo|faccio a usare)|a (?:che )?cosa serv(?:e|ono)|spiegami(?: come (?:si usa|"
                               r"funziona))?|insegnami(?: a usare)?|(?P<cose>(?:che )?cos'e|(?:che )?cosa e)) (?P<nome>.{2,40})$")
_ACCESO = re.compile(_PREMESSA + r"(?:cos(?:a|') ?(?:hai|e) (?:di )?(?:acceso|attivo)|come sei (?:messo|configurato|"
                                 r"impostato)|(?:che|quali) modell[oi] (?:usi|stai usando)|con (?:che|quale) (?:modello|"
                                 r"cervello) (?:lavori|giri))$")
_CONSIGLIO = re.compile(_PREMESSA + r"(?:dammi|dimmi|hai) (?:un |qualche )?(?:consigli?o?|suggeriment[oi]|trucc(?:o|hi))"
                                    r"(?: per usarti(?: meglio)?)?$")
_AMBITI = [("casa", r"casa|luci|alexa|sicurezza"), ("mani", r"mani|gesti|webcam|touch|holo"),
           ("schermo", r"schermo|mouse|maverick|finestre|browser"), ("dispositivi", r"tablet|telefono|iphone|visore|quest"),
           ("pc", r"\bpc\b|computer|gioc"), ("cervello", r"modell|privac|cervell"), ("voce", r"voce|parlar")]


def _unisci(voci):
    voci = [v for v in voci if v]
    return voci[0] if len(voci) == 1 else ", ".join(voci[:-1]) + " e " + voci[-1]


def _minuscola(nome):
    """Il nome dentro una frase: minuscolo se è una descrizione, com'è se è un nome proprio («Touch OS»)."""
    propri = ("Maverick", "Turbo", "Touch", "Holo", "Face", "Quest", "Alexa", "FPS", "TV")
    return nome if nome.split()[0].rstrip(",:") in propri or nome[:2].isupper() or nome.startswith("iPhone") \
        else nome[0].lower() + nome[1:]


def spiega(f) -> str:
    """Come si usa una funzione, da dire a voce."""
    parti = [f["breve"], " ".join(f["passi"][:2])]
    if f["frasi"]:
        parti.append(f"Per esempio: «{f['frasi'][0]}».")
    if f["serve"]:
        serve = "; ".join(s[0].lower() + s[1:] for s in f["serve"])
        parti.append(f"Ti serve: {serve}.")
    return " ".join(p for p in parti if p)


def consiglio(imp=None, scelta=random.choice) -> str:
    f = scelta([x for x in catalogo()["funzioni"] if x["frasi"]] or [None])
    if f is None:
        return ""
    return f"Prova a dirmi «{f['frasi'][0]}». {f['breve']}"


def rispondi(testo, imp=None):
    """La risposta pronta a una domanda su di sé, o None (la frase va avanti per la sua strada)."""
    t = _norm(testo)
    if not t or len(t) > 90 or not catalogo()["funzioni"]:
        return None
    if _CHI.match(t):
        return ("Sono Jarvis, la voce di SymbioDeck, e vivo in questo PC. Quando c'è da usare lo schermo guida Maverick, "
                "i lavori lunghi li fa un altro agente, e con Touch OS puoi comandare Windows con le mani. "
                "Se vuoi sapere altro chiedimi cosa so fare.")
    m = _COSA_SAI.match(t)
    if m:
        ambito = m.group("ambito") or ""
        gruppo = next((g for g, r in _AMBITI if re.search(r, ambito)), "") if ambito else ""
        if ambito and not gruppo:
            return None                  # «cosa sai fare con Excel»: non è nel catalogo, risponde il modello
        dati = catalogo()
        if gruppo:
            nomi = [_minuscola(f["nome"]) for f in dati["funzioni"] if f["gruppo"] == gruppo]
            titolo = next(g["nome"] for g in dati["gruppi"] if g["id"] == gruppo)
            return f"{titolo}: {_unisci(nomi)}. Dimmi «come si usa» e il nome, e te lo spiego."
        return ("Parlo con te e faccio lavori veri sul PC: file, programmi, ricerche. Con Maverick uso lo schermo al posto "
                "tuo, con Touch OS e Holo Desk lo comandi con le mani. Poi luci e TV di casa, promemoria, la sentinella, "
                "il tablet, il telefono e il visore. Chiedimi «come si usa» seguito da una di queste, oppure guarda la "
                "pagina Scopri dell'app.")
    if _ACCESO.match(t):
        return stato(imp)
    if _CONSIGLIO.match(t):
        return consiglio(imp) or None
    m = _COME.match(t)
    if m:
        f = trova(m.group("nome"))
        if f is None or (m.group("cose") and _senza_articolo(m.group("nome")) in _COMUNI):
            return None
        return spiega(f)
    return None


# ---------------------------------------------------------------- blocchi per i prompt
def identita(imp=None) -> str:
    """Per la voce e per l'esecutore: di che cosa fanno parte e com'è messo il sistema."""
    return ("\n\n## Che cosa sei\n"
            "Fai parte di SymbioDeck, che gira su questo PC Windows. Jarvis è la voce; Maverick è il pilota che vede lo "
            "schermo e usa mouse e tastiera, Turbo la sua corsia veloce; l'esecutore fa i lavori lunghi con file e "
            "comandi; Holo Desk è la scrivania a mani libere e Touch OS fa usare tutto Windows con le mani davanti alla "
            "webcam; il tablet, il telefono e il Quest 3 sono i tuoi altri corpi. L'app sul PC si chiama Symbiodeck: lì "
            "l'utente trova tutte le funzioni (pagina Scopri), le impostazioni e il tour guidato.\n"
            f"All'avvio: {stato(imp)}\n")


def elenco() -> str:
    """Per la voce: tutto quello che SymbioDeck sa fare, in poche righe, per non inventare e non dire «non posso»."""
    d = catalogo()
    if not d["funzioni"]:
        return ""
    righe = [f"- {g['nome']}: " + "; ".join(_minuscola(f["nome"]) for f in d["funzioni"] if f["gruppo"] == g["id"])
             for g in d["gruppi"]]
    return ("\n\n## Cosa sai fare\n" + "\n".join(righe) +
            "\nSe l'utente chiede una cosa che una di queste funzioni fa, proponila o usala. Se chiede una cosa che non è qui "
            "e che non sai fare con pilota o esegui, dillo: non inventare funzioni.\n")


def nota_stato(testo, imp) -> str:
    """Lo stato di adesso accanto alla domanda, solo se la domanda parla di SymbioDeck (le impostazioni cambiano dopo
    l'avvio, il prompt no)."""
    if re.search(r"\b(?:maverick|marverick|turbo|holo ?desk|touch ?os|modalita|pilota|symbiodeck|acces[oa]|attiv[oa]|"
                 r"spent[oa]|impostazion\w+|modell[oi])\b", _norm(testo)):
        return f" [stato di SymbioDeck adesso: {stato(imp)}]"
    return ""


def per_pilota(imp=None) -> str:
    return ("\n\n## Chi sei\n"
            "Sei Maverick, il pilota dello schermo di SymbioDeck. Jarvis è la tua voce, l'esecutore è chi lavora con file e "
            "comandi. Le finestre «Symbiodeck», «Holo Desk» e «Pannello PC» sono tue: non chiuderle e non scriverci "
            "dentro, a meno che l'utente non parli proprio di quelle. La sfera in alto, le frecce e i riquadri sono la tua "
            "sovrimpressione: tu non li vedi nei fotogrammi e non si cliccano.\n"
            "Se la richiesta è accendere o cambiare qualcosa di SymbioDeck (Turbo, Touch OS, la voce, la sentinella), non "
            "cercarlo nelle impostazioni di Windows: è nell'app Symbiodeck.\n"
            f"Adesso: {stato(imp)}\n")
