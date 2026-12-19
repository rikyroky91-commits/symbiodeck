"""Porta di conferma unificata non bloccante con guardia temporale per i gesti.

Idea da Mark-LVIII (core/confirm.py, CC BY-NC 4.0, https://github.com/FatihMakes/Mark-LVIII),
riscritta da zero in italiano per SymbioDeck (GPLv3).

Regola esplicita dell'utente (2026-12-19):
- **Le conferme gestuali (`fonte="gesto"`, es. pollice su/giù da Holo Desk o tablet) funzionano SOLO sui
  comandi REVERSIBILI (`reversibile=True`) e SOLO se il gesto è iniziato DOPO la comparsa della richiesta
  (`inizio_gesto > conferma_da`).**
- I comandi **irreversibili** (`reversibile=False`, es. elimina, paga, invia, chiudi altre app, riavvia/spegni)
  esigono SEMPRE un clic fisico reale (`fonte="hud"` / `"ui"`) o il PIN: un gesto in aria viene rifiutato!
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

SCADENZA_S = 90.0


@dataclass
class _Richiesta:
    chiave: str
    titolo: str
    dettaglio: str
    esegui: Callable[[], str]
    reversibile: bool
    da: float
    riporta: Optional[Callable[[str], None]] = None
    su_annulla: Optional[Callable[[], None]] = None


class GestoreConferme:
    def __init__(self, orologio=time.monotonic):
        self._orologio = orologio
        self._blocco = threading.Lock()
        self._pendente: Optional[_Richiesta] = None
        self._cb_mostra: Optional[Callable[[dict], None]] = None
        self._cb_nascondi: Optional[Callable[[], None]] = None

    def collega_ui(self, mostra: Callable[[dict], None], nascondi: Callable[[], None]) -> None:
        self._cb_mostra = mostra
        self._cb_nascondi = nascondi

    def pendente(self) -> Optional[dict]:
        with self._blocco:
            p = self._pendente
            if p is None or (self._orologio() - p.da) > SCADENZA_S:
                return None
            return {
                "chiave": p.chiave,
                "titolo": p.titolo,
                "dettaglio": p.dettaglio,
                "reversibile": p.reversibile,
                "da": p.da,
                "gesto_ammesso": p.reversibile,
            }

    def conferma_da(self) -> Optional[float]:
        info = self.pendente()
        return info["da"] if info else None

    def richiedi(self, chiave: str, titolo: str, dettaglio: str, esegui: Callable[[], str],
                 reversibile: bool = False, riporta: Optional[Callable[[str], None]] = None,
                 su_annulla: Optional[Callable[[], None]] = None) -> dict:
        ora = self._orologio()
        r = _Richiesta(
            chiave=str(chiave),
            titolo=str(titolo),
            dettaglio=str(dettaglio),
            esegui=esegui,
            reversibile=bool(reversibile),
            da=ora,
            riporta=riporta,
            su_annulla=su_annulla,
        )
        with self._blocco:
            self._pendente = r
        if self._cb_mostra:
            try:
                self._cb_mostra(self.pendente() or {})
            except Exception:
                pass
        return {
            "in_attesa": True,
            "chiave": r.chiave,
            "titolo": r.titolo,
            "reversibile": r.reversibile,
            "gesto_ammesso": r.reversibile,
            "da": r.da,
        }

    def risolvi(self, accettata: bool, fonte: str = "ui", inizio_gesto: Optional[float] = None,
                sincrono: bool = False) -> dict:
        """Risolve la conferma pendente.

        `fonte`: "ui" | "hud" | "voce" | "gesto".
        Se `fonte == "gesto"`:
        - rifiuta se `reversibile` è False (solo comandi reversibili);
        - rifiuta se `inizio_gesto` manca o è <= `da` (il gesto deve iniziare DOPO la richiesta).
        """
        ora = self._orologio()
        with self._blocco:
            p = self._pendente
            if p is None:
                return {"ok": False, "motivo": "nessuna_conferma"}
            if ora - p.da > SCADENZA_S:
                self._pendente = None
                scaduta = True
            else:
                scaduta = False
            if not scaduta and fonte == "gesto":
                if not p.reversibile:
                    return {
                        "ok": False,
                        "motivo": "gesto_vietato_irreversibile",
                        "messaggio": "I comandi irreversibili richiedono conferma fisica sullo schermo.",
                    }
                if inizio_gesto is None or float(inizio_gesto) <= p.da:
                    return {
                        "ok": False,
                        "motivo": "gesto_precedente",
                        "messaggio": "Ripeti il gesto dopo la comparsa della richiesta.",
                    }
            if not scaduta:
                self._pendente = None

        if self._cb_nascondi:
            try:
                self._cb_nascondi()
            except Exception:
                pass

        if scaduta:
            if p.su_annulla:
                try:
                    p.su_annulla()
                except Exception:
                    pass
            return {"ok": False, "motivo": "scaduta"}

        if not accettata:
            if p.su_annulla:
                try:
                    p.su_annulla()
                except Exception:
                    pass
            return {"ok": True, "esito": "annullata", "chiave": p.chiave, "fonte": fonte}

        def _esegui():
            try:
                ris = p.esegui() or "fatto"
            except Exception as e:
                ris = f"errore: {e}"
            if p.riporta:
                try:
                    p.riporta(str(ris))
                except Exception:
                    pass
            return ris

        if sincrono:
            ris = _esegui()
            return {"ok": True, "esito": "eseguita", "chiave": p.chiave, "risultato": ris, "fonte": fonte}
        threading.Thread(target=_esegui, daemon=True, name=f"conferma-{p.chiave}").start()
        return {"ok": True, "esito": "avviata", "chiave": p.chiave, "fonte": fonte}

    def ritira(self, chiave: str) -> bool:
        with self._blocco:
            if self._pendente is None or self._pendente.chiave != chiave:
                return False
            self._pendente = None
        if self._cb_nascondi:
            try:
                self._cb_nascondi()
            except Exception:
                pass
        return True
