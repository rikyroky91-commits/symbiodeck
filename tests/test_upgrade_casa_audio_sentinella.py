"""Piano di upgrade, punti 19, 21 e 22 (2026-12-23): audio del PC, luci con stanze e scene, sentinella che riconosce e
diretta. Le prove HTTP solo su Windows. python tests/test_upgrade_casa_audio_sentinella.py"""
import json
import sys
import time
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))
sys.path.insert(0, str(RADICE / "tests"))
import audio_pc  # noqa: E402
import casa  # noqa: E402
import riconosci  # noqa: E402
import sentinella  # noqa: E402
from jarvis import audio_voce, casa_voce  # noqa: E402

# i nomi veri del PC di casa
USCITE = [{"id": f"u{i}", "nome": n, "scelta": i == 5} for i, n in enumerate((
    "Altoparlanti (Steam Streaming Microphone)", "Altoparlanti (2- PlayStation Link Adapter)",
    "Cuffie (Oculus Virtual Audio Device)", "Altoparlanti (DualSense Wireless Controller)",
    "Realtek Digital Output (Realtek(R) Audio)", "LG TV SSCR2 (NVIDIA High Definition Audio)"))]


# ---------------------------------------------------------------- audio
@pytest.mark.parametrize("detta,id_", [("cuffie", "u1"), ("le cuffie", "u1"), ("cuffiette", "u1"), ("tv", "u5"), ("televisore", "u5"),
                                       ("casse", "u4"), ("dualsense", "u3"), ("u2", "u2"), ("oculus", "u2")])
def test_uscite_come_le_chiama_l_utente(detta, id_):
    assert audio_pc.trova_uscita(detta, USCITE)["id"] == id_


def test_uscite_con_nome_scelto_e_ambigue():
    nomi = audio_pc.pulisci_nomi({USCITE[1]["nome"]: "Pulse", USCITE[3]["nome"]: " cuffie  joypad ", USCITE[0]["nome"]: ""})
    assert audio_pc.trova_uscita("le pulse", USCITE, nomi)["id"] == "u1"
    assert audio_pc.trova_uscita("cuffie joypad", USCITE, nomi)["id"] == "u3"
    # Windows cambia il numero quando l'adattatore va in un'altra presa: il nome resta
    spostate = [dict(USCITE[1], nome="Altoparlanti (PlayStation Link Adapter)")]
    assert audio_pc.trova_uscita("pulse", spostate, nomi)["id"] == "u1"
    with pytest.raises(ValueError, match="più uscite"):
        audio_pc.trova_uscita("altoparlanti (", [USCITE[4], dict(USCITE[4], id="x")])
    with pytest.raises(ValueError, match="nessuna uscita"):
        audio_pc.trova_uscita("giradischi", USCITE)
    with pytest.raises(ValueError, match="due uscite"):
        audio_pc.pulisci_nomi({"a": "cuffie", "b": "Cuffie"})


def test_app_per_nome():
    app = [{"id": "discord.exe", "nome": "Discord"}, {"id": "fc27.exe", "nome": "FC27"}, {"id": "firefox.exe", "nome": "Firefox"}]
    assert audio_pc.trova_app("fc 27", app)["id"] == "fc27.exe" and audio_pc.trova_app("discord", app)["id"] == "discord.exe"
    with pytest.raises(ValueError, match="non sta usando"):
        audio_pc.trova_app("spotify", app)
    with pytest.raises(ValueError, match="più app"):
        audio_pc.trova_app("f", app)


@pytest.mark.parametrize("corpo", [{}, {"app": "x"}, {"volume": "tanto"}, {"volume": float("nan")}])
def test_comandi_audio_non_validi(corpo):
    with pytest.raises(ValueError):
        audio_pc.comanda(corpo)


