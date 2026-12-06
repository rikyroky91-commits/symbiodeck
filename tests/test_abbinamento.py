"""Abbinamento del tablet (dal 2026-12-06): col cavo USB la chiave arriva da sola, in Wi-Fi solo dopo "Consenti" sul
PC. Su Windows (il pannello usa le API di Windows): python tests/test_abbinamento.py"""
import json
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parent / "server"))

import pannello  # noqa: E402

pannello.REGISTRO = Path(tempfile.gettempdir()) / "pannello-prove.log"
pannello.salva_config = lambda cfg: None           # non toccare il config.json vero
pannello.schede_per_tablet = lambda ip: []         # niente PowerShell per il Wake-on-LAN
A = pannello.Abbinamento
CFG = {"token": "tablet-prova", "token_pc": "pc-prova", "app": [], "scorciatoie": [], "abbinato": False}


def _server():
    srv = pannello.ThreadingHTTPServer(("127.0.0.1", 0), pannello.Gestore)
    srv.daemon_threads = True
    srv.cfg, srv.campionatore, srv.tablet, srv.jarvis = dict(CFG), pannello.Campionatore(), {}, False
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _chiama(base, percorso, corpo=None, token="pc-prova"):
    dati = json.dumps(corpo).encode() if corpo is not None else None
    r = urllib.request.Request(base + percorso, data=dati, method="POST" if dati is not None else "GET",
                               headers={"X-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as risposta:
            return risposta.status, json.loads(risposta.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_wifi_senza_consenso_niente_chiave():
    A.chiudi()
    assert "token" not in A.risposta_rete(CFG, "192.168.1.50"), "abbinamento chiuso: mai la chiave"
    assert A.in_attesa() == [], "abbinamento chiuso: nessuna richiesta"
    A.apri()
    r = A.risposta_rete(CFG, "192.168.1.50")
    assert "token" not in r and r["pannello"] == 1 and r["porta"] == pannello.PORTA, r
    assert [x["ip"] for x in A.in_attesa()] == ["192.168.1.50"], A.in_attesa()


def test_consenti_e_rifiuta():
    A.apri()
    A.risposta_rete(CFG, "192.168.1.50")
    A.risposta_rete(CFG, "192.168.1.51")
    assert A.decidi("192.168.1.50", True)
    assert A.risposta_rete(CFG, "192.168.1.50").get("token") == "tablet-prova", "consentito: riceve la chiave"
    assert "token" not in A.risposta_rete(CFG, "192.168.1.51"), "l'altro dispositivo aspetta ancora"
    assert A.decidi("192.168.1.51", False)
    assert "token" not in A.risposta_rete(CFG, "192.168.1.51"), "rifiutato: niente chiave"
    assert A.in_attesa() == [], "decise entrambe: nessuna richiesta in attesa"
    assert not A.decidi("192.168.1.51", True), "una richiesta già decisa non si cambia"
    assert not A.decidi("10.0.0.9", True), "richiesta che non c'è"


def test_scadenze_e_limiti():
    A.apri()
    A.risposta_rete(CFG, "192.168.1.60")
    A._richieste["192.168.1.60"]["t"] -= A.ATTESA + 1      # il tablet ha smesso di chiedere
    assert A.in_attesa() == [], "richiesta scaduta"
    assert not A.decidi("192.168.1.60", True)
    for i in range(A.MAX_RICHIESTE + 5):
        A.risposta_rete(CFG, f"192.168.2.{i}")
    assert len(A.in_attesa()) == A.MAX_RICHIESTE, "al massimo MAX_RICHIESTE"
    A.decidi("192.168.2.0", True)
    A._richieste["192.168.2.0"]["deciso"] -= A.VALE_CONSENSO + 1
    assert "token" not in A.risposta_rete(CFG, "192.168.2.0"), "consenso scaduto: si ricomincia"
    A.chiudi()
    assert A.in_attesa() == [] and not A.decidi("192.168.2.1", True), "chiudere toglie le richieste"
    A.apri()
    A.risposta_rete(CFG, "192.168.1.70")
    A._fino = time.time() - 1                               # abbinamento scaduto da solo
    assert not A.decidi("192.168.1.70", True), "dopo la scadenza non si consente più"
    assert "token" not in A.risposta_rete(CFG, "192.168.1.70")


def test_indirizzi_http():
    srv, base = _server()
    srv.cfg["abbinato"] = True    # un tablet c'è già: la sua chiave non chiude l'abbinamento (vedi Gestore.livello)
    try:
        A.apri()
        A.risposta_rete(CFG, "192.168.1.80")
        codice, s = _chiama(base, "/api/pc/stato")
        assert codice == 200 and [r["ip"] for r in s["richieste_tablet"]] == ["192.168.1.80"], (codice, s)
        codice, _ = _chiama(base, "/api/pc/abbina/consenti", {"ip": "192.168.1.80", "ok": True}, token="tablet-prova")
        assert codice != 200, "solo il PC può consentire, non un tablet"
        codice, _ = _chiama(base, "/api/pc/abbina/consenti", {"ip": "192.168.1.80", "ok": True}, token="")
        assert codice == 401
        codice, r = _chiama(base, "/api/pc/abbina/consenti", {"ip": "192.168.1.80", "ok": True})
        assert codice == 200 and r["richieste_tablet"] == [], (codice, r)
        codice, r = _chiama(base, "/api/pc/abbina/consenti", {"ip": "192.168.1.99", "ok": True})
        assert codice == 409 and "errore" in r, (codice, r)
        # col cavo USB (127.0.0.1) la chiave arriva da sola, come prima
        codice, r = _chiama(base, "/api/abbina", token="")
        assert codice == 200 and r.get("token") == "tablet-prova", (codice, r)
        A.chiudi()
        codice, r = _chiama(base, "/api/abbina", token="")
        assert codice == 403 and "token" not in r, (codice, r)
    finally:
        A.chiudi()
        srv.shutdown()


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
