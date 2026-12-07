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

    async def accedi_inizia(self, email, password):     # accesso in due passi: codice per SMS
        self.accessi.append((email, password, None))
        if email.startswith("sms"):
            return {"serve_codice": True, "messaggio": "Codice inviato al ***-***-123"}
        return {"fatto": {"site": "https://www.amazon.it", "token": "segreto"}}

    async def accedi_codice(self, codice):
        if codice == "000000":
            raise RuntimeError("ValueError: Amazon: Il codice non è valido")
        return {"fatto": {"site": "https://www.amazon.it", "token": "segreto"}}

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
        self.chiusure = getattr(self, "chiusure", 0) + 1

    # il resto di Alexa (casa._Alexa.m_*): dati finti in memoria
    async def chiama(self, metodo, echo, args):
        assert metodo in casa.METODI, metodo
        if not hasattr(self, "chiamate"):
            self.chiamate, self.voci = [], {"L1": [{"id": "v1", "nome": "pane", "fatto": False, "versione": 3},
                                                  {"id": "v2", "nome": "uova", "fatto": True, "versione": 1}]}
        args = dict(args or {})
        self.chiamate.append((metodo, echo, args))
        if metodo == "liste":
            return [{"id": "L1", "tipo": "SHOP", "nome": ""}, {"id": "L2", "tipo": "TODO", "nome": ""},
                    {"id": "L3", "tipo": "CUSTOM", "nome": "Regali"}]
        if metodo == "elementi":
            return [dict(v) for v in self.voci.get(args["lista"], [])]
        if metodo == "aggiungi":
            self.voci.setdefault(args["lista"], []).append({"id": f"n{len(self.chiamate)}", "nome": args["cosa"],
                                                            "fatto": False, "versione": 1})
            return None
        if metodo == "spunta":
            for v in self.voci[args["lista"]]:
                if v["id"] == args["id"]:
                    assert v["versione"] == args["versione"]
                    v["fatto"] = True
            return None
        if metodo == "programmi":
            return [{"echo": "Echo camera", "tipo": "Alarm", "stato": "ON", "etichetta": "",
                     "quando": "2026-11-30T07:30:00"},
                    {"echo": "Echo camera", "tipo": "Alarm", "stato": "OFF", "etichetta": "", "quando": "2026-11-30T06:00:00"},
                    {"echo": "Echo Dot soggiorno", "tipo": "Timer", "stato": "ON", "etichetta": "pasta",
                     "quando": "2026-11-29T20:10:00"}]
        if metodo == "sensori":
            return [{"echo": "Echo Dot soggiorno", "nome": "temperature", "valore": 21.5, "unita": "CELSIUS"},
                    {"echo": "Echo camera", "nome": "temperature", "valore": 19.0, "unita": "CELSIUS"},
                    {"echo": "Echo camera", "nome": "illuminance", "valore": 40, "unita": ""}]
        if metodo == "storico":
            return [{"echo": "Echo camera", "quando": 2, "detto": "che ore sono", "risposta": "", "chi": "Marco"},
                    {"echo": "Echo Dot soggiorno", "quando": 1, "detto": "metti musica", "risposta": "", "chi": ""}]
        if metodo == "routine_elenco":
            return ["Buonanotte", "Esco di casa", "Apri il garage", "Alexa, accendi tutte le luci",
                    "Alexa, apri il garage"]
        if metodo == "musica_stato":
            return {"S1": "PLAYING", "S2": "IDLE"}
        return None    # annuncio, routine, media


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
    # 3: dopo l'accesso, dopo il "riavvio" e dopo la chiave scaduta (dal 2026-11-30 l'accesso riparte sempre dai
    # dati salvati: la sessione nata dal login Amazon la rifiutava per i comandi)
    assert a.ripristini == 3 and a.comandi[-1][1] == "spegni la tv"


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


def _collegata():
    a = AlexaFinto()
    c = nuova(a)
    c.accedi("io@esempio.it", "pw", "123456")
    return a, c