@pytest.mark.parametrize("frase,corpo", [
    ("metti l'audio sulle cuffie", {"uscita": "cuffie"}), ("manda l'audio alla tv", {"uscita": "tv"}),
    ("passa alle casse", {"uscita": "casse"}), ("volume di discord al 30", {"app": "discord", "volume": 30}),
    ("abbassa il volume di spotify al 20%", {"app": "spotify", "volume": 20}), ("volume del pc al 50 per cento", {"app": "", "volume": 50}),
    ("alza il volume di chrome", {"app": "chrome", "di": 15}), ("muta discord", {"app": "discord", "muto": True}),
    ("togli il muto a discord", {"app": "discord", "muto": False}),
])
def test_audio_a_voce(frase, corpo):
    assert audio_voce.capisci(frase) == corpo


@pytest.mark.parametrize("frase", ["accendi la tv", "alza il volume di alexa", "muta il microfono", "passa alla tv", "spegni le luci",
                                   "metti le canzoni di natale", "alza il volume", "metti in pausa la musica", "silenzia le notifiche"])
def test_frasi_che_non_sono_audio_del_pc(frase):
    assert audio_voce.capisci(frase) is None


# ---------------------------------------------------------------- casa
class AlexaLuci:
    def __init__(self):
        self.luci = {"a": ["Scrivania", "LIGHT", True, 40], "b": ["Comodino", "LIGHT", False, 80], "c": ["Salone", "SWITCH", True, None],
                     "d": ["Lavatrice", "WASHER", True, None], "e": ["Lampada vecchia", "LIGHT", False, 10]}
        self.mandati, self.letture = [], 0


def _casa(tmp_path, stanze=None, scene=None):
    a, c = AlexaLuci(), casa.Casa(tmp_path, log=lambda *x: None)

    def chiama(metodo, echo=None, attesa=45, **args):
        if metodo == "apparecchi":
            a.letture += 1
            return [{"id": i, "nome": n, "tipo": t, "acceso": s, "raggiungibile": i != "e", "luminosita": l,
                     "operazioni": ["turnOn", "turnOff"] + (["setBrightness"] if t == "LIGHT" else [])} for i, (n, t, s, l) in a.luci.items()]
        assert metodo == "imposta"
        a.mandati.append(args["richieste"])
        for r in args["richieste"]:
            if r["op"] == "luminosita":
                a.luci[r["id"]][3] = r["valore"]
            else:
                a.luci[r["id"]][2] = r["op"] == "accendi"
        return {"fatti": [r["id"] for r in args["richieste"]], "errori": {}}
    c._chiama = chiama
    c.stanze, c.scene = lambda: stanze or {}, lambda: scene or []
    return a, c


def test_luci_con_stato_vero_e_stanze(tmp_path):
    a, c = _casa(tmp_path, {"a": "Camera", "b": "Camera"})
    d = c.luci()
    assert [x["nome"] for x in d["luci"]] == ["Comodino", "Scrivania", "Lampada vecchia", "Salone"]      # niente lavatrice
    s = {x["id"]: x for x in d["luci"]}
    assert s["a"]["acceso"] and s["a"]["luminosita"] == 40 and s["a"]["regola"] and not s["c"]["regola"] and not s["e"]["raggiungibile"]
    for _ in range(5):
        c.luci(aggiorna=True)
    assert a.letture == 1                    # non si martella Amazon
    c.cambia_luci([{"id": "a", "op": "luminosita", "valore": 70}])
    assert {x["id"]: x for x in c.luci()["luci"]}["a"]["luminosita"] == 70
    a.luci["a"][2] = False                   # spenta con l'interruttore: dopo un comando si rilegge davvero
    assert not {x["id"]: x for x in c.luci(aggiorna=True)["luci"]}["a"]["acceso"] and a.letture == 2


@pytest.mark.parametrize("luci", [None, [], [{"id": "zz", "op": "accendi"}], [{"id": "d", "op": "spegni"}], [{"id": "a", "op": "apri"}],
                                  [{"id": "c", "op": "luminosita", "valore": 5}], [{"id": "a", "op": "luminosita", "valore": "x"}]])
