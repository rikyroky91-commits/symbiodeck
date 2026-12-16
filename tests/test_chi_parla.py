"""Ascolto di seguito: voce vicina e contesto (jarvis/chi_parla.py, 2026-12-16). python tests/test_chi_parla.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from jarvis import chi_parla  # noqa: E402


def test_voce_vicina_e_lontana():
    f = Path(tempfile.mkdtemp()) / "voce-utente.json"
    v = chi_parla.VoceUtente(f, margine_db=12)
    assert not v.lontana(-60)                       # senza riferimento non si scarta niente
    v.aggiorna(-22)
    v.aggiorna(-24)
    assert -24 <= v.livello <= -22
    assert not v.lontana(-28)                       # un po' più piano: sei sempre tu
    assert v.lontana(-40)                           # 17 dB sotto: voce lontana della stanza
    # il riferimento si ricorda dopo un riavvio
    assert abs(chi_parla.VoceUtente(f).livello - v.livello) < 0.1
    assert chi_parla.livello_frase([]) is None
    assert chi_parla.livello_frase([-50, -30, -20, -21, -22]) == -21
    assert round(chi_parla.livello_db(0.1)) == -20


def test_contesto():
    chiesti = []

    def modello(risposta):
        def chiedi(sistema, testo):
            chiesti.append(testo)
            return risposta
        return chiedi
    # «Jarvis» nella frase: sì, senza chiedere
    assert chi_parla.per_jarvis("Jarvis salvalo", "Vuoi che lo salvi?", modello("NO"))
    assert chiesti == []
    # la frase della stanza del 2026-12-16
    assert not chi_parla.per_jarvis("Well you got it.", "Vuoi che lo salvi o che aggiunga i numeri?", modello("NO"))
    assert "Vuoi che lo salvi" in chiesti[-1] and "Well you got it." in chiesti[-1]
    assert chi_parla.per_jarvis("sì salvalo sul desktop", "Vuoi che lo salvi?", modello("SÌ"))
    # modello che non risponde o risponde strano: nel dubbio si tiene
    assert chi_parla.per_jarvis("aggiungi i numeri", "", modello(None))
    assert chi_parla.per_jarvis("aggiungi i numeri", "", modello("boh"))
    assert not chi_parla.per_jarvis("", "", modello("SI"))
    assert chi_parla.leggi_si_no("**No.**") is False and chi_parla.leggi_si_no("Si") is True


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
