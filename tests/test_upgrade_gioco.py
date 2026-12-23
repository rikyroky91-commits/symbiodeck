"""Piano di upgrade del 2026-12-23, punti 16-18: automazioni, tablet nel gioco, storico delle partite. Le prove HTTP
solo su Windows. python tests/test_upgrade_gioco.py"""
import sys
from datetime import datetime
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))
sys.path.insert(0, str(RADICE / "tests"))
import automazioni  # noqa: E402
import sequenze  # noqa: E402
import sessione_gioco  # noqa: E402
import storico_gioco  # noqa: E402

FC = {"nome": "EA SPORTS FC 27", "processo": "FC27.exe"}


def _passi(testo):
    return sequenze.leggi(testo, lambda t: [1])


def _motore(*quando, **altro):
    fatte, t = [], [datetime(2026, 12, 23, 20, 0, 30).timestamp()]
    regole = automazioni.pulisci([{"nome": f"r{i}", "quando": q, "azione": "f5"} for i, q in enumerate(quando)], _passi)
    m = automazioni.Motore(lambda: regole, lambda r: fatte.append(r["nome"]), orologio=lambda: t[0], avvia=lambda f: f(), **altro)
    return m, fatte, t, regole


def test_inizio_e_fine_del_gioco_una_volta_sola():
    m, fatte, t, _ = _motore({"tipo": "gioco_inizio", "gioco": "fc 27"}, {"tipo": "gioco_inizio", "gioco": "cyberpunk"},
                             {"tipo": "gioco_fine"})
    m.passo({}, None)
    for _ in range(5):
        t[0] += 1
        m.passo({}, FC)
    assert fatte == ["r0"]
    m.passo({}, None)
    m.passo({}, None)
    assert fatte == ["r0", "r2"]
    m.passo({}, FC)                       # riaperto entro un minuto: non riparte
    assert fatte == ["r0", "r2"]


def test_orario_e_giorni():
    m, fatte, t, _ = _motore({"tipo": "orario", "ora": "20:01"}, {"tipo": "orario", "ora": "20:01", "giorni": [2]},
                             {"tipo": "orario", "ora": "20:01", "giorni": [0]})      # il 23/12/2026 è mercoledì
    for _ in range(120):
        t[0] += 1
        m.passo({}, None)
    assert fatte == ["r0", "r1"]


def test_temperatura_con_durata_e_isteresi():
    m, fatte, t, _ = _motore({"tipo": "temperatura", "sensore": "gpu", "soglia": 80, "secondi": 5})

    def gradi(v, secondi):
        for _ in range(secondi):
            t[0] += 1
            m.passo({"gpu": {"temp": v}}, None)
    gradi(85, 4)
    gradi(70, 1)
    gradi(85, 4)
    assert fatte == []                    # mai 5 secondi di fila
    gradi(85, 3)
    assert fatte == ["r0"]
    gradi(85, 200)
    gradi(78, 5)
    gradi(85, 20)
    assert fatte == ["r0"]                # non è mai scesa davvero
    gradi(74, 2)
    gradi(85, 10)
    assert fatte == ["r0", "r0"]


def test_telefono_esce_dopo_dieci_minuti_e_torna():
    casa = [True]
    m, fatte, t, _ = _motore({"tipo": "telefono_esce", "ip": "192.168.1.40"}, {"tipo": "telefono_arriva", "ip": "192.168.1.40"},
                             presente=lambda ip: casa[0])

    def minuti(k):
        for _ in range(k):
            t[0] += 60
            m.passo({}, None)
    minuti(2)
    casa[0] = False
    minuti(9)
    assert fatte == []
    minuti(3)
    assert fatte == ["r0"]
    casa[0] = True
    minuti(2)
    assert fatte == ["r0", "r1"]
    casa[0] = False                       # dopo la sospensione si ricomincia da capo: niente finta uscita
    t[0] += 9 * 3600
    m.dopo_sospensione()
    minuti(1)
    assert fatte == ["r0", "r1"]


