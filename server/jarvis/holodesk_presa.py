"""Il pugno prende una finestra di Windows: la sposti con la mano e la lasci dove vuoi (2026-12-25).

Come trascinare la barra del titolo, ma da qualunque punto della finestra e senza doverla centrare: con la webcam la
barra del titolo è una striscia di 30 pixel. Lasciata sul bordo sinistro o destro la finestra occupa metà schermo, in
alto lo occupa tutto (come l'aggancio di Windows 11).
Coordinate in pixel logici, come il resto del motore delle mani (il pannello non è DPI-aware).
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

# desktop, barra delle applicazioni e menu di sistema non si spostano
INTOCCABILI = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow",
               "XamlExplorerHostIslandWindow", "TopLevelWindowForOverflowXamlIsland", "#32768"}
BORDO = 26              # pixel logici dal bordo dello schermo entro cui la finestra si aggancia


def zona_aggancio(x: float, y: float, sw: float, sh: float) -> str:
    """"sinistra", "destra", "tutto" o "" secondo dove si lascia la finestra."""
    if x <= BORDO:
        return "sinistra"
    if x >= sw - 1 - BORDO:
        return "destra"
    return "tutto" if y <= BORDO else ""


def rettangolo_aggancio(dove: str, area) -> tuple[int, int, int, int] | None:
    """(x, y, larghezza, altezza) dell'aggancio dentro l'area di lavoro (l, t, r, b)."""
    l, t, r, b = area
    meta = (r - l) // 2
    return {"sinistra": (l, t, meta, b - t), "destra": (l + meta, t, r - l - meta, b - t),
            "tutto": (l, t, r - l, b - t)}.get(dove)


class PresaFinestra:
    def __init__(self):
        self.hwnd = None
        self._rett = (0, 0, 0, 0)
        self._u = None
        if sys.platform == "win32":
            u = ctypes.WinDLL("user32", use_last_error=True)
            u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
            u.GetAncestor.argtypes, u.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
            u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
            u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
            u.IsZoomed.argtypes = u.SetForegroundWindow.argtypes = [wintypes.HWND]
            u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            self._u = u

    def _dimensioni(self, h):
        r = wintypes.RECT()
        self._u.GetWindowRect(h, ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def _area_lavoro(self):
        r = wintypes.RECT()
        self._u.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)          # SPI_GETWORKAREA
        return r.left, r.top, r.right, r.bottom

    def prendi(self, x: float, y: float) -> bool:
        """La finestra sotto il punto, se si può spostare."""
        self.hwnd = None
        if self._u is None:
            return False
        h = self._u.WindowFromPoint(wintypes.POINT(int(x), int(y)))
        h = self._u.GetAncestor(h, 2) if h else None
        if not h:
            return False
        buf = ctypes.create_unicode_buffer(128)
        self._u.GetClassNameW(h, buf, 128)
        if buf.value in INTOCCABILI or not self._u.GetWindowLongW(h, -16) & 0x00C00000:      # senza barra del titolo
            return False
        self.hwnd, self._rett, self._punto = h, self._dimensioni(h), (float(x), float(y))
        self._mossa = False
        return True

    def muovi(self, x: float, y: float) -> None:
        if not self.hwnd:
            return
        if not self._mossa:
            self._mossa = True
            if self._u.IsZoomed(self.hwnd):
                # massimizzata: torna alla sua misura sotto la mano, come quando la si trascina dalla barra del titolo
                l, t, w, h = self._rett
                fx, fy = (self._punto[0] - l) / max(1, w), (self._punto[1] - t) / max(1, h)
                self._u.ShowWindow(self.hwnd, 9)                                               # SW_RESTORE
                _, _, w, h = self._dimensioni(self.hwnd)
                self._rett = (int(self._punto[0] - fx * w), int(self._punto[1] - fy * h), w, h)
            self._u.SetForegroundWindow(self.hwnd)
        l, t, w, h = self._rett
        self._u.SetWindowPos(self.hwnd, None, int(l + x - self._punto[0]), int(t + y - self._punto[1]), 0, 0,
                             0x0001 | 0x0004 | 0x0010 | 0x4000)      # stessa misura e ordine, senza attendere la finestra

    def lascia(self, x: float, y: float, sw: float, sh: float, aggancia: bool = True) -> str:
        """Lascia la finestra; restituisce dove si è agganciata ("" = dov'era la mano)."""
        h, self.hwnd = self.hwnd, None
        if not h or not self._mossa or not aggancia:
            return ""
        dove = zona_aggancio(x, y, sw, sh)
        if dove == "tutto":
            self._u.ShowWindow(h, 3)                                                           # SW_MAXIMIZE
        elif dove:
            px, py, w, a = rettangolo_aggancio(dove, self._area_lavoro())
            self._u.SetWindowPos(h, None, px, py, w, a, 0x0004 | 0x0010)
        return dove
