"""Orchestratore unificato modulare: Maverick + Turbo + Holo Desk + Face Lock (opzionale).

Visione richiesta dall'utente (2026-12-19):
- **Maverick e Holo Desk sono un unico sistema modulabile**:
  - `maverick`: controllo schermo GUI, HUD sfera/pillola, finestre per nome, undo, esito verificato.
  - `turbo`: corsia rapida diretta senza modello voce per azioni immediate.
  - `holodesk`: postazione AR sul **monitor principale** con **webcam PC**, 2 mani ONNX (Apache-2.0),
    pannelli interattivi (Stato Maverick, Meteo MET Norway, Telemetria, Promemoria, Note, 3D Three.js),
    con **tutte le capacità di Maverick integrate**.
  - `facelock`: opzionale, spento di default (richiede PIN PBKDF2 prima dell'attivazione).
- **Regola di sicurezza sulle conferme gestuali**: pollice su/giù funzionano **SOLO sui comandi reversibili**
  (`reversibile=True`) e solo se iniziati dopo la comparsa della richiesta (`conferma_da`).
- **Contesto attivo**: mentre Holo Desk è aperto si registra in `contesto_attivo` come `ospite_pannello`
  così i comandi vocali ("apri il meteo", "ingrandiscilo") agiscono dentro Holo Desk.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import contesto_attivo, esito
from .annulla import AZIONI_GLOBALI
from .conferma import GestoreConferme
from .facelock import FaceLock
from .holodesk_mouse import MouseManiVR
from .meteo import Meteo

OVERLAY_HOST = "127.0.0.1"
OVERLAY_PORT = 47825
OVERLAY_SCRIPT = Path(__file__).resolve().parent.parent / "holodesk_overlay.py"

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

PANNELLI_PREDEFINITI = {
    "maverick": {
        "id": "maverick", "titolo": "Maverick Live", "aperto": True,
        "x": 0.03, "y": 0.14, "w": 0.25, "h": 0.28,
    },
    "telemetria": {
        "id": "telemetria", "titolo": "Telemetria PC", "aperto": True,
        "x": 0.72, "y": 0.14, "w": 0.25, "h": 0.28,
    },
    "meteo": {
        "id": "meteo", "titolo": "Meteo", "aperto": True,
        "x": 0.03, "y": 0.48, "w": 0.23, "h": 0.27,
    },
    "promemoria": {
        "id": "promemoria", "titolo": "Promemoria", "aperto": False,
        "x": 0.72, "y": 0.48, "w": 0.25, "h": 0.28,
    },
    "note": {
        "id": "note", "titolo": "Note rapide", "aperto": False,
        "x": 0.36, "y": 0.56, "w": 0.28, "h": 0.25,
    },
    "holo3d": {
        "id": "holo3d", "titolo": "Nucleo 3D", "aperto": True,
        "x": 0.34, "y": 0.16, "w": 0.32, "h": 0.38,
    },
    "file": {
        "id": "file", "titolo": "File e Cartelle PC", "aperto": True,
        "x": 0.30, "y": 0.56, "w": 0.40, "h": 0.30,
    },
}

SINONIMI_PANNELLI = {
    "maverick": "maverick", "stato": "maverick", "jarvis": "maverick", "pilota": "maverick",
    "telemetria": "telemetria", "pc": "telemetria", "fps": "telemetria", "sistema": "telemetria",
    "meteo": "meteo", "tempo": "meteo", "weather": "meteo",
    "promemoria": "promemoria", "timer": "promemoria", "reminder": "promemoria",
    "note": "note", "appunti": "note", "lavagna": "note",
    "3d": "holo3d", "holo3d": "holo3d", "nucleo": "holo3d", "modello": "holo3d",
    "file": "file", "cartelle": "file", "esplora": "file", "desktop": "file", "download": "file",
}


def radici_utente() -> dict[str, Path]:
    """Cartelle sicure dell'utente navigabili/spostabili da Holo Desk."""
    home = Path.home().resolve()
    cand = {
        "desktop": home / "Desktop",
        "download": home / "Downloads",
        "documenti": home / "Documents",
        "immagini": home / "Pictures",
        "home": home,
    }
    return {k: v.resolve() for k, v in cand.items() if v.exists()}


def _percorso_sicuro(percorso: str | Path) -> Path | None:
    try:
        p = Path(percorso).resolve()
    except Exception:
        return None
    home = Path.home().resolve()
    try:
        p.relative_to(home)
        return p
    except ValueError:
        return None

