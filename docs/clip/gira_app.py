"""Scatta le foto dell'app Symbiodeck e gira il tour guidato, in italiano e in inglese (dal 2026-12-25).

    python docs/clip/gira_app.py [it|en]          senza lingua le fa tutte e due

Pagine vere con dati finti (server_demo.py): niente pannello, niente Jarvis, niente di chi gira le foto. Finisce in docs/app/."""
import sys
import threading
import time
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path[:0] = [str(QUI)]
import server_demo  # noqa: E402
from edge import Edge  # noqa: E402
from gira_clip import salva_gif  # noqa: E402
from PIL import Image  # noqa: E402

USCITA = QUI.parent / "app"
LATO = (1360, 880)
PAGINE = {"inizio": "", "scopri": "&scheda=scopri", "mani": "&scheda=mani", "impostazioni": "&scheda=regola",
          "guida": "&funzione=maverick", "sentinella": "&funzione=sentinella"}


def gira(lingua):
    s = server_demo.avvia(0, lingua)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{s.server_address[1]}/app.html?demo=1"
    edge = Edge(base, LATO)
    coda = "" if lingua == "it" else "-" + lingua
    try:
        for nome, dove in PAGINE.items():
            edge.chiedi("Page.navigate", url=base + dove)
            time.sleep(1.6)
            im = edge.foto().quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
            im.save(USCITA / f"{nome}{coda}.png", optimize=True)
        edge.chiedi("Page.navigate", url=base + "&tour=1")
        time.sleep(1.8)
        quadri = []
        while edge.js("!!document.querySelector('.tour')") and len(quadri) < 12:
            time.sleep(0.5)
            quadri.append(edge.foto())
            edge.js("document.querySelector('.tour .piede button:last-of-type').click()")
        salva_gif("tour" + coda, quadri, (1020, 660), 2600, USCITA)
    finally:
        edge.chiudi()
        s.shutdown()
    return lingua, len(quadri)


if __name__ == "__main__":
    USCITA.mkdir(exist_ok=True)
    for lingua in sys.argv[1:] or ("it", "en"):
        print(*gira(lingua), flush=True)
