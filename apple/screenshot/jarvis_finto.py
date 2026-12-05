"""Jarvis finto per gli screenshot dell'app iPhone/Apple Watch (workflow jarvis-screenshot.yml).

Risponde come server/jarvis sulla porta 47802 con dati di esempio: nessun PC, nessun dato personale.
Uso: python3 apple/screenshot/jarvis_finto.py
"""
import json
import math
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

INIZIO = time.time()
EVENTI = [
    {"chi": "azione", "testo": "Pulizia dei file temporanei"},
    {"chi": "azione", "testo": "Apro Steam"},
    {"chi": "jarvis", "testo": "Fatto: 6,1 GB liberati e Steam è aperto. Buona partita!"},
]


def sistemi():
    t = time.time() - INIZIO
    return {
        "stato": "riposo", "lavoro": False, "emergenza": False, "privata": False, "gioco": True, "azione": None,
        "allarme": {"attiva": False, "armata": False},
        "promemoria": [{"testo": "Chiamare il meccanico", "ora": "domani 9:00"},
                       {"testo": "Backup delle foto", "ora": "sab 18:00"}],
        "pc": {"cpu": {"carico": 38 + 6 * math.sin(t), "temp": 66, "clock": 5320, "watt": 92},
               "gpu": {"carico": 96, "temp": 72, "clock": 1905, "watt": 318},
               "ram": {"usata": 17900, "totale": 32768},
               "fps": {"ora": 141, "media": 139, "low1": 112},
               "primo_piano": {"titolo": "Cyberpunk 2077", "processo": "game.exe"}},
        "rapporto": "Tutto regolare: scheda video al 96% a 72 gradi, 141 FPS in Cyberpunk 2077.",
        "conferma": None,
    }


class Gestore(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def manda(self, dati):
        corpo = json.dumps(dati, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/jarvis/sistemi":
            return self.manda(sistemi())
        if u.path == "/jarvis/eventi":
            dopo = int((parse_qs(u.query).get("dopo") or ["0"])[0])
            nuovi = EVENTI[dopo:]
            return self.manda({"ultimo": len(EVENTI), "messaggi": nuovi, "stato": "riposo", "lavoro": False,
                               "emergenza": False, "conferma": None})
        return self.manda({})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.startswith("/jarvis/chiedi"):
            return self.manda({"risposta": "Sul disco C hai 182 GB liberi. Tolgo i 6 GB di file temporanei e apro Steam.",
                               "ultimo": 0, "lavoro": True, "conferma": None})
        return self.manda({"ok": True})


ThreadingHTTPServer(("127.0.0.1", 47802), Gestore).serve_forever()
