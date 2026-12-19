"""Sovrimpressione trasparente sullo schermo di Windows con grafica HUD animata di Jarvis e freno d'emergenza.

Processo leggero separato (`python -m jarvis.sovrimpressione`):
- Finestra trasparente click-through esclusa dagli screenshot (`WDA_EXCLUDEFROMCAPTURE`): il modello non vede
  i propri disegni e i clic attraversano lo schermo senza rubare il fuoco.
- Grafica HUD originale di Jarvis (`web/jarvis.css`):
  - Alone perimetrale morbido multi-livello + 4 staffe angolari HUD;
  - Sfera olografica rotante in alto al centro (anelli concentrici + nucleo pulsante nel colore di stato);
  - Pillola HUD scura sotto la sfera con testo live e tasto STOP circolare cliccabile (hook `WH_MOUSE_LL`);
  - Cursore olografico Jarvis animato (scia fluida + puntatore + onda ripple al clic);
  - Lavagna completa (`annota` / `aggiorna_lista`): cerchio, riquadro, freccia, evidenzia, testo, passo,
    tracciato a mano libera, checklist `lista` spuntabile dal vivo, `fumetto`.
- Hook tastiera (`WH_KEYBOARD_LL`) su `VK_ESCAPE`: doppio Esc rapido o Esc tenuto 1 s fermano subito il lavoro.
"""
import atexit
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

MAX_PACCHETTO = 16384
WDA_EXCLUDEFROMCAPTURE = 0x00000011

COLORI_STATO = {
    "ascolto": "#39D5FF",
    "seguito": "#8FF0FF",
    "lavoro": "#FFB341",
    "pensa": "#FFB341",
    "scrive": "#60A5FA",
    "clicca": "#39D5FF",
    "pilota": "#39D5FF",
    "live": "#39D5FF",
    "annota": "#C084FC",
    "parlo": "#4DFFB8",
    "conferma": "#FF5468",
    "fermato": "#FF5468",
    "esecutore": "#A855F7",
    "riposo": "#39D5FF",
}

STILI_ATTIVITA = {
    "ascolto": {"colore": "#39D5FF", "animazione": "onda_voce", "etichetta": "IN ASCOLTO"},
    "seguito": {"colore": "#8FF0FF", "animazione": "onda_voce", "etichetta": "IN ASCOLTO"},
    "pensa": {"colore": "#FFB341", "animazione": "orbita_pensa", "etichetta": "PENSO…"},
    "lavoro": {"colore": "#FFB341", "animazione": "orbita_pensa", "etichetta": "PENSO…"},
    "scrive": {"colore": "#60A5FA", "animazione": "battito_scrive", "etichetta": "SCRIVO…"},
    "clicca": {"colore": "#39D5FF", "animazione": "mirino_clicca", "etichetta": "PILOTA LIVE"},
    "pilota": {"colore": "#39D5FF", "animazione": "mirino_clicca", "etichetta": "PILOTA LIVE"},
    "live": {"colore": "#39D5FF", "animazione": "mirino_clicca", "etichetta": "PILOTA LIVE"},
    "annota": {"colore": "#C084FC", "animazione": "pennello_annota", "etichetta": "DISEGNO…"},
    "parlo": {"colore": "#4DFFB8", "animazione": "equalizzatore_parlo", "etichetta": "PARLO"},
    "conferma": {"colore": "#FF5468", "animazione": "radar_allerta", "etichetta": "CONFERMA"},
    "fermato": {"colore": "#FF5468", "animazione": "radar_allerta", "etichetta": "FERMATO"},
    "esecutore": {"colore": "#A855F7", "animazione": "orbita_pensa", "etichetta": "ESECUTORE"},
    "riposo": {"colore": "#39D5FF", "animazione": "onda_voce", "etichetta": "JARVIS"},
}


def stile_attivita(attivita: str) -> dict:
    """Restituisce {colore, animazione, etichetta} per l'attività corrente di Jarvis."""
    chiave = str(attivita or "riposo").strip().lower()
    return dict(STILI_ATTIVITA.get(chiave, STILI_ATTIVITA["riposo"]))


def rettangolo_tasto_stop(larghezza_monitor: int, offset_x: int = 0, offset_y: int = 0):
    """Restituisce (x0, y0, x1, y1) del pulsante circolare STOP nella pillola HUD in alto al centro."""
    pw, ph = 380, 38
    px = offset_x + (int(larghezza_monitor) - pw) // 2
    py = offset_y + 74
    cx = px + pw - 20
    cy = py + ph // 2
    r = 14
    return (cx - r, cy - r, cx + r, cy + r)


def punto_in_rettangolo(x: int, y: int, rect) -> bool:
    x0, y0, x1, y1 = rect
    return x0 <= x <= x1 and y0 <= y <= y1


# Menu della sfera (dal 2026-12-16, «quando clicco sul widget devo avere le opzioni tra cui chiudi»): un clic sulla
# sfera apre sotto la pillola un elenco di pulsanti di vetro; lo stesso elenco è nel menu dell'icona vicino
# all'orologio. Si prende solo il cerchio della sfera, non la pillola: in alto al centro ci sono le schede del browser.
MENU_LARGHEZZA, MENU_ALTEZZA_VOCE, MENU_SPAZIO, MENU_Y = 280, 40, 6, 124
MENU_DURATA = 10.0


def voci_menu(lavora: bool, in_pausa: bool, completo: bool = False):
    """[(id, etichetta)] del menu: «ferma» solo mentre lavora, pausa o riprendi l'ascolto, l'app, chiudi.
    Con `completo=True` (tasto destro sul widget o icona tray) aggiunge Scrivi, Impostazioni e Centra in alto."""
    voci = [("scrivi", "⌨   Scrivi comando")] if completo else []
    if lavora:
        voci.append(("ferma", "■   Ferma il lavoro"))
    voci.append(("riprendi", "▶   Riprendi l'ascolto") if in_pausa else ("pausa", "❚❚   Metti in pausa l'ascolto"))
    voci.append(("apri", "▣   Apri Symbiodeck"))
    if completo:
        voci += [("impostazioni", "⚙   Impostazioni"), ("centra", "◎   Centra in alto")]
    voci.append(("chiudi", "✕   Chiudi Jarvis"))
    return voci


RAGGIO_RIPOSO = 16          # raggio storico della sfera piccola a riposo
PILLOLA_RIPOSO_LARGHEZZA, PILLOLA_RIPOSO_ALTEZZA = 188, 32


def rettangolo_sfera(larghezza_monitor: int, offset_x: int = 0, offset_y: int = 0, r: int = 30):
    """(x0, y0, x1, y1) del cerchio della sfera (centro a y=38), quello che si clicca per il menu."""
    cx, cy = offset_x + int(larghezza_monitor) // 2, offset_y + 38
    return (cx - r, cy - r, cx + r, cy + r)


def rettangolo_pillola_riposo(larghezza_monitor: int, offset_x: int = 0, offset_y: int = 0):
    """(x0, y0, x1, y1) della pillola compatta «Controlla PC» a riposo (tutta afferrabile)."""
    cx, cy = offset_x + int(larghezza_monitor) // 2, offset_y + 38
    hw = PILLOLA_RIPOSO_LARGHEZZA // 2 + 4
    hh = PILLOLA_RIPOSO_ALTEZZA // 2 + 4
    return (cx - hw, cy - hh, cx + hw, cy + hh)


def rettangolo_pillola_attiva(larghezza_monitor: int, offset_x: int = 0, offset_y: int = 0):
    """(x0, y0, x1, y1) della pillola HUD attiva sotto la sfera (larga 380 px)."""
    pw, ph = 380, 38
    px = offset_x + (int(larghezza_monitor) - pw) // 2
    py = offset_y + 74
    return (px, py, px + pw, py + ph)


# Campo per scrivere a Jarvis (2026-12-16, «scrivere invece di parlare: cliccando su jarvis esce dove scrivere»): è
# una finestrella arrotondata (jarvis/campo_scrivi.py, tkinter + DWM) messa nel primo posto del menu; le voci vanno sotto.
CAMPO_LARGHEZZA, CAMPO_ALTEZZA = 560, 108

# Zoom di Windows (2026-12-18, «la barra dove scrivere è fatta malissimo»): barra e menu erano in pixel fissi, al 200%
# del PC di casa una barra di 560 px veri valeva 280 punti. All'avvio del processo SCALA_UI prende dpi/96 del monitor
# principale e barra + menu crescono insieme (la sfera e la pillola restano com'erano). Nei test resta 1.
SCALA_UI = 1.0


def _su(v: int) -> int:
    """Misura della barra o del menu moltiplicata per lo zoom di Windows."""
    return int(round(v * SCALA_UI))


def misure_menu(campo: bool = False):
    """(larghezza della barra, altezza della barra, larghezza delle voci, altezza voce, spazio) in pixel veri.
    Con la barra aperta le voci hanno la sua larghezza: sembrano un pannello solo."""
    cl, ch = _su(CAMPO_LARGHEZZA), _su(CAMPO_ALTEZZA)
    return cl, ch, (cl if campo else _su(MENU_LARGHEZZA)), _su(MENU_ALTEZZA_VOCE), _su(MENU_SPAZIO)

# Scheda locale di conferma (idea da DeskDive): cliccabile solo con input fisico reale (mai clic sintetici/MCP).
CONF_LARGHEZZA, CONF_ALTEZZA = 420, 114


def rettangolo_conferma(larghezza_monitor: int, offset_x: int = 0, offset_y: int = 0, fondo=None):
    """(x0, y0, x1, y1) della scheda locale Conferma / Annulla sotto la pillola (o sopra se in fondo allo schermo)."""
    x0 = offset_x + (int(larghezza_monitor) - CONF_LARGHEZZA) // 2
    y0 = offset_y + MENU_Y
    if fondo is not None and y0 + CONF_ALTEZZA > fondo:
        y0 = offset_y + 38 - 40 - CONF_ALTEZZA
    return (x0, y0, x0 + CONF_LARGHEZZA, y0 + CONF_ALTEZZA)


def rettangoli_bottoni_conferma(larghezza_monitor: int, offset_x: int = 0, offset_y: int = 0, fondo=None):
    """((ok_x0, ok_y0, ok_x1, ok_y1), (no_x0, no_y0, no_x1, no_y1)) per i pulsanti Conferma e Annulla."""
    x0, y0, x1, y1 = rettangolo_conferma(larghezza_monitor, offset_x, offset_y, fondo)
    margine = 14
    spazio = 12
    bh = 32
    by1 = y1 - 12
    by0 = by1 - bh
    bw = (CONF_LARGHEZZA - 2 * margine - spazio) // 2
    return (
        (x0 + margine, by0, x0 + margine + bw, by1),
        (x0 + margine + bw + spazio, by0, x1 - margine, by1),
    )


def _cima_menu(quante: int, offset_y: int, campo: bool, fondo):
    """y della prima riga del menu: sotto la sfera, o sopra se in fondo allo schermo non ci sta (sfera spostata giù)."""
    _cl, ch, _ml, mh, ms = misure_menu(campo)
    passo = mh + ms
    alto = (ch + ms if campo else 0) + quante * passo
    y = offset_y + MENU_Y
    if fondo is not None and y + alto > fondo:
        y = offset_y + 38 - 40 - alto
    return y


def rettangolo_campo(larghezza_monitor: int, quante: int, offset_x: int = 0, offset_y: int = 0, fondo=None,
                     schermo=None):
    cl, ch, _ml, _mh, _ms = misure_menu(True)
    x0 = offset_x + (int(larghezza_monitor) - cl) // 2
    if schermo is not None:
        vx, _vy, vw, _vh = schermo
        x0 = min(max(x0, vx + 8), vx + vw - cl - 8)
    y0 = _cima_menu(quante, offset_y, True, fondo)
    return (x0, y0, x0 + cl, y0 + ch)


def rettangoli_menu(larghezza_monitor: int, quante: int, offset_x: int = 0, offset_y: int = 0, campo=False,
                    fondo=None, schermo=None):
    _cl, ch, ml, mh, ms = misure_menu(campo)
    x0 = offset_x + (int(larghezza_monitor) - ml) // 2
    if schermo is not None:
        vx, _vy, vw, _vh = schermo
        x0 = min(max(x0, vx + 8), vx + vw - ml - 8)
    passo = mh + ms
    y = _cima_menu(quante, offset_y, campo, fondo) + (ch + ms if campo else 0)
    return [(x0, y + i * passo, x0 + ml, y + i * passo + mh) for i in range(quante)]


# Scheda del menu: stessa palette della barra di scrittura (jarvis/campo_scrivi.py), una scheda sola con le righe
MENU_SCHEDA = (0xFF18181B, 0xFF3A3A40)          # riempimento e bordo
# icone di Segoe Fluent Icons (Windows 11) / Segoe MDL2 Assets: quelle Unicode dell'etichetta in Segoe UI venivano a
# quadratini o storte (la pausa erano due blocchi) e il testo partiva ogni volta da un punto diverso
ICONE_MENU = {"scrivi": "\ue765", "ferma": "\ue71a", "pausa": "\ue769", "riprendi": "\ue768", "apri": "\ue8a7",
              "impostazioni": "\ue713", "centra": "\ue81d", "chiudi": "\ue711"}