def test_dopo_l_accesso_riparte_dai_dati_salvati():
    a = AlexaFinto()
    c = nuova(a)
    c.accedi("io@esempio.it", "pw", "123456")
    assert a.chiusure == 1 and a.ripristini == 1     # chiusa la sessione del login, ripresa quella salvata


def test_troppe_richieste_si_aspetta():
    """Amazon "Too Many Requests": per 2 minuti niente richieste, e niente nuovo accesso a ogni tentativo."""
    a, c = _collegata()
    ripristini = a.ripristini

    async def troppe(echo, comando):
        raise RuntimeError("CannotRetrieveData: Request failed: Too Many Requests")
    a.testo = troppe
    for _ in range(3):
        try:
            c.esegui("accendi la luce")
            assert False
        except ValueError as e:
            assert "rallentare" in str(e), e
    assert a.ripristini == ripristini                 # il blocco non si alimenta con nuovi accessi
    c._calma_fino = 0
    del a.testo
    assert c.esegui("accendi la luce")["ok"]


def test_preferenze_di_chiamata_facoltative():
    """Il servizio chiamate/Drop In di Amazon con "Too Many Requests" non deve far fallire la lettura degli Echo."""
    import asyncio

    class Comunicazioni:
        async def get_communication_preferences(self):
            raise RuntimeError("CannotRetrieveData: Request failed: Too Many Requests")
    alexa = casa._Alexa(Path(tempfile.mkdtemp()))
    alexa.api = type("Api", (), {"_communication_handler": Comunicazioni()})()
    alexa._comunicazioni_facoltative()
    assert asyncio.run(alexa.api._communication_handler.get_communication_preferences()) == {}


def test_comando_rifiutato_in_sottofondo():
    """La libreria manda i comandi in sottofondo e scrive l'errore solo nel registro: deve diventare un errore."""
    import asyncio
    import logging

    class SequenzeFinte:
        def __init__(self):
            self._tasks = set()

    class ApiFinta:
        def __init__(self, rifiuta):
            self._sequence_handler, self.rifiuta = SequenzeFinte(), rifiuta

        async def call_alexa_text_command(self, echo, comando):
            async def manda():
                await asyncio.sleep(0.05)
                try:
                    if self.rifiuta:
                        raise RuntimeError("Unauthorized")
                except Exception:
                    logging.getLogger("aioamazondevices").exception("Failed to send batch of %d operations", 1)
            t = asyncio.create_task(manda())
            self._sequence_handler._tasks.add(t)
            t.add_done_callback(self._sequence_handler._tasks.discard)
    alexa = casa._Alexa(Path(tempfile.mkdtemp()))
    alexa.api = ApiFinta(rifiuta=False)
    asyncio.run(alexa.testo(None, "che ore sono"))
    alexa.api = ApiFinta(rifiuta=True)
    try:
        asyncio.run(alexa.testo(None, "che ore sono"))
        assert False
    except RuntimeError as e:
        assert "Unauthorized" in str(e)
    logging.getLogger("aioamazondevices").removeHandler(alexa._errori)


def test_accesso_con_codice_per_sms():
    a = AlexaFinto()
    c = nuova(a)
    s = c.accedi("sms@esempio.it", "pw", "")
    assert s["serve_codice"] and "***-***-123" in s["messaggio"] and not s["collegata"]
    for male, motivo in (("12", "solo cifre"), ("000000", "non è valido")):
        try:
            c.accedi_codice(male)
            assert False
        except ValueError as e:
            assert motivo in str(e) and "RuntimeError" not in str(e), e
    s = c.accedi_codice("123 456")
    assert s["collegata"] and s["dispositivi"] == ["Echo Dot soggiorno", "Echo camera"]
    try:
        c.accedi_codice("123456")          # già usato: niente in attesa
        assert False
    except ValueError as e:
        assert "ricomincia" in str(e)
    assert nuova(a).accedi("io@esempio.it", "pw", "")["collegata"]   # nessuna verifica: entra subito


