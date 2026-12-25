"""Accesso di Claude scaduto (visto dal vivo il 2026-12-25): una frase chiara ovunque e l'app che offre di rimediare."""
import queue
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))
principale = pytest.importorskip("jarvis.principale")

SCADUTO = ("Failed to authenticate: this login reached its time limit and cannot be renewed. Run `claude auth login` to "
           "sign in again, or use `claude setup-token` and set CLAUDE_CODE_OAUTH_TOKEN for unattended jobs")


def finto():
    j = MagicMock()
    j.scarta, j.risposta, j.richiesta, j.claude_valido = False, "", "che ore sono", True
    j.frasi.fine.return_value, j.da_dire = [], queue.Queue()
    j.emergenza.errore_claude.return_value = False
    j.claude.lavora_in_sottofondo.return_value, j.claude.locale = False, False
    j.mandati = []
    j.evento = lambda **k: j.mandati.append(k)
    j._accesso_claude = lambda ok: principale.Jarvis._accesso_claude(j, ok)
    return j


def fine(j, risultato, errore):
    principale.Jarvis._claude_fine(j, risultato, errore)
    dette = []
    while not j.da_dire.empty():
        dette.append(j.da_dire.get())
    return dette


def test_accesso_scaduto_detto_in_italiano_e_segnalato():
    j = finto()
    dette = fine(j, SCADUTO, SCADUTO)
    assert dette[-1] is None and len(dette) == 2 and "accesso di Claude" in dette[0]
    assert {"claude_accesso": False} in j.mandati
    scritta = next(e["jarvis"] for e in j.mandati if "jarvis" in e)
    assert scritta == dette[0] and "authenticate" not in scritta      # la chat e il telefono dicono la stessa cosa


def test_tornato_l_accesso_l_avviso_sparisce():
    j = finto()
    fine(j, SCADUTO, SCADUTO)
    j.mandati.clear()
    assert fine(j, "Sono le dieci.", None) == [None]
    assert {"claude_accesso": True} in j.mandati
    j.mandati.clear()
    fine(j, "Sono le dieci.", None)
    assert not any("claude_accesso" in e for e in j.mandati)          # detto una volta, non a ogni turno


def test_altri_errori_non_parlano_di_accesso():
    j = finto()
    assert fine(j, "", "exit code 1")[0] == "exit code 1"
    assert not any("claude_accesso" in e for e in j.mandati)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
