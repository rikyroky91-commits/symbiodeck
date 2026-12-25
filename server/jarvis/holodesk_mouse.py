"""Le mani di Holo Desk come un touch screen multi-tocco su tutto Windows (o solo sulla pagina di Holo Desk).

Riprogettato il 2026-12-19 dopo le prove dal vivo («si riesce a spostare il mouse ma quando cerco di cliccare non fa il
click in modo preciso e si sposta o resta premuto», «deve funzionare come un multi touch»):

- **Mano aperta o indice**: il puntatore del mouse segue la mano (passaggio sopra, tooltip). La zona dell'inquadratura
  che copre lo schermo segue la mano oltre i bordi e si regola con «Calibra».
- **Pizzico (pollice + indice)**: il punto si blocca dov'era la mano ~0,1 s PRIMA del pizzico (chiudendo le dita la
  mano si sposta) e non parte niente finché non si capisce cosa vuoi:
  - riapri senza esserti spostato di due terzi di palmo = **clic** in quel punto, comunque sia durato il pizzico;
  - due clic vicini entro 1 s = **doppio clic** nello STESSO punto del primo (apre cartelle e file);
  - ti sposti di più = **trascina**: col dito vero di Windows (scorre pagine e liste) o col mouse
    su file, cartelle, schede e barre del titolo (li sposta), a seconda di cosa c'è sotto;
  - **scorrere un elenco** (Esplora file, chat, elenchi dei siti), come su un tablet: su o giù subito = scorre; di
    lato, o fermo 0,6 s («PRESO») e poi dove vuoi = prende la voce e la sposta. Prima la prendeva sempre
    (2026-12-25: «come faccio a scorrere giu con le mani?»);
  - tieni fermo 1 s = **tasto destro**.
  Misurato dal vivo il 2026-12-19: un pizzico «da clic» sposta la mano fino a 0,34 palmi (200-500 px sullo
  schermo): con la soglia in pixel ogni clic diventava un trascinamento.
- **Due mani in pizzico = zoom** dove puntava la mano: Ctrl+rotella (va in browser, Esplora file, Office, foto).
  «Dita» usa due dita vere di Windows (pinch e rotazione nelle app touch), «finestra» ridimensiona la finestra.
- **Zona che segue la mano e la sua grandezza**: la parte d'inquadratura che copre lo schermo è grande
  `k_palmi` palmi (più vicino alla camera = zona più grande, stessa precisione) e si sposta con la mano oltre i bordi.
- **Precisione quando rallenti** (2026-12-25): a mano lenta il puntatore fa meno strada della mano, così si centrano i
  pulsanti piccoli; correndo torna uno a uno e recupera la differenza poco per volta. Idea di PRISM (S. Frees, G. D.
  Kessler, «Precise and Rapid Interaction through Scaled Manipulation», IEEE VR 2005).
- **Pugno** fermo su una finestra: la prende; muovi la mano e aprila per lasciarla (bordi = mezzo schermo, in alto =
  schermo intero). Solo su Windows, non sulla pagina (holodesk_presa.py).
- **Clic a sosta** (facoltativo): puntatore fermo = clic, per chi non riesce a pizzicare bene.
- `vittoria` (V: indice + medio) tenuta 0,5 s: menu rapido (holodesk_menu.py); pollice + medio: tasto destro.
- **Mira assistita** (con Maverick acceso): UI Automation dice cosa c'è sotto il puntatore; il tocco va al centro del
  pulsante o della voce più vicina (vedi holodesk_bersagli.py).
- **Maverick al lavoro**: le mani si fermano (`pausa_pilota`), altrimenti il cursore mosso dalla mano gli rovinava
  clic, trascinamenti e scorrimenti.
- Sicurezza: il mouse fisico mette in pausa le mani; mano persa, Esc o spegnimento sollevano sempre ogni dito/tasto.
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
    _user32.WindowFromPoint.argtypes = [wintypes.POINT]
    _user32.WindowFromPoint.restype = wintypes.HWND
    _user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    _user32.GetAncestor.restype = wintypes.HWND
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
else:
    _user32 = None

_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_ABSOLUTE = 0x8000
_VK_CONTROL = 0x11
_KEYEVENTF_KEYUP = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010

EXPLORER = {"CabinetWClass", "ExploreWClass", "Progman", "WorkerW"}
SCRIVANIA = {"Progman", "WorkerW"}      # il desktop non scorre: trascinare sposta sempre le icone


def _dimensione_schermo() -> tuple[int, int]:
    if _user32 is None:
        return (1920, 1080)
    return max(320, int(_user32.GetSystemMetrics(0))), max(240, int(_user32.GetSystemMetrics(1)))


_ELEVATI: dict[int, tuple[float, bool]] = {}


def _processo_elevato(pid: int) -> bool:
    """True se il processo (0 = questo) gira come amministratore. Un processo che non si lascia nemmeno interrogare
    con i diritti minimi conta come protetto."""
    if sys.platform != "win32":
        return False
    ora = time.monotonic()
    ult = _ELEVATI.get(pid)
    if ult is not None and ora - ult[0] < (3600.0 if pid == 0 else 5.0):
        return ult[1]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                        ctypes.POINTER(wintypes.DWORD)]
    elevato = False
    hp = k32.GetCurrentProcess() if pid == 0 else k32.OpenProcess(0x1000, False, pid)   # QUERY_LIMITED_INFORMATION
    if not hp:
        elevato = pid != 0
    else:
        tok = wintypes.HANDLE()
        if adv.OpenProcessToken(hp, 0x0008, ctypes.byref(tok)):                       # TOKEN_QUERY
            val, n = wintypes.DWORD(0), wintypes.DWORD(0)
            if adv.GetTokenInformation(tok, 20, ctypes.byref(val), 4, ctypes.byref(n)):  # TokenElevation
                elevato = bool(val.value)
            k32.CloseHandle(tok)
        elif pid != 0:
            elevato = True
        if pid != 0:
            k32.CloseHandle(hp)
    _ELEVATI[pid] = (ora, elevato)
    if len(_ELEVATI) > 200:
        _ELEVATI.clear()
    return elevato


def _posizione_cursore() -> tuple[int, int]:
    if _user32 is None:
        return (0, 0)
    pt = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


class _DriverReale:
    """Input veri a Windows: tocco iniettato (se disponibile), mouse e tastiera Win32."""

    def __init__(self):
        self._tocco = None
        self._tocco_provato = False
        self._protetta = (0.0, 0, False)        # (quando, hwnd, risposta): ricontrollata ogni 0,5 s

    def finestra_protetta(self) -> bool:
        """La finestra davanti è di un programma avviato come amministratore (es. FIFA Mod Manager) e il pannello no:
        Windows (UIPI) scarta tocchi, clic e tasti iniettati verso di lei."""
        if _user32 is None or _processo_elevato(0):
            return False
        ora = time.monotonic()
        h = _user32.GetForegroundWindow()
        if ora - self._protetta[0] < 0.5 and h == self._protetta[1]:
            return self._protetta[2]
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        v = bool(h) and _processo_elevato(int(pid.value))
        self._protetta = (ora, h, v)
        return v

    @property
    def tocco_pronto(self) -> bool:
        if not self._tocco_provato:
            self._tocco_provato = True
            try:
                from jarvis.holodesk_tocco import IniettoreTocco
                self._tocco = IniettoreTocco()
            except Exception:
                self._tocco = None
        return bool(self._tocco and self._tocco.pronto)

    def tocco(self, contatti) -> bool:
        return bool(self.tocco_pronto and self._tocco.invia(contatti))

    def schermo(self) -> tuple[int, int]:
        return _dimensione_schermo()

    def cursore(self) -> tuple[int, int]:
        return _posizione_cursore()

    def sposta(self, x: int, y: int) -> None:
        if _user32 is None:
            return
        # movimento assoluto «da mouse» invece di SetCursorPos: dopo un tocco Windows nasconde la freccia e solo un
        # movimento del mouse la fa ricomparire
        sw, sh = _dimensione_schermo()
        nx = int(round(int(x) * 65535 / max(1, sw - 1)))
        ny = int(round(int(y) * 65535 / max(1, sh - 1)))
        _user32.mouse_event(_MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE, nx, ny, 0, 0)

    def sinistra_giu(self) -> None:
        if _user32 is not None:
            _user32.mouse_event(_MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)

    def sinistra_su(self) -> None:
        if _user32 is not None:
            _user32.mouse_event(_MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    def clic(self, x: int, y: int) -> None:
        if _user32 is None:
            return
        _user32.SetCursorPos(int(x), int(y))
        _user32.mouse_event(_MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        _user32.mouse_event(_MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    ascolta = None              # funzione: Jarvis comincia ad ascoltare (la mette holodesk.py)

    def esegui_menu(self, voce: str) -> bool:
        if voce == "jarvis":
            return bool(self.ascolta and self.ascolta())
        from jarvis.holodesk_menu import esegui
        return esegui(voce)

    def doppio_clic(self, x: int, y: int) -> None:
        if _user32 is None:
            return
        _user32.SetCursorPos(int(x), int(y))
        for _ in range(2):
            _user32.mouse_event(_MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            _user32.mouse_event(_MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    def clic_destro(self) -> None:
        if _user32 is not None:
            _user32.mouse_event(_MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
            _user32.mouse_event(_MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)

    def rotella(self, delta: int) -> None:
        if _user32 is not None and delta:
            _user32.mouse_event(_MOUSEEVENTF_WHEEL, 0, 0, int(delta) & 0xFFFFFFFF, 0)

    def pixel_per_scatto(self) -> float:
        """Quanti pixel scorre Esplora file con uno scatto di rotella (120), nelle coordinate di questo processo.
        Misurato il 2026-12-25: circa 100 pixel al 100%, con le 3 righe per scatto di serie."""
        try:
            righe = ctypes.c_uint(3)
            _user32.SystemParametersInfoW(0x0068, 0, ctypes.byref(righe), 0)      # SPI_GETWHEELSCROLLLINES
            quante = righe.value if 1 <= righe.value <= 20 else 3
            return 100.0 * quante / 3 * max(96, _user32.GetDpiForSystem()) / 96
        except (AttributeError, OSError):
            return 100.0

    def zoom_ctrl(self, passi: int) -> None:
        if _user32 is None or not passi:
            return
        _user32.keybd_event(_VK_CONTROL, 0, 0, 0)
        try:
            _user32.mouse_event(_MOUSEEVENTF_WHEEL, 0, 0, int(passi * 120) & 0xFFFFFFFF, 0)
        finally:
            _user32.keybd_event(_VK_CONTROL, 0, _KEYEVENTF_KEYUP, 0)

    def classe_finestra(self, x: int, y: int) -> str:
        if _user32 is None:
            return ""
        h = _user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
        h = _user32.GetAncestor(h, 2) if h else None
        if not h:
            return ""
        buf = ctypes.create_unicode_buffer(128)
        _user32.GetClassNameW(h, buf, 128)
        return buf.value

    @property
    def presa(self):
        """Il pugno che sposta le finestre (holodesk_presa.py)."""
        if getattr(self, "_presa", None) is None:
            from jarvis.holodesk_presa import PresaFinestra
            self._presa = PresaFinestra()
        return self._presa

    def pagina_davanti(self) -> bool:
        """In primo piano c'è Holo Desk: la sua pagina (titolo con «Holo Desk») o l'app «Symbiodeck» che la contiene
        come scheda (prima solo il titolo: dentro l'app le mani non facevano niente, 2026-12-19)."""
        if _user32 is None:
            return False
        h = _user32.GetForegroundWindow()
        if not h:
            return False
        buf = ctypes.create_unicode_buffer(256)
        _user32.GetWindowTextW(h, buf, 256)
        return "Holo Desk" in buf.value or buf.value.strip().lower().startswith("symbiodeck")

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


class DriverPagina:
    """Le mani dentro la pagina di Holo Desk, senza toccare Windows (2026-12-19: «non riesco ad andare in tutto lo
    schermo. usa il mouse invece della configurazione di prima. non fa lo zoom nelle cartelle perché sbaglia
    bersaglio»). Prima il modo pagina muoveva il mouse vero e iniettava tocchi convertendo la posizione della pagina
    sullo schermo (dentro l'app è un iframe spostato): la zona non copriva la pagina, la freccia del mouse si muoveva.
    Ora il motore lavora in pixel della pagina e ogni azione (clic, doppio clic, tasto destro, dita giù/muovi/su)
    diventa un evento numerato che la pagina riceve col flusso SSE ed esegue sotto il cerchio della mano."""

    virtuale = True
    tocco_pronto = True

    def __init__(self, w: float = 1600.0, h: float = 900.0):
        from collections import deque
        self.dim = (float(w), float(h))
        self.pos = (self.dim[0] / 2, self.dim[1] / 2)
        self.eventi = deque(maxlen=80)
        self._n = 0
        self.davanti = None             # funzione: la finestra davanti è Holo Desk / Symbiodeck

    def _ev(self, tipo: str, x: float, y: float, **altro) -> None:
        self._n += 1
        w, h = self.dim
        self.eventi.append(dict(altro, n=self._n, t=tipo, x=round(x / w, 4), y=round(y / h, 4)))

    def schermo(self) -> tuple[int, int]:
        return int(self.dim[0]), int(self.dim[1])

    def cursore(self) -> tuple[int, int]:
        return int(self.pos[0]), int(self.pos[1])

    def sposta(self, x: int, y: int) -> None:
        self.pos = (x, y)

    def tocco(self, contatti) -> bool:
        for cid, x, y, fase in contatti:
            self._ev("dito", x, y, id=int(cid), fase=fase)
        return True

    def sinistra_giu(self) -> None:
        self._ev("dito", *self.pos, id=0, fase="giu")

    def sinistra_su(self) -> None:
        self._ev("dito", *self.pos, id=0, fase="su")

    def clic(self, x: int, y: int) -> None:
        self.pos = (x, y)
        self._ev("clic", x, y)

    def doppio_clic(self, x: int, y: int) -> None:
        self.pos = (x, y)
        self._ev("doppio", x, y)

    def clic_destro(self) -> None:
        self._ev("destro", *self.pos)

    def rotella(self, d: int) -> None:
        self._ev("rotella", *self.pos, d=int(d))

    def zoom_ctrl(self, p: int) -> None:
        self._ev("zoom", *self.pos, d=int(p))

    def scala_finestra_attiva(self, f: float) -> bool:
        return False

    def classe_finestra(self, x: int, y: int) -> str:
        return ""

    def pagina_davanti(self) -> bool:
        try:
            return bool(self.davanti()) if self.davanti else False
        except Exception:
            return False

    def esegui_menu(self, voce: str) -> bool:
        return False

    def ultimi(self) -> list[dict]:
        return list(self.eventi)


class MouseManiVR:
    """Le mani tracciate da Holo Desk come puntatore + touch screen a due dita (vedi docstring del modulo)."""

    FRAME_CONFERMA = 2          # fotogrammi di pizzico prima di appoggiare il dito (un fotogramma ballerino non tocca)
    RIAVVOLGI_S = 0.10          # il dito va dove era la mano così tanto prima dell'inizio del pizzico
    # spostamento della mano (in palmi veri) oltre il quale il pizzico diventa trascinamento. Un pizzico «da clic» sposta
    # la mano fino a 0,34 palmi misurati alla vecchia maniera, che di lato sono 0,6 veri
    SOGLIA_PALMI = 0.65
    K_PALMI = 3.5               # quanti palmi di braccio per tutto lo schermo, di serie (era 4: ora la mira fine è a parte)
    TIENI_DESTRO_S = 1.0        # pizzico tenuto fermo così a lungo = tasto destro
    PRENDI_PAGINA_S = 0.45      # sulla pagina di Holo Desk: pizzico fermo così a lungo = prendi (poi trascini)
    VELOCITA_MAX = 2.5          # schermi al secondo: più veloce = mano che si sposta, non un pizzico voluto
    LIBERO_FRAME = 2            # fotogrammi senza pizzico prima di sollevare il dito
    PERSA_FRAME = 4             # fotogrammi senza la mano prima di sollevare il dito
    DOPPIO_S = 1.0
    DOPPIO_PX = 60
    RAGGIO_MIRA = 30            # pixel: fin dove la mira assistita attira il dito su un pulsante
    BORDO = 4                   # pixel dal bordo: i tocchi sul bordo aprirebbero i gesti di Windows
    DISTANZA_DUE_DITA = 260     # pixel tra le due dita virtuali all'inizio di un pinch a due mani («dita»)
    PASSI_ZOOM = 6              # passi di Ctrl+rotella per raddoppio (logaritmico) della distanza tra le mani
    ASPETTO_CAMERA = 16 / 9     # l'inquadratura analizzata è 640×360
    TRASCINA_COL_MOUSE = {"TitleBar", "TabItem", "HeaderItem", "ScrollBar"}       # sempre, in ogni direzione
    VOCI_ELENCO = {"ListItem", "TreeItem", "DataItem"}      # su o giù scorre, di lato o dopo una sosta si prende
    PRENDI_VOCE_S = 0.6         # fermo così a lungo prima di muoversi = prende la voce invece di scorrere
    MOSSO_PALMI = 0.15          # quanto si deve spostare la mano per non essere più «ferma»
    DESTRO_FERMA_S = 0.2        # il tasto destro aspetta che la mano sia ferma da così: chi sta partendo vuole trascinare
    SCATTO_ROTELLA = 20         # un sesto di scatto: fluido, e accettato da Esplora file
    GUADAGNO_ROTELLA = 1.5      # l'elenco scorre una volta e mezza la strada della mano: meno bracciate

    def __init__(self, driver=None, orologio=time.monotonic, margine: float = 0.30, deadzone_px: float = 2.0):
        self.driver = driver or _DriverReale()
        self._orologio = orologio
        # di serie una zona al centro grande il 40% dell'inquadratura; «Calibra» la adatta al braccio dell'utente
        self.margine = max(0.0, min(0.40, float(margine)))
        self.deadzone_px = max(0.0, float(deadzone_px))
        self.zona = (self.margine, 1.0 - self.margine, self.margine, 1.0 - self.margine)
        self._casa = (0.5, 0.5)         # centro della zona di serie o calibrata: ci si torna muovendosi in fretta
        self.modalita_zoom = "zoom"     # "zoom" (Ctrl+rotella) | "dita" (due dita vere) | "finestra" (ridimensiona)
        self.k_palmi = self.K_PALMI     # larghezza della zona in palmi (la regola «Calibra»)
        self._palmo: float | None = None
        self.sensibilita = 1.0
        # scelte dell'utente (holodesk.py le salva): vedi `imposta_scelte`
        self.precisione = 0.6           # 0 = puntatore sempre uno a uno, 0,85 = rallenta molto nei movimenti fini
        self.sosta_s = 0.0              # clic a sosta: secondi col puntatore fermo (0 = spento)
        self.mostra_mano = True         # la mano di vetro accanto al puntatore (se no solo l'anellino)
        self.pugno_finestre = True      # il pugno prende e sposta le finestre
        self.mano = "auto"              # quale mano punta: "auto", "destra", "sinistra"
        self.soglie_pizzico = None      # (chiuso, aperto) di chi usa, da «Calibra»; None = quelle di serie

        self._cam_prec: tuple[float, float, float] | None = None       # (x, y, t) della mano nel fotogramma prima
        self._vel_palmi = 0.0
        self._chiusura = 0.0            # quanto sono vicine pollice e indice (1 = pizzico): l'anello si stringe
        self._tenuta = 0.0              # quanto manca al tasto destro o al clic a sosta (0..1)
        self._sosta_xy = None
        self._sosta_t = 0.0
        self._pugno: dict | None = None
        self.aggancio: tuple | None = None      # riquadro (0..1) dove andrà la finestra se la lasci adesso

        self.attivo = False             # Mouse Mani / Touch OS: tutto Windows
        self.pagina = False             # Holo Desk aperto: solo quando la sua pagina è in primo piano
        self.sistema = False            # Holo Desk acceso ma la pagina non è davanti: le mani comandano tutto Windows
        self.protetta = False           # davanti c'è un'app da amministratore: Windows scarta i nostri input
        # dove sta la pagina sullo schermo (pixel logici), comunicato dalla pagina stessa ogni secondo: in modo
        # «pagina» le mani si muovono solo lì dentro. None = tutto lo schermo; w == 0 = pagina nascosta
        self.area_pagina: tuple[float, float, float, float] | None = None
        self.area_t = 0.0
        self.menu_pagina = None         # funzione(voce) -> bool: il menu a V in modo pagina agisce dentro Holo Desk
        self.assistito = False          # Maverick acceso: mira assistita
        self.pausa_pilota = False       # Maverick sta usando mouse e tastiera
        self.bersagli = None            # LettoreBersagli (UI Automation) o None

        self.fase = "libero"            # libero | due | aspetta (con _giu = dito 0 appoggiato)
        self._prim = None               # slot della mano che punta
        self._persa = 0
        self._sx: float | None = None
        self._sy: float | None = None
        self._ultimo_xy_inviato: tuple[int, int] | None = None
        self._pausa_fino = 0.0
        self._storia: list[tuple[float, float, float]] = []    # (t, x, y) del puntatore, ultimi 0,5 s
        self._onset_t: float | None = None
        self._onset_n = 0
        self._ultima_richiesta_b = (0.0, -999.0, -999.0)

        self._giu = False
        self._c0 = (0.0, 0.0)
        self._c = (0.0, 0.0)
        self._raw0 = (0.0, 0.0)
        self._cam0 = (0.0, 0.0)
        self._palmo0 = 0.1
        self._drag_tipo = ""            # "" (non ancora) | "tocco" | "mouse"
        self._t_giu = 0.0
        self._libero = 0
        self._bers_giu = None
        self._sosta = (0.0, 0.0, 0.0)   # dove e da quando la mano è ferma, durante il pizzico
        self._sosta_max = 0.0           # la sosta più lunga di questo pizzico
        self._rot_y, self._rot_resto = None, 0.0
        self._tap_t = 0.0
        self._tap_xy = (0.0, 0.0)
        self._tap_rect = None

        self._due: dict | None = None
        self._destro_da = 0.0
        self._destro_inviato = False
        self._scroll_y_prec: float | None = None

        self.azione_hud = ""
        self.azione_hud_fino = 0.0
        self.zoom_barra: dict | None = None
        self.puntatori: list[dict] = []
        self.bersaglio: dict | None = None
        # menu rapido con la V (holodesk_menu.py)
        self.menu: dict | None = None
        self._v_da: float | None = None
        self._v_y0 = 0.0
        self._menu_bloccato = False

    # ── zona e coordinate ────────────────────────────────────────────────────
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
        self._casa = ((x0 + x1) / 2, (y0 + y1) / 2)
        self._sx = self._sy = None
        self._cam_prec = None
        return self.zona

    def imposta_scelte(self, scelte: dict) -> dict:
        """Le scelte dell'utente, con i limiti; le chiavi sconosciute o sbagliate si ignorano. Restituisce tutte."""
        for k, lo, hi in (("precisione", 0.0, 0.85), ("sosta_s", 0.0, 3.0), ("k_palmi", 2.0, 9.0)):
            try:
                if k in scelte:
                    v = max(lo, min(hi, float(scelte[k])))
                    setattr(self, k, 0.0 if k == "sosta_s" and v < 0.5 else v)
            except (TypeError, ValueError):
                pass
        if isinstance(scelte.get("pugno_finestre"), bool):
            self.pugno_finestre = scelte["pugno_finestre"]
        if isinstance(scelte.get("mostra_mano"), bool):
            self.mostra_mano = scelte["mostra_mano"]
        if scelte.get("mano") in ("auto", "destra", "sinistra"):
            self.mano = scelte["mano"]
        if scelte.get("modalita_zoom") in ("zoom", "dita", "finestra"):
            self.modalita_zoom = scelte["modalita_zoom"]
        sp = scelte.get("soglie_pizzico", self.soglie_pizzico)
        try:
            a, b = (float(v) for v in sp)
            self.soglie_pizzico = (a, b) if 0.08 <= a < b <= 1.2 else None
        except (TypeError, ValueError):
            self.soglie_pizzico = None
        return self.scelte()

    def scelte(self) -> dict:
        return {"precisione": round(self.precisione, 2), "sosta_s": round(self.sosta_s, 2),
                "k_palmi": round(self.k_palmi, 3), "pugno_finestre": self.pugno_finestre, "mano": self.mano,
                "mostra_mano": self.mostra_mano,
                "modalita_zoom": self.modalita_zoom,
                "soglie_pizzico": [round(v, 3) for v in self.soglie_pizzico] if self.soglie_pizzico else None}

    def _pagina_visibile(self, t: float) -> bool:
        a = self.area_pagina
        if a is None or t - self.area_t > 4.0:
            return True                 # nessuna notizia dalla pagina (pagina vecchia): come prima, tutto lo schermo
        return a[2] > 50 and a[3] > 50

    def _area(self) -> tuple[float, float, float, float]:
        """Rettangolo in cui si muovono le mani: la pagina di Holo Desk in modo pagina, se no tutto lo schermo."""
        sw, sh = self.driver.schermo()
        a = self.area_pagina
        if (not self.attivo and self.pagina and a is not None and a[2] > 50 and a[3] > 50
                and not getattr(self.driver, "virtuale", False) and self._orologio() - self.area_t <= 4.0):
            x, y = max(0.0, a[0]), max(0.0, a[1])
            return (x, y, max(50.0, min(a[2], sw - x)), max(50.0, min(a[3], sh - y)))
        return (0.0, 0.0, float(sw), float(sh))

    def _schermo_f(self, nx: float, ny: float, segui: bool = True) -> tuple[float, float]:
        """Inquadratura (0..1) -> pixel dello schermo, senza limiti ai bordi. Con segui=True la zona si sposta con la
        mano oltre i bordi (il puntatore resta sul bordo e torna indietro subito)."""
        x0, x1, y0, y1 = self.zona
        nx, ny = float(nx), float(ny)
        if segui:
            if nx < x0:
                x1, x0 = x1 - (x0 - nx), nx
            elif nx > x1:
                x0, x1 = x0 + (nx - x1), nx
            if ny < y0:
                y1, y0 = y1 - (y0 - ny), ny
            elif ny > y1:
                y0, y1 = y0 + (ny - y1), ny
            self.zona = (x0, x1, y0, y1)
        ax, ay, aw, ah = self._area()
        return (ax + (nx - x0) / max(0.02, x1 - x0) * (aw - 1), ay + (ny - y0) / max(0.02, y1 - y0) * (ah - 1))

    def _mappa(self, nx: float, ny: float) -> tuple[int, int]:
        x, y = self._schermo_f(nx, ny)
        return self._dentro(x, y, 0)

    def _dentro(self, x: float, y: float, bordo: int | None = None) -> tuple[int, int]:
        b = self.BORDO if bordo is None else bordo
        ax, ay, aw, ah = self._area()
        return (int(round(min(max(x, ax + b), ax + aw - 1 - b))), int(round(min(max(y, ay + b), ay + ah - 1 - b))))

    # ── dita ─────────────────────────────────────────────────────────────────
    def _contatti(self, lista) -> None:
        """[(id, x, y, fase)]: tocco vero se c'è, altrimenti il mouse (solo il dito 0)."""
        lista = [(cid,) + self._dentro(x, y) + (fase,) for cid, x, y, fase in lista]
        if getattr(self.driver, "tocco_pronto", False):
            self.driver.tocco(lista)
            return
        for cid, x, y, fase in lista:
            if cid != 0:
                continue
            self.driver.sposta(x, y)
            if fase == "giu":
                self.driver.sinistra_giu()
            elif fase in ("su", "annulla"):
                self.driver.sinistra_su()

    def _drag(self, fase: str) -> None:
        """Il trascinamento in corso: dito vero o tasto sinistro del mouse."""
        x, y = self._dentro(*self._c)
        if self._drag_tipo == "tocco":
            self._contatti([(0, x, y, fase)])
        elif self._drag_tipo == "mouse":
            self.driver.sposta(x, y)
            if fase == "giu":
                self.driver.sinistra_giu()
            elif fase in ("su", "annulla"):
                self.driver.sinistra_su()
            self._ultimo_xy_inviato = (x, y)
        elif self._drag_tipo == "rotella":
            # il puntatore resta sull'elenco (la rotella va alla finestra sotto il puntatore), il contenuto segue la mano
            fermo = self._dentro(*self._c0)
            if fase == "giu":
                self.driver.sposta(*fermo)
                self._rot_y, self._rot_resto = None, 0.0
            elif fase == "muovi":
                if self._rot_y is not None:
                    px = getattr(self.driver, "pixel_per_scatto", lambda: 100.0)()
                    self._rot_resto += (self._c[1] - self._rot_y) * 120 / max(1.0, px) * self.GUADAGNO_ROTELLA
                    # scatti tutti uguali: con taglie diverse Esplora file perde fino a un quarto della strada (misurato)
                    d = self.SCATTO_ROTELLA if self._rot_resto > 0 else -self.SCATTO_ROTELLA
                    while abs(self._rot_resto) >= self.SCATTO_ROTELLA:
                        self._rot_resto -= d
                        self.driver.rotella(d)
                self._rot_y = self._c[1]
            self._ultimo_xy_inviato = fermo

    def _solleva_tutto(self, annulla: bool = False) -> None:
        fase = "annulla" if annulla else "su"
        if self.fase == "due" and self._due and self._due.get("tocco"):
            a, b = self._due["pos"]
            self._contatti([(0, a[0], a[1], fase), (1, b[0], b[1], fase)])
        elif self._giu and self._drag_tipo:
            self._drag(fase)
        self._lascia_finestra(aggancia=False)
        self._drag_tipo = ""
        self._giu = False
        self._due = None
        self._ultimo_xy_inviato = None

    def _segna_hud(self, testo: str, durata_s: float = 0.7) -> None:
        self.azione_hud = testo
        self.azione_hud_fino = self._orologio() + durata_s

    def ferma(self) -> None:
        """Solleva sempre ogni dito / tasto e azzera lo stato."""
        try:
            self._solleva_tutto()
        finally:
            self.fase = "libero"
            self._prim = None
            self._sx = self._sy = None
            self._onset_t = None
            self._storia = []
            self._scroll_y_prec = None
            self._destro_inviato = False
            self._cam_prec = None
            self._sosta_xy = None
            self._tenuta = self._chiusura = 0.0
            self.zoom_barra = None
            self.puntatori = []
            self.azione_hud = ""
            self.menu = None
            self._v_da = None

    _rilascia_sinistro = ferma       # nome di prima, usato altrove

    def imposta_attivo(self, attivo: bool) -> None:
        val = bool(attivo)
        if not val:
            self.ferma()
        self.attivo = val

    def cursore_normalizzato(self) -> list[float] | None:
        """Dove le mani hanno messo davvero il puntatore (0..1 sullo schermo): l'overlay disegna lì l'anello."""
        if not self.puntatori:
            return None
        return [self.puntatori[0]["x"], self.puntatori[0]["y"]]

    def modo(self) -> str:
        return "sistema" if (self.attivo or self.sistema) else ("pagina" if self.pagina else "spento")

    def stato(self) -> dict:
        ora = self._orologio()
        b = self.bersaglio
        sw, sh = self.driver.schermo()
        return {
            "attivo": self.attivo,
            "modo": self.modo(),
            "fase": "giu" if self._giu else self.fase,
            "tocco": bool(getattr(self.driver, "tocco_pronto", False)),
            "assistito": self.assistito,
            "pausa_pilota": self.pausa_pilota,
            "modalita_zoom": self.modalita_zoom,
            "zona": [round(v, 4) for v in self.zona],
            "trascinando": bool(self._giu and self._drag_tipo),
            "k_palmi": round(self.k_palmi, 2),
            "in_pausa_mouse_fisico": ora < self._pausa_fino,
            "azione": self.azione_hud if ora <= self.azione_hud_fino else "",
            "zoom_barra": self.zoom_barra,
            "puntatori": list(self.puntatori),
            "protetta": bool(self.protetta),
            # «pagina»: coordinate in frazioni della pagina di Holo Desk (DriverPagina), se no dello schermo
            "spazio": "pagina" if getattr(self.driver, "virtuale", False) else "schermo",
            "menu": self._stato_menu(ora),
            "scelte": self.scelte(),
            "aggancio": list(self.aggancio) if self.aggancio else None,
            "bersaglio": None if not b or not b.get("rect") else {
                "nome": b.get("nome", ""), "tipo": b.get("tipo", ""),
                "rect": [round(b["rect"][0] / sw, 4), round(b["rect"][1] / sh, 4),
                         round(b["rect"][2] / sw, 4), round(b["rect"][3] / sh, 4)]},
        }

    # ── menu rapido ──────────────────────────────────────────────────────────
    def _stato_menu(self, ora: float) -> dict | None:
        mn = self.menu
        if not mn:
            return None
        sw, sh = self.driver.schermo()
        from jarvis.holodesk_menu import VOCI, RAGGIO
        return {"x": round(mn["centro"][0] / sw, 4), "y": round(mn["centro"][1] / sh, 4),
                "r": round(RAGGIO / sw, 4), "sel": mn["sel"],
                "aperto_da": round(max(0.0, ora - mn["t"]), 2),
                "voci": [{"id": v["id"], "nome": v["nome"], "x": round(p[0] / sw, 4), "y": round(p[1] / sh, 4)}
                         for v, p in zip(VOCI, mn["pts"])]}

    def _apri_menu(self, t) -> None:
        from jarvis.holodesk_menu import posizioni
        ax, ay, aw, ah = self._area()
        px, py = (self._sx, self._sy) if self._sx is not None else (ax + aw / 2, ay + ah / 2)
        centro, pts = posizioni(px, py, aw, ah, ax, ay)
        self.menu = {"centro": centro, "pts": pts, "t": t, "sel": None}
        self._onset_t = None
        self._segna_hud("MENU", 0.6)

    def _passo_v(self, m0, t) -> None:
        """V: il puntatore resta fermo; dopo 0,5 s si apre il menu."""
        from jarvis.holodesk_menu import TENUTA_S
        cur = m0.get("cursore") or [0.5, 0.5]
        y = float(cur[1])
        if self._v_da is None:
            # inizio della V: il puntatore torna dov'era prima che le dita si muovessero
            self._v_da, self._v_y0 = t, y
            self._scroll_y_prec = None
            if self._storia:
                self._sx, self._sy = self._punto_prima(t - 0.25)
                x, yy = int(round(self._sx)), int(round(self._sy))
                self.driver.sposta(x, yy)
                self._ultimo_xy_inviato = (x, yy)
        self._onset_t = None
        if self.menu is not None or self._menu_bloccato:
            return
        # la V non scorre più (2026-12-19: «lo riconosce come scorrere le finestre e basta»: tenendola ferma la mano
        # oscilla abbastanza da sembrare uno scorrimento). Per scorrere: pizzica e trascina (dito vero sulle pagine)
        if t - self._v_da >= TENUTA_S:
            self._apri_menu(t)
            self._menu_bloccato = True          # la stessa V non lo riapre dopo averlo chiuso

    def _scegli_menu(self, punto=None) -> None:
        mn, self.menu = self.menu, None
        from jarvis.holodesk_menu import VOCI, voce_puntata
        if mn and punto is not None:
            mn["sel"] = voce_puntata(punto[0], punto[1], mn["pts"])
        if mn and mn["sel"] is not None:
            voce = VOCI[mn["sel"]]
            try:
                if not self.attivo and self.pagina and self.menu_pagina is not None:
                    self.menu_pagina(voce["id"])            # dentro Holo Desk: Start, Finestre, File… della pagina
                else:
                    self.driver.esegui_menu(voce["id"])
            except Exception:
                pass
            self._segna_hud(voce["nome"].upper(), 0.9)
        else:
            self._segna_hud("MENU CHIUSO", 0.5)

    # ── ciclo per fotogramma ─────────────────────────────────────────────────
    def aggiorna(self, mani: list[dict], ora: float | None = None) -> dict:
        """Elabora il fotogramma corrente delle mani (0, 1 o 2) e applica tocchi, puntatore e gesti."""
        t = self._orologio() if ora is None else float(ora)
        self.zoom_barra = None
        attivo = (self.attivo or self.sistema
                  # con DriverPagina la scelta pagina/Windows l'ha già fatta Holo Desk (con la sua attesa di 0,6 s)
                  or (self.pagina and (getattr(self.driver, "virtuale", False)
                                       or (self.driver.pagina_davanti() and self._pagina_visibile(t)))))
        protetta = False
        if attivo and (self.attivo or self.sistema):
            try:
                protetta = bool(getattr(self.driver, "finestra_protetta", lambda: False)())
            except Exception:
                protetta = False
        if not attivo or self.pausa_pilota or protetta:
            if self._giu or self._due or self._pugno or self.puntatori:
                self.ferma()
            if self.pausa_pilota and attivo:
                self._segna_hud("MAVERICK AL LAVORO", 0.5)
            elif protetta:
                # niente tocchi a metà che Windows scarterebbe: si aspetta che torni davanti un'altra finestra
                self._segna_hud("APP DA AMMINISTRATORE: usa il mouse", 0.6)
            self.protetta = protetta
            return self.stato()
        self.protetta = False

        per_slot = {}
        for i, m in enumerate(mani or []):
            per_slot.setdefault(m.get("slot", i), m)
        if len(per_slot) > 1:
            # chi passa dietro ha la mano molto più piccola: non deve rubare il puntatore né fare lo zoom
            grande = max(float(m.get("palmo_scala") or 0) for m in per_slot.values())
            per_slot = {k: m for k, m in per_slot.items()
                        if k == self._prim or float(m.get("palmo_scala") or grande) >= 0.5 * grande}
        if self._prim not in per_slot:
            if self._prim is not None and (self._giu or self._pugno or self.fase == "due"):
                self._persa += 1
                if self._persa < self.PERSA_FRAME:       # un buco del tracker non solleva il dito
                    self._tieni_vivi()
                    return self.stato()
                if self._pugno and self._pugno["preso"]:
                    self._lascia_finestra(aggancia=self.aggancio is not None)       # uscita dall'inquadratura sul bordo: vale l'aggancio che si vedeva
                self._solleva_tutto()
                self._segna_hud("RILASCIO", 0.4)
                self.fase = "aspetta"
            self._prim = None
            self._onset_t = None
            self._sx = self._sy = None
            self._cam_prec = None
            self._sosta_xy = None
            self._tenuta = self._chiusura = 0.0
            if not per_slot:
                self.puntatori = []
                self.fase = "libero"
                self._scroll_y_prec = None
                self._v_da = None
                self._menu_bloccato = False
                if self.menu is not None:
                    self.menu = None
                    self._segna_hud("MENU CHIUSO", 0.5)
                return self.stato()
            # la mano che punta: quella che pizzica, se no quella più a destra (di solito la mano buona)
            pizz = [s for s, m in per_slot.items() if m.get("pizzico")]
            scelta = [s for s, m in per_slot.items() if m.get("lato") == self.mano]
            self._prim = (scelta[0] if scelta else pizz[0] if pizz
                          else max(per_slot, key=lambda s: (per_slot[s].get("cursore") or [0])[0]))
        self._persa = 0
        m0 = per_slot[self._prim]
        altra = next((m for s, m in per_slot.items() if s != self._prim), None)

        # mouse fisico mosso dall'utente (> 90 px dall'ultimo punto messo dalle mani): pausa 2 s
        if self.fase == "libero" and not self._giu and self._ultimo_xy_inviato is not None:
            cr = self.driver.cursore()
            if math.hypot(cr[0] - self._ultimo_xy_inviato[0], cr[1] - self._ultimo_xy_inviato[1]) > 90:
                self._pausa_fino = t + 2.0
                self._ultimo_xy_inviato = None
                self._segna_hud("PAUSA (mouse fisico)", 1.5)
        if t < self._pausa_fino:
            return self.stato()

        if self.fase == "due":
            self._passo_due(m0, altra, t)
        elif self._giu:
            self._passo_giu(m0, altra, t)
        elif self._pugno and self._pugno["preso"]:
            self._passo_pugno(m0, t)
        elif self.fase == "aspetta":
            self._passo_puntatore(m0, t)
            if not m0.get("pizzico") and not (altra and altra.get("pizzico")):
                self.fase = "libero"
        else:
            self._passo_libero(m0, altra, t)
        d = m0.get("dist_pizzico")
        chiuso = (self.soglie_pizzico or (0.28, 0.46))[0]
        self._chiusura = 1.0 if self._giu else 0.0 if d is None else max(0.0, min(1.0, 1 - (float(d) - chiuso) / 0.5))
        self._aggiorna_puntatori(altra)
        return self.stato()

    def _tieni_vivi(self) -> None:
        if self.fase == "due" and self._due and self._due.get("tocco"):
            a, b = self._due["pos"]
            self._contatti([(0, a[0], a[1], "muovi"), (1, b[0], b[1], "muovi")])
        elif self._giu and self._drag_tipo == "tocco":
            self._contatti([(0, self._c[0], self._c[1], "muovi")])

    def _aggiorna_puntatori(self, altra) -> None:
        sw, sh = self.driver.schermo()
        if self.fase == "due" and self._due:
            pts = [(self._due["pos"][0], True), (self._due["pos"][1], True)]
        elif self._giu or (self._pugno and self._pugno["preso"]):
            pts = [(self._c, True)]                     # anche col pugno: l'anello va con la finestra
        elif self._sx is not None:
            pts = [((self._sx, self._sy), False)]
        else:
            pts = []
        if altra is not None and self.fase != "due":
            pts.append((self._schermo_f(*(altra.get("cursore") or [0.5, 0.5]), segui=False), False))
        self.puntatori = [{"x": round(min(max(p[0] / max(1, sw - 1), 0.0), 1.0), 4),
                           "y": round(min(max(p[1] / max(1, sh - 1), 0.0), 1.0), 4), "contatto": c}
                          for p, c in pts]
        slot = (self._prim, (altra or {}).get("slot", 1 if self._prim == 0 else 0))
        for p, s in zip(self.puntatori, slot):          # di quale mano è: la pagina la disegna lì
            p["slot"] = s
        if self.puntatori:              # quanto manca al pizzico e al clic tenuto: lo disegna l'anello
            self.puntatori[0].update(chiusura=round(self._chiusura, 2), tenuta=round(self._tenuta, 2))

    def _zona_dal_palmo(self, m0) -> None:
        """La zona è larga k_palmi palmi, centrata dov'è adesso: con la mano vicina alla camera la zona cresce e la
        precisione resta la stessa (prima una zona fissa da 0,16 con la mano vicina = 1,3 palmi per tutto lo schermo,
        e il tremolio della mano diventava decine di pixel)."""
        p = m0.get("palmo_scala")
        if not p:
            return
        p = float(p)
        self._palmo = p if self._palmo is None else self._palmo + 0.1 * (p - self._palmo)
        _, _, sw, sh = self._area()
        # il palmo si misura per lo più in verticale (polso -> nocca del medio): in larghezza vale 9/16
        w = min(0.95, max(0.10, self.k_palmi * self._palmo / self.ASPETTO_CAMERA))
        h = min(0.95, max(0.10, w * (sh / sw) * self.ASPETTO_CAMERA))
        x0, x1, y0, y1 = self.zona
        # si allarga e si stringe attorno alla mano: il punto indicato resta fermo. Attorno al centro della zona, vicino
        # ai bordi ogni piccola variazione della misura del palmo spostava il puntatore di 10-20 pixel (2026-12-25)
        nx, ny = (float(v) for v in (m0.get("cursore") or [0.5, 0.5]))
        fx = min(1.0, max(0.0, (nx - x0) / max(0.02, x1 - x0)))
        fy = min(1.0, max(0.0, (ny - y0) / max(0.02, y1 - y0)))
        px, py = min(max(nx, x0), x1), min(max(ny, y0), y1)
        self.zona = (px - fx * w, px + (1 - fx) * w, py - fy * h, py + (1 - fy) * h)

    LENTO, VELOCE = 0.35, 1.6           # palmi al secondo: sotto il primo precisione piena, sopra il secondo uno a uno

    def _precisa(self, m0, t) -> None:
        """Rallentando, la zona segue in parte la mano: il puntatore fa meno strada (gain < 1). Correndo la zona torna
        verso casa, un terzo del movimento per volta, così la differenza si recupera senza vederla."""
        nx, ny = (float(v) for v in (m0.get("cursore") or [0.5, 0.5]))
        prec, self._cam_prec = self._cam_prec, (nx, ny, t)
        if prec is None or not self.precisione or t <= prec[2] or t - prec[2] > 0.3:
            self._vel_palmi = 0.0 if prec is None else self._vel_palmi
            return
        dx, dy, dt = nx - prec[0], ny - prec[1], t - prec[2]
        vel = math.hypot(dx * self.ASPETTO_CAMERA, dy) / max(0.02, self._palmo or 0.1) / dt
        self._vel_palmi += min(1.0, dt / 0.06) * (vel - self._vel_palmi)
        k = min(1.0, max(0.0, (max(vel, self._vel_palmi) - self.LENTO) / (self.VELOCE - self.LENTO)))
        x0, x1, y0, y1 = self.zona
        if k < 1.0:
            q = self.precisione * (1 - k)
            sx, sy = q * dx, q * dy
        else:
            ex, ey = self._casa[0] - (x0 + x1) / 2, self._casa[1] - (y0 + y1) / 2
            sx = max(-abs(dx) / 3, min(abs(dx) / 3, ex))
            sy = max(-abs(dy) / 3, min(abs(dy) / 3, ey))
        self.zona = (x0 + sx, x1 + sx, y0 + sy, y1 + sy)

    def _passo_puntatore(self, m0, t) -> tuple[int, int]:
        """Il puntatore segue la mano e il mouse vero lo segue. Il tremolio l'ha già tolto il tracker (One Euro): qui solo
        un guinzaglio di pochi pixel, che a mano ferma tiene il puntatore immobile."""
        self._zona_dal_palmo(m0)
        self._precisa(m0, t)
        tx, ty = self._mappa(*(m0.get("cursore") or [0.5, 0.5]))
        if self._sx is None or self._sy is None:
            self._sx, self._sy = float(tx), float(ty)
        else:
            d = math.hypot(tx - self._sx, ty - self._sy)
            if d > self.deadzone_px:
                f = (d - self.deadzone_px) / d
                self._sx += f * (tx - self._sx)
                self._sy += f * (ty - self._sy)
        self._storia = [s for s in self._storia if t - s[0] <= 0.5] + [(t, self._sx, self._sy)]
        ix, iy = int(round(self._sx)), int(round(self._sy))
        if self._ultimo_xy_inviato != (ix, iy):
            self.driver.sposta(ix, iy)
            self._ultimo_xy_inviato = (ix, iy)
        if self.assistito and self.bersagli is not None:
            tr, xr, yr = self._ultima_richiesta_b
            if t - tr >= 0.12 or math.hypot(ix - xr, iy - yr) > 12:
                self.bersagli.richiedi(ix, iy)
                self._ultima_richiesta_b = (t, ix, iy)
            self.bersaglio = self.bersagli.ultimo(ix, iy)
        else:
            self.bersaglio = None
        return ix, iy

    # ── pugno: prende e sposta le finestre ───────────────────────────────────
    PUGNO_S = 0.35              # pugno fermo così a lungo = finestra presa

    def _inizio_pugno(self, m0, t) -> bool:
        """Conta il pugno fermo; True quando la finestra è presa (o il pugno sta contando: il puntatore resta fermo)."""
        cur = m0.get("cursore") or [0.5, 0.5]
        if (m0.get("gesto") != "pugno" or not self.pugno_finestre or self.menu is not None
                or getattr(self.driver, "virtuale", False) or getattr(self.driver, "presa", None) is None):
            self._pugno = None
            return False
        if self._pugno is None:
            # chiudendo la mano le nocche scendono: conta dove si puntava un attimo prima
            punto = self._punto_prima(t - 0.2) if self._storia else self._schermo_f(*cur, segui=False)
            self._pugno = {"da": t, "cam": (float(cur[0]), float(cur[1])), "punto": punto, "preso": False,
                           "provato": False, "aperta": 0}
        p = self._pugno
        fermo = math.hypot((float(cur[0]) - p["cam"][0]) * self.ASPETTO_CAMERA, float(cur[1]) - p["cam"][1]) \
            / max(0.02, self._palmo or 0.1)
        if p["provato"] or fermo > 0.6:
            return False
        if t - p["da"] >= self.PUGNO_S:
            p["provato"] = True
            if not self.driver.presa.prendi(*p["punto"]):
                return False
            p.update(preso=True, raw=self._schermo_f(*cur, segui=False), mossa=False)
            self._c = p["punto"]
            self._segna_hud("FINESTRA PRESA", 0.9)
        return True

    def _passo_pugno(self, m0, t) -> None:
        p = self._pugno
        cur = m0.get("cursore") or [0.5, 0.5]
        if m0.get("gesto") in ("pugno", "pinch", "neutro", "pollice_su", "pollice_giu"):
            p["aperta"] = 0
            self._precisa(m0, t)
            rx, ry = self._schermo_f(*cur, segui=False)
            x, y = p["punto"][0] + rx - p["raw"][0], p["punto"][1] + ry - p["raw"][1]
            if not p["mossa"] and math.hypot(x - p["punto"][0], y - p["punto"][1]) < 40:
                return
            p["mossa"] = True
            # la finestra resta attaccata a un punto dentro lo schermo: oltre il bordo si sposta l'appiglio, così tornando
            # indietro risponde subito. Senza, a braccio largo finiva a 2600 px su uno schermo da 1280 (2026-12-25)
            xd, yd = self._dentro(x, y, 0)
            p["raw"] = (p["raw"][0] + x - xd, p["raw"][1] + y - yd)
            x, y = xd, yd
            self._c = (x, y)
            self.driver.presa.muovi(x, y)
            self._segna_hud("SPOSTA FINESTRA", 0.4)
            sw, sh = self.driver.schermo()
            from jarvis.holodesk_presa import rettangolo_aggancio, zona_aggancio
            q = rettangolo_aggancio(zona_aggancio(*self._dentro(x, y, 0), sw, sh), (0, 0, sw, sh))
            self.aggancio = (q[0] / sw, q[1] / sh, (q[0] + q[2]) / sw, (q[1] + q[3]) / sh) if q else None
            p.setdefault("scia", []).append((t, x, y))
            del p["scia"][:-30]
            return
        p["aperta"] += 1
        if p["aperta"] == 1:
            p["t_aperta"] = t
        if p["aperta"] >= 3:
            # aprendo la mano il punto salta (110 px su 1280 nell'ultimo fotogramma da pugno, 2026-12-25): la finestra si
            # muoveva mentre la lasciavi e perdeva l'aggancio. Vale dov'era un attimo prima, come per il pizzico
            prima = [v for v in p.get("scia") or [] if v[0] <= p["t_aperta"] - self.RIAVVOLGI_S]
            if prima and prima[-1][1:] != tuple(self._c):
                self._c = prima[-1][1:]
                self.driver.presa.muovi(*self._c)
            dove = self._lascia_finestra()
            self._segna_hud({"sinistra": "META SINISTRA", "destra": "META DESTRA", "tutto": "SCHERMO INTERO"}.get(
                dove, "FINESTRA LASCIATA"), 0.9)
            self._sx, self._sy = (float(v) for v in self._dentro(*self._c, 0))
            self._cam_prec = None

    def _lascia_finestra(self, aggancia: bool = True) -> str:
        p, self._pugno, self.aggancio = self._pugno, None, None
        if not p or not p["preso"]:
            return ""
        sw, sh = self.driver.schermo()
        x, y = self._dentro(*self._c, 0)
        return self.driver.presa.lascia(x, y, sw, sh, aggancia and p["mossa"])

    # ── clic a sosta ─────────────────────────────────────────────────────────
    def _clic_a_sosta(self, x: int, y: int, t) -> None:
        self._tenuta = 0.0
        if not self.sosta_s or self.menu is not None:
            self._sosta_xy = None
            return
        if self._sosta_xy is None or math.hypot(x - self._sosta_xy[0], y - self._sosta_xy[1]) > 24:
            self._sosta_xy, self._sosta_t = (x, y), t
            return
        if self._sosta_t is None:               # già cliccato qui: bisogna spostarsi prima di un altro clic
            return
        self._tenuta = min(1.0, max(0.0, (t - self._sosta_t - 0.25) / max(0.1, self.sosta_s - 0.25)))
        if t - self._sosta_t >= self.sosta_s:
            px, py = float(self._sosta_xy[0]), float(self._sosta_xy[1])
            if self.assistito and self.bersaglio:
                from jarvis.holodesk_bersagli import punto_di_tocco
                px, py = punto_di_tocco(x, y, self.bersaglio, self.RAGGIO_MIRA)
            self.driver.clic(*self._dentro(px, py))
            self._ultimo_xy_inviato = None
            self._sosta_t, self._tenuta = None, 0.0
            self._segna_hud("CLIC", 0.5)

    def _punto_prima(self, t_rif: float) -> tuple[float, float]:
        """Il puntatore com'era a t_rif (il campione più vicino non dopo), o il più vecchio che c'è."""
        prima = [s for s in self._storia if s[0] <= t_rif]
        s = prima[-1] if prima else self._storia[0]
        return s[1], s[2]

    def _velocita(self, t: float) -> float:
        """Schermi al secondo negli ultimi 150 ms."""
        recenti = [s for s in self._storia if t - s[0] <= 0.15]
        if len(recenti) < 2:
            return 0.0
        sw, _ = self.driver.schermo()
        (ta, xa, ya), (tb, xb, yb) = recenti[0], recenti[-1]
        return math.hypot(xb - xa, yb - ya) / max(1, sw) / max(0.05, tb - ta)

    def _passo_libero(self, m0, altra, t) -> None:
        gesto = str(m0.get("gesto") or "")
        cur = m0.get("cursore") or [0.5, 0.5]

        from jarvis.holodesk_menu import e_v, DURATA_MAX_S, voce_puntata
        if e_v(m0):
            self._passo_v(m0, t)
            return
        self._v_da = None
        self._scroll_y_prec = None
        self._menu_bloccato = False

        if self._inizio_pugno(m0, t):
            self._onset_t = None
            return
        ix, iy = self._passo_puntatore(m0, t)
        if m0.get("pizzico") or m0.get("pinch_medio"):
            self._sosta_xy, self._tenuta = None, 0.0
        else:
            self._clic_a_sosta(ix, iy, t)
        if self.menu is not None:
            if t - self.menu["t"] > DURATA_MAX_S:
                self.menu = None
                self._segna_hud("MENU CHIUSO", 0.5)
            else:
                self.menu["sel"] = voce_puntata(self._sx or 0, self._sy or 0, self.menu["pts"])

        if m0.get("pinch_medio") and not m0.get("pizzico") and self.menu is None:
            if self._destro_da == 0.0:
                self._destro_da = t
            elif not self._destro_inviato and (t - self._destro_da) >= 0.16:
                self.driver.clic_destro()
                self._destro_inviato = True
                self._segna_hud("CLIC DESTRO", 0.7)
            return
        self._destro_da = 0.0
        self._destro_inviato = False

        if not m0.get("pizzico"):
            self._onset_t, self._onset_n = None, 0
            return
        if self._onset_t is None:
            self._onset_t, self._onset_n = t, 0
        self._onset_n += 1
        if self._onset_n < self.FRAME_CONFERMA:
            return
        onset, self._onset_t = self._onset_t, None
        if self._velocita(t) > self.VELOCITA_MAX:
            self.fase = "aspetta"           # mano in corsa: non è un pizzico voluto, si aspetta che riapra
            return
        px, py = self._punto_prima(onset - self.RIAVVOLGI_S)
        bers = self.bersagli.ultimo(px, py) if (self.assistito and self.bersagli is not None) else None
        if bers and self.menu is None:
            from jarvis.holodesk_bersagli import punto_di_tocco
            px, py = punto_di_tocco(px, py, bers, self.RAGGIO_MIRA)

        if altra is not None and altra.get("pizzico") and self.menu is None:
            self._entra_due(m0, altra, (px, py), gia_giu=False)
            return

        # presa: il punto è deciso, ma non parte niente finché non si capisce se è clic, trascina o tasto destro
        self._c0 = self._c = (px, py)
        self._raw0 = self._schermo_f(*cur, segui=False)
        self._cam0 = (float(cur[0]), float(cur[1]))
        self._palmo0 = float(m0.get("palmo_scala") or self._palmo or 0.1)
        self._t_giu = t
        self._drag_tipo = ""
        self._libero = 0
        self._bers_giu = bers
        self._sosta, self._sosta_max = (*self._cam0, t), 0.0
        if (bers is None and self.bersagli is not None and not getattr(self.driver, "virtuale", False)
                and self._classe_sotto() in EXPLORER):
            self.bersagli.richiedi(px, py)      # con Maverick spento nessuno l'ha letto: serve per scorrere o spostare
        self._giu = True
        self._segna_hud("PRESA", 0.4)

    def _classe_sotto(self) -> str:
        try:
            return self.driver.classe_finestra(*self._dentro(*self._c0)) or ""
        except Exception:
            return ""

    def _scorribile(self) -> tuple[bool, str]:
        """(sotto c'è una voce che si può sia scorrere sia prendere, classe della finestra)."""
        b = self._bers_giu
        classe = self._classe_sotto()
        if b is None and self.bersagli is not None and classe in EXPLORER:
            b = self._bers_giu = self.bersagli.ultimo(*self._c0, eta_max=2.0, dist_max=2.0)
        b = b or {}
        tipo, zona = b.get("tipo") or "", b.get("zona", "elenco")
        if tipo in self.TRASCINA_COL_MOUSE or zona in ("barra", "titolo") or classe in SCRIVANIA:
            return False, classe
        # in Esplora file fuori dall'elenco (titolo, comandi, percorso) resta il trascinamento di sempre
        return (zona == "elenco" if classe in EXPLORER else tipo in self.VOCI_ELENCO), classe

    def _tipo_trascinamento(self, dx: float = 1.0, dy: float = 0.0, ferma_s: float = 0.0) -> str:
        """Dito vero (scorre pagine e liste), rotella (scorre Esplora file, dove il dito vero non serve) o mouse (sposta
        file, cartelle, schede, finestre) secondo cosa c'è sotto e come parte la mano: è qui che la mira assistita
        «traduce» il gesto. dx, dy = spostamento della mano; ferma_s = quanto è rimasta ferma prima di muoversi."""
        dito = bool(getattr(self.driver, "tocco_pronto", False))
        voce, classe = self._scorribile()
        if voce:
            if ferma_s >= self.PRENDI_VOCE_S or abs(dy) < 1.2 * abs(dx):
                return "mouse"
            return "rotella" if classe in EXPLORER or not dito else "tocco"
        b = self._bers_giu or {}
        if classe in EXPLORER or b.get("tipo") in self.TRASCINA_COL_MOUSE or b.get("zona") in ("barra", "titolo"):
            return "mouse"
        return "tocco" if dito else "mouse"

    def _passo_giu(self, m0, altra, t) -> None:
        if self.menu is not None:
            # menu aperto: il pizzico sceglie la voce puntata (o chiude il menu) quando si riapre
            if m0.get("pizzico"):
                self._libero = 0
                return
            self._libero += 1
            if self._libero >= self.LIBERO_FRAME:
                self._giu = False
                self._scegli_menu(self._c0)
                self.fase = "libero"
            return
        if altra is not None and altra.get("pizzico") and m0.get("pizzico"):
            self._entra_due(m0, altra, self._c, gia_giu=True)
            return
        aperta = str(m0.get("gesto") or "") == "mano_aperta"
        if m0.get("pizzico") and not aperta:
            self._libero = 0
            cur = m0.get("cursore") or [0.5, 0.5]
            # in altezze dell'inquadratura, come il palmo: di lato il fotogramma è 16:9
            dx, dy = (float(cur[0]) - self._cam0[0]) * self.ASPETTO_CAMERA, float(cur[1]) - self._cam0[1]
            palmi = math.hypot(dx, dy) / max(0.02, self._palmo0)
            # la sosta si misura da dove la mano si è fermata, non dal pizzico: chiudendo le dita la mano si sposta sempre
            sx, sy, da = self._sosta
            if (math.hypot((float(cur[0]) - sx) * self.ASPETTO_CAMERA, float(cur[1]) - sy)
                    > self.MOSSO_PALMI * max(0.02, self._palmo0)):
                self._sosta = (float(cur[0]), float(cur[1]), t)
            else:
                self._sosta_max = max(self._sosta_max, t - da)
            attesa = self.PRENDI_PAGINA_S if getattr(self.driver, "virtuale", False) else self.TIENI_DESTRO_S
            self._tenuta = 0.0 if self._drag_tipo else min(1.0, max(0.0, (t - self._t_giu - 0.2) / (attesa - 0.2)))
            if not self._drag_tipo:
                if palmi > self.SOGLIA_PALMI:
                    self._drag_tipo = self._tipo_trascinamento(dx, dy, self._sosta_max)
                    self._drag("giu")
                    scorre = self._drag_tipo == "rotella" or (self._drag_tipo == "tocco" and abs(dy) > abs(dx))
                    self._segna_hud("SCORRI" if scorre else "TRASCINA", 0.5)
                elif getattr(self.driver, "virtuale", False) and t - self._t_giu >= self.PRENDI_PAGINA_S:
                    # sulla pagina il tasto destro non serve: la presa tenuta ferma «prende» (come la pressione
                    # lunga di un tablet) e poi la mano porta la cartella dove vuoi (2026-12-20: le prese ferme
                    # diventavano tasti destri e le cartelle non partivano)
                    self._drag_tipo = "tocco"
                    self._drag("giu")
                    self._segna_hud("PRESO", 0.6)
                    return
                elif t - self._t_giu >= self.TIENI_DESTRO_S and t - self._sosta[2] >= self.DESTRO_FERMA_S:
                    x, y = self._dentro(*self._c0)
                    self.driver.sposta(x, y)
                    self.driver.clic_destro()
                    self._ultimo_xy_inviato = (x, y)
                    self._giu = False
                    self.fase = "aspetta"
                    self._segna_hud("CLIC DESTRO", 0.8)
                    return
                else:
                    if self._sosta_max >= self.PRENDI_VOCE_S and self._scorribile()[0]:
                        self._segna_hud("PRESO", 0.3)
                    return              # presa ferma: il punto resta bloccato
            self._precisa(m0, t)
            rx, ry = self._schermo_f(*cur, segui=False)
            nx, ny = self._c0[0] + rx - self._raw0[0], self._c0[1] + ry - self._raw0[1]
            self._c = (nx, ny)          # il filtro è già nel tracker: un secondo qui era solo ritardo
            self._tenuta = 0.0
            self._drag("muovi")
            return
        self._libero += 1
        self._tenuta = 0.0
        if self._libero < self.LIBERO_FRAME and not aperta:
            if self._drag_tipo == "tocco":
                self._drag("muovi")
            return
        if self._drag_tipo:
            self._drag("su")
            self._drag_tipo = ""
            self._giu = False
            self._ultimo_xy_inviato = None
            self._sx, self._sy = self._c
            self._tap_t = 0.0
            self._segna_hud("RILASCIO", 0.5)
            return
        self._giu = False
        b = self._bers_giu or {}
        rect = b.get("rect")
        stesso = (math.hypot(self._c0[0] - self._tap_xy[0], self._c0[1] - self._tap_xy[1]) <= self.DOPPIO_PX
                  or (rect is not None and self._tap_rect == rect))
        if self._tap_t and t - self._tap_t <= self.DOPPIO_S and stesso:
            # doppio clic nello stesso punto del primo clic: Windows vuole i due clic entro 4 px e 0,5 s
            x, y = self._dentro(*self._tap_xy)
            self.driver.doppio_clic(x, y)
            self._tap_t = 0.0
            self._segna_hud("DOPPIO CLIC", 0.8)
        else:
            x, y = self._dentro(*self._c0)
            self.driver.clic(x, y)
            self._tap_t, self._tap_xy, self._tap_rect = t, self._c0, rect
            self._segna_hud("CLIC", 0.5)
        self._ultimo_xy_inviato = (x, y)
        self._sx, self._sy = float(x), float(y)

    def _entra_due(self, m0, altra, punto, gia_giu: bool) -> None:
        a0 = self._schermo_f(*(m0.get("cursore") or [0.4, 0.5]), segui=False)
        b0 = self._schermo_f(*(altra.get("cursore") or [0.6, 0.5]), segui=False)
        vx, vy = b0[0] - a0[0], b0[1] - a0[1]
        d0 = max(1.0, math.hypot(vx, vy))
        half0 = (vx / d0 * self.DISTANZA_DUE_DITA / 2, vy / d0 * self.DISTANZA_DUE_DITA / 2)
        centro0 = (punto[0] + half0[0], punto[1] + half0[1])
        try:
            classe = self.driver.classe_finestra(*self._dentro(*centro0))
        except Exception:
            classe = ""
        # sulla pagina di Holo Desk lo zoom lo fa la pagina con due dita vere (Ctrl+rotella ingrandirebbe tutta la
        # pagina del browser): pannelli, icone e riquadri si ingrandiscono sotto le dita
        in_pagina = not self.attivo and self.pagina
        if self.modalita_zoom == "finestra" and not in_pagina:
            tipo = "finestra"
        elif ((self.modalita_zoom == "dita" or in_pagina) and classe not in EXPLORER
              and getattr(self.driver, "tocco_pronto", False)):
            tipo = "tocco"
        else:
            # Ctrl+rotella: lo zoom che capiscono tutti (browser, Esplora file, Office, foto). Le due dita iniettate
            # dal vivo non zoomavano (Firefox senza touch screen vero non le usa): restano con la modalità «dita»
            tipo = "rotella"
        self._due = {"a0": a0, "b0": b0, "d0": d0, "ang0": math.atan2(vy, vx), "half0": half0, "centro0": centro0,
                     "s_prec": 1.0, "tipo": tipo, "tocco": tipo == "tocco", "libero": 0, "t_fin": 0.0,
                     "pos": ((punto[0], punto[1]), (punto[0] + 2 * half0[0], punto[1] + 2 * half0[1]))}
        a, b = self._due["pos"]
        if gia_giu and self._drag_tipo:
            self._drag("annulla")             # niente clic né rilascio a metà dal trascinamento che c'era
        self._drag_tipo = ""
        if tipo == "tocco":
            self._contatti([(0, a[0], a[1], "giu"), (1, b[0], b[1], "giu")])
        else:
            self.driver.sposta(*self._dentro(*punto))
        self._giu = False
        self.fase = "due"
        self._segna_hud({"tocco": "DUE DITA", "rotella": "ZOOM", "finestra": "FINESTRA"}[tipo], 0.6)

    def _passo_due(self, m0, altra, t) -> None:
        due = self._due
        if not due:
            self.fase = "aspetta"
            return
        if altra is None or not m0.get("pizzico") or not altra.get("pizzico"):
            due["libero"] += 1
            if due["libero"] < self.LIBERO_FRAME and altra is not None:
                self._tieni_vivi()
                return
            self._solleva_tutto()
            self.fase = "aspetta"
            self._segna_hud("RILASCIO", 0.4)
            return
        due["libero"] = 0
        a = self._schermo_f(*(m0.get("cursore") or [0.4, 0.5]), segui=False)
        b = self._schermo_f(*(altra.get("cursore") or [0.6, 0.5]), segui=False)
        vx, vy = b[0] - a[0], b[1] - a[1]
        s = max(0.25, min(4.0, math.hypot(vx, vy) / due["d0"]))
        ang = math.atan2(vy, vx) - due["ang0"]
        mx = (a[0] + b[0]) / 2 - (due["a0"][0] + due["b0"][0]) / 2
        my = (a[1] + b[1]) / 2 - (due["a0"][1] + due["b0"][1]) / 2
        cx, cy = due["centro0"][0] + mx, due["centro0"][1] + my
        hx, hy = due["half0"][0] * s, due["half0"][1] * s
        ca, sa = math.cos(ang), math.sin(ang)
        hx, hy = hx * ca - hy * sa, hx * sa + hy * ca
        due["pos"] = ((cx - hx, cy - hy), (cx + hx, cy + hy))
        sw, sh = self.driver.schermo()
        self.zoom_barra = {"x0": round((cx - hx) / sw, 4), "y0": round((cy - hy) / sh, 4),
                           "x1": round((cx + hx) / sw, 4), "y1": round((cy + hy) / sh, 4),
                           "dist": round(s, 3), "modo": due["tipo"]}
        if due["tipo"] == "tocco":
            (ax, ay), (bx, by) = due["pos"]
            self._contatti([(0, ax, ay, "muovi"), (1, bx, by, "muovi")])
        elif due["tipo"] == "rotella":
            k = self.PASSI_ZOOM / math.log(2) * self.sensibilita
            passi = int((math.log(s) - math.log(due["s_prec"])) * k)
            if passi:
                self.driver.zoom_ctrl(passi)
                due["s_prec"] *= math.exp(passi / k)
                self._segna_hud(f"ZOOM {'+' if passi > 0 else '−'}", 0.5)
        elif abs(s - due["s_prec"]) >= 0.06 and t - due["t_fin"] >= 0.09:
            self.driver.scala_finestra_attiva(max(0.84, min(1.18, s / due["s_prec"])))
            self._segna_hud("FINESTRA +" if s > due["s_prec"] else "FINESTRA −", 0.5)
            due["s_prec"], due["t_fin"] = s, t