def test_luci_non_valide(tmp_path, luci):
    a, c = _casa(tmp_path)
    with pytest.raises(ValueError):
        c.cambia_luci(luci)
    assert a.mandati == []


def test_stanze_a_voce(tmp_path):
    _, c = _casa(tmp_path, {"a": "Camera", "b": "Camera", "e": "Camera", "c": "Soggiorno"})
    app = c._con_stanze(c.apparecchi())

    def p(f):
        r = casa.piano_diretto(f, app)
        return r and (r[0], sorted(x["id"] for x in r[1]), r[2])
    assert p("spegni le luci della camera") == ("spegni", ["a", "b"], None)          # la "e" non è raggiungibile
    assert p("luci della camera al 30 per cento") == ("luminosita", ["a", "b"], 30)
    assert p("accendi la luce scrivania in camera") == ("accendi", ["a"], None)
    assert p("accendi le luci del soggiorno") == ("accendi", ["c"], None)
    assert p("spegni la tv della camera") is None


def test_scene(tmp_path):
    scene = []
    a, c = _casa(tmp_path)
    c.scene = lambda: scene
    scene[:] = c.nuova_scena(" Film ", scene)
    assert {r["id"]: (r["op"], r["valore"]) for r in scene[0]["stati"]} == {"a": ("luminosita", 40), "b": ("spegni", None), "c": ("accendi", None)}
    a.luci["a"][2:] = [False, 100]
    a.luci["b"][2] = True
    r = c.esegui("scena:film")
    assert r["scena"] == "Film" and a.luci["a"][2:] == [True, 40] and a.luci["b"][2] is False
    assert casa_voce.racconta_casa(r) == "Scena Film attiva."
    assert casa_voce.capisci("attiva la scena film") == "scena:film"
    scene[:] = c.nuova_scena("FILM", scene)
    assert len(scene) == 1                   # stesso nome: si aggiorna
    with pytest.raises(ValueError):
        c.esegui_scena("cena")
    with pytest.raises(ValueError):
        c.nuova_scena(" ", scene)


# ---------------------------------------------------------------- sentinella
JPEG = b"\xff\xd8\xff" + b"0" * 200
MP4 = b"\0\0\0\x18ftypmp42" + b"0" * 200


def _sentinella(tmp_path, imp=None, vede=None):
    avvisi, cfg = [], {"sentinella": imp or {}}
    s = sentinella.Sentinella(tmp_path / "ev", cfg, log=lambda *a: None, avvisa=avvisi.append)
    s.guarda = (lambda f: dict(vede[Path(f).name])) if vede else None
    return s, avvisi


def _id(n):
    return time.strftime("%Y%m%d-%H%M%S") + f"-movimento-{n:04x}"


def _aspetta(cond):
    fine = time.time() + 5
    while not cond() and time.time() < fine:
        time.sleep(0.01)
    assert cond()


def test_senza_modello_avvisa_come_prima(tmp_path):
    s, avvisi = _sentinella(tmp_path, {"avvisa_per": "persone"})
    s.ricevi_file(_id(1), "foto.jpg", JPEG)
    _aspetta(lambda: avvisi)
    assert "un movimento" in sentinella.descrivi(avvisi[0])


def test_persona_animale_e_filtro(tmp_path):
    s, avvisi = _sentinella(tmp_path, {"avvisa_per": "persone"},
                            {"foto.jpg": {"cosa": "altro", "fiducia": None}, "clip.mp4": {"cosa": "persona", "fiducia": .8}})
    s.ricevi_file(_id(2), "foto.jpg", JPEG)
    _aspetta(lambda: (s.evento(_id_di(s)) or {}).get("cosa") == "altro")
    time.sleep(0.05)
    assert avvisi == []                      # solo una tenda: niente avviso, ma l'evento c'è
    s.ricevi_file(_id_di(s), "clip.mp4", MP4)
    _aspetta(lambda: avvisi)                 # nella clip arriva una persona: si avvisa
    assert avvisi[0]["cosa"] == "persona" and "una persona" in sentinella.descrivi(avvisi[0])
    assert s.evento(_id_di(s))["cosa"] == "persona"


