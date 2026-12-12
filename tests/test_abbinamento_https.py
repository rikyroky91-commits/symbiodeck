"""Abbinamento del tablet in Wi-Fi via HTTPS con l'impronta fissata (2026-12-06, idea da PhoneBox): la chiave non passa
più in UDP né in chiaro, tablet e PC mostrano lo stesso codice di 6 cifre, un tablet già abbinato verifica l'impronta
con un HMAC della sua chiave. Gira anche fuori da Windows (pannello con user32 finto, come test_xr_https.py):
python -m pytest tests/test_abbinamento_https.py"""
import contextlib
import ctypes
import hashlib
import hmac
import http.client
import json
import ssl
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
pytest.importorskip("cryptography")
import xr_https  # noqa: E402

NONCE = "nonce-di-prova-0123456789"


def _pannello():
    # su Windows niente finto: con windll finto il thread di RivaTuner legge da un MagicMock e va in ricorsione
    with contextlib.ExitStack() as finti:
        if sys.platform != "win32":
            finti.enter_context(mock.patch.object(ctypes, "windll", mock.MagicMock(), create=True))
            finti.enter_context(mock.patch.object(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, create=True))
        sys.modules.pop("pannello", None)
        import pannello
    pannello.REGISTRO = Path(tempfile.gettempdir()) / "pannello-prove.log"
    pannello.salva_config = lambda cfg: None
    pannello.schede_per_tablet = lambda ip: []
    return pannello


@pytest.fixture
def p():
    pannello = _pannello()
    cartella = Path(tempfile.mkdtemp())
    xr_https.certificato(["127.0.0.1"], cartella)
    pannello.XR.update(attivo=True, porta=47443, impronta=xr_https.impronta(cartella))
    pannello.Abbinamento.chiudi()
    yield pannello, cartella
    pannello.Abbinamento.chiudi()
    pannello.XR.update(attivo=False, porta=0, impronta="")


CFG = {"token": "tablet-prova", "token_pc": "pc-prova", "app": [], "scorciatoie": [], "abbinato": True}


def test_impronta_stabile_se_cambia_ip():
    d = Path(tempfile.mkdtemp())
    xr_https.certificato(["192.168.1.50"], d)
    prima, crt = xr_https.impronta(d), (d / "jarvis-xr.crt").read_bytes()
    assert len(prima) == 64 and int(prima, 16) >= 0
    xr_https.certificato(["192.168.1.77"], d)
    assert (d / "jarvis-xr.crt").read_bytes() != crt, "IP cambiato: certificato rifatto"
    assert xr_https.impronta(d) == prima, "ma la chiave è la stessa: il tablet non va riabbinato"
    assert xr_https.impronta(Path(tempfile.mkdtemp())) == "", "senza certificato niente impronta"


def test_codice_e_firma():
    c = xr_https.codice_controllo("ab" * 32, NONCE)
    assert len(c) == 6 and c.isdigit() and c == xr_https.codice_controllo("ab" * 32, NONCE)
    assert c != xr_https.codice_controllo("cd" * 32, NONCE), "altra impronta, altro codice"
    # valore fisso: lo stesso calcolo è in Sicurezza.java (vedi test_sicurezza_java)
    atteso = int.from_bytes(hashlib.sha256(("ab" * 32 + ":" + NONCE).encode()).digest(), "big") % 1_000_000
    assert c == f"{atteso:06d}"
    f = xr_https.firma_conferma("chiave", NONCE, "ab" * 32)
    assert f == hmac.new(b"chiave", f"symbiodeck:{NONCE}:{'ab' * 32}".encode(), hashlib.sha256).hexdigest()
    assert f != xr_https.firma_conferma("chiave", NONCE, "cd" * 32)


def test_udp_mai_la_chiave_con_https(p):
    pannello, _ = p
    A = pannello.Abbinamento
    A.apri()
    for _ in range(3):
        r = A.risposta_rete(CFG, "192.168.1.50")
        assert "token" not in r and r["impronta"] == pannello.XR["impronta"] and r["https"] == 47443 and r["aperto"]
    assert A.in_attesa() == [], "in UDP non nasce nessuna richiesta: si chiede in TLS"
    # senza HTTPS resta il giro di prima (Consenti e chiave in UDP)
    pannello.XR["impronta"] = ""
    A.risposta_rete(CFG, "192.168.1.50")
    assert A.decidi("192.168.1.50", True)
    assert A.risposta_rete(CFG, "192.168.1.50").get("token") == "tablet-prova"


