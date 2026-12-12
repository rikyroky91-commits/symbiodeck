"""Parakeet v3 sul processore (voce_claude.Parakeet, dal 2026-12-11): scelta, ripiego su Whisper medium, verifica
della parola chiave. Senza modelli veri: python tests/test_jarvis_parakeet.py"""
import sys
import types
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from jarvis import voce_claude  # noqa: E402
from jarvis.voce_claude import Trascrittore  # noqa: E402


class _ParakeetFinto:
    testo = "Che ore sono?"
    creati = 0

    def __init__(self, *a, **k):
        _ParakeetFinto.creati += 1

    def trascrivi(self, audio):
        return self.testo


class _Segmento:
    def __init__(self, testo):
        self.text, self.no_speech_prob, self.avg_logprob = testo, 0.0, -0.1


class _WhisperFinto:
    caricati = []

    def __init__(self, nome, device="cpu", **k):
        _WhisperFinto.caricati.append((nome, device))

    def transcribe(self, audio, **k):
        return [_Segmento("Ehi Jarvis" if k.get("hotwords") else "Ehi")], None


def _trascrittore(**imp):
    _WhisperFinto.caricati = []
    t = Trascrittore(dict({"stt": "auto"}, **imp), lambda *a: None)
    t._gpu_presente = lambda: False
    return t


def _con_finti(parakeet=_ParakeetFinto):
    fw = types.SimpleNamespace(WhisperModel=_WhisperFinto)
    return mock.patch.dict(sys.modules, {"faster_whisper": fw}), mock.patch.object(voce_claude, "Parakeet", parakeet)


def test_senza_scheda_video_usa_parakeet():
    a, b = _con_finti()
    with a, b:
        t = _trascrittore()
        assert t.trascrivi(np.zeros(16000, np.int16)) == "Che ore sono?"
        assert t.caricato == "parakeet" and t.veloce() and not _WhisperFinto.caricati


def test_parakeet_che_manca_ripiega_su_medium():
    def rotto(*a, **k):
        raise ImportError("onnx_asr")
    a, b = _con_finti(rotto)
    with a, b:
        t = _trascrittore()
        t.prepara()
        assert t.caricato == "medium" and t.parakeet_guasto and not t.veloce()
        assert _WhisperFinto.caricati == [("medium", "cpu")]
        t.precarica_cpu()                      # non riprova Parakeet a ogni giro
        assert t._modello_cpu() == "medium"


def test_scelta_esplicita_di_whisper_resta():
    a, b = _con_finti()
    with a, b:
        t = _trascrittore(stt_cpu="small")
        t.prepara()
        assert t.caricato == "small" and not t.veloce()


def test_verifica_parola_parakeet_poi_whisper():
    a, b = _con_finti()
    with a, b:
        t = _trascrittore()
        _ParakeetFinto.testo = "Ehi Jarvis, che ore sono?"
        assert t.dice_jarvis(np.zeros(16000, np.int16))[0] is True
        assert not _WhisperFinto.caricati       # bastava Parakeet
        _ParakeetFinto.testo = "Ehi"
        si, testo = t.dice_jarvis(np.zeros(16000, np.int16))
        assert si and _WhisperFinto.caricati == [("medium", "cpu")]   # Whisper con il suggerimento "Jarvis"
        _ParakeetFinto.testo = "Che ore sono?"


def test_allucinazioni_scartate_anche_con_parakeet():
    a, b = _con_finti()
    with a, b:
        t = _trascrittore()
        _ParakeetFinto.testo = "Grazie per la visione."
        assert t.trascrivi(np.zeros(16000, np.int16)) == ""
        _ParakeetFinto.testo = "Che ore sono?"


def test_scheda_video_e_veloce():
    t = _trascrittore()
    t.dispositivo, t.caricato = "cuda", "large-v3-turbo"
    assert t.veloce()


def test_parakeet_vero_se_installato():
    try:
        import onnx_asr  # noqa: F401
    except ImportError:
        print("  (onnx-asr assente: saltato)")
        return
    if not (voce_claude.CARTELLA_PARAKEET / "config.json").exists():
        print("  (modello Parakeet assente: saltato)")
        return
    p = voce_claude.Parakeet()
    assert isinstance(p.trascrivi(np.zeros(16000, np.float32)), str)


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
