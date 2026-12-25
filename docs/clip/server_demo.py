"""Le pagine di web/ con dati finti, senza pannello né Jarvis: per provare la grafica e girare le clip del README.

    python docs/clip/server_demo.py [porta] [lingua]
    http://127.0.0.1:8765/app.html?demo=1            l'app (&scheda=scopri, &tour=1, &funzione=maverick)
    http://127.0.0.1:8765/index.html?demo=1          Jarvis sul tablet

Ascolta solo su questo PC e serve soltanto web/ e le immagini di docs/."""
import json
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
LINGUE = {"it": "Italiano", "en": "English", "zh": "中文", "ru": "Русский", "de": "Deutsch", "fr": "Français", "es": "Español"}


class Demo(SimpleHTTPRequestHandler):
    lingua = "it"

    def translate_path(self, path):
        p = path.split("?")[0]
        if p.startswith("/foto/") and p.lower().endswith((".png", ".gif", ".jpg")):
            f = (RADICE / "docs" / p[6:]).resolve()
            return str(f if (RADICE / "docs").resolve() in f.parents else RADICE / "web" / "non-c-e")
        return super().translate_path(path)

    def do_GET(self):
        if self.path.split("?")[0] != "/lingua.json":
            return super().do_GET()
        corpo = json.dumps({"lingua": self.lingua, "lingue": LINGUE}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a):
        pass


def avvia(porta=8765, lingua="it"):
    classe = type("DemoLingua", (Demo,), {"lingua": lingua})
    return ThreadingHTTPServer(("127.0.0.1", porta), partial(classe, directory=str(RADICE / "web")))


if __name__ == "__main__":
    s = avvia(int(sys.argv[1]) if len(sys.argv) > 1 else 8765, sys.argv[2] if len(sys.argv) > 2 else "it")
    print(f"http://127.0.0.1:{s.server_address[1]}/app.html?demo=1", flush=True)
    s.serve_forever()