def test_richiesta_tls_codice_e_consegna(p):
    pannello, _ = p
    A = pannello.Abbinamento
    with pytest.raises(PermissionError):
        A.richiesta_tls("192.168.1.50", NONCE)          # abbinamento chiuso
    A.apri()
    with pytest.raises(ValueError):
        A.richiesta_tls("192.168.1.50", "corto")
    r = A.richiesta_tls("192.168.1.50", NONCE, "SHIELD Tablet")
    assert r["codice"] == xr_https.codice_controllo(pannello.XR["impronta"], NONCE)
    assert [(x["ip"], x["nome"], x["codice"]) for x in A.in_attesa()] == [("192.168.1.50", "SHIELD Tablet", r["codice"])]
    assert A.esito_tls(CFG, r["id"], "192.168.1.50") == {"stato": "attesa", "codice": r["codice"]}
    assert A.esito_tls(CFG, r["id"], "192.168.1.66")["stato"] == "sconosciuta", "un altro IP non vede la richiesta"
    assert A.esito_tls(CFG, "id-sbagliato", "192.168.1.50")["stato"] == "sconosciuta"
    sbagliato = "000000" if r["codice"] != "000000" else "111111"
    assert not A.decidi("192.168.1.50", True, sbagliato), "consenso dato a un codice diverso: non vale"
    assert A.decidi("192.168.1.50", True, r["codice"])
    e = A.esito_tls(CFG, r["id"], "192.168.1.50")
    assert e["stato"] == "ok" and e["token"] == "tablet-prova"
    assert "token" not in A.esito_tls(CFG, r["id"], "192.168.1.50"), "la chiave si ritira una volta sola"


def test_nonce_nuovo_rifa_il_codice(p):
    pannello, _ = p
    A = pannello.Abbinamento
    A.apri()
    r1 = A.richiesta_tls("192.168.1.50", NONCE)
    r2 = A.richiesta_tls("192.168.1.50", NONCE + "x")
    assert r1["id"] != r2["id"] and len(A.in_attesa()) == 1
    assert not A.decidi("192.168.1.50", True, r1["codice"]) or r1["codice"] == r2["codice"]
    assert A.esito_tls(CFG, r1["id"], "192.168.1.50")["stato"] == "sconosciuta", "la richiesta vecchia non vale più"


def _server_tls(pannello, cartella, xr=True):
    srv = pannello.ThreadingHTTPServer(("127.0.0.1", 0), pannello.Gestore)
    srv.daemon_threads = True
    srv.cfg, srv.campionatore, srv.tablet, srv.jarvis = dict(CFG), pannello.Campionatore(), {}, False
    if xr:
        srv.xr = True
        xr_https.avvolgi(srv, xr_https.contesto(["127.0.0.1"], cartella))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _chiama(srv, metodo, percorso, corpo=None, tls=True):
    if tls:
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE   # nel tablet: impronta fissata (Sicurezza.java)
        c = http.client.HTTPSConnection("127.0.0.1", srv.server_address[1], context=ctx, timeout=10)
    else:
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    c.request(metodo, percorso, body=json.dumps(corpo) if corpo is not None else None,
              headers={"Content-Type": "application/json"})
    r = c.getresponse()
    dati = r.read()
    der = c.sock.getpeercert(binary_form=True) if tls else None
    c.close()
    try:
        return r.status, json.loads(dati), der
    except ValueError:
        return r.status, dati, der


