"""Holo Desk e Touch OS più precisi (2026-12-25): misure in proporzione, filtro a tempo, mira fine, calibrazione del
pizzico, pugno sulle finestre, clic a sosta.   python -m pytest tests/test_holodesk_precisione.py
"""
import json
import math
import sys
import types
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))
sys.path.insert(0, str(RADICE / "tests"))

import holodesk_processo as hp  # noqa: E402
from jarvis import holodesk_presa as pr  # noqa: E402
from jarvis.holodesk_mouse import MouseManiVR  # noqa: E402
from test_holodesk_mouse import _DriverFinto, _mano, _motore, _passi  # noqa: E402

# mano aperta, polso in (0, 0), dita in su; unità = polso -> base del medio
APERTA = [(0, 0), (-.36, .22), (-.62, .5), (-.8, .76), (-.95, .98), (-.3, .95), (-.36, 1.38), (-.39, 1.64), (-.41, 1.87),
          (0, 1), (0, 1.48), (0, 1.77), (0, 2.02), (.26, .94), (.31, 1.36), (.34, 1.63), (.36, 1.86), (.48, .82),
          (.58, 1.13), (.64, 1.34), (.69, 1.53)]


def _punti(mano=APERTA, scala=0.13, rot=0.0, aspetto=16 / 9, cx=0.5, cy=0.6):
    c, s = math.cos(rot), math.sin(rot)
    return [[cx + scala * (x * c - y * s) / aspetto, cy - scala * (x * s + y * c), 0.0] for x, y in mano]


def _pizzico(d):
    m = list(APERTA)
    m[4], m[8] = (-.6, 1.2), (-.6 + d, 1.2)
    m[6], m[7], m[3] = (-.45, 1.3), (-.55, 1.35), (-.75, .9)
    return m


def test_il_pizzico_non_dipende_da_come_giri_la_mano():
    """Prima le distanze di lato valevano 9/16: lo stesso pizzico cambiava misura ruotando il polso."""
    for d, vero in ((0.15, True), (0.40, False)):
        for rot in (0.0, 0.7, -0.7, 1.5):
            g = hp.classifica_gesto(_punti(_pizzico(d), rot=rot), aspetto=16 / 9)
            assert g["pizzico"] is vero and abs(g["dist_pizzico"] - d) < 0.02, (d, rot, g)
    g = hp.classifica_gesto(_punti(_pizzico(0.40)), aspetto=16 / 9, era_pizzico=True)
    assert g["pizzico"]                                       # isteresi: aperto davvero solo oltre la seconda soglia
    assert hp.classifica_gesto(_punti(_pizzico(0.33)), aspetto=16 / 9, soglie=(0.36, 0.5))["pizzico"]


def test_palmo_uguale_anche_inclinato():
    mondo = [[x * 0.09, -y * 0.09, 0.0] for x, y in APERTA]
    dritto = hp.misura_palmo([(p[0] * 16 / 9, p[1]) for p in _punti()], mondo)
    # mano inclinata in avanti di 50 gradi: sullo schermo si accorcia, nello spazio no
    k = math.cos(math.radians(50))
    piegata = [(x, y * k) for x, y in APERTA]
    mondo_p = [[x * 0.09, -y * k * 0.09, y * math.sin(math.radians(50)) * 0.09] for x, y in APERTA]
    inclinato = hp.misura_palmo([(p[0] * 16 / 9, p[1]) for p in _punti(piegata)], mondo_p)
    assert abs(dritto - 0.13) < 0.005 and abs(inclinato / dritto - 1) < 0.05, (dritto, inclinato)


def test_dita_verso_la_camera_non_sono_un_pizzico():
    lm, mondo = _punti(_pizzico(0.1)), [[x * 0.09, -y * 0.09, 0.0] for x, y in APERTA]
    mondo[4], mondo[8] = [-0.05, -0.1, 0.0], [-0.05, -0.1, -0.09]                    # un palmo di distanza in profondità
    assert not hp.classifica_gesto(lm, aspetto=16 / 9, mondo=mondo)["pizzico"]


