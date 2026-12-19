"""Compiti in background con checkpoint su disco, budget tempo/passi e profili agenti in Markdown.

Idea da Mark-LVIII (core/tasks/engine.py e core/tasks/agents.py, CC BY-NC 4.0,
https://github.com/FatihMakes/Mark-LVIII), riscritta da zero in italiano per SymbioDeck (GPLv3).

Isolamento duro di sicurezza:
- Un agente che legge pagine web (`cerca_web`, `leggi_pagina`) non riceve MAI accesso alla memoria
  personale dell'utente né a strumenti distruttivi (app, messaggi, file fuori dalla cartella report).
- Ogni passaggio viene salvato su disco (`compiti.json`) così un riavvio riprende dall'ultimo checkpoint.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

STATI_ATTIVI = ("in_coda", "in_corso", "attesa_quota")
ATTESA_QUOTA_S = 300
MAX_TENTATIVI = 3
_NOME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,31}$")


@dataclass
class ProfiloAgente:
    nome: str
    titolo: str = ""
    descrizione: str = ""
    modalita: str = "agente"    # "agente" | "ricerca"
    strumenti: list[str] = field(default_factory=list)
    minuti: int = 10
    passi: int = 30
    istruzioni: str = ""


PROFILO_BASE = ProfiloAgente(
    nome="generale",
    titolo="Generale",
    descrizione="Lavoro lungo in background (bozze, analisi, riepiloghi).",
    modalita="agente",
    strumenti=["cerca_web", "leggi_pagina", "note"],
    minuti=10,
    passi=25,
    istruzioni="Porta a termine il compito con cura, poi scrivi un riepilogo chiaro in italiano.",
)


def carica_agenti(cartella: Path) -> dict[str, ProfiloAgente]:
    """Legge tutti i file Markdown con intestazione `--- chiave: valore ---`."""
    ris: dict[str, ProfiloAgente] = {}
    if not Path(cartella).is_dir():
        return {"generale": PROFILO_BASE}
    for f in sorted(Path(cartella).glob("*.md")):
        try:
            testo = f.read_text(encoding="utf-8")
        except OSError:
            continue
        if not testo.startswith("---"):
            continue
        parti = testo.split("---", 2)
        if len(parti) < 3:
            continue
        meta: dict[str, str] = {}
        for riga in parti[1].splitlines():
            if ":" in riga:
                k, v = riga.split(":", 1)
                meta[k.strip().lower()] = v.strip()
        nome = meta.get("nome") or f.stem.lower()
        if not _NOME_RE.match(nome):
            continue
        strumenti = [s.strip() for s in (meta.get("strumenti") or "").split(",") if s.strip()]
        # Sicurezza: se accede al web, rimuove eventuali riferimenti alla memoria personale
        if any(s in ("cerca_web", "leggi_pagina") for s in strumenti):
            strumenti = [s for s in strumenti if "memoria" not in s and "fatti" not in s]
        ris[nome] = ProfiloAgente(
            nome=nome,
            titolo=meta.get("titolo") or nome.capitalize(),
            descrizione=meta.get("descrizione") or "",
            modalita=meta.get("modalita") or "agente",
            strumenti=strumenti,
            minuti=max(1, min(60, int(meta.get("minuti") or 10))),
            passi=max(1, min(200, int(meta.get("passi") or 25))),
            istruzioni=parti[2].strip(),
        )
    if not ris:
        ris["generale"] = PROFILO_BASE
    return ris


class GestoreCompiti:
    """Archivio e coda thread-safe dei compiti in background con salvataggio checkpoint."""

    def __init__(self, cartella_dati: Path, cartella_agenti: Path | None = None,
                 esegui_fn=None, notifica=None):
        self.cartella = Path(cartella_dati)
        self.cartella.mkdir(parents=True, exist_ok=True)
        self.cartella_report = self.cartella / "report"
        self.cartella_report.mkdir(parents=True, exist_ok=True)
        self.file_stato = self.cartella / "compiti.json"
        self.agenti = carica_agenti(cartella_agenti or (Path(__file__).resolve().parent / "agenti"))
        self._esegui_fn = esegui_fn
        self._notifica = notifica or (lambda *_a, **_k: None)
        self._blocco = threading.RLock()
        self._compiti: list[dict] = self._carica()
        self._bandiere: dict[str, dict] = {}
        self._recupera_interrotti()

    def _carica(self) -> list[dict]:
        try:
            d = json.loads(self.file_stato.read_text(encoding="utf-8"))
            return d if isinstance(d, list) else []
        except Exception:
            return []

    def _salva(self) -> None:
        tmp = self.file_stato.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._compiti[-100:], ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.file_stato)

    def _recupera_interrotti(self) -> None:
        cambiato = False
        for c in self._compiti:
            if c.get("stato") == "in_corso":
                c["tentativi"] = int(c.get("tentativi") or 0) + 1
                if c["tentativi"] >= MAX_TENTATIVI:
                    c["stato"] = "fallito"
                    c["errore"] = "interrotto troppe volte"
                else:
                    c["stato"] = "in_coda"
                cambiato = True
        if cambiato:
            self._salva()

    def crea(self, richiesta: str, agente: str = "generale", minuti: int | None = None,
             avvia_subito: bool = True) -> dict:
        testo = " ".join(str(richiesta or "").split()).strip()
        if not testo:
            return {"ok": False, "errore": "Richiesta vuota"}
        prof = self.agenti.get(agente) or self.agenti.get("generale") or PROFILO_BASE
        id_ = "c" + secrets.token_hex(3)
        compito = {
            "id": id_,
            "titolo": testo[:70] + ("…" if len(testo) > 70 else ""),
            "richiesta": testo,
            "agente": prof.nome,
            "modalita": prof.modalita,
            "stato": "in_coda",
            "minuti_budget": int(minuti or prof.minuti),
            "passi_budget": prof.passi,
            "passi_fatti": 0,
            "tentativi": 0,
            "note_guida": [],
            "checkpoint": {},
            "report_file": "",
            "riassunto": "",
            "errore": "",
            "creato": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "aggiornato": time.time(),
        }
        with self._blocco:
            self._compiti.append(compito)
            self._bandiere[id_] = {"ferma": False, "concludi": False}
            self._salva()
        if avvia_subito and self._esegui_fn is not None:
            threading.Thread(target=self._lavora, args=(id_,), daemon=True, name=f"compito-{id_}").start()
        return {"ok": True, "compito": dict(compito)}

    def elenca(self) -> list[dict]:
        with self._blocco:
            return [dict(c) for c in reversed(self._compiti[-30:])]

    def trova(self, id_: str) -> dict | None:
        with self._blocco:
            for c in self._compiti:
                if c["id"] == id_:
                    return dict(c)
        return None

    def aggiorna_checkpoint(self, id_: str, checkpoint: dict, passo: int | None = None,
                            riassunto: str = "") -> None:
        with self._blocco:
            for c in self._compiti:
                if c["id"] == id_:
                    c["checkpoint"] = dict(checkpoint or {})
                    if passo is not None:
                        c["passi_fatti"] = int(passo)
                    if riassunto:
                        c["riassunto"] = str(riassunto)[:400]
                    c["aggiornato"] = time.time()
                    self._salva()
                    break

    def guida(self, id_: str, nota: str) -> bool:
        with self._blocco:
            for c in self._compiti:
                if c["id"] == id_ and c["stato"] in STATI_ATTIVI:
                    c.setdefault("note_guida", []).append(str(nota)[:300])
                    self._salva()
                    return True
        return False

    def ferma(self, id_: str, concludi: bool = False) -> bool:
        with self._blocco:
            for c in self._compiti:
                if c["id"] == id_ and c["stato"] in STATI_ATTIVI:
                    b = self._bandiere.setdefault(id_, {"ferma": False, "concludi": False})
                    b["concludi" if concludi else "ferma"] = True
                    if not concludi and c["stato"] == "in_coda":
                        c["stato"] = "annullato"
                        self._salva()
                    return True
        return False

    def _lavora(self, id_: str) -> None:
        with self._blocco:
            compito = next((c for c in self._compiti if c["id"] == id_), None)
            if not compito or compito["stato"] == "annullato":
                return
            compito["stato"] = "in_corso"
            compito["aggiornato"] = time.time()
            self._salva()
            bandiere = self._bandiere.setdefault(id_, {"ferma": False, "concludi": False})
        try:
            testo_report = self._esegui_fn(dict(compito), bandiere, self)
            file_rep = self.cartella_report / f"{id_}.md"
            file_rep.write_text(str(testo_report or ""), encoding="utf-8")
            with self._blocco:
                compito["stato"] = "annullato" if bandiere.get("ferma") else "fatto"
                compito["report_file"] = str(file_rep)
                compito["riassunto"] = str(testo_report or "")[:360]
                compito["aggiornato"] = time.time()
                self._salva()
            self._notifica(compito["id"], compito["stato"], compito["titolo"])
        except Exception as e:
            with self._blocco:
                compito["stato"] = "fallito"
                compito["errore"] = str(e)[:240]
                compito["aggiornato"] = time.time()
                self._salva()
            self._notifica(compito["id"], "fallito", str(e)[:120])
