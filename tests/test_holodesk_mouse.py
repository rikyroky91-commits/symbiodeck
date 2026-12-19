"""Test per Mouse VR mani libere (pinch/drag/doppio clic/destro/scroll/pinch-zoom) e browser file sicuro."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))

import holodesk_processo as hdp  # noqa: E402
from jarvis.annulla import AZIONI_GLOBALI  # noqa: E402
from jarvis.holodesk import GestoreHoloDesk  # noqa: E402
from jarvis.holodesk_mouse import MouseManiVR  # noqa: E402


class _DriverFinto:
    def __init__(self):
        self.xy = (960, 540)
        self.eventi = []

    def schermo(self):
        return (1920, 1080)

    def cursore(self):
        return self.xy

    def sposta(self, x, y):
        self.xy = (x, y)
        self.eventi.append(("sposta", x, y))

    def sinistra_giu(self):
        self.eventi.append(("giu",))

    def sinistra_su(self):
        self.eventi.append(("su",))

    def clic_destro(self):
        self.eventi.append(("destro",))

    def rotella(self, d):
        self.eventi.append(("rotella", d))

    def zoom_ctrl(self, p):
        self.eventi.append(("zoom", p))

    def scala_finestra_attiva(self, f):
        self.eventi.append(("scala_win", round(f, 2)))
        return True


def _mano(x=0.5, y=0.5, pinch=False, medio=False, gesto="indice"):
    return {"cursore": [x, y], "pizzico": pinch, "pinch_medio": medio, "gesto": gesto}


def test_puntatore_click_doppio_e_drag():
    t = [10.0]
    drv = _DriverFinto()
    mv = MouseManiVR(driver=drv, orologio=lambda: t[0], margine=0.1)
    mv.imposta_attivo(True)

    # Il pizzico preme solo dopo PINCH_MIN_S a mano ferma (niente clic da un fotogramma)
    mv.aggiorna([_mano(0.5, 0.5)], ora=10.0)
    mv.aggiorna([_mano(0.5, 0.5, pinch=True, gesto="pinch")], ora=10.03)
    assert ("giu",) not in drv.eventi
    mv.aggiorna([_mano(0.5, 0.5, pinch=True, gesto="pinch")], ora=10.12)
    assert ("giu",) in drv.eventi
    # rilascio dopo 2 fotogrammi senza pizzico -> CLIC
    mv.aggiorna([_mano(0.5, 0.5, pinch=False)], ora=10.18)
    assert ("su",) not in drv.eventi
    mv.aggiorna([_mano(0.5, 0.5, pinch=False)], ora=10.21)
    assert ("su",) in drv.eventi and mv.stato()["azione"] == "CLIC"

    # Secondo pinch vicino -> DOPPIO CLIC
    mv.aggiorna([_mano(0.5, 0.5, pinch=True, gesto="pinch")], ora=10.28)
    mv.aggiorna([_mano(0.5, 0.5, pinch=True, gesto="pinch")], ora=10.37)
    assert mv.stato()["azione"] == "DOPPIO CLIC"

    # Drag: un fotogramma ballerino senza pizzico non lascia cadere il trascinamento
    mv.aggiorna([_mano(0.65, 0.55, pinch=True, gesto="pinch")], ora=10.50)
    assert mv.stato()["trascinando"] is True and mv.stato()["azione"] == "TRASCINA"
    mv.aggiorna([_mano(0.66, 0.55, pinch=False)], ora=10.53)
    assert mv.stato()["trascinando"] is True
    mv.aggiorna([_mano(0.67, 0.55, pinch=True, gesto="pinch")], ora=10.56)
    # Rilascio sicuro quando sparisce la mano
    mv.aggiorna([], ora=10.70)
    assert mv.stato()["trascinando"] is False


def test_pizzico_a_mano_in_movimento_non_clicca():
    drv = _DriverFinto()
    mv = MouseManiVR(driver=drv, orologio=lambda: 1.0)
    mv.imposta_attivo(True)
    for i in range(10):                      # la mano attraversa l'inquadratura pizzicando: nessun clic
        mv.aggiorna([_mano(0.30 + i * 0.03, 0.5, pinch=True, gesto="pinch")], ora=1.0 + i * 0.033)
    assert ("giu",) not in drv.eventi
    for i in range(5):                       # si ferma: ora il pizzico preme
        mv.aggiorna([_mano(0.57, 0.5, pinch=True, gesto="pinch")], ora=1.4 + i * 0.033)
    assert ("giu",) in drv.eventi


def test_zona_segue_la_mano_agli_angoli():
    drv = _DriverFinto()
    mv = MouseManiVR(driver=drv, orologio=lambda: 1.0)
    mv.imposta_attivo(True)
    mv.imposta_zona(0.47, 0.63, 0.42, 0.69)
    sw, sh = drv.schermo()
    # l'utente si è spostato: la mano sta più a destra della zona calibrata, eppure arriva in alto a sinistra
    assert mv._mappa(0.80, 0.30) == (sw - 1, 0)          # oltre i bordi: la zona si sposta con la mano
    assert mv._mappa(0.80 - 0.16, 0.30) == (0, 0)        # larga sempre 0,16: 0,16 più a sinistra = angolo sinistro
    assert mv._mappa(0.80 - 0.16, 0.30 + 0.27) == (0, sh - 1)


def test_clic_destro_e_scroll():
    drv = _DriverFinto()
    mv = MouseManiVR(driver=drv, orologio=lambda: 1.0)
    mv.imposta_attivo(True)

    mv.aggiorna([_mano(0.5, 0.5, medio=True, gesto="pinch_medio")], ora=1.0)
    mv.aggiorna([_mano(0.5, 0.5, medio=True, gesto="pinch_medio")], ora=1.25)
    assert ("destro",) in drv.eventi

    mv.aggiorna([_mano(0.5, 0.6, gesto="vittoria")], ora=1.40)
    mv.aggiorna([_mano(0.5, 0.4, gesto="vittoria")], ora=1.50)
    assert any(e[0] == "rotella" and e[1] > 0 for e in drv.eventi)


def test_pinch_in_out_zoom_e_finestra():
    drv = _DriverFinto()
    mv = MouseManiVR(driver=drv, orologio=lambda: 1.0)
    mv.imposta_attivo(True)

    # Pinch out (allarga) -> zoom +
    mv.aggiorna([_mano(0.4, 0.5, pinch=True), _mano(0.6, 0.5, pinch=True)], ora=1.0)
    mv.aggiorna([_mano(0.25, 0.5, pinch=True), _mano(0.75, 0.5, pinch=True)], ora=1.15)
    assert any(e[0] == "zoom" and e[1] > 0 for e in drv.eventi)
    assert mv.stato()["zoom_barra"] is not None

    # Pinch in (avvicina) -> zoom -
    mv.aggiorna([_mano(0.45, 0.5, pinch=True), _mano(0.55, 0.5, pinch=True)], ora=1.30)
    assert any(e[0] == "zoom" and e[1] < 0 for e in drv.eventi)

    # Modalità finestra -> scala finestra attiva
    drv.eventi.clear()
    mv.modalita_zoom = "finestra"
    mv.aggiorna([_mano(0.4, 0.5, pinch=True), _mano(0.6, 0.5, pinch=True)], ora=2.0)
    mv.aggiorna([_mano(0.2, 0.5, pinch=True), _mano(0.8, 0.5, pinch=True)], ora=2.2)
    assert any(e[0] == "scala_win" and e[1] > 1.0 for e in drv.eventi)


def test_pausa_mouse_fisico():
    drv = _DriverFinto()
    mv = MouseManiVR(driver=drv, orologio=lambda: 5.0)
    mv.imposta_attivo(True)
    mv.aggiorna([_mano(0.5, 0.5)], ora=5.0)
    # Simula spostamento improvviso del mouse fisico
    drv.xy = (100, 100)
    st = mv.aggiorna([_mano(0.52, 0.52)], ora=5.1)
    assert st["in_pausa_mouse_fisico"] is True


def test_pinch_medio_classificatore():
    lm = [[0.5, 0.8, 0.0]] + [[0.5 + (i - 10) * 0.01, 0.4, 0.0] for i in range(1, 21)]
    lm[9] = [0.5, 0.55, 0.0]
    lm[4] = [0.46, 0.32, 0.0]
    lm[8] = [0.30, 0.25, 0.0]   # indice lontano
    lm[12] = [0.47, 0.32, 0.0]  # medio unito al pollice
    lm[16] = [0.58, 0.15, 0.0]  # anulare e mignolo stesi (pollice+medio «a OK»)
    lm[20] = [0.62, 0.18, 0.0]
    r = hdp.classifica_gesto(lm)
    assert r["pizzico"] is False and r["pinch_medio"] is True and r["gesto"] == "pinch_medio"
    # solo indice alzato, pollice appoggiato sul medio piegato: è «indice», non un clic destro
    lm[16] = [0.56, 0.42, 0.0]
    lm[20] = [0.60, 0.42, 0.0]
    r = hdp.classifica_gesto(lm)
    assert r["pinch_medio"] is False, r
    lm[16] = [0.58, 0.15, 0.0]
    lm[20] = [0.62, 0.18, 0.0]
    r = hdp.classifica_gesto(lm)
    assert r["pizzico"] is False and r["pinch_medio"] is True and r["gesto"] == "pinch_medio"


def test_file_browser_sicuro_e_undo():
    AZIONI_GLOBALI.svuota()
    with tempfile.TemporaryDirectory() as d:
        hd = GestoreHoloDesk(Path(d), usa_webcam_reale=False)
        # Blocca cartelle di sistema fuori da Home
        r_blk = hd.elenca_file(r"C:\Windows\System32")
        assert not r_blk["ok"]
        # Spostamento dentro Home con undo
        tmp_root = Path.home() / ".symbiodeck-test-vr-tmp"
        sub = tmp_root / "sottocartella"
        file_p = tmp_root / "prova.txt"
        try:
            sub.mkdir(parents=True, exist_ok=True)
            file_p.write_text("ciao", encoding="utf-8")
            el = hd.elenca_file(str(tmp_root))
            assert el["ok"] and len(el["voci"]) == 2
            sp = hd.sposta_file(str(file_p), str(sub))
            assert sp["ok"] and (sub / "prova.txt").is_file() and not file_p.exists()
            ann = hd.esegui_azione({"azione": "annulla"})
            assert ann["ok"] and file_p.is_file() and not (sub / "prova.txt").exists()
        finally:
            import shutil
            shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    fns = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    for f in fns:
        f()
        print("OK", f.__name__)
    print(f"\nTUTTI OK ({len(fns)}/{len(fns)})")
