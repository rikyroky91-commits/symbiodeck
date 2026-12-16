"""Quota dell'abbonamento Claude (jarvis/quota.py, 2026-12-06, idea da PhoneBox) e passaggio anticipato al cervello
locale (emergenza.py). Niente rete vera: un finto api.anthropic.com in locale. python -m pytest tests/test_jarvis_quota.py"""
import json
import sys
import tempfile
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))


def _quota_mod():
    """jarvis/quota.py da solo (il pacchetto jarvis importa numpy e le librerie della voce)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("quota_jarvis", RADICE / "server/jarvis/quota.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


Q = _quota_mod()
ADESSO = time.time()


class _Finto(BaseHTTPRequestHandler):
    risposte = []          # (codice, corpo, intestazioni) una per richiesta
    viste = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        _Finto.viste.append({"path": self.path, "auth": self.headers.get("Authorization"),
                             "beta": self.headers.get("anthropic-beta")})
        codice, corpo, extra = _Finto.risposte.pop(0) if _Finto.risposte else (500, {}, {})
        dati = json.dumps(corpo).encode()
        self.send_response(codice)
        for k, v in extra.items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dati)))
        self.end_headers()
        self.wfile.write(dati)


@pytest.fixture
def servizio(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Finto)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(Q, "URL", f"http://127.0.0.1:{srv.server_address[1]}/api/oauth/usage")
    _Finto.risposte, _Finto.viste = [], []
    yield _Finto
    srv.shutdown()


def _quota(scade=None, token="tok-prova", **k):
    d = Path(tempfile.mkdtemp())
    (d / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {
        "accessToken": token, "expiresAt": int(((scade or ADESSO + 3600)) * 1000), "subscriptionType": "max"}}))
    cambi = []
    q = Q.QuotaClaude(d / "stato.json", log=lambda *a: None, cartella=d, cambiata=lambda: cambi.append(1), **k)
    return q, d, cambi


NUOVO = {"limits": [
    {"kind": "session", "percent": 42.0, "resets_at": "2030-01-01T18:40:00Z"},
    {"kind": "weekly_all", "percent": 61.5, "resets_at": "2030-01-06T09:00:00Z"},
    {"kind": "weekly_scoped", "percent": 70, "scope": {"model": {"display_name": "Opus"}}},
    {"kind": "qualcosa_di_nuovo", "percent": 99}]}
VECCHIO = {"five_hour": {"utilization": 12.0, "resets_at": "2030-01-01T18:40:00+00:00"},
           "seven_day": {"utilization": 33.0, "resets_at": None}}


def test_due_formati():
    n = Q.leggi_risposta(NUOVO)
    assert [(l["nome"], l["percento"], l["modello"]) for l in n] == [
        ("sessione", 42.0, None), ("settimana", 61.5, None), ("settimana_modello", 70.0, "Opus")]
    assert n[0]["azzera"] == Q._iso("2030-01-01T18:40:00Z") and n[2]["azzera"] is None
    v = Q.leggi_risposta(VECCHIO)
    assert [(l["nome"], l["percento"]) for l in v] == [("sessione", 12.0), ("settimana", 33.0)]
    assert Q.leggi_risposta({"altro": 1}) == [] and Q.leggi_risposta([]) == []


def test_lettura_e_attese(servizio):
    q, d, cambi = _quota()
    servizio.risposte = [(200, NUOVO, {})]
    assert q.leggi_ora(ADESSO)
    assert servizio.viste[0]["auth"] == "Bearer tok-prova" and servizio.viste[0]["beta"] == "oauth-2025-04-20"
    s = q.stato(ADESSO)
    assert s["piano"] == "Max" and [l["nome"] for l in s["limiti"]][:2] == ["sessione", "settimana"] and cambi
    assert not q.leggi_ora(ADESSO + 60), "al massimo una lettura ogni 3 minuti"
    # 429 con Retry-After lungo: si aspetta tutto quel tempo, anche dopo un riavvio (stato su disco)
    servizio.risposte = [(429, {}, {"Retry-After": "1200"})]
    assert q.leggi_ora(ADESSO + Q.OGNI)
    assert q.prossima >= ADESSO + Q.OGNI + 1200
    q2 = Q.QuotaClaude(d / "stato.json", log=lambda *a: None, cartella=d)
    assert q2.prossima == q.prossima and q2.limiti == q.limiti, "un riavvio non anticipa la lettura"
    assert len(servizio.viste) == 2


def test_errori_allungano_l_attesa(servizio):
    q, _, _ = _quota()
    attese = []
    for i in range(6):
        servizio.risposte = [(500, {}, {})]
        t = q.prossima or ADESSO
        q.leggi_ora(t)
        attese.append(q.prossima - t)
    assert attese == sorted(attese) and attese[0] >= 120 and attese[-1] == Q.MAX_ATTESA, attese
    servizio.risposte = [(200, {"sconosciuto": True}, {})]
    q.leggi_ora(q.prossima)
    assert "non riconosciuta" in q.errore and q.limiti == []


def test_token_scaduto_o_rifiutato(servizio):
    q, d, _ = _quota(scade=ADESSO - 10)
    assert not q.leggi_ora(ADESSO) and "scaduto" in q.errore and servizio.viste == [], "un token scaduto non si manda"
    q, d, _ = _quota()
    servizio.risposte = [(401, {}, {})]
    q.leggi_ora(ADESSO)
    assert not q.leggi_ora(q.prossima) and len(servizio.viste) == 1, "token rifiutato: non lo si rimanda uguale"
    time.sleep(0.01)
    (d / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {"accessToken": "nuovo",
                                                                       "expiresAt": int((ADESSO + 3600) * 1000)}}))
    servizio.risposte = [(200, NUOVO, {})]
    assert q.leggi_ora(q.prossima + 1) and servizio.viste[-1]["auth"] == "Bearer nuovo", "Claude Code l'ha rinnovato"


def test_niente_letture_in_privata(servizio):
    q, _, _ = _quota(permesso=lambda: False)
    assert not q.leggi_ora(ADESSO) and servizio.viste == []
    assert q.stato(ADESSO)["attiva"] is False


def test_senza_accesso():
    q = Q.QuotaClaude(Path(tempfile.mkdtemp()) / "s.json", log=lambda *a: None, cartella=Path(tempfile.mkdtemp()))
    assert not q.leggi_ora(ADESSO) and "accesso" in q.errore


def test_oltre_soglia_e_azzeramento():
    # ora fissa (le 10 di un lunedì): con l'ora vera, dopo le 23 l'azzeramento cadeva "domani alle…"
    from datetime import datetime
    ADESSO = datetime(2030, 1, 7, 10, 0).timestamp()
    q, _, _ = _quota()
    q.limiti = [{"nome": "sessione", "percento": 92.0, "azzera": ADESSO + 3600, "modello": None},
                {"nome": "settimana", "percento": 40.0, "azzera": ADESSO + 86400 * 3, "modello": None},
                {"nome": "settimana_modello", "percento": 99.0, "azzera": None, "modello": "Opus"}]
    q.letta = ADESSO
    assert q.oltre(90, ADESSO)["nome"] == "sessione"
    assert q.oltre(95, ADESSO) is None, "il limite del solo Opus non conta: Jarvis può usare Sonnet e Haiku"
    assert q.oltre(0, ADESSO) is None, "soglia 0 = mai"
    assert q.oltre(90, ADESSO + 3601) is None, "passato l'orario di azzeramento non conta più"
    assert q.stato(ADESSO + 3601)["limiti"][0]["percento"] == 0.0
    assert q.oltre(90, ADESSO + Q.VECCHIA + 1) is None, "lettura troppo vecchia: non si decide"
    m = q.motivo(q.oltre(90, ADESSO), ADESSO)
    assert m.startswith("la sessione di 5 ore di Claude è al 92%, si azzera alle "), m


def test_quando():
    from datetime import datetime, timedelta
    oggi = datetime(2030, 1, 7, 10, 0).timestamp()   # un lunedì
    assert Q.quando(datetime(2030, 1, 7, 18, 40).timestamp(), oggi) == "alle 18:40"
    assert Q.quando(datetime(2030, 1, 8, 9, 5).timestamp(), oggi) == "domani alle 09:05"
    assert Q.quando((datetime(2030, 1, 7, 9) + timedelta(days=4)).timestamp(), oggi) == "venerdì alle 09:00"


def _emergenza():
    """emergenza.Emergenza con un Jarvis finto (il modulo vero importa numpy e la voce: qui solo la classe)."""
    sorgente = (RADICE / "server/jarvis/emergenza.py").read_text(encoding="utf-8")
    inizio = sorgente.index("class Emergenza:")
    m = types.ModuleType("emergenza_finta")
    m.threading, m.time = threading, time
    m.muse = types.SimpleNamespace(pronto=lambda imp: False)   # qui solo il cervello locale
    exec(sorgente[inizio:], m.__dict__)
    return m.Emergenza


def test_emergenza_per_quota():
    Emergenza = _emergenza()
    q, _, _ = _quota()
    q.letta = time.time()
    detti, cervelli = [], []
    j = types.SimpleNamespace(imp={"emergenza": "auto", "soglia_quota": 90, "quota_claude": True, "muse": False}, quota=q,
                              in_gioco=False, di_subito=detti.append, evento=lambda **k: None,
                              cambia_cervello=lambda locale: cervelli.append(locale))
    e = Emergenza(j, log=lambda *a: None)
    e.avvia_server = lambda: None

    def a(p):
        q.limiti = [{"nome": "sessione", "percento": p, "azzera": time.time() + 3600, "modello": None}]
        e.valuta()
    a(85)
    assert not e.attiva
    a(91)
    assert e.attiva and e.per_quota and cervelli == [True] and "passo al cervello locale" in detti[-1]
    a(87)
    assert e.attiva, "isteresi: si resta sul locale fino a 5 punti sotto la soglia"
    a(84)
    assert not e.attiva and cervelli == [True, False] and "quota di Claude è di nuovo libera" in detti[-1]
    j.imp["soglia_quota"] = 0
    a(99)
    assert not e.attiva, "soglia 0: mai per la quota (resta l'errore di Claude)"
    j.imp["soglia_quota"], j.in_gioco = 90, True
    a(99)
    assert not e.attiva and e.rimandata and "stai giocando" in detti[-1], "mentre giochi si rimanda"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q", "-p", "no:warnings"]))