def test_pugno_non_e_un_pizzico_e_v_col_pollice():
    pugno = list(APERTA)
    for base, falangi in ((5, (6, 7, 8)), (9, (10, 11, 12)), (13, (14, 15, 16)), (17, (18, 19, 20))):
        bx, by = APERTA[base]
        pugno[falangi[0]], pugno[falangi[1]], pugno[falangi[2]] = (bx, by + .3), (bx, by + .05), (bx, by - .15)
    pugno[3], pugno[4] = (-.45, .75), (-.25, .8)
    assert hp.classifica_gesto(_punti(pugno), aspetto=16 / 9)["gesto"] == "pugno"
    v = list(APERTA)
    for i in (14, 15, 16, 18, 19, 20):
        v[i] = pugno[i]
    assert hp.classifica_gesto(_punti(v), aspetto=16 / 9)["gesto"] == "vittoria"          # pollice di lato: prima «tre dita»


def test_filtro_fermo_e_veloce_a_ogni_frequenza():
    for fps in (15, 30, 60):
        f, q = hp._OneEuro(), []
        for i in range(int(2 * fps)):                                        # tremolio di un centesimo di palmo
            q.append(f.aggiorna([0.5 + 0.0007 * (-1) ** i, 0.5], i / fps, unita=0.13)[0])
        assert max(q[fps:]) - min(q[fps:]) < 0.0009, fps
        t0 = 2.0                                                             # poi un gesto da un palmo e mezzo in 0,2 s
        for i in range(int(0.35 * fps) + 1):
            x = f.aggiorna([0.5 + 0.2 * min(1, i / fps / 0.2), 0.5], t0 + i / fps, unita=0.13)[0]
        assert x > 0.5 + 0.2 * 0.93, (fps, x)


class _Rete:
    """Una rete finta: `uscite` per nome, in un ordine qualunque."""
    def __init__(self, uscite):
        self.uscite, self.giri = uscite, 0

    def setInput(self, b): pass
    def getUnconnectedOutLayersNames(self): return tuple(self.uscite)

    def forward(self, nomi):
        self.giri += 1
        return [self.uscite[n] for n in nomi]


def test_segue_la_mano_dai_suoi_punti_e_legge_le_uscite_per_nome():
    pytest.importorskip("cv2")
    import numpy as np
    reg, conf = np.zeros((1, 2016, 18), np.float32), np.full((1, 2016, 1), -10.0, np.float32)
    reg[0, 1000, 2:4] = 40.0
    conf[0, 1000, 0] = 8.0
    lm = np.array([[112 + 45 * x, 190 - 75 * y, 0.0] for x, y in APERTA], np.float32).reshape(1, 63)
    mondo = np.array([[x * .09, -y * .09, 0.0] for x, y in APERTA], np.float32).reshape(1, 63)
    palmi = _Rete({"Identity": reg, "Identity_1": conf})
    # i punti 3D prima di quelli sullo schermo: preso «il primo da 63» il puntatore finiva in un angolo
    mano = _Rete({"Identity_3": mondo, "Identity_2": np.array([[0.8]], np.float32), "Identity": lm,
                  "Identity_1": np.array([[0.99]], np.float32)})
    tr = hp.TrackerMani(massimo_mani=1)
    tr._palm_net, tr._hand_net, tr._ancore = palmi, mano, hp._genera_ancore()
    img = np.full((720, 1280, 3), 90, np.uint8)
    for i in range(9):
        ris = tr.analizza(img, ora=i / 30)
    assert len(ris["mani"]) == 1 and 0.05 < ris["mani"][0]["cursore"][0] < 0.95
    assert palmi.giri == 1 and mano.giri == 9        # il rilevatore solo per trovarla, poi bastano i suoi punti
    mano.uscite["Identity_1"] = np.array([[0.1]], np.float32)
    assert not tr.analizza(img, ora=1.0)["mani"] and not tr._seguite      # persa: si torna a cercare


def _corsa(mv, t, da, a, secondi, fps=30, **k):
    n = max(1, round(secondi * fps))
    for i in range(1, n + 1):
        mv.aggiorna([_mano(x=da + (a - da) * i / n, palmo=0.13, **k)], ora=t + i / fps)
    return t + n / fps