def test_liste_di_alexa():
    a, c = _collegata()
    assert c.lista("spesa") == {"lista": "lista della spesa", "elementi": ["pane"]}   # le voci spuntate no
    assert c.aggiungi_a_lista("  latte. ", "lista della spesa")["aggiunto"] == "latte"
    assert c.lista()["elementi"] == ["pane", "latte"]
    assert c.spunta("Pan")["spuntato"] == "pane"
    assert c.lista()["elementi"] == ["latte"]
    assert c.lista("regali") == {"lista": "Regali", "elementi": []}
    assert c.lista("cose da fare")["lista"] == "lista delle cose da fare"
    for male in (lambda: c.lista("vacanze"), lambda: c.spunta("caffè"), lambda: c.aggiungi_a_lista(" ")):
        try:
            male()
            assert False
        except ValueError:
            pass
    assert c.azione({"azione": "liste"}) == {"liste": ["lista della spesa", "lista delle cose da fare", "Regali"]}


def test_sveglie_sensori_storico():
    a, c = _collegata()
    assert [p["quando"] for p in c.sveglie()] == ["2026-11-29T20:10:00", "2026-11-30T07:30:00"]   # spente no
    assert len(c.sensori()) == 3 and c.storico()[0]["chi"] == "Marco"
    try:
        c.azione({"azione": "boh"})
        assert False
    except ValueError as e:
        assert "sconosciuta" in str(e)


def test_annunci_routine_musica():
    a, c = _collegata()
    assert c.annuncia("La cena è pronta", "tutti")["dove"] == "tutti gli Echo"
    assert c.annuncia("Vieni giù", "camera")["dove"] == "Echo camera"
    assert [x[0] for x in a.chiamate].count("annuncio") == 3
    assert c.routine("buonanotte")["routine"] == "Buonanotte"
    assert c.routine("esco")["routine"] == "Esco di casa"              # una parte del nome, se è una sola
    for male in ("apri il garage", "garage", "vacanze"):              # le serrature e i garage mai
        try:
            c.routine(male)
            assert False, male
        except ValueError:
            pass
    assert c.esegui("routine:Buonanotte", da="tablet")["routine"] == "Buonanotte"   # pulsante del tablet
    assert ("routine", None, {"nome": "Buonanotte"}) in a.chiamate
    assert c.musica("pausa")["ok"]
    try:
        c.musica("balla")
        assert False
    except ValueError:
        pass
    a.chiamate.clear()
    fermati = c.pausa_musica()["fermati"]
    assert fermati == ["S1"] and [x[2] for x in a.chiamate if x[0] == "media"] == [{"comando": "Pause"}]
    c.riprendi_musica(fermati + ["SCONOSCIUTO"])
    assert [x[2] for x in a.chiamate if x[0] == "media"][-1] == {"comando": "Play"}
    try:
        c.annuncia("ciao", "Echo cucina")
        assert False
    except ValueError as e:
        assert "Echo camera" in str(e)