def test_evento_aggiornato_mentre_una_pagina_lo_legge(tmp_path):
    """Windows non sostituisce un file aperto: "persona" si perdeva se la pagina leggeva l'evento in quel momento."""
    import threading
    s, _ = _sentinella(tmp_path)
    id_ = _id(9)
    s.ricevi_file(id_, "foto.jpg", JPEG)
    f = open(Path(s.evento(id_)["cartella"]) / "evento.json", "rb")
    threading.Timer(0.2, f.close).start()
    s._scrivi_evento(id_, {"cosa": "persona"})
    f.close()
    assert s.evento(id_)["cosa"] == "persona"


def test_evento_leggibile_mentre_si_aggiorna(tmp_path):
    """Durante la sostituzione di evento.json l'evento spariva per un istante dall'elenco."""
    import threading
    s, _ = _sentinella(tmp_path)
    id_, fine = _id(8), []
    s.ricevi_file(id_, "foto.jpg", JPEG)

    def scrive():
        for i in range(150):
            s._scrivi_evento(id_, {"giro": i})
        fine.append(1)
    threading.Thread(target=scrive).start()
    while not fine:
        assert s.evento(id_) is not None
    assert s.evento(id_)["giro"] == 149


def _id_di(s):
    return s.elenco(1)[0]["id"] if s.elenco(1) else ""


def test_rumore_avvisa_sempre(tmp_path):
    s, avvisi = _sentinella(tmp_path, {"avvisa_per": "persone"}, {"foto.jpg": {"cosa": "altro", "fiducia": None}})
    s.ricevi_file(_id(3).replace("movimento", "rumore"), "foto.jpg", JPEG)
    _aspetta(lambda: avvisi)


def test_diretta_solo_se_qualcuno_guarda(tmp_path):
    s, _ = _sentinella(tmp_path)
    assert s.diretta() == (None, "il tablet non si fa sentire")
    s.stato_dal_tablet({"attiva": False})
    assert s.diretta()[1] == "la sentinella è spenta" and "diretta" not in s.per_flusso()
    s.stato_dal_tablet({"attiva": True, "armata": True})
    assert s.ricevi_diretta(JPEG) == {"attivi": False} and s.quadro is None          # nessuno guarda: si butta
    assert s.diretta()[1] == "in attesa del tablet" and s.per_flusso()["diretta"] is True
    assert s.ricevi_diretta(JPEG) == {"attivi": True} and s.diretta()[0] == JPEG
    with pytest.raises(ValueError):
        s.ricevi_diretta(b"<html>")
    s.diretta_fino = time.time() - 1
    assert "diretta" not in s.per_flusso() and s.quadro is None                      # via dalla memoria
    assert not list((tmp_path / "ev").rglob("*.jpg"))                                # mai su disco


def test_modello_solo_con_l_impronta_giusta(tmp_path, monkeypatch):
    import hashlib
    import io
    r = riconosci.Riconoscitore(tmp_path, log=lambda *a: None)
    assert r.guarda(tmp_path / "x.jpg") is None
    with pytest.raises(ValueError):
        r.installa(apri=lambda u, timeout: io.BytesIO(b"altro"))
    assert not r.pronto() and list(tmp_path.iterdir()) == []
    monkeypatch.setattr(riconosci, "SHA256", hashlib.sha256(b"modello").hexdigest())
    assert r.installa(apri=lambda u, timeout: io.BytesIO(b"modello"))["pronto"]


