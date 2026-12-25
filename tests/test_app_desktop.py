"""App desktop Symbiodeck (server/app_desktop.py e web/app.html): browser in modalità app, indirizzo con la chiave
del PC nell'ancora, server avviato se spento, pagina servita dal pannello. python tests/test_app_desktop.py"""
import re
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))
import app_desktop  # noqa: E402


def test_trova_il_browser_per_le_app():
    env = {"ProgramFiles(x86)": r"C:\PF86", "ProgramFiles": r"C:\PF", "LOCALAPPDATA": r"C:\U\AppData\Local"}
    candidati = app_desktop.browser_candidati(env)
    assert "msedge.exe" in candidati[0] and "chrome.exe" in candidati[3], candidati
    solo_chrome = {p for p in candidati if p.endswith("chrome.exe") and "AppData" in p}
    assert app_desktop.trova_browser(env, esiste=lambda p: p in solo_chrome) in solo_chrome
    assert app_desktop.trova_browser(env, esiste=lambda p: False) is None
    assert app_desktop.trova_browser({}, esiste=lambda p: True) is None, "senza cartelle dei programmi niente"


def test_indirizzo_e_comando():
    assert app_desktop.indirizzo("k3y", 47800) == "http://127.0.0.1:47800/app#k3y"
    assert app_desktop.indirizzo("k3y", 47900, "configura") == "http://127.0.0.1:47900/app?scheda=configura#k3y"
    assert app_desktop.indirizzo("k3y", scheda="<script>") == "http://127.0.0.1:47800/app#k3y", "solo schede note"
    cmd = app_desktop.comando("edge.exe", "http://x/app#k")
    assert cmd[0] == "edge.exe" and cmd[1] == "--app=http://x/app#k"


def test_apri_avvia_il_server_e_lancia_la_finestra():
    lanciati, aperti, server = [], [], []
    cmd = app_desktop.apri("pannello", cfg={"token_pc": "pc-chiave", "porta": 47811}, browser="edge.exe",
                           lancia=lanciati.append, apri_url=aperti.append, server=server.append)
    assert server == [47811] and aperti == []
    assert lanciati == [cmd] and cmd[1] == "--app=http://127.0.0.1:47811/app?scheda=pannello#pc-chiave"

    # nessun browser che sappia fare le app: si apre l'indirizzo nel browser predefinito
    app_desktop.trova_browser, vero = (lambda *a, **k: None), app_desktop.trova_browser
    try:
        r = app_desktop.apri(cfg={"token_pc": "x"}, lancia=lanciati.append, apri_url=aperti.append,
                             server=lambda p: True)
    finally:
        app_desktop.trova_browser = vero
    assert aperti == ["http://127.0.0.1:47800/app#x"] and r == aperti[0]


def test_server_spento_si_avvia_e_si_aspetta():
    stato = {"su": False, "avvii": 0}

    def avvia():
        stato["avvii"] += 1
        stato["su"] = True
    assert app_desktop.avvia_server(1, aspetta=1, avvia=avvia, risponde=lambda p: stato["su"]) is True
    assert stato["avvii"] == 1
    assert app_desktop.avvia_server(1, aspetta=1, avvia=avvia, risponde=lambda p: True) is True
    assert stato["avvii"] == 1, "acceso: non si riavvia"
    assert app_desktop.avvia_server(1, aspetta=0.6, avvia=lambda: None, risponde=lambda p: False) is False


def test_config_senza_file_e_argomenti():
    assert app_desktop.leggi_config(Path(tempfile.mkdtemp()) / "manca.json") == {}
    chiamate = []
    vero = app_desktop.apri
    app_desktop.apri = chiamate.append
    try:
        app_desktop.main(["--scheda", "configura"])
        app_desktop.main(["--scheda"])
        app_desktop.main([])
    finally:
        app_desktop.apri = vero
    assert chiamate == ["configura", "", ""]


def test_pagina_dell_app():
    html = (RADICE / "web" / "app.html").read_text(encoding="utf-8")
    for pezzo in ('id="jarvis-posto"', 'data-pagina="pannello"', 'data-pagina="configura"', 'id="maverick"',
                  'id="turbo"', 'src="/app.js"', 'src="/app-guida.js"', 'id="suggerimento"'):
        assert pezzo in html, pezzo
    app = (RADICE / "web" / "app.js").read_text(encoding="utf-8")
    assert "JARVIS_DESKTOP = true" in app
    for pagina in ("/impostazioni", "/configura", "/moduli", "/holodesk", "/automazioni"):
        assert '"' + pagina in app, pagina
    for scheda in app_desktop.SCHEDE:       # ogni scheda che il PC sa aprire esiste nella pagina
        assert 'id="p-' + scheda + '"' in html, scheda
    js = (RADICE / "web" / "jarvis.js").read_text(encoding="utf-8")
    assert 'id="j-maverick"' in js and 'id="j-turbo"' in js
    assert 'cambia("pilota_attivo"' in js, "Maverick è il pilota (pilota_attivo)"
    assert re.search(r'"/app": "app\.html"', (RADICE / "server" / "pannello.py").read_text(encoding="utf-8"))


def test_compila_exe_windows():
    if sys.platform != "win32" or not app_desktop.trova_csc():
        return
    out = Path(tempfile.mkdtemp()) / "Symbiodeck.exe"
    creato = app_desktop.compila_exe(out)
    assert creato == out and out.is_file()
    dati = out.read_bytes()
    assert dati[:2] == b"MZ" and 4096 < len(dati) < 200000


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
