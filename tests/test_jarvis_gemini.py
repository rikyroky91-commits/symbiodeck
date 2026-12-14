"""Prove del modello vocale Gemini (gemini-3.8-flash + gemini-3.8-flash-tts): python tests/test_jarvis_gemini.py"""
import base64
import io
import json
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))

from jarvis import cervello, gemini, voce_claude  # noqa: E402


class _SseResp:
    def __init__(self, eventi):
        self._righe = [f"data: {json.dumps(e)}\n".encode("utf-8") for e in eventi]

    def __iter__(self):
        return iter(self._righe)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def close(self):
        pass


def test_chiave_e_privata():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "gemini.json"
        with mock.patch.object(gemini, "FILE_CHIAVE", f), mock.patch.dict("os.environ", {}, clear=True):
            assert gemini.chiave() == ""
            assert not gemini.pronto({"privata": False})
            gemini.salva_chiave("AIzaTest1234567890")
            assert gemini.chiave() == "AIzaTest1234567890"
            assert gemini.pronto({"privata": False})
            assert not gemini.pronto({"privata": True})


def test_voce_gemini_thought_signature_e_delega_esecutore():
    with tempfile.TemporaryDirectory() as d:
        dati = Path(d)
        imp = {"modello_voce": "gemini", "effort_voce": "medium", "privata": False}
        vg = gemini.VoceGemini(dati, imp, 47802, "segreto", dati / "jarvis.json")
        pezzi, strumenti = [], []
        done = threading.Event()
        risultato_finale = []
        vg.ascoltatori(pezzi.append, lambda *_: None, lambda r, e: (risultato_finale.append((r, e)), done.set()))
        vg._su_strumento = lambda nome, args: strumenti.append((nome, args))

        chiamate_http = []
        turno1 = [
            {"candidates": [{"content": {"parts": [{"text": "ragiono...", "thought": True}]}}]},
            {"candidates": [{"content": {"parts": [
                {"functionCall": {"name": "esegui", "args": {"richiesta": "apri Steam"}},
                 "thoughtSignature": "SIG_OPACO_123"}
            ]}}]},
        ]
        turno2 = [
            {"candidates": [{"content": {"parts": [{"text": "Faccio aprire Steam."}]}}]},
        ]

        def fake_urlopen(req, timeout=60):
            corpo = json.loads(req.data.decode("utf-8"))
            chiamate_http.append(corpo)
            return _SseResp(turno1 if len(chiamate_http) == 1 else turno2)

        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "AIzaFake"}), \
                mock.patch("urllib.request.urlopen", fake_urlopen):
            vg.chiedi("Apri Steam")
            assert done.wait(5)

        assert risultato_finale == [("Faccio aprire Steam.", None)]
        assert pezzi == ["Faccio aprire Steam."]      # il pensiero interno non viene letto a voce
        assert strumenti == [("mcp__jarvis__esegui", {"richiesta": "apri Steam"})]
        # verifica che thoughtSignature sia stata conservata intatta nella storia del turno successivo
        contents_t2 = chiamate_http[1]["contents"]
        assert contents_t2[1]["parts"][1]["thoughtSignature"] == "SIG_OPACO_123"
        assert contents_t2[2]["parts"][0]["functionResponse"]["name"] == "esegui"


def test_sintetizza_pcm_gemini_tts_e_strip_wav():
    pcm_atteso = b"\x01\x02" * 100
    wav_finto = b"RIFF" + b"\x00" * 40 + pcm_atteso

    class _Resp:
        def read(self):
            return json.dumps({"candidates": [{"content": {"parts": [
                {"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(wav_finto).decode()}}
            ]}}]}).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "AIzaFake"}), \
            mock.patch("urllib.request.urlopen", lambda req, timeout=15: _Resp()):
        out = gemini.sintetizza_pcm("Ciao!", "gemini:Charon")
    assert out == pcm_atteso
    assert "gemini:Charon" in voce_claude.VOCI


def test_cervello_voce_instrada_su_gemini():
    with tempfile.TemporaryDirectory() as d:
        dati = Path(d)
        imp = {"modello_voce": "gemini", "effort_voce": "low", "privata": False}
        v = cervello.Voce(dati, imp, 47802, "int", dati / "jarvis.json")
        with mock.patch.object(v._gemini, "chiedi", return_value=None) as mk:
            v.chiedi("Ciao")
            mk.assert_called_once_with("Ciao", None)
        imp["modello_voce"] = "haiku"
        assert not v._usa_gemini()


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
