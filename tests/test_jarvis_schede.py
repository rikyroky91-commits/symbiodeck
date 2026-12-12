"""Schede di dati disegnate da Jarvis (schede.py, mostra_scheda, dal 2026-12-11): schema chiuso, tagli, immagini
solo dal PC, eventi per tablet e visore. Senza Jarvis vero: python tests/test_jarvis_schede.py"""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from jarvis import schede  # noqa: E402
from jarvis.principale import Jarvis  # noqa: E402


def _errore(scheda, leggibile=None):
    try:
        schede.valida(scheda, leggibile)
    except (ValueError, PermissionError) as e:
        return str(e)
    return None


def test_scheda_completa():
    s = schede.valida({"titolo": "Schede video", "blocchi": [
        {"tipo": "testo", "testo": "Ecco il confronto.\nRiga due"},
        {"tipo": "valori", "voci": [{"nome": "CPU", "valore": "62 °C"}, {"nome": "GPU", "valore": 71}]},
        {"tipo": "tabella", "colonne": ["Modello", "VRAM"], "righe": [["RTX 5070", "12 GB"], ["RX 9070"]]},
        {"tipo": "elenco", "voci": ["uno", "", "due"]},
        {"tipo": "barre", "voci": [{"nome": "Cyberpunk", "valore": "87,5"}, {"nome": "Doom", "valore": 140}],
         "unita": "fps"},
        {"tipo": "immagine", "percorso": "C:\\Users\\r\\foto.jpg", "didascalia": "la scheda"}]},
        leggibile=lambda p: None)
    b = s["blocchi"]
    assert s["titolo"] == "Schede video" and s["dove"] == "auto" and s["id"] >= 1
    assert b[0]["testo"] == "Ecco il confronto. Riga due"            # niente a capo
    assert b[1]["voci"][1]["valore"] == "71"
    assert b[2]["righe"][1] == ["RX 9070", ""]                         # righe corte completate
    assert b[3]["voci"] == ["uno", "due"]
    assert b[4]["voci"][0]["valore"] == 87.5
    assert b[5]["percorso"].endswith("foto.jpg")


def test_tagli():
    s = schede.valida({"titolo": "x" * 200, "blocchi": [
        {"tipo": "tabella", "colonne": [f"c{i}" for i in range(10)], "righe": [[str(i)] * 10 for i in range(50)]},
        {"tipo": "elenco", "voci": [f"voce {i}" for i in range(40)]},
        {"tipo": "testo", "testo": "a" * 2000}]})
    t = s["blocchi"][0]
    assert len(s["titolo"]) == 80 and s["titolo"].endswith("…")
    assert len(t["colonne"]) == 6 and len(t["righe"]) == 20 and all(len(r) == 6 for r in t["righe"])
    assert len(s["blocchi"][1]["voci"]) == 12 and len(s["blocchi"][2]["testo"]) == 600


def test_rifiuti_con_messaggio_utile():
    assert "blocchi" in _errore({"titolo": "x"})
    assert "troppi blocchi" in _errore({"blocchi": [{"tipo": "testo", "testo": "a"}] * 7})
    assert "sconosciuto" in _errore({"blocchi": [{"tipo": "html", "html": "<script>"}]})
    assert "non numerico" in _errore({"blocchi": [{"tipo": "barre", "voci": [{"nome": "a", "valore": "tanti"}]}]})
    assert "non numerico" in _errore({"blocchi": [{"tipo": "barre", "voci": [{"nome": "a", "valore": "nan"}]}]})
    assert "dove" in _errore({"blocchi": [{"tipo": "testo", "testo": "a"}], "dove": "ovunque"})
    assert _errore("non è un oggetto")


def test_immagine_solo_se_leggibile():
    def leggibile(p):
        if "Windows" in p:
            raise PermissionError("cartella di sistema")
    assert "sistema" in _errore({"blocchi": [{"tipo": "immagine", "percorso": "C:\\Windows\\x.png"}]}, leggibile)
    assert _errore({"blocchi": [{"tipo": "immagine", "percorso": ""}]}, leggibile)


def test_testo_resta_testo():
    s = schede.valida({"titolo": "<b>ciao</b>", "blocchi": [{"tipo": "testo", "testo": "<img src=x onerror=1>"}]})
    assert s["titolo"] == "<b>ciao</b>"      # è il disegno (textContent, canvas, Compose) a mostrarlo come testo
    assert set(s["blocchi"][0]) == {"tipo", "testo"}


def test_ultime_schede_e_chiusura():
    e = schede.Schede(tenute=3)
    for i in range(5):
        e.aggiungi({"id": i, "t": 1e12})
    assert [s["id"] for s in e.elenco] == [2, 3, 4]
    assert e.chiudi(3) and not e.chiudi(99) and [s["id"] for s in e.elenco] == [2, 4]
    assert e.chiudi(None) and e.elenco == []


def _jarvis(visori=0):
    j = Jarvis.__new__(Jarvis)
    j.eventi = []
    j.evento = lambda **d: j.eventi.append(d)
    j.visori = visori
    return j


def test_mostra_scheda_manda_l_evento():
    j = _jarvis(visori=1)
    r = Jarvis.mostra_scheda(j, {"titolo": "Disco", "blocchi": [{"tipo": "valori", "voci": [
        {"nome": "C:", "valore": "120 GB liberi"}]}]})
    assert r["ok"] and "tablet e visore" in r["messaggio"]
    assert j.eventi[-1]["scheda"]["titolo"] == "Disco"
    assert j._schede().recenti()[0]["id"] == r["id"]
    assert Jarvis.chiudi_scheda(j, r["id"]) and j.eventi[-1] == {"scheda_chiusa": {"id": r["id"]}}


def test_mostra_scheda_sbagliata_spiega_cosa_correggere():
    j = _jarvis()
    r = Jarvis.mostra_scheda(j, {"titolo": "x", "blocchi": [{"tipo": "grafico3d"}]})
    assert not r["ok"] and "Scheda non valida" in r["messaggio"] and not j.eventi


def test_strumento_mcp_c_e():
    finti = {"mcp": types.ModuleType("mcp"), "mcp.server": types.ModuleType("mcp.server"),
             "mcp.server.mcpserver": types.SimpleNamespace(
                 MCPServer=lambda *a, **k: types.SimpleNamespace(tool=lambda: (lambda f: f)), Image=object)}
    from unittest import mock
    with mock.patch.dict(sys.modules, finti):
        sys.modules.pop("jarvis.visore_mcp", None)
        from jarvis import visore_mcp
        mandati = []
        with mock.patch.object(visore_mcp, "_visore", lambda corpo, percorso="": mandati.append((corpo, percorso)) or "ok"):
            assert visore_mcp.mostra_scheda("T", [{"tipo": "testo", "testo": "a"}]) == "ok"
        assert mandati == [({"titolo": "T", "blocchi": [{"tipo": "testo", "testo": "a"}], "dove": "auto"},
                            "/jarvis/interno/scheda")]
        sys.modules.pop("jarvis.visore_mcp", None)


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