def test_giro_completo_in_https(p):
    pannello, cartella = p
    srv = _server_tls(pannello, cartella)
    try:
        pannello.Abbinamento.apri()
        st, r, der = _chiama(srv, "POST", "/api/abbina/rete", {"nonce": NONCE, "nome": "Tab<script>"})
        assert st == 200 and r["stato"] == "attesa", (st, r)
        # quello che fa il tablet: impronta della chiave pubblica del certificato ricevuto
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        spki = x509.load_der_x509_certificate(der).public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        vista = hashlib.sha256(spki).hexdigest()
        assert vista == pannello.XR["impronta"]
        codice = xr_https.codice_controllo(vista, NONCE)
        assert pannello.Abbinamento.in_attesa()[0]["codice"] == codice, "stesso codice su tablet e PC"
        assert pannello.Abbinamento.in_attesa()[0]["nome"] == "Tabscript", "nome ripulito"
        st, e, _ = _chiama(srv, "GET", "/api/abbina/rete?id=" + r["id"])
        assert st == 200 and e["stato"] == "attesa" and "token" not in e
        assert pannello.Abbinamento.decidi("127.0.0.1", True, codice)
        st, e, _ = _chiama(srv, "GET", "/api/abbina/rete?id=" + r["id"])
        assert e["token"] == "tablet-prova"
        # tablet già abbinato che verifica l'impronta: HMAC con la sua chiave, la chiave non viaggia
        st, f, _ = _chiama(srv, "GET", "/api/abbina/conferma?n=" + NONCE)
        assert st == 200 and f["firma"] == xr_https.firma_conferma("tablet-prova", NONCE, vista)
        assert _chiama(srv, "GET", "/api/abbina/conferma?n=x")[0] == 400
        # pagine: "/" è il visore, "/?tablet=1" il pannello del tablet
        st, pagina, _ = _chiama(srv, "GET", "/?t=tablet-prova&tablet=1")
        assert st == 200 and b"pannello.js" in pagina
        st, pagina, _ = _chiama(srv, "GET", "/")
        assert st == 200 and b"pannello.js" not in pagina
    finally:
        srv.shutdown()


def test_in_chiaro_niente_abbinamento_rete(p):
    pannello, cartella = p
    srv = _server_tls(pannello, cartella, xr=False)
    try:
        pannello.Abbinamento.apri()
        assert _chiama(srv, "POST", "/api/abbina/rete", {"nonce": NONCE}, tls=False)[0] == 404
        assert _chiama(srv, "GET", "/api/abbina/conferma?n=" + NONCE, tls=False)[0] == 404
        assert pannello.Abbinamento.in_attesa() == []
    finally:
        srv.shutdown()