def testo_voce_menu(etichetta: str) -> str:
    """L'etichetta senza il simbolo davanti («▶   Riprendi l'ascolto» → «Riprendi l'ascolto»): l'icona va a parte."""
    pezzi = str(etichetta).split("   ", 1)
    return pezzi[1].strip() if len(pezzi) == 2 else str(etichetta).strip()


def colori_voce_menu(id_: str, sopra: bool):
    """(riempimento della riga, testo, icona) ARGB di una voce: riga trasparente sulla scheda, grigia col mouse
    sopra; «Chiudi Jarvis» in rosso."""
    if id_ == "chiudi":
        return (0xFF3A1F22, 0xFFFFC4C4, 0xFFF87171) if sopra else (0x00000000, 0xFFFF8A8A, 0xFFF87171)
    return (0xFF2C2C31, 0xFFFFFFFF, 0xFFFFB341) if sopra else (0x00000000, 0xFFE4E4E7, 0xFF8E8E95)


def voce_menu_sotto(stato, x: int, y: int, larghezza_monitor: int):
    """Id della voce del menu sotto il mouse (x, y dello schermo), per evidenziarla; None se non ce n'è."""
    if not stato.menu:
        return None
    ox, oy = stato.spostamento
    for (id_, _), r in zip(stato.menu, rettangoli_menu(larghezza_monitor, len(stato.menu), ox, oy, stato.campo,
                                                       stato.fondo, getattr(stato, "schermo", None))):
        if punto_in_rettangolo(x, y, r):
            return id_
    return None