def test_jarvis_capisce_il_resto_di_alexa():
    capisci = casa_voce.capisci_altro
    assert capisci("aggiungi il latte alla lista della spesa") == ("aggiungi", {"cosa": "latte", "lista": "spesa"})
    assert capisci("per favore metti l'acqua nella lista della spesa grazie") == (
        "aggiungi", {"cosa": "acqua", "lista": "spesa"})
    assert capisci("togli il pane dalla lista della spesa") == ("spunta", {"cosa": "pane", "lista": "spesa"})
    assert capisci("cosa c'è nella lista della spesa") == ("lista", {"lista": "spesa"})
    assert capisci("leggimi la lista delle cose da fare") == ("lista", {"lista": "cose da fare"})
    assert capisci("a che ora suona la sveglia domani") == ("sveglie", {})
    assert capisci("che temperatura c'è in soggiorno") == ("sensori", {"dove": "soggiorno"})
    assert capisci("che temperatura ha la cpu") is None and capisci("che temperatura c'è nel pc") is None
    assert capisci("annuncia a tutti che è pronta la cena") == ("annuncio", {"testo": "è pronta la cena", "echo": "tutti"})
    assert capisci("avvia la routine buonanotte") == ("routine", {"nome": "buonanotte"})
    assert capisci("buonanotte", ["Buonanotte"]) == ("routine", {"nome": "Buonanotte"})
    assert capisci("buonanotte") is None
    assert capisci("metti in pausa la musica") == ("musica", {"comando": "pausa"})
    assert capisci("prossima canzone") == ("musica", {"comando": "avanti"})
    assert capisci("che tempo fa domani") == ("chiedi", {"comando": "che tempo fa domani"})
    assert capisci("metti la musica jazz") == ("chiedi", {"comando": "metti la musica jazz"})
    for altro in ("spegni le luci", "apri steam", "aggiungi un promemoria alle 18", "alza il volume"):
        assert capisci(altro) is None, altro
    # cose da fare sul PC: mai all'Echo (le frasi vere del registro del 2026-12-05)
    for sul_pc in ("metti le canzoni di natale che abbiamo messo nei giorni scorsi su youtube",
                   "metti le canzoni di natale su youtube, non su alexa. sul pc", "metti la musica jazz su spotify",
                   "metti la musica sul pc", "metti in pausa la musica sul computer", "metti della musica, non con alexa",
                   "dimmi le notizie nel browser", "che tempo fa domani, cercalo su chrome"):
        assert capisci(sul_pc) is None, sul_pc
        assert casa_voce.capisci(sul_pc) is None, sul_pc
    assert casa_voce.capisci("accendi la tv, non quella di alexa") is None
    assert capisci("metti le canzoni di natale") == ("chiedi", {"comando": "metti le canzoni di natale"})


def test_jarvis_racconta():
    from datetime import datetime
    r = casa_voce.racconta
    assert r("lista", {"lista": "lista della spesa", "elementi": ["pane", "latte", "uova"]}) == \
        "Nella lista della spesa: pane, latte e uova."
    assert r("lista", {"lista": "lista della spesa", "elementi": []}) == "La lista della spesa è vuota."
    sveglie = [{"echo": "Echo camera", "tipo": "Alarm", "etichetta": "", "quando": "2026-11-30T07:30:00"},
               {"echo": "Echo Dot", "tipo": "Timer", "etichetta": "pasta", "quando": "2026-11-29T20:10:00"}]
    assert r("sveglie", {"sveglie": sveglie}, adesso=datetime(2026, 11, 29, 19, 0)) == \
        "Sveglia domani alle 7:30 su Echo camera e timer \"pasta\" alle 20:10 su Echo Dot."
    sensori = [{"echo": "Echo soggiorno", "nome": "temperature", "valore": 21.5},
               {"echo": "Echo camera", "nome": "temperature", "valore": 19.0}]
    assert r("sensori", {"sensori": sensori}, {"dove": "camera"}) == "19 gradi su Echo camera."
    assert r("sensori", {"sensori": sensori}) == "21,5 gradi su Echo soggiorno e 19 gradi su Echo camera."
    assert r("sensori", {"sensori": []}) == "Nessun Echo ha un sensore di temperatura."


