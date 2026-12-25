"""Gira le clip di Touch OS e Holo Desk (dal 2026-12-25) senza riprendere nessuno e senza toccare il PC.

Davanti al riconoscimento c'è una mano disegnata (mano_disegnata.py), che nella clip non si vede: si vede la mano di vetro
che disegnano davvero Holo Desk e Touch OS (web/mano-vetro.js). Tutto il resto è vero: il riconoscimento
che la guarda (holodesk_processo), il motore che ne fa puntatore, clic, trascinamenti e zoom (jarvis/holodesk_mouse) e, per Holo Desk, la pagina servita
dal pannello, con cartelle, app e finestre finte. Per Touch OS la scrivania è finta (scrivania.html).

    python docs/clip/gira_mani.py touch|holo [cartella dei modelli]

I modelli delle mani sono quelli di server/holodesk-modelli. Servono Edge, OpenCV e Pillow."""
import json
import math
import sys
import tempfile
import threading
import time
from pathlib import Path

import cv2
import numpy as np

QUI = Path(__file__).resolve().parent
RADICE = QUI.parents[1]
sys.path[:0] = [str(RADICE / "server"), str(QUI)]
import mano_disegnata as md  # noqa: E402
from edge import Edge  # noqa: E402
from gira_clip import salva_gif  # noqa: E402

LATO = (1280, 800)
FPS = 25                # fotogrammi al secondo della webcam finta; nella GIF ne va uno su due


class Regista:
    """Muove la mano disegnata verso i bersagli guardando dove sta il puntatore, come fa chi la usa davvero."""

    def __init__(self, tracker, motore, applica, ogni):
        self.tracker, self.motore, self.applica, self.ogni = tracker, motore, applica, ogni
        self.sfondo, self.n, self.t = md.stanza(), 0, 100.0
        self.cam, self.vel = np.array([700.0, 470.0]), np.zeros(2)
        self.posa = {"pizzico": 0.0, "pugno": 0.0, "vittoria": 0.0}
        self.voluta = dict(self.posa)
        self.seconda = None             # distanza della seconda mano, in pixel della webcam
        self.dida = ("", "")
        self.vista, self.nascosta = None, False
        self.scadenza, self.tempi = time.time() + 85, {"mano": 0.0, "motore": 0.0, "foto": 0.0}

    def ora(self):
        return self.t

    def passo(self):
        if time.time() > self.scadenza:         # meglio fermarsi qui (e chiudere Edge) che farsi uccidere da fuori
            raise TimeoutError(f"la clip non finisce: ferma a «{self.dida[0]}», mano {self.cam.round()}")
        t = self.n / FPS
        for k, v in self.voluta.items():        # le dita impiegano tre-quattro fotogrammi, come dal vero
            self.posa[k] += max(-0.34, min(0.34, v - self.posa[k]))
        self.cam = np.clip(self.cam + self.vel, (150, 190), (1130, 600))       # chi la usa resta nell'inquadratura
        t0 = time.time()
        trema = np.array([1.1 * math.sin(6.3 * t) + .6 * math.sin(23 * t), math.sin(5.1 * t) + .6 * math.sin(27 * t)])
        im = self.sfondo.copy()
        x, y = self.cam + trema
        if self.nascosta:
            pass
        elif self.seconda is None:
            md.disegna(im, x, y, 92, ss=2, **self.posa)
        else:
            md.disegna(im, x + self.seconda / 2, y, 86, ss=2, **self.posa)
            md.disegna(im, x - self.seconda / 2, y, 86, ss=2, sinistra=True, **self.posa)
        self.t += 1 / FPS
        t1 = time.time()
        ris = self.tracker.analizza(im, specchia=False, ora=self.t)
        self.vista, self.mani = im, ris["mani"]
        self.applica(ris)
        self.n += 1
        t2 = time.time()
        if self.n % 2 == 0:
            self.ogni()
        for k, v in (("mano", t1 - t0), ("motore", t2 - t1), ("foto", time.time() - t2)):
            self.tempi[k] += v

    def fermo(self, secondi):
        self.vel[:] = 0
        for _ in range(round(secondi * FPS)):
            self.passo()

    def punta(self):
        p = self.motore.puntatori
        if p:
            return np.array([p[0]["x"] * LATO[0], p[0]["y"] * LATO[1]])
        return np.array(self.motore._c or (LATO[0] / 2, LATO[1] / 2), float)

    def vai(self, x, y, vicino=7, limite=4.0):
        """Porta il puntatore su (x, y): veloce da lontano, piano quando ci arriva."""
        for _ in range(round(limite * FPS)):
            err = np.array([x, y], float) - self.punta()
            if np.hypot(*err) < vicino:
                break
            voluta = err * 0.062
            forza = np.hypot(*voluta)
            if forza > 17:
                voluta *= 17 / forza
            self.vel += np.clip(voluta - self.vel, -4.5, 4.5)       # niente partenze di scatto
            self.passo()
        self.vel[:] = 0

    def dita(self, secondi=0.25, **posa):
        self.voluta = {"pizzico": 0.0, "pugno": 0.0, "vittoria": 0.0, **posa}
        self.fermo(secondi)

    def clic(self):
        self.dita(0.24, pizzico=1.0)
        self.dita(0.30)

    def allarga(self, da, a, secondi):
        for i in range(round(secondi * FPS)):
            self.seconda = da + (a - da) * i / (secondi * FPS)
            self.passo()

    def riposa(self, x=640, y=430):
        """La mano esce un momento e torna al centro dell'inquadratura."""
        self.nascosta = True
        self.fermo(0.5)
        self.cam[:], self.nascosta = (x, y), False
        self.fermo(0.4)

    def puntatori(self):
        """Quello che disegna Touch OS: i puntatori del motore, ognuno con la forma della sua mano."""
        forme = {m["slot"]: [[a[0] * 1280, a[1] * 720] for a in m["punti"]] for m in self.mani}
        return [{**p, "punti": forme.get(p.get("slot"))} for p in self.motore.puntatori]


