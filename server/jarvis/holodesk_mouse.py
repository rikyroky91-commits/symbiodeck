"""Mouse VR a mani libere per Holo Desk: puntatore, clic, doppio clic, drag&drop file/cartelle, tasto destro,
scroll a due dita e pinch-in / pinch-out (Ctrl+Rotella o ridimensiona finestra).

Progettato su richiesta dell'utente (2026-12-19):
- **Una mano**:
  - `indice` / `mano_aperta`: muove il mouse reale di Windows (con margine attivo comodo + smorzamento anti-tremolio).
  - `pinch` rapido (pollice+indice, < 0,32 s): **clic sinistro** (seleziona file/cartella/pulsante).
  - **Doppio `pinch`** (< 0,48 s): **doppio clic** (apre cartella/file/app).
  - `pinch` tenuto e mosso: **drag & drop** (afferra e sposta cartelle, file e barre finestre vere di Windows!).
  - `pinch_medio` (pollice+medio, tenuto >= 0,18 s): **clic destro** (menu contestuale).
  - `vittoria` (indice+medio) su/giù: **scroll verticale fluido** (come un trackpad / visore VR).
- **Due mani insieme in `pinch`**:
  - Allontana (**pinch out**) → `Ctrl + Rotella SU` (ingrandisce icone/cartelle/zoom browser) oppure ingrandisce
    la finestra attiva (`modalita_zoom="finestra"`).
  - Avvicina (**pinch in**) → `Ctrl + Rotella GIÙ` (rimpicciolisce icone/cartelle/zoom) oppure rimpicciolisce
    la finestra attiva (`modalita_zoom="finestra"`).
- **Sicurezza**:
  - Se muovi il mouse fisico, `MouseManiVR` si mette in pausa automatica per 3 s (non ti ruba il puntatore!).
  - `ferma()` / `Esc` rilascia SEMPRE il pulsante sinistro se era premuto (mai trascinamento bloccato).
"""
from __future__ import annotations

import ctypes
import math
import sys
import time
from ctypes import wintypes

if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    _user32.GetSystemMetrics.restype = ctypes.c_int
    _user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    _user32.SetCursorPos.restype = wintypes.BOOL
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    _user32.GetCursorPos.restype = wintypes.BOOL
    _user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
    _user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t]
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, wintypes.UINT]
else:
    _user32 = None

_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_WHEEL = 0x0800
_VK_CONTROL = 0x11
_KEYEVENTF_KEYUP = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010


def _dimensione_schermo() -> tuple[int, int]:
    if _user32 is None:
        return (1920, 1080)
    return max(320, int(_user32.GetSystemMetrics(0))), max(240, int(_user32.GetSystemMetrics(1)))


def _posizione_cursore() -> tuple[int, int]:
    if _user32 is None:
        return (0, 0)
    pt = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


