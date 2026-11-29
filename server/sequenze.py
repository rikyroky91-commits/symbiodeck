"""Scorciatoie a più passi (dal 2026-11-29). Nel campo "Tasti" di una scorciatoia, oltre a una combinazione
(ctrl+shift+m), si possono mettere più passi separati da ";":

    win+d; attendi 500; apri:Steam; alexa:spegni le luci; scrivi:ciao a tutti; invio

Passi:
  ctrl+c                 una combinazione di tasti (gli stessi nomi di sempre)
  attendi 500            una pausa in millisecondi (anche "attendi 2s"; al massimo 10 s per passo)
  apri:<nome>            un'app della griglia del pannello (per nome) oppure un indirizzo http(s)://
  scrivi:<testo>         scrive il testo nella finestra davanti (anche lettere accentate)
  alexa:<comando>        un comando ad Alexa (sezione Casa), es. "alexa:spegni la tv"
Al massimo 16 passi e 15 s di pause in tutto. Idea dalle "sequence" di MacroPads in Homedroid (GPL-3.0), riscritta.
"""
import re

MAX_PASSI = 16
MAX_ATTESA_PASSO = 10_000
MAX_ATTESA_TOTALE = 15_000
_ATTESA = re.compile(r"^(?:attendi|aspetta|pausa|wait)\s+(\d+(?:[.,]\d+)?)\s*(ms|s|sec|secondi?)?$", re.I)
_PREFISSO = re.compile(r"^(apri|open|scrivi|testo|text|alexa|casa)\s*:\s*(.*)$", re.I | re.S)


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


def esegui(passi, azioni, dormi):
    """Esegue i passi in ordine. `azioni` = {"tasti": f(codici), "apri": f(nome), "scrivi": f(testo),
    "alexa": f(comando)}; `dormi(secondi)`. Si ferma al primo errore (ValueError con il numero del passo)."""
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
