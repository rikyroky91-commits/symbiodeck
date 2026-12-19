"""Ore di silenzio e finestre di grazia per routine, promemoria e avvisi proattivi.

Idea da Mark-LVIII (core/routines/engine.py, CC BY-NC 4.0, https://github.com/FatihMakes/Mark-LVIII),
riscritta da zero in italiano per SymbioDeck (GPLv3).

Regola:
- Durante `ore_silenzio` (es. 23:00–07:00) le iniziative spontanee (`spontaneo=True`: check-in, proposte)
  restano silenziose.
- I promemoria/allarmi fissati dall'utente a un'ora esatta (`spontaneo=False`) suonano sempre.
- Se un promemoria è scaduto a PC spento, resta valido entro la finestra di `GRAZIA_S` (2 h per avvisi,
  45 min per istruzioni, 6 h per compiti in background).
"""
from __future__ import annotations

from datetime import datetime

GRAZIA_S = {
    "avviso": 2 * 3600,
    "istruzione": 45 * 60,
    "compito": 6 * 3600,
}


def _minuti_da_ora(testo: str) -> int | None:
    s = str(testo or "").strip()
    if ":" not in s:
        return None
    parti = s.split(":", 1)
    try:
        h, m = int(parti[0]), int(parti[1])
    except ValueError:
        return None
    if 0 <= h <= 23 and 0 <= m <= 59:
        return h * 60 + m
    return None


def in_ore_silenzio(cfg: dict, adesso: datetime | None = None) -> bool:
    """True se l'ora corrente cade nella finestra `ore_silenzio` abilitata."""
    if not isinstance(cfg, dict) or not cfg.get("attive", False):
        return False
    inizio = _minuti_da_ora(cfg.get("da", "23:00"))
    fine = _minuti_da_ora(cfg.get("a", "07:00"))
    if inizio is None or fine is None or inizio == fine:
        return False
    dt = adesso or datetime.now()
    cur = dt.hour * 60 + dt.minute
    if inizio < fine:
        return inizio <= cur < fine
    return cur >= inizio or cur < fine


def puo_parlare(spontaneo: bool, cfg_silenzio: dict, adesso: datetime | None = None) -> bool:
    """Un promemoria ad ora esatta (`spontaneo=False`) passa sempre; una proposta spontanea no."""
    if not spontaneo:
        return True
    return not in_ore_silenzio(cfg_silenzio, adesso)


def entro_grazia(tipo: str, ritardo_s: float) -> bool:
    limite = GRAZIA_S.get(str(tipo or "avviso"), GRAZIA_S["avviso"])
    return float(ritardo_s) <= limite
