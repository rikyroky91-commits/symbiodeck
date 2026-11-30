"""Gesti davanti al tablet (2026-11-30): impostazioni, come un gesto diventa un comando (tenuto, lasciato, ripetuto,
swipe), il giro dei fotogrammi con un riconoscitore finto e il processo di MediaPipe con un processo finto.
Senza tablet, rete, MediaPipe né Windows: python tests/test_gesti.py"""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import gesti  # noqa: E402
from gesti import Gesti, Interprete, Riconoscitore, correggi, impostazioni  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 100 + b"\xff\xd9"


def mano(gesto="None", p=0.9, x=0.5, y=0.5):
    return [{"gesto": gesto, "p": p, "x": x, "y": y}]


def scorri(i, da, a, gesto, passo=0.1, **k):
    """Fotogrammi a 10 al secondo da `da` ad `a` secondi con lo stesso gesto; i gesti che scattano."""
    fuori, t = [], da
    while t <= a + 1e-9:
        g = i.passo(round(t, 3), mano(gesto, **k) if gesto else [], True)
        if g:
            fuori.append((round(t, 2), g))
        t += passo
    return fuori


# ---------------------------------------------------------------- impostazioni
def test_predefinite_spenti_e_azioni_utili():
    imp = impostazioni({})
    assert imp["attivi"] is False                       # la telecamera non si accende da sola
    assert imp["azioni"]["Open_Palm"] == "media_play_pause"
    assert imp["azioni"]["Pointing_Up"] == gesti.JARVIS
    assert imp["azioni"]["Closed_Fist"] == ""           # il pugno capita per caso
    assert set(imp["azioni"]) == set(gesti.GESTI)


def test_salvate_si_uniscono_alle_predefinite():
    imp = impostazioni({"gesti": {"attivi": True, "azioni": {"Victory": "alexa:spegni le luci", "Ignoto": "x"}}})
    assert imp["attivi"] and imp["azioni"]["Victory"] == "alexa:spegni le luci"
    assert "Ignoto" not in imp["azioni"] and imp["azioni"]["Open_Palm"] == "media_play_pause"


def test_correggi_valida_le_azioni():
    base = impostazioni({})
    viste = []

    def valida(t):
        viste.append(t)
        if "sconosciuto" in t:
            raise ValueError("tasto sconosciuto: sconosciuto")
        return t.lower()
    imp = correggi({"attivi": 1, "tenuta_ms": 700, "azioni": {"Victory": "  Alexa:Spegni   le luci ", "ILoveYou": "JARVIS",
                                                               "Thumb_Up": ""}}, base, valida)
    assert imp["attivi"] is True and imp["tenuta_ms"] == 700
    assert imp["azioni"]["Victory"] == "alexa:spegni le luci" and viste == ["Alexa:Spegni le luci"]
    assert imp["azioni"]["ILoveYou"] == gesti.JARVIS and imp["azioni"]["Thumb_Up"] == ""
    assert base["attivi"] is False                      # le attuali non si toccano
    for sbagliate, parola in (({"azioni": {"Victory": "sconosciuto"}}, "vittoria"), ({"azioni": {"Saluto": "x"}}, "sconosciuto"),
                              ({"tenuta_ms": 50}, "tenuta"), ({"tenuta_ms": "tanto"}, "tenuta")):
        try:
            correggi(sbagliate, base, valida)
        except ValueError as e:
            assert parola in str(e), e
        else:
            raise AssertionError(sbagliate)


# ---------------------------------------------------------------- interprete
def test_gesto_tenuto_scatta_una_volta():
    i = Interprete(0.5)
    assert scorri(i, 0, 3, "Open_Palm") == [(0.5, "Open_Palm")]   # tenuto 3 s: una volta sola


def test_gesto_lasciato_e_rifatto_riscatta():
    i = Interprete(0.5)
    assert scorri(i, 0, 1, "Open_Palm") == [(0.5, "Open_Palm")]
    assert scorri(i, 1.1, 1.6, None) == []                        # mano giù per mezzo secondo
    assert scorri(i, 1.7, 2.5, "Open_Palm") == [(2.2, "Open_Palm")]


def test_un_buco_breve_non_e_lasciare():
    i = Interprete(0.5)
    scorri(i, 0, 1, "Open_Palm")
    assert scorri(i, 1.1, 1.2, None) == []                        # un fotogramma perso
    assert scorri(i, 1.3, 3, "Open_Palm") == []


def test_poco_sicuro_o_in_movimento_non_scatta():
    i = Interprete(0.5)
    assert scorri(i, 0, 2, "Open_Palm", p=0.4) == []
    i = Interprete(0.5)
    fuori, x = [], 0.3
    for k in range(20):                                          # la mano va su e giù: mai ferma 0,5 s
        g = i.passo(k * 0.1, mano("Thumb_Up", y=0.3 if k % 4 < 2 else 0.5, x=x), True)
        if g:
            fuori.append(g)
    assert fuori == []


def test_pollice_si_ripete_tenendolo():
    i = Interprete(0.5)
    scattati = scorri(i, 0, 2.2, "Thumb_Up")
    assert [g for _, g in scattati] == ["Thumb_Up"] * 3, scattati   # 0,5 s, poi ogni 0,6 s
    assert scattati[0][0] == 0.5


