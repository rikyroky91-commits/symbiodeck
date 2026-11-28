"""Prove della "P" di Portal Boost (stato letto dal file dell'icona, comandi scritti nel file):
python tests/test_portal_boost.py oppure pytest."""
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import pannello  # noqa: E402
from pannello import PortalBoost  # noqa: E402


def cartella(stato=None):
    d = Path(tempfile.mkdtemp())
    (d / "portal_boost_tray.py").write_text("# finto")
    if stato is not None:
        (d / "portal-boost-stato.json").write_text(json.dumps(stato))
    return d


class FintoRun:
    def __init__(self, codice=0):
        self.chiamate, self.codice = [], codice

    def __call__(self, argomenti, **_):
        self.chiamate.append(argomenti)
        return type("R", (), {"returncode": self.codice, "stdout": "", "stderr": "non trovata"})()


def test_assente():
    assert PortalBoost(Path(tempfile.mkdtemp())).stato()["fase"] == "assente"


def test_fasi_dell_icona():
    for fase, attesa in (("live", "attivo"), ("waiting", "attesa"), ("off", "spento"), ("error", "errore")):
        p = PortalBoost(cartella({"fase": fase, "testo": "x", "profilo": "100", "ora": time.time()}))
        assert p.stato()["fase"] == attesa


def test_icona_chiusa_o_ferma():
    assert PortalBoost(cartella()).stato()["fase"] == "chiuso"
    vecchio = PortalBoost(cartella({"fase": "live", "ora": time.time() - 30}))
    assert vecchio.stato()["fase"] == "chiuso"   # non scrive da 30 s: è chiusa o bloccata


def test_tocco_a_icona_chiusa_avvia_l_attivita():
    d = cartella()
    finto = FintoRun()
    vero, pannello.subprocess.run = pannello.subprocess.run, finto
    try:
        p = PortalBoost(d)
        assert p.comanda("attiva")["fase"] == "avvio"
        assert finto.chiamate == [["schtasks", "/run", "/tn", "PortalBoost"]]
        assert json.loads((d / "portal-boost-comando.json").read_text())["azione"] == "attiva"
        p.comanda("attiva")                      # secondo tocco mentre parte: niente secondo avvio
        assert len(finto.chiamate) == 1
    finally:
        pannello.subprocess.run = vero


def test_attivita_mancante():
    d = cartella()
    vero, pannello.subprocess.run = pannello.subprocess.run, FintoRun(1)
    try:
        try:
            PortalBoost(d).comanda("attiva")
            assert False, "doveva dare errore"
        except ValueError as e:
            assert "Installa" in str(e)
        assert not (d / "portal-boost-comando.json").exists()
    finally:
        pannello.subprocess.run = vero


def test_comandi_a_icona_accesa():
    d = cartella({"fase": "waiting", "profilo": "65", "ora": time.time()})
    p = PortalBoost(d)
    p.comanda("profilo", "100")
    assert json.loads((d / "portal-boost-comando.json").read_text())["profilo"] == "100"
    for sbagliato in (("profilo", "80"), ("spegni-tutto", None)):
        try:
            p.comanda(*sbagliato)
            assert False
        except ValueError:
            pass


def test_ripara_a_icona_chiusa_rifiutato():
    try:
        PortalBoost(cartella()).comanda("ripara")
        assert False
    except ValueError as e:
        assert "chiuso" in str(e)


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