def touch(tracker):
    from jarvis import holodesk_mouse as hm
    from jarvis.holodesk_presa import rettangolo_aggancio, zona_aggancio

    class Scrivania(hm.DriverPagina):
        """Il finto Windows: due finestre, una cartella che si apre col doppio clic, lo zoom sulle foto."""
        virtuale = False
        finestre = {"note": [760, 70, 420, 330], "foto": None}
        davanti_ora, zoom, preso = "note", 1.0, None

        def finestra_protetta(self):
            return False

        def sotto(self, x, y):
            for k in sorted(self.finestre, key=lambda k: k != self.davanti_ora):
                r = self.finestre[k]
                if r and r[0] <= x <= r[0] + r[2] and r[1] <= y <= r[1] + r[3]:
                    return k
            return None

        def doppio_clic(self, x, y):
            super().doppio_clic(x, y)
            if 120 <= x <= 224 and 110 <= y <= 225:
                self.finestre["foto"], self.davanti_ora = [60, 110, 560, 420], "foto"

        def zoom_ctrl(self, p):
            self.zoom = max(1.0, min(2.1, self.zoom * 1.12 ** p))

        @property
        def presa(self):
            return self

        def prendi(self, x, y):
            self.preso = self.sotto(x, y)
            if self.preso:
                self.davanti_ora, self.da = self.preso, (x, y, list(self.finestre[self.preso]))
            return bool(self.preso)

        def muovi(self, x, y):
            x0, y0, r = self.da
            self.finestre[self.preso] = [r[0] + x - x0, r[1] + y - y0, r[2], r[3]]

        def lascia(self, x, y, sw, sh, aggancia=True):
            dove = zona_aggancio(x, y, sw, sh) if aggancia else ""
            if dove:
                self.finestre[self.preso] = list(rettangolo_aggancio(dove, (0, 0, sw, sh - 52)))
            self.preso = None
            return dove

    d = Scrivania(*LATO)
    motore = hm.MouseManiVR(driver=d)
    motore.sistema = True
    edge, quadri, prima = Edge((QUI / "scrivania.html").as_uri()), [], [""]

    def ogni():
        s = motore.stato()
        x, y = r.punta()
        scena = json.dumps({
            "finestre": d.finestre, "davanti": d.davanti_ora, "zoom": d.zoom, "puntatori": r.puntatori(), "menu": s["menu"],
            "aggancio": s["aggancio"], "sopra": 120 <= x <= 224 and 110 <= y <= 225 and not d.finestre["foto"],
            "dida": r.dida}, default=float)
        if quadri and scena == prima[0]:        # niente di nuovo: Edge non rifà il fotogramma e lo scatto non arriverebbe
            quadri.append(quadri[-1])
            return
        prima[0] = scena
        edge.js(f"disegna({scena})")
        quadri.append(edge.foto())

    r = Regista(tracker, motore, lambda ris: motore.aggiorna(ris["mani"], ora=r.t), ogni)
    motore._orologio = r.ora
    try:
        r.dida = ("Muovi la mano", "Move your hand")
        r.fermo(0.5)
        r.vai(172, 172)
        r.fermo(0.2)
        r.dida = ("Due pizzichi: doppio clic", "Pinch twice: double click")
        r.dita(0.20, pizzico=1.0)
        r.dita(0.16)
        r.dita(0.20, pizzico=1.0)
        r.dita(0.5)
        r.dida = ("Pugno fermo: prendi la finestra", "Still fist: grab the window")
        r.vai(960, 230)
        r.dita(0.9, pugno=1.0)
        r.dida = ("Sul bordo si aggancia", "It snaps at the edge")
        r.vai(1279, 260, vicino=10)
        r.fermo(0.3)
        r.dita(0.8)
        r.dida = ("Due mani: ingrandisci", "Two hands: zoom")
        r.riposa()
        r.vai(470, 330)
        r.seconda = 250
        r.dita(0.5)
        r.voluta["pizzico"] = 1.0
        r.fermo(0.4)
        r.allarga(250, 520, 1.5)
        r.dita(0.3)
        r.seconda = None
        r.riposa()
        r.dida = ("Vittoria: il menu attorno alla mano", "Victory sign: a menu around your hand")
        r.vai(720, 330, vicino=40, limite=3.0)
        r.dita(1.0, vittoria=1.0)
        r.dita(0.2)
        if motore.menu:
            sw, sh = LATO
            voce = next(v for v in motore.stato()["menu"]["voci"] if v["nome"] == "Finestre")
            r.vai(voce["x"] * sw, voce["y"] * sh, vicino=14, limite=2.0)
        r.fermo(0.7)
    finally:
        print("fotogrammi", r.n, {k: round(v, 1) for k, v in r.tempi.items()}, flush=True)
        edge.chiudi()
    return "touch-os", quadri, [e["t"] for e in d.eventi if e["t"] != "dito"]