def test_piano_e_preciso_e_in_corsa_uno_a_uno():
    def strada(secondi, precisione):
        _, mv = _motore()
        mv.imposta_zona(0.2, 0.8, 0.2, 0.8)
        mv.precisione = precisione
        t = _passi(mv, 1.0, 12, x=0.5, palmo=0.13)
        x0 = mv._sx
        _corsa(mv, t, 0.5, 0.53, secondi)
        return mv._sx - x0
    lento, veloce, senza = strada(2.0, 0.6), strada(0.1, 0.6), strada(2.0, 0.0)
    assert lento < 0.5 * senza and veloce > 0.85 * senza, (lento, veloce, senza)


def test_dopo_i_movimenti_lenti_si_arriva_ancora_ai_bordi():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 8, x=0.5, palmo=0.1)
    for _ in range(4):                                       # tante correzioni lente a destra, poi si torna di corsa
        t = _corsa(mv, t, 0.5, 0.6, 2.0)
        t = _corsa(mv, t, 0.6, 0.5, 0.15)
    x0, x1, _, _ = mv.zona
    assert x0 > 0.0 and x1 < 1.0, mv.zona                    # la zona non è scivolata fuori dall'inquadratura
    _corsa(mv, t, 0.5, 0.95, 0.4)
    assert drv.di("sposta")[-1][1] >= 1900


