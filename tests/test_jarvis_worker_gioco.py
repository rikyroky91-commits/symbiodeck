"""Modalità gioco anche per il worker dei lavori di codice (2026-12-12): parte un gioco e llama-server è acceso -> si
spegne; finita la partita si riaccende solo se stava lavorando. Niente llama-server vero: python
tests/test_jarvis_worker_gioco.py oppure pytest."""
import json
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from jarvis import llm_locale  # noqa: E402
from jarvis.principale import Jarvis  # noqa: E402


class Worker:
    """Un llama-server finto: acceso o spento, occupato o no."""

    def __init__(self, acceso=True, occupato=False):
        self.acceso, self.occupato, self.fatti = acceso, occupato, []

    def ferma(self):
        self.fatti.append("ferma")
        self.acceso = False

    def avvia(self, log=print, guardiano=False):
        self.fatti.append(("avvia", guardiano))
        self.acceso = True
        return True


def _jarvis(worker, emergenza=False):
    j = types.SimpleNamespace(in_gioco=False, eventi=[], worker_da_riaccendere=False, blocco_worker=threading.Lock())
    j.evento = lambda **d: j.eventi.append(d)
    j.emergenza = types.SimpleNamespace(attiva=emergenza, server_nostro=False, rimandata=False)
    j._worker_per_gioco = lambda gioco: Jarvis._worker_per_gioco(j, gioco)
    j._worker_per_gioco_ora = lambda gioco: Jarvis._worker_per_gioco_ora(j, gioco)
    return j


def _gioco(j, gioco):
    """_cambia_gioco aspettando il thread del worker."""
    partiti = []
    vero = threading.Thread

    def thread(*a, **k):
        t = vero(*a, **k)
        partiti.append(t)
        return t
    with mock.patch("jarvis.principale.threading.Thread", thread):
        Jarvis._cambia_gioco(j, gioco)
    for t in partiti:
        t.join(5)


def _con(worker):
    return mock.patch.multiple(llm_locale, attivo=lambda attesa=1.5: worker.acceso,
                               occupato=lambda attesa=2: worker.occupato,
                               modello_locale=types.SimpleNamespace(ferma=worker.ferma, avvia=worker.avvia))


def test_acceso_e_fermo_si_spegne_e_resta_spento():
    w = Worker(acceso=True, occupato=False)
    j = _jarvis(w)
    with _con(w):
        _gioco(j, True)
        assert w.fatti == ["ferma"] and not w.acceso and j.worker_da_riaccendere is False
        _gioco(j, False)
    assert w.fatti == ["ferma"] and not w.acceso          # nessuno lo stava usando: resta spento


def test_stava_lavorando_si_riaccende_a_fine_partita():
    w = Worker(acceso=True, occupato=True)
    j = _jarvis(w)
    with _con(w):
        _gioco(j, True)
        assert w.fatti == ["ferma"] and j.worker_da_riaccendere is True
        _gioco(j, False)
    assert w.fatti == ["ferma", ("avvia", True)] and w.acceso   # con lo spegnimento dopo 20 min senza richieste
    assert j.worker_da_riaccendere is False


def test_spento_non_si_tocca():
    w = Worker(acceso=False)
    j = _jarvis(w)
    with _con(w):
        _gioco(j, True)
        _gioco(j, False)
    assert w.fatti == []


def test_in_emergenza_e_il_cervello_di_jarvis_non_si_tocca():
    w = Worker(acceso=True, occupato=True)
    j = _jarvis(w, emergenza=True)
    with _con(w):
        _gioco(j, True)
        _gioco(j, False)
    assert w.fatti == [] and w.acceso


def test_partita_gia_finita_quando_tocca_al_thread():
    """Gioco che va e viene in fretta: il thread del "sì" arriva dopo il "no" e non spegne niente."""
    w = Worker(acceso=True, occupato=True)
    j = _jarvis(w)
    with _con(w):
        j.in_gioco = False                     # la partita è già finita
        Jarvis._worker_per_gioco(j, True)
    assert w.fatti == []


def test_errore_del_worker_non_ferma_jarvis():
    w = Worker(acceso=True, occupato=True)
    j = _jarvis(w)

    def rotto():
        raise RuntimeError("stop-server.ps1 non va")
    w.ferma = rotto
    with _con(w), mock.patch("jarvis.principale.log") as log:
        _gioco(j, True)
    assert any("worker locale" in str(c) for c in log.call_args_list)


def test_occupato_legge_slots_di_llama_server():
    class Finto(BaseHTTPRequestHandler):
        slots = [{"id": 0, "is_processing": False}]

        def log_message(self, *a):
            pass

        def do_GET(self):
            corpo = json.dumps(Finto.slots).encode()
            self.send_response(200 if self.path == "/slots" else 404)
            self.end_headers()
            self.wfile.write(corpo)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Finto)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with mock.patch.object(llm_locale, "indirizzo", lambda: f"http://127.0.0.1:{srv.server_address[1]}"):
            assert llm_locale.occupato() is False
            Finto.slots = [{"id": 0, "is_processing": False}, {"id": 1, "is_processing": True}]
            assert llm_locale.occupato() is True
        with mock.patch.object(llm_locale, "indirizzo", lambda: "http://127.0.0.1:9"):
            assert llm_locale.occupato() is False         # spento o non si sa: non occupato
    finally:
        srv.shutdown()


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
