"""Grafica della barra di scrittura di Jarvis & Maverick (2026-12-18, «la barra di scrittura è fatta male oltre il
widget e non c'è nessun feedback visivo al passaggio del mouse»). Prova la parte pura: tutto deve stare dentro la
finestra con margini uguali, anche con 4 righe e con un riquadro più grande; gli stati dei pulsanti cambiano colore.
python tests/test_campo_scrivi_grafica.py oppure pytest."""
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))
from jarvis import campo_scrivi as cs  # noqa: E402

PILLOLE = [86, 84, 56]       # larghezze tipiche (Segoe UI Semibold 12 px + 2 x 12 di margine)
INVIA = 94
LINEA = 20                   # Segoe UI 15 px


def _dentro(r, contenitore):
    return contenitore[0] <= r[0] < r[2] <= contenitore[2] and contenitore[1] <= r[1] < r[3] <= contenitore[3]


def _sovrapposti(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _controlla(lay, w, s=1.0):
    finestra = (0, 0, w, lay["altezza_finestra"])
    m = cs.misure(s)
    assert _dentro(lay["campo"], finestra), lay
    assert _dentro(lay["testo"], lay["campo"]), lay
    for r in lay["pillole"] + [lay["chiudi"], lay["invia"]]:
        assert _dentro(r, finestra), (r, lay)
        assert not _sovrapposti(r, lay["campo"]), (r, lay)
    tutti = lay["pillole"] + [lay["chiudi"], lay["invia"]]
    for i, a in enumerate(tutti):
        for b in tutti[i + 1:]:
            assert not _sovrapposti(a, b), (a, b)
    # margini uguali: sinistra, destra, sopra e sotto
    assert lay["campo"][0] == w - lay["campo"][2] == lay["campo"][1] == m["margine"]
    assert lay["altezza_finestra"] - lay["invia"][3] == m["margine"]


def test_una_riga_sta_nel_riquadro_della_sfera():
    lay = cs.disposizione(560, 108, 1, LINEA, PILLOLE, INVIA, 70)
    assert lay["altezza_finestra"] == 108          # non sfora il posto che la sfera tiene libero sopra il menu
    _controlla(lay, 560)
    assert lay["suggerimento"] is not None
    # il testo di una riga è centrato in verticale nel campo
    alto = lay["testo"][1] - lay["campo"][1]
    basso = lay["campo"][3] - lay["testo"][3]
    assert abs(alto - basso) <= 1


def test_piu_righe_allungano_la_finestra_fino_a_quattro():
    altezze = []
    for righe in range(1, 7):
        lay = cs.disposizione(560, 108, righe, LINEA, PILLOLE, INVIA, 70)
        _controlla(lay, 560)
        assert lay["testo"][3] - lay["testo"][1] == min(righe, cs.RIGHE_MAX) * LINEA
        altezze.append(lay["altezza_finestra"])
    assert altezze == sorted(altezze) and altezze[3] > altezze[0]
    assert altezze[3] == altezze[4] == altezze[5]  # oltre 4 righe il testo scorre dentro il campo


def test_riquadro_grande_scala_e_resta_dentro():
    s = cs.scala(1120, 216)
    assert s == 2.0 and cs.scala(560, 108) == 1.0 and cs.scala(5000, 5000) == 2.5
    lay = cs.disposizione(1120, 216, 2, LINEA * 2, [p * 2 for p in PILLOLE], INVIA * 2, 140, s)
    _controlla(lay, 1120, s)
    assert cs.misure(s)["margine"] == 20
    assert lay["altezza_finestra"] >= 216


def test_suggerimento_sparisce_se_non_ci_sta():
    lay = cs.disposizione(560, 108, 1, LINEA, [150, 150, 120], INVIA, 70)
    assert lay["suggerimento"] is None


def test_angoli_arrotondati():
    p = cs.punti_arrotondati(0, 0, 100, 30, 10)
    assert len(p) == 40
    xs, ys = p[0::2], p[1::2]
    assert min(xs) == 0 and max(xs) == 100 and min(ys) == 0 and max(ys) == 30
    # un raggio più grande di metà altezza diventa una pillola, mai punti fuori dal rettangolo
    p = cs.punti_arrotondati(0, 0, 100, 30, 99)
    assert all(0 <= v <= 100 for v in p[0::2]) and all(0 <= v <= 30 for v in p[1::2])


def test_stati_hover_e_premuto_si_distinguono():
    for nome in ("pillola", "pillola_ambra", "scelta_chiara", "scelta_ambra", "invia", "chiudi"):
        st = cs.STILI[nome]
        assert st["normale"] != st["sopra"] != st["premuto"], nome
    assert cs.STILI["invia_spento"]["normale"] == cs.STILI["invia_spento"]["sopra"]   # spento: niente invito
    assert cs.stile_pulsante("maverick", "maverick", False) == "scelta_ambra"
    assert cs.stile_pulsante("esecutore", "esecutore", False) == "scelta_chiara"
    assert cs.stile_pulsante("maverick", "auto", False) == "pillola_ambra"
    assert cs.stile_pulsante("auto", "maverick", False) == "pillola"
    assert cs.stile_pulsante("invia", "auto", True) == "invia_spento"
    assert cs.stile_pulsante("invia", "auto", False) == "invia"
    assert cs.stile_pulsante("invia", "auto", False, "errore") == "errore"
    contorni = {cs.colore_contorno_campo(f, s) for f in (False, True) for s in (False, True)}
    assert len(contorni) == 4


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
