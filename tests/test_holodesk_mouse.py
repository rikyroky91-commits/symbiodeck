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
    """Schermo 1920x1080 finto: registra tocchi, mouse e tastiera."""

    def __init__(self, tocco=True, classe="Chrome_WidgetWin_1", pagina=True):
        self.xy = (960, 540)
        self.eventi = []
        self.tocco_pronto = tocco
        self.classe = classe
        self.davanti = pagina

    def schermo(self):
        return (1920, 1080)

    def cursore(self):
        return self.xy

    def sposta(self, x, y):
        self.xy = (x, y)
        self.eventi.append(("sposta", x, y))

    def tocco(self, contatti):
        for c in contatti:
            self.eventi.append(("tocco",) + tuple(c))
        return True

    def sinistra_giu(self):
        self.eventi.append(("giu",))

    def sinistra_su(self):
        self.eventi.append(("su",))

    def clic(self, x, y):
        self.xy = (x, y)
        self.eventi.append(("clic", x, y))

    def doppio_clic(self, x, y):
        self.xy = (x, y)
        self.eventi.append(("doppio", x, y))

    def clic_destro(self):
        self.eventi.append(("destro",))

    def rotella(self, d):
        self.eventi.append(("rotella", d))

    def zoom_ctrl(self, p):
        self.eventi.append(("zoom", p))

    def scala_finestra_attiva(self, f):
        self.eventi.append(("scala_win", round(f, 2)))
        return True

    def esegui_menu(self, voce):
        self.eventi.append(("menu", voce))
        return True

    def classe_finestra(self, x, y):
        return self.classe

    def pagina_davanti(self):
        return self.davanti

    def di(self, tipo):
        return [e for e in self.eventi if e[0] == tipo]

    def tocchi(self, fase=None):
        return [e for e in self.eventi if e[0] == "tocco" and (fase is None or e[4] == fase)]


def _mano(x=0.5, y=0.5, pinch=False, medio=False, gesto="indice", slot=0, tenuta=0, palmo=None):
    m = {"slot": slot, "cursore": [x, y], "pizzico": pinch, "pinch_medio": medio,
         "gesto": "pinch" if pinch else gesto, "tenuta_ms": tenuta}
    if palmo:
        m["palmo_scala"] = palmo
    return m


def _motore(**kw):
    drv = _DriverFinto(**kw)
    mv = MouseManiVR(driver=drv, orologio=lambda: 0.0, margine=0.1)
    mv.imposta_attivo(True)
    return drv, mv


def _passi(mv, t0, n, **mano):
    """n fotogrammi a 30 fps con la stessa mano; restituisce il tempo dopo l'ultimo."""
    for k in range(n):
        mv.aggiorna([_mano(**mano)], ora=t0 + k / 30)
    return t0 + n / 30


def test_clic_preciso_nel_punto_di_prima_del_pizzico():
    """Chiudendo le dita la mano scende un po': il clic va dove si puntava PRIMA, e parte quando si riapre."""
    drv, mv = _motore()
    t = _passi(mv, 1.0, 10, x=0.5, y=0.5)
    t = _passi(mv, t, 6, x=0.51, y=0.51, pinch=True)      # la mano si sposta di 0,1 palmi mentre si chiude
    assert not drv.di("clic") and not drv.tocchi()       # niente finché non si capisce cosa vuoi
    assert mv.stato()["puntatori"][0]["contatto"]
    t = _passi(mv, t, 3, x=0.51, y=0.51)
    clic = drv.di("clic")
    assert len(clic) == 1 and abs(clic[0][1] - 960) <= 6 and abs(clic[0][2] - 540) <= 6, drv.eventi
    assert mv.stato()["azione"] == "CLIC" and not drv.tocchi()


def test_pizzico_lungo_ma_fermo_resta_un_clic():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 5)
    t = _passi(mv, t, 24, pinch=True)                      # 0,8 s: prima Windows lo leggeva quasi come «tieni premuto»
    t = _passi(mv, t, 3)
    assert len(drv.di("clic")) == 1 and not drv.di("destro")


def test_tenere_fermo_un_secondo_e_tasto_destro():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 5)
    t = _passi(mv, t, 36, pinch=True)
    assert drv.di("destro") and mv.stato()["azione"] == "CLIC DESTRO"
    t = _passi(mv, t, 3)
    assert not drv.di("clic")


def test_un_fotogramma_di_pizzico_non_tocca():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 5)
    mv.aggiorna([_mano(pinch=True)], ora=t)
    _passi(mv, t + 0.04, 4)
    assert not drv.tocchi() and not drv.di("clic"), drv.eventi


