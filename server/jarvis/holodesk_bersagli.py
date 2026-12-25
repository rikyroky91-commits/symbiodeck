"""Cosa c'è sotto il puntatore della mano (UI Automation), per la mira assistita di Holo Desk con Maverick acceso.

Un thread COM sempre pronto prende l'ultimo punto chiesto (i vecchi si scartano) e cerca il controllo cliccabile più
vicino: prima sotto il punto, poi su un anello di 8 punti attorno. Con la webcam la mano trema di qualche pixel e i
pulsanti piccoli (la X di una finestra, una voce di menu) si mancavano: il tocco va al centro del bersaglio.
Coordinate: si chiedono e si restituiscono pixel logici, come il resto del pannello (non DPI-aware); il thread è
DPI-aware e converte con `fattore_fisico()`.
"""
from __future__ import annotations

import ctypes
import math
import sys
import threading
import time

from jarvis.holodesk_tocco import fattore_fisico

TIPI_CLICCABILI = {
    "ButtonControl", "SplitButtonControl", "MenuItemControl", "HyperlinkControl", "ListItemControl",
    "TreeItemControl", "TabItemControl", "CheckBoxControl", "RadioButtonControl", "ComboBoxControl",
    "EditControl", "DataItemControl", "HeaderItemControl", "TitleBarControl",
}
ZONE = {"ScrollBarControl": "barra", "TitleBarControl": "titolo", "ListControl": "elenco", "TreeControl": "elenco",
        "DataGridControl": "elenco", "TableControl": "elenco"}
RAGGIO_ANELLO = 22          # pixel logici attorno al punto dove si cerca un bersaglio se sotto non c'è niente


def distanza_rett(x: float, y: float, r) -> float:
    """Distanza del punto dal rettangolo (l, t, r, b); 0 se è dentro."""
    dx = max(r[0] - x, 0.0, x - r[2])
    dy = max(r[1] - y, 0.0, y - r[3])
    return math.hypot(dx, dy)


def punto_di_tocco(x: float, y: float, bers: dict | None, raggio: float) -> tuple[float, float]:
    """Dove toccare: il punto stesso se non c'è un bersaglio vicino; il centro di un bersaglio piccolo; per uno grande
    (una riga di Esplora file, una casella di testo) il punto riportato dentro di qualche pixel."""
    if not bers or not bers.get("rect"):
        return x, y
    r = bers["rect"]
    if distanza_rett(x, y, r) > raggio:
        return x, y
    w, h = r[2] - r[0], r[3] - r[1]
    cx = (r[0] + r[2]) / 2 if w <= 64 else min(max(x, r[0] + 8), r[2] - 8)
    cy = (r[1] + r[3]) / 2 if h <= 48 else min(max(y, r[1] + 6), r[3] - 6)
    return cx, cy


class LettoreBersagli:
    def __init__(self):
        self._ev = threading.Event()
        self._richiesta: tuple[float, float] | None = None
        self._ultimo: dict | None = None
        self._blocco = threading.Lock()
        self._thread: threading.Thread | None = None
        self.errore = ""
        self._fattore = fattore_fisico()

    def richiedi(self, x: float, y: float) -> None:
        if sys.platform != "win32":
            return
        with self._blocco:
            self._richiesta = (float(x), float(y))
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._ciclo, daemon=True, name="holodesk-bersagli")
            self._thread.start()
        self._ev.set()

    def ultimo(self, x: float | None = None, y: float | None = None, eta_max: float = 0.6,
               dist_max: float = 60.0) -> dict | None:
        """L'ultimo bersaglio letto, se è fresco e (dato un punto) cercato abbastanza vicino a quel punto."""
        b = self._ultimo
        if not b or time.monotonic() - b["t"] > eta_max:
            return None
        if x is not None and math.hypot(b["q"][0] - x, b["q"][1] - y) > dist_max:
            return None
        return b

    def _ciclo(self) -> None:
        try:
            ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))   # per-monitor v2
        except Exception:
            pass
        try:
            import uiautomation as auto
        except ImportError:
            self.errore = "manca uiautomation"
            return
        with auto.UIAutomationInitializerInThread():
            while True:
                self._ev.wait()
                self._ev.clear()
                with self._blocco:
                    q, self._richiesta = self._richiesta, None
                if q is None:
                    continue
                try:
                    self._ultimo = self._cerca(auto, q)
                except Exception as e:      # app bloccata, elemento sparito: niente bersaglio
                    self.errore = repr(e)[:120]
                    self._ultimo = None

    def _cliccabile(self, auto, x: float, y: float):
        f = self._fattore
        c = auto.ControlFromPoint(int(x * f), int(y * f))
        for _ in range(4):
            if c is None:
                return None
            if c.ControlTypeName in TIPI_CLICCABILI:
                r = c.BoundingRectangle
                rect = (r.left / f, r.top / f, r.right / f, r.bottom / f)
                w, h = rect[2] - rect[0], rect[3] - rect[1]
                if 4 <= w <= 1400 and 4 <= h <= 400:      # niente pannelli giganti
                    return c, rect
                return None
            c = c.GetParentControl()
        return None

    def _zona(self, auto, x: float, y: float) -> str:
        """Di che cosa fa parte il punto: "barra" (di scorrimento), "titolo", "elenco" o "". In Esplora file il nome di un
        file è una casella di testo dentro una voce, e la barra del titolo è troppo larga per essere un bersaglio
        (misurato il 2026-12-25): il solo tipo del bersaglio non basta a decidere se un trascinamento scorre."""
        f = self._fattore
        c = auto.ControlFromPoint(int(x * f), int(y * f))
        for _ in range(5):
            if c is None:
                break
            z = ZONE.get(c.ControlTypeName)
            if z:
                return z
            c = c.GetParentControl()
        return ""

    def _cerca(self, auto, q) -> dict:
        x, y = q
        zona = self._zona(auto, x, y)
        if zona == "barra":         # niente mira: attirava il pizzico sul file più vicino
            return {"q": (x, y), "t": time.monotonic(), "rect": None, "nome": "", "tipo": "ScrollBar", "zona": zona}
        trovati = []
        ris = self._cliccabile(auto, x, y)
        if ris:
            trovati.append((0.0, ris))
        else:
            for k in range(8):
                a = k * math.pi / 4
                px, py = x + RAGGIO_ANELLO * math.cos(a), y + RAGGIO_ANELLO * math.sin(a)
                r2 = self._cliccabile(auto, px, py)
                if r2:
                    trovati.append((distanza_rett(x, y, r2[1]), r2))
        base = {"q": (x, y), "t": time.monotonic(), "rect": None, "nome": "", "tipo": "", "zona": zona}
        if not trovati:
            return base
        _, (c, rect) = min(trovati, key=lambda v: v[0])
        base.update(rect=rect, nome=(c.Name or "").strip()[:80], tipo=c.ControlTypeName.replace("Control", ""))
        return base