def test_musica_in_pausa_mentre_parli():
    import time as tempo
    chiamate = []

    def azione(nome, **a):
        chiamate.append((nome, a))
        return True, {"fermati": ["S1"]} if nome == "pausa_musica" else {"ok": True}
    p = casa_voce.PausaMusica(lambda: "t", log=lambda *a: None, pronta_fn=lambda: True, azione_fn=azione)
    p.attivo(True)
    p.attivo(True)          # stesso stato: niente
    for _ in range(50):
        if p.fermati:
            break
        tempo.sleep(0.02)
    p.attivo(False)
    for _ in range(50):
        if len(chiamate) == 2:
            break
        tempo.sleep(0.02)
    assert chiamate == [("pausa_musica", {}), ("riprendi_musica", {"seriali": ["S1"]})]
    p.attivo(True)          # musica cambiata da te nella conversazione: alla fine non si riprende
    for _ in range(50):
        if p.fermati:
            break
        tempo.sleep(0.02)
    p.dimentica()
    p.attivo(False)
    tempo.sleep(0.2)
    assert [c[0] for c in chiamate] == ["pausa_musica", "riprendi_musica", "pausa_musica"] and not p.fermati
    del chiamate[2:]
    spenta = casa_voce.PausaMusica(lambda: "t", log=lambda *a: None, abilitata=lambda: False,
                                   pronta_fn=lambda: True, azione_fn=azione)
    spenta.attivo(True)
    spenta.attivo(False)
    tempo.sleep(0.1)
    assert len(chiamate) == 2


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
    for args, atteso in (({"metodo": "boh", "seriale": None, "args": {}}, "sconosciuta"),
                         ({"metodo": "annuncio", "seriale": "S9", "args": {"testo": "x"}}, "LookupError")):
        try:
            a._chiama("chiama", args, attesa=20)
            assert False
        except RuntimeError as e:
            assert atteso in str(e), e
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


def test_comando_uguale_a_una_routine_fa_partire_la_routine():
    """2026-11-30: "accendi tutte le luci" mandato come testo arrivava all'Echo ma non faceva niente; la frase era
    quella di una routine dell'app Alexa. Ora un comando uguale al nome di una routine avvia la routine."""
    a, c = _collegata()
    r = c.esegui("Accendi tutte le luci!", da="gesto")
    assert r["routine"] == "Alexa, accendi tutte le luci" and not a.comandi, (r, a.comandi)
    assert ("routine", None, {"nome": "Alexa, accendi tutte le luci"}) in a.chiamate
    # nessuna routine con quel nome: il testo come prima
    assert c.esegui("spegni tutte le luci")["echo"] and a.comandi[-1][1] == "spegni tutte le luci"
    # una parte del nome non basta (solo uguale); le routine vietate restano fuori (il comando è già rifiutato prima)
    c.esegui("accendi tutte")
    assert a.comandi[-1][1] == "accendi tutte"
    assert c._routine_uguale("apri il garage") is None
    # routine che non si leggono: si manda il testo
    a2, c2 = _collegata()
    vecchia = a2.chiama

    async def rotta(metodo, echo, args):
        if metodo == "routine_elenco":
            raise RuntimeError("rete")
        return await vecchia(metodo, echo, args)
    a2.chiama = rotta
    assert c2.esegui("accendi tutte le luci")["echo"] and a2.comandi[-1][1] == "accendi tutte le luci"


class AlexaConLuci(AlexaFinto):
    """Interruttori e luci come quelli veri dell'utente (2026-12-07): spegnerli cambia lo stato, "Rotta" no."""
    def __init__(self):
        super().__init__()
        self.stato = {"Salone": True, "Cucina": True, "Perimetro": False, "Luci Led": True, "Rotta": True,
                      "luce di Natale 1": True, "luce di Natale 2": False}
        self.tipi = {"Luci Led": "LIGHT", "luce di Natale 1": "SMARTPLUG", "luce di Natale 2": "SMARTPLUG"}
        self.impostati = []

    async def chiama(self, metodo, echo, args):
        if metodo == "apparecchi":
            fuori = [{"id": "id-" + n, "nome": n, "tipo": self.tipi.get(n, "SWITCH"), "acceso": a,
                      "raggiungibile": True, "luminosita": None, "operazioni": ["turnOff", "turnOn"]}
                     for n, a in self.stato.items()]
            fuori += [{"id": f"tv{i}", "nome": "TV", "tipo": "TV", "acceso": None, "raggiungibile": None,
                       "luminosita": None, "operazioni": ["turnOff", "turnOn"]} for i in range(2)]
            fuori.append({"id": "lav", "nome": "Lavatrice", "tipo": "WASHER", "acceso": False, "raggiungibile": True,
                          "luminosita": None, "operazioni": ["turnOff", "turnOn"]})
            return fuori
        if metodo == "imposta":
            self.impostati.append(args["richieste"])
            for r in args["richieste"]:
                nome = r["id"][3:]
                if nome != "Rotta":
                    self.stato[nome] = r["op"] == "accendi"
            return {"fatti": [r["id"] for r in args["richieste"]], "errori": {}}
        return await super().chiama(metodo, echo, args)


