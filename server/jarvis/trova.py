"""Trova sullo schermo un bersaglio detto a parole («il campo di ricerca», «il secondo risultato», «Invia»).

Idea da Freefall (https://github.com/walidboulanouar/freefall, MIT, `src/freefall/live/resolve.py` e
`live/agent.py`), riscritta da zero per Windows e in italiano. Ordine, dal più economico:
1. UI Automation della finestra davanti: zero costo di modello, pochi millisecondi. Si capiscono il ruolo
   («campo», «pulsante», «link», «scheda»...), il numero d'ordine («il secondo», «l'ultimo») e le parole del nome;
2. Gemini sul fotogramma più recente (riquadro `box_2d` nella scala 0-1000 su cui Gemini è allenato).

Il pilota Live non manda più coordinate «a occhio»: nomina il bersaglio e questo modulo lo trova. Un clic su
coordinate libere passa solo vicino a qualcosa che `trova` ha restituito (`vicino_a_riferimento`).

Dal 2026-12-25 un nome che corrisponde solo in parte, più controlli uguali o un numero d'ordine in una pagina web non
bastano per cliccare: `valuta` lo dice (sicuro=False) e decide lo sguardo di Gemini, il cui punto viene poi
corretto sul controllo vero (`aggancia`).

`valuta`, `aggancia` e `vicino_a_riferimento` sono puri (si provano senza Windows); `da_uia` usa schermo_mcp.
"""
import json
import re
from dataclasses import dataclass

from . import rischio

TOLLERANZA = 15          # nella scala 0-1000: un clic «libero» entro così da un riferimento è accettato
# Parte delle parole della descrizione che deve stare nel nome del controllo. Era 0,5: «nuovo messaggio» sceglieva
# «Nuovo gruppo» e «il primo risultato video per Gabby» un collegamento qualunque con «gabby» nell'indirizzo
# (registro del 2026-12-19). Con meno parole riconosciute decide chi guarda lo schermo (Gemini), non il nome.
PUNTEGGIO_MINIMO = 0.75

TIPI_TESTO = {"EditControl", "ComboBoxControl", "DocumentControl"}
TIPI_PULSANTE = {"ButtonControl", "SplitButtonControl", "MenuItemControl", "HyperlinkControl", "CheckBoxControl",
                 "RadioButtonControl", "TabItemControl"}
RUOLI = {
    # «barra di ricerca» e «barra degli indirizzi» non sono ruoli a sé: «ricerca» e «indirizzi» restano parole da
    # trovare nel nome, se no vale una casella qualunque
    "campo": TIPI_TESTO, "casella di testo": TIPI_TESTO, "barra": TIPI_TESTO,
    "riquadro": TIPI_TESTO, "box": TIPI_TESTO, "input": TIPI_TESTO,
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
           {"indirizzo", "indirizzi", "address", "url"}, {"menu", "menù"}, {"rispondi", "reply"},
           {"elimina", "delete", "cestino"}, {"condividi", "share"}, {"iscriviti", "subscribe"},
           {"riproduci", "play"}, {"pausa", "pause"}, {"annulla", "cancel"}, {"scarica", "download"},
           {"copia", "copy"}, {"incolla", "paste"}, {"modifica", "edit"}, {"aggiungi", "add"}]
SINONIMI = {p: g for g in _GRUPPI for p in g}

# «in alto a destra», «il pulsante a sinistra»: non sono parole del nome, scelgono tra quelli uguali
_POSIZIONI = [(r"\b(?:in|piu in) (?:alto|cima)\b", "alto"), (r"\b(?:in|piu in) (?:basso|fondo)\b", "basso"),
              (r"\b(?:a|sulla|piu a) sinistra\b", "sinistra"), (r"\b(?:a|sulla|piu a) destra\b", "destra"),
              (r"\b(?:al|in) centro\b", "centro")]