def test_cambio_di_gesto_dopo_la_pausa():
    i = Interprete(0.5)
    assert scorri(i, 0, 0.8, "Open_Palm") == [(0.5, "Open_Palm")]
    # subito un altro gesto: aspetta la pausa (1 s dall'ultimo) e la tenuta
    assert scorri(i, 0.9, 2.5, "Pointing_Up") == [(1.5, "Pointing_Up")]


def test_swipe_verso_destra_e_sinistra_con_la_telecamera_davanti():
    i = Interprete(0.5)
    # davanti: la tua destra è a sinistra nell'immagine (x cala)
    fuori = [i.passo(t / 10, mano("Open_Palm", x=0.8 - 0.1 * t), True) for t in range(6)]
    assert [g for g in fuori if g] == ["swipe_destra"]
    fuori = [i.passo(2 + t / 10, mano("None", x=0.2 + 0.1 * t), True) for t in range(6)]
    assert [g for g in fuori if g] == ["swipe_sinistra"]
    # telecamera dietro: niente specchio
    j = Interprete(0.5)
    assert [g for g in (j.passo(t / 10, mano("None", x=0.2 + 0.1 * t), False) for t in range(6)) if g] == ["swipe_destra"]


def test_movimento_lento_o_verticale_non_e_swipe():
    i = Interprete(0.5)
    lento = [i.passo(t / 10, mano("None", x=0.3 + 0.02 * t), True) for t in range(20)]
    assert not any(lento)
    j = Interprete(0.5)
    su = [j.passo(t / 10, mano("None", x=0.5 + 0.06 * t, y=0.9 - 0.15 * t), True) for t in range(5)]
    assert not any(su)


def test_lo_swipe_non_fa_scattare_anche_la_mano_aperta():
    i = Interprete(0.5)
    fuori = [i.passo(t / 10, mano("Open_Palm", x=0.8 - 0.06 * t), True) for t in range(10)]
    assert [g for g in fuori if g] == ["swipe_destra"]


# ---------------------------------------------------------------- Gesti con un riconoscitore finto
class Orologio:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class RiconoscitoreFinto:
    def __init__(self, risposte=None, errore=None):
        self.risposte = list(risposte or [])
        self.errore = errore
        self.visti = []
        self.chiuso = 0

    def riconosci(self, jpeg, rotazione=0):
        self.visti.append((len(jpeg), rotazione))
        if self.errore:
            raise self.errore
        return self.risposte.pop(0) if self.risposte else {"mani": [], "ms": 5}

    def attivo(self):
        return True

    def chiudi(self):
        self.chiuso += 1


def _gesti(attivi=True, **k):
    cfg = {"gesti": {"attivi": attivi}}
    eseguiti, avvisi, salvate = [], [], []
    orologio = Orologio()
    g = Gesti(cfg, salva_config=salvate.append, log=lambda *a: None, esegui=lambda n, a: eseguiti.append((n, a)),
              avvisa=lambda n, e: avvisi.append(e), riconoscitore=RiconoscitoreFinto(**k), orologio=orologio)
    return g, orologio, eseguiti, avvisi, salvate


def _aspetta(cond, secondi=2):
    fine = time.time() + secondi
    while time.time() < fine:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def test_spenti_non_guarda_niente():
    g, _, _, _, _ = _gesti(attivi=False)
    assert g.per_flusso() == {"attivi": False}
    assert g.fotogramma(JPEG, 90) == {"attivi": False, "mano": False}
    time.sleep(0.05)
    assert g.riconoscitore.visti == [] and g.lavoratore is None


def test_fotogramma_non_valido():
    g, _, _, _, _ = _gesti()
    for sbagliato in (b"", b"PNG...", b"\xff\xd8" + b"\x00" * (gesti.MAX_FOTOGRAMMA + 1)):
        try:
            g.fotogramma(sbagliato)
        except ValueError:
            pass
        else:
            raise AssertionError("accettato")


def test_dal_fotogramma_al_comando():
    palmo = {"mani": mano("Open_Palm"), "ms": 9}
    g, orologio, eseguiti, avvisi, _ = _gesti(risposte=[palmo] * 10)
    assert g.per_flusso() == {"attivi": True}
    for k in range(7):                                  # 10 al secondo, mano aperta ferma
        orologio.t += 0.1
        assert g.elabora(JPEG, 90, True, orologio.t) in (None, "Open_Palm")
    assert _aspetta(lambda: eseguiti == [("Open_Palm", "media_play_pause")]), eseguiti
    assert avvisi == [gesti.GESTI["Open_Palm"]]
    assert g.riconoscitore.visti[0] == (len(JPEG), 90)
    s = g.stato()
    assert s["ultimo"]["nome"] == "Open_Palm" and s["visto"] == {"gesto": "Open_Palm", "p": 0.9} and s["ms"] == 9
    assert g.fotogramma(JPEG)["mano"] is True           # mano vista da poco: il tablet continua a mandare
    orologio.t += gesti.MANO_RECENTE + 0.1
    assert g.fotogramma(JPEG)["mano"] is False