def test_decodifica_del_modello():
    np = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    uscite = []
    for passo in riconosci.PASSI:
        n = riconosci.LATO // passo
        uscite += [np.zeros((1, n * n, 80), np.float32), np.zeros((1, n * n, 32), np.float32)]
    cella = 6 * 13 + 6                       # passo 32, al centro del quadro
    uscite[4][0, cella, 0], uscite[4][0, cella + 1, 0], uscite[4][0, 0, 16] = .9, .8, .6
    uscite[5][0, :, [2, 10, 18, 26]] = 20    # distanza 2 passi per lato
    trovati = riconosci.decodifica(uscite)
    assert riconosci.decodifica(uscite[::2] + uscite[1::2]) == trovati       # l'ordine vero con OpenCV 5
    assert [(k, round(f, 2)) for k, f, _ in trovati] == [(0, .9), (0, .8), (16, .6)] or [(k, round(f, 2)) for k, f, _ in trovati] == [(0, .9), (16, .6)]
    x1, y1, x2, y2 = trovati[0][2]
    assert abs(x2 - x1 - 128) < 1 and abs(y2 - y1 - 128) < 1 and abs((x1 + x2) / 2 - 207.5) < 1
    assert riconosci.riassumi([(k, f) for k, f, _ in trovati])["cosa"] == "persona"
    assert riconosci.riassumi([(16, .6), (56, .9)])["cosa"] == "animale" and riconosci.riassumi([(0, .2)])["cosa"] == "altro"


# ---------------------------------------------------------------- pannello
@pytest.mark.skipif(sys.platform != "win32", reason="pannello.py usa le API di Windows")
def test_indirizzi_del_pannello(tmp_path):
    from test_pannello_casa import _chiama, _server
    pannello, srv, base = _server()
    vero = pannello.audio_pc._fai
    a, c = _casa(tmp_path)
    srv.casa = c
    srv.sentinella, _ = _sentinella(tmp_path)
    visti = []
    stato = {"uscite": [dict(u) for u in USCITE], "app": [], "volume": 50, "muto": False}
    pannello.audio_pc._fai = lambda f, *args: visti.append(args) or json.loads(json.dumps(stato))
    try:
        assert _chiama(base, "/api/pc/audio/nomi", {"nomi": {USCITE[1]["nome"]: "cuffie"}})[0] == 404       # non dal tablet
        assert _chiama(base, "/api/pc/audio/nomi", {"nomi": {USCITE[1]["nome"]: "cuffie"}}, token="pc-prova")[0] == 200
        codice, d = _chiama(base, "/api/audio")
        assert codice == 200 and d["uscite"][0]["detta"] == "cuffie" and d["uscite"][-1]["virtuale"]
        assert _chiama(base, "/api/audio", {"app": "discord", "volume": 130})[0] == 200 and visti[-1] == ("discord", 100, False, None)
        assert _chiama(base, "/api/audio", {})[0] == 400
        assert _chiama(base, "/api/pc/casa/stanze", {"stanze": {"a": "Camera"}}, token="pc-prova")[0] == 200
        assert _chiama(base, "/api/casa/luci")[1]["luci"][0]["stanza"] == "Camera"
        assert _chiama(base, "/api/casa/luci", {"luci": [{"id": "a", "op": "spegni"}]})[0] == 200 and a.luci["a"][2] is False
        d = _chiama(base, "/api/casa/scena", {"salva": "Notte"})[1]
        assert [s["nome"] for s in d["scene"]] == ["Notte"] and _chiama(base, "/api/casa/scena", {"id": d["scene"][0]["id"]})[0] == 200
        assert _chiama(base, "/api/casa/scena", {"togli": d["scene"][0]["id"]})[1]["scene"] == []
        assert _chiama(base, "/api/sentinella/diretta")[0] == 503
        assert _chiama(base, "/api/pc/sentinella/riconoscimento", {})[0] == 404     # il modello si installa solo dal PC
        assert _chiama(base, "/api/sentinella/diretta", token="sbagliato")[0] == 401
    finally:
        pannello.audio_pc._fai = vero
        srv.shutdown()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