def limita_spostamento(dx: int, dy: int, larghezza_monitor: int, schermo):
    """Spostamento del widget (rispetto al centro in alto del monitor principale) libero su tutto lo schermo
    virtuale (vx, vy, vw, vh), tenendo la pillola sempre afferrabile dentro i bordi."""
    vx, vy, vw, vh = schermo
    cx = min(max(larghezza_monitor // 2 + dx, vx + 96), vx + vw - 96)
    cy = min(max(38 + dy, vy + 20), vy + vh - 24)
    return cx - larghezza_monitor // 2, cy - 38


def _sul_widget(stato, x: int, y: int, larghezza_monitor: int, ox: int, oy: int) -> bool:
    if stato.solo_riposo:
        return punto_in_rettangolo(x, y, rettangolo_pillola_riposo(larghezza_monitor, ox, oy))
    return (punto_in_rettangolo(x, y, rettangolo_sfera(larghezza_monitor, ox, oy, r=30))
            or punto_in_rettangolo(x, y, rettangolo_pillola_attiva(larghezza_monitor, ox, oy)))


def clic_hud(stato, x: int, y: int, larghezza_monitor: int, iniettato: bool = False, pulsante: str = "sinistro"):
    """Cosa fa un clic (sinistro o destro) in (x, y) dello schermo: (azione o None, True se il clic va preso e non
    passa alla finestra sotto). Azioni: «menu» (sinistro sul widget), «menu_destro» (tasto destro sul widget),
    «chiudi_menu», «ferma», «conferma_ok:<id>», «conferma_no:<id>» o l'id di una voce del menu.
    Con `iniettato=True` (clic sintetico da SendInput/MCP) i pulsanti di conferma non scattano mai."""
    ox, oy = stato.spostamento
    schermo = getattr(stato, "schermo", None)
    if pulsante == "destro":
        if stato.sfera and not stato.nascosto_gioco and _sul_widget(stato, x, y, larghezza_monitor, ox, oy):
            return "menu_destro", True
        if stato.menu:
            return "chiudi_menu", False
        return None, False
    if getattr(stato, "conferma", None):
        r_ok, r_no = rettangoli_bottoni_conferma(larghezza_monitor, ox, oy, stato.fondo)
        if punto_in_rettangolo(x, y, r_ok):
            return (None, True) if iniettato else (f"conferma_ok:{stato.conferma['id']}", True)
        if punto_in_rettangolo(x, y, r_no):
            return (None, True) if iniettato else (f"conferma_no:{stato.conferma['id']}", True)
    if stato.menu:
        for (id_, _), r in zip(stato.menu, rettangoli_menu(larghezza_monitor, len(stato.menu), ox, oy,
                                                           stato.campo, stato.fondo, schermo)):
            if punto_in_rettangolo(x, y, r):
                return id_, True
        if stato.campo and punto_in_rettangolo(
                x, y, rettangolo_campo(larghezza_monitor, len(stato.menu), ox, oy, stato.fondo, schermo)):
            return None, False                                  # il clic va al campo per scrivere
        # sul widget si chiude e basta; altrove si chiude e il clic arriva dove volevi
        return "chiudi_menu", _sul_widget(stato, x, y, larghezza_monitor, ox, oy)
    if stato.attivo and punto_in_rettangolo(x, y, rettangolo_tasto_stop(larghezza_monitor, ox, oy)):
        return "ferma", True
    if stato.sfera and not stato.nascosto_gioco and _sul_widget(stato, x, y, larghezza_monitor, ox, oy):
        return "menu", True
    return None, False


def carica_spostamento(percorso):
    try:
        d = json.loads(Path(percorso).read_text(encoding="utf-8"))
        return int(d.get("dx", 0)), int(d.get("dy", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return 0, 0


def salva_spostamento(percorso, dx, dy):
    try:
        Path(percorso).write_text(json.dumps({"dx": int(dx), "dy": int(dy)}), encoding="utf-8")
    except OSError:
        pass


def interpola_cursore(prec, curr, t_norm: float):
    """Interpolazione cubic ease-out tra posizione precedente e bersaglio."""
    if not prec:
        return float(curr[0]), float(curr[1])
    t = max(0.0, min(1.0, float(t_norm)))
    k = 1.0 - (1.0 - t) ** 3
    return prec[0] + (curr[0] - prec[0]) * k, prec[1] + (curr[1] - prec[1]) * k


def verifica_pacchetto(raw: bytes, token_atteso: str):
    """Valida un pacchetto UDP JSON destinato alla sovrimpressione. Restituisce dict o None."""
    if not raw or len(raw) > MAX_PACCHETTO or not token_atteso:
        return None
    try:
        dati = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(dati, dict):
        return None
    if not secrets.compare_digest(str(dati.get("token", "")), str(token_atteso)):
        return None
    return dati


class RilevatoreFreno:
    """Rileva Esc tenuto premuto (>= 1.0 s) oppure doppio Esc rapido (<= 0.6 s)."""

    def __init__(self, finestra_doppio: float = 0.6, durata_tenuto: float = 1.0):
        self.finestra_doppio = float(finestra_doppio)
        self.durata_tenuto = float(durata_tenuto)
        self._premuto = False
        self._inizio_pressione = None
        self._ultimo_tap = None
        self._scattato_tenuto = False

    def evento(self, premuto: bool, ora: float = None):
        t = time.monotonic() if ora is None else float(ora)
        if premuto:
            if not self._premuto:
                self._premuto = True
                self._inizio_pressione = t
                self._scattato_tenuto = False
                if self._ultimo_tap is not None and (t - self._ultimo_tap) <= self.finestra_doppio:
                    self._ultimo_tap = None
                    self._scattato_tenuto = True
                    return "doppio_esc"
                self._ultimo_tap = t
            elif not self._scattato_tenuto and self._inizio_pressione is not None:
                if (t - self._inizio_pressione) >= self.durata_tenuto:
                    self._scattato_tenuto = True
                    self._ultimo_tap = None
                    return "esc_tenuto"
        else:
            self._premuto = False
            self._inizio_pressione = None
            self._scattato_tenuto = False
        return None


class StatoSovrimpressione:
    """Stato puro della sovrimpressione, aggiornabile e potabile senza dipendenze grafiche."""

    def __init__(self):
        self.attivo = False
        self.modalita = "pilota"
        self.stato_jarvis = "riposo"
        self.attivita = "riposo"
        self.livello = 0.0
        self.nascosto_gioco = False
        self.didascalia = ""
        self.cursore = None
        self.cursore_prec = None
        self.cursore_inizio = 0.0
        self.annotazioni = []
        self.avviso = None
        self.chiudi_richiesto = False
        # Presenza: la sfera di Jarvis in alto al centro anche fuori dai compiti sullo schermo (ascolta, pensa, parla,
        # chiede conferma). Senza alone e senza STOP; il gancio sul mouse c'è per il clic che apre il menu.
        self.presenza = None
        self.menu = None             # [(id, etichetta)] mentre il menu della sfera è aperto
        self.menu_scadenza = 0.0
        self.menu_sopra = None       # id della voce sotto il mouse (evidenziata)
        self.in_pausa = False        # Jarvis non ascolta (attivo=False nelle impostazioni)
        # Sfera piccola e ferma anche a riposo (2026-12-16, «non vedo il widget di jarvis»): se no non c'era niente
        # da cliccare per il menu. Impostazione sfera_sempre di Jarvis.
        self.sempre = True
        self.spostamento = (0, 0)    # dove l'utente ha trascinato la sfera, rispetto al centro in alto
        self.fondo = None            # y del fondo dello schermo (per aprire il menu sopra la sfera se serve)
        self.schermo = None          # (vx, vy, vw, vh) per tenere il menu dentro lo schermo virtuale
        self.campo = False           # il campo per scrivere è aperto (primo posto del menu)
        self.lenta = False           # True quando Gemini Live tarda > 3,5 s a rispondere («Connessione lenta»)
        self.latenza_s = None        # ultimo tempo di risposta del pilota (es. 1.2 s)
        self.conferma = None         # {"id", "descrizione", "alto", "scadenza", "totale"} della scheda locale
        self.sottotitolo = None      # {"testo", "lingua", "scadenza"} per traduzione/commento live in basso

    @property
    def solo_riposo(self) -> bool:
        """True se c'è da mostrare solo la sfera piccola di riposo (niente pillola, niente animazione)."""
        return bool(self.sempre and not (self.attivo or self.presenza or self.avviso or self.menu
                                         or self.annotazioni or self.cursore or self.conferma or self.sottotitolo))

    def apri_menu(self, ora: float = None, completo: bool = False):
        t = time.monotonic() if ora is None else float(ora)
        self.menu = voci_menu(self.attivo, self.in_pausa, completo=completo)
        self.menu_scadenza = t + MENU_DURATA

    @property
    def visibile(self) -> bool:
        if self.nascosto_gioco:
            return False
        return bool(self.attivo or self.presenza or self.annotazioni or self.cursore or self.avviso or self.menu
                    or self.conferma or self.sottotitolo or self.sempre)

    @property
    def sfera(self) -> bool:
        """True se va disegnata la sfera con la pillola (lavoro, presenza, avviso o menu aperto)."""
        return bool(self.attivo or self.presenza or self.avviso or self.menu or self.conferma or self.sempre)

    def stile_corrente(self) -> dict:
        if self.avviso:
            return stile_attivita("fermato")
        if self.conferma:
            return stile_attivita("conferma")
        if not self.attivo and self.presenza:
            return stile_attivita(self.presenza)
        chiave = self.attivita if self.attivita and self.attivita != "riposo" else (
            self.stato_jarvis if self.stato_jarvis and self.stato_jarvis != "riposo" else self.modalita
        )
        return stile_attivita(chiave)

    def colore_corrente(self) -> str:
        return self.stile_corrente()["colore"]

    def animazione_corrente(self) -> str:
        return self.stile_corrente()["animazione"]

    def pota(self, ora: float = None):
        t = time.monotonic() if ora is None else float(ora)
        if self.cursore and t >= self.cursore.get("scadenza", 0.0):
            self.cursore = None
        if self.avviso and t >= self.avviso.get("scadenza", 0.0):
            self.avviso = None
        if self.menu and t >= self.menu_scadenza:
            self.menu = None
        if self.conferma and t >= self.conferma.get("scadenza", 0.0):
            self.conferma = None
        if self.sottotitolo and t >= self.sottotitolo.get("scadenza", 0.0):
            self.sottotitolo = None
        self.annotazioni = [a for a in self.annotazioni if t < a.get("scadenza", 0.0)]

    def applica(self, msg: dict, ora: float = None):
        t = time.monotonic() if ora is None else float(ora)
        tipo = str(msg.get("tipo", "")).strip().lower()
        if tipo == "stato":
            if "attivo" in msg:
                self.attivo = bool(msg["attivo"])
            if "modalita" in msg:
                m = str(msg["modalita"]).strip().lower()
                if m in ("pilota", "esecutore", "live"):
                    self.modalita = m
            if "stato_jarvis" in msg:
                s = str(msg["stato_jarvis"]).strip().lower()
                if s in COLORI_STATO:
                    self.stato_jarvis = s
            if "attivita" in msg:
                a = str(msg["attivita"]).strip().lower()
                if a in STILI_ATTIVITA:
                    self.attivita = a
            if "livello" in msg:
                try:
                    self.livello = max(0.0, min(1.0, float(msg["livello"])))
                except (ValueError, TypeError):
                    pass
            if "testo" in msg:
                self.didascalia = str(msg["testo"])[:120]
            if "latenza_s" in msg:
                try:
                    val = float(msg["latenza_s"])
                    self.latenza_s = val if val > 0 else None
                except (ValueError, TypeError):
                    self.latenza_s = None
            if not self.attivo:
                self.cursore = None
                self.cursore_prec = None
                self.stato_jarvis = "riposo"
                self.attivita = "riposo"
                self.lenta = False
                self.latenza_s = None
        elif tipo == "lenta":
            self.lenta = bool(msg.get("attivo", False))
        elif tipo == "livello":
            try:
                self.livello = max(0.0, min(1.0, float(msg.get("valore", 0.0))))
            except (ValueError, TypeError):
                pass
        elif tipo == "presenza":
            a = str(msg.get("attivita", "")).strip().lower()
            self.presenza = a if a in STILI_ATTIVITA and a != "riposo" else None
        elif tipo == "cursore":
            self.attivita = "clicca"
            nx, ny = int(msg.get("x", 0)), int(msg.get("y", 0))
            if self.cursore:
                self.cursore_prec = (self.cursore["x"], self.cursore["y"])
            elif self.cursore_prec is None:
                self.cursore_prec = (nx, ny)
            self.cursore_inizio = t
            self.cursore = {
                "x": nx,
                "y": ny,
                "pulsante": str(msg.get("pulsante", "sinistro")),
                "doppio": bool(msg.get("doppio", False)),
                "scadenza": t + max(0.25, min(float(msg.get("durata", 0.9)), 3.0)),
            }
        elif tipo == "annota":
            self.attivita = "annota"
            if msg.get("pulisci", True):
                self.annotazioni = []
            durata = max(1.0, min(float(msg.get("secondi", 8.0)), 60.0))
            for f in (msg.get("forme") or [])[:20]:
                if isinstance(f, dict):
                    voce = dict(f)
                    voce["scadenza"] = t + durata
                    self.annotazioni.append(voce)
        elif tipo == "aggiorna_lista":
            self.attivita = "annota"
            titolo = str(msg.get("titolo", "")).strip().lower()
            idx = int(msg.get("indice", 0))
            fatto = bool(msg.get("fatto", True))
            bersaglio = None
            for a in reversed(self.annotazioni):
                if a.get("tipo") == "lista":
                    if not titolo or str(a.get("titolo", "")).strip().lower() == titolo:
                        bersaglio = a
                        break
            if bersaglio is not None:
                voci = bersaglio.get("voci") or []
                if 0 <= idx < len(voci) and isinstance(voci[idx], dict):
                    voci[idx]["fatto"] = fatto
        elif tipo == "aggiorna_annotazione":
            self.attivita = "annota"
            ident = str(msg.get("id", ""))
            for a in self.annotazioni:
                if ident and str(a.get("id", "")) == ident:
                    if "testo" in msg:
                        a["testo"] = str(msg["testo"])[:120]
                    if "colore" in msg:
                        a["colore"] = str(msg["colore"])[:16]
                    if "sfondo" in msg:
                        a["sfondo"] = str(msg["sfondo"])[:16]
                    if "colore_testo" in msg:
                        a["colore_testo"] = str(msg["colore_testo"])[:16]
                    if "sottotitolo" in msg:
                        a["sottotitolo"] = str(msg["sottotitolo"])[:120]
                    if "x" in msg and "y" in msg and "x" in a:
                        a["x"], a["y"] = int(msg["x"]), int(msg["y"])
                    if msg.get("secondi"):
                        a["scadenza"] = t + max(1.0, min(float(msg["secondi"]), 60.0))
        elif tipo == "pulisci":
            self.annotazioni = []
            self.cursore = None
        elif tipo == "gioco":
            self.nascosto_gioco = bool(msg.get("attivo", False))
        elif tipo == "presa_controllo":
            self.attivo = False
            self.cursore = None
            self.attivita = "fermato"
            self.avviso = {"testo": "Controllo restituito all'utente", "scadenza": t + 1.8}
        elif tipo == "fermato":
            self.attivo = False
            self.cursore = None
            self.attivita = "fermato"
            self.avviso = {"testo": "Fermato!", "scadenza": t + 1.5}
        elif tipo == "pausa":
            self.in_pausa = bool(msg.get("valore", False))
        elif tipo == "sempre":
            self.sempre = bool(msg.get("valore", True))
        elif tipo == "conferma":
            if msg.get("attivo") and msg.get("id"):
                dur = max(5.0, min(float(msg.get("attesa", 45.0)), 180.0))
                self.conferma = {
                    "id": str(msg["id"])[:32],
                    "descrizione": str(msg.get("descrizione") or "")[:140],
                    "alto": bool(msg.get("alto")),
                    "scadenza": t + dur,
                    "totale": dur,
                }
                self.menu = None
            else:
                self.conferma = None
        elif tipo == "sottotitolo":
            txt = str(msg.get("testo") or "").strip()[:240]
            if txt:
                try:
                    dur = max(1.0, min(float(msg.get("secondi", 6.0)), 30.0))
                except (ValueError, TypeError):
                    dur = 6.0
                self.sottotitolo = {
                    "testo": txt,
                    "lingua": str(msg.get("lingua") or "").strip()[:32],
                    "scadenza": t + dur,
                }
            else:
                self.sottotitolo = None
        elif tipo == "chiudi":
            self.chiudi_richiesto = True
        self.pota(t)


HUD_LARGHEZZA, HUD_ALTEZZA = 460, 130   # sfera (centro a y=38) + pillola (y 74-112) + margine per l'alone


def modalita_compatta(stato) -> bool:
    """True se basta il riquadro della sfera: niente alone del lavoro, cursore o annotazioni sul resto dello schermo
    (anche quando non c'è niente da mostrare: si svuota solo il riquadro)."""
    return not (stato.attivo or stato.annotazioni or stato.cursore or stato.menu
                or getattr(stato, "conferma", None) or getattr(stato, "sottotitolo", None))


def _colore_argb(hex_colore: str, alpha: int = 255) -> int:
    s = str(hex_colore or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            rgb = int(s, 16)
            return ((alpha & 0xFF) << 24) | rgb
        except ValueError:
            pass
    return ((alpha & 0xFF) << 24) | 0x39D5FF


def _chiama_menu(porta: int, chiave: str, azione: str):
    """Una voce del menu (della sfera o dell'icona vicino all'orologio) a Jarvis: ferma, pausa, riprendi, apri, chiudi."""
    if not porta or not chiave:
        return
    req = urllib.request.Request(
        f"http://127.0.0.1:{porta}/jarvis/interno/menu",
        data=json.dumps({"azione": azione}).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Interno": chiave},
    )
    try:
        with urllib.request.urlopen(req, timeout=5):
            pass
    except OSError:
        pass


def _chiama_ferma_lavoro(porta: int, chiave: str):
    if not porta or not chiave:
        return
    req = urllib.request.Request(
        f"http://127.0.0.1:{porta}/jarvis/interno/ferma-lavoro",
        data=b"{}",
        headers={"Content-Type": "application/json", "X-Interno": chiave},
    )
    try:
        with urllib.request.urlopen(req, timeout=3):
            pass
    except OSError:
        pass


def _chiama_conferma_hud(porta: int, chiave: str, chiave_hud: str, id_: str, ok: bool):
    if not porta or not chiave or not chiave_hud or not id_:
        return
    req = urllib.request.Request(
        f"http://127.0.0.1:{porta}/jarvis/interno/conferma-hud",
        data=json.dumps({"id": id_, "ok": bool(ok)}).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Interno": chiave, "X-Conferma-Hud": chiave_hud},
    )
    try:
        with urllib.request.urlopen(req, timeout=3):
            pass
    except OSError:
        pass


class GestoreSovrimpressione:
    """Gestore lato server Jarvis: avvia il processo overlay su Windows e gli invia comandi UDP."""

    def __init__(self, porta_jarvis: int, chiave_interna: str, log=print, chiave_hud: str = ""):
        self.porta_jarvis = int(porta_jarvis)
        self.chiave_interna = str(chiave_interna)
        self.chiave_hud = str(chiave_hud)     # solo per il processo della sovrimpressione, mai in env() (va ai server MCP)
        self.log = log
        self.porta = 0
        self.token = ""
        self.proc = None
        self._blocco = threading.Lock()
        self._atexit_registrato = False
        self._livello = (0.0, 0.0)   # (ultimo valore mandato, quando)

    def avvia(self) -> bool:
        if os.name != "nt" or os.environ.get("JARVIS_NO_OVERLAY") == "1":
            return False
        with self._blocco:
            if self.proc is not None and self.proc.poll() is None and self.porta > 0:
                return True
            self.token = secrets.token_urlsafe(16)
            comando = [sys.executable, "-m", "jarvis.sovrimpressione"]
            env = dict(os.environ, JARVIS_PORTA=str(self.porta_jarvis), JARVIS_INTERNO=self.chiave_interna,
                       JARVIS_OVERLAY_TOKEN=self.token, JARVIS_HUD=self.chiave_hud, JARVIS_PID=str(os.getpid()))
            try:
                self.proc = subprocess.Popen(
                    comando,
                    cwd=str(Path(__file__).resolve().parent.parent),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    env=env,
                    creationflags=0x08000000,
                )
            except OSError as e:
                self.log("sovrimpressione non avviata:", repr(e)[:120])
                self.proc = None
                return False
            scadenza = time.monotonic() + 4.0
            riga = b""
            while time.monotonic() < scadenza:
                if self.proc.poll() is not None:
                    break
                riga = self.proc.stdout.readline()
                if riga:
                    break
            try:
                info = json.loads(riga.decode("utf-8", "replace"))
                self.porta = int(info.get("porta", 0))
            except (ValueError, TypeError):
                self.porta = 0
            if self.porta <= 0:
                self.ferma()
                return False
            if not self._atexit_registrato:
                atexit.register(self.ferma)
                self._atexit_registrato = True
            return True

    def env(self) -> dict:
        if self.porta > 0 and self.token:
            return {"JARVIS_OVERLAY_PORTA": str(self.porta), "JARVIS_OVERLAY_TOKEN": self.token}
        return {}

    def invia(self, payload: dict):
        if self.porta <= 0 or not self.token:
            return
        msg = dict(payload)
        msg["token"] = self.token
        try:
            raw = json.dumps(msg, ensure_ascii=False).encode("utf-8")
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.setblocking(False)
                s.sendto(raw, ("127.0.0.1", self.porta))
        except OSError:
            pass

    def imposta_attivo(self, attivo: bool, didascalia: str = "", modalita: str = "pilota",
                       stato_jarvis: str = "", livello: float = 0.0, attivita: str = ""):
        payload = {"tipo": "stato", "attivo": bool(attivo), "testo": str(didascalia or "")[:120],
                   "modalita": modalita, "livello": float(livello)}
        if stato_jarvis:
            payload["stato_jarvis"] = stato_jarvis
        if attivita:
            payload["attivita"] = attivita
        self.invia(payload)

    def imposta_sempre(self, sempre: bool):
        """Sfera piccola visibile anche a riposo (per aprire il menu con un clic)."""
        self.invia({"tipo": "sempre", "valore": bool(sempre)})

    def imposta_pausa(self, in_pausa: bool):
        """Jarvis in pausa (non ascolta): il menu offre «Riprendi l'ascolto» invece di «Metti in pausa»."""
        self.invia({"tipo": "pausa", "valore": bool(in_pausa)})

    def imposta_presenza(self, attivita: str = ""):
        """Sfera visibile con lo stile di `attivita` (ascolto, pensa, parlo, conferma…); vuoto = nascosta."""
        self.invia({"tipo": "presenza", "attivita": str(attivita or "")})

    def imposta_livello(self, livello: float, ora: float = None) -> bool:
        """Volume della voce (0..1) per far pulsare la sfera: al massimo 20 volte al secondo e solo se cambia di
        almeno 0,05 (o torna a zero). True se mandato."""
        t = time.monotonic() if ora is None else ora
        v = max(0.0, min(1.0, float(livello or 0.0)))
        prima, quando = self._livello
        if t - quando < 0.05 or (abs(v - prima) < 0.05 and not (v == 0.0 and prima > 0.0)):
            return False
        self._livello = (v, t)
        self.invia({"tipo": "livello", "valore": round(v, 2)})
        return True

    def imposta_gioco(self, in_gioco: bool):
        self.invia({"tipo": "gioco", "attivo": bool(in_gioco)})

    def imposta_conferma(self, id_=None, descrizione: str = "", alto: bool = False, attesa: float = 45.0):
        """Mostra o nasconde la scheda locale Conferma / Annulla sulla sovrimpressione."""
        self.invia({
            "tipo": "conferma",
            "attivo": bool(id_),
            "id": str(id_ or ""),
            "descrizione": str(descrizione or "")[:140],
            "alto": bool(alto),
            "attesa": float(attesa),
        })

    def pulisci(self):
        self.invia({"tipo": "pulisci"})

    def ferma(self):
        with self._blocco:
            if self.porta > 0 and self.token:
                self.invia({"tipo": "chiudi"})
            p, self.proc = self.proc, None
            self.porta = 0
            if p and p.poll() is None:
                try:
                    p.wait(1.5)
                except subprocess.TimeoutExpired:
                    p.kill()


# ---------------------------------------------------------------- firme GDI+
# Firme di TUTTE le funzioni GDI+ usate (GpStatus = int). Senza argtypes ctypes passa un intero Python come int a 32 bit:
# un handle a 64 bit dava OverflowError (GdipCreateFromHDC, 2026-12-15). Le altre oggi ricevono già c_void_p/c_float,
# ma basta un intero passato per sbaglio (o una funzione nuova) per corrompere la chiamata: ora sono tutte dichiarate.
# tests/test_jarvis_skydive.py controlla che ogni gdiplus.Gdip* del file sia qui e che le chiamate tipiche passino.
_P = ctypes.c_void_p
_F = ctypes.c_float
_I = ctypes.c_int
FIRME_GDIPLUS = {
    "GdiplusStartup": ([_P, _P, _P], _I),
    "GdiplusShutdown": ([_P], None),
    "GdipCreateFromHDC": ([wt.HDC, _P], _I),
    "GdipDeleteGraphics": ([_P], _I),
    "GdipSetSmoothingMode": ([_P, _I], _I),
    "GdipSetTextRenderingHint": ([_P, _I], _I),
    "GdipCreatePen1": ([wt.DWORD, _F, _I, _P], _I),
    "GdipSetPenDashStyle": ([_P, _I], _I),
    "GdipDeletePen": ([_P], _I),
    "GdipCreateSolidFill": ([wt.DWORD, _P], _I),
    "GdipDeleteBrush": ([_P], _I),
    "GdipDrawEllipse": ([_P, _P, _F, _F, _F, _F], _I),
    "GdipFillEllipse": ([_P, _P, _F, _F, _F, _F], _I),
    "GdipDrawLine": ([_P, _P, _F, _F, _F, _F], _I),
    "GdipDrawRectangle": ([_P, _P, _F, _F, _F, _F], _I),
    "GdipFillRectangle": ([_P, _P, _F, _F, _F, _F], _I),
    "GdipDrawArc": ([_P, _P, _F, _F, _F, _F, _F, _F], _I),
    "GdipDrawPolygon": ([_P, _P, _P, _I], _I),
    "GdipFillPolygon": ([_P, _P, _P, _I, _I], _I),
    "GdipCreatePath": ([_I, _P], _I),
    "GdipAddPathArc": ([_P, _F, _F, _F, _F, _F, _F], _I),
    "GdipClosePathFigure": ([_P], _I),
    "GdipFillPath": ([_P, _P, _P], _I),
    "GdipDrawPath": ([_P, _P, _P], _I),
    "GdipDeletePath": ([_P], _I),
    "GdipCreateFontFamilyFromName": ([ctypes.c_wchar_p, _P, _P], _I),
    "GdipDeleteFontFamily": ([_P], _I),
    "GdipCreateFont": ([_P, _F, _I, _I, _P], _I),
    "GdipDeleteFont": ([_P], _I),
    "GdipCreateStringFormat": ([_I, wt.WORD, _P], _I),
    "GdipSetStringFormatAlign": ([_P, _I], _I),
    "GdipSetStringFormatLineAlign": ([_P, _I], _I),
    "GdipDeleteStringFormat": ([_P], _I),
    "GdipDrawString": ([_P, ctypes.c_wchar_p, _I, _P, _P, _P, _P], _I),
}


def dichiara_firme_gdiplus(gdiplus):
    """Imposta argtypes e restype di ogni funzione GDI+ usata (quelle che la DLL non ha si saltano)."""
    for nome, (argomenti, risultato) in FIRME_GDIPLUS.items():
        fn = getattr(gdiplus, nome, None)
        if fn is None:
            continue
        fn.argtypes = argomenti
        fn.restype = risultato


# ---------------------------------------------------------------- Renderer Win32 + GDI+ (solo Windows)
def _esegui_processo_windows():
    global SCALA_UI
    if os.name != "nt":
        return
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    gdiplus = ctypes.windll.gdiplus
    kernel32 = ctypes.windll.kernel32
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass
    try:
        SCALA_UI = max(1.0, min(3.0, user32.GetDpiForSystem() / 96.0))     # 2.0 al 200% (barra e menu)
    except (AttributeError, OSError, ZeroDivisionError):
        SCALA_UI = 1.0

    # Firme esplicite per evitare troncamenti di handle/puntatori a 64 bit su Windows
    kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
    kernel32.GetModuleHandleW.restype = ctypes.c_void_p
    user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
    user32.CreateWindowExW.restype = wt.HWND
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, wt.HINSTANCE, wt.DWORD]
    user32.SetWindowsHookExW.restype = ctypes.c_void_p
    user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.GetDC.argtypes = [wt.HWND]
    user32.GetDC.restype = wt.HDC
    gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    gdi32.CreateCompatibleDC.restype = wt.HDC
    gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       wt.HANDLE, wt.DWORD]
    gdi32.CreateDIBSection.restype = wt.HBITMAP
    gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    gdi32.SelectObject.restype = wt.HGDIOBJ
    user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.c_void_p, ctypes.c_void_p,
                                           wt.HDC, ctypes.c_void_p, wt.COLORREF, ctypes.c_void_p, wt.DWORD]
    user32.UpdateLayeredWindow.restype = wt.BOOL
    # Senza argtypes ctypes passa gli handle come int a 32 bit: un HDC a 64 bit dava OverflowError al primo disegno
    # e il processo moriva (la sovrimpressione non ha mai disegnato niente fino al 2026-12-15)
    dichiara_firme_gdiplus(gdiplus)
    gdi32.DeleteDC.argtypes = [wt.HDC]
    gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    user32.DestroyWindow.argtypes = [wt.HWND]
    user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
    user32.SetWindowsHookExW.restype = ctypes.c_void_p

    vx = user32.GetSystemMetrics(76)   # SM_XVIRTUALSCREEN
    vy = user32.GetSystemMetrics(77)   # SM_YVIRTUALSCREEN
    vw = max(320, user32.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
    vh = max(240, user32.GetSystemMetrics(79))  # SM_CYVIRTUALSCREEN
    pw_prim = max(320, user32.GetSystemMetrics(0))  # SM_CXSCREEN (monitor principale)
    ph_prim = max(240, user32.GetSystemMetrics(1))  # SM_CYSCREEN
    prim_ox = -vx
    prim_oy = -vy

    token_atteso = os.environ.get("JARVIS_OVERLAY_TOKEN", "")
    jarvis_porta = int(os.environ.get("JARVIS_PORTA", "47802") or 47802)
    jarvis_interno = os.environ.get("JARVIS_INTERNO", "")
    jarvis_hud = os.environ.pop("JARVIS_HUD", "")     # tolta dall'ambiente: i processi figli non la ereditano

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    sock.setblocking(False)
    porta_udp = sock.getsockname()[1]
    sys.stdout.write(json.dumps({"porta": porta_udp}) + "\n")
    sys.stdout.flush()

    stato = StatoSovrimpressione()
    freno = RilevatoreFreno()
    file_posizione = Path(__file__).resolve().parent.parent / "jarvis-dati" / "sfera.json"
    stato.spostamento = limita_spostamento(*carica_spostamento(file_posizione), pw_prim, (vx, vy, vw, vh))
    stato.fondo = vy + vh
    stato.schermo = (vx, vy, vw, vh)

    class _GdiplusStartupInput(ctypes.Structure):
        _fields_ = [("GdiplusVersion", wt.UINT), ("DebugEventCallback", ctypes.c_void_p),
                    ("SuppressBackgroundThreads", wt.BOOL), ("SuppressExternalCodecs", wt.BOOL)]

    gp_token = ctypes.c_void_p()
    startup = _GdiplusStartupInput(1, None, False, False)
    gdiplus.GdiplusStartup(ctypes.byref(gp_token), ctypes.byref(startup), None)

    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    class _WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE),
            ("hIcon", wt.HANDLE), ("hCursor", wt.HANDLE), ("hbrBackground", wt.HANDLE),
            ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HANDLE),
        ]

    @WNDPROC
    def _wndproc(hwnd, msg, wp, lp):
        if msg == 0x0010:
            user32.DestroyWindow(hwnd)
            return 0
        if msg == 0x0002:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    hinst = kernel32.GetModuleHandleW(None)
    cls_name = "JarvisSkydiveOverlay"
    wc = _WNDCLASSEXW(
        cbSize=ctypes.sizeof(_WNDCLASSEXW), style=0, lpfnWndProc=_wndproc,
        cbClsExtra=0, cbWndExtra=0, hInstance=hinst, hIcon=None, hCursor=None,
        hbrBackground=None, lpszMenuName=None, lpszClassName=cls_name, hIconSm=None,
    )
    user32.RegisterClassExW(ctypes.byref(wc))

    ex_style = 0x00080000 | 0x00000020 | 0x00000008 | 0x00000080 | 0x08000000
    hwnd = user32.CreateWindowExW(ex_style, cls_name, "Jarvis Overlay", 0x80000000,
                                  vx, vy, vw, vh, None, None, hinst, None)
    try:
        user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass
    user32.ShowWindow(hwnd, 8)

    # ---- azioni del menu e icona di Jarvis vicino all'orologio (area di notifica) ----
    def _azione_menu(azione):
        if azione == "ferma":
            ferma_ev.set()
            return
        if azione.startswith("conferma_ok:") or azione.startswith("conferma_no:"):
            ok = azione.startswith("conferma_ok:")
            id_ = azione.split(":", 1)[1]
            stato.conferma = None
            threading.Thread(target=_chiama_conferma_hud, args=(jarvis_porta, jarvis_interno, jarvis_hud, id_, ok),
                             daemon=True).start()
            return
        if azione == "chiudi":
            stato.avviso = {"testo": "Chiudo Jarvis…", "scadenza": time.monotonic() + 3.0}
        threading.Thread(target=_chiama_menu, args=(jarvis_porta, jarvis_interno, azione), daemon=True).start()

    menu_icona = []                    # voce scelta dal menu dell'icona (si gestisce nel ciclo, come i clic)
    campo = {"proc": None}

    def _apri_campo():
        """La finestrella per scrivere a Jarvis nel primo posto del menu (jarvis/campo_scrivi.py)."""
        _chiudi_campo()
        dx, dy = stato.spostamento
        x0, y0, x1, y1 = rettangolo_campo(pw_prim, len(stato.menu or []), dx, dy, stato.fondo, stato.schermo)
        try:
            campo["proc"] = subprocess.Popen(
                [sys.executable, "-m", "jarvis.campo_scrivi", str(x0), str(y0), str(x1 - x0), str(y1 - y0)],
                cwd=str(Path(__file__).resolve().parent.parent), env=dict(os.environ),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            stato.campo = True
        except OSError:
            campo["proc"], stato.campo = None, False

    def _chiudi_campo():
        pc, campo["proc"] = campo["proc"], None
        stato.campo = False
        if pc is not None and pc.poll() is None:
            pc.terminate()
    WM_ICONA = 0x8001                  # WM_APP + 1

    class _NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                    ("uCallbackMessage", wt.UINT), ("hIcon", wt.HANDLE), ("szTip", wt.WCHAR * 128),
                    ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                    ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                    ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wt.HANDLE)]

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.c_void_p]
    user32.CreatePopupMenu.restype = wt.HANDLE
    user32.AppendMenuW.argtypes = [wt.HANDLE, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
    user32.TrackPopupMenu.argtypes = [wt.HANDLE, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND,
                                      ctypes.c_void_p]
    user32.TrackPopupMenu.restype = ctypes.c_int
    user32.DestroyMenu.argtypes = [wt.HANDLE]
    user32.SetForegroundWindow.argtypes = [wt.HWND]
    user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
    user32.LoadImageW.restype = wt.HANDLE
    user32.LoadIconW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
    user32.LoadIconW.restype = wt.HANDLE

    def _menu_icona(hwnd_icona):
        voci = voci_menu(stato.attivo, stato.in_pausa, completo=True)
        hmenu = user32.CreatePopupMenu()
        for i, (_id, etichetta) in enumerate(voci, start=1):
            user32.AppendMenuW(hmenu, 0, i, etichetta.replace("   ", "  "))
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd_icona)          # se no il menu non si chiude cliccando fuori
        scelta = user32.TrackPopupMenu(hmenu, 0x0100 | 0x0080 | 0x0002, pt.x, pt.y, 0, hwnd_icona, None)
        user32.PostMessageW(hwnd_icona, 0, 0, 0)        # WM_NULL: chiude bene il menu (KB135788)
        user32.DestroyMenu(hmenu)
        if 0 < scelta <= len(voci):
            menu_icona.append(voci[scelta - 1][0])

    @WNDPROC
    def _wndproc_icona(h, msg, wp, lp):
        if msg == 0x0312 and wp == 1:   # WM_HOTKEY Ctrl+Shift+J: apre subito la barra di scrittura
            menu_icona.append("apri_barra")
            return 0
        if msg == WM_ICONA and (lp & 0xFFFF) in (0x0202, 0x0205, 0x007B):   # clic sinistro, destro, menu
            _menu_icona(h)
            return 0
        return user32.DefWindowProcW(h, msg, wp, lp)

    wc_icona = _WNDCLASSEXW(
        cbSize=ctypes.sizeof(_WNDCLASSEXW), style=0, lpfnWndProc=_wndproc_icona,
        cbClsExtra=0, cbWndExtra=0, hInstance=hinst, hIcon=None, hCursor=None,
        hbrBackground=None, lpszMenuName=None, lpszClassName="JarvisIcona", hIconSm=None,
    )
    user32.RegisterClassExW(ctypes.byref(wc_icona))
    hwnd_icona = user32.CreateWindowExW(0, "JarvisIcona", "Jarvis", 0, 0, 0, 0, 0, None, None, hinst, None)
    file_icona = Path(__file__).resolve().parent.parent / "symbiodeck.ico"
    h_icona = user32.LoadImageW(None, str(file_icona), 1, 0, 0, 0x10 | 0x40) if file_icona.exists() else None
    icona = _NOTIFYICONDATAW()
    icona.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
    icona.hWnd, icona.uID, icona.uFlags = hwnd_icona, 1, 0x1 | 0x2 | 0x4      # NIF_MESSAGE | NIF_ICON | NIF_TIP
    icona.uCallbackMessage = WM_ICONA
    icona.hIcon = h_icona or user32.LoadIconW(None, ctypes.c_void_p(32512))  # IDI_APPLICATION
    icona.szTip = "Jarvis: clic per pausa, Symbiodeck o chiudere"
    icona_messa = bool(hwnd_icona) and bool(shell32.Shell_NotifyIconW(0, ctypes.byref(icona)))   # NIM_ADD
    hotkey_ok = False
    if hwnd_icona:
        try:
            hotkey_ok = bool(user32.RegisterHotKey(hwnd_icona, 1, 0x0002 | 0x0004, ord("J")))   # Ctrl+Shift+J
        except Exception:
            hotkey_ok = False

    HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)

    class _KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                    ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _MSLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [("pt", wt.POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD),
                    ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    # I ganci su mouse e tastiera (WH_*_LL) fanno aspettare OGNI movimento del mouse e ogni tasto di tutto il PC
    # finché il thread che li ha messi non risponde. Prima stavano sempre accesi nel ciclo di disegno, che dorme
    # 20-50 ms: il mouse andava a scatti anche a riposo (provato dall'utente il 2026-12-15). Ora vivono in un thread
    # tutto loro con GetMessageW (risponde subito) e solo mentre Jarvis lavora: a riposo non c'è nessun gancio.
    ferma_ev = threading.Event()
    user32.GetMessageW.argtypes = [ctypes.c_void_p, wt.HWND, wt.UINT, wt.UINT]
    user32.GetMessageW.restype = wt.BOOL
    user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.PostThreadMessageW.restype = wt.BOOL
    user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]

    clic_coda = []                     # azioni dai ganci (altro thread) al ciclo di disegno: list.append è atomica

    @HOOKPROC
    def _kbd_hook(nCode, wp, lp):
        if nCode >= 0 and lp:
            kb = ctypes.cast(lp, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
            if kb.vkCode == 0x1B:
                if stato.menu:
                    if wp in (0x0100, 0x0104):
                        clic_coda.append("chiudi_menu")
                elif stato.attivo and freno.evento(wp in (0x0100, 0x0104)):
                    ferma_ev.set()
        return user32.CallNextHookEx(None, nCode, wp, lp)

    presa = {}                         # widget premuto: {x, y, dx, dy, mossa} finché non si rilascia
    destro_preso = {}                  # clic destro sul widget: mangia anche il WM_RBUTTONUP

    @HOOKPROC
    def _mouse_hook(nCode, wp, lp):
        # Il movimento passa sempre (lo si guarda solo mentre il widget è premuto, per trascinarlo); si prendono il
        # clic sinistro/destro sul widget, sul menu, sui bottoni Conferma/Annulla o sullo STOP e il relativo rilascio.
        if nCode >= 0 and lp and (wp in (0x0201, 0x0204, 0x0205) or presa):
            ms = ctypes.cast(lp, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
            if wp == 0x0201:
                iniettato = bool(ms.flags & 0x00000001)  # LLMHF_INJECTED
                azione, prendi = clic_hud(stato, ms.pt.x, ms.pt.y, pw_prim, iniettato=iniettato, pulsante="sinistro")
                if azione == "menu":            # si decide al rilascio: clic (menu) o trascinamento
                    dx, dy = stato.spostamento
                    presa.update(x=ms.pt.x, y=ms.pt.y, dx=dx, dy=dy, mossa=False)
                elif azione == "ferma":
                    ferma_ev.set()
                    clic_coda.append("chiudi_menu")
                elif azione:
                    clic_coda.append(azione)
                if prendi:
                    return 1
            elif wp == 0x0204:                  # WM_RBUTTONDOWN: menu contestuale sul widget
                iniettato = bool(ms.flags & 0x00000001)
                azione, prendi = clic_hud(stato, ms.pt.x, ms.pt.y, pw_prim, iniettato=iniettato, pulsante="destro")
                if azione:
                    clic_coda.append(azione)
                if prendi:
                    destro_preso["si"] = True
                    return 1
            elif wp == 0x0205:                  # WM_RBUTTONUP
                if destro_preso.pop("si", False):
                    return 1
            elif wp == 0x0200:                  # WM_MOUSEMOVE con il widget premuto
                mx, my = ms.pt.x - presa["x"], ms.pt.y - presa["y"]
                if presa["mossa"] or abs(mx) + abs(my) > 6:
                    presa["mossa"] = True
                    stato.spostamento = limita_spostamento(presa["dx"] + mx, presa["dy"] + my, pw_prim,
                                                           (vx, vy, vw, vh))
                    clic_coda.append("spostata")
            elif wp == 0x0202:                  # rilascio sinistro
                mossa = presa.get("mossa")
                presa.clear()
                clic_coda.append("posata" if mossa else "menu")
                return 1
        return user32.CallNextHookEx(None, nCode, wp, lp)

    ganci = {"thread": None, "tid": 0}

    def _thread_ganci():
        ganci["tid"] = kernel32.GetCurrentThreadId()
        hk = user32.SetWindowsHookExW(13, _kbd_hook, None, 0)
        hm = user32.SetWindowsHookExW(14, _mouse_hook, None, 0)
        m = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:   # i ganci girano dentro GetMessageW
                pass
        finally:
            if hk:
                user32.UnhookWindowsHookEx(hk)
            if hm:
                user32.UnhookWindowsHookEx(hm)

    def _ganci(accesi: bool):
        t = ganci["thread"]
        vivo = t is not None and t.is_alive()
        if accesi and not vivo:
            ganci["tid"] = 0
            ganci["thread"] = threading.Thread(target=_thread_ganci, daemon=True)
            ganci["thread"].start()
        elif not accesi and vivo and ganci["tid"]:
            user32.PostThreadMessageW(ganci["tid"], 0x0012, 0, 0)   # WM_QUIT
            t.join(timeout=1.0)
            ganci["thread"] = None

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                    ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]

    class _BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte),
                    ("SourceConstantAlpha", ctypes.c_byte), ("AlphaFormat", ctypes.c_byte)]

    class _RECTF(ctypes.Structure):
        _fields_ = [("X", ctypes.c_float), ("Y", ctypes.c_float),
                    ("Width", ctypes.c_float), ("Height", ctypes.c_float)]

    class _POINTF(ctypes.Structure):
        _fields_ = [("X", ctypes.c_float), ("Y", ctypes.c_float)]

    scr_dc = user32.GetDC(None)
    mem_dc = gdi32.CreateCompatibleDC(scr_dc)
    bmi = _BITMAPINFOHEADER(ctypes.sizeof(_BITMAPINFOHEADER), vw, -vh, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    dib = gdi32.CreateDIBSection(scr_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    old_bmp = gdi32.SelectObject(mem_dc, dib)
    blend = _BLENDFUNCTION(0, 0, 255, 1)
    pt_dst = wt.POINT(vx, vy)
    pt_src = wt.POINT(0, 0)
    sz = wt.SIZE(vw, vh)

    font_family = ctypes.c_void_p()
    font = ctypes.c_void_p()
    font_small = ctypes.c_void_p()
    font_big = ctypes.c_void_p()
    font_menu = ctypes.c_void_p()
    font_icone = ctypes.c_void_p()
    famiglia_icone = ctypes.c_void_p()
    for nome_icone in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if gdiplus.GdipCreateFontFamilyFromName(nome_icone, None, ctypes.byref(famiglia_icone)) == 0 and famiglia_icone:
            gdiplus.GdipCreateFont(famiglia_icone, ctypes.c_float(15.0 * SCALA_UI), 0, 2, ctypes.byref(font_icone))
            break
    str_fmt = ctypes.c_void_p()
    gdiplus.GdipCreateFontFamilyFromName("Segoe UI", None, ctypes.byref(font_family))
    if font_family:
        gdiplus.GdipCreateFont(font_family, ctypes.c_float(14.5), 1, 2, ctypes.byref(font))
        gdiplus.GdipCreateFont(font_family, ctypes.c_float(11.0), 0, 2, ctypes.byref(font_small))
        gdiplus.GdipCreateFont(font_family, ctypes.c_float(18.0), 1, 2, ctypes.byref(font_big))
        # voci del menu: stessa misura delle pillole della barra di scrittura (13 px x zoom), non grassetto
        gdiplus.GdipCreateFont(font_family, ctypes.c_float(13.5 * SCALA_UI), 0, 2, ctypes.byref(font_menu))
    gdiplus.GdipCreateStringFormat(0, 0, ctypes.byref(str_fmt))
    fmt_centro = ctypes.c_void_p()   # testo centrato nelle pillole
    gdiplus.GdipCreateStringFormat(0, 0, ctypes.byref(fmt_centro))
    if fmt_centro:
        gdiplus.GdipSetStringFormatAlign(fmt_centro, 1)       # StringAlignmentCenter
        gdiplus.GdipSetStringFormatLineAlign(fmt_centro, 1)
    fmt_riga = ctypes.c_void_p()     # a sinistra, centrato in verticale (voci del menu)
    gdiplus.GdipCreateStringFormat(0, 0, ctypes.byref(fmt_riga))
    if fmt_riga:
        gdiplus.GdipSetStringFormatLineAlign(fmt_riga, 1)

    # Riquadro della sfera con la pillola (in alto al centro del monitor principale), in coordinate del DIB
    hud_w, hud_h = min(HUD_LARGHEZZA, vw), min(HUD_ALTEZZA, vh)
    pt_dst_hud = wt.POINT(0, 0)
    pt_src_hud = wt.POINT(0, 0)
    sz_hud = wt.SIZE(hud_w, hud_h)
    base_bits = bits.value or 0

    def _regione_hud():
        """Il riquadro della sfera dov'è adesso (si può trascinare), in coordinate del DIB."""
        dx, dy = stato.spostamento
        hx = max(0, min(vw - hud_w, prim_ox + dx + (pw_prim - hud_w) // 2))
        hy = max(0, min(vh - hud_h, prim_oy + dy))
        pt_dst_hud.x, pt_dst_hud.y = vx + hx, vy + hy
        pt_src_hud.x, pt_src_hud.y = hx, hy
        return hx, hy

    def _pulisci_hud():
        hx, hy = _regione_hud()
        for riga in range(hy, hy + hud_h):
            ctypes.memset(base_bits + (riga * vw + hx) * 4, 0, hud_w * 4)

    def _mostra(compatta: bool):
        if compatta:
            user32.UpdateLayeredWindow(hwnd, scr_dc, ctypes.byref(pt_dst_hud), ctypes.byref(sz_hud),
                                       mem_dc, ctypes.byref(pt_src_hud), 0, ctypes.byref(blend), 2)
        else:
            user32.UpdateLayeredWindow(hwnd, scr_dc, ctypes.byref(pt_dst), ctypes.byref(sz),
                                       mem_dc, ctypes.byref(pt_src), 0, ctypes.byref(blend), 2)

    def _disegna(ora: float):
        # Solo la sfera (presenza: ascolto, penso, parlo): si pulisce e si mostra solo il suo riquadro, ~240 KB a
        # fotogramma invece dell'intero schermo virtuale (33 MB a 30 fotogrammi/s su un 4K, ~1 GB/s per niente).
        compatta = modalita_compatta(stato)
        if compatta:
            _pulisci_hud()
        else:
            ctypes.memset(bits, 0, vw * vh * 4)
        if not stato.visibile:
            _mostra(compatta)
            return
        g = ctypes.c_void_p()
        gdiplus.GdipCreateFromHDC(mem_dc, ctypes.byref(g))
        gdiplus.GdipSetSmoothingMode(g, 4)

        col_hex = stato.colore_corrente()
        fase = ora * 2.2
        respiro = 0.5 + 0.5 * math.sin(fase)

        def _pen(argb, w=3.0, dashed=False):
            p = ctypes.c_void_p()
            gdiplus.GdipCreatePen1(wt.DWORD(argb), ctypes.c_float(w), 2, ctypes.byref(p))
            if dashed:
                gdiplus.GdipSetPenDashStyle(p, 1)  # Dash
            return p

        def _brush(argb):
            b = ctypes.c_void_p()
            gdiplus.GdipCreateSolidFill(wt.DWORD(argb), ctypes.byref(b))
            return b

        def _testo(txt, x, y, w, h, argb=0xFFFFFFFF, fnt=font, fmt=None):
            if not fnt or not txt:
                return
            b = _brush(argb)
            rect = _RECTF(float(x), float(y), float(w), float(h))
            gdiplus.GdipDrawString(g, str(txt), -1, fnt, ctypes.byref(rect), fmt or str_fmt, b)
            gdiplus.GdipDeleteBrush(b)

        def _riquadro(x, y, w, h, r, riempi, bordo, spessore=1.0):
            """Rettangolo con gli angoli arrotondati (raggio r), come i pulsanti della barra di scrittura."""
            path = ctypes.c_void_p()
            if gdiplus.GdipCreatePath(0, ctypes.byref(path)) != 0 or not path:
                return False
            d = float(max(1, min(2 * r, w, h)))
            for ax, ay, ang in ((x, y, 180), (x + w - d, y, 270), (x + w - d, y + h - d, 0), (x, y + h - d, 90)):
                gdiplus.GdipAddPathArc(path, ctypes.c_float(ax), ctypes.c_float(ay), ctypes.c_float(d),
                                       ctypes.c_float(d), ctypes.c_float(ang), ctypes.c_float(90))
            gdiplus.GdipClosePathFigure(path)
            b = _brush(riempi)
            gdiplus.GdipFillPath(g, b, path)
            gdiplus.GdipDeleteBrush(b)
            p = _pen(bordo, spessore)
            gdiplus.GdipDrawPath(g, p, path)
            gdiplus.GdipDeletePen(p)
            gdiplus.GdipDeletePath(path)
            return True

        def _pillola(x, y, w, h, riempi, bordo):
            # Rettangolo con i lati corti a semicerchio: due archi chiusi in un percorso
            path = ctypes.c_void_p()
            if gdiplus.GdipCreatePath(0, ctypes.byref(path)) != 0 or not path:
                return False
            gdiplus.GdipAddPathArc(path, ctypes.c_float(x), ctypes.c_float(y), ctypes.c_float(h), ctypes.c_float(h),
                                   ctypes.c_float(90), ctypes.c_float(180))
            gdiplus.GdipAddPathArc(path, ctypes.c_float(x + w - h), ctypes.c_float(y), ctypes.c_float(h),
                                   ctypes.c_float(h), ctypes.c_float(270), ctypes.c_float(180))
            gdiplus.GdipClosePathFigure(path)
            b = _brush(riempi)
            gdiplus.GdipFillPath(g, b, path)
            gdiplus.GdipDeleteBrush(b)
            p = _pen(bordo, 2.0)
            gdiplus.GdipDrawPath(g, p, path)
            gdiplus.GdipDeletePen(p)
            gdiplus.GdipDeletePath(path)
            return True

        # 1. Alone perimetrale morbido multi-livello + staffe angolari HUD sul monitor principale
        if stato.attivo:
            for spess, alpha_base in ((14.0, 22), (8.0, 48), (4.0, 95), (2.0, 175)):
                a = int(alpha_base * (0.8 + 0.2 * respiro))
                p = _pen(_colore_argb(col_hex, a), spess)
                gdiplus.GdipDrawRectangle(g, p, ctypes.c_float(prim_ox + spess / 2),
                                          ctypes.c_float(prim_oy + spess / 2),
                                          ctypes.c_float(pw_prim - spess), ctypes.c_float(ph_prim - spess))
                gdiplus.GdipDeletePen(p)
            p_ang = _pen(_colore_argb(col_hex, 230), 3.0)
            L = 26.0
            for ax, ay, dx, dy in (
                (prim_ox + 6, prim_oy + 6, 1, 1),
                (prim_ox + pw_prim - 6, prim_oy + 6, -1, 1),
                (prim_ox + 6, prim_oy + ph_prim - 6, 1, -1),
                (prim_ox + pw_prim - 6, prim_oy + ph_prim - 6, -1, -1),
            ):
                gdiplus.GdipDrawLine(g, p_ang, ctypes.c_float(ax), ctypes.c_float(ay),
                                     ctypes.c_float(ax + dx * L), ctypes.c_float(ay))
                gdiplus.GdipDrawLine(g, p_ang, ctypes.c_float(ax), ctypes.c_float(ay),
                                     ctypes.c_float(ax), ctypes.c_float(ay + dy * L))
            gdiplus.GdipDeletePen(p_ang)

        # 2. Sfera olografica Jarvis in alto al centro (animazione distinta per attività) + pillola HUD con STOP
        sfera_ox, sfera_oy = prim_ox + stato.spostamento[0], prim_oy + stato.spostamento[1]   # dove l'ha messa l'utente
        if stato.sfera and stato.solo_riposo:
            # A riposo: pillola scura ultra-sottile stile Skydive («Controlla PC» + mic) centrata sulla sfera
            sx, sy = sfera_ox + pw_prim // 2, sfera_oy + 38
            col_r = "#8A96A3" if stato.in_pausa else "#39D5FF"
            pw_r, ph_r = 188.0, 32.0
            px_r, py_r = sx - pw_r / 2.0, sy - ph_r / 2.0
            _pillola(px_r, py_r, pw_r, ph_r, 0xEB1C1C1F, 0x35FFFFFF)
            b_dot = _brush(_colore_argb(col_r, 220))
            gdiplus.GdipFillEllipse(g, b_dot, ctypes.c_float(px_r + 12), ctypes.c_float(sy - 4.5),
                                    ctypes.c_float(9), ctypes.c_float(9))
            gdiplus.GdipDeleteBrush(b_dot)
            _testo("Controlla PC", px_r + 28, py_r + 6, 126, 22, 0xFFE4E4E7, font_small)
            # Piccolo glifo microfono a destra
            mx = px_r + pw_r - 20
            p_mic = _pen(0xFFA1A1AA, 1.5)
            gdiplus.GdipDrawArc(g, p_mic, ctypes.c_float(mx - 4), ctypes.c_float(sy - 6), ctypes.c_float(8),
                                ctypes.c_float(10), ctypes.c_float(0), ctypes.c_float(360))
            gdiplus.GdipDrawLine(g, p_mic, ctypes.c_float(mx), ctypes.c_float(sy + 4),
                                 ctypes.c_float(mx), ctypes.c_float(sy + 7))
            gdiplus.GdipDeletePen(p_mic)
        elif stato.sfera:
            stile = stato.stile_corrente()
            anim = stile["animazione"]
            sx = sfera_ox + pw_prim // 2
            sy = sfera_oy + 38
            r_glow = 24 + int(8 * respiro + 10 * stato.livello)
            bg_sfera = _brush(_colore_argb(col_hex, 55))
            gdiplus.GdipFillEllipse(g, bg_sfera, ctypes.c_float(sx - r_glow), ctypes.c_float(sy - r_glow),
                                    ctypes.c_float(r_glow * 2), ctypes.c_float(r_glow * 2))
            gdiplus.GdipDeleteBrush(bg_sfera)

            # Anelli rotanti (velocità in base all'attività)
            vel_rot = 160.0 if anim == "orbita_pensa" else (110.0 if anim == "mirino_clicca" else 65.0)
            ang1 = (ora * vel_rot) % 360
            ang2 = (-ora * vel_rot * 1.5) % 360
            p_ext = _pen(_colore_argb(col_hex, 225), 2.4, dashed=True)
            gdiplus.GdipDrawArc(g, p_ext, ctypes.c_float(sx - 22), ctypes.c_float(sy - 22),
                                ctypes.c_float(44), ctypes.c_float(44),
                                ctypes.c_float(ang1), ctypes.c_float(270))
            gdiplus.GdipDeletePen(p_ext)

            p_int = _pen(_colore_argb("#8FF0FF" if anim != "radar_allerta" else "#FF5468", 210), 2.0)
            gdiplus.GdipDrawArc(g, p_int, ctypes.c_float(sx - 15), ctypes.c_float(sy - 15),
                                ctypes.c_float(30), ctypes.c_float(30),
                                ctypes.c_float(ang2), ctypes.c_float(210))
            gdiplus.GdipDeletePen(p_int)

            # Effetti dedicati alle 7 animazioni
            if anim == "orbita_pensa":
                b_sat = _brush(_colore_argb("#FFD166", 240))
                for k in range(3):
                    a_sat = ora * 3.8 + k * (2.0 * math.pi / 3.0)
                    ox = sx + 25.0 * math.cos(a_sat)
                    oy = sy + 25.0 * math.sin(a_sat)
                    gdiplus.GdipFillEllipse(g, b_sat, ctypes.c_float(ox - 3), ctypes.c_float(oy - 3),
                                            ctypes.c_float(6), ctypes.c_float(6))
                gdiplus.GdipDeleteBrush(b_sat)
            elif anim == "equalizzatore_parlo":
                b_eq = _brush(_colore_argb("#4DFFB8", 230))
                for k in range(6):
                    h_bar = 6.0 + 16.0 * (0.5 + 0.5 * math.sin(ora * 12.0 + k * 0.9)) * max(0.35, stato.livello or 0.7)
                    bx = sx - 42 + k * 6 if k < 3 else sx + 24 + (k - 3) * 6
                    gdiplus.GdipFillRectangle(g, b_eq, ctypes.c_float(bx), ctypes.c_float(sy - h_bar / 2),
                                              ctypes.c_float(3.5), ctypes.c_float(h_bar))
                gdiplus.GdipDeleteBrush(b_eq)
            elif anim == "battito_scrive":
                p_scan = _pen(_colore_argb("#60A5FA", 200), 2.0)
                dx_scan = -16 + 32 * (0.5 + 0.5 * math.sin(ora * 7.0))
                gdiplus.GdipDrawLine(g, p_scan, ctypes.c_float(sx + dx_scan), ctypes.c_float(sy - 14),
                                     ctypes.c_float(sx + dx_scan), ctypes.c_float(sy + 14))
                gdiplus.GdipDeletePen(p_scan)
            elif anim == "radar_allerta":
                rad_r = 16.0 + ((ora * 28.0) % 24.0)
                p_rad = _pen(_colore_argb("#FF5468", int(220 * (1.0 - (rad_r - 16.0) / 24.0))), 2.2)
                gdiplus.GdipDrawEllipse(g, p_rad, ctypes.c_float(sx - rad_r), ctypes.c_float(sy - rad_r),
                                        ctypes.c_float(rad_r * 2), ctypes.c_float(rad_r * 2))
                gdiplus.GdipDeletePen(p_rad)

            # Nucleo pulsante
            r_nuc = 7 + int(2 * respiro + 3 * stato.livello)
            b_nuc = _brush(_colore_argb(col_hex, 245))
            gdiplus.GdipFillEllipse(g, b_nuc, ctypes.c_float(sx - r_nuc), ctypes.c_float(sy - r_nuc),
                                    ctypes.c_float(r_nuc * 2), ctypes.c_float(r_nuc * 2))
            gdiplus.GdipDeleteBrush(b_nuc)

            # Pillola HUD sotto la sfera
            pw, ph = 380, 38
            px = sfera_ox + (pw_prim - pw) // 2
            py = sfera_oy + 74
            # pillola scura arrotondata come quella a riposo (era un rettangolo blu notte col bordo azzurro, 2026-12-18)
            _pillola(px, py, pw, ph, 0xF21C1C1F, _colore_argb(col_hex, 150))
            b_dot = _brush(_colore_argb(col_hex, 235))
            gdiplus.GdipFillEllipse(g, b_dot, ctypes.c_float(px + 15), ctypes.c_float(py + ph / 2 - 4.5),
                                    ctypes.c_float(9), ctypes.c_float(9))
            gdiplus.GdipDeleteBrush(b_dot)

            base_txt = stato.avviso["testo"] if stato.avviso else (
                (stato.didascalia or stile["etichetta"]) if stato.attivo else stile["etichetta"])
            hud_txt = f"{base_txt} ▍" if (anim == "battito_scrive" and int(ora * 3) % 2 == 0) else base_txt
            _testo(hud_txt, px + 32, py, pw - 76, ph, 0xFFF4F4F5, font, fmt_riga)

            # Pulsante circolare STOP a destra della pillola
            if stato.attivo:
                rx0, ry0, rx1, ry1 = rettangolo_tasto_stop(pw_prim, sfera_ox, sfera_oy)
                b_stop = _brush(0xEEFF5468)
                gdiplus.GdipFillEllipse(g, b_stop, ctypes.c_float(rx0), ctypes.c_float(ry0),
                                        ctypes.c_float(rx1 - rx0), ctypes.c_float(ry1 - ry0))
                gdiplus.GdipDeleteBrush(b_stop)
                b_sq = _brush(0xFFFFFFFF)
                scx, scy = (rx0 + rx1) / 2, (ry0 + ry1) / 2
                gdiplus.GdipFillRectangle(g, b_sq, ctypes.c_float(scx - 4), ctypes.c_float(scy - 4),
                                          ctypes.c_float(8), ctypes.c_float(8))
                gdiplus.GdipDeleteBrush(b_sq)
                if stato.lenta:
                    _pillola(px + (pw - 180) / 2, py + ph + 8, 180.0, 26.0, 0xEB261C0E, 0xCCFFB341)
                    _testo("Connessione lenta", px + (pw - 180) / 2 + 8, py + ph + 8, 164.0, 26.0,
                           0xFFFFB341, font_small, fmt_centro)
                elif stato.latenza_s is not None and not stato.conferma and not stato.menu:
                    badge_txt = f"{stato.latenza_s:.1f} s"
                    bw_lat = 78.0
                    _pillola(px + (pw - bw_lat) / 2, py + ph + 6, bw_lat, 22.0, 0xD8111318, 0x5539D5FF)
                    _testo(badge_txt, px + (pw - bw_lat) / 2 + 4, py + ph + 6, bw_lat - 8, 22.0,
                           0xFF8FF0FF, font_small, fmt_centro)

        # 2a-bis. Barra sottotitoli live in basso al centro (traduzione simultanea / commenti / quiz)
        if stato.sottotitolo:
            st_txt = stato.sottotitolo.get("testo", "")
            st_lang = stato.sottotitolo.get("lingua", "")
            etichetta_sub = f"[{st_lang}]  {st_txt}" if st_lang else st_txt
            sw_sub = float(max(260, min(780, len(etichetta_sub) * 10 + 48)))
            sh_sub = 46.0 if len(etichetta_sub) <= 72 else 68.0
            sx_sub = prim_ox + (pw_prim - sw_sub) / 2.0
            sy_sub = prim_oy + ph_prim - sh_sub - 64.0
            if _pillola(sx_sub, sy_sub, sw_sub, sh_sub, 0xEE0D0F14, 0x8839D5FF):
                _testo(etichetta_sub, sx_sub + 18, sy_sub + 4, sw_sub - 36, sh_sub - 8,
                       0xFFF8FAFC, font_big if sh_sub < 50 else font, fmt_centro)

        # 2b. Scheda locale Conferma / Annulla (prioritaria sul menu)
        if stato.conferma:
            cx0, cy0, cx1, cy1 = rettangolo_conferma(pw_prim, sfera_ox, sfera_oy, stato.fondo)
            cw, ch = cx1 - cx0, cy1 - cy0
            _pillola(cx0, cy0, cw, ch, 0xEE111318, 0xCCFF5468)
            titolo_c = "Conferma fisica richiesta" if stato.conferma.get("alto") else "Conferma richiesta"
            _testo(titolo_c, cx0 + 14, cy0 + 9, cw - 28, 20, 0xFFFF7A8A, font_small)
            _testo(stato.conferma.get("descrizione", ""), cx0 + 14, cy0 + 29, cw - 28, 36, 0xFFF4F4F5, font_small)
            r_ok, r_no = rettangoli_bottoni_conferma(pw_prim, sfera_ox, sfera_oy, stato.fondo)
            if _pillola(r_ok[0], r_ok[1], r_ok[2] - r_ok[0], r_ok[3] - r_ok[1], 0xEB0E3B2B, 0xCC10B981):
                _testo("Conferma", r_ok[0] + 6, r_ok[1], r_ok[2] - r_ok[0] - 12, r_ok[3] - r_ok[1],
                       0xFF6EE7B7, font_small, fmt_centro)
            if _pillola(r_no[0], r_no[1], r_no[2] - r_no[0], r_no[3] - r_no[1], 0xEB3B1219, 0xCCFF5468):
                _testo("Annulla", r_no[0] + 6, r_no[1], r_no[2] - r_no[0] - 12, r_no[3] - r_no[1],
                       0xFFFF94A1, font_small, fmt_centro)
            tot = max(1.0, float(stato.conferma.get("totale", 45.0)))
            rimasto = max(0.0, min(1.0, (stato.conferma.get("scadenza", ora) - ora) / tot))
            b_prog = _brush(0xCCFF5468)
            gdiplus.GdipFillRectangle(g, b_prog, ctypes.c_float(cx0 + 14), ctypes.c_float(cy1 - 5),
                                      ctypes.c_float((cw - 28) * rimasto), ctypes.c_float(2.5))
            gdiplus.GdipDeleteBrush(b_prog)

        # 2c. Menu della sfera: pulsanti di vetro sotto la pillola (vedi clic_hud)
        if stato.menu:
            righe_menu = rettangoli_menu(pw_prim, len(stato.menu), sfera_ox, sfera_oy, stato.campo,
                                         stato.fondo - vy, (0, 0, vw, vh))
            if righe_menu:
                x0s, y0s = righe_menu[0][0], righe_menu[0][1]
                _riquadro(x0s, y0s, righe_menu[0][2] - x0s, righe_menu[-1][3] - y0s, _su(12),
                          MENU_SCHEDA[0], MENU_SCHEDA[1], max(1.0, SCALA_UI * 0.75))
            for (id_, etichetta), (mx0, my0, mx1, my1) in zip(stato.menu, righe_menu):
                riempi, col_t, col_i = colori_voce_menu(id_, stato.menu_sopra == id_)
                pad = _su(6)
                if riempi >> 24:
                    _riquadro(mx0 + pad, my0 + pad, mx1 - mx0 - 2 * pad, my1 - my0 - 2 * pad, _su(8), riempi, riempi)
                x_icona = mx0 + pad + _su(14)
                if font_icone and id_ in ICONE_MENU:
                    _testo(ICONE_MENU[id_], x_icona, my0, _su(20), my1 - my0, col_i, font_icone, fmt_centro)
                _testo(testo_voce_menu(etichetta), x_icona + _su(34), my0, mx1 - x_icona - _su(40), my1 - my0,
                       col_t, font_menu or font, fmt_riga)

        # 3. Cursore olografico Jarvis animato (scia + puntatore + ripple)
        if stato.cursore:
            dt = max(0.0, ora - stato.cursore_inizio)
            t_mov = min(1.0, dt / 0.14)
            ix, iy = interpola_cursore(stato.cursore_prec, (stato.cursore["x"], stato.cursore["y"]), t_mov)
            cx, cy = ix - vx, iy - vy
            if stato.cursore_prec:
                px0, py0 = stato.cursore_prec[0] - vx, stato.cursore_prec[1] - vy
                p_scia = _pen(_colore_argb(col_hex, 110), 2.5)
                gdiplus.GdipDrawLine(g, p_scia, ctypes.c_float(px0), ctypes.c_float(py0),
                                     ctypes.c_float(cx), ctypes.c_float(cy))
                gdiplus.GdipDeletePen(p_scia)

            # Onda ripple al clic
            ripple_t = min(1.0, dt / 0.65)
            r_rip = 8.0 + 30.0 * ripple_t
            a_rip = int(220 * (1.0 - ripple_t))
            if a_rip > 5:
                p_rip = _pen(_colore_argb(col_hex, a_rip), 2.5)
                gdiplus.GdipDrawEllipse(g, p_rip, ctypes.c_float(cx - r_rip), ctypes.c_float(cy - r_rip),
                                        ctypes.c_float(r_rip * 2), ctypes.c_float(r_rip * 2))
                gdiplus.GdipDeletePen(p_rip)

            # Puntatore olografico triangolare distinto dal cursore Windows
            pts = (_POINTF * 4)(
                _POINTF(cx, cy),
                _POINTF(cx + 16, cy + 8),
                _POINTF(cx + 7, cy + 10),
                _POINTF(cx + 4, cy + 19),
            )
            b_cur = _brush(_colore_argb(col_hex, 240))
            gdiplus.GdipFillPolygon(g, b_cur, pts, 4, 0)
            gdiplus.GdipDeleteBrush(b_cur)
            p_cur = _pen(0xFFFFFFFF, 1.5)
            gdiplus.GdipDrawPolygon(g, p_cur, pts, 4)
            gdiplus.GdipDeletePen(p_cur)

        # 4. Lavagna desktop (9 forme)
        for f in stato.annotazioni:
            tipo = f.get("tipo")
            c_hex = f.get("colore", "#39D5FF")
            argb = _colore_argb(c_hex, 235)
            if tipo == "cerchio":
                cx, cy, r = f["x"] - vx, f["y"] - vy, f.get("raggio", 28)
                p = _pen(argb, 3.5)
                gdiplus.GdipDrawEllipse(g, p, ctypes.c_float(cx - r), ctypes.c_float(cy - r),
                                        ctypes.c_float(r * 2), ctypes.c_float(r * 2))
                gdiplus.GdipDeletePen(p)
                if f.get("etichetta"):
                    _testo(f["etichetta"], cx - r, cy + r + 4, max(180, r * 2), 26, argb)
            elif tipo == "riquadro":
                x0, y0 = min(f["x0"], f["x1"]) - vx, min(f["y0"], f["y1"]) - vy
                rw, rh = abs(f["x1"] - f["x0"]), abs(f["y1"] - f["y0"])
                p = _pen(argb, 3.5)
                gdiplus.GdipDrawRectangle(g, p, ctypes.c_float(x0), ctypes.c_float(y0),
                                          ctypes.c_float(rw), ctypes.c_float(rh))
                gdiplus.GdipDeletePen(p)
                if f.get("etichetta"):
                    _testo(f["etichetta"], x0, max(4, y0 - 26), max(220, rw), 26, argb)
            elif tipo == "evidenzia":
                x0, y0 = min(f["x0"], f["x1"]) - vx, min(f["y0"], f["y1"]) - vy
                rw, rh = abs(f["x1"] - f["x0"]), abs(f["y1"] - f["y0"])
                b = _brush(_colore_argb(c_hex, 75))
                gdiplus.GdipFillRectangle(g, b, ctypes.c_float(x0), ctypes.c_float(y0),
                                          ctypes.c_float(rw), ctypes.c_float(rh))
                gdiplus.GdipDeleteBrush(b)
            elif tipo == "freccia":
                x0, y0, x1, y1 = f["x0"] - vx, f["y0"] - vy, f["x1"] - vx, f["y1"] - vy
                p = _pen(argb, 4.0)
                gdiplus.GdipDrawLine(g, p, ctypes.c_float(x0), ctypes.c_float(y0),
                                     ctypes.c_float(x1), ctypes.c_float(y1))
                ang = math.atan2(y1 - y0, x1 - x0)
                for off in (2.6, -2.6):
                    px = x1 + 14 * math.cos(ang + off)
                    py = y1 + 14 * math.sin(ang + off)
                    gdiplus.GdipDrawLine(g, p, ctypes.c_float(x1), ctypes.c_float(y1),
                                         ctypes.c_float(px), ctypes.c_float(py))
                gdiplus.GdipDeletePen(p)
            elif tipo == "testo":
                tx, ty = f["x"] - vx, f["y"] - vy
                bg = _brush(0xCC061019)
                gdiplus.GdipFillRectangle(g, bg, ctypes.c_float(tx - 6), ctypes.c_float(ty - 4),
                                          ctypes.c_float(260), ctypes.c_float(28))
                gdiplus.GdipDeleteBrush(bg)
                _testo(f.get("testo", ""), tx, ty, 250, 24, argb)
            elif tipo == "passo":
                cx, cy = f["x"] - vx, f["y"] - vy
                b = _brush(argb)
                gdiplus.GdipFillEllipse(g, b, ctypes.c_float(cx - 16), ctypes.c_float(cy - 16),
                                        ctypes.c_float(32), ctypes.c_float(32))
                gdiplus.GdipDeleteBrush(b)
                _testo(f.get("numero", "1"), cx - 7, cy - 11, 24, 24, 0xFF030A14)
                if f.get("etichetta"):
                    _testo(f["etichetta"], cx + 22, cy - 10, 240, 26, 0xFFFFFFFF)
            elif tipo == "tracciato":
                punti = f.get("punti") or []
                if len(punti) >= 2:
                    p = _pen(argb, float(f.get("spessore", 3)))
                    for i in range(len(punti) - 1):
                        gdiplus.GdipDrawLine(g, p,
                                             ctypes.c_float(punti[i][0] - vx), ctypes.c_float(punti[i][1] - vy),
                                             ctypes.c_float(punti[i + 1][0] - vx), ctypes.c_float(punti[i + 1][1] - vy))
                    gdiplus.GdipDeletePen(p)
                    if f.get("etichetta"):
                        _testo(f["etichetta"], punti[0][0] - vx, punti[0][1] - vy - 24, 220, 24, argb)
            elif tipo == "lista":
                lx, ly = f["x"] - vx, f["y"] - vy
                voci = f.get("voci") or []
                lw = 320
                lh = 36 + max(1, len(voci)) * 24 + 10
                bg = _brush(0xDF04101E)
                gdiplus.GdipFillRectangle(g, bg, ctypes.c_float(lx), ctypes.c_float(ly),
                                          ctypes.c_float(lw), ctypes.c_float(lh))
                gdiplus.GdipDeleteBrush(bg)
                pl = _pen(argb, 2.0)
                gdiplus.GdipDrawRectangle(g, pl, ctypes.c_float(lx), ctypes.c_float(ly),
                                          ctypes.c_float(lw), ctypes.c_float(lh))
                gdiplus.GdipDeletePen(pl)
                _testo(f.get("titolo", "Piano"), lx + 12, ly + 8, lw - 24, 24, argb)
                for idx, v in enumerate(voci):
                    vy_row = ly + 36 + idx * 24
                    fatto = bool(v.get("fatto")) if isinstance(v, dict) else False
                    txt_v = v.get("testo", "") if isinstance(v, dict) else str(v)
                    col_v = 0xFF4DFFB8 if fatto else 0xFFDFF6FF
                    pref = "✓ " if fatto else "○ "
                    _testo(pref + txt_v, lx + 12, vy_row, lw - 24, 22, col_v, font_small)
            elif tipo == "fumetto":
                fx, fy = f["x"] - vx, f["y"] - vy
                txt = str(f.get("testo", ""))
                fnt_u = font_big if int(f.get("dimensione", 18)) >= 20 else font
                bw = max(140, min(420, len(txt) * 11 + 28))
                bh = 36
                bg = _brush(0xE0061019)
                gdiplus.GdipFillRectangle(g, bg, ctypes.c_float(fx), ctypes.c_float(fy),
                                          ctypes.c_float(bw), ctypes.c_float(bh))
                gdiplus.GdipDeleteBrush(bg)
                pf = _pen(argb, 2.0)
                gdiplus.GdipDrawRectangle(g, pf, ctypes.c_float(fx), ctypes.c_float(fy),
                                          ctypes.c_float(bw), ctypes.c_float(bh))
                gdiplus.GdipDeletePen(pf)
                _testo(txt, fx + 12, fy + 6, bw - 24, bh - 10, argb, fnt_u)
            elif tipo == "pillola":
                txt = str(f.get("testo", ""))
                sub = str(f.get("sottotitolo", ""))
                sfondo_c = _colore_argb(f.get("sfondo"), 0xEB) if f.get("sfondo") else 0xEB14161B
                txt_c = _colore_argb(f.get("colore_testo"), 255) if f.get("colore_testo") else argb
                dim = int(f.get("dimensione", 14))
                fnt_p = font_big if dim >= 18 else (font_small if dim <= 12 else font)
                max_len = max(len(txt), len(sub))
                pw_ = float(max(84, min(480, max_len * (11 if dim >= 18 else 9) + 40)))
                ph_ = 62.0 if sub else (42.0 if dim >= 18 else 34.0)
                px_, py_ = f["x"] - vx - pw_ / 2, f["y"] - vy - ph_ / 2   # (x, y) = centro
                if sub:
                    bg_c = _brush(sfondo_c)
                    gdiplus.GdipFillRectangle(g, bg_c, ctypes.c_float(px_), ctypes.c_float(py_),
                                              ctypes.c_float(pw_), ctypes.c_float(ph_))
                    gdiplus.GdipDeleteBrush(bg_c)
                    pc = _pen(argb, 2.0)
                    gdiplus.GdipDrawRectangle(g, pc, ctypes.c_float(px_), ctypes.c_float(py_),
                                              ctypes.c_float(pw_), ctypes.c_float(ph_))
                    gdiplus.GdipDeletePen(pc)
                    _testo(txt, px_ + 14, py_ + 8, pw_ - 28, 26, txt_c, fnt_p)
                    _testo(sub, px_ + 14, py_ + 34, pw_ - 28, 22, txt_c, font_small)
                elif _pillola(px_, py_, pw_, ph_, sfondo_c, argb):
                    _testo(txt, px_ + 12, py_, pw_ - 24, ph_, txt_c, fnt_p, fmt_centro)
            elif tipo == "frecce_gruppo":
                gx, gy = f["x"] - vx, f["y"] - vy
                spess = float(f.get("spessore", 2.2))
                p_fg = _pen(argb, spess)
                for bx, by in (f.get("bersagli") or [])[:20]:
                    tx, ty = bx - vx, by - vy
                    gdiplus.GdipDrawLine(g, p_fg, ctypes.c_float(gx), ctypes.c_float(gy),
                                         ctypes.c_float(tx), ctypes.c_float(ty))
                    ang = math.atan2(ty - gy, tx - gx)
                    for delta in (2.55, -2.55):
                        gdiplus.GdipDrawLine(g, p_fg, ctypes.c_float(tx), ctypes.c_float(ty),
                                             ctypes.c_float(tx + 12 * math.cos(ang + delta)),
                                             ctypes.c_float(ty + 12 * math.sin(ang + delta)))
                gdiplus.GdipDeletePen(p_fg)
                txt = str(f.get("testo", ""))
                if txt:
                    sfondo_c = _colore_argb(f.get("sfondo"), 0xEB) if f.get("sfondo") else _colore_argb(f.get("colore"), 0xEB)
                    txt_c = _colore_argb(f.get("colore_testo"), 255) if f.get("colore_testo") else 0xFFFFFFFF
                    pw_ = float(max(72, min(260, len(txt) * 10 + 30)))
                    ph_ = 30.0
                    px_, py_ = gx - pw_ / 2, gy - ph_ / 2
                    if _pillola(px_, py_, pw_, ph_, sfondo_c, argb):
                        _testo(txt, px_ + 10, py_, pw_ - 20, ph_, txt_c, font_small, fmt_centro)

        gdiplus.GdipDeleteGraphics(g)
        _mostra(compatta)

    # Jarvis si riavvia con os._exit (niente atexit): senza questo la sovrimpressione restava viva da sola, una in più
    # a ogni riavvio, ferma nell'ultimo stato e magari con i ganci accesi (4 rimaste il 2026-12-16 mattina).
    # Un handle al processo padre (non il suo PID, che Windows può riusare) dice quando è uscito.
    kernel32.OpenProcess.restype = wt.HANDLE
    kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    kernel32.WaitForSingleObject.restype = wt.DWORD
    try:
        pid_padre = int(os.environ.get("JARVIS_PID") or os.getppid())
    except (ValueError, OSError):
        pid_padre = 0
    h_padre = kernel32.OpenProcess(0x00100000, False, pid_padre) if pid_padre > 0 else None   # SYNCHRONIZE
    ultimo_padre = 0.0

    msg = wt.MSG()
    pt_mouse = wt.POINT()
    ultimo_draw = 0.0
    sporco = True
    try:
        while not stato.chiudi_richiesto:
            if h_padre and time.monotonic() - ultimo_padre > 1.0:
                ultimo_padre = time.monotonic()
                if kernel32.WaitForSingleObject(h_padre, 0) == 0:   # WAIT_OBJECT_0: Jarvis non c'è più
                    break
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == 0x0012:
                    stato.chiudi_richiesto = True
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            while True:
                try:
                    raw, _ = sock.recvfrom(MAX_PACCHETTO + 1)
                except BlockingIOError:
                    break
                except OSError:
                    break
                pacchetto = verifica_pacchetto(raw, token_atteso)
                if pacchetto:
                    try:
                        stato.applica(pacchetto)
                    except (ValueError, TypeError, KeyError, AttributeError):
                        pass   # pacchetto firmato ma malformato (es. "secondi": "tanti"): si scarta, l'HUD resta su
                    sporco = True
            _ganci(bool((stato.attivo or stato.sfera or stato.conferma) and not stato.nascosto_gioco))
            while clic_coda:
                azione = clic_coda.pop(0)
                if azione == "menu":
                    stato.apri_menu(completo=False)
                    _apri_campo()
                elif azione == "menu_destro":
                    _chiudi_campo()
                    stato.apri_menu(completo=True)
                elif azione == "scrivi":
                    stato.apri_menu(completo=False)
                    _apri_campo()
                elif azione == "centra":
                    stato.menu = None
                    stato.spostamento = (0, 0)
                    salva_spostamento(file_posizione, 0, 0)
                elif azione == "spostata":
                    stato.menu = None
                elif azione == "posata":
                    salva_spostamento(file_posizione, *stato.spostamento)
                elif azione == "chiudi_menu":
                    stato.menu = None
                else:
                    stato.menu = None
                    _azione_menu(azione)
                sporco = True
            # voce del menu sotto il mouse: si evidenzia (feedback al passaggio, 2026-12-18)
            sopra = None
            if stato.menu and user32.GetCursorPos(ctypes.byref(pt_mouse)):
                sopra = voce_menu_sotto(stato, pt_mouse.x, pt_mouse.y, pw_prim)
            if sopra != stato.menu_sopra:
                stato.menu_sopra = sopra
                sporco = True
            # il campo per scrivere vive col menu: chiuso il menu si chiude, chiuso lui (Invio, Esc) si chiude il menu
            pc = campo["proc"]
            if pc is not None:
                if pc.poll() is not None:
                    campo["proc"] = None
                    stato.campo = False
                    stato.menu = None
                    sporco = True
                elif not stato.menu:
                    _chiudi_campo()
                    sporco = True
                else:
                    stato.menu_scadenza = time.monotonic() + MENU_DURATA     # mentre scrivi non scade
            if menu_icona:
                azione = menu_icona.pop(0)
                if azione in ("apri_barra", "scrivi"):
                    stato.apri_menu(completo=False)
                    _apri_campo()
                elif azione == "centra":
                    stato.menu = None
                    stato.spostamento = (0, 0)
                    salva_spostamento(file_posizione, 0, 0)
                else:
                    _azione_menu(azione)
                sporco = True
            if ferma_ev.is_set():
                ferma_ev.clear()
                stato.applica({"tipo": "fermato"})
                sporco = True
                threading.Thread(target=_chiama_ferma_lavoro, args=(jarvis_porta, jarvis_interno), daemon=True).start()
            ora = time.monotonic()
            era_vis = stato.visibile
            stato.pota(ora)
            if era_vis != stato.visibile:
                sporco = True
            animata = stato.visibile and not stato.solo_riposo
            if sporco or (animata and ora - ultimo_draw >= 0.033):
                _disegna(ora)
                ultimo_draw = ora
                sporco = False
            time.sleep(0.02 if animata else 0.05)
    finally:
        _ganci(False)
        _chiudi_campo()
        if icona_messa:
            shell32.Shell_NotifyIconW(2, ctypes.byref(icona))                    # NIM_DELETE
        if font:
            gdiplus.GdipDeleteFont(font)
        if font_small:
            gdiplus.GdipDeleteFont(font_small)
        if font_big:
            gdiplus.GdipDeleteFont(font_big)
        if font_family:
            gdiplus.GdipDeleteFontFamily(font_family)
        if str_fmt:
            gdiplus.GdipDeleteStringFormat(str_fmt)
        if fmt_centro:
            gdiplus.GdipDeleteStringFormat(fmt_centro)
        if fmt_riga:
            gdiplus.GdipDeleteStringFormat(fmt_riga)
        if font_menu:
            gdiplus.GdipDeleteFont(font_menu)
        if font_icone:
            gdiplus.GdipDeleteFont(font_icone)
        if famiglia_icone:
            gdiplus.GdipDeleteFontFamily(famiglia_icone)
        gdi32.SelectObject(mem_dc, old_bmp)
        gdi32.DeleteObject(dib)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, scr_dc)
        user32.DestroyWindow(hwnd)
        gdiplus.GdiplusShutdown(gp_token)
        sock.close()


if __name__ == "__main__":
    _esegui_processo_windows()