CATALOGO_MODULI = [
    {
        "id": "maverick",
        "nome": "Maverick (Pilota schermo)",
        "categoria": "controllo",
        "descrizione": "Guida mouse, tastiera e finestre per nome con verifica esito, Lavagna HUD e annulla.",
        "chiave_config": "pilota_attivo",
        "tutorial": "holodesk.html?tutorial=1&modulo=maverick",
    },
    {
        "id": "turbo",
        "nome": "Turbo",
        "categoria": "controllo",
        "descrizione": "Instradamento rapido diretto al pilota per comandi brevi senza latenza vocale.",
        "chiave_config": "turbo",
        "tutorial": "holodesk.html?tutorial=1&modulo=turbo",
    },
    {
        "id": "holodesk",
        "nome": "Holo Desk (Webcam AR)",
        "categoria": "spaziale",
        "descrizione": "Postazione interattiva sul monitor principale con 2 mani ONNX, pannelli e Maverick integrato.",
        "chiave_config": "holodesk_attivo",
        "tutorial": "holodesk.html?tutorial=1&modulo=holodesk",
    },
    {
        "id": "mouse_mani",
        "nome": "Mouse VR Mani (Air Mouse)",
        "categoria": "spaziale",
        "descrizione": "Muovi il mouse reale, clic, doppio clic, drag&drop file/cartelle, tasto destro, scroll e pinch-zoom a 2 mani.",
        "chiave_config": "mouse_mani",
        "tutorial": "holodesk.html?tutorial=1&modulo=mouse_mani",
    },
    {
        "id": "touch_os",
        "nome": "Touch OS (tutto Windows)",
        "categoria": "spaziale",
        "descrizione": "Overlay trasparente click-through su tutto lo schermo: usa qualsiasi app o cartella di Windows come un monitor touch con la webcam (Esc×2 esce).",
        "chiave_config": "touch_os",
        "tutorial": "holodesk.html?tutorial=1&modulo=touch_os",
    },
    {
        "id": "facelock",
        "nome": "Face Lock (Opzionale)",
        "categoria": "sicurezza",
        "descrizione": "Blocco input locale opzionale con YuNet+SFace e PIN PBKDF2 di riserva (spento di default).",
        "chiave_config": "facelock_attivo",
        "tutorial": "moduli.html#tutorial-facelock",
    },
    {
        "id": "finestre",
        "nome": "Finestre per nome",
        "categoria": "controllo",
        "descrizione": "Riduci, massimizza, affianca, sposta monitor e chiudi per nome app senza toccare Jarvis.",
        "chiave_config": "finestre_attive",
        "tutorial": "moduli.html#tutorial-finestre",
    },
    {
        "id": "meteo",
        "nome": "Meteo MET Norway",
        "categoria": "dati",
        "descrizione": "Previsioni reali con cache (CC BY 4.0) e zero chiavi API per briefing e Holo Desk.",
        "chiave_config": "meteo_attivo",
        "tutorial": "moduli.html#tutorial-meteo",
    },
    {
        "id": "compiti",
        "nome": "Compiti & Ricerca profonda",
        "categoria": "automazione",
        "descrizione": "Lavori in background con checkpoint su disco e verifica letterale delle citazioni.",
        "chiave_config": "compiti_attivi",
        "tutorial": "moduli.html#tutorial-compiti",
    },
    {
        "id": "ore_silenzio",
        "nome": "Ore di silenzio",
        "categoria": "ergonomia",
        "descrizione": "Silenzia gli avvisi spontanei nelle ore scelte lasciando attivi i promemoria ad ora esatta.",
        "chiave_config": "ore_silenzio",
        "tutorial": "moduli.html#tutorial-silenzio",
    },
]