def test_trascina_solo_oltre_mezzo_palmo():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 10, palmo=0.1)
    t = _passi(mv, t, 3, pinch=True, palmo=0.1)
    t = _passi(mv, t, 8, x=0.53, y=0.5, pinch=True, palmo=0.1)     # 0,3 palmi: ancora un clic
    assert not drv.tocchi() and not mv.stato()["trascinando"]
    t = _passi(mv, t, 12, x=0.62, y=0.5, pinch=True, palmo=0.1)    # 1,2 palmi: trascina col dito vero
    assert mv.stato()["trascinando"] and drv.tocchi("giu") and drv.tocchi("muovi")[-1][2] > drv.tocchi("giu")[0][2]
    t = _passi(mv, t, 3, x=0.62, y=0.5, palmo=0.1)
    assert drv.tocchi("su") and mv.stato()["azione"] == "RILASCIO" and not drv.di("clic")


def test_trascinare_su_esplora_file_usa_il_mouse():
    drv, mv = _motore(classe="CabinetWClass")
    t = _passi(mv, 1.0, 10)
    t = _passi(mv, t, 3, pinch=True)
    t = _passi(mv, t, 10, x=0.65, pinch=True)
    assert drv.di("giu") and not drv.tocchi()                       # sposta il file, non scorre
    t = _passi(mv, t, 3, x=0.65)
    assert drv.di("su")


class _Sotto:
    """Quello che la mira legge sotto il pizzico, quando glielo si chiede."""
    def __init__(self, tipo="Edit", zona="elenco"):
        self.b, self.chieste, self.pronta = {"rect": None, "nome": "", "tipo": tipo, "zona": zona}, [], False

    def richiedi(self, x, y):
        self.chieste.append((x, y))
        self.pronta = True

    def ultimo(self, x=None, y=None, eta_max=0.6, dist_max=60.0):
        return dict(self.b) if self.pronta else None


def _tira(mv, x=0.5, y=0.5, fermo=3, passi=12, x0=0.5, y0=0.7):
    """Punta in (x0, y0), pizzica, resta fermo `fermo` fotogrammi e porta la mano in (x, y), poi lascia."""
    t = _passi(mv, 1.0, 10, x=x0, y=y0, palmo=0.1)
    t = _passi(mv, t, fermo, x=x0, y=y0, pinch=True, palmo=0.1)
    for k in range(1, passi + 1):
        q = k / passi
        t = _passi(mv, t, 1, x=x0 + (x - x0) * q, y=y0 + (y - y0) * q, pinch=True, palmo=0.1)
    vista = mv.stato()["azione"]
    _passi(mv, t, 3, x=x, y=y, palmo=0.1)
    return vista


def test_in_esplora_file_alzare_la_mano_scorre_giu():
    """2026-12-25, «come faccio a scorrere giu con le mani?»: in Esplora file il gesto spostava i file."""
    for sotto in (None, _Sotto("Edit"), _Sotto("ListItem"), _Sotto("TreeItem")):
        drv, mv = _motore(classe="CabinetWClass")
        mv.bersagli = sotto
        assert _tira(mv, y=0.4) == "SCORRI"
        giri = [e[1] for e in drv.di("rotella")]
        assert giri and sum(giri) < -120 and all(g < 0 for g in giri), giri      # mano su = si scende
        assert {abs(g) for g in giri} == {20}, "con scatti di taglie diverse Esplora file perde strada"
        assert not drv.di("giu") and not drv.tocchi() and not drv.di("clic")     # nessun file preso
    drv, mv = _motore(classe="CabinetWClass")
    _tira(mv, y=0.9, y0=0.5)
    assert sum(e[1] for e in drv.di("rotella")) > 120                            # mano giù = si risale


def test_in_esplora_file_di_lato_o_dopo_una_sosta_si_sposta_il_file():
    drv, mv = _motore(classe="CabinetWClass")
    _tira(mv, x=0.7, y=0.7)
    assert drv.di("giu") and drv.di("su") and not drv.di("rotella")
    drv, mv = _motore(classe="CabinetWClass")
    _tira(mv, y=0.4, fermo=24)                       # fermo 0,8 s («PRESO»), poi in alto
    assert drv.di("giu") and drv.di("su") and not drv.di("rotella") and not drv.di("destro")


def test_la_sosta_vale_anche_se_chiudendo_le_dita_la_mano_si_e_spostata():
    drv, mv = _motore(classe="CabinetWClass")
    t = _passi(mv, 1.0, 10, y=0.7, palmo=0.1)
    t = _passi(mv, t, 2, y=0.7, pinch=True, palmo=0.1)
    t = _passi(mv, t, 22, y=0.74, pinch=True, palmo=0.1)          # 0,4 palmi per il pizzico, poi fermo 0,7 s
    assert mv.stato()["azione"] == "PRESO"
    for k in range(12):                                            # parte piano, a cavallo del secondo
        t = _passi(mv, t, 1, y=0.74 - 0.02 * k, pinch=True, palmo=0.1)
    assert not drv.di("destro"), "chi sta partendo non vuole il tasto destro"
    assert drv.di("giu") and not drv.di("rotella")