def test_il_palmo_che_balla_non_muove_il_puntatore():
    """Vicino al bordo dello schermo, il 3% di variazione del palmo spostava il puntatore di 10-20 pixel."""
    _, mv = _motore()
    mv.imposta_zona(0.3, 0.7, 0.3, 0.7)
    t = _passi(mv, 1.0, 30, x=0.62, y=0.6, palmo=0.13)
    visti = []
    for i in range(40):
        mv.aggiorna([_mano(x=0.62, y=0.6, palmo=0.13 * (1 + 0.03 * (-1) ** (i // 3)))], ora=t + i / 30)
        visti.append(mv._sx)
    assert max(visti) - min(visti) <= 1.0, (min(visti), max(visti))


def test_chi_passa_dietro_non_ruba_il_puntatore():
    drv, mv = _motore()
    mv.aggiorna([_mano(x=0.4, slot=0, palmo=0.14), _mano(x=0.8, slot=1, palmo=0.05, pinch=True)], ora=1.0)
    assert mv._prim == 0 and len(mv.puntatori) == 1
    mv.ferma()
    mv.mano = "sinistra"
    due = [dict(_mano(x=0.4, slot=0, palmo=0.14), lato="sinistra"), dict(_mano(x=0.8, slot=1, palmo=0.14), lato="destra")]
    mv.aggiorna(due, ora=2.0)
    assert mv._prim == 0


class _PresaFinta:
    def __init__(self, si=True):
        self.si, self.log = si, []

    def prendi(self, x, y):
        self.log.append(("prendi", round(x), round(y)))
        return self.si

    def muovi(self, x, y):
        self.log.append(("muovi", round(x), round(y)))

    def lascia(self, x, y, sw, sh, aggancia=True):
        self.log.append(("lascia", aggancia))
        return pr.zona_aggancio(x, y, sw, sh) if aggancia else ""


def _con_presa(**k):
    drv, mv = _motore()
    drv.presa = _PresaFinta(**k)
    return drv, mv, drv.presa.log


def test_pugno_prende_sposta_e_aggancia():
    drv, mv, log = _con_presa()
    t = _passi(mv, 1.0, 12, x=0.5, gesto="mano_aperta", palmo=0.13)
    t = _passi(mv, t, 14, x=0.5, gesto="pugno", palmo=0.13)
    assert log and log[0][0] == "prendi" and abs(log[0][1] - 960) < 10 and mv.stato()["azione"] == "FINESTRA PRESA"
    assert not any(v[0] == "muovi" for v in log)                             # ferma: la finestra non si muove
    for i in range(14):
        mv.aggiorna([_mano(x=0.5 - 0.06 * (i + 1), gesto="pugno", palmo=0.13)], ora=t + i / 30)
    assert log[-1][0] == "muovi" and mv.stato()["aggancio"] == [0.0, 0.0, 0.5, 1.0]
    _passi(mv, t + 14 / 30, 4, x=0.03, gesto="mano_aperta", palmo=0.13)
    assert log[-1] == ("lascia", True) and mv.stato()["azione"] == "META SINISTRA" and mv.stato()["aggancio"] is None
    assert not drv.di("clic")


def test_pugno_breve_spento_o_sul_desktop_non_fa_niente():
    _, mv, log = _con_presa()
    t = _passi(mv, 1.0, 10, gesto="mano_aperta", palmo=0.13)
    t = _passi(mv, t, 6, gesto="pugno", palmo=0.13)
    _passi(mv, t, 5, gesto="mano_aperta", palmo=0.13)
    assert not log
    mv.pugno_finestre = False
    _passi(mv, t + 1, 20, gesto="pugno", palmo=0.13)
    assert not log
    _, mv, log = _con_presa(si=False)                                        # sotto c'è il desktop
    t = _passi(mv, 1.0, 30, gesto="pugno", palmo=0.13)
    assert log.count(log[0]) == 1 and mv.fase == "libero"                    # un solo tentativo, il puntatore riparte


def test_mano_persa_col_pugno_lascia_la_finestra_dov_e():
    _, mv, log = _con_presa()
    t = _passi(mv, 1.0, 20, gesto="pugno", palmo=0.13)
    t = _passi(mv, t, 6, x=0.35, gesto="pugno", palmo=0.13)
    for i in range(6):
        mv.aggiorna([], ora=t + i / 30)
    assert log[-1] == ("lascia", False)


def test_finestra_presa_non_esce_dallo_schermo():
    """Trovato girando la clip di Touch OS (2026-12-25): a braccio largo la finestra finiva a 2600 px su 1280."""
    drv, mv, log = _con_presa()
    t = _passi(mv, 1.0, 12, x=0.5, gesto="mano_aperta", palmo=0.13)
    t = _passi(mv, t, 14, x=0.5, gesto="pugno", palmo=0.13)
    for i in range(20):
        mv.aggiorna([_mano(x=0.5 + 0.022 * (i + 1), gesto="pugno", palmo=0.13)], ora=t + i / 30)
    t += 20 / 30
    x = [v[1] for v in log if v[0] == "muovi"]
    assert max(x) <= 1919 and mv.stato()["aggancio"] == [0.5, 0.0, 1.0, 1.0]
    assert abs(mv.stato()["puntatori"][0]["x"] - 1.0) < 0.01                 # l'anello va con la finestra
    for i in range(6):                                                       # tornando indietro si stacca subito dal bordo
        mv.aggiorna([_mano(x=0.94 - 0.02 * (i + 1), gesto="pugno", palmo=0.13)], ora=t + i / 30)
    assert log[-1][1] < 1919 - 150, log[-1]
    # mano uscita dall'inquadratura proprio sul bordo: vale l'aggancio che si vedeva
    t += 6 / 30
    for i in range(8):
        mv.aggiorna([_mano(x=0.82 + 0.02 * (i + 1), gesto="pugno", palmo=0.13)], ora=t + i / 30)
    assert mv.stato()["aggancio"]
    for i in range(8):
        mv.aggiorna([], ora=t + (8 + i) / 30)
    assert log[-1] == ("lascia", True)


def test_aprendo_la_mano_la_finestra_non_si_sposta():
    """Nell'ultimo fotogramma da pugno il punto salta: la finestra resta dov'era e l'aggancio vale."""
    _, mv, log = _con_presa()
    t = _passi(mv, 1.0, 12, x=0.5, gesto="mano_aperta", palmo=0.13)
    t = _passi(mv, t, 14, x=0.5, gesto="pugno", palmo=0.13)
    for i in range(20):
        mv.aggiorna([_mano(x=0.5 + 0.015 * (i + 1), gesto="pugno", palmo=0.13)], ora=t + i / 30)
    t = _passi(mv, t + 20 / 30, 12, x=0.8, gesto="pugno", palmo=0.13)
    assert mv.stato()["aggancio"] == [0.5, 0.0, 1.0, 1.0]
    dove = log[-1][1:]
    mv.aggiorna([_mano(x=0.72, gesto="pugno", palmo=0.13)], ora=t)           # la mano si sta aprendo
    _passi(mv, t + 1 / 30, 4, x=0.72, gesto="mano_aperta", palmo=0.13)
    assert log[-1] == ("lascia", True) and mv.stato()["azione"] == "META DESTRA"
    assert max(abs(a - b) for a, b in zip(log[-2][1:], dove)) < 6, (log[-2], dove)


def test_primo_gesto_della_pagina_non_si_perde():
    js = (RADICE / "web" / "holodesk.js").read_text(encoding="utf-8")
    assert "if (!lista.length) { ultimoEvento = 0; return; }" in js


def test_aggancio_ai_bordi():
    assert [pr.zona_aggancio(x, y, 1920, 1080) for x, y in ((3, 500), (1915, 500), (900, 2), (900, 500))] == \
        ["sinistra", "destra", "tutto", ""]
    assert pr.rettangolo_aggancio("destra", (0, 0, 1920, 1040)) == (960, 0, 960, 1040)
    assert pr.rettangolo_aggancio("", (0, 0, 1920, 1040)) is None


def test_clic_a_sosta():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 60)
    assert not drv.di("clic")                                                 # spento di serie
    mv.imposta_scelte({"sosta_s": 0.8})
    t = _passi(mv, t, 14)
    assert 0 < mv.stato()["puntatori"][0]["tenuta"] < 1
    t = _passi(mv, t, 40)
    assert len(drv.di("clic")) == 1                                           # uno solo finché non ti sposti
    t = _passi(mv, t, 40, x=0.7)
    assert len(drv.di("clic")) == 2


def test_scelte_con_i_limiti():
    _, mv = _motore()
    s = mv.imposta_scelte({"precisione": 9, "sosta_s": 0.1, "mano": "terza", "k_palmi": "x", "pugno_finestre": "si",
                           "soglie_pizzico": [0.5, 0.2]})
    assert s == {"precisione": 0.85, "sosta_s": 0.0, "k_palmi": MouseManiVR.K_PALMI, "pugno_finestre": True, "mano": "auto",
                 "mostra_mano": True, "modalita_zoom": "zoom", "soglie_pizzico": None}
    json.dumps(s)


def _gestore(tmp_path, t):
    from jarvis.holodesk import GestoreHoloDesk
    hd = GestoreHoloDesk(tmp_path, usa_webcam_reale=False, orologio=lambda: t[0])
    hd.driver_pagina.davanti = lambda: False
    hd.mouse_vr.driver = hd._driver_windows = _DriverFinto()                   # mai il mouse vero nei test
    return hd


def test_calibra_impara_il_pizzico(tmp_path):
    t = [0.0]
    hd = _gestore(tmp_path, t)
    hd.avvia_holodesk(demo=False)
    assert hd.avvia_calibrazione(3, pizzichi=True)["pizzichi"] == 5

    def giro(d, x=0.5):
        t[0] += 1 / 30
        hd._applica_mani({"mani": [{"slot": 0, "cursore": [x, 0.5 + (x - 0.5) / 2], "gesto": "neutro", "palmo_scala": 0.13,
                                    "dist_pizzico": d}]})
    for i in range(95):
        giro(0.9, 0.35 + 0.3 * (i % 30) / 30)
    assert hd.stato()["calibrazione"]["fase"] == "pizzichi"
    for n in range(5):                                                        # questa mano chiude solo fino a 0,30
        for d in [0.9] * 8 + [0.6, 0.4, 0.30 + 0.01 * n, 0.32, 0.5, 0.8]:
            giro(d)
        assert hd.stato()["calibrazione"]["pizzichi"] == (n + 1 if n < 4 else 0)
    ult = hd.stato()["calibrazione"]["ultima"]
    su, giu = hd.mouse_vr.soglie_pizzico
    assert ult["ok"] and ult["pizzico"] and 0.36 < su <= 0.42 and giu >= su + 0.1, (ult, su, giu)
    assert _gestore(tmp_path, t).mouse_vr.soglie_pizzico == (su, giu)          # salvate
    hd.azzera_calibrazione()
    assert hd.mouse_vr.soglie_pizzico is None and _gestore(tmp_path, t).mouse_vr.soglie_pizzico is None
    hd.ferma_holodesk()


def test_scelte_salvate_e_flusso_corto(tmp_path):
    t = [0.0]
    hd = _gestore(tmp_path, t)
    r = hd.esegui_azione({"azione": "mani", "scelte": {"precisione": 0.3, "mano": "destra"}})
    assert r["ok"] and _gestore(tmp_path, t).mouse_vr.scelte()["mano"] == "destra"
    assert not hd.esegui_azione({"azione": "mani", "scelte": None}).get("errore")
    visto = hd.attendi_mani(-1, 0.0)
    hd._applica_mani({"mani": []})
    assert hd.attendi_mani(visto, 0.0) == visto + 1
    corto = json.dumps(hd.stato_mani())
    assert '"parziale": true' in corto and len(corto) < 0.5 * len(json.dumps(hd.stato()))


def test_menu_con_tastiera_e_jarvis(tmp_path):
    from jarvis import holodesk_menu as mn
    assert [v["id"] for v in mn.VOCI][-2:] == ["tastiera", "jarvis"] and len(mn.COLORI) >= len(mn.VOCI)
    _, pts = mn.posizioni(960, 540, 1920, 1080)
    dist = min(math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1:])
    assert dist >= 2 * mn.RAGGIO_VOCE                                          # le voci non si toccano
    detti = []
    t = [0.0]
    hd = _gestore(tmp_path, t)
    hd._cb_comando = lambda testo: detti.append(testo)
    assert hd._menu_pagina("jarvis")
    for _ in range(50):
        if detti:
            break
        import time
        time.sleep(0.01)
    assert detti == [""]


def test_mano_di_vetro():
    """La mano di Touch OS: byte premoltiplicati validi per Windows, presa nel punto giusto, luce che cresce."""
    pytest.importorskip("cv2")
    from jarvis import mano_vetro
    punti = [(q[0] * 1.7778, q[1]) for q in _punti(APERTA)]
    img, (ax, ay) = mano_vetro.disegna(punti, 100)
    assert img.dtype.name == "uint8" and img.shape[2] == 4 and img[..., 3].max() > 150
    assert (img[..., :3] <= img[..., 3:4]).all()                             # se no Windows la mostra bruciata
    assert 0 < ax < img.shape[1] and 0 < ay < img.shape[0]
    grande, (gx, _gy) = mano_vetro.disegna(punti, 200)                       # schermo al 200%
    assert abs(grande.shape[1] / img.shape[1] - 2) < 0.1 and abs(gx / ax - 2) < 0.1
    s = mano_vetro.palmo(punti)
    medio = [(p[0] * 100 / s, p[1] * 100 / s) for p in punti]
    bianco = [int(mano_vetro.disegna(punti, 100, k, k == 1)[0][int(ay + medio[8][1] - (medio[4][1] + medio[8][1]) / 2),
                                                               int(ax + medio[8][0] - (medio[4][0] + medio[8][0]) / 2), 3])
              for k in (0, .5, 1)]
    assert bianco[0] < bianco[1] < bianco[2], bianco


def test_puntatori_dicono_di_quale_mano_sono():
    _, mv = _motore()
    _passi(mv, 1.0, 12)
    assert mv.stato()["puntatori"][0]["slot"] == mv._prim


def test_anello_e_inseguitore():
    pytest.importorskip("PIL")
    import holodesk_overlay as ov
    aperto, chiuso = ov.disegna_anello(96, 0.0, 0.0, False), ov.disegna_anello(96, 1.0, 0.5, True)
    assert aperto.size == (96, 96) and aperto.tobytes() != chiuso.tobytes()
    lente, svelte = ov.Inseguitore(), ov.Inseguitore()
    for o, hz in ((lente, 60), (svelte, 144)):
        o.passo(0.2, 0.2, 0.0)
        for _ in range(hz // 12):
            x, _y = o.passo(0.3, 0.2, 1 / hz)
        assert 0.29 < x <= 0.3
    assert abs(lente.x - svelte.x) < 0.002                                     # stesso passo a ogni frequenza
    assert lente.passo(0.95, 0.9, 0.001) == (0.95, 0.9)                        # salto grande: subito lì


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
