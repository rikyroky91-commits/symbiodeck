"""Prove dell'HTTPS di Jarvis XR (2026-11-24): certificato fatto in casa, server TLS con la stretta di mano nel thread,
inoltro di /jarvis/* a Jarvis (risposte, eventi in diretta, video a pezzi). python -m pytest tests/test_xr_https.py"""
import contextlib
import ctypes
import http.client
import json
import ssl
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
pytest.importorskip("cryptography")
import xr_https  # noqa: E402


def _pannello():
    """pannello.py usa Windows già all'import: qui con user32 finto, solo per prendere il gestore HTTP."""
    # su Windows niente finto: con windll finto il thread di RivaTuner legge da un MagicMock e va in ricorsione
    with contextlib.ExitStack() as finti:
        if sys.platform != "win32":
            finti.enter_context(mock.patch.object(ctypes, "windll", mock.MagicMock(), create=True))
            finti.enter_context(mock.patch.object(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, create=True))
        sys.modules.pop("pannello", None)
        import pannello
    pannello.REGISTRO = Path(tempfile.gettempdir()) / "pannello-prove.log"   # non il registro vero del pannello
    return pannello


def test_certificato_e_rinnovo():
    d = Path(tempfile.mkdtemp())
    crt, key = xr_https.certificato(["192.168.1.50"], d)
    from cryptography import x509
    c = x509.load_pem_x509_certificate(crt.read_bytes())
    alt = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "192.168.1.50" in [str(i) for i in alt.get_values_for_type(x509.IPAddress)]
    prima = crt.read_bytes()
    xr_https.certificato(["192.168.1.50"], d)
    assert crt.read_bytes() == prima                       # stessi indirizzi: stesso certificato
    xr_https.certificato(["192.168.1.77"], d)
    assert crt.read_bytes() != prima                       # IP cambiato: rifatto


def test_certificato_rinnovo_scadenza_e_scope_ipv6():
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.x509.oid import NameOID
    d = Path(tempfile.mkdtemp())
    crt, key = xr_https.certificato(["fe80::1%eth0", "non-valido", "192.168.1.50"], d)
    imp_prima = xr_https.impronta(d)
    # crea un certificato quasi scaduto (tra 5 giorni) con la stessa chiave: deve rigenerarlo mantenendo l'impronta
    chiave = serialization.load_pem_private_key(key.read_bytes(), password=None)
    ora = datetime.datetime.now(datetime.timezone.utc)
    vecchio = (x509.CertificateBuilder()
               .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "x")]))
               .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "x")]))
               .public_key(chiave.public_key())
               .serial_number(x509.random_serial_number())
               .not_valid_before(ora - datetime.timedelta(days=380))
               .not_valid_after(ora + datetime.timedelta(days=5))
               .sign(chiave, hashes.SHA256()))
    crt.write_bytes(vecchio.public_bytes(serialization.Encoding.PEM))
    xr_https.certificato(["fe80::1%eth0", "non-valido", "192.168.1.50"], d)
    assert xr_https.impronta(d) == imp_prima
    nuovo = x509.load_pem_x509_certificate(crt.read_bytes())
    assert nuovo.not_valid_after_utc > ora + datetime.timedelta(days=300)