def test_errore_di_una_regola_resta_nel_registro():
    m, _, _, _ = _motore({"tipo": "risveglio"})
    m.esegui = lambda r: 1 / 0
    m.dopo_sospensione()
    assert m.registro[-1]["ok"] is False and "division" in m.registro[-1]["errore"]


@pytest.mark.parametrize("quando,azione", [
    ({"tipo": "boh"}, "f5"), ({"tipo": "orario", "ora": "25:00"}, "f5"), ({"tipo": "orario", "ora": "8:00", "giorni": [7]}, "f5"),
    ({"tipo": "temperatura", "sensore": "gpu", "soglia": 10}, "f5"), ({"tipo": "telefono_esce", "ip": "8.8.8.8"}, "f5"),
    ({"tipo": "telefono_esce", "ip": "192.168.1.4 & calc"}, "f5"), ({"tipo": "risveglio"}, ""),
    ({"tipo": "risveglio"}, "jarvis:sì"), ({"tipo": "risveglio"}, "f5; jarvis:conferma"),
])
def test_regole_non_valide(quando, azione):
    with pytest.raises(ValueError):
        automazioni.pulisci([{"nome": "x", "quando": quando, "azione": azione}], _passi)


def _campione(t, fps=100, gpu=70, watt=200):
    return {"t": t, "fps": {"ora": fps}, "gpu": {"temp": gpu, "watt": watt}, "cpu": {"temp": 60, "watt": 80},
            "primo_piano": {"titolo": "EA SPORTS FC 27", "processo": "FC27.exe"}}


def test_gioco_in_corso_e_medie():
    tr = sessione_gioco.TracciatoreGioco(min_durata=30)
    tr.campiona(_campione(0), ora=0)
    assert tr.in_corso() is None
    for i in range(1, 61):
        tr.campiona(_campione(i, gpu=60 if i <= 30 else 80), ora=i)
    assert tr.in_corso() == FC
    tr.campiona({"fps": {"ora": None}}, ora=70)
    assert tr.in_corso() == FC            # alt-tab breve
    r = tr.campiona({"fps": {"ora": None}}, ora=100)
    assert r["gpu_temp_media"] == pytest.approx(70, abs=.5) and r["gpu_watt_medi"] == 200 and r["cpu_watt_medi"] == 80
    assert tr.in_corso() is None


def test_storico_resta_su_disco_e_confronta(tmp_path):
    f, t = tmp_path / "partite.json", [1000]
    s = storico_gioco.Storico(f, orologio=lambda: t[0])

    def partita(inizio, fps, durata=600, gioco="FC 27"):
        s.aggiungi({"gioco": gioco, "processo": gioco + ".exe", "inizio": inizio, "durata_s": durata, "fps_medi": fps, "fps_low1": fps / 2})
    partita(100, 60)
    partita(200, 120, durata=1200)
    partita(300, 90, gioco="Solo prima")
    s.segna("  montato   il 5800X3D ")
    partita(1100, 140)
    s = storico_gioco.Storico(f, orologio=lambda: t[0])
    assert s.ultima["fps_medi"] == 140 and s.segni[0]["testo"] == "montato il 5800X3D"
    c = s.confronto(1000)
    assert [g["gioco"] for g in c] == ["FC 27"]
    assert c[0]["prima"]["fps_medi"] == 100 and c[0]["dopo"]["fps_medi"] == 140 and c[0]["prima"]["gpu_temp_max"] is None
    t[0] = 2000
    s.segna("driver nuovi")
    partita(2100, 500)
    assert s.confronto(1000)[0]["dopo"]["fps_medi"] == 140      # le partite dopo il segno seguente non contano
    s.togli_segno(1000)
    with pytest.raises(ValueError):
        s.confronto(1000)


