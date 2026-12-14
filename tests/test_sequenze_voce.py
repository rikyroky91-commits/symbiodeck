"""Test per i trigger vocali a zero token delle scorciatoie multi-passo (FEAT-07)."""
import sys
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "server"
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

import sequenze  # noqa: E402
from jarvis import principale  # noqa: E402


def test_pulisci_voce():
    assert sequenze.pulisci_voce("  modalità   cinema ,  cinema  ") == "modalità cinema, cinema"
    assert sequenze.pulisci_voce("x") == ""
    assert len(sequenze.pulisci_voce("a" * 120)) <= 80


def test_cerca_vocale_varianti():
    scorciatoie = [
        {"id": "s0", "nome": "Screenshot", "tasti": "win+shift+s"},
        {"id": "s1", "nome": "Cinema", "tasti": "win+d; alexa:spegni le luci", "voce": "modalità cinema | cinema"},
        {"id": "s2", "nome": "Pausa musica", "tasti": "media_play_pause", "voce": "pausa musica, ferma la musica"},
    ]
    assert sequenze.cerca_vocale("modalità cinema", scorciatoie)["id"] == "s1"
    assert sequenze.cerca_vocale("Jarvis, attiva modalità cinema!", scorciatoie)["id"] == "s1"
    assert sequenze.cerca_vocale("Hey Jarvis esegui ferma la musica", scorciatoie)["id"] == "s2"
    assert sequenze.cerca_vocale("apri steam", scorciatoie) is None
    assert sequenze.cerca_vocale("", scorciatoie) is None
    assert sequenze.cerca_vocale("screenshot", scorciatoie) is None


def test_locale_esegue_scorciatoia_vocale_senza_modello():
    j = object.__new__(principale.Jarvis)
    j.imp = {"attivo": True, "privata": True}
    j.in_gioco = False
    j.dettatura = False
    j.ultron_attiva = False
    j.claude = mock.Mock(locale=False, occupato=False)
    j.claude.lavora_in_sottofondo.return_value = False
    j.promemoria = mock.Mock()
    j.promemoria.rispondi.return_value = ""
    detto = []
    j.di = detto.append
    j.evento = mock.Mock()
    j._torna_libero = mock.Mock()

    scorciatoie = [{"id": "s0", "nome": "Cinema", "tasti": "win+d", "voce": "modalità cinema"}]
    with mock.patch.object(principale, "scorciatoie_pannello", return_value=scorciatoie), \
            mock.patch.object(principale.casa_voce, "pronta", return_value=False), \
            mock.patch.object(principale, "api_pannello", return_value={"ok": True}) as post:
        ok = j._comando_locale("Jarvis, attiva modalità cinema")

    assert ok is True
    post.assert_called_once_with("/api/azione", {"tipo": "scorciatoia", "id": "s0"})
    assert detto == ["Fatto: Cinema."]
    j._torna_libero.assert_called_once()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