# parole che chiedono proprio la parte alta del browser (indirizzi, schede), non la pagina
_DEL_BROWSER = {"indirizzo", "indirizzi", "url", "address", "browser", "segnalibri", "preferiti", "estensioni"}
_INDIRIZZO_WEB = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|/|www\.)|^[^\s]+\.[a-z]{2,}(?:[/?#:]|$)", re.I)


@dataclass
class Candidato:
    nome: str
    tipo: str
    x: int          # centro, pixel veri dello schermo
    y: int
    larghezza: int = 0
    altezza: int = 0
    valore: str = ""
    pagina: bool = False    # dentro il documento di un browser (non la barra degli indirizzi o le schede)


@dataclass
class Scelta:
    """Cosa ha deciso `valuta`: `candidato` (o None) e se è l'unico plausibile. Con sicuro=False conviene guardare
    lo schermo prima di cliccare; `uguali` sono gli altri con lo stesso punteggio."""
    candidato: object = None
    sicuro: bool = False
    uguali: int = 0
    perche: str = ""


def _parole(testo):
    return [p for p in re.split(r"[^\w]+", rischio.normalizza(testo).lower()) if p]


def posizione(descrizione):
    """({"alto", "destra"...}, descrizione senza quelle parole)."""
    norm, dove = rischio.normalizza(descrizione), set()
    for regola, nome in _POSIZIONI:
        norm, n = re.subn(regola, " ", norm, flags=re.I)
        if n:
            dove.add(nome)
    return dove, " ".join(norm.split())


def capisci(descrizione):
    """(tipi ammessi o None, ordinale o None, parole del nome, nome esatto tra virgolette o "")."""
    norm = rischio.normalizza(descrizione).lower()
    esatto = ""
    m = re.search(r"[«\"“']([^»\"”']{1,80})[»\"”']", rischio.normalizza(descrizione))
    if m:
        esatto = m.group(1).strip().lower()
        norm = norm.replace(esatto, " ")      # «il pulsante "Menu"»: il ruolo si cerca fuori dalle virgolette
    tipi = None
    for ruolo in sorted(RUOLI, key=len, reverse=True):     # «casella di testo» prima di «casella»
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


def _testo_utile(c: Candidato) -> str:
    """Nome e valore, ma mai gli indirizzi web: il valore di un collegamento è il suo href e quello della barra
    degli indirizzi è la pagina aperta, e contengono le parole cercate senza essere la cosa cercata."""
    if c.tipo == "HyperlinkControl" or _INDIRIZZO_WEB.search(c.valore.strip()):
        return c.nome
    return f"{c.nome} {c.valore}"


def _combacia(parola, testo) -> bool:
    varianti = SINONIMI.get(parola, {parola})
    if varianti & testo:
        return True
    return len(parola) >= 4 and any(t.startswith(parola[:max(4, len(parola) - 2)]) for t in testo)


def _punteggio(parole, esatto, c: Candidato) -> float:
    """0..1 = parte delle parole chieste che il nome contiene; fino a 1,2 se il nome dice solo quello."""
    nome = rischio.normalizza(c.nome).lower().strip()
    if esatto:
        return 1.2 if nome == esatto else (0.8 if esatto in nome else 0.0)
    if not parole:
        return 1.0
    testo = set(_parole(_testo_utile(c)))
    if not testo:
        return 0.0
    base = sum(_combacia(p, testo) for p in parole) / len(parole)
    if base < 1:
        return base
    # tutte presenti: vince il nome che dice solo quello («Cerca» prima di «Cerca con Google o inserisci…»)
    in_piu = sum(1 for t in _parole(c.nome) if t not in _VUOTE and not any(_combacia(p, {t}) for p in parole))
    return 1.0 + 0.2 / (1 + in_piu)


def _filtra_posizione(dove, candidati):
    """Tra candidati equivalenti, quelli nella metà di schermo detta (rispetto agli altri candidati)."""
    if not dove or len(candidati) < 2:
        return candidati
    xs, ys = [c.x for c in candidati], [c.y for c in candidati]
    mx, my = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    prove = {"alto": lambda c: c.y <= my, "basso": lambda c: c.y >= my, "sinistra": lambda c: c.x <= mx,
             "destra": lambda c: c.x >= mx, "centro": lambda c: True}
    rimasti = [c for c in candidati if all(prove[d](c) for d in dove)]
    return rimasti or candidati


def _nome_del_sito(titolo) -> set:
    """Le parole del titolo che nominano sito e programma: «gabby - YouTube — Mozilla Firefox» → youtube, mozilla,
    firefox. La prima parte è l'argomento della pagina (spesso proprio quello che si cerca) e non conta."""
    parti = [p for p in re.split(r"\s+[-–—|·•:]\s+", str(titolo or "")) if p.strip()]
    return set(_parole(" ".join(parti[1:] if len(parti) > 1 else parti)))


def valuta(descrizione, candidati, contesto="") -> Scelta:
    """Il candidato che corrisponde alla descrizione e quanto c'è da fidarsi. I candidati sono in ordine di lettura.
    `contesto` = titolo della finestra: in «la barra di ricerca di YouTube» YouTube è il sito, non il nome del
    campo."""
    dove, senza_posto = posizione(descrizione)
    tipi, ordinale, parole, esatto = capisci(senza_posto)
    if tipi is not None:
        candidati = [c for c in candidati if c.tipo in tipi]
    if not parole and not esatto and tipi is None:
        return Scelta(perche="descrizione troppo generica")     # «quello» da solo: non si sceglie a caso
    if not candidati:
        return Scelta(perche="nessun controllo di quel tipo")
    if parole and not esatto and contesto:
        titolo = _nome_del_sito(contesto)
        del_sito = [p for p in parole if p in titolo and len(p) >= 4]
        if del_sito and not any(_punteggio(parole, "", c) >= 1 for c in candidati):
            parole = [p for p in parole if p not in del_sito]
    if ordinale is not None and parole and str(ordinale) in _parole(senza_posto):
        # «il pulsante Azione 3», «Canale 5»: la cifra fa parte del nome se un nome la contiene, se no è un ordine
        con_cifra = parole + [str(ordinale)]
        if any(_punteggio(con_cifra, "", c) >= 1 for c in candidati):
            parole, ordinale = con_cifra, None
    del_browser = bool(set(parole) & _DEL_BROWSER)
    if any(c.pagina for c in candidati) and not esatto:
        # In una pagina web si cerca prima nella pagina: la barra degli indirizzi di Firefox si chiama «Cerca con
        # Google o inserisci un indirizzo» e vinceva sul campo di ricerca di YouTube (2026-12-19)
        parte = [c for c in candidati if c.pagina != del_browser]
        if any(_punteggio(parole, "", c) >= PUNTEGGIO_MINIMO for c in parte):
            candidati = parte
        if ordinale is not None and not parole:
            # «il primo risultato» in una pagina: il primo collegamento è «Vai al contenuto», non il risultato
            return Scelta(perche="in una pagina web l'ordine si vede solo guardandola")
    punteggi = [(_punteggio(parole, esatto, c), c) for c in candidati]
    buoni = [t for t in punteggi if t[0] >= PUNTEGGIO_MINIMO]
    if not buoni:
        return Scelta(perche="nessun nome corrisponde")
    if ordinale is not None:
        # con un numero d'ordine tutte le parole devono esserci («il primo risultato VIDEO per Gabby»)
        pari = [c for s, c in buoni if s >= 1 or esatto]
        pari = _filtra_posizione(dove, pari)
        indice = ordinale if ordinale < 0 else ordinale - 1
        if (len(pari) < -ordinale) if ordinale < 0 else (len(pari) < ordinale):
            return Scelta(perche="non ce ne sono abbastanza")
        return Scelta(pari[indice], True, 0)
    migliore = max(t[0] for t in buoni)
    pari = _filtra_posizione(dove, [c for s, c in buoni if s >= migliore - 0.01])
    return Scelta(pari[0], len(pari) == 1 and migliore >= 1 or bool(esatto and len(pari) == 1), len(pari) - 1,
                  "" if len(pari) == 1 else f"ce ne sono {len(pari)} uguali")


def scegli(descrizione, candidati, contesto=""):
    """Il candidato che corrisponde alla descrizione, o None."""
    return valuta(descrizione, candidati, contesto).candidato


def aggancia(x, y, candidati, margine=14):
    """Il punto (pixel veri) che Gemini ha visto, corretto sul controllo vero che sta lì: il centro se il controllo
    è piccolo (icone, caselle, pulsanti), il punto com'è se è grande o se lì non c'è nessun controllo.
    (x, y, candidato o None)."""
    migliore = None
    for c in candidati:
        if c.larghezza <= 0 or c.altezza <= 0 or c.tipo in ("DocumentControl", "TextControl"):
            continue
        fuori_x = max(0, abs(x - c.x) - c.larghezza / 2)
        fuori_y = max(0, abs(y - c.y) - c.altezza / 2)
        if fuori_x > margine or fuori_y > margine:
            continue
        area = c.larghezza * c.altezza
        chiave = (fuori_x + fuori_y > 0, area if fuori_x + fuori_y == 0 else fuori_x + fuori_y)
        if migliore is None or chiave < migliore[0]:
            migliore = (chiave, c)
    if migliore is None:
        return x, y, None
    c = migliore[1]
    if c.larghezza <= 260 and c.altezza <= 90:
        return c.x, c.y, c
    dentro_x = min(max(x, c.x - c.larghezza // 2 + 4), c.x + c.larghezza // 2 - 4)
    dentro_y = min(max(y, c.y - c.altezza // 2 + 4), c.y + c.altezza // 2 - 4)
    return round(dentro_x), round(dentro_y), c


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
def segna_pagina(candidati):
    """Marca `pagina` i candidati dentro il documento web più grande (browser e app Electron)."""
    documenti = [c for c in candidati if c.tipo == "DocumentControl" and c.larghezza > 200 and c.altezza > 150]
    if not documenti:
        return candidati
    d = max(documenti, key=lambda c: c.larghezza * c.altezza)
    for c in candidati:
        c.pagina = (c is not d and abs(c.x - d.x) <= d.larghezza / 2 and abs(c.y - d.y) <= d.altezza / 2)
    return candidati


def da_uia(finestra="", secondi=1.5):
    """I controlli della finestra davanti (o di `finestra`) come Candidati, in ordine di lettura. Prima la lettura in
    blocco (controlli_veloci: una chiamata sola per tutta la finestra), poi, se non va, la visita uno per uno. Al
    massimo `secondi` di lettura: oltre, meglio Gemini sul fotogramma (vedi schermo_mcp._raccogli)."""
    from . import controlli_veloci, schermo_mcp
    try:
        letti = controlli_veloci.leggi(schermo_mcp._finestra_da_leggere(finestra), secondi=secondi)
    except Exception as e:
        if type(e).__name__ == "FuoriApp":     # modalità una sola app: quello che c'è davanti non si legge
            raise
        letti = None
    if letti is not None:
        return segna_pagina([Candidato(c["nome"], c["tipo"], c["x"], c["y"], c["larghezza"], c["altezza"],
                                       c["valore"]) for c in letti if c["attivo"]])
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
    return segna_pagina(out)


def da_gemini(descrizione, jpeg, imp, post=None):
    """(x, y) nella scala 0-1000 del fotogramma, chiedendo a Gemini il riquadro del bersaglio; None se non c'è."""
    import base64

    from . import gemini
    modello = (imp or {}).get("gemini_trova_modello") or (imp or {}).get("gemini_modello") or gemini.MODELLO_VOCE
    corpo = {
        "contents": [{"role": "user", "parts": [
            {"text": ("Nella schermata trova questo elemento dell'interfaccia: " + str(descrizione)[:200] +
                      '\nRispondi solo con JSON: {"trovato": true|false, "box_2d": [ymin, xmin, ymax, xmax]} con '
                      "coordinate da 0 a 1000. Il riquadro deve essere stretto attorno alla parte da cliccare. "
                      "Numeri d'ordine e tipo contano: «il primo risultato video» è il primo VIDEO tra i risultati, "
                      "non una scheda, un filtro, una pubblicità o un pulsante del sito. Una barra di ricerca «del "
                      "sito» sta nella pagina, non è la barra degli indirizzi del browser. Se non c'è o non sei "
                      "sicuro, trovato=false.")},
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
