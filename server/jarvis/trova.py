"""Trova sullo schermo un bersaglio detto a parole («il campo di ricerca», «il secondo risultato», «Invia»).

Idea da Freefall (https://github.com/walidboulanouar/freefall, MIT, `src/freefall/live/resolve.py` e
`live/agent.py`), riscritta da zero per Windows e in italiano. Ordine, dal più economico:
1. UI Automation della finestra davanti: zero costo di modello, pochi millisecondi. Si capiscono il ruolo
   («campo», «pulsante», «link», «scheda»...), il numero d'ordine («il secondo», «l'ultimo») e le parole del nome;
2. Gemini sul fotogramma più recente (riquadro `box_2d` nella scala 0-1000 su cui Gemini è allenato).

Il pilota Live non manda più coordinate «a occhio»: nomina il bersaglio e questo modulo lo trova. Un clic su
coordinate libere passa solo vicino a qualcosa che `trova` ha restituito (`vicino_a_riferimento`).

`scegli` e `vicino_a_riferimento` sono puri (si provano senza Windows); `da_uia` usa schermo_mcp.
"""
import json
import re
from dataclasses import dataclass

from . import rischio

TOLLERANZA = 15          # nella scala 0-1000: un clic «libero» entro così da un riferimento è accettato
PUNTEGGIO_MINIMO = 0.5   # parte delle parole della descrizione che deve stare nel nome del controllo

TIPI_TESTO = {"EditControl", "ComboBoxControl", "DocumentControl"}
TIPI_PULSANTE = {"ButtonControl", "SplitButtonControl", "MenuItemControl", "HyperlinkControl", "CheckBoxControl",
                 "RadioButtonControl", "TabItemControl"}
RUOLI = {
    "campo": TIPI_TESTO, "casella di testo": TIPI_TESTO, "barra": TIPI_TESTO, "barra di ricerca": TIPI_TESTO,
    "barra degli indirizzi": TIPI_TESTO, "riquadro": TIPI_TESTO, "box": TIPI_TESTO, "input": TIPI_TESTO,
    "pulsante": TIPI_PULSANTE, "bottone": TIPI_PULSANTE, "tasto": TIPI_PULSANTE, "icona": TIPI_PULSANTE,
    "link": {"HyperlinkControl"}, "collegamento": {"HyperlinkControl"},
    "casella": {"CheckBoxControl", "EditControl"}, "spunta": {"CheckBoxControl"}, "checkbox": {"CheckBoxControl"},
    "opzione": {"RadioButtonControl", "ListItemControl", "MenuItemControl"},
    "scheda": {"TabItemControl"}, "tab": {"TabItemControl"},
    "menu": {"MenuItemControl", "MenuBarControl", "SplitButtonControl"}, "voce": {"MenuItemControl", "ListItemControl",
                                                                                  "TreeItemControl"},
    "risultato": {"ListItemControl", "HyperlinkControl", "DataItemControl", "TreeItemControl"},
    "elemento": {"ListItemControl", "TreeItemControl", "DataItemControl"},
    "cursore": {"SliderControl"}, "slider": {"SliderControl"},
}
ORDINALI = {"primo": 1, "prima": 1, "secondo": 2, "seconda": 2, "terzo": 3, "terza": 3, "quarto": 4, "quarta": 4,
            "quinto": 5, "quinta": 5, "sesto": 6, "sesta": 6, "settimo": 7, "settima": 7, "ottavo": 8, "ottava": 8,
            "nono": 9, "nona": 9, "decimo": 10, "decima": 10, "ultimo": -1, "ultima": -1, "penultimo": -2,
            "penultima": -2, "first": 1, "second": 2, "third": 3, "last": -1}
_VUOTE = {"il", "lo", "la", "i", "gli", "le", "l", "un", "uno", "una", "di", "del", "dello", "della", "dei", "degli",
          "delle", "nel", "nello", "nella", "nei", "negli", "nelle", "sul", "sullo", "sulla", "sui", "sugli", "sulle",
          "a", "al", "allo", "alla", "ai", "agli", "alle", "in", "con", "per", "che", "dove", "c", "e", "ed", "da",
          "dal", "dalla", "su", "clicca", "premi", "tocca", "apri", "scegli", "seleziona", "quello", "quella",
          "the", "on", "of", "to", "click", "press", "scritto", "chiamato", "chiamata", "con scritto"}


