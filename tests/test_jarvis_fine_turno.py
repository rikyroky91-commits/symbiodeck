"""Fine del turno capita dalla voce (Smart Turn v3.2, fine_turno.py, dal 2026-12-11).
Senza il modello vero (un Smart Turn finto): python tests/test_jarvis_fine_turno.py
Con il modello vero, se c'è in server/jarvis-dati/modelli/, si prova anche quello."""
import io
import sys
import time
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from test_jarvis_parola import SILENZIO, VOCE, _avvia, _blocco, _jarvis, _manda  # noqa: E402
from jarvis import fine_turno  # noqa: E402
from jarvis.principale import Jarvis  # noqa: E402

TMP = Path(__file__).resolve().parent / "_tmp_fine_turno"


class _Finto:
    """Smart Turn finto: la probabilità la decide il test."""
    pronto = True

    def __init__(self, p):
        self.p = p
        self.chiamate = []

    def prepara(self):
        pass

    def probabilita(self, pcm):
        self.chiamate.append(len(pcm))
        return self.p(len(self.chiamate)) if callable(self.p) else self.p


def _ascolto(p, trascrivi=lambda pcm: "Apri Spotify.", pausa=1.8):
    j = _jarvis(lambda pcm: (False, ""))
    j.imp.update(pausa=pausa, pausa_rapida=0.8, fine_turno=True, soglia_fine_turno=0.8)
    j.stt.trascrivi = trascrivi
    j.fine_turno = _Finto(p)
    j.conversazione, j.stato = True, "ascolto"
    _avvia(j)
    return j


def _frase(j, n=10):
    _manda(j, [_blocco(VOCE) for _ in range(n)], pausa=0.005)


def _silenzio(j, secondi):
    _manda(j, [_blocco(SILENZIO) for _ in range(round(secondi / 0.08))], pausa=0.08)


def test_frase_finita_si_chiude_a_0_3_s():
    j = _ascolto(0.95)
    _frase(j)
    _silenzio(j, 0.48)                     # 0,32 s il controllo, poi il risultato arriva
    tipo, dato = j.richieste.get(timeout=1)
    assert tipo == "voce"
    assert len(j.fine_turno.chiamate) == 1


def test_frase_non_finita_aspetta_la_pausa():
    j = _ascolto(0.2)
    _frase(j)
    _silenzio(j, 1.3)
    assert j.richieste.empty()             # due controlli, entrambi "non finita": si aspetta
    assert len(j.fine_turno.chiamate) == 2
    _silenzio(j, 0.7)
    assert j.richieste.get(timeout=1)[0] == "voce"


def test_secondo_controllo_basta_0_5():
    j = _ascolto(lambda n: 0.6 if n == 1 else 0.7)   # 0,6 < 0,8 al primo, 0,7 >= 0,5 al secondo
    _frase(j)
    _silenzio(j, 0.6)
    assert j.richieste.empty()
    _silenzio(j, 0.6)
    assert j.richieste.get(timeout=1)[0] == "voce"


def test_frase_sospesa_vince_su_smart_turn():
    j = _ascolto(0.99, trascrivi=lambda pcm: "Apri la cartella delle foto e")
    j.stt.veloce = lambda: True            # scheda video o Parakeet: si aspetta il testo
    _frase(j)
    _silenzio(j, 1.4)                      # Smart Turn dice finita, ma il testo finisce con "e": non si chiude
    assert j.richieste.empty()


def test_riconoscimento_veloce_aspetta_il_testo_poi_chiude():
    def trascrivi(pcm):
        time.sleep(0.15)
        return "Accendi le luci."
    j = _ascolto(0.95, trascrivi=trascrivi)
    j.stt.veloce = lambda: True
    _frase(j)
    t = time.time()
    _silenzio(j, 0.8)
    tipo, dato = j.richieste.get(timeout=1)
    assert isinstance(dato, tuple) and Jarvis._trascrivi_frase(j, dato) == "Accendi le luci."
    assert time.time() - t < 1.0           # ben prima della pausa intera (1,8 s)


def test_riconoscimento_lento_chiude_senza_aspettare():
    def lento(pcm):
        time.sleep(3)
        return "Accendi le luci."
    j = _ascolto(0.95, trascrivi=lento)
    _frase(j)
    _silenzio(j, 0.48)
    assert j.richieste.get(timeout=1)[0] == "voce"


def test_riprendere_a_parlare_azzera_il_giudizio():
    j = _ascolto(lambda n: 0.1 if n == 1 else 0.95)
    _frase(j)
    _silenzio(j, 0.5)                      # primo: non finita
    _frase(j)                              # riprendi
    _silenzio(j, 0.5)                      # di nuovo dal primo controllo: finita
    assert j.richieste.get(timeout=1)[0] == "voce"
    assert j.richieste.empty()
    assert len(j.fine_turno.chiamate) == 2 and j.fine_turno.chiamate[1] > j.fine_turno.chiamate[0]