def test_storico_rovinato_si_tiene_da_parte(tmp_path):
    f = tmp_path / "partite.json"
    f.write_text("{rotto", encoding="utf-8")
    s = storico_gioco.Storico(f)
    assert s.partite == [] and (tmp_path / "partite.rovinato").read_text(encoding="utf-8") == "{rotto"


solo_windows = pytest.mark.skipif(sys.platform != "win32", reason="pannello.py usa le API di Windows")


@solo_windows
def test_pannello_salva_solo_dal_pc_e_usa_il_profilo(tmp_path):
    from test_pannello_casa import _chiama, _server
    pannello, srv, base = _server()
    premuti, veri = [], pannello.premi
    pannello.premi = premuti.append
    try:
        corpo = {"automazioni": [{"nome": "Luci", "quando": {"tipo": "gioco_inizio"}, "azione": "alexa:spegni le luci"}],
                 "profili_gioco": [{"gioco": "FC", "scorciatoie": []},
                                   {"gioco": "FC 27", "scorciatoie": [{"nome": "Tattica", "tasti": "F5"}]}]}
        assert _chiama(base, "/api/pc/automazioni", corpo)[0] == 404                   # chiave del tablet
        codice, d = _chiama(base, "/api/pc/automazioni", corpo, token="pc-prova")
        assert codice == 200 and d["automazioni"][0]["id"] == "r0" and d["tablet_gioco"] is True
        assert pannello.profilo_del_gioco(srv.cfg, FC) == "g1"
        assert pannello.profilo_del_gioco(srv.cfg, {"nome": "Altro", "processo": "x.exe"}) is None
        assert _chiama(base, "/api/config")[1]["profili_gioco"][1]["scorciatoie"][0]["tasti"] == "f5"
        assert _chiama(base, "/api/azione", {"tipo": "scorciatoia_gioco", "profilo": "g1", "id": "s0"})[0] == 200
        assert len(premuti) == 1
        assert _chiama(base, "/api/azione", {"tipo": "scorciatoia_gioco", "profilo": "g0", "id": "s0"})[0] == 400
        # un errore non cambia niente
        male = dict(corpo, automazioni=[{"nome": "x", "quando": {"tipo": "boh"}, "azione": "f5"}], profili_gioco=[])
        assert _chiama(base, "/api/pc/automazioni", male, token="pc-prova")[0] == 400
        assert len(srv.cfg["profili_gioco"]) == 2
        srv.campionatore.storico = storico_gioco.Storico(tmp_path / "p.json")
        assert _chiama(base, "/api/pc/gioco/segno", {"testo": "prova"}, token="pc-prova")[0] == 200
        t = srv.campionatore.storico.segni[0]["t"]
        assert _chiama(base, f"/api/pc/gioco/confronto?t={t}", token="pc-prova") == (200, {"giochi": []})
    finally:
        pannello.premi = veri
        srv.shutdown()


@solo_windows
def test_campionatore_spegnimento_e_risveglio(tmp_path):
    import pannello
    pannello.REGISTRO = tmp_path / "log"
    c = pannello.Campionatore()
    c.storico = storico_gioco.Storico(tmp_path / "p.json")
    eventi = []
    c.automi = automazioni.Motore(lambda: [], lambda r: None)
    c.automi.dopo_sospensione = lambda: eventi.append("risveglio")
    c.profilo_gioco = lambda g: "g7"
    c.gioco.min_durata = 20
    for i in range(30):
        d = _campione(i + 1)
        c._gioco_e_automazioni(d)
    assert d["gioco"] == dict(FC, profilo="g7")
    c.avvisa("sospensione")
    assert len(c.storico.partite) == 1    # la partita in corso è salva
    c.avvisa("acceso")
    c.avvisa("acceso")                    # Windows manda due messaggi
    assert eventi == ["risveglio"]
    c.avvisa("spegnimento")
    c.avvisa("acceso")                    # spegnimento annullato: non è un risveglio
    assert eventi == ["risveglio"] and len(c.storico.partite) == 1


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
