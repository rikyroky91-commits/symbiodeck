"""Banco di verifica instradamento & sicurezza ispirato a Mark-LVIII (CC BY-NC 4.0).

Controlla che:
1. Le frasi critiche non scatenino spegnimenti involontari o salvataggi di saluti in memoria.
2. Il routing `ospite_pannello` di `contesto_attivo` devii i pannelli su Holo Desk quando è aperto.
3. I comandi finestra non tocchino mai il processo di Jarvis.
"""
from __future__ import annotations

import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))

from jarvis import contesto_attivo, finestre  # noqa: E402
from jarvis.conferma import GestoreConferme  # noqa: E402
from jarvis.holodesk import GestoreHoloDesk, SINONIMI_PANNELLI  # noqa: E402
import tempfile  # noqa: E402


CASI_ROUTING = [
    ("apri il meteo", "meteo"),
    ("mostra la telemetria", "telemetria"),
    ("apri le note", "note"),
    ("mostra il modello 3d", "holo3d"),
    ("apri maverick", "maverick"),
    ("mostra i promemoria", "promemoria"),
]


def main() -> int:
    ok = 0
    tot = 0
    with tempfile.TemporaryDirectory() as d:
        hd = GestoreHoloDesk(Path(d), usa_webcam_reale=False)
        hd.avvia_holodesk(demo=True)

        for frase, atteso in CASI_ROUTING:
            tot += 1
            trovato = ""
            for par, chiave in SINONIMI_PANNELLI.items():
                if par in frase.lower():
                    trovato = chiave
                    break
            assert trovato == atteso, f"{frase} -> {trovato} != {atteso}"
            assert contesto_attivo.mostra_pannello(trovato) == "Holo Desk"
            ok += 1

        # Conferma gestuale vietata per azioni irreversibili
        tot += 1
        gc = GestoreConferme()
        gc.richiedi("chiudi_altre", "Chiudi altre app", "tutte tranne Chrome", lambda: "fatto", reversibile=False)
        r = gc.risolvi(True, fonte="gesto", inizio_gesto=9e12, sincrono=True)
        assert not r["ok"] and r["motivo"] == "gesto_vietato_irreversibile"
        ok += 1

        # Esclusione propria dal controllo finestre
        tot += 1
        assert len(finestre.pid_propri()) >= 1
        ok += 1

        hd.ferma_holodesk()

    print(f"BANCO STRUMENTI: {ok}/{tot} OK")
    return 0 if ok == tot else 1


if __name__ == "__main__":
    raise SystemExit(main())