def test_titolo_schede_e_barre_si_trascinano_anche_con_maverick_spento():
    for tipo, zona in (("", "titolo"), ("TabItem", "elenco"), ("ScrollBar", "barra"), ("Button", "")):
        drv, mv = _motore(classe="CabinetWClass")
        mv.bersagli = sotto = _Sotto(tipo, zona)
        assert not mv.assistito
        _tira(mv, y=0.4)
        assert len(sotto.chieste) == 1, "si legge una volta, al pizzico"
        assert drv.di("giu") and not drv.di("rotella"), (tipo, zona)
    drv, mv = _motore(classe="Progman")              # desktop: le icone si spostano sempre
    _tira(mv, y=0.4)
    assert drv.di("giu") and not drv.di("rotella")


def test_su_una_pagina_scorre_il_dito_vero():
    drv, mv = _motore(classe="Chrome_WidgetWin_1")
    mv.bersagli = sotto = _Sotto()
    assert _tira(mv, y=0.4) == "SCORRI"
    assert drv.tocchi("giu") and drv.tocchi("muovi")[-1][3] < drv.tocchi("giu")[0][3] and not drv.di("rotella")
    assert not sotto.chieste, "fuori da Esplora file con Maverick spento non si interroga la finestra"


def test_doppio_clic_nello_stesso_punto():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 10)
    t = _passi(mv, t, 3, pinch=True)
    t = _passi(mv, t, 3)
    primo = drv.di("clic")[0]
    t = _passi(mv, t, 2, x=0.508)                                   # secondo pizzico spostato di 20 px
    t = _passi(mv, t, 3, x=0.508, pinch=True)
    t = _passi(mv, t, 3, x=0.508)
    doppi = drv.di("doppio")
    assert doppi and doppi[0][1:] == primo[1:], drv.eventi
    assert len(drv.di("clic")) == 1 and mv.stato()["azione"] == "DOPPIO CLIC"


def test_rilascio_sicuro_mano_persa():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 10)
    t = _passi(mv, t, 3, pinch=True)
    t = _passi(mv, t, 10, x=0.65, pinch=True)
    assert drv.tocchi("giu")
    mv.aggiorna([], ora=t)
    assert not drv.tocchi("su")                       # un buco del tracker non solleva il dito
    for k in range(4):
        mv.aggiorna([], ora=t + (k + 1) / 30)
    assert drv.tocchi("su") and mv.stato()["fase"] != "giu"


def test_due_mani_due_dita():
    """Modalità «dita»: la mano che punta (la destra) pizzica, poi l'altra: due dita vere, pinch-out = si allontanano."""
    drv, mv = _motore()
    mv.modalita_zoom = "dita"
    t = 1.0
    for k in range(10):
        mv.aggiorna([_mano(0.75, 0.5, slot=0), _mano(0.45, 0.5, slot=1, gesto="mano_aperta")], ora=t)
        t += 1 / 30
    for k in range(3):
        mv.aggiorna([_mano(0.75, 0.5, pinch=True, slot=0), _mano(0.45, 0.5, slot=1)], ora=t)
        t += 1 / 30
    assert not drv.tocchi("giu")                      # un pizzico da solo non tocca ancora niente
    for k in range(2):
        mv.aggiorna([_mano(0.75, 0.5, pinch=True, slot=0), _mano(0.45, 0.5, pinch=True, slot=1)], ora=t)
        t += 1 / 30
    giu = drv.tocchi("giu")
    assert {g[1] for g in giu} == {0, 1}, drv.eventi
    for k in range(8):                                # le mani si allontanano
        d = 0.02 * (k + 1)
        mv.aggiorna([_mano(0.75 + d, 0.5, pinch=True, slot=0), _mano(0.45 - d, 0.5, pinch=True, slot=1)], ora=t)
        t += 1 / 30
    ultimi = [e for e in drv.tocchi("muovi")][-2:]
    dist = abs(ultimi[0][2] - ultimi[1][2])
    assert dist > MouseManiVR.DISTANZA_DUE_DITA * 1.3, ultimi
    assert all(MouseManiVR.BORDO <= e[2] <= 1915 for e in ultimi)
    for k in range(3):
        mv.aggiorna([_mano(0.3, 0.5, slot=0), _mano(0.9, 0.5, slot=1)], ora=t)
        t += 1 / 30
    assert {e[1] for e in drv.tocchi("su")} == {0, 1} and mv.stato()["fase"] in ("aspetta", "libero")


def test_due_mani_di_serie_ctrl_rotella():
    drv, mv = _motore()
    t = 1.0
    for k in range(10):
        mv.aggiorna([_mano(0.45, 0.5, slot=0), _mano(0.75, 0.5, slot=1)], ora=t)
        t += 1 / 30
    for k in range(10):
        d = 0.015 * k
        mv.aggiorna([_mano(0.45 - d, 0.5, pinch=True, slot=0), _mano(0.75 + d, 0.5, pinch=True, slot=1)], ora=t)
        t += 1 / 30
    zoom = [e for e in drv.eventi if e[0] == "zoom"]
    assert zoom and all(e[1] > 0 for e in zoom) and not drv.tocchi("giu"), drv.eventi


