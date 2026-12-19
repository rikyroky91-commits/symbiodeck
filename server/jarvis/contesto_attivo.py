"""Contesto attivo effimero e instradamento pannelli verso ciò che copre lo schermo (es. Holo Desk).

Idea da Mark-LVIII (core/situation.py, CC BY-NC 4.0, https://github.com/FatihMakes/Mark-LVIII),
riscritta da zero in italiano per SymbioDeck (GPLv3).

Perché serve:
- Quando Holo Desk è aperto sul monitor principale, il modello vocale deve sapere cosa sta vedendo l'utente
  (es. 'Holo Desk attivo; pannelli: meteo, telemetria; in mano: meteo') senza salvarlo in cronologia.
- Quando l'utente chiede 'apri il meteo', l'instradatore `mostra_pannello()` lo apre DENTRO Holo Desk invece
  di aprirlo nascosto sotto di esso.
"""
from __future__ import annotations

import threading
from typing import Callable

LIMITE_RIGA = 600

_blocco = threading.Lock()
_sorgenti: dict[str, Callable[[], str]] = {}
_ospiti: dict[str, tuple[str, Callable[..., bool]]] = {}


def registra(nome: str, fn: Callable[[], str]) -> None:
    with _blocco:
        _sorgenti[str(nome)] = fn


def togli(nome: str) -> None:
    with _blocco:
        _sorgenti.pop(str(nome), None)


def righe() -> list[str]:
    """Righe di contesto vive in questo momento (mai eccezioni verso il chiamante)."""
    with _blocco:
        sorgenti = list(_sorgenti.items())
    out: list[str] = []
    for _nome, fn in sorgenti:
        try:
            testo = " ".join(str(fn() or "").split())
        except Exception:
            continue
        if testo:
            out.append(testo[:LIMITE_RIGA])
    return out


def ospita(nome: str, etichetta: str, fn: Callable[..., bool]) -> None:
    """Registra una superficie in primo piano (es. Holo Desk) che sa ospitare pannelli."""
    with _blocco:
        _ospiti[str(nome)] = (str(etichetta), fn)


def lascia(nome: str) -> None:
    with _blocco:
        _ospiti.pop(str(nome), None)


def mostra_pannello(tipo: str, **opzioni) -> str:
    """Chiede alla superficie in primo piano di aprire `tipo`. Restituisce l'etichetta ('Holo Desk') o ''."""
    with _blocco:
        ospiti = list(_ospiti.items())
    for _nome, (etichetta, fn) in ospiti:
        try:
            if fn(str(tipo), **opzioni):
                return etichetta
        except Exception:
            continue
    return ""


def svuota() -> None:
    """Solo per test automatici."""
    with _blocco:
        _sorgenti.clear()
        _ospiti.clear()
