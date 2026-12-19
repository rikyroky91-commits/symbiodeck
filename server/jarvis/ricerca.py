"""Ricerca profonda in 5 fasi con verifica letterale delle citazioni nel testo delle pagine.

Idea da Mark-LVIII (core/tasks/research.py, CC BY-NC 4.0, https://github.com/FatihMakes/Mark-LVIII),
riscritta da zero in italiano per SymbioDeck (GPLv3).

Fasi: PIANIFICA → INDAGA → REVISIONA → SCRIVI → VERIFICA.
Ogni citazione viene controllata in codice contro il testo salvato della pagina: se non c'è,
viene marcata come `non_verificata`, impedendo al modello di inventare fonti o passaggi.
"""
from __future__ import annotations

import re
import unicodedata


def normalizza_testo(testo: str) -> str:
    s = unicodedata.normalize("NFKC", str(testo or "")).lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())


def verifica_citazione(citazione: str, testo_pagina: str) -> str:
    """Restituisce 'esatta' | 'parziale' | 'assente' | 'senza_citazione' | 'pagina_non_letta'."""
    cit = normalizza_testo(citazione)
    if not cit:
        return "senza_citazione"
    pag = normalizza_testo(testo_pagina)
    if not pag:
        return "pagina_non_letta"
    if cit in pag:
        return "esatta"
    parole_cit = [p for p in cit.split() if len(p) >= 3]
    if not parole_cit:
        return "assente"
    trovate = sum(1 for p in parole_cit if p in pag)
    rapporto = trovate / len(parole_cit)
    return "parziale" if rapporto >= 0.72 else "assente"


def componi_report(domanda: str, sotto_domande: list[str], risultati: list[dict],
                   pagine: dict[str, str]) -> str:
    """Costruisce un report Markdown numerato verificando in codice ogni citazione e le fonti."""
    fonti: dict[str, int] = {}
    righe_ris: list[str] = []
    verificate = 0
    for r in risultati:
        url = str(r.get("url") or "").strip()
        if url and url not in fonti:
            fonti[url] = len(fonti) + 1
        num = fonti.get(url, 0)
        esito_cit = verifica_citazione(r.get("citazione", ""), pagine.get(url, ""))
        if esito_cit == "esatta":
            verificate += 1
        etichetta = {
            "esatta": "citazione verificata",
            "parziale": "citazione parzialmente verificata",
            "assente": "CITAZIONE NON TROVATA — non verificata",
            "pagina_non_letta": "pagina non letta — non verificata",
            "senza_citazione": "senza citazione — non verificata",
        }[esito_cit]
        stance = str(r.get("posizione") or "supporta")
        cit = str(r.get("citazione") or "").strip()
        nota_cit = f"\n  > «{cit}» _({etichetta})_" if cit else f"\n  _({etichetta})_"
        ref = f" [{num}]" if num else ""
        righe_ris.append(f"- **{r.get('affermazione', '').strip()}**{ref} ({stance}){nota_cit}")

    out = [
        f"# Report di ricerca: {domanda}",
        "",
        f"- **Sotto-domande esplorate:** {len(sotto_domande)}",
        f"- **Evidenze raccolte:** {len(risultati)} ({verificate} con citazione esatta verificata)",
        f"- **Fonti uniche:** {len(fonti)}",
        "",
        "## Piano",
    ]
    out.extend(f"{i}. {sd}" for i, sd in enumerate(sotto_domande, 1))
    out.extend(["", "## Evidenze verificate"])
    out.extend(righe_ris if righe_ris else ["- Nessuna evidenza registrata."])
    out.extend(["", "## Fonti"])
    if fonti:
        for url, num in sorted(fonti.items(), key=lambda x: x[1]):
            out.append(f"{num}. {url}")
    else:
        out.append("- Nessuna fonte.")
    return "\n".join(out) + "\n"
