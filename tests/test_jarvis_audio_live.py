"""Audio nativo di Gemini Live (24 kHz) suonato a pezzi: Uscita.accoda non blocca, i pezzi suonano di fila senza
silenzi in mezzo, parla resta vero finché suonano e taci butta tutto. python tests/test_jarvis_audio_live.py"""
import sys
import time
import types
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from jarvis.audio import FREQ_OUT, Uscita  # noqa: E402


def _uscita():
    scritti = []
    casse = types.SimpleNamespace(scrivi=scritti.append, taci=lambda: None)
    tablet = types.SimpleNamespace(scrivi=scritti.append, taci=lambda: None)
    u = Uscita(casse, tablet)
    u.dove = "pc"
    return u, scritti


def test_pezzi_di_fila_senza_buchi_e_parla():
    u, scritti = _uscita()
    pezzo = (np.ones(FREQ_OUT // 25, dtype=np.int16) * 1000).tobytes()   # 40 ms come quelli di Gemini Live
    t0 = time.monotonic()
    for _ in range(10):
        assert u.accoda(pezzo)
    assert time.monotonic() - t0 < 0.05, "accoda non deve aspettare la riproduzione"
    assert u.parla
    scadenza = time.monotonic() + 3
    while u.parla and time.monotonic() < scadenza:
        time.sleep(0.02)
    assert not u.parla, "finiti i pezzi parla torna falso"
    audio = np.frombuffer(b"".join(scritti), dtype=np.int16)
    voce = np.flatnonzero(audio)
    assert len(voce) == 10 * (FREQ_OUT // 25), "tutti i campioni suonati"
    assert voce[-1] - voce[0] + 1 == len(voce), "nessun silenzio in mezzo ai pezzi"


def test_taci_butta_i_pezzi_e_azzera_parla():
    u, scritti = _uscita()
    pezzo = (np.ones(FREQ_OUT // 2, dtype=np.int16) * 1000).tobytes()
    for _ in range(8):
        u.accoda(pezzo)
    time.sleep(0.15)
    u.taci()
    assert not u.parla
    assert not u.accoda(pezzo), "interrotto: niente audio finché non riprende"
    u.riprendi()
    assert u.accoda(pezzo)


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
