"""Gesti davanti al tablet nel pannello (2026-11-30): indirizzi HTTP, impostazioni controllate come le scorciatoie,
fotogrammi dal tablet, la parte "gesti" nel flusso e le azioni (scorciatoia o Jarvis). Riconoscitore finto, niente
MediaPipe. Su Windows (il pannello usa le API di Windows): python tests/test_pannello_gesti.py"""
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
sys.path.insert(0, str(QUI))
from test_gesti import JPEG, RiconoscitoreFinto, mano  # noqa: E402

TABLET, PC = "tablet-prova", "pc-prova"


def _server():
    import casa
    import gesti
    import pannello
    pannello.REGISTRO = Path(tempfile.gettempdir()) / "pannello-prove.log"
    pannello.salva_config = lambda cfg: None           # non toccare il config.json vero
    cfg = {"token": TABLET, "token_pc": PC, "app": [], "scorciatoie": [], "abbinato": True}
    srv = pannello.ThreadingHTTPServer(("127.0.0.1", 0), pannello.Gestore)
    srv.daemon_threads = True
    srv.cfg, srv.campionatore, srv.tablet, srv.jarvis = cfg, pannello.Campionatore(), {}, False
    srv.casa = casa.Casa(Path(tempfile.mkdtemp()), log=lambda *a: None)
    srv.eseguiti = []
    srv.gesti = gesti.Gesti(cfg, pannello.salva_config, lambda *a: None, valida=pannello.valida_scorciatoia,
                            esegui=lambda n, a: srv.eseguiti.append((n, a)), avvisa=srv.campionatore.gesto_visto,
                            riconoscitore=RiconoscitoreFinto(risposte=[{"mani": mano("Open_Palm")}] * 50))
    srv.campionatore.gesti = srv.gesti
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return pannello, srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _chiama(base, percorso, corpo=None, token=TABLET, grezzo=None):
    dati = grezzo if grezzo is not None else (json.dumps(corpo).encode() if corpo is not None else None)
    r = urllib.request.Request(base + percorso, data=dati, method="POST" if dati is not None else "GET",
                               headers={"X-Token": token, "Content-Type": "image/jpeg" if grezzo else "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as risposta:
            return risposta.status, json.loads(risposta.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_impostazioni_e_flusso():
    pannello, srv, base = _server()
    try:
        codice, s = _chiama(base, "/api/gesti", token=PC)
        assert codice == 200 and s["imp"]["attivi"] is False and "Open_Palm" in s["nomi"]
        assert srv.campionatore._sentinella() is None or "gesti" not in (srv.campionatore._sentinella() or {})
        codice, r = _chiama(base, "/api/gesti/impostazioni", {"attivi": True, "azioni": {"Victory": "CTRL+Shift+M; attendi 200"}},
                            token=PC)
        assert codice == 200 and r["imp"]["attivi"] and r["imp"]["azioni"]["Victory"] == "ctrl+shift+m; attendi 200"
        assert srv.cfg["gesti"]["attivi"] is True
        codice, r = _chiama(base, "/api/gesti/impostazioni", {"azioni": {"Victory": "tasto_inventato"}})
        assert codice == 400 and "sconosciuto" in r["errore"]
        codice, r = _chiama(base, "/api/gesti/impostazioni", {"azioni": {"ILoveYou": "alexa:compra il latte"}})
        assert codice == 400                                   # gli acquisti non passano neanche da qui
        # nella parte "sentinella" del flusso, accanto alle impostazioni della sentinella
        srv.campionatore.sentinella = type("S", (), {"per_flusso": lambda self: {"imp": {}}})()
        assert srv.campionatore._sentinella() == {"imp": {}, "gesti": {"attivi": True}}
    finally:
        srv.shutdown()


def test_fotogrammi_dal_tablet_e_azione():
    pannello, srv, base = _server()
    try:
        srv.gesti.cambia_impostazioni({"attivi": True})
        assert _chiama(base, "/api/gesti/fotogramma?rot=90&davanti=1", grezzo=b"non un jpeg")[0] == 400
        assert _chiama(base, "/api/gesti/fotogramma", grezzo=JPEG, token="sbagliato")[0] == 401
        for _ in range(16):                      # mano aperta ferma per più di 1 s
            codice, r = _chiama(base, "/api/gesti/fotogramma?rot=90&davanti=1", grezzo=JPEG)
            assert codice == 200 and r["attivi"] is True
            time.sleep(0.09)
        fine = time.time() + 3
        while not srv.eseguiti and time.time() < fine:
            time.sleep(0.02)
        assert srv.eseguiti == [("Open_Palm", "jarvis:ascolta")], srv.eseguiti
        assert srv.gesti.riconoscitore.visti[0][1] == 90
        assert srv.campionatore.gesto["nome"] == "Open_Palm"        # il tablet lo fa vedere
        assert _chiama(base, "/api/gesti/fotogramma", grezzo=JPEG)[1]["mano"] is True
    finally:
        srv.shutdown()



def test_token_sbagliato_con_corpo_grande_riceve_401():
    """Il corpo di una richiesta respinta si legge prima di rispondere: senza, su Windows circa una volta su tre il
    client riceveva «connessione interrotta» invece del 401 (2026-12-16)."""
    pannello, srv, base = _server()
    try:
        for _ in range(20):
            assert _chiama(base, "/api/gesti/fotogramma", grezzo=b"x" * 200_000, token="sbagliato")[0] == 401
    finally:
        srv.shutdown()

def test_passi_jarvis_e_davanti():
    import pannello
    chiamate, davanti, aperte = [], [], []
    vecchie = pannello.a_jarvis, pannello.porta_davanti
    pannello.a_jarvis = lambda cfg, percorso, corpo, chi="": chiamate.append((percorso, corpo))
    pannello.porta_davanti = lambda nome: davanti.append(nome) or nome == "Claude"
    cfg = {"app": [{"id": "a0", "nome": "Discord", "target": "x"}]}
    pannello.os.startfile = aperte.append if not hasattr(pannello.os, "startfile") else pannello.os.startfile
    try:
        pannello.esegui_sequenza(cfg, None, "jarvis:ascolta; jarvis:sì; jarvis:no; jarvis:zitto; jarvis:rapporto")
        assert chiamate == [("/jarvis/tocca", {}), ("/jarvis/risposta", {"si": True}), ("/jarvis/risposta", {"si": False}),
                            ("/jarvis/taci", {}), ("/jarvis/rapporto", {})]
        pannello.esegui_sequenza(cfg, None, "davanti:Claude")
        assert davanti == ["Claude"]
        try:   # né aperta né nella griglia
            pannello.esegui_sequenza(cfg, None, "davanti:Blender")
        except ValueError as e:
            assert "Blender" in str(e)
        else:
            raise AssertionError("Blender non c'è")
        try:
            pannello.esegui_sequenza({"jarvis": False}, None, "jarvis:ascolta")
        except ValueError:
            pass
        else:
            raise AssertionError("Jarvis spento: niente")
    finally:
        pannello.a_jarvis, pannello.porta_davanti = vecchie


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f) and f.__module__ == "__main__":
            f()
            print("ok", nome)