def test_luci_comandate_direttamente():
    """2026-12-07: "spegni tutte le luci" mandato come testo all'Echo -> "Fatto." e le luci restavano accese. Ora
    luci, interruttori e prese si comandano direttamente e si rilegge lo stato."""
    casa.VERIFICA_S = 0
    a = AlexaConLuci()
    c = nuova(a)
    c.accedi("a@b.it", "pw", "123456")
    r = c.esegui("spegni le luci del salone", da="jarvis")
    assert r["diretto"] and r["fatti"] == ["Salone"] and not a.comandi, r
    assert a.stato["Salone"] is False and a.stato["Cucina"] is True
    assert casa_voce.racconta_casa(r) == "Spento: Salone."
    # tutte: interruttori, luci e prese "luce di..." (non la lavatrice, non le TV); "Rotta" non cambia e lo si dice
    r = c.esegui("spegni tutte le luci", da="jarvis")
    ids = {x["id"] for x in a.impostati[-1]}
    assert "lav" not in ids and "tv0" not in ids and "id-luce di Natale 1" in ids, ids
    assert r["non_cambiati"] == ["Rotta"] and "Cucina" in r["fatti"], r
    assert "Non ha risposto: Rotta." in casa_voce.racconta_casa(r)
    # per nome, con il numero: solo quella
    c.esegui("accendi la luce di natale 2")
    assert a.impostati[-1] == [{"id": "id-luce di Natale 2", "op": "accendi", "valore": None}]
    # due apparecchi con lo stesso nome ("TV") o una frase che non è per loro: testo ad Alexa come prima
    c.esegui("spegni la tv")
    assert a.comandi[-1][1] == "spegni la tv"
    # nessun apparecchio cambiato: errore, non "fatto"
    try:
        c.esegui("spegni rotta")
        assert False, "doveva fallire"
    except ValueError as e:
        assert "Rotta" in str(e)


def test_piano_diretto():
    app = [{"id": n, "nome": n, "tipo": t, "raggiungibile": r, "operazioni": o} for n, t, r, o in [
        ("Salone", "SWITCH", True, []), ("Cucina", "SWITCH", True, []), ("Lamp", "LIGHT", False, []),
        ("TV Backlight 3 Lite", "LIGHT", True, ["setBrightness"]), ("NSP11", "SMARTPLUG", True, []),
        ("Tivù saggiorno", "TV", None, [])]]

    def p(f):
        r = casa.piano_diretto(f, app)
        return r and (r[0], [a["nome"] for a in r[1]], r[2])
    assert p("spegni tutte le luci") == ("spegni", ["Salone", "Cucina", "TV Backlight 3 Lite"], None)
    assert p("spegni le luci") == p("spegni tutte le luci")
    assert p("accendi salone e cucina") == ("accendi", ["Salone", "Cucina"], None)
    assert p("spegni le luci del soggiorno") == ("spegni", ["Salone"], None)
    assert p("TV backlight 3 lite al 40 per cento") == ("luminosita", ["TV Backlight 3 Lite"], 40)
    assert p("salone al 40%") is None            # l'interruttore non ha la luminosità
    assert p("accendi la tivù saggiorno") == ("accendi", ["Tivù saggiorno"], None)
    assert p("spegni le luci della camera") is None and p("alza il volume") is None


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