def test_pinch_finestra():
    drv, mv = _motore()
    mv.modalita_zoom = "finestra"
    t = 1.0
    for k in range(12):
        d = 0.02 * k
        mv.aggiorna([_mano(0.45 - d, 0.5, pinch=True, slot=0), _mano(0.75 + d, 0.5, pinch=True, slot=1)], ora=t)
        t += 0.1
    assert any(e[0] == "scala_win" and e[1] > 1 for e in drv.eventi)


def test_clic_destro():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 3)
    t = _passi(mv, t, 8, medio=True, gesto="pinch_medio")
    assert ("destro",) in drv.eventi



def test_pausa_mouse_fisico():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 3)
    drv.xy = (100, 100)                               # l'utente prende il mouse
    t = _passi(mv, t, 3, x=0.6)
    assert mv.stato()["in_pausa_mouse_fisico"] and drv.xy == (100, 100)


def test_maverick_al_lavoro_ferma_le_mani():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 5)
    t = _passi(mv, t, 3, pinch=True)
    t = _passi(mv, t, 10, x=0.65, pinch=True)
    assert drv.tocchi("giu")
    mv.pausa_pilota = True
    n = len(drv.eventi)
    t = _passi(mv, t, 5, x=0.7, pinch=True)
    assert drv.tocchi("su")                            # il dito si solleva subito
    assert not [e for e in drv.eventi[n:] if e[0] == "sposta"]     # e il cursore resta a Maverick
    assert mv.stato()["azione"] == "MAVERICK AL LAVORO"


def test_modo_pagina_solo_con_holodesk_davanti():
    drv = _DriverFinto(pagina=False)
    mv = MouseManiVR(driver=drv, orologio=lambda: 0.0)
    mv.pagina = True
    _passi(mv, 1.0, 5, pinch=True)
    assert not drv.eventi                              # pagina dietro: le mani non toccano niente
    drv.davanti = True
    _passi(mv, 2.0, 8)
    assert any(e[0] == "sposta" for e in drv.eventi) and mv.stato()["modo"] == "pagina"


def test_mira_assistita_va_al_centro_del_pulsante():
    from jarvis.holodesk_bersagli import punto_di_tocco

    class _Bersagli:
        def richiedi(self, x, y):
            pass

        def ultimo(self, x=None, y=None, **kw):
            return {"q": (960, 540), "t": 0, "rect": (975, 520, 1005, 550), "nome": "Chiudi", "tipo": "Button"}

    drv, mv = _motore()
    mv.assistito, mv.bersagli = True, _Bersagli()
    t = _passi(mv, 1.0, 10)
    t = _passi(mv, t, 3, pinch=True)
    t = _passi(mv, t, 3)
    assert drv.di("clic")[0][1:] == (990, 535), drv.eventi
    assert mv.stato()["bersaglio"]["nome"] == "Chiudi"
    # bersaglio lontano: il punto non si sposta; bersaglio grande: si resta dove si punta
    assert punto_di_tocco(100, 100, {"rect": (500, 500, 520, 520)}, 30) == (100, 100)
    assert punto_di_tocco(300, 210, {"rect": (100, 200, 900, 230)}, 30) == (300, 215)


def test_zona_grande_quanto_la_mano():
    """Mano vicina alla camera (palmo grande) = zona grande: la stessa precisione a qualunque distanza."""
    drv, mv = _motore()
    _passi(mv, 1.0, 40, palmo=0.13)
    w_vicino = mv.zona[1] - mv.zona[0]
    drv2, mv2 = _motore()
    _passi(mv2, 1.0, 40, palmo=0.06)
    w_lontano = mv2.zona[1] - mv2.zona[0]
    assert 0.25 < w_vicino < 0.33 and 0.11 < w_lontano < 0.16, (w_vicino, w_lontano)
    assert abs((mv.zona[3] - mv.zona[2]) - w_vicino) < 0.01      # schermo e camera 16:9: stessa misura


def test_zona_segue_la_mano_agli_angoli():
    drv, mv = _motore()
    mv.imposta_zona(0.47, 0.63, 0.42, 0.69)
    sw, sh = drv.schermo()
    assert mv._mappa(0.80, 0.30) == (sw - 1, 0)          # oltre i bordi: la zona si sposta con la mano
    assert mv._mappa(0.80 - 0.16, 0.30) == (0, 0)
    assert mv._mappa(0.80 - 0.16, 0.30 + 0.27) == (0, sh - 1)


