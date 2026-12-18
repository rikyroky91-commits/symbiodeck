"""«Riapri Jarvis» dal tablet (2026-12-18): chiuso Jarvis dal menu sul PC, prima solo Symbiodeck lo riapriva e il
tablet restava su «PC ✕». Ora il pannello dice al tablet che è chiuso e lo riapre su richiesta.
python tests/test_jarvis_riapri.py oppure pytest."""
import sys
import tempfile
import types
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))
import pannello  # noqa: E402


def _con_cartella(prova):
    prima = pannello.QUI
    pannello.QUI = Path(tempfile.mkdtemp())
    (pannello.QUI / "jarvis-dati").mkdir()
    try:
        prova(pannello.QUI / "jarvis-dati" / "chiuso-dall-utente")
    finally:
        pannello.QUI = prima


def test_riapri_toglie_il_file_della_chiusura():
    def prova(chiuso):
        assert not pannello.jarvis_chiuso_dall_utente()
        assert pannello.riapri_jarvis() is False, "non era chiuso: niente da fare"
        chiuso.write_text("2026-12-18 21:11:35")
        assert pannello.jarvis_chiuso_dall_utente()
        assert pannello.riapri_jarvis() is True
        assert not chiuso.exists() and not pannello.jarvis_chiuso_dall_utente()
    _con_cartella(prova)


def test_azione_jarvis_dal_tablet():
    finto = types.SimpleNamespace(server=types.SimpleNamespace(cfg={}))

    def prova(chiuso):
        chiuso.write_text("x")
        r = pannello.Gestore.azione(finto, {"tipo": "jarvis", "azione": "riapri"})
        assert r == {"ok": True, "riaperto": True} and not chiuso.exists()
        try:
            pannello.Gestore.azione(finto, {"tipo": "jarvis", "azione": "spegni"})
        except ValueError:
            pass
        else:
            raise AssertionError("dal tablet si può solo riaprire")
    _con_cartella(prova)


def test_il_tablet_sa_che_e_chiuso_e_mostra_riapri():
    pannello_js = (RADICE / "web" / "pannello.js").read_text(encoding="utf-8")
    jarvis_js = (RADICE / "web" / "jarvis.js").read_text(encoding="utf-8")
    sorgente = (RADICE / "server" / "pannello.py").read_text(encoding="utf-8")
    assert 'dati["jarvis_chiuso"]' in sorgente, "il flusso del pannello porta lo stato al tablet"
    assert '"jarvis-chiuso"' in pannello_js and '"riapri-jarvis"' in pannello_js
    assert '{ tipo: "jarvis", azione: "riapri" }' in pannello_js
    assert 'addEventListener("jarvis-chiuso"' in jarvis_js and "Riapri Jarvis" in jarvis_js
    # Parla, Maverick e Turbo con Jarvis chiuso lo riaprono invece di parlare con un Jarvis spento
    for pulsante in ("j-parla", "j-maverick", "j-turbo"):
        i = jarvis_js.index('$("%s").onclick' % pulsante)
        assert "seChiuso()" in jarvis_js[i:i + 120], pulsante


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