# Parole che nelle interfacce si scrivono in un altro modo («campo di ricerca» → «Cerca», app in inglese)
_GRUPPI = [{"cerca", "ricerca", "cercare", "search", "trova", "find"}, {"invia", "send", "manda"},
           {"indietro", "back"}, {"avanti", "forward", "next", "successivo"}, {"chiudi", "close", "esci"},
           {"impostazioni", "settings", "opzioni", "options"}, {"accedi", "login", "entra", "sign"},
           {"salva", "save"}, {"apri", "open"}, {"nuovo", "nuova", "new", "crea"}, {"messaggio", "message"},
           {"indirizzo", "address", "url"}, {"menu", "menù"}, {"rispondi", "reply"}, {"elimina", "delete", "cestino"}]
SINONIMI = {p: g for g in _GRUPPI for p in g}


@dataclass
class Candidato:
    nome: str
    tipo: str
    x: int          # centro, pixel veri dello schermo
    y: int
    larghezza: int = 0
    altezza: int = 0
    valore: str = ""


def _parole(testo):
    return [p for p in re.split(r"[^\w]+", rischio.normalizza(testo).lower()) if p]


def capisci(descrizione):
    """(tipi ammessi o None, ordinale o None, parole del nome, nome esatto tra virgolette o "")."""
    norm = rischio.normalizza(descrizione).lower()
    esatto = ""
    m = re.search(r"[«\"“']([^»\"”']{1,80})[»\"”']", rischio.normalizza(descrizione))
    if m:
        esatto = m.group(1).strip().lower()
    tipi = None
    for ruolo in sorted(RUOLI, key=len, reverse=True):     # «barra di ricerca» prima di «barra»
        if re.search(rf"\b{re.escape(ruolo)}\b", norm):
            tipi = RUOLI[ruolo]
            norm = re.sub(rf"\b{re.escape(ruolo)}\b", " ", norm)
            break
    ordinale = None
    parole = []
    for p in _parole(norm):
        if p in ORDINALI and ordinale is None:
            ordinale = ORDINALI[p]
        elif p.isdigit() and ordinale is None and len(p) <= 2 and not esatto:
            ordinale = int(p)
        elif p not in _VUOTE:
            parole.append(p)
    if esatto:
        parole = _parole(esatto)
    return tipi, ordinale, parole, esatto


def _punteggio(parole, esatto, c: Candidato) -> float:
    nome = rischio.normalizza(c.nome).lower()
    if esatto:
        return 1.0 if nome == esatto else (0.8 if esatto in nome else 0.0)
    if not parole:
        return 1.0
    testo = set(_parole(c.nome + " " + c.valore))
    if not testo:
        return 0.0
    presenti = 0
    for p in parole:
        varianti = SINONIMI.get(p, {p})
        if (varianti & testo) or (len(p) >= 4 and any(t.startswith(p[:max(4, len(p) - 2)]) for t in testo)):
            presenti += 1
    bonus = 0.1 if " ".join(parole) == nome else 0.0
    return presenti / len(parole) + bonus


def scegli(descrizione, candidati):
    """Il candidato che corrisponde alla descrizione, o None. I candidati sono in ordine di lettura."""
    tipi, ordinale, parole, esatto = capisci(descrizione)
    if tipi is not None:
        candidati = [c for c in candidati if c.tipo in tipi]
    if not parole and not esatto and tipi is None:
        return None          # «quello» da solo: senza ruolo né nome non si sceglie a caso
    punteggi = [(_punteggio(parole, esatto, c), i, c) for i, c in enumerate(candidati)]
    buoni = [t for t in punteggi if t[0] >= PUNTEGGIO_MINIMO]
    if not buoni:
        return None
    migliore = max(t[0] for t in buoni)
    pari = [c for s, _i, c in sorted(buoni, key=lambda t: t[1]) if s >= migliore - 0.01]
    if ordinale is None:
        return pari[0]
    if ordinale < 0:
        return pari[ordinale] if len(pari) >= -ordinale else None
    return pari[ordinale - 1] if len(pari) >= ordinale else None