def _android_jar():
    import os
    if os.environ.get("ANDROID_JAR"):
        return Path(os.environ["ANDROID_JAR"])
    sdk = Path(os.environ.get("ANDROID_HOME") or os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk"))
    jar = sorted(sdk.glob("platforms/android-*/android.jar"))
    return jar[-1] if jar else None


CONFIG_FINTO = ("package it.rikyr.pannello;\nfinal class Config {\n  static final String URL_USB = \"\";\n"
                "  static final String URL_RETE = \"\";\n  static final String IMPRONTA = \"\";\n}\n")


def _compila(jar, d, prova):
    """Sicurezza.java + Config finto (lo genera costruisci.py) + la classe di prova, in d/out."""
    import subprocess
    radice = Path(__file__).resolve().parent.parent
    (d / "it/rikyr/pannello/Config.java").write_text(CONFIG_FINTO, encoding="utf-8")
    sorgenti = [str(radice / "android/src/it/rikyr/pannello/Sicurezza.java"), str(d / "it/rikyr/pannello/Config.java"),
                str(d / "it/rikyr/pannello" / prova)]
    subprocess.run(["javac", "-nowarn", "-cp", str(jar), "-d", str(d / "out")] + sorgenti, check=True,
                   capture_output=True)


def test_sicurezza_java():
    """Codice e firma calcolati dal tablet (Sicurezza.java) uguali a quelli del PC. Serve un JDK e android.jar
    (ANDROID_JAR, oppure l'SDK in ANDROID_HOME): senza, la prova si salta."""
    import shutil
    import subprocess
    jar = _android_jar()
    if not shutil.which("javac") or not jar or not jar.exists():
        pytest.skip("servono javac e android.jar")
    d = Path(tempfile.mkdtemp())
    (d / "it/rikyr/pannello").mkdir(parents=True)
    (d / "it/rikyr/pannello/Prova.java").write_text(
        "package it.rikyr.pannello;\npublic class Prova { public static void main(String[] a) {\n"
        "  System.out.println(Sicurezza.codice(a[0], a[1]));\n"
        "  System.out.println(Sicurezza.firma(a[2], a[1], a[0])); } }\n", encoding="utf-8")
    _compila(jar, d, "Prova.java")
    impronta = hashlib.sha256(b"chiave pubblica finta").hexdigest()
    uscita = subprocess.run(["java", "-cp", f"{d / 'out'}{__import__('os').pathsep}{jar}", "it.rikyr.pannello.Prova",
                             impronta, NONCE, "tablet-prova"], check=True, capture_output=True, text=True).stdout.split()
    assert uscita == [xr_https.codice_controllo(impronta, NONCE),
                      xr_https.firma_conferma("tablet-prova", NONCE, impronta)], uscita


def test_sicurezza_java_tls(p):
    """Il collegamento fissato del tablet (Sicurezza.apri) contro il server HTTPS vero: con l'impronta giusta entra,
    con un'altra no. Stessi requisiti di test_sicurezza_java."""
    import os
    import shutil
    import subprocess
    pannello, cartella = p
    jar = _android_jar()
    if not shutil.which("javac") or not jar or not jar.exists():
        pytest.skip("servono javac e android.jar")
    d = Path(tempfile.mkdtemp())
    (d / "it/rikyr/pannello").mkdir(parents=True)
    (d / "it/rikyr/pannello/ProvaTls.java").write_text(
        "package it.rikyr.pannello;\npublic class ProvaTls { public static void main(String[] a) throws Exception {\n"
        "  try { javax.net.ssl.HttpsURLConnection c = Sicurezza.apri(a[0], a[1]);\n"
        "    System.out.println(c.getResponseCode()); }\n"
        "  catch (java.io.IOException e) { System.out.println(\"rifiutato\"); } } }\n", encoding="utf-8")
    _compila(jar, d, "ProvaTls.java")
    srv = _server_tls(pannello, cartella)
    try:
        url = f"https://127.0.0.1:{srv.server_address[1]}/api/abbina/conferma?n={NONCE}"
        java = ["java", "-cp", f"{d / 'out'}{os.pathsep}{jar}", "it.rikyr.pannello.ProvaTls", url]
        giusta = subprocess.run(java + [pannello.XR["impronta"]], capture_output=True, text=True, timeout=60).stdout
        altra = subprocess.run(java + ["0" * 64], capture_output=True, text=True, timeout=60).stdout
        assert giusta.split() == ["200"], giusta
        assert altra.split() == ["rifiutato"], altra
    finally:
        srv.shutdown()


def test_nuova_chiave(p):
    """"Nuova chiave": quella vecchia non apre più niente, il flusso aperto con quella si chiude, l'abbinamento si apre."""
    pannello, cartella = p
    srv = _server_tls(pannello, cartella, xr=False)
    salvate = []
    pannello.salva_config = lambda cfg: salvate.append(dict(cfg))
    try:
        vecchia = srv.cfg["token"]
        pannello.Abbinamento.chiudi()
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=20)
        c.request("GET", "/api/flusso?t=" + vecchia)
        r = c.getresponse()
        assert r.status == 200
        pannello.nuova_chiave(srv.cfg)
        assert srv.cfg["token"] != vecchia and len(srv.cfg["token"]) >= 20
        assert salvate and salvate[-1]["token"] == srv.cfg["token"] and salvate[-1]["abbinato"] is False
        assert pannello.Abbinamento.aperto(), "abbinamento aperto per far rientrare il tablet"
        srv.campionatore.ultima = {"t": 1}
        with srv.campionatore.cond:
            srv.campionatore.cond.notify_all()
        assert r.read() is not None   # il flusso finisce (al primo giro dopo il cambio) invece di restare aperto
        c.close()
        assert _chiama(srv, "GET", "/api/stato?t=" + vecchia, tls=False)[0] == 401
        assert _chiama(srv, "GET", "/api/stato?t=" + srv.cfg["token"], tls=False)[0] == 200
    finally:
        srv.shutdown()


def test_jarvis_rilegge_la_chiave():
    """Jarvis (altro processo) rilegge config.json quando cambia: la chiave vecchia smette di valere."""
    import importlib
    import types
    d = Path(tempfile.mkdtemp())
    cfg = d / "config.json"
    cfg.write_text(json.dumps({"token": "prima", "token_pc": "pc"}), encoding="utf-8")
    sorgente = (Path(__file__).resolve().parent.parent / "server/jarvis/principale.py").read_text(encoding="utf-8")
    inizio = sorgente.index("_CHIAVI = {")
    fine = sorgente.index("class Gestore(")
    m = types.ModuleType("chiavi_jarvis")
    m.json, m.CONFIG_PANNELLO = json, cfg
    exec(sorgente[inizio:fine], m.__dict__)
    assert m.token_pannello() == ("prima", "pc")
    import os
    import time as _t
    _t.sleep(0.01)
    cfg.write_text(json.dumps({"token": "dopo", "token_pc": "pc"}), encoding="utf-8")
    os.utime(cfg, ns=(cfg.stat().st_atime_ns, cfg.stat().st_mtime_ns + 1_000_000))
    assert m.token_pannello() == ("dopo", "pc")
    importlib.invalidate_caches()


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q", "-p", "no:warnings"]))
