"""Edge senza finestra comandato dal canale di debug: serve a girare le clip e a scattare le foto della documentazione."""
import base64
import io
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "server")]
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


class Edge:
    """Edge senza finestra, con un profilo suo e temporaneo, comandato dal suo canale di debug."""

    def __init__(self, url, lato=(1280, 800)):
        from jarvis.pilota_live import WebSocketClient
        self.profilo = Path(tempfile.mkdtemp(prefix="symbiodeck-clip-"))
        self.p = subprocess.Popen([EDGE, "--headless=new", "--hide-scrollbars", "--remote-debugging-port=0",
                                   "--disable-renderer-backgrounding", "--disable-background-timer-throttling",
                                   # se no crede che la finestra sia coperta, smette di disegnare e gli scatti non arrivano
                                   "--disable-backgrounding-occluded-windows", "--disable-features=CalculateNativeWinOcclusion",
                                   f"--user-data-dir={self.profilo}", f"--window-size={lato[0]},{lato[1]}", "about:blank"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        porta = self.profilo / "DevToolsActivePort"
        for _ in range(100):
            if porta.exists() and porta.read_text().strip():
                break
            time.sleep(0.1)
        n = porta.read_text().split()[0]
        pagine = json.load(urllib.request.urlopen(f"http://127.0.0.1:{n}/json/list"))
        self.ws = WebSocketClient(next(x for x in pagine if x["type"] == "page")["webSocketDebuggerUrl"])
        self.n = 0
        self.chiedi("Emulation.setDeviceMetricsOverride", width=lato[0], height=lato[1], deviceScaleFactor=1, mobile=False)
        self.chiedi("Page.navigate", url=url)
        time.sleep(1.5)

    def chiedi(self, metodo, _attesa=8, **parametri):
        self.n += 1
        self.ws.invia_json({"id": self.n, "method": metodo, "params": parametri})
        while True:
            r = self.ws.ricevi_json(timeout=_attesa)
            if not isinstance(r, dict):         # chiuso, o niente entro il tempo
                raise RuntimeError(f"Edge non risponde a {metodo}")
            if r.get("id") == self.n:
                return r.get("result") or {}

    def js(self, testo):
        r = self.chiedi("Runtime.evaluate", expression=testo, awaitPromise=True, returnByValue=True)
        if r.get("exceptionDetails"):
            raise RuntimeError(r["exceptionDetails"])
        return (r.get("result") or {}).get("value")

    def foto(self):
        self.js("new Promise(function (f) { requestAnimationFrame(function () { requestAnimationFrame(f); }); })")
        for giro in range(4):               # ogni tanto Edge senza finestra salta uno scatto: basta richiederlo
            try:
                dati = self.chiedi("Page.captureScreenshot", _attesa=2 + giro, format="jpeg", quality=95)["data"]
                break
            except RuntimeError:
                if giro == 3:
                    raise
        return Image.open(io.BytesIO(base64.b64decode(dati))).convert("RGB")

    def chiudi(self):
        try:
            self.ws.invia_json({"id": 0, "method": "Browser.close"})
            self.p.wait(5)
        except Exception:       # noqa: BLE001
            self.p.terminate()