def in_scala_modello(c: Candidato, geometria):
    """Centro del candidato nella scala 0-1000 del fotogramma (geometria di StreamSchermo), o None se fuori."""
    if not geometria:
        return None
    lx, ly = max(1, geometria["larghezza_vera"]), max(1, geometria["altezza_vera"])
    x = round((c.x - geometria["sinistra"]) * 1000 / lx)
    y = round((c.y - geometria["alto"]) * 1000 / ly)
    if not (0 <= x <= 1000 and 0 <= y <= 1000):
        return None
    return x, y


def vicino_a_riferimento(x, y, riferimenti, tolleranza=TOLLERANZA) -> bool:
    return any(abs(rx - x) <= tolleranza and abs(ry - y) <= tolleranza for rx, ry, *_ in riferimenti)


def punti_grezzi(nome, args, trascina=True):
    """I punti (scala 0-1000) dove agirebbe un'azione di puntamento: clic, trascina e i loro passi. Con
    trascina=False solo i clic: il pilota trascina liberamente perché disegnare (Paint, lavagne) vuol dire proprio
    trascinare in punti scelti a occhio, che `trova` non può dare (2026-12-16: «disegna un orologio» fallito così)."""
    args = args or {}

    def da(d, verbo):
        if verbo in ("clic", "doppio_clic") and "x" in d and "y" in d:
            return [(d["x"], d["y"])]
        if trascina and verbo == "trascina" and all(k in d for k in ("x0", "y0", "x1", "y1")):
            return [(d["x0"], d["y0"]), (d["x1"], d["y1"])]
        return []

    if nome == "passi":
        punti = []
        for a in args.get("azioni") or []:
            if isinstance(a, dict):
                punti += da(a, str(a.get("azione") or ""))
        return punti
    return da(args, nome)


# ---------------------------------------------------------------- Windows: UI Automation e Gemini
def da_uia(finestra="", secondi=1.5):
    """I controlli della finestra davanti (o di `finestra`) come Candidati, in ordine di lettura. Al massimo
    `secondi` di lettura: oltre, meglio Gemini sul fotogramma (vedi schermo_mcp._raccogli)."""
    from . import schermo_mcp
    auto = schermo_mcp._uia()
    out = []
    with auto.UIAutomationInitializerInThread():
        _titolo, trovati = schermo_mcp._raccogli(finestra, "", 300, secondi)
        for c, tipo, nome, valore, attivo in trovati:
            if not attivo:
                continue
            try:
                r = c.BoundingRectangle
                w, h = r.right - r.left, r.bottom - r.top
            except Exception:
                continue
            if w <= 0 or h <= 0:
                continue
            out.append(Candidato(nome, tipo, r.left + w // 2, r.top + h // 2, w, h, valore))
    return out


def da_gemini(descrizione, jpeg, imp, post=None):
    """(x, y) nella scala 0-1000 del fotogramma, chiedendo a Gemini il riquadro del bersaglio; None se non c'è."""
    import base64

    from . import gemini
    modello = (imp or {}).get("gemini_trova_modello") or (imp or {}).get("gemini_modello") or gemini.MODELLO_VOCE
    corpo = {
        "contents": [{"role": "user", "parts": [
            {"text": ("Nella schermata trova questo elemento dell'interfaccia: " + str(descrizione)[:200] +
                      '\nRispondi solo con JSON: {"trovato": true|false, "box_2d": [ymin, xmin, ymax, xmax]} con '
                      "coordinate da 0 a 1000. Se non c'è, trovato=false.")},
            {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(jpeg).decode("ascii")}},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 1200,
                             "thinkingConfig": {"thinkingLevel": "low"}},
    }
    risposta = (post or gemini._post_json)(modello, "generateContent", corpo, 20)
    return leggi_riquadro(gemini._estrai_testo(risposta))


def leggi_riquadro(testo):
    """Centro (x, y) dal JSON di Gemini con box_2d [ymin, xmin, ymax, xmax] 0-1000; None se non trovato."""
    try:
        d = json.loads(re.sub(r"^```(?:json)?|```$", "", str(testo or "").strip()).strip())
    except ValueError:
        return None
    if isinstance(d, list) and d:
        d = d[0]
    if not isinstance(d, dict) or d.get("trovato") is False:
        return None
    box = d.get("box_2d") or d.get("box")
    if not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)):
        return None
    ymin, xmin, ymax, xmax = box
    x, y = round((xmin + xmax) / 2), round((ymin + ymax) / 2)
    if not (0 <= x <= 1000 and 0 <= y <= 1000):
        return None
    return x, y
