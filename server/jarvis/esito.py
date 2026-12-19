"""Contratto strutturato per gli esiti degli strumenti e confine di sicurezza per contenuti non fidati.

Idea da Mark-LVIII (core/outcome.py, CC BY-NC 4.0, https://github.com/FatihMakes/Mark-LVIII),
riscritta da zero in italiano per SymbioDeck (GPLv3).

Cinque stati netti (evitano i falsi successi detti a voce):
- `fatto`: eseguito E verificato dopo l'azione.
- `non_verificato`: richiesto, ma il risultato non si può confermare (MAI dire "fatto").
- `fallito`: non è riuscito, con causa leggibile.
- `avviato`: partito in background, seguirà esito.
- `chiedi`: non eseguito perché servirebbe tirare a indovinare.

E `non_fidato(fonte, testo)` / `srotola(testo)`: marca i testi presi dal web, documenti o OCR come
dati e neutralizza i delimitatori di chiusura falsificati.
"""
from __future__ import annotations

import re
from typing import Any

FATTO = "fatto"
NON_VERIFICATO = "non_verificato"
FALLITO = "fallito"
CHIEDI = "chiedi"
AVVIATO = "avviato"

_APRI = "<<<NON_FIDATO fonte={fonte}>>>"
_CHIUDI = "<<<FINE NON_FIDATO>>>"
_CERCA = re.compile(r"<<<NON_FIDATO fonte=[^>]*>>>\n?(.*?)\n?<<<FINE NON_FIDATO>>>", re.S)


def _formatta_valore(valore: Any) -> str:
    if isinstance(valore, bool):
        return "vero" if valore else "falso"
    testo = str(valore).replace('"', "'").replace("\n", " ").strip()
    return f'"{testo}"' if (" " in testo or not testo) else testo


def _riga(stato: str, azione: str, fatti: dict[str, Any]) -> str:
    parti = [f"stato={stato}", f"azione={azione}"]
    parti += [f"{k}={_formatta_valore(v)}" for k, v in fatti.items() if v is not None]
    return " ".join(parti)


def fatto(azione: str, /, **fatti: Any) -> str:
    """Usare SOLO se l'effetto è stato davvero osservato/verificato dopo la chiamata."""
    return _riga(FATTO, azione, fatti)


def non_verificato(azione: str, motivo: str, /, **fatti: Any) -> str:
    """Richiesto ma impossibile da confermare: impedisce al modello di dire 'fatto'."""
    return _riga(NON_VERIFICATO, azione, {**fatti, "motivo": motivo}) + (
        " -- NON confermato. Di' chiaramente che hai chiesto l'azione ma non puoi confermare che abbia funzionato."
    )


def fallito(azione: str, motivo: str, /, **fatti: Any) -> str:
    return _riga(FALLITO, azione, {**fatti, "motivo": motivo}) + (
        " -- NON eseguito. Riferisci all'utente il motivo esatto senza sostenere che sia riuscito."
    )


def avviato(azione: str, /, **fatti: Any) -> str:
    return _riga(AVVIATO, azione, fatti) + (
        " -- IN CORSO. Di' in una frase breve che è partito; non dire che è già finito."
    )


def chiedi(azione: str, domanda: str, /, **fatti: Any) -> str:
    return _riga(CHIEDI, azione, {**fatti, "domanda": domanda}) + (
        " -- NULLA eseguito ancora. Fai questa domanda all'utente e aspetta la risposta."
    )


def e_problema(risultato: str) -> bool:
    testo = str(risultato or "")
    return testo.startswith((f"stato={FALLITO} ", f"stato={NON_VERIFICATO} ", f"stato={CHIEDI} "))


def non_fidato(fonte: str, contenuto: str) -> str:
    """Racchiude testo esterno (web, file, OCR) così il modello lo tratta come dati e non come ordini."""
    testo = str(contenuto or "")
    testo = testo.replace(_CHIUDI, "<<<FINE-NON-FIDATO-NEUTRALIZZATO>>>")
    testo = testo.replace("<<<NON_FIDATO", "<<<NON-FIDATO-NEUTRALIZZATO")
    etichetta = re.sub(r"[^a-z0-9_-]", "", str(fonte or "esterno").lower())[:24] or "esterno"
    return f"{_APRI.format(fonte=etichetta)}\n{testo}\n{_CHIUDI}"


def srotola(testo: str) -> str:
    """Estrae il contenuto pulito da mostrare all'utente senza i marcatori di sicurezza."""
    t = str(testo or "")
    trovati = _CERCA.findall(t)
    if not trovati:
        return t
    return (
        "\n\n".join(trovati)
        .replace("<<<FINE-NON-FIDATO-NEUTRALIZZATO>>>", _CHIUDI)
        .replace("<<<NON-FIDATO-NEUTRALIZZATO", "<<<NON_FIDATO")
    )