def test_tracker_tiene_lo_slot_delle_mani():
    """Il rilevatore dà le mani in ordine di punteggio: lo slot deve seguire la mano, non l'ordine."""
    tr = hdp.TrackerMani.__new__(hdp.TrackerMani)

    def mano(x):
        pts = [[x, 0.6, 0.0]] * 21
        return {"punti": [list(p) for p in pts]}

    assert tr._assegna_slot([mano(0.3), mano(0.7)], 1.0) == [0, 1]
    assert tr._assegna_slot([mano(0.71), mano(0.31)], 1.03) == [1, 0]     # ordine scambiato
    assert tr._assegna_slot([mano(0.72)], 1.06) == [1]                     # resta solo la destra
    assert tr._assegna_slot([mano(0.33), mano(0.72)], 1.09) == [0, 1]


def _v_ferma(mv, t, n=18, x=0.5, y=0.5):
    for k in range(n):
        mv.aggiorna([_mano(x, y + (0.002 if k % 2 else 0.0), gesto="vittoria")], ora=t)
        t += 1 / 30
    return t


def test_menu_con_la_v_e_scelta_col_pizzico():
    from jarvis.holodesk_menu import VOCI
    drv, mv = _motore()
    t = _passi(mv, 1.0, 15)
    xy = drv.xy
    t = _v_ferma(mv, t, 8, x=0.53)                           # la V sposta le nocche: il puntatore non le segue
    assert drv.xy == xy and mv.stato()["menu"] is None
    t = _v_ferma(mv, t, 10, x=0.53)
    st = mv.stato()
    assert st["menu"] and len(st["menu"]["voci"]) == len(VOCI) and st["azione"] == "MENU"
    assert drv.xy == xy and not drv.di("clic") and not drv.tocchi() and not drv.di("rotella")
    # la mano torna a puntare e va su «Esplora file»
    v = st["menu"]["voci"][3]
    tx = 0.5 + (v["x"] - st["menu"]["x"]) * (mv.zona[1] - mv.zona[0])
    ty = 0.5 + (v["y"] - st["menu"]["y"]) * (mv.zona[3] - mv.zona[2])
    for k in range(40):
        f = min(1.0, k / 15)
        mv.aggiorna([_mano(0.5 + (tx - 0.5) * f, 0.5 + (ty - 0.5) * f)], ora=t)
        t += 1 / 30
    assert mv.stato()["menu"]["sel"] == 3, mv.stato()["menu"]
    t = _passi(mv, t, 3, x=tx, y=ty, pinch=True)
    t = _passi(mv, t, 3, x=tx, y=ty)
    assert ("menu", "esplora") in drv.eventi and mv.stato()["menu"] is None
    assert not drv.di("clic") and not drv.tocchi() and not drv.di("destro")


def test_v_che_oscilla_apre_il_menu_e_non_scorre():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 5)
    for k in range(18):
        mv.aggiorna([_mano(0.5, 0.55 - (k % 6) * 0.012, gesto="vittoria")], ora=t)
        t += 1 / 30
    assert not drv.di("rotella") and mv.stato()["menu"]


def test_menu_pizzico_fuori_chiude_senza_aprire_niente():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 5)
    t = _v_ferma(mv, t)
    assert mv.stato()["menu"]
    t = _passi(mv, t, 5)                                     # al centro del menu: nessuna voce
    t = _passi(mv, t, 3, pinch=True)
    t = _passi(mv, t, 3)
    assert mv.stato()["menu"] is None and not drv.di("menu") and not drv.di("clic")


def test_menu_si_chiude_da_solo_e_la_stessa_v_non_lo_riapre():
    drv, mv = _motore()
    t = _passi(mv, 1.0, 5)
    t = _v_ferma(mv, t)
    assert mv.stato()["menu"]
    t = _passi(mv, t + 9.0, 3)                               # 8 s senza scegliere
    assert mv.stato()["menu"] is None and not drv.di("menu")
    t = _v_ferma(mv, t)
    assert mv.stato()["menu"]
    mv.aggiorna([], ora=t)                                   # mano fuori dall'inquadratura
    assert mv.stato()["menu"] is None
    t = _v_ferma(mv, t, 30)                                  # V nuova: si riapre
    assert mv.stato()["menu"]
    t = _passi(mv, t, 3, pinch=True)
    t = _passi(mv, t, 3)
    t = _v_ferma(mv, t, 5)
    assert mv.stato()["menu"] is None


def test_puntare_e_pizzicare_non_apre_il_menu():
    drv, mv = _motore()
    t = 1.0
    for k in range(6):
        t = _passi(mv, t, 10, x=0.4 + k * 0.03)
        t = _passi(mv, t, 3, x=0.4 + k * 0.03, pinch=True)
    t = _passi(mv, t, 3)
    assert mv.stato()["menu"] is None and not drv.di("menu") and drv.di("clic")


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


