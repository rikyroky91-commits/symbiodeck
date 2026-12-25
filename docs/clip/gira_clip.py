"""Gira le clip del README (dal 2026-12-16): fotogrammi della demo di Jarvis (web/index.html?demo=1) presi con Edge
senza finestra e con il tempo virtuale, poi una GIF; più gli screenshot del vetro. Niente ffmpeg: serve solo Pillow.

    python -m http.server 8765 -d web          (in un altro terminale)
    python docs/clip/gira_clip.py docs/clip

I profili di Edge e i fotogrammi restano nella cartella temporanea del sistema."""
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from edge import EDGE  # noqa: E402

QUI = Path(tempfile.gettempdir()) / "symbiodeck-clip"
QUI.mkdir(exist_ok=True)
USCITA = Path(sys.argv[1]) if __name__ == "__main__" and len(sys.argv) > 1 else Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8765"


def foto(url, file, tempo_ms, lato=(960, 600), lavoratore=0):
    file = Path(file)
    if file.exists():
        file.unlink()
    profilo = QUI / f"profilo-{lavoratore}"
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={profilo}",
                    f"--window-size={lato[0]},{lato[1]}", f"--virtual-time-budget={tempo_ms}",
                    f"--screenshot={file}", url], capture_output=True, timeout=60)
    limite = time.time() + 40
    while time.time() < limite:
        if file.exists() and file.stat().st_size > 1000:
            time.sleep(0.3)
            return file
        time.sleep(0.2)
    raise RuntimeError(f"nessuno screenshot: {file}")


def clip(nome, url, da, a, passo, lavoratori=1, lato=(960, 600), scala=(800, 500), ms=110):
    cartella = QUI / nome
    cartella.mkdir(exist_ok=True)
    if len(sys.argv) > 2 and sys.argv[2] == "--solo-gif":    # rifà la GIF dai fotogrammi già presi
        file = sorted(cartella.glob("*.png"))
        return salva_gif(nome, file, scala, ms)
    tempi = list(range(da, a, passo))
    with ThreadPoolExecutor(lavoratori) as pool:
        file = list(pool.map(lambda it: foto(url, cartella / f"{it[0]:04d}.png", it[1], lato, it[0] % lavoratori),
                             enumerate(tempi)))
    salva_gif(nome, file, scala, ms)


def salva_gif(nome, file, scala, ms, uscita=None):
    immagini = [(f if isinstance(f, Image.Image) else Image.open(f)).convert("RGB").resize(scala, Image.LANCZOS) for f in file]
    # una tavolozza sola per tutta la GIF, presa da un mosaico di fotogrammi sparsi: copre tutti gli stati
    # (azzurro in ascolto, ambra al lavoro, verde quando parla), altrimenti un colore diventa grigio
    scelti = immagini[::max(1, len(immagini) // 16)]
    mosaico = Image.new("RGB", (scala[0], scala[1] * len(scelti)))
    for i, im in enumerate(scelti):
        mosaico.paste(im, (0, i * scala[1]))
    tavolozza = mosaico.quantize(colors=224, method=Image.Quantize.MEDIANCUT)
    fotogrammi = [im.quantize(palette=tavolozza, dither=Image.Dither.NONE) for im in immagini]
    destinazione = (uscita or USCITA) / f"{nome}.gif"
    fotogrammi[0].save(destinazione, save_all=True, append_images=fotogrammi[1:], duration=ms, loop=0,
                       optimize=True, disposal=1)
    print(nome, len(fotogrammi), "fotogrammi,", destinazione.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    USCITA.mkdir(parents=True, exist_ok=True)
    solo_gif = len(sys.argv) > 2 and sys.argv[2] == "--solo-gif"
    # statici del vetro
    if not solo_gif:
        foto(f"{BASE}/index.html?demo=1&f=1", USCITA / "jarvis-vetro.png", 9000)
        foto(f"{BASE}/index.html?demo=pannello&f=2", USCITA / "pannello-vetro.png", 4000)
        foto(f"{BASE}/configura.html?f=3", USCITA / "configura-vetro.png", 3000, lato=(1280, 860))
        foto(f"{BASE}/impostazioni.html?f=4", USCITA / "impostazioni-vetro.png", 3000, lato=(1280, 860))
        print("statici fatti")
    # la clip: il copione della demo (~17 s), un fotogramma ogni 140 ms
    clip("jarvis-demo", f"{BASE}/index.html?demo=1&c=1", 300, 17500, 140)