def test_spento_resta_la_pausa_fissa():
    j = _ascolto(0.99)
    j.imp["fine_turno"] = False
    _frase(j)
    _silenzio(j, 1.0)
    assert j.richieste.empty() and not j.fine_turno.chiamate


def test_modello_che_si_rompe_torna_alla_pausa():
    j = _ascolto(0.99)

    def rotto(pcm):
        raise RuntimeError("onnx")
    j.fine_turno.probabilita = rotto
    j.fine_turno.sessione = object()
    _frase(j)
    _silenzio(j, 1.0)
    assert j.richieste.empty()


def test_turno_finito_soglie():
    j = _jarvis(lambda pcm: (False, ""))
    j.imp["soglia_fine_turno"] = 0.8
    assert Jarvis._turno_finito(j, {"p": [0.79, None]}, None) == 0
    assert Jarvis._turno_finito(j, {"p": [0.81, None]}, None) == 0.81
    assert Jarvis._turno_finito(j, {"p": [0.3, 0.5]}, None) == 0.5
    assert Jarvis._turno_finito(j, None, None) == 0


def test_controlli_solo_a_0_32_e_0_96_s():
    assert [fine_turno.controllo_dovuto(s, 0) for s in range(1, 14)].count(0) == 1
    assert fine_turno.controllo_dovuto(4, 0) == 0 and fine_turno.controllo_dovuto(12, 1) == 1
    assert fine_turno.controllo_dovuto(12, 0) is None and fine_turno.controllo_dovuto(4, 1) is None


def test_audio_in_fondo_agli_8_secondi():
    a = fine_turno.ultimi_8s(np.ones(16000, np.float32))
    assert a.size == 128000 and a[-1] == 1 and a[0] == 0
    b = fine_turno.ultimi_8s(np.arange(200000, dtype=np.float32))
    assert b.size == 128000 and b[-1] == 199999


def test_caratteristiche_come_whisper():
    x = fine_turno.caratteristiche(fine_turno.ultimi_8s(np.random.default_rng(1).standard_normal(20000) * 0.1))
    assert x.shape == (80, 800) and x.dtype == np.float32
    assert -1.6 < float(x.min()) and float(x.max()) < 2.0
    # il banco di filtri ha un triangolo per mel, nessuna colonna vuota
    assert (fine_turno._MEL.sum(axis=0) > 0).all()


def test_scaricamento_controlla_lo_sha():
    import shutil
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    buono = b"modello finto"
    pacchetto = io.BytesIO()
    with zipfile.ZipFile(pacchetto, "w") as z:
        z.writestr(fine_turno.DENTRO, buono)
    ruota = TMP / "pacchetto.whl"
    ruota.write_bytes(pacchetto.getvalue())
    import hashlib
    with mock.patch.object(fine_turno, "SHA256", hashlib.sha256(buono).hexdigest()):
        dest = fine_turno.scarica(TMP / "modelli", url=ruota.as_uri())
        assert dest.read_bytes() == buono
        assert fine_turno.scarica(TMP / "modelli", url="file:///non/esiste") == dest   # già c'è: non riscarica
    with mock.patch.object(fine_turno, "SHA256", "0" * 64):
        try:
            fine_turno.scarica(TMP / "altro", url=ruota.as_uri())
            assert False, "doveva rifiutarlo"
        except RuntimeError:
            pass
        assert not (TMP / "altro" / fine_turno.NOME).exists()
    shutil.rmtree(TMP, ignore_errors=True)


def test_senza_modello_e_senza_rete_non_si_rompe():
    righe = []
    f = fine_turno.FineTurno(lambda *a: righe.append(a), cartella=TMP / "vuota", scarica_se_manca=False)
    f._carica()
    assert not f.pronto and f.probabilita(np.zeros(1000, np.int16)) is None and righe


def test_modello_vero_se_presente():
    vero = fine_turno.CARTELLA / fine_turno.NOME
    if not vero.exists():
        print("  (modello vero assente: saltato)")
        return
    import importlib.util
    if importlib.util.find_spec("onnxruntime") is None:   # modello scaricato da Jarvis, ma un Python senza onnxruntime
        print("  (onnxruntime assente: saltato)")
        return
    f = fine_turno.FineTurno(lambda *a: None)
    f._carica()
    t = time.time()
    p = f.probabilita(np.zeros(16000, np.int16))
    assert 0.0 <= p <= 1.0 and time.time() - t < 2



def test_fine_turno_assegnato_una_volta():
    """Il 2026-12-12 un vecchio self.fine_turno = threading.Event() più in basso in __init__ sovrascriveva FineTurno:
    sul PC vero ciclo_ascolto cadeva a ogni giro ("'Event' object has no attribute 'prepara'"). I test qui sopra
    costruiscono Jarvis senza __init__ e non lo vedevano."""
    sorgente = (Path(__file__).resolve().parent.parent / "server" / "jarvis" / "principale.py").read_text(encoding="utf-8")
    assert sorgente.count("self.fine_turno = ") == 1, "self.fine_turno va assegnato solo a FineTurno"

if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