class _DriverReale:
    """Invia input reali a Windows via Win32 user32."""

    def schermo(self) -> tuple[int, int]:
        return _dimensione_schermo()

    def cursore(self) -> tuple[int, int]:
        return _posizione_cursore()

    def sposta(self, x: int, y: int) -> None:
        if _user32 is not None:
            _user32.SetCursorPos(int(x), int(y))

    def sinistra_giu(self) -> None:
        if _user32 is not None:
            _user32.mouse_event(_MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)

    def sinistra_su(self) -> None:
        if _user32 is not None:
            _user32.mouse_event(_MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    def clic_destro(self) -> None:
        if _user32 is not None:
            _user32.mouse_event(_MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
            _user32.mouse_event(_MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)

    def rotella(self, delta: int) -> None:
        if _user32 is not None and delta:
            _user32.mouse_event(_MOUSEEVENTF_WHEEL, 0, 0, int(delta) & 0xFFFFFFFF, 0)

    def zoom_ctrl(self, passi: int) -> None:
        if _user32 is None or not passi:
            return
        _user32.keybd_event(_VK_CONTROL, 0, 0, 0)
        try:
            _user32.mouse_event(_MOUSEEVENTF_WHEEL, 0, 0, int(passi * 120) & 0xFFFFFFFF, 0)
        finally:
            _user32.keybd_event(_VK_CONTROL, 0, _KEYEVENTF_KEYUP, 0)

    def scala_finestra_attiva(self, fattore: float) -> bool:
        if _user32 is None:
            return False
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return False
        r = wintypes.RECT()
        _user32.GetWindowRect(hwnd, ctypes.byref(r))
        w, h = r.right - r.left, r.bottom - r.top
        if w < 160 or h < 120:
            return False
        sw, sh = _dimensione_schermo()
        nw = max(320, min(sw, int(round(w * fattore))))
        nh = max(220, min(sh, int(round(h * fattore))))
        cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        nx = max(0, min(sw - nw, cx - nw // 2))
        ny = max(0, min(sh - nh, cy - nh // 2))
        return bool(_user32.SetWindowPos(hwnd, None, nx, ny, nw, nh, _SWP_NOZORDER | _SWP_NOACTIVATE))


class MouseManiVR:
    """Trasforma le mani tracciate da Holo Desk in controllo completo stile visore VR sul desktop Windows."""

    PINCH_MIN_S = 0.08          # un pizzico conta come clic solo se dura almeno così (niente clic da un fotogramma)
    VELOCITA_MAX_CLIC = 0.35    # sopra questa velocità della mano il pizzico non preme (frazioni d'inquadratura/s)
    LIBERO_FRAME = 2            # fotogrammi senza pizzico prima di rilasciare il tasto

    def __init__(self, driver=None, orologio=time.monotonic, margine: float = 0.30,
                 deadzone_px: float = 3.0):
        self.driver = driver or _DriverReale()
        self._orologio = orologio
        # di serie una zona al centro grande il 40% dell'inquadratura: con la zona che segue la mano (_mappa) basta
        # anche con la camera lontana; «Calibra» la adatta al braccio dell'utente
        self.margine = max(0.0, min(0.40, float(margine)))
        self.deadzone_px = max(0.0, float(deadzone_px))

        self.attivo = False
        # zona dell'inquadratura (x0, x1, y0, y1, 0..1) che copre tutto lo schermo: di serie i margini fissi, poi quella
        # della calibrazione (con la camera lontana la mano si muove in un pezzo piccolo dell'immagine)
        self.zona = (self.margine, 1.0 - self.margine, self.margine, 1.0 - self.margine)
        self.modalita_zoom = "zoom"     # "zoom" (Ctrl+Rotella) | "finestra" (ridimensiona finestra attiva)
        self.sensibilita = 1.0

        self._sx: float | None = None
        self._sy: float | None = None
        self._ultimo_xy_inviato: tuple[int, int] | None = None
        self._pausa_fino = 0.0

        # Stato clic / drag / doppio clic. Il pizzico preme il tasto solo se dura PINCH_MIN_S con la mano quasi
        # ferma, e lo rilascia dopo LIBERO_FRAME fotogrammi senza pizzico (un fotogramma ballerino non lascia cadere
        # un trascinamento): dal vivo i clic partivano da soli muovendo la mano
        self._pinch_inizio: float | None = None
        self._libero_frame = 0
        self._storia: list[tuple[float, float, float]] = []
        self._sinistro_giu = False
        self._pinch_da = 0.0
        self._pinch_xy_ini: tuple[int, int] = (0, 0)
        self._ultimo_tap_t = 0.0
        self._ultimo_tap_xy: tuple[int, int] = (0, 0)

        # Stato tasto destro
        self._destro_inviato = False
        self._destro_da = 0.0

        # Stato scroll a 2 dita ("vittoria")
        self._scroll_y_prec: float | None = None

        # Stato pinch-to-zoom a 2 mani
        self._zoom_dist_prec: float | None = None
        self._zoom_accum = 0.0
        self._zoom_ultimo_t = 0.0

        # Feedback visuale per l'HUD di Holo Desk
        self.azione_hud = ""
        self.azione_hud_fino = 0.0
        self.zoom_barra: dict | None = None

    def imposta_zona(self, x0: float, x1: float, y0: float, y1: float) -> tuple:
        """La zona dell'inquadratura che diventa tutto lo schermo (almeno 8% per lato, dentro 0..1)."""
        x0, x1 = sorted((max(0.0, min(1.0, float(x0))), max(0.0, min(1.0, float(x1)))))
        y0, y1 = sorted((max(0.0, min(1.0, float(y0))), max(0.0, min(1.0, float(y1)))))
        if x1 - x0 < 0.08:
            c = (x0 + x1) / 2
            x0, x1 = max(0.0, c - 0.04), min(1.0, c + 0.04)
        if y1 - y0 < 0.08:
            c = (y0 + y1) / 2
            y0, y1 = max(0.0, c - 0.04), min(1.0, c + 0.04)
        self.zona = (round(x0, 4), round(x1, 4), round(y0, 4), round(y1, 4))
        self._sx = self._sy = None
        return self.zona

    def _mappa(self, nx: float, ny: float) -> tuple[int, int]:
        """Mappa coordinate normalizzate webcam (0..1) sullo schermo reale secondo la zona attiva. La zona segue la
        mano: oltre un bordo si sposta con lei (il cursore resta sul bordo e torna indietro subito). Così gli angoli si
        raggiungono sempre, anche se l'utente si è spostato sulla sedia dopo la calibrazione."""
        x0, x1, y0, y1 = self.zona
        nx, ny = float(nx), float(ny)
        if nx < x0:
            x1, x0 = x1 - (x0 - nx), nx
        elif nx > x1:
            x0, x1 = x0 + (nx - x1), nx
        if ny < y0:
            y1, y0 = y1 - (y0 - ny), ny
        elif ny > y1:
            y0, y1 = y0 + (ny - y1), ny
        self.zona = (x0, x1, y0, y1)
        ux = max(0.0, min(1.0, (float(nx) - x0) / max(0.02, x1 - x0)))
        uy = max(0.0, min(1.0, (float(ny) - y0) / max(0.02, y1 - y0)))
        sw, sh = self.driver.schermo()
        return int(round(ux * (sw - 1))), int(round(uy * (sh - 1)))

    def _segna_hud(self, testo: str, durata_s: float = 0.7) -> None:
        self.azione_hud = testo
        self.azione_hud_fino = self._orologio() + durata_s

    def _rilascia_sinistro(self) -> None:
        if self._sinistro_giu:
            try:
                self.driver.sinistra_su()
            finally:
                self._sinistro_giu = False

    def ferma(self) -> None:
        """Rilascia sempre eventuali pulsanti tenuti premuti e azzera lo stato."""
        self._rilascia_sinistro()
        self._sx = self._sy = None
        self._scroll_y_prec = None
        self._zoom_dist_prec = None
        self._zoom_accum = 0.0
        self._destro_inviato = False
        self.zoom_barra = None
        self.azione_hud = ""

    def imposta_attivo(self, attivo: bool) -> None:
        val = bool(attivo)
        if not val:
            self.ferma()
        self.attivo = val

    def cursore_normalizzato(self) -> list[float] | None:
        """Dove il mouse VR ha messo davvero il cursore (0..1 sullo schermo), dopo margine e smorzamento: l'overlay
        di Touch OS disegna lì l'anello della mano, così coincide con la freccia di Windows."""
        if not self.attivo or self._ultimo_xy_inviato is None:
            return None
        sw, sh = self.driver.schermo()
        x, y = self._ultimo_xy_inviato
        return [round(x / max(1, sw - 1), 4), round(y / max(1, sh - 1), 4)]

    def stato(self) -> dict:
        ora = self._orologio()
        return {
            "attivo": self.attivo,
            "modalita_zoom": self.modalita_zoom,
            "zona": list(self.zona),
            "trascinando": self._sinistro_giu,
            "in_pausa_mouse_fisico": ora < self._pausa_fino,
            "azione": self.azione_hud if ora <= self.azione_hud_fino else "",
            "zoom_barra": self.zoom_barra,
        }

    def aggiorna(self, mani: list[dict], ora: float | None = None) -> dict:
        """Elabora il frame corrente delle mani (0, 1 o 2) e applica le azioni OS."""
        t = self._orologio() if ora is None else float(ora)
        self.zoom_barra = None
        if not self.attivo:
            return self.stato()

        if not mani:
            self._rilascia_sinistro()
            self._pinch_inizio, self._storia = None, []
            self._scroll_y_prec = None
            self._zoom_dist_prec = None
            self._destro_inviato = False
            return self.stato()

        # Rispetta il mouse fisico: se l'utente l'ha spostato di colpo (> 90 px), pausa automatica 3 s
        cur_reale = self.driver.cursore()
        if self._ultimo_xy_inviato is not None and not self._sinistro_giu:
            dist_ext = math.hypot(cur_reale[0] - self._ultimo_xy_inviato[0],
                                  cur_reale[1] - self._ultimo_xy_inviato[1])
            if dist_ext > 90:
                self._pausa_fino = t + 3.0
                self._ultimo_xy_inviato = cur_reale
                self._segna_hud("PAUSA (mouse fisico)", 1.5)
                return self.stato()
        if t < self._pausa_fino:
            return self.stato()

        # ── Modalità 2 MANI: Pinch-in / Pinch-out (Zoom o ridimensiona finestra) ──
        if len(mani) >= 2 and mani[0].get("pizzico") and mani[1].get("pizzico"):
            self._rilascia_sinistro()
            self._scroll_y_prec = None
            c0 = mani[0].get("cursore") or [0.3, 0.5]
            c1 = mani[1].get("cursore") or [0.7, 0.5]
            dist = math.hypot(c1[0] - c0[0], c1[1] - c0[1])
            self.zoom_barra = {
                "x0": c0[0], "y0": c0[1], "x1": c1[0], "y1": c1[1],
                "dist": round(dist, 3), "modo": self.modalita_zoom,
            }
            if self._zoom_dist_prec is not None:
                delta = dist - self._zoom_dist_prec
                if self.modalita_zoom == "finestra":
                    if abs(delta) >= 0.035 and (t - self._zoom_ultimo_t) >= 0.09:
                        fattore = max(0.84, min(1.18, 1.0 + delta * 1.45 * self.sensibilita))
                        self.driver.scala_finestra_attiva(fattore)
                        self._segna_hud("FINESTRA +" if delta > 0 else "FINESTRA −", 0.55)
                        self._zoom_dist_prec = dist
                        self._zoom_ultimo_t = t
                else:
                    self._zoom_accum += delta * 18.0 * self.sensibilita
                    passi = int(self._zoom_accum)
                    if passi != 0:
                        self.driver.zoom_ctrl(passi)
                        self._zoom_accum -= passi
                        self._segna_hud(f"ZOOM {'+' if passi > 0 else '−'}", 0.55)
                        self._zoom_ultimo_t = t
                    self._zoom_dist_prec = dist
            else:
                self._zoom_dist_prec = dist
            return self.stato()

        self._zoom_dist_prec = None
        self._zoom_accum = 0.0

        # ── Modalità 1 MANO: Puntatore, clic, doppio clic, drag&drop, destro, scroll ──
        m0 = mani[0]
        gesto = str(m0.get("gesto") or "")
        cur = m0.get("cursore") or [0.5, 0.5]

        # Scroll verticale a due dita (gesto "vittoria")
        if gesto == "vittoria" and not m0.get("pizzico"):
            self._rilascia_sinistro()
            if self._scroll_y_prec is not None:
                dy = self._scroll_y_prec - float(cur[1])
                if abs(dy) > 0.012:
                    delta = int(round(dy * 900.0 * self.sensibilita))
                    self.driver.rotella(delta)
                    self._segna_hud("SCORRI SU" if dy > 0 else "SCORRI GIÙ", 0.4)
            self._scroll_y_prec = float(cur[1])
            return self.stato()
        self._scroll_y_prec = None

        # Mappa e smussa la posizione cursore (solo con indice, pinch, mano aperta o pinch_medio)
        tx, ty = self._mappa(cur[0], cur[1])
        if self._sx is None or self._sy is None:
            self._sx, self._sy = float(tx), float(ty)
        else:
            vel = math.hypot(tx - self._sx, ty - self._sy)
            if vel >= self.deadzone_px:
                alpha = 0.25 + 0.55 * min(1.0, vel / 180.0)
                self._sx += alpha * (tx - self._sx)
                self._sy += alpha * (ty - self._sy)
        ix, iy = int(round(self._sx)), int(round(self._sy))
        if self._ultimo_xy_inviato != (ix, iy):
            self.driver.sposta(ix, iy)
            self._ultimo_xy_inviato = (ix, iy)

        # Tasto destro (pollice + medio)
        if m0.get("pinch_medio") and not m0.get("pizzico"):
            if self._destro_da == 0.0:
                self._destro_da = t
            elif not self._destro_inviato and (t - self._destro_da) >= 0.16:
                self._rilascia_sinistro()
                self.driver.clic_destro()
                self._destro_inviato = True
                self._segna_hud("CLIC DESTRO", 0.7)
            return self.stato()
        self._destro_da = 0.0
        self._destro_inviato = False

        # velocità della mano negli ultimi ~150 ms (in frazioni d'inquadratura al secondo)
        self._storia = [s for s in self._storia if t - s[0] <= 0.15] + [(t, float(cur[0]), float(cur[1]))]
        t_a, x_a, y_a = self._storia[0]
        velocita = math.hypot(cur[0] - x_a, cur[1] - y_a) / max(0.05, t - t_a)

        # Pinch pollice + indice -> Clic / Doppio Clic / Drag & Drop reale!
        if m0.get("pizzico"):
            self._libero_frame = 0
            if not self._sinistro_giu:
                if self._pinch_inizio is None or velocita > self.VELOCITA_MAX_CLIC:
                    self._pinch_inizio = t           # mano in movimento: il pizzico deve ricominciare a mano ferma
                if t - self._pinch_inizio < self.PINCH_MIN_S:
                    return self.stato()
                self._sinistro_giu = True
                self._pinch_da = t
                self._pinch_xy_ini = (ix, iy)
                # Rileva doppio clic su tap ravvicinati
                if (t - self._ultimo_tap_t) <= 0.48 and math.hypot(ix - self._ultimo_tap_xy[0], iy - self._ultimo_tap_xy[1]) <= 45:
                    self._segna_hud("DOPPIO CLIC", 0.75)
                    self._ultimo_tap_t = 0.0
                else:
                    self._segna_hud("PRESA", 0.4)
                self.driver.sinistra_giu()
            else:
                if math.hypot(ix - self._pinch_xy_ini[0], iy - self._pinch_xy_ini[1]) > 18:
                    self._segna_hud("TRASCINA", 0.4)
        else:
            self._pinch_inizio = None
            self._libero_frame += 1
            if self._sinistro_giu and self._libero_frame < self.LIBERO_FRAME:
                return self.stato()
            if self._sinistro_giu:
                durata = t - self._pinch_da
                dist_mov = math.hypot(ix - self._pinch_xy_ini[0], iy - self._pinch_xy_ini[1])
                self._rilascia_sinistro()
                if durata <= 0.34 and dist_mov <= 35:
                    self._ultimo_tap_t = t
                    self._ultimo_tap_xy = (ix, iy)
                    self._segna_hud("CLIC", 0.5)
                else:
                    self._segna_hud("RILASCIO", 0.5)

        return self.stato()
