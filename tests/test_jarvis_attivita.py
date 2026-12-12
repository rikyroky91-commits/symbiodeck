"""Tempo davanti al PC da ActivityWatch (jarvis/attivita.py, dal 2026-12-11). python tests/test_jarvis_attivita.py"""
import datetime as dt
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from jarvis import attivita  # noqa: E402

RICEVUTE = []


class _AW(BaseHTTPRequestHandler):
    def do_POST(self):
        RICEVUTE.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        corpo = json.dumps([[
            {"duration": 7800.0, "data": {"app": "Cyberpunk2077.exe"}},
            {"duration": 1800.0, "data": {"app": "firefox.exe"}},
            {"duration": 30.0, "data": {"app": "explorer.exe"}}]]).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *a):
        pass


def test_periodi():
    ora = dt.datetime(2026, 12, 12, 21, 30, tzinfo=dt.timezone(dt.timedelta(hours=1)))
    i, f = attivita.periodo("oggi", ora)
    assert i.hour == 0 and i.day == 12 and f == ora
    i, f = attivita.periodo("ieri", ora)
    assert i.day == 11 and f.day == 12 and f.hour == 0
    i, f = attivita.periodo("settimana", ora)
    assert i.day == 6


def test_riassunto_da_activitywatch():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _AW)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    testo = attivita.riassunto("oggi", url=f"http://127.0.0.1:{srv.server_port}/api/0")
    srv.shutdown()
    srv.server_close()
    assert "2 h 40 min in tutto" in testo and "Cyberpunk2077: 2 h 10 min" in testo and "firefox: 30 min" in testo
    assert "explorer" not in testo                       # meno di un minuto
    q = RICEVUTE[-1]
    assert len(q["timeperiods"]) == 1 and any("aw-watcher-window_" in r for r in q["query"])


def test_senza_activitywatch():
    assert "ActivityWatch non risponde" in attivita.riassunto(url="http://127.0.0.1:9/api/0")


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
