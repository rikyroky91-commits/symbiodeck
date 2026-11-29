"""Prove di Casa (luci e TV via Alexa, server/casa.py) con un Alexa finto e delle sequenze (server/sequenze.py):
python tests/test_casa.py oppure pytest."""
import json
import sys
import tempfile
from pathlib import Path

QUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(QUI / "server"))
import casa  # noqa: E402
import sequenze  # noqa: E402
from jarvis import casa_voce  # noqa: E402


class AlexaFinto:
    def __init__(self, fallisci_una_volta=False):
        self.comandi, self.accessi, self.ripristini = [], [], 0
        self.fallisci = fallisci_una_volta
        self.echo = [("S1", "Echo Dot soggiorno", object()), ("S2", "Echo camera", object())]

    async def accedi(self, email, password, otp):
        self.accessi.append((email, password, otp))
        return {"site": "https://www.amazon.it", "token": "segreto"}

    async def ripristina(self, email, login_data):
        self.ripristini += 1
        assert login_data["token"] == "segreto"

    async def dispositivi(self):
        return self.echo

    async def testo(self, dispositivo, comando):
        if self.fallisci:
            self.fallisci = False
            raise RuntimeError("401 token scaduto")
        self.comandi.append((dispositivo, comando))

    async def chiudi(self):
        pass


def nuova(alexa=None):
    c = casa.Casa(Path(tempfile.mkdtemp()), log=lambda *a: None, alexa=alexa or AlexaFinto())
    c.installata = lambda: True
    return c


def test_pulisci_comando():
    assert casa.pulisci_comando("  Alexa,  spegni   la TV! ") == "spegni la TV"
    for vietato in ("compra il latte", "ordina una pizza", "sblocca la porta", "apri il cancello", "chiama mamma",
                    "manda un messaggio a Leo", "aggiungi al carrello le pile"):
        try:
            casa.pulisci_comando(vietato)
            assert False, vietato
        except ValueError as e:
            assert "app Alexa" in str(e)
    for no in ("", "ok", "x" * 201):
        try:
            casa.pulisci_comando(no)
            assert False
        except ValueError:
            pass


def test_senza_collegamento():
    c = nuova()
    try:
        c.esegui("accendi la luce")
        assert False
    except ValueError as e:
        assert "non è collegata" in str(e)
    c.installata = lambda: False
    try:
        c.esegui("accendi la luce")
        assert False
    except ValueError as e:
        assert "requirements-casa" in str(e)


def test_accesso_e_comandi():
    a = AlexaFinto()
    c = nuova(a)
    for male in (("nomail", "x", "123456"), ("a@b.it", "", "123456"), ("a@b.it", "pw", "12")):
        try:
            c.accedi(*male)
            assert False, male
        except ValueError:
            pass
    s = c.accedi("io@esempio.it", "pw", "123 456")
    assert a.accessi == [("io@esempio.it", "pw", "123456")]
    assert s["collegata"] and s["dispositivi"] == ["Echo Dot soggiorno", "Echo camera"]
    salvato = json.loads(c.file.read_text(encoding="utf-8"))
    assert "pw" not in json.dumps(salvato) and salvato["login_data"]["token"] == "segreto"   # la password no
    r = c.esegui("Alexa, spegni le luci del soggiorno", da="prova")
    assert r == {"ok": True, "comando": "spegni le luci del soggiorno", "echo": "Echo Dot soggiorno"}
    c.scegli_dispositivo("Echo camera")
    assert c.esegui("accendi la tv")["echo"] == "Echo camera"
    assert [cmd for _, cmd in a.comandi] == ["spegni le luci del soggiorno", "accendi la tv"]
    assert c.stato()["ultimo"]["ok"]


def test_dopo_un_riavvio_si_ripristina_e_riprova():
    a = AlexaFinto()
    c = nuova(a)
    c.accedi("io@esempio.it", "pw", "123456")
    c2 = nuova(a)                       # il pannello ripartito: stessa cartella, nessun login in memoria
    c2.cartella, c2.file = c.cartella, c.file
    a.fallisci = True                   # la prima chiamata trova la chiave scaduta
    assert c2.esegui("spegni la tv")["ok"]
    assert a.ripristini == 2 and a.comandi[-1][1] == "spegni la tv"


def test_esci_cancella_la_chiave():
    c = nuova()
    c.accedi("io@esempio.it", "pw", "123456")
    assert c.file.exists()
    s = c.esci()
    assert not c.file.exists() and not s["collegata"]


def test_pulsanti():
    assert [p["id"] for p in casa.pulsanti({})] == ["c0", "c1", "c2"]          # predefiniti
    nuovi = casa.pulsanti_validi([{"nome": "Soggiorno", "icona": "🛋️", "comando": "accendi le luci del soggiorno"},
                                  {"comando": "spegni la tv"}])
    assert nuovi[1] == {"id": "c1", "nome": "spegni la tv", "icona": "💡", "comando": "spegni la tv"}
    try:
        casa.pulsanti_validi([{"nome": "x", "comando": "compra pile"}])
        assert False
    except ValueError:
        pass