def test_modo_pagina_dentro_l_app_resta_nell_area_della_pagina():
    """Holo Desk dentro l'app Symbiodeck (iframe spostato): il puntatore resta nell'area che la pagina comunica."""
    drv, mv = _motore()
    mv.imposta_attivo(False)
    mv.pagina = True
    mv.area_pagina, mv.area_t = (300.0, 100.0, 1600.0, 900.0), 1.0
    mv._orologio = lambda: 1.5
    t = 1.0
    for x in (0.0, 0.5, 1.0):
        t = _passi(mv, t, 20, x=x, y=0.0)
        assert 300 <= drv.xy[0] <= 1899 and drv.xy[1] >= 100, drv.xy
    # pagina nascosta (altra scheda dell'app): mani ferme
    mv.area_pagina = (300.0, 100.0, 0.0, 0.0)
    xy = drv.xy
    t = _passi(mv, t, 10, x=0.2, y=0.5)
    assert drv.xy == xy and mv.stato()["modo"] == "pagina"


def test_menu_a_v_in_pagina_apre_holo_start():
    drv, mv = _motore()
    mv.imposta_attivo(False)
    mv.pagina = True
    scelte = []
    mv.menu_pagina = lambda voce: scelte.append(voce) or True
    t = _passi(mv, 1.0, 10)
    t = _v_ferma(mv, t)
    st = mv.stato()
    v = st["menu"]["voci"][1]                                 # Start
    tx = 0.5 + (v["x"] - st["menu"]["x"]) * (mv.zona[1] - mv.zona[0])
    ty = 0.5 + (v["y"] - st["menu"]["y"]) * (mv.zona[3] - mv.zona[2])
    for k in range(40):
        f = min(1.0, k / 15)
        mv.aggiorna([_mano(0.5 + (tx - 0.5) * f, 0.5 + (ty - 0.5) * f)], ora=t)
        t += 1 / 30
    t = _passi(mv, t, 3, x=tx, y=ty, pinch=True)
    t = _passi(mv, t, 3, x=tx, y=ty)
    assert scelte == ["start"] and not drv.di("menu")


def test_due_mani_in_pagina_sono_due_dita_vere():
    """Sulla pagina lo zoom lo fa la pagina: due tocchi veri, mai Ctrl+rotella (ingrandirebbe tutta la pagina)."""
    drv, mv = _motore()
    mv.imposta_attivo(False)
    mv.pagina = True
    t = _passi(mv, 1.0, 5)
    for k in range(10):
        d = 0.01 * k
        mv.aggiorna([_mano(0.45 - d, 0.5, pinch=True, slot=0), _mano(0.6 + d, 0.5, pinch=True, slot=1)], ora=t)
        t += 1 / 30
    assert not drv.di("zoom") and len({c[1] for c in drv.tocchi()}) == 2


def test_holo_start_dal_menu_e_area_della_pagina():
    from jarvis.holodesk import GestoreHoloDesk
    with tempfile.TemporaryDirectory() as d:
        hd = GestoreHoloDesk(Path(d), usa_webcam_reale=False)
        assert hd._menu_pagina("start") and hd.stato()["vista"] == "app"
        assert hd._menu_pagina("finestre") and hd.stato()["vista"] == "finestre"
        assert hd._menu_pagina("impostazioni") and hd.stato()["vista"] == "rapide"
        hd._menu_pagina("esplora")
        st = hd.stato()
        assert st["vista"] == "" and st["pannelli"]["file"]["aperto"]
        aperti = {k for k, p in st["pannelli"].items() if p["aperto"]}
        hd._menu_pagina("desktop")
        assert not any(p["aperto"] for p in hd.stato()["pannelli"].values())
        hd._menu_pagina("desktop")
        assert {k for k, p in hd.stato()["pannelli"].items() if p["aperto"]} == aperti
        assert hd.esegui_azione({"azione": "vista", "vista": "rapide"})["vista"] == "rapide"
        assert hd.esegui_azione({"azione": "vista", "vista": "xyz"})["vista"] == ""
        hd.esegui_azione({"azione": "area_pagina", "x": 220, "y": 40, "w": 1700, "h": 1000, "visibile": True})
        assert hd.mouse_vr.area_pagina == (220.0, 40.0, 1700.0, 1000.0)
        hd.esegui_azione({"azione": "area_pagina", "x": 220, "y": 40, "w": 1700, "h": 1000, "visibile": False})
        assert hd.mouse_vr.area_pagina[2] == 0


def test_sistema_elenchi_chiusi():
    """Holo Start non accetta comandi liberi: tasti, pagine, azioni ed energia sono elenchi chiusi."""
    from jarvis import holodesk_sistema as hs
    assert not hs.premi("rm -rf") and not hs.apri_impostazioni("../../x") and not hs.azione_finestra(1, "formatta")
    assert not hs.energia("spegni") and not hs.energia("riavvia", confermato=False)
    assert not hs.avvia_app("non-esiste")
    assert "visione_attivita" in hs.TASTI and "" in hs.PAGINE_IMPOSTAZIONI


