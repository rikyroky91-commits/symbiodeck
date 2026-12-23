"""Prove degli indirizzi HTTP nuovi del pannello (dal 2026-11-29): Casa (Alexa finto), scorciatoie a più passi e
schede per accendere il PC dal tablet. Su Windows (il pannello usa le API di Windows): python tests/test_pannello_casa.py"""
import json
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parent / "server"))
sys.path.insert(0, str(QUI))
from test_casa import AlexaFinto  # noqa: E402


def _server():
    import casa
    import pannello
    pannello.REGISTRO = Path(tempfile.gettempdir()) / "pannello-prove.log"
    pannello.salva_config = lambda cfg: None           # non toccare il config.json vero
    cfg = {"token": "tablet-prova", "token_pc": "pc-prova", "app": [{"id": "a0", "nome": "Steam", "target": "steam://open"}],
           "scorciatoie": [], "abbinato": True}
    srv = pannello.ThreadingHTTPServer(("127.0.0.1", 0), pannello.Gestore)
    srv.daemon_threads = True
    srv.cfg, srv.campionatore, srv.tablet, srv.jarvis = cfg, pannello.Campionatore(), {}, False
    srv.alexa = AlexaFinto()
    srv.casa = casa.Casa(Path(tempfile.mkdtemp()), log=lambda *a: None, alexa=srv.alexa)
    srv.casa.installata = lambda: True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return pannello, srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _chiama(base, percorso, corpo=None, token="tablet-prova"):
    dati = json.dumps(corpo).encode() if corpo is not None else None
    r = urllib.request.Request(base + percorso, data=dati, method="POST" if dati is not None else "GET",
                               headers={"X-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as risposta:
            return risposta.status, json.loads(risposta.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_casa_dal_tablet_e_dalle_impostazioni():
    pannello, srv, base = _server()
    try:
        codice, c = _chiama(base, "/api/config")
        assert codice == 200 and isinstance(c["wol"], list)
        assert c["casa"]["pronta"] is False and [p["id"] for p in c["casa"]["pulsanti"]] == ["c0", "c1", "c2"]
        codice, d = _chiama(base, "/api/casa", {"comando": "spegni la tv"})
        assert codice == 400 and "non è collegata" in d["errore"]
        # l'accesso solo dalle impostazioni (chiave del PC), mai dal tablet
        assert _chiama(base, "/api/pc/casa/accedi", {"email": "io@esempio.it", "password": "pw", "codice": "123456"})[0] == 404
        codice, s = _chiama(base, "/api/pc/casa/accedi", {"email": "io@esempio.it", "password": "pw", "codice": "123456"},
                            token="pc-prova")
        assert codice == 200 and s["collegata"]
        assert _chiama(base, "/api/casa", {"id": "c2", "da": "tablet"}) == (200, {"ok": True, "comando": "spegni la tv",
                                                                               "echo": "Echo Dot soggiorno"})
        assert _chiama(base, "/api/azione", {"tipo": "casa", "comando": "accendi le luci"})[0] == 200
        assert _chiama(base, "/api/casa", {"comando": "compra le pile"})[0] == 400
        assert [x[1] for x in srv.alexa.comandi] == ["spegni la tv", "accendi le luci"]
        codice, c = _chiama(base, "/api/config", {"casa": [{"nome": "Soggiorno", "comando": "accendi le luci del soggiorno"}]})
        assert codice == 200 and c["casa"]["pulsanti"][0]["comando"] == "accendi le luci del soggiorno"
        assert _chiama(base, "/api/config", {"casa": [{"nome": "x", "comando": "sblocca la porta"}]})[0] == 400
        # il resto di Alexa (dal 2026-11-29): liste, routine, musica dal tablet e da Jarvis
        assert _chiama(base, "/api/casa/azione", {"azione": "aggiungi", "cosa": "latte"})[1]["aggiunto"] == "latte"
        assert _chiama(base, "/api/casa/azione", {"azione": "lista"})[1]["elementi"] == ["pane", "latte"]
        assert _chiama(base, "/api/casa/azione", {"azione": "routine", "nome": "apri il garage"})[0] == 400
        assert _chiama(base, "/api/casa/azione", {"azione": "boh"})[0] == 400
        assert _chiama(base, "/api/casa/azione", {"azione": "lista"}, token="sbagliato")[0] == 401
        # accesso in due passi: il codice per SMS dopo la password, solo dal PC
        codice, s = _chiama(base, "/api/pc/casa/accedi", {"email": "sms@esempio.it", "password": "pw"}, token="pc-prova")
        assert codice == 200 and s["serve_codice"]
        assert _chiama(base, "/api/pc/casa/codice", {"codice": "123456"})[0] == 404
        codice, s = _chiama(base, "/api/pc/casa/codice", {"codice": "123456"}, token="pc-prova")
        assert codice == 200 and s["collegata"] and not s.get("serve_codice")
        codice, st = _chiama(base, "/api/casa")
        # "compra" non è mai arrivato ad Alexa: l'ultimo comando resta quello di prima
        assert codice == 200 and st["collegata"] and st["ultimo"]["comando"] == "accendi le luci" and st["ultimo"]["ok"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_scorciatoie_a_piu_passi():
    pannello, srv, base = _server()
    premuti, scritti, aperti = [], [], []
    vero_premi, pannello.premi = pannello.premi, premuti.append
    from jarvis import tastiera
    vero_scrivi, tastiera.scrivi = tastiera.scrivi, scritti.append
    vero_os = pannello.os.startfile if hasattr(pannello.os, "startfile") else None
    pannello.os.startfile = aperti.append
    # i PC Windows di GitHub girano da amministratore: lì apri() passerebbe da Esplora risorse e non da startfile
    vero_elevato, pannello.avvio_normale.elevato = pannello.avvio_normale.elevato, lambda: False
    try:
        codice, c = _chiama(base, "/api/config", {"scorciatoie": [
            {"nome": "Gioco", "tasti": "WIN+D; attendi 100; apri:steam; Scrivi:Ciao Leo; alexa:spegni le luci"}]})
        assert codice == 200 and c["scorciatoie"][0]["tasti"] == "win+d; attendi 100; apri:steam; Scrivi:Ciao Leo; alexa:spegni le luci"
        # Alexa non collegata: la sequenza si ferma al passo 5 con il motivo
        codice, d = _chiama(base, "/api/azione", {"tipo": "scorciatoia", "id": "s0"})
        assert codice == 400 and d["errore"].startswith("passo 5:")
        assert premuti == [[pannello.VK["win"], pannello.VK["d"]]] and aperti == ["steam://open"] and scritti == ["Ciao Leo"]
        assert _chiama(base, "/api/config", {"scorciatoie": [{"nome": "x", "tasti": "ctrl+c; zzz"}]})[0] == 400
        assert _chiama(base, "/api/pc/prova", {"tasti": "ctrl+c; attendi 20s"}, token="pc-prova")[0] == 400
    finally:
        pannello.premi, tastiera.scrivi = vero_premi, vero_scrivi
        pannello.avvio_normale.elevato = vero_elevato
        if vero_os:
            pannello.os.startfile = vero_os
        srv.shutdown()
        srv.server_close()


def test_schede_per_accendere_il_pc():
    pannello, srv, base = _server()
    try:
        r = pannello.Abbinamento.risposta(srv.cfg, con_chiave=False, ip_tablet="127.0.0.1")
        assert isinstance(r["wol"], list) and "token" not in r
        for s in r["wol"]:
            assert set(s) == {"mac", "broadcast", "wifi"}
        assert len(json.dumps(r).encode()) < 1024          # il tablet legge la risposta UDP in 1024 byte
        codice, d = _chiama(base, "/api/pc/risveglio", token="pc-prova")
        assert codice == 200 and isinstance(d["schede"], list)
        assert _chiama(base, "/api/pc/risveglio")[0] == 404        # dal tablet no
    finally:
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