class _JarvisFinto(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/jarvis/flusso"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.close_connection = True   # come Jarvis: il flusso finisce quando si chiude
            for i in range(3):
                self.wfile.write(f"data: {json.dumps({'n': i, 'token': self.headers.get('X-Token')})}\n\n".encode())
                self.wfile.flush()
                time.sleep(0.15)
            return
        if self.path.startswith("/jarvis/file/dati"):
            dati = bytes(range(256)) * 4
            self.send_response(206)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Range", f"bytes 10-19/{len(dati)}")
            self.send_header("Content-Length", "10")
            self.end_headers()
            self.wfile.write(dati[10:20] if self.headers.get("Range") == "bytes=10-19" else b"sbagliato!")
            return
        corpo = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    risposta_domanda = "Consenti"
    domande = []

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        if self.path == "/jarvis/domanda":
            d = json.loads(self.rfile.read(n))
            _JarvisFinto.domande.append((d, self.headers.get("X-Token")))
            corpo = json.dumps({"risposta": _JarvisFinto.risposta_domanda}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
            return
        corpo = json.dumps({"ricevuto": len(self.rfile.read(n)), "tipo": self.headers.get("Content-Type")}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


def test_https_e_inoltro_a_jarvis():
    p = _pannello()
    jarvis = ThreadingHTTPServer(("127.0.0.1", 0), _JarvisFinto)
    threading.Thread(target=jarvis.serve_forever, daemon=True).start()
    srv = p.ServerUnico(("127.0.0.1", 0), p.Gestore)
    srv.daemon_threads = True
    xr_https.avvolgi(srv, xr_https.contesto(["127.0.0.1"], Path(tempfile.mkdtemp())))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    porta = srv.server_address[1]
    nessun_controllo = ssl._create_unverified_context()   # come il visore dopo "Procedi"
    with mock.patch.object(p, "PORTA_JARVIS", jarvis.server_address[1]):
        # un client che si collega e non fa la stretta di mano non blocca gli altri
        import socket
        lento = socket.create_connection(("127.0.0.1", porta))
        c = http.client.HTTPSConnection("127.0.0.1", porta, context=nessun_controllo, timeout=10)
        c.request("GET", "/jarvis/stato", headers={"X-Token": "k"})
        r = c.getresponse()
        assert r.status == 200 and json.loads(r.read()) == {"ok": True}
        # eventi in diretta: arrivano man mano, non tutti alla fine
        c = http.client.HTTPSConnection("127.0.0.1", porta, context=nessun_controllo, timeout=10)
        c.request("GET", "/jarvis/flusso?xr=1", headers={"X-Token": "chiave"})
        r = c.getresponse()
        t0 = time.time()
        primo = r.readline()
        assert b'"n": 0' in primo and b'"token": "chiave"' in primo and time.time() - t0 < 0.3
        resto = r.read()
        assert b'"n": 2' in resto
        # POST con un corpo binario (la voce del visore)
        c = http.client.HTTPSConnection("127.0.0.1", porta, context=nessun_controllo, timeout=10)
        c.request("POST", "/jarvis/voce", body=b"\x00" * 32000, headers={"X-Token": "k", "Content-Type": "application/octet-stream"})
        assert json.loads(c.getresponse().read()) == {"ricevuto": 32000, "tipo": "application/octet-stream"}
        # video a pezzi
        c = http.client.HTTPSConnection("127.0.0.1", porta, context=nessun_controllo, timeout=10)
        c.request("GET", "/jarvis/file/dati?percorso=x", headers={"X-Token": "k", "Range": "bytes=10-19"})
        r = c.getresponse()
        assert r.status == 206 and r.getheader("Content-Range") == "bytes 10-19/1024" and r.read() == bytes(range(10, 20))
        lento.close()
    with mock.patch.object(p, "PORTA_JARVIS", 1):   # Jarvis spento
        c = http.client.HTTPSConnection("127.0.0.1", porta, context=nessun_controllo, timeout=10)
        c.request("GET", "/jarvis/stato")
        assert c.getresponse().status == 502
    srv.shutdown()
    jarvis.shutdown()


def test_abbinamento_del_visore_e_pagina_corta():
    p = _pannello()
    jarvis = ThreadingHTTPServer(("127.0.0.1", 0), _JarvisFinto)
    threading.Thread(target=jarvis.serve_forever, daemon=True).start()
    srv = p.ServerUnico(("127.0.0.1", 0), p.Gestore)
    srv.daemon_threads = True
    srv.cfg = {"token": "chiave-del-pannello", "token_pc": "chiave-pc", "abbinato": True}
    srv.xr = True
    xr_https.avvolgi(srv, xr_https.contesto(["127.0.0.1"], Path(tempfile.mkdtemp())))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    porta = srv.server_address[1]
    ctx = ssl._create_unverified_context()

    def chiama(metodo, percorso, corpo=None, intestazioni=None):
        c = http.client.HTTPSConnection("127.0.0.1", porta, context=ctx, timeout=10)
        c.request(metodo, percorso, body=corpo, headers=intestazioni or {})
        r = c.getresponse()
        return r.status, r.read()
    p.AbbinaVisore._richieste.clear(); p.AbbinaVisore._quando.clear()
    with mock.patch.object(p, "PORTA_JARVIS", jarvis.server_address[1]):
        stato, pagina = chiama("GET", "/")
        assert stato == 200 and b"Jarvis XR" in pagina                    # l'indirizzo nudo apre la pagina del visore
        stato, r = chiama("POST", "/api/xr/abbina")
        r = json.loads(r)
        assert stato == 200 and len(r["codice"]) == 4 and "token" not in r
        for _ in range(50):
            e = json.loads(chiama("GET", "/api/xr/abbina?id=" + r["id"])[1])
            if e["stato"] != "attesa":
                break
            time.sleep(0.05)
        assert e["token"] == "chiave-del-pannello"
        domanda, chiave = _JarvisFinto.domande[-1]
        assert " ".join(r["codice"]) in domanda["domanda"] and domanda["opzioni"] == ["Consenti", "Rifiuta"]
        assert chiave == "chiave-del-pannello"
        assert "token" not in json.loads(chiama("GET", "/api/xr/abbina?id=" + r["id"])[1])   # consegnata una volta
        # rifiutato a voce
        _JarvisFinto.risposta_domanda = "no, non lo conosco"
        r = json.loads(chiama("POST", "/api/xr/abbina")[1])
        for _ in range(50):
            e = json.loads(chiama("GET", "/api/xr/abbina?id=" + r["id"])[1])
            if e["stato"] != "attesa":
                break
            time.sleep(0.05)
        assert e["stato"] == "no" and "token" not in e
        # dal PC: serve la chiave del PC, e solo da questo PC
        _JarvisFinto.risposta_domanda = ""
        r = json.loads(chiama("POST", "/api/xr/abbina")[1])
        assert chiama("POST", "/api/xr/consenti", json.dumps({"id": r["id"], "ok": True}),
                      {"X-Token": "chiave-del-pannello", "Content-Type": "application/json"})[0] in (401, 403, 404)
        stato, _ = chiama("POST", "/api/xr/consenti", json.dumps({"id": r["id"], "ok": True}),
                          {"X-Token": "chiave-pc", "Content-Type": "application/json"})
        assert stato == 200 and json.loads(chiama("GET", "/api/xr/abbina?id=" + r["id"])[1])["token"]
    srv.shutdown()
    jarvis.shutdown()



def test_server_https_legge_lo_stato_del_principale():
    """Il tablet in Wi-Fi passa dal server HTTPS: le app più usate (calcolate dopo l'avvio) e le abitudini non gli
    arrivavano perché gli si copiavano pochi attributi una volta sola (2026-12-13)."""
    p = _pannello()
    principale = p.ServerUnico(("127.0.0.1", 0), p.Gestore)
    principale.app_auto, principale.jarvis = [], False
    gemello = p.ServerGemello(("127.0.0.1", 0), p.Gestore)
    gemello.principale = principale
    gemello.xr = True
    try:
        principale.app_auto = [{"id": "u0", "nome": "Path of Exile 2", "target": "steam://rungameid/2694490"}]
        principale.abitudini = object()
        assert gemello.app_auto == principale.app_auto and gemello.abitudini is principale.abitudini
        gemello.jarvis = True                                   # installato dalle impostazioni aperte in HTTPS
        assert principale.jarvis is True and "jarvis" not in vars(gemello)
        assert gemello.xr and not hasattr(principale, "xr")    # "/" è la pagina del visore solo in HTTPS
        with pytest.raises(AttributeError):
            gemello.non_esiste
        assert gemello.server_address != principale.server_address
    finally:
        gemello.server_close()
        principale.server_close()

def test_rimando_da_http_a_https():
    p = _pannello()
    gestore = None

    class Cattura(p.ServerUnico):
        pass
    with mock.patch.object(p, "ServerUnico", lambda indirizzo, classe: Cattura(("127.0.0.1", 0), classe)), \
            mock.patch.object(Cattura, "serve_forever", lambda self: setattr(Cattura, "srv", self)):
        p.rimanda_a_https()
    srv = Cattura.srv
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    c.request("GET", "/", headers={"Host": "192.168.1.50"})
    r = c.getresponse()
    assert r.status == 301 and r.getheader("Location") == "https://192.168.1.50/"
    srv.shutdown()
    del gestore


def test_abbinamento_solo_per_chi_lo_chiede():
    """Un altro dispositivo in rete non riceve la richiesta in corso del visore né può ritirarne la chiave."""
    p = _pannello()
    A = p.AbbinaVisore
    A._richieste.clear(); A._quando.clear()
    cfg = {"token": "chiave-del-pannello"}
    with mock.patch.object(A, "_chiedi_a_jarvis", lambda *a: None):
        quest = A.nuova(cfg, "192.168.1.60")
        assert A.nuova(cfg, "192.168.1.60")["id"] == quest["id"]          # lo stesso visore ritrova la sua
        with pytest.raises(PermissionError):
            A.nuova(cfg, "192.168.1.77")                                    # un altro aspetta il suo turno
        assert A.decidi(quest["id"], True)
        assert A.esito(cfg, quest["id"], "192.168.1.77") == {"stato": "sconosciuta"}   # niente chiave a un altro
        assert A.esito(cfg, quest["id"], "192.168.1.60")["token"] == "chiave-del-pannello"
        assert A.nuova(cfg, "192.168.1.77")["id"] != quest["id"]          # finita quella, tocca all'altro


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
