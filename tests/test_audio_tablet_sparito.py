"""Il tablet sparisce, o il microfono del PC ammutolisce (dal vivo il 2026-12-25: tablet spento, Jarvis ascoltava solo da lì
e non sentiva e non parlava senza dire perché)."""
import sys
import threading
import types
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))
pytest.importorskip("numpy")
principale = pytest.importorskip("jarvis.principale")
from jarvis import audio  # noqa: E402


class Mic:
    def __init__(self): self.ok, self.aperture, self.nome = True, 0, None
    def vivo(self): return self.ok
    def avvia(self, nome): self.aperture, self.nome = self.aperture + 1, nome
    def ferma(self): pass


class Casse:
    def __init__(self): self.flusso = None
    def avvia(self, nome): self.flusso = nome or "predefinite"
    def ferma(self): self.flusso = None


def finto(**imp):
    j = principale.Jarvis.__new__(principale.Jarvis)
    j.imp = dict({"microfono": "tablet", "casse": "tablet", "attivo": True, "microfono_pc": "", "casse_pc": ""}, **imp)
    j.tablet = types.SimpleNamespace(c_e=True, collegato=lambda: j.tablet.c_e, microfono_attivo=lambda: j.tablet.c_e)
    j.mic_pc, j.casse_pc, j.blocco_audio_pc = Mic(), Casse(), threading.Lock()
    j.tablet_c_e, j._tablet_visto, j._mic_prove, j._mic_riprova = True, 0.0, 0, 0.0
    j.mandati = []
    j.evento = lambda **k: j.mandati.append(k)
    return j


def test_tablet_sparito_la_voce_passa_alle_casse_del_pc_e_poi_torna():
    j = finto()
    j._giro_audio(100.0)
    j.tablet.c_e = False
    j._giro_audio(110.0)
    assert j.casse_pc.flusso is None and not j.mandati, "dieci secondi senza Wi-Fi non sono un tablet sparito"
    j._giro_audio(125.0)
    assert j.casse_pc.flusso and j.mandati[-1]["tablet"]["altoparlante"] is False
    j.tablet.c_e = True
    j._giro_audio(130.0)
    assert j.casse_pc.flusso is None and j.mandati[-1]["tablet"]["altoparlante"] is True
    assert j.mic_pc.aperture == 0, "il microfono del PC non si apre da solo: lo sceglie l'utente"


def test_dove_esce_la_voce():
    tablet, casse = types.SimpleNamespace(collegato=lambda: False), Casse()
    u = types.SimpleNamespace(visore=None, dove="tablet", tablet=tablet, casse_pc=casse)
    assert audio.Uscita._destinazione(u) is tablet          # casse del PC chiuse: come prima
    casse.avvia("")
    assert audio.Uscita._destinazione(u) is casse
    tablet.collegato = lambda: True
    assert audio.Uscita._destinazione(u) is tablet


def test_microfono_del_pc_muto_si_riapre_da_solo(monkeypatch):
    rinfrescati = []
    monkeypatch.setattr(audio, "rinfresca_dispositivi", lambda: rinfrescati.append(1))
    j = finto(microfono="pc", microfono_pc="Webcam")
    j._giro_audio(100.0)
    assert j.mic_pc.aperture == 0
    j.mic_pc.ok = False
    j._giro_audio(103.0), j._giro_audio(104.0)              # subito, poi si aspetta un po' tra una prova e l'altra
    assert j.mic_pc.aperture == 1 and j.mic_pc.nome == "Webcam" and not rinfrescati
    j._giro_audio(109.0)
    assert j.mic_pc.aperture == 2 and rinfrescati, "dalla seconda prova si rilegge l'elenco (webcam riattaccata)"
    j.mic_pc.ok = True
    j._giro_audio(112.0)
    assert j._mic_prove == 0 and j.mandati[-1]["tablet"]["pc"] is True
    j.mic_pc.ok, j.imp["attivo"] = False, False             # Jarvis in pausa: il microfono resta chiuso
    j._giro_audio(200.0)
    assert j.mic_pc.aperture == 2


def test_nome_lungo_del_microfono(monkeypatch):
    elenco = [{"id": 1, "nome": "Microfono (2- PlayStation Link "}, {"id": 3, "nome": "Microfono (Depstech webcam MIC)"}]
    monkeypatch.setattr(audio, "dispositivi", lambda: {"ingressi": elenco, "uscite": []})
    assert audio._indice("Microfono (2- PlayStation Link Adapter)", True) == 1
    assert audio._indice("Microfono (Depstech webcam MIC)", True) == 3
    assert audio._indice("Microfono (Altro)", True) is None and audio._indice("", True) is None


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
