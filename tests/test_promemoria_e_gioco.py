"""Test per promemoria ricorrenti (FEAT-03) e riepilogo sessione di gioco (FEAT-10)."""
import io
import json
import sys
from datetime import datetime
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "server"
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

import sessione_gioco  # noqa: E402
from jarvis import principale, promemoria, schede  # noqa: E402


def test_capisci_e_rischedula_ricorrenze(tmp_path: Path):
    adesso = datetime(2026, 12, 14, 8, 0)  # lunedì

    r_giorno = promemoria.capisci("ricordami ogni giorno alle 9 di mattina di prendere le vitamine", adesso=adesso)
    assert r_giorno["tipo"] == "nuovo"
    assert r_giorno["ricorrenza"] == {"tipo": "giorno"}
    assert r_giorno["quando"] == datetime(2026, 12, 14, 9, 0)

    r_feriali = promemoria.capisci("ricordami ogni giorno feriale alle 8:30 di mattina di aprire la posta", adesso=datetime(2026, 12, 12, 10, 0))  # sabato
    assert r_feriali["ricorrenza"] == {"tipo": "feriali"}
    assert r_feriali["quando"] == datetime(2026, 12, 14, 8, 30)  # lunedì

    r_sett = promemoria.capisci("ricordami ogni venerdì alle 18 di fare il backup", adesso=adesso)
    assert r_sett["ricorrenza"] == {"tipo": "settimana", "giorno": 4}
    assert r_sett["quando"] == datetime(2026, 12, 18, 18, 0)

    file_p = tmp_path / "promemoria.json"
    p = promemoria.Promemoria(file_p, di=lambda *_: None, log=lambda *_: None)
    p.rispondi(r_giorno)
    p.aggiungi(datetime(2026, 12, 14, 8, 30), "singolo")

    assert p.elenco()[0]["testo"] == "singolo"
    assert p.elenco()[1]["ricorrenza_testo"] == "ogni giorno"

    # Alle 08:45 del 14/12 scade solo "singolo"
    sc = p.scaduti(adesso=datetime(2026, 12, 14, 8, 45))
    assert [v["testo"] for v in sc] == ["singolo"]
    assert len(p.voci) == 1

    # Alle 09:05 del 14/12 scade il ricorrente e viene rischedulato al 15/12 alle 09:00
    sc2 = p.scaduti(adesso=datetime(2026, 12, 14, 9, 5))
    assert [v["testo"] for v in sc2] == ["prendere le vitamine"]
    assert len(p.voci) == 1
    assert datetime.fromtimestamp(p.voci[0]["quando"]) == datetime(2026, 12, 15, 9, 0)

    # Ricarica da disco
    p2 = promemoria.Promemoria(file_p, di=lambda *_: None, log=lambda *_: None)
    assert len(p2.voci) == 1
    assert p2.voci[0]["ricorrenza"] == {"tipo": "giorno"}


def test_tracciatore_gioco_e_scheda():
    tr = sessione_gioco.TracciatoreGioco(min_durata=180, fine_pausa=25)

    def campione(fps, t, gpu_t=68, cpu_t=62, watt=220, titolo="Cyberpunk 2077", proc="Cyberpunk2077.exe"):
        return {
            "t": t,
            "fps": {"ora": fps},
            "gpu": {"temp": gpu_t, "watt": watt},
            "cpu": {"temp": cpu_t},
            "primo_piano": {"titolo": titolo, "processo": proc},
        }

    # Sessione troppo breve (< 180s) -> ignorata
    for i in range(10):
        assert tr.campiona(campione(90, 1000 + i), ora=1000 + i) is None
    assert tr.campiona({"t": 1040, "fps": {"ora": None}}, ora=1040) is None
    assert tr.ultimo is None

    # Sessione valida con breve pausa < 25s che non spezza la sessione
    for i in range(0, 100, 10):
        assert tr.campiona(campione(100, 2000 + i, gpu_t=70), ora=2000 + i) is None
    # alt-tab di 15s
    assert tr.campiona({"t": 2105, "fps": {"ora": 0}}, ora=2105) is None
    for i in range(110, 220, 10):
        assert tr.campiona(campione(80 + (i % 20), 2000 + i, gpu_t=74, cpu_t=69, watt=260), ora=2000 + i) is None

    # Fine pausa >= 25s -> riepilogo
    riepilogo = tr.campiona({"t": 2240, "fps": {"ora": None}}, ora=2240)
    assert riepilogo is not None
    assert riepilogo["gioco"] == "Cyberpunk 2077"
    assert riepilogo["durata_s"] == 210
    assert riepilogo["gpu_temp_max"] == 74.0
    assert riepilogo["cpu_temp_max"] == 69.0
    assert riepilogo["gpu_watt_max"] == 260.0
    assert tr.ultimo == riepilogo

    sc = sessione_gioco.scheda(riepilogo)
    validata = schede.valida(sc)
    assert validata["titolo"].startswith("Sessione conclusa")
    assert "Cyberpunk 2077" in sessione_gioco.frase(riepilogo)


def test_endpoint_scheda_gioco_solo_pc():
    risposte = []
    g = object.__new__(principale.Gestore)
    g.client_address = ("127.0.0.1", 55555)
    g.headers = {"X-Token": "tok-tablet", "Content-Length": "2"}
    g.path = "/jarvis/scheda-gioco"
    g.rfile = io.BytesIO(b"{}")
    g.server = mock.Mock()
    g.server.jarvis = mock.Mock()
    g.server.jarvis.mostra_scheda.return_value = {"ok": True, "id": 1}
    g.manda = lambda codice, corpo: risposte.append((codice, corpo))

    with mock.patch.object(principale.Gestore, "j", new=property(lambda self: self.server.jarvis)), \
            mock.patch.object(principale, "token_pannello", return_value=("tok-tablet", "tok-pc")):
        g.do_POST()
    assert risposte[-1][0] == 403

    payload = json.dumps({"gioco": "Hades II", "durata_s": 600, "fps_medi": 144, "fps_low1": 120}).encode("utf-8")
    g.headers = {"X-Token": "tok-pc", "Content-Length": str(len(payload))}
    g.rfile = io.BytesIO(payload)
    with mock.patch.object(principale.Gestore, "j", new=property(lambda self: self.server.jarvis)), \
            mock.patch.object(principale, "token_pannello", return_value=("tok-tablet", "tok-pc")):
        g.do_POST()
    assert risposte[-1][0] == 200
    g.server.jarvis.mostra_scheda.assert_called_once()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