class GestoreHoloDesk:
    """Gestisce lo stato unificato Maverick + Turbo + Holo Desk + Face Lock e il loop webcam."""

    def __init__(self, cartella_dati: Path, callback_modulo=None, callback_comando=None,
                 usa_webcam_reale: bool = True, orologio=time.monotonic):
        self.cartella_dati = Path(cartella_dati)
        self.cartella_dati.mkdir(parents=True, exist_ok=True)
        self._cb_modulo = callback_modulo
        self._cb_comando = callback_comando
        self._usa_webcam_reale = bool(usa_webcam_reale)
        self._orologio = orologio

        self.conferme = GestoreConferme(orologio=orologio)
        self.meteo = Meteo(self.cartella_dati)
        self.facelock = FaceLock(self.cartella_dati)
        self.mouse_vr = MouseManiVR(orologio=orologio)
        try:        # mira assistita con Maverick acceso: cosa c'è sotto il puntatore (UI Automation, thread a parte)
            from jarvis.holodesk_bersagli import LettoreBersagli
            self.mouse_vr.bersagli = LettoreBersagli()
        except Exception:
            self.mouse_vr.bersagli = None
        # Maverick sta usando mouse e tastiera (lo aggiorna il pannello leggendo /jarvis/stato): le mani si fermano
        self.pilota_occupato = False

        self._blocco = threading.RLock()
        self.maverick_attivo = True
        self.turbo = False
        self.holodesk_attivo = False
        self.modalita_3d = True
        self.webcam_nome = ""
        self.citta_meteo = "Roma"
        self.pannelli = copy.deepcopy(PANNELLI_PREDEFINITI)
        self.note_testo = ""
        self.pannello_in_mano = ""
        self.ultimo_gesto = ""
        self.ultimo_gesto_da = 0.0
        self.ultime_mani: list[dict] = []
        self.tracker_ms = 0.0
        self.demo_attiva = False
        self.ultimo_snapshot_jpeg: bytes = b""
        self.ultimo_frame_jpeg: bytes = b""
        self.ultimo_frame_ts = 0.0
        self.fps_webcam = 0.0
        self.webcam_attiva_nome = ""
        self.webcam_errore = ""
        self.webcam_occupata_da = ""
        self.rotazione_3d = {"rx": 0.25, "ry": 0.0, "scala": 1.0}
        self.touch_os_attivo = False
        self._overlay_proc = None
        self._udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._webcam = None
        self._tracker = None
        # calibrazione della zona della mano (pulsante «Calibra»): salvata in jarvis-dati/holodesk-zona.json
        self.file_zona = self.cartella_dati / "holodesk-zona.json"
        self.calibrazione: dict | None = None
        try:
            z = json.loads(self.file_zona.read_text(encoding="utf-8"))
            if z.get("k_palmi"):        # le calibrazioni di prima (zona fissa) non valgono più: la zona segue il palmo
                self.mouse_vr.k_palmi = max(2.0, min(9.0, float(z["k_palmi"])))
        except (OSError, ValueError, KeyError, TypeError):
            pass

    # ── Integrazione contesto_attivo ─────────────────────────────────────────
    def _riga_contesto(self) -> str:
        with self._blocco:
            if not self.holodesk_attivo:
                return ""
            aperti = [p["titolo"] for p in self.pannelli.values() if p.get("aperto")]
            mano = f"; in mano: {self.pannello_in_mano}" if self.pannello_in_mano else ""
            mav = "acceso" if self.maverick_attivo else "spento"
            trb = "acceso" if self.turbo else "spento"
            b = self.mouse_vr.bersaglio
            indica = ""
            if b and b.get("nome") and self.mouse_vr.puntatori:
                # Maverick sa cosa sta indicando l'utente con la mano («aprilo», «chiudi questo»)
                indica = f"; con la mano l'utente sta indicando: «{b['nome']}» ({b.get('tipo', '')})"
            return (
                f"Holo Desk attivo sul monitor principale (Maverick {mav}, Turbo {trb}; mani: "
                f"{self.mouse_vr.modo()}); pannelli aperti: {', '.join(aperti) or 'nessuno'}{mano}{indica}."
            )

    def _ospita_pannello(self, tipo: str, **opzioni) -> bool:
        with self._blocco:
            if not self.holodesk_attivo:
                return False
        chiave = SINONIMI_PANNELLI.get(str(tipo or "").strip().lower())
        if not chiave:
            return False
        aperto = bool(opzioni.get("aperto", True))
        self.imposta_pannello(chiave, aperto=aperto)
        return True

    def _registra_contesto(self) -> None:
        contesto_attivo.registra("holodesk", self._riga_contesto)
        contesto_attivo.ospita("holodesk", "Holo Desk", self._ospita_pannello)

    def _deregistra_contesto(self) -> None:
        contesto_attivo.togli("holodesk")
        contesto_attivo.lascia("holodesk")

    # ── Stato & Moduli ───────────────────────────────────────────────────────
    def stato(self) -> dict:
        with self._blocco:
            return {
                "maverick_attivo": self.maverick_attivo,
                "turbo": self.turbo,
                "holodesk_attivo": self.holodesk_attivo,
                "modalita_3d": self.modalita_3d,
                "facelock": self.facelock.stato(),
                "monitor": "principale",
                "webcam": {
                    "nome_scelto": self.webcam_nome,
                    "attiva": self.webcam_attiva_nome,
                    "fps": self.fps_webcam,
                    "errore": self.webcam_errore,
                    "occupata_da": self.webcam_occupata_da,
                    "demo": self.demo_attiva,
                },
                "tracker_ms": self.tracker_ms,
                "mani": copy.deepcopy(self.ultime_mani),
                "ultimo_gesto": self.ultimo_gesto,
                "pannello_in_mano": self.pannello_in_mano,
                "pannelli": copy.deepcopy(self.pannelli),
                "note_testo": self.note_testo,
                "citta_meteo": self.citta_meteo,
                "rotazione_3d": dict(self.rotazione_3d),
                "mouse_vr": self.mouse_vr.stato(),
                "touch_os_attivo": self.touch_os_attivo,
                "calibrazione": {
                    "in_corso": self.calibrazione is not None,
                    "secondi_rimasti": round(max(0.0, self.calibrazione["fino"] - self._orologio()), 1)
                    if self.calibrazione else 0.0,
                    "ultima": getattr(self, "ultima_calibrazione", None),
                },
                "conferma": self.conferme.pendente(),
                "annulla_prossima": AZIONI_GLOBALI.prossima(),
                "moduli": CATALOGO_MODULI,
            }

    def imposta_modulo(self, modulo: str, attivo: bool) -> dict:
        m = str(modulo or "").strip().lower()
        val = bool(attivo)
        if m == "maverick":
            with self._blocco:
                self.maverick_attivo = val
                if not val:
                    self.turbo = False
            if self._cb_modulo:
                self._cb_modulo("pilota_attivo", val)
            return {"ok": True, "modulo": m, "attivo": val}
        if m == "turbo":
            with self._blocco:
                if val and not self.maverick_attivo:
                    self.maverick_attivo = True
                self.turbo = val
            if self._cb_modulo:
                self._cb_modulo("turbo", val)
            return {"ok": True, "modulo": m, "attivo": val}
        if m == "holodesk":
            return self.avvia_holodesk() if val else self.ferma_holodesk()
        if m == "modalita_3d":
            with self._blocco:
                self.modalita_3d = val
                self.pannelli["holo3d"]["aperto"] = val
            return {"ok": True, "modulo": m, "attivo": val}
        if m == "facelock":
            return self.facelock.imposta_abilitato(val)
        if m == "mouse_mani":
            self.mouse_vr.imposta_attivo(val)
            return {"ok": True, "modulo": m, "attivo": val}
        if m == "touch_os":
            return self.imposta_touch_os(val)
        return {"ok": False, "errore": f"Modulo sconosciuto: {m}"}

    def imposta_touch_os(self, attivo: bool) -> dict:
        """Modalità schermo intero trasparente: comanda TUTTO Windows come un display touch con la webcam."""
        val = bool(attivo)
        if val:
            self.avvia_holodesk(demo=False)
            self.mouse_vr.imposta_attivo(True)
            with self._blocco:
                self.touch_os_attivo = True
            self._avvia_overlay_proc()
            return {"ok": True, "touch_os_attivo": True, "mouse_mani": True, "holodesk_attivo": True}
        with self._blocco:
            self.touch_os_attivo = False
        self._ferma_overlay_proc()
        self.mouse_vr.imposta_attivo(False)
        return {"ok": True, "touch_os_attivo": False, "mouse_mani": False}

    def _avvia_overlay_proc(self) -> None:
        if sys.platform != "win32" or not OVERLAY_SCRIPT.is_file():
            return
        if self._overlay_proc is not None and self._overlay_proc.poll() is None:
            return
        creation = 0x08000000 if os.name == "nt" else 0
        try:
            # --genitore: l'overlay si chiude da solo se questo processo muore (esce dal job del pannello e
            # altrimenti restava sullo schermo con i cursori fermi, occupando la porta UDP)
            self._overlay_proc = subprocess.Popen(
                [sys.executable, str(OVERLAY_SCRIPT), "0", "--genitore", str(os.getpid())],
                creationflags=creation,
            )
        except Exception:
            self._overlay_proc = None

    def _ferma_overlay_proc(self) -> None:
        try:
            self._udp_sock.sendto(b'{"ferma": true}', (OVERLAY_HOST, OVERLAY_PORT))
        except OSError:
            pass
        p = self._overlay_proc
        self._overlay_proc = None
        if p is not None and p.poll() is None:
            try:
                p.terminate()
                p.wait(timeout=1.5)
            except Exception:
                pass

    def _invia_overlay_udp(self) -> None:
        if not self.touch_os_attivo:
            return
        if self._overlay_proc is not None and self._overlay_proc.poll() is not None:
            # L'utente ha premuto Esc×2 sull'overlay: spegni Touch OS in modo pulito
            self.touch_os_attivo = False
            self.mouse_vr.imposta_attivo(False)
            return
        st_m = self.mouse_vr.stato()
        pacchetto = {
            "mani": [
                {
                    "cursore": m.get("cursore"),
                    "pizzico": bool(m.get("pizzico")),
                    "pinch_medio": bool(m.get("pinch_medio")),
                    "gesto": str(m.get("gesto") or ""),
                }
                for m in self.ultime_mani[:2]
            ],
            "azione": st_m.get("azione", ""),
            "cursore_reale": self.mouse_vr.cursore_normalizzato(),
            "puntatori": st_m.get("puntatori") or [],
            "bersaglio": st_m.get("bersaglio"),
            "menu": st_m.get("menu"),
            "zoom_barra": st_m.get("zoom_barra"),
            "maverick": bool(st_m.get("pausa_pilota")),
            "zona": list(self.mouse_vr.zona),
            "fps": self.fps_webcam,
            "modo": st_m.get("modalita_zoom", "zoom"),
            "pausa": bool(st_m.get("in_pausa_mouse_fisico")),
        }
        try:
            self._udp_sock.sendto(json.dumps(pacchetto, default=float).encode("utf-8"), (OVERLAY_HOST, OVERLAY_PORT))
        except (OSError, TypeError, ValueError):
            pass

    # ── Ciclo vita Holo Desk + Webcam ────────────────────────────────────────
    def avvia_holodesk(self, demo: bool = False) -> dict:
        with self._blocco:
            self.holodesk_attivo = True
            self.demo_attiva = bool(demo)
            self.webcam_errore = ""
            # Attivare Holo Desk porta con sé le capacità di Maverick
            era_spento = not self.maverick_attivo
            self.maverick_attivo = True
        if era_spento and self._cb_modulo:
            self._cb_modulo("pilota_attivo", True)      # anche in Jarvis, non solo nel pulsante di Holo Desk
        self._registra_contesto()
        t = self._thread
        if t is not None and t.is_alive() and self._stop_evt.is_set() and t is not threading.current_thread():
            # spento e riacceso di fila: il giro vecchio sta ancora chiudendo la webcam, va aspettato (prima il
            # giro nuovo non partiva e quello vecchio usciva: Holo Desk «acceso» senza webcam)
            t.join(timeout=4.0)
        if self._usa_webcam_reale and not demo and (self._thread is None or not self._thread.is_alive()):
            self._stop_evt.clear()
            self._thread = threading.Thread(target=self._loop_webcam, daemon=True, name="holodesk-cam")
            self._thread.start()
        return {"ok": True, "holodesk_attivo": True, "maverick_attivo": True, "demo": self.demo_attiva}

    def ferma_holodesk(self) -> dict:
        self._stop_evt.set()
        self.touch_os_attivo = False
        self._ferma_overlay_proc()
        self.mouse_vr.imposta_attivo(False)
        with self._blocco:
            self.holodesk_attivo = False
            self.demo_attiva = False
        self._deregistra_contesto()
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=3.0)
        # la webcam la chiude il suo giro (finally di _loop_webcam): chiuderla da qui mentre quel thread è dentro
        # leggi() vuol dire liberare il contenitore PyAV sotto i piedi del decoder. Solo se il giro non c'è più.
        if self._webcam is not None and (t is None or not t.is_alive()):
            try:
                self._webcam.chiudi()
            except Exception:
                pass
            self._webcam = None
        with self._blocco:
            self.ultime_mani = []
            self.pannello_in_mano = ""
            self.ultimo_frame_jpeg = b""
            self.fps_webcam = 0.0
        return {"ok": True, "holodesk_attivo": False}

    def _loop_webcam(self) -> None:
        try:
            import cv2
            import webcam as wc_mod
            from holodesk_processo import TrackerMani
        except Exception as e:
            with self._blocco:
                self.webcam_errore = f"Moduli video non disponibili: {e}"
            return
        self._webcam = wc_mod.Webcam(nome_preferito=self.webcam_nome, veloce=True, richiesta=(1280, 720, 30))
        self._tracker = TrackerMani()
        if not self._webcam.apri():
            with self._blocco:
                self.webcam_occupata_da = wc_mod.occupata_da()
                self.webcam_errore = (
                    f"Webcam occupata da {self.webcam_occupata_da}"
                    if self.webcam_occupata_da
                    else "Nessuna webcam rilevata sul PC."
                )
            self._webcam = None
            return

        with self._blocco:
            self.webcam_attiva_nome = self._webcam.nome
            self.webcam_errore = ""

        errori = 0
        try:
            while not self._stop_evt.is_set():
                frame = self._webcam.leggi()
                if frame is None:
                    time.sleep(0.05)
                    continue
                # Tracking ONNX su frame ridotto per ~20–30 fps fluidi su CPU. Un fotogramma che va storto non deve
                # fermare il giro: prima un'eccezione qui uccideva il thread col tasto del mouse VR ancora premuto
                # (Touch OS «blocca tutto», 2026-12-19)
                try:
                    small = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_LINEAR)
                    ris = self._tracker.analizza(small, specchia=True, ora=self._orologio())
                    self._applica_mani(ris)
                    errori = 0
                except Exception as e:      # noqa: BLE001
                    errori += 1
                    self.mouse_vr.ferma()
                    with self._blocco:
                        self.ultime_mani = []
                        self.webcam_errore = f"riconoscimento mani: {e!r}"[:200]
                    if errori >= 30:
                        raise
                # Specchia e comprime per anteprima MJPEG locale
                vis = cv2.flip(frame, 1)
                vis = cv2.resize(vis, (960, 540), interpolation=cv2.INTER_LINEAR)
                ok_jpg, buf = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
                if ok_jpg:
                    with self._blocco:
                        self.ultimo_frame_jpeg = buf.tobytes()
                        self.ultimo_frame_ts = time.time()
                        self.fps_webcam = self._webcam.stato()["fps"]
        finally:
            # qualunque fine del giro: tasto del mouse VR rilasciato e Touch OS spento, mai un trascinamento appeso
            self.mouse_vr.imposta_attivo(False)
            if self.touch_os_attivo:
                self.touch_os_attivo = False
                self._ferma_overlay_proc()
            if self._webcam is not None:
                self._webcam.chiudi()
                self._webcam = None

    def _applica_mani(self, ris: dict) -> None:
        mani = ris.get("mani") or []
        swipe = str(ris.get("swipe") or "")
        with self._blocco:
            self.ultime_mani = mani
            self.tracker_ms = float(ris.get("ms") or 0.0)
            if swipe:
                self.ultimo_gesto = swipe
                self.ultimo_gesto_da = self._orologio()
            elif mani:
                g = mani[0].get("gesto") or ""
                if g and g != "neutro":
                    self.ultimo_gesto = g
                    self.ultimo_gesto_da = float(mani[0].get("inizio_gesto") or self._orologio())

        cal = self.calibrazione
        if cal is not None:
            # durante la calibrazione il mouse VR resta fermo: si registra solo fin dove arriva la mano
            if mani:
                cx, cy = mani[0].get("cursore") or [0.5, 0.5]
                cal["punti"].append((float(cx), float(cy), float(mani[0].get("palmo_scala") or 0.0)))
            if self._orologio() >= cal["fino"]:
                self._chiudi_calibrazione()
            self._invia_overlay_udp()
            return
        # Le mani come touch screen: su tutto Windows (Mouse Mani / Touch OS) o solo sulla pagina di Holo Desk quando è
        # in primo piano; mira assistita con Maverick acceso; ferme mentre Maverick usa mouse e tastiera
        self.mouse_vr.pagina = self.holodesk_attivo and not self.demo_attiva
        self.mouse_vr.assistito = self.maverick_attivo
        self.mouse_vr.pausa_pilota = self.pilota_occupato
        self.mouse_vr.aggiorna(mani, ora=self._orologio())
        self._invia_overlay_udp()

        # Conferme gestuali: SOLO se c'è una richiesta REVERSIBILE pendente e il gesto è iniziato DOPO
        pend = self.conferme.pendente()
        if pend and pend.get("reversibile") and mani:
            m0 = mani[0]
            if m0.get("gesto") == "pollice_su" and m0.get("tenuta_ms", 0) >= 650:
                self.conferme.risolvi(True, fonte="gesto", inizio_gesto=m0.get("inizio_gesto"))
            elif m0.get("gesto") == "pollice_giu" and m0.get("tenuta_ms", 0) >= 650:
                self.conferme.risolvi(False, fonte="gesto", inizio_gesto=m0.get("inizio_gesto"))

    # ── Pannelli & Azioni ────────────────────────────────────────────────────
    def imposta_pannello(self, id_pannello: str, aperto: bool | None = None,
                         x: float | None = None, y: float | None = None,
                         w: float | None = None, h: float | None = None) -> dict:
        key = SINONIMI_PANNELLI.get(str(id_pannello or "").lower(), str(id_pannello or "").lower())
        with self._blocco:
            if key not in self.pannelli:
                return {"ok": False, "errore": f"Pannello sconosciuto: {id_pannello}"}
            prima = copy.deepcopy(self.pannelli[key])
            p = self.pannelli[key]
            if aperto is not None:
                p["aperto"] = bool(aperto)
            if x is not None:
                p["x"] = round(max(0.0, min(0.92, float(x))), 4)
            if y is not None:
                p["y"] = round(max(0.0, min(0.90, float(y))), 4)
            if w is not None:
                p["w"] = round(max(0.14, min(0.75, float(w))), 4)
            if h is not None:
                p["h"] = round(max(0.14, min(0.75, float(h))), 4)
            dopo = copy.deepcopy(p)

        def _annulla():
            with self._blocco:
                self.pannelli[key] = prima
            return f"ripristinato pannello {prima['titolo']}"

        if prima != dopo:
            AZIONI_GLOBALI.registra(f"pannello {p['titolo']}", _annulla)
        return {"ok": True, "pannello": dopo}

    def esegui_azione(self, dati: dict) -> dict:
        az = str((dati or {}).get("azione") or "").strip().lower()
        if az == "modulo":
            return self.imposta_modulo(dati.get("modulo", ""), bool(dati.get("attivo", False)))
        if az == "pannello":
            return self.imposta_pannello(
                dati.get("id", ""),
                aperto=dati.get("aperto"),
                x=dati.get("x"), y=dati.get("y"), w=dati.get("w"), h=dati.get("h"),
            )
        if az == "in_mano":
            with self._blocco:
                self.pannello_in_mano = str(dati.get("id") or "")
            return {"ok": True, "pannello_in_mano": self.pannello_in_mano}
        if az == "note":
            with self._blocco:
                self.note_testo = str(dati.get("testo") or "")[:4000]
            return {"ok": True, "note_testo": self.note_testo}
        if az == "ruota_3d":
            with self._blocco:
                for k in ("rx", "ry", "scala"):
                    if k in dati:
                        self.rotazione_3d[k] = round(float(dati[k]), 3)
                self.rotazione_3d["scala"] = max(0.4, min(2.5, self.rotazione_3d["scala"]))
            return {"ok": True, "rotazione_3d": dict(self.rotazione_3d)}
        if az == "reset_layout":
            with self._blocco:
                vecchio = copy.deepcopy(self.pannelli)
                self.pannelli = copy.deepcopy(PANNELLI_PREDEFINITI)
            AZIONI_GLOBALI.registra(
                "reset layout Holo Desk",
                lambda: self._ripristina_layout(vecchio),
            )
            return {"ok": True, "pannelli": self.pannelli}
        if az == "annulla":
            return AZIONI_GLOBALI.annulla_ultima()
        if az == "conferma":
            return self.conferme.risolvi(
                bool(dati.get("accettata", False)),
                fonte=str(dati.get("fonte") or "ui"),
                inizio_gesto=dati.get("inizio_gesto"),
            )
        if az == "comando_maverick":
            testo = str(dati.get("testo") or "").strip()
            if not testo:
                return {"ok": False, "errore": "Comando vuoto"}
            if self._cb_comando:
                return self._cb_comando(testo)
            return {"ok": True, "accodato": True, "testo": testo}
        if az == "snapshot":
            with self._blocco:
                self.ultimo_snapshot_jpeg = self.ultimo_frame_jpeg
                ok = bool(self.ultimo_snapshot_jpeg)
            return {"ok": ok, "dimensione": len(self.ultimo_snapshot_jpeg)}
        if az == "meteo":
            citta = str(dati.get("citta") or self.citta_meteo).strip()
            with self._blocco:
                self.citta_meteo = citta
            return self.meteo.previsione(citta, forza=bool(dati.get("forza", False)))
        if az == "calibra":
            return self.avvia_calibrazione(float(dati.get("secondi") or 5.0))
        if az == "calibra_azzera":
            return self.azzera_calibrazione()
        if az == "mouse_zoom_modo":
            modo = str(dati.get("modo") or "zoom").lower()
            self.mouse_vr.modalita_zoom = modo if modo in ("finestra", "dita") else "zoom"
            return {"ok": True, "modalita_zoom": self.mouse_vr.modalita_zoom}
        return {"ok": False, "errore": esito.fallito("holodesk", f"azione sconosciuta: {az}")}

    # ── Browser File & Cartelle PC sicuro (con Annulla spostamento) ──────────
    def elenca_file(self, percorso: str = "") -> dict:
        radici = radici_utente()
        if not percorso or percorso.lower() in radici:
            target = radici.get((percorso or "desktop").lower()) or radici.get("desktop") or Path.home()
        else:
            target = _percorso_sicuro(percorso)
        if target is None or not target.is_dir():
            return {"ok": False, "errore": "Cartella non accessibile o fuori dalla cartella utente."}
        voci = []
        try:
            for item in sorted(target.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
                if item.name.startswith("."):
                    continue
                try:
                    st = item.stat()
                    dim = 0 if item.is_dir() else int(st.st_size)
                except OSError:
                    dim = 0
                voci.append({
                    "nome": item.name,
                    "percorso": str(item),
                    "cartella": item.is_dir(),
                    "dimensione": dim,
                    "estensione": item.suffix.lower() if not item.is_dir() else "",
                })
                if len(voci) >= 120:
                    break
        except PermissionError:
            return {"ok": False, "errore": "Permesso negato."}
        padre = target.parent
        puo_salire = _percorso_sicuro(padre) is not None and padre != target
        return {
            "ok": True,
            "corrente": str(target),
            "padre": str(padre) if puo_salire else "",
            "radici": {k: str(v) for k, v in radici.items()},
            "voci": voci,
        }

    def apri_file(self, percorso: str) -> dict:
        p = _percorso_sicuro(percorso)
        if p is None or not p.exists():
            return {"ok": False, "errore": "File o cartella non trovati."}
        try:
            if sys.platform == "win32":
                os.startfile(str(p))  # noqa: S606
            return {"ok": True, "aperto": str(p)}
        except Exception as e:
            return {"ok": False, "errore": str(e)}

    def sposta_file(self, origine: str, cartella_dest: str) -> dict:
        src = _percorso_sicuro(origine)
        dst_dir = _percorso_sicuro(cartella_dest)
        if src is None or dst_dir is None or not src.exists() or not dst_dir.is_dir():
            return {"ok": False, "errore": "Percorso non valido o fuori dalla cartella utente."}
        if src.parent == dst_dir:
            return {"ok": False, "errore": "Il file è già in questa cartella."}
        dest = dst_dir / src.name
        if dest.exists():
            return {"ok": False, "errore": f"Esiste già «{src.name}» nella destinazione."}
        vecchia_dir = src.parent
        try:
            shutil.move(str(src), str(dest))
        except Exception as e:
            return {"ok": False, "errore": str(e)}

        def _annulla_spostamento():
            shutil.move(str(dest), str(vecchia_dir / src.name))
            return f"rimesso {src.name} in {vecchia_dir.name}"

        AZIONI_GLOBALI.registra(f"sposta {src.name}", _annulla_spostamento)
        return {"ok": True, "da": str(src), "a": str(dest)}

    def avvia_calibrazione(self, secondi: float = 5.0) -> dict:
        """«Calibra»: per qualche secondo l'utente muove la mano fin dove gli viene comodo; quella zona diventa tutto
        lo schermo (con la camera lontana prima il cursore restava in un quadrato al centro)."""
        if not self.holodesk_attivo or self.demo_attiva:
            return {"ok": False, "errore": "Accendi Holo Desk con la webcam prima di calibrare."}
        self.mouse_vr.ferma()
        self.calibrazione = {"fino": self._orologio() + max(2.0, min(15.0, float(secondi))), "punti": []}
        return {"ok": True, "secondi": secondi}

    def _chiudi_calibrazione(self) -> None:
        cal, self.calibrazione = self.calibrazione, None
        punti = (cal or {}).get("punti") or []
        if len(punti) < 8:
            self.ultima_calibrazione = {"ok": False, "errore": "Mano vista troppo poco: riprova più vicino alla camera."}
            return
        xs = sorted(p[0] for p in punti)
        ys = sorted(p[1] for p in punti)
        # 5° e 95° percentile (un salto del tracker non allarga la zona) e un piccolo bordo per arrivare agli angoli
        q = lambda v, f: v[min(len(v) - 1, max(0, int(round(f * (len(v) - 1)))))]
        x0, x1, y0, y1 = q(xs, 0.05), q(xs, 0.95), q(ys, 0.05), q(ys, 0.95)
        bx, by = (x1 - x0) * 0.06, (y1 - y0) * 0.06
        zona = self.mouse_vr.imposta_zona(x0 + bx, x1 - bx, y0 + by, y1 - by)
        # la zona diventa «quanti palmi»: così vale anche se poi ti avvicini o ti allontani dalla camera
        palmi = sorted(p[2] for p in punti if len(p) > 2 and p[2] > 0)
        if palmi:
            palmo = palmi[len(palmi) // 2]
            w = max(zona[1] - zona[0], (zona[3] - zona[2]) / self.mouse_vr.ASPETTO_CAMERA * 16 / 9)
            self.mouse_vr.k_palmi = max(2.0, min(9.0, w * self.mouse_vr.ASPETTO_CAMERA / max(0.02, palmo)))
        try:
            self.file_zona.write_text(json.dumps(dict(zip(("x0", "x1", "y0", "y1"), zona),
                                                      k_palmi=round(self.mouse_vr.k_palmi, 3))), encoding="utf-8")
        except OSError:
            pass
        self.ultima_calibrazione = {"ok": True, "zona": list(zona), "punti": len(punti),
                                    "k_palmi": round(self.mouse_vr.k_palmi, 2)}

    def azzera_calibrazione(self) -> dict:
        m = self.mouse_vr.margine
        zona = self.mouse_vr.imposta_zona(m, 1.0 - m, m, 1.0 - m)
        self.mouse_vr.k_palmi = 4.0
        try:
            self.file_zona.unlink()
        except OSError:
            pass
        return {"ok": True, "zona": list(zona)}

    def _ripristina_layout(self, vecchio: dict) -> str:
        with self._blocco:
            self.pannelli = vecchio
        return "layout precedente ripristinato"

    def frame_jpeg(self) -> bytes:
        with self._blocco:
            return self.ultimo_frame_jpeg