def holo(tracker):
    import pannello
    from jarvis import holodesk, holodesk_sistema as hs
    from jarvis.holodesk_mouse import DriverPagina
    tmp = Path(tempfile.mkdtemp(prefix="symbiodeck-clip-"))
    pannello.CONFIG = tmp / "config.json"
    voci = [("Foto vacanze", 1), ("Lavoro", 1), ("Musica", 1), ("Progetti", 1), ("Ricette", 1), ("Bilancio.xlsx", 0),
            ("Itinerario.pdf", 0), ("Lista spesa.txt", 0), ("Tramonto.jpg", 0)]
    G = holodesk.GestoreHoloDesk
    G.elenca_file = lambda self, p="": {"ok": True, "corrente": "C:/Demo/Desktop", "padre": "", "radici": {}, "voci": [
        {"nome": n, "percorso": "C:/Demo/Desktop/" + n, "cartella": bool(c), "dimensione": 0 if c else 48000,
         "estensione": "" if c else "." + n.rsplit(".", 1)[1]} for n, c in voci]}
    G._pagina_davanti = lambda self: True
    app = ["Calcolatrice", "Calendario", "Esplora file", "Foto", "Fotocamera", "Impostazioni", "Mappe", "Musica", "Note",
           "Orologio", "Paint", "Posta"]
    hs.elenca_app = lambda forza=False: [{"id": str(i), "nome": n, "appid": ""} for i, n in enumerate(app)]
    hs.finestre = lambda: [{"hwnd": i, "titolo": n, "processo": "demo.exe"} for i, n in enumerate(("Note", "Musica"), 1)]
    hs.icona_app = hs.icona_finestra = lambda *a: None
    s = pannello.ThreadingHTTPServer(("127.0.0.1", 0), pannello.Gestore)
    s.handle_error = lambda *a: None        # chiudendo Edge i flussi si interrompono: è normale
    s.cfg = {"token": "x" * 24, "token_pc": "clip", "jarvis": False, "app": [], "scorciatoie": [], "monitor_app": [], "lingua": "it"}
    s.tablet = {}
    s.campionatore = type("C", (), {"cond": threading.Condition(), "ultima": {
        "t": 1, "cpu": {"carico": 23}, "gpu": {"carico": 41}, "ram": {"usata": 14.2, "totale": 32}, "fps": {"ora": 0}}})()
    hd = G(tmp, usa_webcam_reale=False)
    pannello.Gestore.holodesk = lambda self: hd
    hd.driver_pagina.dim = tuple(map(float, LATO))
    hd._driver_windows = hd.mouse_vr.driver = DriverPagina(*LATO)       # mai il mouse vero di chi gira la clip
    threading.Thread(target=s.serve_forever, daemon=True).start()
    hd.avvia_holodesk()
    hd.webcam_attiva_nome = "Webcam"
    edge, quadri = Edge(f"http://127.0.0.1:{s.server_address[1]}/holodesk?tutorial=0#clip"), []
    edge.js("""(function () { var d = document.createElement("div"); d.id = "dida";
      d.style.cssText = "position:fixed;left:24px;bottom:24px;z-index:99;padding:14px 22px;border-radius:16px;background:#0f1116ee;color:#fff;font:650 27px Segoe UI;border:1px solid #ffffff30";
      document.body.appendChild(d); window.dida = function (a, b) { d.innerHTML = ""; d.append(a); var s = document.createElement("div");
      s.style.cssText = "font:400 18px Segoe UI;color:#b9c0cc"; s.textContent = b; d.append(s); }; })()""")

    def ogni():
        edge.js("dida(" + ",".join(json.dumps(x) for x in r.dida) + ")")
        time.sleep(0.03)                # la pagina riceve il fotogramma dal suo flusso
        quadri.append(edge.foto())

    def applica(ris):
        hd._ultimo_frame = cv2.flip(r.vista, 1)         # la pagina lo mostra specchiato, come una webcam vera
        hd._applica_mani(ris)

    def dove(selettore, fx=0.5, fy=0.5):
        x = edge.js(f"(function(){{var r=document.querySelector({json.dumps(selettore)}).getBoundingClientRect();"
                    f"return [r.left+r.width*{fx},r.top+r.height*{fy}]}})()")
        return x[0], x[1]

    r = Regista(tracker, hd.mouse_vr, applica, ogni)
    hd._orologio = hd.mouse_vr._orologio = r.ora
    try:
        r.dida = ("Holo Desk: il PC davanti alle mani", "Holo Desk: your PC in front of your hands")
        r.fermo(0.7)
        r.dida = ("Pizzica, tieni e sposta", "Pinch, hold and move")
        r.vai(*dove("#hp-telemetria .hp-testa", 0.35))
        r.fermo(0.2)
        r.dita(0.3, pizzico=1.0)
        x, y = r.punta()
        r.vai(x - 60, y + 330, vicino=14)
        r.dita(0.7)
        r.dida = ("Un pizzico apre le tue app", "One pinch opens your apps")
        r.vai(*dove(".dock-start"))
        r.fermo(0.2)
        r.clic()
        r.fermo(1.6)
        r.dida = ("App grandi, facili da prendere", "Large apps, easy to hit")
        r.vai(640, 420, vicino=20)
        r.fermo(0.4)
        r.dida = ("Vittoria: il menu attorno alla mano", "Victory sign: a menu around your hand")
        r.dita(1.1, vittoria=1.0)
        r.dita(0.9)
    finally:
        print("fotogrammi", r.n, {k: round(v, 1) for k, v in r.tempi.items()}, flush=True)
        edge.chiudi()
        hd.ferma_holodesk()
        s.shutdown()
    return "holo-desk", quadri, [e["t"] for e in hd.driver_pagina.eventi if e["t"] != "dito"]


if __name__ == "__main__":
    from holodesk_processo import TrackerMani
    modelli = Path(sys.argv[2]) if len(sys.argv) > 2 else RADICE / "server" / "holodesk-modelli"
    t0 = time.time()
    nome, quadri, eventi = {"touch": touch, "holo": holo}[sys.argv[1]](TrackerMani(modelli))
    print(len(quadri), "quadri in", round(time.time() - t0), "s · eventi del motore:", eventi)
    salva_gif(nome, quadri, (800, 500), 1000 * 2 // FPS, QUI)