def test_sequenze():
    def tasti(t):
        if t == "zzz":
            raise ValueError("tasto sconosciuto: zzz")
        return t.split("+")
    p = sequenze.leggi("win+d; attendi 500; apri:Steam; alexa:spegni le luci; scrivi:Ciao Leo; attendi 2s; enter",
                       tasti, casa.pulisci_comando)
    assert p == [("tasti", ["win", "d"]), ("attendi", 500), ("apri", "Steam"), ("alexa", "spegni le luci"),
                 ("scrivi", "Ciao Leo"), ("attendi", 2000), ("tasti", ["enter"])]
    assert sequenze.leggi("ctrl+c", tasti) == [("tasti", ["ctrl", "c"])]       # come prima: una combinazione
    assert sequenze.normalizza("CTRL+C ; Scrivi:Ciao ;; ") == "ctrl+c; Scrivi:Ciao"
    for male, parola in (("zzz", "passo 1"), ("ctrl+c; attendi 11s", "pausa"), (";".join(["a"] * 17), "troppi"),
                         ("attendi 9s; attendi 9s", "troppe pause"), ("alexa:compra pile", "app Alexa"), ("apri:", "manca")):
        try:
            sequenze.leggi(male, tasti, casa.pulisci_comando)
            assert False, male
        except ValueError as e:
            assert parola in str(e), (male, e)
    fatto, dormito = [], []
    sequenze.esegui(p, {k: (lambda k: lambda v: fatto.append((k, v)))(k) for k in ("tasti", "apri", "scrivi", "alexa")},
                    dormito.append)
    assert [f[0] for f in fatto] == ["tasti", "apri", "alexa", "scrivi", "tasti"] and 0.5 in dormito and 2.0 in dormito

    def rotta(v):
        raise ValueError("nella griglia non c'è")
    try:
        sequenze.esegui([("tasti", ["a"]), ("apri", "X")], {"tasti": lambda v: None, "apri": rotta}, lambda s: None)
        assert False
    except ValueError as e:
        assert str(e).startswith("passo 2:")


def test_frasi_di_jarvis():
    casi = {"spegni le luci del soggiorno": "spegni le luci del soggiorno", "accendi la tv": "accendi la tv",
            "luci della camera al 30 per cento": "luci della camera al 30 per cento",
            "puoi spegnere la luce in cucina per favore": "spegni la luce in cucina",
            "di' ad alexa di chiudere le tapparelle": "chiudi le tapparelle",
            "chiedi ad alexa se la luce della cucina è accesa": "la luce della cucina è accesa",
            "mi accendi la lampada": "accendi la lampada", "alza il volume della tv": "alza il volume della tv"}
    for frase, attesa in casi.items():
        assert casa_voce.capisci(frase) == attesa, frase
    for frase in ("spegni il pc", "accendi il secondo monitor", "le luci sono accese", "spegni la sentinella",
                  "accendi le luci rgb del pc", "chiudi steam", "che ore sono", "accendi la luce della tastiera"):
        assert casa_voce.capisci(frase) is None, frase


def test_jarvis_manda_al_pannello():
    """casa_voce.manda: risposta buona, errore del pannello con il motivo, pannello spento."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class G(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            ok = self.headers["X-Token"] == "chiave" and d["da"] == "jarvis"
            corpo = json.dumps({"ok": True, "echo": "Echo"} if ok and d["comando"] != "rotto"
                               else {"errore": "Alexa non è collegata"}).encode()
            self.send_response(200 if ok and d["comando"] != "rotto" else 400)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
    srv = HTTPServer(("127.0.0.1", 0), G)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    porta = srv.server_address[1]
    assert casa_voce.manda("spegni la tv", "chiave", porta) == (True, "Echo")
    assert casa_voce.manda("rotto", "chiave", porta) == (False, "Alexa non è collegata")
    srv.shutdown()
    srv.server_close()
    assert casa_voce.manda("spegni la tv", "chiave", porta, attesa=2) == (False, "il pannello sul PC non risponde")


def test_alexa_in_un_altro_python():
    """Il pannello sul Python 3.11, la libreria sul 3.12: casa_processo.py a parte. Qui con questo stesso Python
    (le operazioni provate non toccano la libreria): risposte con lettere accentate, errori, processo che cade."""
    cartella = Path(tempfile.mkdtemp())
    a = casa._AlexaEsterna(cartella, sys.executable)
    try:
        a._chiama("testo", {"seriale": "S9", "comando": "spegni la tv"}, attesa=20)
        assert False
    except RuntimeError as e:
        assert "LookupError" in str(e) and "più" in str(e), e      # prima della 2026-11-29 si perdeva (cp1252)
    try:
        a._chiama("sconosciuta", attesa=20)
        assert False
    except RuntimeError as e:
        assert "sconosciuta" in str(e)
    a._proc.kill()
    a._proc.wait()
    try:
        a._chiama("testo", {"seriale": "S9", "comando": "x"}, attesa=20)   # si riavvia da solo
        assert False
    except RuntimeError as e:
        assert "LookupError" in str(e)
    c = casa.Casa(cartella, log=lambda *x: None, alexa=a)
    c._esegui(a.chiudi(), 20)
    assert a._proc is None
    vecchio = casa.python_esterno, casa._libreria_qui
    try:
        casa.python_esterno, casa._libreria_qui = (lambda: sys.executable), (lambda: False)
        scelta = casa.Casa(cartella, log=lambda *x: None)
        assert scelta.installata() and isinstance(scelta._alexa, casa._AlexaEsterna)
        casa.python_esterno = lambda: None
        assert not casa.Casa(cartella, log=lambda *x: None).installata()
    finally:
        casa.python_esterno, casa._libreria_qui = vecchio


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