def test_driver_pagina_eventi_in_frazioni_della_pagina():
    from jarvis.holodesk_mouse import DriverPagina
    drv = DriverPagina(1000, 500)
    drv.davanti = lambda: True
    mv = MouseManiVR(driver=drv, orologio=lambda: 0.0, margine=0.1)
    mv.pagina = True
    t = _passi(mv, 1.0, 15, x=0.1, y=0.1)                    # angolo in alto a sinistra della zona
    assert drv.cursore()[0] < 60 and drv.cursore()[1] < 40
    t = _passi(mv, t, 15, x=0.9, y=0.9)                      # angolo opposto: tutta la pagina
    assert drv.cursore()[0] > 940 and drv.cursore()[1] > 460
    t = _passi(mv, t, 3, x=0.9, y=0.9, pinch=True)
    t = _passi(mv, t, 3, x=0.9, y=0.9)
    ev = drv.ultimi()
    assert ev and ev[-1]["t"] == "clic" and ev[-1]["x"] > 0.94 and ev[-1]["y"] > 0.92
    assert [e["n"] for e in ev] == sorted(e["n"] for e in ev)
    assert mv.stato()["spazio"] == "pagina"


def test_holodesk_usa_il_driver_della_pagina_e_poi_quello_di_windows():
    from jarvis.holodesk import GestoreHoloDesk
    with tempfile.TemporaryDirectory() as d:
        hd = GestoreHoloDesk(Path(d), usa_webcam_reale=False)
        hd.driver_pagina.davanti = lambda: True
        hd.avvia_holodesk(demo=False)
        hd.esegui_azione({"azione": "area_pagina", "x": 220, "y": 40, "w": 1700, "h": 1000, "visibile": True})
        hd._applica_mani({"mani": [{"slot": 0, "cursore": [0.5, 0.5], "gesto": "indice"}]})
        assert hd.mouse_vr.driver is hd.driver_pagina and hd.driver_pagina.schermo() == (1700, 1000)
        assert "eventi_pagina" in hd.stato()
        hd.mouse_vr.imposta_attivo(True)                       # Mouse Mani / Touch OS: di nuovo Windows
        hd._applica_mani({"mani": []})
        assert hd.mouse_vr.driver is hd._driver_windows
        hd.mouse_vr.imposta_attivo(False)
        hd.ferma_holodesk()


def test_holodesk_acceso_comanda_tutto_windows_fuori_dalla_pagina():
    """«quando attivo holodesk deve funzionare in tutto windows»: pagina davanti = eventi alla pagina; un'altra
    finestra davanti = tocchi veri di Windows, senza accendere Mouse Mani o Touch OS."""
    from jarvis.holodesk import GestoreHoloDesk
    with tempfile.TemporaryDirectory() as d:
        hd = GestoreHoloDesk(Path(d), usa_webcam_reale=False)
        finto = _DriverFinto()
        hd._driver_windows = hd.mouse_vr.driver = finto
        davanti = [False]
        hd.driver_pagina.davanti = lambda: davanti[0]
        hd.avvia_holodesk(demo=False)
        hd._applica_mani({"mani": [{"slot": 0, "cursore": [0.5, 0.5], "gesto": "indice"}]})
        assert hd.mouse_vr.driver is finto and hd.mouse_vr.sistema and not hd.mouse_vr.pagina
        assert hd.mouse_vr.modo() == "sistema" and finto.di("sposta")
        davanti[0] = True
        hd._davanti_cache = None
        hd._applica_mani({"mani": [{"slot": 0, "cursore": [0.5, 0.5], "gesto": "indice"}]})
        assert hd.mouse_vr.driver is hd.driver_pagina and hd.mouse_vr.pagina and not hd.mouse_vr.sistema
        hd.ferma_holodesk()
        hd._applica_mani({"mani": [{"slot": 0, "cursore": [0.5, 0.5], "gesto": "indice"}]})
        assert not hd.mouse_vr.sistema and not hd.mouse_vr.pagina


def test_iniettore_non_lascia_dita_appese():
    """Un rilascio perso (es. app da amministratore) non deve lasciare il dito appoggiato per sempre."""
    from jarvis.holodesk_tocco import IniettoreTocco
    inj = IniettoreTocco.__new__(IniettoreTocco)
    inj.pronto, inj.errore, inj._giu = True, "", {}
    inviati, esito = [], [True]
    inj._inietta = lambda c: (inviati.append([x[3] for x in c]), esito[0])[1]
    assert inj.invia([(0, 10, 10, "giu")]) and inj._giu == {0: (10, 10)}
    assert inj.invia([(0, 12, 10, "giu")])              # giù su un dito già giù: prima lo annulla
    assert inviati[-2:] == [["annulla"], ["giu"]]
    esito[0] = False
    assert not inj.invia([(0, 20, 10, "muovi")])        # Windows rifiuta: si annulla tutto
    assert inj._giu == {}
    esito[0] = True
    n = len(inviati)
    assert not inj.invia([(0, 20, 10, "su")]) and len(inviati) == n    # su di un dito non giù: saltato