def test_gesto_senza_azione_non_fa_niente():
    g, orologio, eseguiti, avvisi, _ = _gesti(risposte=[{"mani": mano("Closed_Fist")}] * 10)
    for _ in range(8):
        orologio.t += 0.1
        g.elabora(JPEG, 0, True, orologio.t)
    time.sleep(0.05)
    assert eseguiti == [] and avvisi == [] and g.stato()["ultimo"]["nome"] == "Closed_Fist"


def test_il_giro_in_sottofondo_prende_l_ultimo_fotogramma():
    g, _, _, _, _ = _gesti()
    for k in range(3):
        g.fotogramma(JPEG + bytes(k), 270)
    assert _aspetta(lambda: len(g.riconoscitore.visti) >= 1)
    time.sleep(0.05)
    assert 1 <= len(g.riconoscitore.visti) <= 3 and g.riconoscitore.visti[-1] == (len(JPEG) + 2, 270)


def test_mediapipe_mancante_ferma_il_tablet_per_un_po():
    g, orologio, _, _, _ = _gesti(errore=gesti.AvvioFallito("librerie mancanti (mediapipe)"))
    assert g.elabora(JPEG, 0, True, orologio.t) is None
    assert "mediapipe" in g.stato()["errore"] and g.per_flusso() == {"attivi": False}
    orologio.t += gesti.RIPROVA + 1
    assert g.per_flusso() == {"attivi": True}


def test_un_errore_solo_non_ferma_tre_di_fila_si():
    g, orologio, _, _, _ = _gesti(errore=RuntimeError("il riconoscitore non risponde"))
    g.elabora(JPEG, 0, True, orologio.t)
    g.elabora(JPEG, 0, True, orologio.t)
    assert g.per_flusso() == {"attivi": True}
    g.elabora(JPEG, 0, True, orologio.t)
    assert g.per_flusso() == {"attivi": False}


def test_cambia_impostazioni_salva_e_spegne_mediapipe():
    g, _, _, _, salvate = _gesti()
    g.valida = lambda t: t
    imp = g.cambia_impostazioni({"attivi": False, "tenuta_ms": 800})
    assert imp["attivi"] is False and salvate and g.cfg["gesti"]["tenuta_ms"] == 800
    assert g.interprete.tenuta == 0.8 and g.riconoscitore.chiuso == 1


# ---------------------------------------------------------------- il processo, con un processo finto
FINTO = r'''
import json, struct, sys
out = sys.stdout.buffer
modo = sys.argv[1]
if modo == "rotto":
    out.write(b'{"errore": "librerie mancanti (mediapipe)"}\n'); out.flush(); sys.exit(0)
out.write(b'{"pronto": true}\n'); out.flush()
while True:
    testa = sys.stdin.buffer.read(7)
    if len(testa) < 7:
        break
    n, rot, _ = struct.unpack(">IHB", testa)
    dati = sys.stdin.buffer.read(n)
    if modo == "muto":
        continue
    out.write(json.dumps({"mani": [{"gesto": "Victory", "p": 0.8, "x": n / 1000, "y": rot / 1000}], "ms": 1}).encode() + b"\n")
    out.flush()
'''


def _finto(modo):
    cartella = Path(tempfile.mkdtemp())
    f = cartella / "finto.py"
    f.write_text(FINTO)
    return Riconoscitore([sys.executable, str(f), modo], attesa=10)


def test_processo_protocollo():
    r = _finto("ok")
    try:
        for n in (10, 20):
            risposta = r.riconosci(b"x" * n, 90)
            assert risposta["mani"][0] == {"gesto": "Victory", "p": 0.8, "x": n / 1000, "y": 0.09}, risposta
        assert r.attivo()
    finally:
        r.chiudi()
    assert not r.attivo()


def test_processo_che_non_parte():
    r = _finto("rotto")
    try:
        r.riconosci(b"x")
    except gesti.AvvioFallito as e:
        assert "mediapipe" in str(e)
    else:
        raise AssertionError("partito")


def test_processo_che_non_risponde():
    r = _finto("muto")
    inizio = time.time()
    try:
        r.riconosci(b"x")
    except gesti.AvvioFallito:
        raise AssertionError("è partito: doveva solo non rispondere")
    except RuntimeError as e:
        assert "non risponde" in str(e) and time.time() - inizio < 8
    else:
        raise AssertionError("risposta da un processo muto")
    assert not r.attivo()


def test_jarvis_a_voce_accende_e_spegne():
    from jarvis import principale as p
    for frase in ("attiva i gesti", "accendi i gesti per favore", "attiva il riconoscimento dei gesti"):
        assert p._GESTI_SI.match(frase) and not p._GESTI_NO.match(frase), frase
    for frase in ("disattiva i gesti", "spegni i gesti", "ferma i gesti grazie"):
        assert p._GESTI_NO.match(frase), frase
    for frase in ("attiva la sentinella", "come gestisci i file", "accendi le luci"):
        assert not p._GESTI_SI.match(frase) and not p._GESTI_NO.match(frase), frase


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
