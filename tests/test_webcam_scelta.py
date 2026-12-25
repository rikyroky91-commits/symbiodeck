"""Quale webcam si apre: la fisica anche al buio, le virtuali mai da sole, e mai dentro il pannello senza prova a parte.

Il 2026-12-25, con la luce spenta, la webcam vera veniva scartata e il pannello cadeva aprendo «Camera (NVIDIA Broadcast)».
"""
import sys
from pathlib import Path

import numpy as np
import pytest

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))
import webcam as w  # noqa: E402

VERA = {"indice": 0, "nome": "Webcam vera", "fisica": True}
SECONDA = {"indice": 1, "nome": "Webcam seconda", "fisica": True}
FINTA = {"indice": 2, "nome": "Camera virtuale", "fisica": False}


class Cap:
    """Una webcam finta: luce media, contrasto e rumore a scelta."""

    def __init__(self, luce=110, contrasto=40, rumore=2.5):
        self.rng, self.chiusa, self.rumore = np.random.default_rng(1), False, rumore
        self.base = np.clip(luce + contrasto * np.sin(np.linspace(0, 9, 320))[None, :, None], 0, 255) * np.ones((180, 1, 3))

    def isOpened(self): return not self.chiusa
    def read(self): return True, np.clip(self.base + self.rng.normal(0, self.rumore, self.base.shape), 0, 255).astype(np.uint8)
    def release(self): self.chiusa = True


@pytest.fixture
def banco(monkeypatch):
    b = {"cams": [VERA, FINTA], "caps": {}, "aperte": [], "prove": []}

    def pyav(nome, _r=None):
        b["aperte"].append(nome)
        return b["caps"].get(nome)

    def prova(nome, _i, modo):
        b["prove"].append((nome, modo))
        return b.get("sicura", False)
    monkeypatch.setattr(w, "elenca_webcam", lambda: [dict(c) for c in b["cams"]])
    monkeypatch.setattr(w, "apri_pyav", pyav)
    monkeypatch.setattr(w, "apri_veloce", lambda i, r=None: None)
    monkeypatch.setattr(w, "apri_indice", lambda i, r=None: None)
    monkeypatch.setattr(w, "_prova_a_parte", prova)
    monkeypatch.setattr(w, "PAZIENZA_PREF", 0.0)
    monkeypatch.setattr(w, "_modi_virtuali", {})
    return b


def test_al_buio_si_usa_la_webcam_vera(banco):
    banco["caps"] = {"Webcam vera": Cap(luce=20, contrasto=4), "Camera virtuale": Cap()}
    c = w.Webcam()
    assert c.apri() and c.nome == "Webcam vera"
    assert "Camera virtuale" not in banco["aperte"] and banco["prove"] == []
    assert c.leggi() is not None and c.stato()["poca_luce"]


def test_tra_due_vere_vince_quella_che_vede(banco):
    buia = Cap(luce=20, contrasto=4)
    banco["cams"] = [VERA, SECONDA]
    banco["caps"] = {"Webcam vera": buia, "Webcam seconda": Cap()}
    c = w.Webcam()
    assert c.apri() and c.nome == "Webcam seconda" and buia.chiusa
    c.leggi()
    assert not c.stato()["poca_luce"]


def test_vera_guasta_non_passa_alle_virtuali(banco):
    banco["caps"] = {"Webcam vera": Cap(luce=0, contrasto=0, rumore=0), "Camera virtuale": Cap()}      # coperchio chiuso
    assert not w.Webcam().apri()
    assert banco["aperte"] == ["Webcam vera"]


def test_virtuale_che_cade_non_si_apre_mai_qui(banco):
    banco["caps"] = {"Webcam vera": Cap(), "Camera virtuale": Cap()}
    c = w.Webcam(nome_preferito="Camera virtuale")
    assert c.apri() and c.nome == "Webcam vera"                       # si ripiega sulla vera
    assert "Camera virtuale" not in banco["aperte"]
    assert banco["prove"] == [("Camera virtuale", "pyav"), ("Camera virtuale", "indice")]


def test_virtuale_sana_scelta_dall_utente(banco):
    banco["sicura"] = True
    banco["caps"] = {"Webcam vera": Cap(), "Camera virtuale": Cap()}
    c = w.Webcam(nome_preferito="Camera virtuale")
    assert c.apri() and c.nome == "Camera virtuale"
    c.chiudi()
    assert c.apri() and banco["prove"] == [("Camera virtuale", "pyav")]      # provata una volta sola


def test_schiarisce_solo_al_buio():
    from holodesk_processo import schiarisci
    chiara, buia = np.full((720, 1280, 3), 110, np.uint8), np.full((720, 1280, 3), 20, np.uint8)
    assert schiarisci(chiara) is chiara
    assert 85 < schiarisci(buia).mean() < 105


def _giro(monkeypatch, cartella, analizza, quanti=6):
    """Il ciclo vero della webcam (GestoreHoloDesk._loop_webcam) con una webcam finta e un riconoscimento a scelta."""
    import holodesk_processo
    from jarvis import holodesk
    g = holodesk.GestoreHoloDesk(cartella)
    visti = []

    class Tracker:
        soglie = None

        def analizza(self, _frame, specchia=True, ora=None):
            visti.append(g.webcam_errore)
            if len(visti) >= quanti:
                g._stop_evt.set()
            return analizza(len(visti))
    monkeypatch.setattr(holodesk_processo, "TrackerMani", Tracker)
    # come dal vivo: Holo Desk acceso, il disegno sopra Windows riceve un pacchetto a ogni fotogramma (qui è finto)
    g.holodesk_attivo, g._usa_webcam_reale, g._overlay_proc = True, True, type("P", (), {"poll": lambda s: None})()
    monkeypatch.setattr(g, "_ferma_overlay_proc", lambda: None)
    monkeypatch.setattr(g, "_udp_sock", type("U", (), {"sendto": lambda s, *a: g.pacchetti.append(a)})())
    g.pacchetti = []
    g._stop_evt.clear()
    g._loop_webcam()
    return g, visti


VUOTO = {"mani": [], "swipe": "", "ms": 5.0, "modelli_pronti": True}


def test_il_giro_della_webcam_parte_senza_errori(banco, monkeypatch, tmp_path):
    banco["caps"] = {"Webcam vera": Cap(luce=20, contrasto=4)}
    g, visti = _giro(monkeypatch, tmp_path, lambda n: dict(VUOTO))
    assert set(visti) == {""} and g.webcam_errore == ""        # il 25/12 il primo fotogramma dava AttributeError
    assert len(g.pacchetti) == len(visti)
    assert banco["caps"]["Webcam vera"].chiusa                  # finito il giro, la webcam si spegne


def test_un_fotogramma_storto_non_lascia_il_messaggio(banco, monkeypatch, tmp_path):
    banco["caps"] = {"Webcam vera": Cap()}

    def analizza(n):
        if n == 2:
            raise RuntimeError("storto")
        return dict(VUOTO)
    g, visti = _giro(monkeypatch, tmp_path, analizza)
    assert "storto" in visti[2] and visti[3] == "" and g.webcam_errore == ""


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