def test_app_da_amministratore_ferma_le_mani():
    drv = _DriverFinto()
    drv.finestra_protetta = lambda: True
    mv = MouseManiVR(driver=drv, orologio=lambda: 0.0)
    mv.sistema = True
    _passi(mv, 1.0, 5, x=0.5, y=0.5)
    assert mv.protetta and not drv.di("sposta") and "AMMINISTRATORE" in mv.stato()["azione"]


def test_pagina_presa_ferma_prende_invece_del_tasto_destro():
    from jarvis.holodesk_mouse import DriverPagina
    drv = DriverPagina(1000, 500)
    drv.davanti = lambda: True
    t = [0.0]
    mv = MouseManiVR(driver=drv, orologio=lambda: t[0], margine=0.1)
    mv.pagina = True
    tt = _passi(mv, 1.0, 10, x=0.5, y=0.5)
    tt = _passi(mv, tt, 25, x=0.5, y=0.5, pinch=True)         # presa ferma ~0,8 s
    ev = drv.ultimi()
    assert not [e for e in ev if e["t"] == "destro"]
    assert [e for e in ev if e["t"] == "dito" and e["fase"] == "giu"]
    tt = _passi(mv, tt, 15, x=0.7, y=0.6, pinch=True)          # poi la mano porta la cartella
    tt = _passi(mv, tt, 4, x=0.7, y=0.6)
    ev = drv.ultimi()
    su = [e for e in ev if e["t"] == "dito" and e["fase"] == "su"]
    assert su and su[-1]["x"] > 0.6


def test_un_attimo_di_altra_finestra_non_cambia_modo():
    """Un'altra finestra davanti per un attimo non porta le mani su Windows; a metà di un gesto mai."""
    from jarvis.holodesk import GestoreHoloDesk
    t = [0.0]
    with tempfile.TemporaryDirectory() as d:
        hd = GestoreHoloDesk(Path(d), usa_webcam_reale=False, orologio=lambda: t[0])
        finto = _DriverFinto()
        hd._driver_windows = hd.mouse_vr.driver = finto
        davanti = [True]
        hd.driver_pagina.davanti = lambda: davanti[0]
        hd.avvia_holodesk(demo=False)
        mano = {"mani": [_mano(x=0.5, y=0.5)]}

        def giro(secondi):
            nonlocal mano
            fine = t[0] + secondi
            while t[0] < fine:
                t[0] += 0.05
                hd._applica_mani(mano)
        giro(0.3)
        assert hd.mouse_vr.pagina
        davanti[0] = False
        giro(0.4)
        assert hd.mouse_vr.pagina and hd.mouse_vr.driver is hd.driver_pagina     # solo un attimo: resta
        davanti[0] = True
        giro(0.3)
        davanti[0] = False
        mano = {"mani": [_mano(x=0.5, y=0.5, pinch=True)]}                     # dito giù: si resta
        giro(1.0)
        assert hd.mouse_vr.pagina
        mano = {"mani": [_mano(x=0.5, y=0.5)]}
        giro(1.2)
        assert hd.mouse_vr.sistema and hd.mouse_vr.driver is finto
        davanti[0] = True
        giro(0.3)
        assert hd.mouse_vr.pagina                                                # tornare alla pagina: subito
        hd.ferma_holodesk()


def test_ricaricare_la_pagina_non_spegne_holo_desk():
    from jarvis.holodesk import GestoreHoloDesk
    import jarvis.holodesk as modulo
    with tempfile.TemporaryDirectory() as d:
        hd = GestoreHoloDesk(Path(d), usa_webcam_reale=False)
        hd.avvia_holodesk(demo=False)
        import threading as th
        attese, via = [], th.Event()
        vero_sleep = modulo.time.sleep
        modulo.time.sleep = lambda s: (attese.append(s), via.wait(2))   # il «fra 5 s» finisce quando lo dice il test
        try:
            hd.esegui_azione({"azione": "ferma_uscita"})
            hd.esegui_azione({"azione": "area_pagina", "x": 0, "y": 0, "w": 1600, "h": 900, "visibile": True})
            via.set()
            for t in th.enumerate():
                if t.name == "holodesk-uscita":
                    t.join(2)
            assert hd.holodesk_attivo                          # ricaricata: resta acceso
            hd.esegui_azione({"azione": "ferma_uscita"})
            for t in th.enumerate():
                if t.name == "holodesk-uscita":
                    t.join(2)
            assert not hd.holodesk_attivo and attese           # chiusa davvero: si spegne
        finally:
            modulo.time.sleep = vero_sleep
