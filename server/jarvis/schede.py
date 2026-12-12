"""Schede disegnate da Jarvis (dal 2026-12-11): tabelle, elenchi, numeri e grafici a barre che la voce, l'esecutore o
il cervello locale mostrano sul tablet e nel visore invece di leggerli ad alta voce. "Confrontami queste tre schede
video" diventa una tabella sospesa, non un minuto di voce.

Idea da adewaskar/jarvis (MIT, https://github.com/adewaskar/jarvis): lì il modello compone pannelli HUD con uno
strumento `display` vincolato a un design system fisso, e il browser ripulisce l'HTML. Qui niente HTML: il modello
manda solo dati in uno schema chiuso (questo modulo lo controlla e lo taglia) e sono il tablet e il visore a
disegnarli, sempre come testo. Un testo dentro una scheda non può diventare codice, link o immagine presa da fuori.

Una scheda:
    {"titolo": "Schede video", "blocchi": [
        {"tipo": "testo", "testo": "..."},
        {"tipo": "valori", "voci": [{"nome": "CPU", "valore": "62 °C"}, ...]},          # fino a 8 numeri grandi
        {"tipo": "tabella", "colonne": ["Modello", "VRAM", "Prezzo"], "righe": [[...], ...]},
        {"tipo": "elenco", "voci": ["...", ...]},
        {"tipo": "barre", "voci": [{"nome": "RTX 5070", "valore": 100}, ...], "unita": "fps"},
        {"tipo": "immagine", "percorso": "C:\\Users\\...\\foto.jpg"}]}                  # solo file del PC leggibili
"""
import itertools
import math
import time

TIPI = ("testo", "valori", "tabella", "elenco", "barre", "immagine")
MAX_BLOCCHI = 6
MAX_RIGHE = 20
MAX_COLONNE = 6
MAX_VOCI = 12
MAX_VALORI = 8
TENUTE = 10                    # le ultime schede, per chi si collega dopo (tablet riacceso, visore indossato)
_numeri = itertools.count(1)


def _testo(v, massimo):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    t = " ".join(str(v).split())          # niente a capo né tabulazioni
    return t if len(t) <= massimo else t[:massimo - 1] + "…"


def _numero(v):
    try:
        n = float(str(v).replace(",", ".")) if not isinstance(v, (int, float)) else float(v)
    except ValueError:
        raise ValueError(f"valore non numerico: {_testo(v, 30)}")
    if math.isnan(n) or math.isinf(n):
        raise ValueError("valore non numerico")
    return n


def _blocco(b, leggibile):
    if not isinstance(b, dict):
        raise ValueError("ogni blocco è un oggetto con 'tipo'")
    tipo = b.get("tipo")
    if tipo not in TIPI:
        raise ValueError(f"tipo di blocco sconosciuto: {_testo(tipo, 20)} (validi: {', '.join(TIPI)})")
    if tipo == "testo":
        t = _testo(b.get("testo"), 600)
        if not t:
            raise ValueError("blocco testo vuoto")
        return {"tipo": "testo", "testo": t}
    if tipo == "valori":
        voci = [{"nome": _testo(v.get("nome"), 24), "valore": _testo(v.get("valore"), 24)}
                for v in (b.get("voci") or [])[:MAX_VALORI] if isinstance(v, dict)]
        voci = [v for v in voci if v["nome"] or v["valore"]]
        if not voci:
            raise ValueError("blocco valori senza voci")
        return {"tipo": "valori", "voci": voci}
    if tipo == "tabella":
        colonne = [_testo(c, 30) for c in (b.get("colonne") or [])[:MAX_COLONNE]]
        if not colonne:
            raise ValueError("tabella senza colonne")
        righe = []
        for r in (b.get("righe") or [])[:MAX_RIGHE]:
            if not isinstance(r, (list, tuple)):
                raise ValueError("ogni riga della tabella è un elenco di celle")
            celle = [_testo(c, 60) for c in list(r)[:len(colonne)]]
            righe.append(celle + [""] * (len(colonne) - len(celle)))
        if not righe:
            raise ValueError("tabella senza righe")
        return {"tipo": "tabella", "colonne": colonne, "righe": righe}
    if tipo == "elenco":
        voci = [_testo(v, 140) for v in (b.get("voci") or [])[:MAX_VOCI]]
        voci = [v for v in voci if v]
        if not voci:
            raise ValueError("elenco vuoto")
        return {"tipo": "elenco", "voci": voci}
    if tipo == "barre":
        voci = []
        for v in (b.get("voci") or [])[:MAX_VOCI]:
            if not isinstance(v, dict):
                raise ValueError("ogni barra è {nome, valore}")
            voci.append({"nome": _testo(v.get("nome"), 30), "valore": _numero(v.get("valore"))})
        if not voci:
            raise ValueError("grafico senza barre")
        return {"tipo": "barre", "voci": voci, "unita": _testo(b.get("unita"), 10)}
    # immagine: solo un file del PC che il visore può già leggere (stesse regole: niente cartelle di sistema)
    percorso = str(b.get("percorso") or "")
    if not percorso:
        raise ValueError("immagine senza percorso")
    if leggibile is not None:
        leggibile(percorso)                   # PermissionError se non si può
    return {"tipo": "immagine", "percorso": percorso, "didascalia": _testo(b.get("didascalia"), 80)}


def valida(scheda, leggibile=None):
    """Controlla e ripulisce una scheda. Ritorna la scheda pronta (con id e ora) o alza ValueError/PermissionError
    con un messaggio da girare al modello. leggibile(percorso): il controllo dei file del visore."""
    if not isinstance(scheda, dict):
        raise ValueError("la scheda è un oggetto {titolo, blocchi}")
    blocchi = scheda.get("blocchi")
    if not isinstance(blocchi, list) or not blocchi:
        raise ValueError("servono da 1 a 6 blocchi")
    if len(blocchi) > MAX_BLOCCHI:
        raise ValueError(f"troppi blocchi: al massimo {MAX_BLOCCHI}")
    pronti = [_blocco(b, leggibile) for b in blocchi]
    dove = scheda.get("dove") or "auto"
    if dove not in ("auto", "tablet", "visore"):
        raise ValueError("dove: auto, tablet o visore")
    return {"id": next(_numeri), "t": round(time.time(), 1), "titolo": _testo(scheda.get("titolo"), 80) or "Jarvis",
            "blocchi": pronti, "dove": dove}


class Schede:
    """Le ultime schede mostrate, per il tablet o il visore che si collegano dopo."""

    def __init__(self, tenute=TENUTE):
        self.tenute = tenute
        self.elenco = []

    def aggiungi(self, scheda):
        self.elenco.append(scheda)
        del self.elenco[:-self.tenute]
        return scheda

    def chiudi(self, ident=None):
        """Toglie una scheda (o tutte). True se c'era."""
        prima = len(self.elenco)
        self.elenco = [] if ident is None else [s for s in self.elenco if s["id"] != ident]
        return len(self.elenco) != prima

    def recenti(self, secondi=600):
        limite = time.time() - secondi
        return [s for s in self.elenco if s["t"] >= limite]
