"""Pannello del PC per lo SHIELD Tablet.

Legge i sensori da MSI Afterburner (memoria condivisa MAHMSharedMemory, la stessa che usa
RTSS per l'overlay) e li manda al tablet una volta al secondo. Se Afterburner è chiuso
ripiega su psutil e nvidia-smi (senza FPS e senza temperatura CPU).
Dal tablet arrivano i comandi: aprire un'app della griglia, premere una scorciatoia,
tasti multimediali. Le app e le scorciatoie stanno in config.json e si cambiano dal
pannello (matita in alto a destra) oppure a mano.

Solo libreria standard + psutil. Avvio:  pythonw pannello.py
"""
import ctypes
import ctypes.wintypes as wt
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import struct
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# 2026-12-18: il gancio di RivaTuner (RTSSHooks64.dll) entrava nel pannello e lo faceva cadere con l'heap corrotto
# (0xC0000374). Il processo avviato dal guardiano fa solo da lanciatore: rilancia il pannello con i ganci globali
# bloccati dalla nascita, lo aspetta e restituisce al guardiano il suo codice di uscita. Vedi ganci.py
if __name__ == "__main__" and "--collegamenti" not in sys.argv:
    import ganci
    if ganci.deve_rilanciare():
        _codice = ganci.rilancia_protetto([sys.executable, os.path.abspath(__file__)] + sys.argv[1:])
        if _codice is not None:
            os._exit(_codice)

try:
    import psutil
except ImportError:  # il pannello funziona lo stesso, con meno dati
    psutil = None

import abitudini
import backup
from http_comune import TAILSCALE, rete_locale
import carica
import casa as casa_alexa
import configura
import gesti as gesti_mano
import lhm
import lingue
import modello_locale
import rileva
import riconosci
import risveglio
import sequenze
import automazioni
import audio_pc
import avvio_normale
import sessione_gioco
import storico_gioco
import uso_app
from rivatuner import RivaTuner
from sentinella import Sentinella, cartella_desktop, descrivi as descrivi_sentinella

QUI = Path(__file__).resolve().parent
WEB = QUI.parent / "web"


def impronta_pagina():
    """Impronta dei file della pagina del tablet: se cambia (pannello aggiornato e riavviato) il tablet si ricarica da
    solo. Prima teneva il pannello.js vecchio finché non perdeva il collegamento (2026-12-12, app più usate)."""
    h = hashlib.sha1()
    for f in sorted(WEB.glob("*.*")):
        if f.suffix in (".html", ".js", ".css"):
            h.update(f.name.encode("utf-8") + f.read_bytes())
    for f in sorted((WEB / "lingue").glob("*.json")):
        h.update(f.name.encode("utf-8") + f.read_bytes())
    return h.hexdigest()[:12]


IMPRONTA_PAGINA = impronta_pagina()
CONFIG = QUI / "config.json"
ICONE = QUI / "cache-icone"
REGISTRO = QUI / "pannello.log"
SENTINELLA_VECCHIA = QUI / "sentinella-dati"   # dove stavano gli eventi della 1.11.0: si spostano sul Desktop
PORTA = 47800
PORTA_JARVIS = 47802
SENZA_FINESTRA = 0x08000000  # CREATE_NO_WINDOW

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
kernel32.OpenFileMappingW.restype = wt.HANDLE
kernel32.OpenFileMappingW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
kernel32.MapViewOfFile.restype = ctypes.c_void_p
kernel32.MapViewOfFile.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]
kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.GetModuleHandleW.restype = wt.HMODULE


def log(*parti):
    riga = time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(p) for p in parti)
    try:
        with open(REGISTRO, "a", encoding="utf-8") as f:
            f.write(riga + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- configurazione

SCORCIATOIE_PREDEFINITE = [
    {"nome": "Screenshot", "tasti": "win+shift+s", "icona": "📷"},
    {"nome": "Clip 30s", "tasti": "alt+f10", "icona": "🎬"},
    {"nome": "Overlay NVIDIA", "tasti": "alt+z", "icona": "🎮"},
    {"nome": "Muto Discord", "tasti": "ctrl+shift+m", "icona": "🎙️"},
    {"nome": "Desktop", "tasti": "win+d", "icona": "🖥️"},
    {"nome": "Task Manager", "tasti": "ctrl+shift+esc", "icona": "📊"},
]
APP_PREFERITE = ["Steam", "Discord", "Spotify", "Google Chrome", "Firefox", "OBS Studio",
                 "Battle.net", "Epic Games Launcher", "Telegram Desktop", "MSI Afterburner"]


def cartelle_start():
    return [Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
            Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs"]


SCARTA = ("uninstall", "disinstalla", "readme", "leggimi", "help", "guida", "manual", "website",
          "sito web", "license", "licenza", "release notes", "changelog")


def elenco_app():
    """Collegamenti del menu Start: sono le uniche app che il pannello può aprire."""
    trovate = {}
    for radice in cartelle_start():
        if not radice.is_dir():
            continue
        for p in list(radice.rglob("*.lnk")) + list(radice.rglob("*.url")):
            nome = p.stem.strip()
            if any(s in nome.lower() for s in SCARTA):
                continue
            trovate.setdefault(nome.lower(), {"nome": nome, "target": str(p)})
    return sorted(trovate.values(), key=lambda a: a["nome"].lower())


def config_predefinita():
    app = elenco_app()
    per_nome = {a["nome"].lower(): a for a in app}
    scelte = [per_nome[n.lower()] for n in APP_PREFERITE if n.lower() in per_nome][:6]
    return {
        "token": secrets.token_urlsafe(18),
        "token_pc": secrets.token_urlsafe(24),
        "porta": PORTA,
        "app": [{"id": f"a{i}", "nome": a["nome"], "target": a["target"]} for i, a in enumerate(scelte)],
        "scorciatoie": [dict(s, id=f"s{i}") for i, s in enumerate(SCORCIATOIE_PREDEFINITE)],
    }


_blocco_config = threading.Lock()
APP_MONITOR_PREFERITE = ["Claude", "Firefox", "Google Chrome", "Esplora file", "File Explorer", "WhatsApp",
                         "Telegram", "Discord", "Visual Studio Code"]


def app_monitor_predefinite():
    noti = {a["nome"].lower(): a for a in elenco_app() + app_store()}
    scelte, viste = [], set()
    for n in APP_MONITOR_PREFERITE:
        a = noti.get(n.lower())
        if a and a["target"] not in viste and not (n == "File Explorer" and "esplora file" in noti):
            viste.add(a["target"])
            scelte.append({"id": f"m{len(scelte)}", "nome": a["nome"], "target": a["target"]})
    return scelte[:7]


# config.json si scrive solo dal pannello vero (python pannello.py). Importato dai test, salva_config non tocca il
# file: test_configura e test_sentinella avviavano il server con chiavi finte e senza app, e un "Non mi serve" o un
# tablet abbinato salvavano quella config sopra quella vera (fila delle app sparita sul tablet il 2026-12-08 e il
# 2026-12-13, chiavi del pannello diventate "tablet-prova"/"pc-prova").
SCRIVI_CONFIG = __name__ == "__main__"


def carica_config():
    if not SCRIVI_CONFIG:
        return config_predefinita()
    with _blocco_config:
        if CONFIG.exists():
            cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
            if "token_pc" not in cfg:
                cfg["token_pc"] = secrets.token_urlsafe(24)
                CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
            if "monitor_app" not in cfg:
                cfg["monitor_app"] = app_monitor_predefinite()
                CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
            return cfg
        cfg = config_predefinita()
        CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        return cfg


def salva_config(cfg):
    if not SCRIVI_CONFIG:
        return
    with _blocco_config:
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, CONFIG)


# ---------------------------------------------------------------- tasti

VK = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
      "tab": 0x09, "esc": 0x1B, "enter": 0x0D, "invio": 0x0D, "space": 0x20, "spazio": 0x20,
      "backspace": 0x08, "printscreen": 0x2C, "stamp": 0x2C, "home": 0x24, "end": 0x23,
      "pgup": 0x21, "pgdn": 0x22, "insert": 0x2D, "delete": 0x2E, "canc": 0x2E,
      "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
      "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
      "media_next": 0xB0, "media_prev": 0xB1, "media_stop": 0xB2, "media_play_pause": 0xB3}
VK.update({f"f{i}": 0x6F + i for i in range(1, 25)})
VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})
ESTESI = {0x5B, 0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x2C,
          0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3}
MODIFICATORI = {0x11, 0x10, 0x12, 0x5B}


def leggi_tasti(testo):
    """'ctrl+shift+m' -> [0x11, 0x10, 0x4D]; ValueError se non è una combinazione valida."""
    parti = [p.strip().lower() for p in str(testo).split("+") if p.strip()]
    if not parti or len(parti) > 5:
        raise ValueError("combinazione vuota o troppo lunga")
    codici = []
    for p in parti:
        if p not in VK:
            raise ValueError(f"tasto sconosciuto: {p}")
        codici.append(VK[p])
    return codici


def premi(codici):
    def evento(vk, su):
        flag = (0x0001 if vk in ESTESI else 0) | (0x0002 if su else 0)
        user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0), flag, 0)
    for vk in codici:
        evento(vk, False)
        if vk not in MODIFICATORI:
            time.sleep(0.03)
    for vk in reversed(codici):
        evento(vk, True)


# ---------------------------------------------------------------- sensori

class Afterburner:
    """Lettura di MAHMSharedMemory (MSI Afterburner 4.x, versione 2.0 del formato)."""
    NOME = "MAHMSharedMemory"
    NIENTE = 3.0e38  # Afterburner scrive FLT_MAX quando un valore non c'è (es. FPS senza gioco)

    def leggi(self):
        # OpenFileMapping e non mmap: mmap creerebbe la memoria se Afterburner è chiuso,
        # e Afterburner all'avvio troverebbe un blocco vuoto da 32 byte.
        h = kernel32.OpenFileMappingW(0x0004, False, self.NOME)  # FILE_MAP_READ
        if not h:
            return None
        try:
            vista = kernel32.MapViewOfFile(h, 0x0004, 0, 0, 0)
            if not vista:
                return None
            try:
                firma, _ver, hsz, n, esz, _t, ng, gsz = struct.unpack_from("<4sIIIIiII", ctypes.string_at(vista, 32))
                if firma != b"MHAM" or n == 0:  # "MAHM" letto come DWORD little-endian
                    return None
                blocco = ctypes.string_at(vista, hsz + n * esz)
            finally:
                kernel32.UnmapViewOfFile(ctypes.c_void_p(vista))
        finally:
            kernel32.CloseHandle(h)
        valori = {}
        for i in range(n):
            dato, _mn, _mx, _fl, gpu, src = struct.unpack_from("<fffIII", blocco, hsz + i * esz + 260 * 5)
            valori[(src, "tot" if gpu == 0xFFFFFFFF else gpu)] = None if dato > self.NIENTE else dato
        return valori


class Sensori:
    def __init__(self):
        self.ab = Afterburner()
        self.rtss = RivaTuner(log)   # FPS diretti da RivaTuner: non servono più ad Afterburner
        self.lhm = lhm.LibreHardwareMonitor()   # CPU senza Afterburner, se LibreHardwareMonitor è aperto
        self.rtss.start()
        self.vram_tot = None
        self.ram_tot = psutil.virtual_memory().total / 2**20 if psutil else None
        self.ultimo_smi = 0
        self.smi = {}
        if psutil:
            psutil.cpu_percent(None)
        self._vram_totale()

    def _vram_totale(self):
        smi = shutil.which("nvidia-smi")
        if not smi:
            return
        try:
            out = subprocess.run([smi, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=5, creationflags=SENZA_FINESTRA).stdout
            self.vram_tot = float(out.split()[0])
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            pass

    def _nvidia_smi(self):
        if time.time() - self.ultimo_smi < 2:
            return self.smi
        self.ultimo_smi = time.time()
        smi = shutil.which("nvidia-smi")
        if not smi:
            return {}
        try:
            out = subprocess.run([smi, "--query-gpu=temperature.gpu,utilization.gpu,clocks.gr,power.draw,memory.used,fan.speed",
                                  "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                                 creationflags=SENZA_FINESTRA).stdout
            t, u, c, w, mem, fan = [x.strip() for x in out.splitlines()[0].split(",")]
            num = lambda s: float(s) if s.replace(".", "", 1).isdigit() else None
            self.smi = {"temp": num(t), "carico": num(u), "clock": num(c), "watt": num(w),
                        "vram": num(mem), "ventola": num(fan)}
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            self.smi = {}
        return self.smi

    def app_in_primo_piano(self):
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        nome = None
        if psutil:
            try:
                nome = psutil.Process(pid.value).name()
            except (psutil.Error, ValueError):
                pass
        return {"titolo": buf.value[:80], "processo": nome}

    def lettura(self):
        v = self.ab.leggi()
        r = lambda x: None if x is None else round(x, 1)
        if v:
            g = lambda src, gpu=0: v.get((src, gpu))
            dati = {
                "fonte": "afterburner",
                "cpu": {"carico": r(g(0x90, "tot")), "temp": r(g(0x80, "tot")),
                        "clock": r(g(0xA0, "tot")), "watt": r(g(0x100, "tot"))},
                "gpu": {"carico": r(g(0x30)), "temp": r(g(0x00)), "clock": r(g(0x20)), "watt": r(g(0x61)),
                        "vram": r(g(0x31)), "vram_tot": self.vram_tot, "ventola": r(g(0x10))},
                "ram": {"usata": r(g(0x91)), "totale": r(self.ram_tot)},
                "fps": {"ora": r(g(0x50, "tot")), "media": r(g(0x53, "tot")), "low1": r(g(0x55, "tot"))},
            }
        else:
            s = self._nvidia_smi()
            vm = psutil.virtual_memory() if psutil else None
            dati = {
                "fonte": "base",
                "cpu": {"carico": r(psutil.cpu_percent(None)) if psutil else None, "temp": None,
                        "clock": r(psutil.cpu_freq().current) if psutil and psutil.cpu_freq() else None, "watt": None},
                "gpu": {"carico": s.get("carico"), "temp": s.get("temp"), "clock": s.get("clock"),
                        "watt": s.get("watt"), "vram": s.get("vram"), "vram_tot": self.vram_tot,
                        "ventola": s.get("ventola")},
                "ram": {"usata": r(vm.used / 2**20) if vm else None, "totale": r(self.ram_tot)},
            }
        if dati["cpu"]["temp"] is None:
            c = self.lhm.leggi()
            if c:
                dati["cpu"].update({k: r(c[k]) for k in ("temp", "watt", "clock") if c[k] is not None and
                                    (k != "clock" or dati["cpu"]["clock"] is None)})
                dati["fonte_cpu"] = "librehardwaremonitor"
        fps, stato_rtss = self.rtss.lettura()
        # da Afterburner si tengono gli FPS solo se RivaTuner non si legge e lui invece li ha
        if stato_rtss == "ok" or "fps" not in dati or dati["fps"]["ora"] is None:
            dati["fps"] = {k: r(x) for k, x in fps.items()}
        dati["rtss"] = stato_rtss
        dati["primo_piano"] = self.app_in_primo_piano()
        dati["t"] = time.time()
        return dati


# ---------------------------------------------------------------- Portal Boost (PlayStation Portal)

class PortalBoost:
    """Portal Boost (relay per il PlayStation Portal, cartella ps5-portal-relay): la "P" in alto sul tablet.

    La sua icona nella barra di sistema (portal_boost_tray.py) scrive ogni secondo portal-boost-stato.json
    e legge i comandi da portal-boost-comando.json. Si avvia dall'attività pianificata "PortalBoost", che
    gira con privilegi elevati senza chiedere l'UAC (il pannello non è amministratore)."""

    ATTIVITA = "PortalBoost"
    FASI = {"live": "attivo", "waiting": "attesa", "off": "spento", "error": "errore"}
    AZIONI = ("attiva", "disattiva", "ripara", "profilo")

    def __init__(self, cartella):
        self.cartella = Path(cartella)
        self.avvio = 0.0      # quando il pannello ha lanciato l'attività: per 25 s è "in avvio", non "chiuso"
        self.ultimo = None    # ultimo stato letto bene (il file si legge mentre l'icona lo sostituisce)

    def presente(self):
        return (self.cartella / "portal_boost_tray.py").is_file()

    def _leggi(self):
        try:
            self.ultimo = json.loads((self.cartella / "portal-boost-stato.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.ultimo = None
        except (OSError, ValueError):
            pass      # sostituito proprio adesso: vale quello di un secondo fa
        return self.ultimo

    def stato(self):
        if not self.presente():
            return {"fase": "assente", "testo": "Portal Boost non trovato in " + str(self.cartella)}
        s = self._leggi()
        ora = time.time()
        try:
            fresco = bool(s) and ora - float(s.get("ora", 0)) < 6
        except (TypeError, ValueError):
            fresco = False
        if not fresco:   # l'icona non scrive più: chiusa (o bloccata)
            if ora - self.avvio < 25:
                return {"fase": "avvio", "testo": "Avvio di Portal Boost…"}
            return {"fase": "chiuso", "testo": "Portal Boost è chiuso"}
        self.avvio = 0.0
        return {"fase": self.FASI.get(s.get("fase"), "errore"), "testo": str(s.get("testo") or "")[:160],
                "profilo": s.get("profilo"), "attivo": bool(s.get("attivo"))}

    def comanda(self, azione, profilo=None):
        if azione not in self.AZIONI:
            raise ValueError("comando di Portal Boost sconosciuto")
        if not self.presente():
            raise ValueError("Portal Boost non trovato in " + str(self.cartella))
        fase = self.stato()["fase"]
        if fase in ("chiuso", "avvio") and azione != "attiva":
            raise ValueError("Portal Boost è chiuso: tocca la P per avviarlo")
        comando = {"azione": azione, "ora": time.time()}
        if azione == "profilo":
            if str(profilo) not in ("65", "100"):
                raise ValueError("profilo sconosciuto (65 o 100 Mbps)")
            comando["profilo"] = str(profilo)
        f = self.cartella / "portal-boost-comando.json"
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(comando), encoding="utf-8")
        tmp.replace(f)
        if fase == "chiuso":   # "avvio": l'attività è già partita, il comando lo legge appena è su
            r = subprocess.run(["schtasks", "/run", "/tn", self.ATTIVITA], capture_output=True, text=True,
                               creationflags=SENZA_FINESTRA, timeout=15)
            if r.returncode != 0:
                f.unlink(missing_ok=True)
                log("portal boost: attività non avviata:", (r.stderr or r.stdout).strip())
                raise ValueError('attività "PortalBoost" non trovata: rilancia "Portal Boost - Installa"')
            self.avvio = time.time()
        log("portal boost:", azione, comando.get("profilo", ""))
        return self.stato()


class Campionatore(threading.Thread):
    """Legge i sensori una volta al secondo; i client in streaming aspettano la lettura nuova."""

    def __init__(self):
        super().__init__(daemon=True)
        self.sensori = Sensori()
        self.ultima = None
        self.cond = threading.Condition()
        self.gioco = sessione_gioco.TracciatoreGioco()
        self.su_fine_gioco = None
        self.storico = None       # storico_gioco.Storico: le partite finite restano su disco
        self.automi = None        # automazioni.Motore
        self.profilo_gioco = lambda gioco: None   # id del profilo di scorciatoie per il gioco in corso

    def _gioco_finito(self, riepilogo):
        if not riepilogo:
            return
        try:
            if self.storico:
                self.storico.aggiungi(riepilogo)
        except OSError as e:
            log("storico delle partite non salvato:", repr(e))
        if self.su_fine_gioco:
            threading.Thread(target=self.su_fine_gioco, args=(riepilogo,), daemon=True).start()

    def _gioco_e_automazioni(self, dati):
        try:
            self._gioco_finito(self.gioco.campiona(dati))
            g = self.gioco.in_corso()
            dati["gioco"] = dict(g, profilo=self.profilo_gioco(g)) if g else None
            if self.automi:
                self.automi.passo(dati, g)
        except Exception as e:   # mai fermare il pannello per questo
            log("gioco e automazioni:", repr(e))

    stato_pc = "acceso"   # "spegnimento" o "sospensione": il tablet spegne lo schermo
    versione_config = 1   # cambia a ogni salvataggio: il pannello ricarica app e scorciatoie
    sentinella = None     # Sentinella: impostazioni, comando e stato nel flusso (il tablet li legge da lì)
    gesti = None          # Gesti: se il tablet deve guardare la mano (va nella parte "sentinella" del flusso)
    gesto = None          # l'ultimo gesto che ha fatto qualcosa: il tablet lo fa vedere

    def _sentinella(self):
        try:
            s = self.sentinella.per_flusso() if self.sentinella else None
            if s is not None and self.gesti:
                s = dict(s, gesti=self.gesti.per_flusso())
            return s
        except Exception as e:
            log("sentinella nel flusso:", repr(e))
            return None

    def gesto_visto(self, nome, etichetta):
        """Un gesto davanti al tablet ha fatto qualcosa: il pannello lo fa vedere (avviso in basso)."""
        self.gesto = {"nome": nome, "etichetta": etichetta, "t": time.time()}
        with self.cond:
            self.ultima = dict(self.ultima or {}, gesto=self.gesto, t=time.time())
            self.cond.notify_all()

    portal = None         # PortalBoost: la "P" sul tablet, stato letto una volta al secondo

    def _portal(self):
        try:
            return self.portal.stato() if self.portal else None
        except Exception as e:
            log("portal boost nel flusso:", repr(e))
            return None

    def portal_cambiato(self):
        """Comando dato dal tablet: lo stato nuovo ("in avvio") subito, non al giro dopo."""
        with self.cond:
            self.ultima = dict(self.ultima or {}, portal=self._portal(), t=time.time())
            self.cond.notify_all()

    def sentinella_cambiata(self):
        """Comando, stato o evento nuovo della sentinella: al tablet e alla pagina subito, non al giro dopo."""
        with self.cond:
            self.ultima = dict(self.ultima or {}, sentinella=self._sentinella(), t=time.time())
            self.cond.notify_all()

    def config_cambiata(self):
        self.versione_config += 1
        with self.cond:
            self.ultima = dict(self.ultima or {}, config=self.versione_config, t=time.time())
            self.cond.notify_all()

    mouse_vero = None     # ultima volta (time.time) che si è mosso il mouse fisico del PC (mouse_vero.py)

    def mouse_mosso(self):
        """Il mouse vero si è mosso: al visore subito (spegne le mani sullo schermo del PC)."""
        self.mouse_vero = time.time()
        with self.cond:
            self.ultima = dict(self.ultima or {}, mouse_vero=self.mouse_vero, t=time.time())
            self.cond.notify_all()

    def avvisa(self, stato):
        """Manda subito al tablet lo stato del PC, senza aspettare la lettura successiva."""
        prima, self.stato_pc = self.stato_pc, stato
        log("stato PC:", stato)
        with self.cond:
            self.ultima = dict(self.ultima or {}, pc=stato, t=time.time())
            self.cond.notify_all()
        if stato != "acceso":
            self._gioco_finito(self.gioco.chiudi())      # la partita in corso non si perde spegnendo il PC
        elif prima == "sospensione" and self.automi:     # i due messaggi di risveglio di Windows contano uno
            self.automi.dopo_sospensione()

    def run(self):
        while True:
            try:
                dati = self.sensori.lettura()
            except Exception as e:  # un sensore che sbaglia non deve fermare il pannello
                log("errore sensori:", repr(e))
                dati = {"errore": str(e), "t": time.time()}
            if "errore" not in dati:
                self._gioco_e_automazioni(dati)
            dati["pc"] = self.stato_pc
            dati["config"] = self.versione_config
            dati["pagina"] = IMPRONTA_PAGINA
            dati["jarvis_chiuso"] = jarvis_chiuso_dall_utente()   # il tablet mostra «Riapri Jarvis»
            dati["sentinella"] = self._sentinella()
            dati["mouse_vero"] = self.mouse_vero
            dati["portal"] = self._portal()
            dati["gesto"] = self.gesto
            with self.cond:
                self.ultima = dati
                self.cond.notify_all()
            time.sleep(1)


# ---------------------------------------------------------------- spegnimento e sospensione del PC

WM_QUERYENDSESSION, WM_ENDSESSION, WM_POWERBROADCAST = 0x0011, 0x0016, 0x0218
PBT_APMSUSPEND, PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC = 0x4, 0x7, 0x12
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
CLASSE_FINESTRA = "PannelloPCAscolto"


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR)]


def ascolta_windows(camp):
    """Finestra invisibile che riceve da Windows l'avviso di spegnimento/riavvio e di sospensione,
    così il tablet spegne lo schermo subito invece di aspettare che il PC sparisca."""
    user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t

    def procedura(hwnd, msg, wp, lp):
        if msg == WM_QUERYENDSESSION:
            camp.avvisa("spegnimento")
            return 1  # lo spegnimento può proseguire
        if msg == WM_ENDSESSION:
            if wp:
                camp.avvisa("spegnimento")
                time.sleep(2)  # tempo per far arrivare l'avviso al tablet
            else:
                camp.avvisa("acceso")  # spegnimento annullato
            return 0
        if msg == WM_POWERBROADCAST:
            if wp == PBT_APMSUSPEND:
                camp.avvisa("sospensione")
                time.sleep(2)  # Windows aspetta ~2 s: tempo per far arrivare l'avviso (se non arriva, il tablet
                               # se ne accorge comunque dal silenzio del flusso)
            elif wp in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
                camp.avvisa("acceso")
            return 1
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    proc = WNDPROC(procedura)
    camp._procedura = proc  # resta in vita finché gira il server
    classe = WNDCLASSW(lpfnWndProc=proc, lpszClassName=CLASSE_FINESTRA,
                       hInstance=kernel32.GetModuleHandleW(None))
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    if not user32.RegisterClassW(ctypes.byref(classe)):
        log("finestra di ascolto: RegisterClass fallita")
        return
    user32.CreateWindowExW.restype = wt.HWND
    user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
    hwnd = user32.CreateWindowExW(0, CLASSE_FINESTRA, "Pannello PC", 0, 0, 0, 0, 0, None, None,
                                  classe.hInstance, None)
    if not hwnd:
        log("finestra di ascolto: CreateWindow fallita")
        return
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


# ---------------------------------------------------------------- icone

ESTRATTORE_PS = r"""
param([string]$elenco)
Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @'
using System; using System.Drawing; using System.Drawing.Imaging; using System.Runtime.InteropServices;
public static class Icona {
  [ComImport, Guid("bcc18b79-ba16-442f-80c4-8a59c30c463b"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IShellItemImageFactory { void GetImage(SIZE s, int flags, out IntPtr hbm); }
  [StructLayout(LayoutKind.Sequential)] struct SIZE { public int cx; public int cy; }
  [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
  static extern void SHCreateItemFromParsingName(string p, IntPtr bc, [MarshalAs(UnmanagedType.LPStruct)] Guid riid,
      [MarshalAs(UnmanagedType.Interface)] out IShellItemImageFactory f);
  [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr h);
  public static void Salva(string sorgente, string png) {
    IShellItemImageFactory f;
    SHCreateItemFromParsingName(sorgente, IntPtr.Zero, typeof(IShellItemImageFactory).GUID, out f);
    IntPtr hbm; SIZE s; s.cx = 128; s.cy = 128;
    f.GetImage(s, 0x1 | 0x4, out hbm);   // BIGGERSIZEOK | ICONONLY
    try {
      using (Bitmap b = Image.FromHbitmap(hbm)) {
        Rectangle r = new Rectangle(0, 0, b.Width, b.Height);
        BitmapData d = b.LockBits(r, ImageLockMode.ReadOnly, b.PixelFormat);
        using (Bitmap a = new Bitmap(d.Width, d.Height, d.Stride, PixelFormat.Format32bppArgb, d.Scan0))
        using (Bitmap c = new Bitmap(a)) { c.Save(png, ImageFormat.Png); }
        b.UnlockBits(d);
      }
    } finally { DeleteObject(hbm); }
  }
}
'@
foreach ($riga in Get-Content -LiteralPath $elenco -Encoding UTF8) {
  $s, $d = $riga -split "`t", 2
  try { [Icona]::Salva($s, $d) } catch { }
}
"""

_blocco_icone = threading.Lock()


def file_icona(target):
    return ICONE / (hashlib.sha1(target.lower().encode("utf-8")).hexdigest()[:16] + ".png")


def estrai_icone(targets, aspetta=True):
    """Estrae le icone mancanti con un solo PowerShell. Con aspetta=False, se un'estrazione è già
    in corso non si mette in coda (la pagina mostra l'iniziale e riprova la volta dopo)."""
    mancanti = [t for t in targets if (os.path.exists(t) or t.lower().startswith("shell:appsfolder\\"))
                and not file_icona(t).exists()]
    if not mancanti:
        return
    if not _blocco_icone.acquire(blocking=aspetta):
        return
    try:
        mancanti = [t for t in mancanti if not file_icona(t).exists()]
        if not mancanti:
            return
        ICONE.mkdir(exist_ok=True)
        script = ICONE / "estrai.ps1"
        script.write_text(ESTRATTORE_PS, encoding="utf-8-sig")
        elenco = ICONE / f"elenco-{threading.get_ident()}.txt"
        elenco.write_text("\n".join(f"{t}\t{file_icona(t)}" for t in mancanti), encoding="utf-8-sig")
        try:
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), str(elenco)],
                           capture_output=True, timeout=300, creationflags=SENZA_FINESTRA)
        except (OSError, subprocess.TimeoutExpired) as e:
            log("icone:", repr(e))
        finally:
            elenco.unlink(missing_ok=True)
    finally:
        _blocco_icone.release()


# ---------------------------------------------------------------- giochi Steam

SCARTA_STEAM = ("redistributable", "proton", "steam linux runtime", "steamworks", "steamvr")
_cache_steam = {"t": 0, "giochi": [], "radice": None}


def radice_steam():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        return None


def giochi_steam():
    """Giochi installati, letti da libraryfolders.vdf e dagli appmanifest (niente API di Steam)."""
    if time.time() - _cache_steam["t"] < 120:
        return _cache_steam["giochi"]
    import re
    radice = radice_steam()
    giochi = {}
    if radice and (radice / "steamapps" / "libraryfolders.vdf").exists():
        vdf = (radice / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        librerie = {radice} | {Path(m.replace("\\\\", "\\")) for m in re.findall(r'"path"\s+"([^"]+)"', vdf)}
        for lib in librerie:
            for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
                try:
                    testo = acf.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                appid = re.search(r'"appid"\s+"(\d+)"', testo)
                nome = re.search(r'"name"\s+"([^"]+)"', testo)
                cartella = re.search(r'"installdir"\s+"([^"]+)"', testo)
                if appid and nome and not any(s in nome.group(1).lower() for s in SCARTA_STEAM):
                    giochi[appid.group(1)] = {"nome": nome.group(1), "target": f"steam://rungameid/{appid.group(1)}",
                                              "tipo": "steam"}
                    if cartella:   # per riconoscere il gioco dal suo exe (uso_app, app più usate)
                        giochi[appid.group(1)]["cartella"] = str(lib / "steamapps" / "common" / cartella.group(1))
    _cache_steam.update(t=time.time(), radice=radice,
                        giochi=sorted(giochi.values(), key=lambda g: g["nome"].lower()))
    return _cache_steam["giochi"]


def file_playnite():
    return Path(os.environ.get("APPDATA") or Path.home()) / "SymbioDeck" / "playnite-giochi.json"


def giochi_playnite(file=None):
    """Giochi installati in Playnite (Epic, GOG, EA, Ubisoft, Battle.net, Xbox, emulatori...), esportati dalla sua
    estensione server/playnite/SymbioDeck (dal 2026-12-11). Playnite (MIT, https://playnite.link) li importa da
    tutti i launcher: il pannello li avvia passando da lui, con playnite://playnite/start/<id>. Quelli di Steam
    restano letti da Steam (icona e avvio diretti)."""
    import re
    f = Path(file) if file else file_playnite()
    try:
        dati = json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    if isinstance(dati, dict):
        dati = [dati]
    giochi = []
    for g in dati if isinstance(dati, list) else []:
        if not isinstance(g, dict):
            continue
        ident, nome = str(g.get("id") or ""), str(g.get("nome") or "").strip()
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", ident) or not nome or str(g.get("fonte", "")).lower() == "steam":
            continue
        giochi.append({"nome": nome[:60], "target": f"playnite://playnite/start/{ident}", "tipo": "playnite",
                       "icona": g.get("copertina") or g.get("icona")})
    return sorted(giochi, key=lambda g: g["nome"].lower())


def immagine_steam(target):
    """Icona quadrata del gioco dalla cache di Steam (librarycache/<appid>/), se c'è."""
    appid = target.rsplit("/", 1)[-1]
    radice = _cache_steam["radice"] or radice_steam()
    if not radice or not appid.isdigit():
        return None
    cartella = radice / "appcache" / "librarycache" / appid
    if cartella.is_dir():
        quadrate = sorted((f for f in cartella.glob("*.jpg") if len(f.stem) == 40), key=lambda f: f.stat().st_size)
        for f in quadrate + [cartella / "library_600x900.jpg", cartella / "header.jpg"]:
            if f.exists():
                return f
    vecchia = radice / "appcache" / "librarycache" / f"{appid}_icon.jpg"
    return vecchia if vecchia.exists() else None


def catalogo():
    """Tutto quello che si può mettere nella griglia: menu Start + giochi Steam."""
    # i giochi Steam hanno anche un collegamento nel menu Start: vince la voce Steam (icona e avvio migliori)
    voci = list(giochi_steam())
    nomi = {g["nome"].lower() for g in voci}
    voci += [g for g in giochi_playnite() if g["nome"].lower() not in nomi]
    nomi = {g["nome"].lower() for g in voci}
    voci += [dict(a, tipo="start") for a in elenco_app() if a["nome"].lower() not in nomi]
    nomi |= {a["nome"].lower() for a in voci}
    voci += [dict(a, tipo="start") for a in app_store() if a["nome"].lower() not in nomi]
    return sorted(voci, key=lambda a: a["nome"].lower())


def target_valido_pc(target):
    """Dal companion sul PC si può aggiungere qualsiasi programma, file, cartella o link."""
    import re
    target = str(target or "").strip().strip('"')
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.\-]{1,30}:(//)?\S+$", target) and not re.match(r"^[a-zA-Z]:[\\/]", target):
        return target
    if target and os.path.exists(target):
        return str(Path(target))
    raise ValueError(f"non trovo il file o il link: {target}")


SFOGLIA_PS = r"""
Add-Type -AssemblyName System.Windows.Forms
$proprietario = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true; ShowInTaskbar = $false; Opacity = 0 }
$proprietario.Show(); $proprietario.Activate()
$d = New-Object System.Windows.Forms.OpenFileDialog
$d.Title = 'Pannello PC: scegli un programma, un collegamento o un file'
$d.Filter = 'Programmi e collegamenti|*.exe;*.lnk;*.url;*.bat;*.cmd;*.ps1|Tutti i file|*.*'
$d.InitialDirectory = [Environment]::GetFolderPath('Desktop')
[Console]::OutputEncoding = [Text.Encoding]::UTF8
if ($d.ShowDialog($proprietario) -eq 'OK') { $d.FileName }
$proprietario.Close()
"""


def sfoglia(filtro=None, titolo=None):
    script = SFOGLIA_PS
    if filtro:
        script = script.replace("'Programmi e collegamenti|*.exe;*.lnk;*.url;*.bat;*.cmd;*.ps1|Tutti i file|*.*'", repr(filtro))
    if titolo:
        script = script.replace("'Pannello PC: scegli un programma, un collegamento o un file'", repr(titolo))
    r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script],
                       capture_output=True, timeout=600, creationflags=SENZA_FINESTRA)
    return r.stdout.decode("utf-8", errors="replace").strip()


# ---------------------------------------------------------------- secondo monitor (tablet)

class RECT(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wt.DWORD),
                ("szDevice", wt.WCHAR * 32)]


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("DeviceName", wt.WCHAR * 32), ("DeviceString", wt.WCHAR * 128),
                ("StateFlags", wt.DWORD), ("DeviceID", wt.WCHAR * 128), ("DeviceKey", wt.WCHAR * 128)]


MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(RECT), wt.LPARAM)
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetWindow.restype = wt.HWND
user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetForegroundWindow.restype = wt.HWND
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(RECT)]
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
TITOLO_DOCK = "Dock Pannello PC"


def monitor_virtuale(lavoro=True):
    """(left, top, right, bottom) in pixel reali del monitor virtuale di Apollo, se c'è: l'area di lavoro
    (senza dock e taskbar) oppure, con lavoro=False, il monitor intero.
    Conta solo se c'è anche uno schermo vero: con la TV spenta Apollo tiene acceso un monitor virtuale come unico
    schermo del PC (2026-11-15), e lì la dock finiva sull'unico desktop."""
    nomi, fisici, i = set(), 0, 0
    while True:
        d = DISPLAY_DEVICEW()
        d.cb = ctypes.sizeof(d)
        if not user32.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0):
            break
        if d.StateFlags & 1:  # collegato al desktop
            if "Virtual Display" in d.DeviceString:
                nomi.add(d.DeviceName)
            else:
                fisici += 1
        i += 1
    if not nomi or not fisici:
        return None
    trovati = []

    def cb(hmon, _hdc, _r, _lp):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(mi)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)) and mi.szDevice in nomi:
            w = mi.rcWork if lavoro else mi.rcMonitor
            trovati.append((w.l, w.t, w.r, w.b))
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    return trovati[0] if trovati else None


user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
user32.MonitorFromPoint.restype = wt.HMONITOR


class DEVMODEW(ctypes.Structure):
    _fields_ = [("dmDeviceName", wt.WCHAR * 32), ("dmSpecVersion", wt.WORD), ("dmDriverVersion", wt.WORD),
                ("dmSize", wt.WORD), ("dmDriverExtra", wt.WORD), ("dmFields", wt.DWORD),
                ("dmPositionX", ctypes.c_long), ("dmPositionY", ctypes.c_long),
                ("dmDisplayOrientation", wt.DWORD), ("dmDisplayFixedOutput", wt.DWORD),
                ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short), ("dmFormName", wt.WCHAR * 32),
                ("dmLogPixels", wt.WORD), ("dmBitsPerPel", wt.DWORD), ("dmPelsWidth", wt.DWORD),
                ("dmPelsHeight", wt.DWORD), ("dmDisplayFlags", wt.DWORD), ("dmDisplayFrequency", wt.DWORD),
                ("dmICMMethod", wt.DWORD), ("dmICMIntent", wt.DWORD), ("dmMediaType", wt.DWORD),
                ("dmDitherType", wt.DWORD), ("dmReserved1", wt.DWORD), ("dmReserved2", wt.DWORD),
                ("dmPanningWidth", wt.DWORD), ("dmPanningHeight", wt.DWORD)]


def sposta_tablet(lato):
    """Mette il monitor virtuale del tablet a sinistra (o a destra) dello schermo principale, allineato in basso,
    così il mouse ci passa dal lato dove il tablet sta davvero (2026-11-15: Windows lo metteva a destra, il tablet
    è a sinistra del monitor e il mouse non tornava su FIFA). Ritorna True se l'ha spostato."""
    area = monitor_virtuale(lavoro=False)
    if not area or lato not in ("sinistra", "destra"):
        return False
    mi = MONITORINFOEXW()
    mi.cbSize = ctypes.sizeof(mi)
    user32.GetMonitorInfoW(user32.MonitorFromPoint(wt.POINT(0, 0), 1), ctypes.byref(mi))
    p = mi.rcMonitor
    w, h = area[2] - area[0], area[3] - area[1]
    x = p.l - w if lato == "sinistra" else p.r
    y = p.b - h
    if (area[0], area[1]) == (x, y):
        return False
    nome = None

    def cb(hmon, _hdc, _r, _lp):
        nonlocal nome
        m = MONITORINFOEXW()
        m.cbSize = ctypes.sizeof(m)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(m)) and (m.rcMonitor.l, m.rcMonitor.t) == area[:2]:
            nome = m.szDevice
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    user32.EnumDisplaySettingsW.argtypes = [wt.LPCWSTR, wt.DWORD, ctypes.POINTER(DEVMODEW)]
    user32.ChangeDisplaySettingsExW.argtypes = [wt.LPCWSTR, ctypes.POINTER(DEVMODEW), wt.HWND, wt.DWORD, ctypes.c_void_p]
    if not nome:
        return False
    dm = DEVMODEW()
    dm.dmSize = ctypes.sizeof(dm)
    if not user32.EnumDisplaySettingsW(nome, 0xFFFFFFFF, ctypes.byref(dm)):  # ENUM_CURRENT_SETTINGS
        return False
    dm.dmFields = 0x20  # DM_POSITION
    dm.dmPositionX, dm.dmPositionY = x, y
    esito = user32.ChangeDisplaySettingsExW(nome, ctypes.byref(dm), None, 0x01 | 0x10000000, None)  # REGISTRY|NORESET
    user32.ChangeDisplaySettingsExW(None, None, None, 0, None)
    log("monitor del tablet spostato a", lato, "dello schermo principale", (x, y), "esito", esito)
    return esito == 0


SCALE_WINDOWS = [100, 125, 150, 175, 200, 225, 250, 300, 350, 400, 450, 500]


def _sorgente_display(nome):
    """(adapterId LUID come 8 byte, id della sorgente) del display \\\\.\\DISPLAYn, per le funzioni DisplayConfig."""
    npath, nmode = wt.UINT(), wt.UINT()
    if user32.GetDisplayConfigBufferSizes(2, ctypes.byref(npath), ctypes.byref(nmode)):  # QDC_ONLY_ACTIVE_PATHS
        return None
    percorsi = (ctypes.c_ubyte * (72 * npath.value))()
    modi = (ctypes.c_ubyte * (64 * nmode.value))()
    if user32.QueryDisplayConfig(2, ctypes.byref(npath), percorsi, ctypes.byref(nmode), modi, None):
        return None
    for i in range(npath.value):
        luid = bytes(percorsi[i * 72:i * 72 + 8])
        sid = int.from_bytes(bytes(percorsi[i * 72 + 8:i * 72 + 12]), "little")
        richiesta = (ctypes.c_ubyte * 84)()  # DISPLAYCONFIG_SOURCE_DEVICE_NAME
        struct.pack_into("<iI8sI", richiesta, 0, 1, 84, luid, sid)
        if ctypes.windll.user32.DisplayConfigGetDeviceInfo(richiesta) == 0:
            if ctypes.wstring_at(ctypes.addressof(richiesta) + 20) == nome:
                return luid, sid
    return None


def scala_display(nome, percento=None):
    """Legge (e con percento imposta) il ridimensionamento di Windows di un solo display: è quello di
    Impostazioni > Schermo > Scala, che Windows salva per quel display. Ritorna la scala attuale in %."""
    s = _sorgente_display(nome)
    if not s:
        return None
    luid, sid = s
    leggi = (ctypes.c_ubyte * 32)()  # DISPLAYCONFIG_GET_DPI_SCALE (non documentato, usato dalle Impostazioni)
    struct.pack_into("<iI8sI", leggi, 0, -3, 32, luid, sid)
    if ctypes.windll.user32.DisplayConfigGetDeviceInfo(leggi):
        return None
    minimo, attuale, massimo = struct.unpack_from("<iii", leggi, 20)
    consigliata = abs(minimo)
    ora = SCALE_WINDOWS[min(len(SCALE_WINDOWS) - 1, consigliata + attuale)]
    if percento is None or percento == ora or percento not in SCALE_WINDOWS:
        return ora
    relativa = max(minimo, min(massimo, SCALE_WINDOWS.index(percento) - consigliata))
    scrivi = (ctypes.c_ubyte * 24)()
    struct.pack_into("<iI8sIi", scrivi, 0, -4, 24, luid, sid, relativa)
    esito = ctypes.windll.user32.DisplayConfigSetDeviceInfo(scrivi)
    log("scala del monitor del tablet:", ora, "->", SCALE_WINDOWS[min(len(SCALE_WINDOWS) - 1, consigliata + relativa)],
        "% esito", esito)
    return scala_display(nome)


def nome_display_virtuale():
    area = monitor_virtuale(lavoro=False)
    if not area:
        return None
    nome = None

    def cb(hmon, _hdc, _r, _lp):
        nonlocal nome
        m = MONITORINFOEXW()
        m.cbSize = ctypes.sizeof(m)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(m)) and (m.rcMonitor.l, m.rcMonitor.t) == area[:2]:
            nome = m.szDevice
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    return nome


_SOSPENSIONE = ("Add-Type -AssemblyName System.Windows.Forms; "
                "[void][System.Windows.Forms.Application]::SetSuspendState('{}', $false, $false)")
COMANDI_ENERGIA = {
    # SetSuspendState di .NET abilita da solo il privilegio di spegnimento (dal pannello, 2026-11-15)
    "sospendi": ["powershell", "-NoProfile", "-Command", _SOSPENSIONE.format("Suspend")],
    "iberna": ["powershell", "-NoProfile", "-Command", _SOSPENSIONE.format("Hibernate")],
    "riavvia": ["shutdown", "/r", "/t", "0"],
    "spegni": ["shutdown", "/s", "/t", "0"],  # /s senza /hybrid: spegnimento completo, senza avvio rapido
}


def energia(modo, attesa=1.5):
    """Sospende, iberna, riavvia o spegne il PC. Si aspetta un attimo: la risposta deve arrivare al tablet."""
    time.sleep(attesa)
    log("dal pannello:", modo)
    subprocess.run(COMANDI_ENERGIA[modo], creationflags=SENZA_FINESTRA, check=False)


def finestre_principali():
    """Finestre di primo livello visibili, con titolo, non di servizio e non nascoste da DWM."""
    risultato = []

    def cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # GW_OWNER
            return True
        if user32.GetWindowLongW(hwnd, -20) & 0x80:  # WS_EX_TOOLWINDOW
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if not n:
            return True
        nascosta = wt.DWORD()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(nascosta), ctypes.sizeof(nascosta))
        if nascosta.value:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if buf.value != TITOLO_DOCK:
            risultato.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return risultato


def sul_monitor(hwnd, area):
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    cx, cy = (r.l + r.r) // 2, (r.t + r.b) // 2
    return area[0] <= cx < area[2] and area[1] <= cy < area[3]


def metti_davanti(hwnd):
    """Porta la finestra sopra tutte le altre e, se Windows lo permette, in primo piano. Windows dà il primo piano
    solo a chi ha ricevuto l'ultimo input (qui: il tablet o il gioco), quindi: prima la si alza nell'ordine delle
    finestre (sempre in cima e poi no, questo è sempre permesso), poi ci si aggancia all'input di chi è davanti."""
    user32.SetWindowPos(hwnd, wt.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)  # HWND_TOPMOST, NOSIZE|NOMOVE|SHOW
    user32.SetWindowPos(hwnd, wt.HWND(-2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)  # HWND_NOTOPMOST
    davanti = user32.GetForegroundWindow()
    suo = user32.GetWindowThreadProcessId(davanti, None) if davanti else 0
    mio = ctypes.windll.kernel32.GetCurrentThreadId()
    agganciato = bool(suo) and suo != mio and user32.AttachThreadInput(mio, suo, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if agganciato:
            user32.AttachThreadInput(mio, suo, False)
    if user32.GetForegroundWindow() != hwnd:  # un Alt premuto e rilasciato sblocca il primo piano
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
    if user32.GetForegroundWindow() != hwnd:  # ultima strada: lo stesso passaggio di Alt+Tab
        user32.SwitchToThisWindow(hwnd, True)
        time.sleep(0.2)
    return user32.GetForegroundWindow() == hwnd


def porta_sul_monitor(hwnd, area):
    l, t, r, b = area
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE: una finestra massimizzata altrove non si sposta
    user32.SetWindowPos(hwnd, None, l + 40, t + 40, (r - l) - 80, (b - t) - 80, 0x0004 | 0x0040)  # NOZORDER|SHOWWINDOW
    user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE sul monitor dove ora si trova
    metti_davanti(hwnd)


class _GUID(ctypes.Structure):
    _fields_ = [("a", wt.DWORD), ("b", wt.WORD), ("c", wt.WORD), ("d", ctypes.c_ubyte * 8)]


def _guid(testo):
    import uuid
    u = uuid.UUID(testo)
    g = _GUID(u.time_low, u.time_mid, u.time_hi_version)
    g.d[:] = list(u.bytes[8:])
    return g


class _PKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", wt.DWORD)]


_IID_IPROPERTYSTORE = _guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")
_PKEY_APPID = _PKEY(_guid("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"), 5)  # PKEY_AppUserModel_ID


def id_app(hwnd):
    """AppUserModelID della finestra (quello usato da shell:AppsFolder): proprietà della finestra (Chrome,
    Firefox, Discord, Telegram...) oppure quello del pacchetto del processo (app dello Store, es. Claude)."""
    try:
        ps = ctypes.c_void_p()
        if ctypes.windll.shell32.SHGetPropertyStoreForWindow(wt.HWND(hwnd), ctypes.byref(_IID_IPROPERTYSTORE),
                                                             ctypes.byref(ps)) == 0 and ps:
            vt = ctypes.cast(ps, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            pv = (ctypes.c_ubyte * 24)()
            try:
                get_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_PKEY), ctypes.c_void_p)(vt[5])
                if get_value(ps, ctypes.byref(_PKEY_APPID), ctypes.byref(pv)) == 0 and pv[0] == 31:  # VT_LPWSTR
                    valore = ctypes.wstring_at(ctypes.c_void_p.from_buffer(pv, 8).value)
                    ctypes.windll.ole32.PropVariantClear(ctypes.byref(pv))
                    if valore:
                        return valore
            finally:
                ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])(ps)
    except OSError:
        pass
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    k32 = ctypes.windll.kernel32
    hp = k32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not hp:
        return ""
    try:
        n = wt.UINT(260)
        buf = ctypes.create_unicode_buffer(260)
        return buf.value if k32.GetApplicationUserModelId(wt.HANDLE(hp), ctypes.byref(n), buf) == 0 else ""
    finally:
        k32.CloseHandle(wt.HANDLE(hp))


def finestre_dell_app(target):
    """Finestre principali già aperte dell'app shell:AppsFolder\\<id> (dalla più in alto), oppure []."""
    if not target.lower().startswith("shell:appsfolder\\"):
        return []
    voluto = target.split("\\", 1)[1].lower()
    risultato = []
    for h in finestre_principali():
        if voluto == "microsoft.windows.explorer":  # le finestre di Esplora file non hanno un AppUserModelID
            c = ctypes.create_unicode_buffer(32)
            user32.GetClassNameW(h, c, 32)
            if c.value == "CabinetWClass":
                risultato.append(h)
            continue
        i = id_app(h).lower()
        if i and (i == voluto or i.startswith(voluto + ".")):
            risultato.append(h)
    return risultato


def apri_sul_monitor(voce):
    """Apre l'app e porta la sua finestra (nuova, o quella che si è messa in primo piano) sul monitor del tablet."""
    area = monitor_virtuale()
    CustodeGioco.apertura_fino = time.time() + 25
    try:
        gia_aperte = finestre_dell_app(voce["target"]) if area else []
    except Exception as e:
        log("finestre dell'app:", repr(e))
        gia_aperte = []
    if gia_aperte:
        # app già aperta: si sposta la sua finestra (2026-11-15: con Claude aperto sul monitor principale il tocco
        # sulla dock non faceva comparire niente e bisognava cliccarla sulla barra delle applicazioni)
        log("porto sul secondo monitor", voce["nome"], "(già aperta)")
        sistema_sul_monitor(gia_aperte[0], area)
        return
    prima = set(finestre_principali())
    davanti = user32.GetForegroundWindow()
    avvio_normale.apri(voce["target"])
    log("apro sul secondo monitor", voce["nome"])
    if not area:
        return
    inizio = time.time()
    scelta = None
    while time.time() - inizio < 20 and not scelta:
        time.sleep(0.3)
        nuove = [h for h in finestre_principali() if h not in prima]
        if nuove:
            sue = set(finestre_dell_app(voce["target"]))
            scelta = ([h for h in nuove if h in sue] or nuove)[0]
        elif time.time() - inizio > 2.5:
            ora = user32.GetForegroundWindow()
            if ora and ora != davanti and ora in set(finestre_principali()):
                scelta = ora   # app già aperta: Windows ha solo portato davanti la sua finestra
    if not scelta:
        log("nessuna finestra trovata per", voce["nome"])
        return
    sistema_sul_monitor(scelta, area)


def sistema_sul_monitor(scelta, area):
    CustodeGioco.apertura_fino = time.time() + 6  # il custode del gioco aspetta che l'app sia sistemata
    for _ in range(3):  # alcune app (Electron) si rimettono dov'erano subito dopo la comparsa
        porta_sul_monitor(scelta, area)
        time.sleep(1.2)
        if sul_monitor(scelta, area):
            break
    CustodeGioco.apertura_fino = time.time() + 0.5


class Dock(threading.Thread):
    """Apre la dock sul monitor virtuale quando compare e la chiude quando sparisce."""

    def __init__(self, cfg):
        super().__init__(daemon=True)
        self.cfg = cfg
        self.processo = None
        self.area = None

    def run(self):
        spostato = False  # una volta sola per ogni comparsa del monitor (se Apollo lo rimette, non si litiga)
        while True:
            try:
                area = monitor_virtuale(lavoro=False)  # la dock stessa cambia l'area di lavoro
                if not area:
                    spostato = False
                elif not spostato:
                    spostato = True
                    cambiato = sposta_tablet(self.cfg.get("lato_tablet"))
                    if self.cfg.get("scala_tablet"):  # caratteri più grandi sul tablet (2026-11-15)
                        nome = nome_display_virtuale()
                        if nome and scala_display(nome) != int(self.cfg["scala_tablet"]):
                            scala_display(nome, int(self.cfg["scala_tablet"]))
                            cambiato = True
                    if cambiato:
                        time.sleep(1.5)
                        area = monitor_virtuale(lavoro=False)
                vivo = self.processo and self.processo.poll() is None
                if area and (not vivo or area != self.area):
                    self.chiudi()
                    self.area = area
                    self.processo = subprocess.Popen(
                        [sys.executable, str(QUI / "dock.py"), str(PORTA), self.cfg["token_pc"], ",".join(map(str, area))],
                        creationflags=SENZA_FINESTRA)
                    log("dock aperta sul secondo monitor", area)
                elif not area and vivo:
                    self.chiudi()
                    log("dock chiusa")
            except Exception as e:
                log("dock:", repr(e))
            time.sleep(2)

    def chiudi(self):
        if self.processo and self.processo.poll() is None:
            self.processo.terminate()
        self.processo = None


# ---------------------------------------------------------------- custode del gioco

user32.IsWindow.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
user32.BringWindowToTop.argtypes = [wt.HWND]
user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
user32.MonitorFromWindow.restype = wt.HMONITOR
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.SwitchToThisWindow.argtypes = [wt.HWND, wt.BOOL]


class _XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [("wButtons", wt.WORD), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
                ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short),
                ("sThumbRX", ctypes.c_short), ("sThumbRY", ctypes.c_short)]


class _XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", wt.DWORD), ("Gamepad", _XINPUT_GAMEPAD)]


try:
    _xinput = ctypes.windll.xinput1_4
except OSError:
    _xinput = None


class DecisioneGioco:
    """La parte che decide, senza chiamate a Windows (si prova con tests/test_custode.py).

    Un gioco a schermo intero è in primo piano su uno schermo vero; un tocco (o un clic) sul secondo monitor porta
    davanti la finestra toccata e il gioco perde i comandi. Se, quando il gioco perde il primo piano, il cursore è
    sul monitor virtuale, il gioco si ricorda e gli si ridà il primo piano appena si usa il controller: chi tocca
    il tablet e poi riprende il pad vuole giocare, chi scrive sul tablet no (2026-11-15: con la regola di prima,
    "dito fermo 1,2 s", mentre scrivevi sul tablet la tastiera tornava al gioco dopo pochi secondi).
    Senza controller collegato vale il mouse: il gioco torna quando il cursore lascia il monitor virtuale.
    Se il gioco lo lasci tu (Alt+Tab, tasto Windows) il cursore non è sul monitor virtuale e non si fa niente."""

    def __init__(self):
        self.gioco = None
        self.perso_alle = 0

    def passo(self, ora, davanti, davanti_gioco, gioco_esiste, cursore_sul_virtuale, apertura, pad_usato,
              pad_presente):
        """davanti_gioco: la finestra davanti è a schermo intero su uno schermo vero; pad_usato: un tasto, un
        grilletto o una levetta del controller sono premuti adesso. Ritorna la finestra del gioco da rimettere
        davanti, oppure None."""
        if davanti_gioco:
            self.gioco, self.perso_alle = davanti, 0
            return None
        if not self.gioco or not davanti or davanti == self.gioco:
            return None
        if not gioco_esiste:
            self.gioco = None
            return None
        if not self.perso_alle:
            if not cursore_sul_virtuale:
                self.gioco = None  # lasciato apposta: lo si riprende quando torna davanti
                return None
            self.perso_alle = ora
            return None
        if apertura:
            return None
        if pad_usato or (not pad_presente and not cursore_sul_virtuale):
            self.perso_alle = 0
            return self.gioco
        return None


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


class ContaUso(threading.Thread):
    """App più usate (uso_app.py, dal 2026-12-12): ogni 10 s la finestra in primo piano vale 10 s alla sua app, se
    qualcuno usa il PC (mouse o tastiera negli ultimi 5 minuti) o se è a schermo intero (giochi col controller,
    film). Le 4 app automatiche della fila del tablet si calcolano all'avvio del pannello, cioè a ogni accensione del
    PC («fai ricalcolare le app ogni volta che si accende il pc»), e poi restano ferme fino alla prossima: cambiano da
    sole solo se cambi le app fisse (per non tenere un doppione)."""
    PASSO = 10

    def __init__(self, srv):
        super().__init__(daemon=True, name="conta-uso")
        self.srv = srv
        self.uso = uso_app.Uso()
        self.calcolate = 0
        self.tentato = 0   # se il calcolo fallisce (PowerShell lento appena acceso il PC) si riprova dopo 5 minuti
        self._ric = (0, None)
        srv.app_auto = []
        srv.conta_uso = self

    def run(self):
        while True:
            try:
                if not self.calcolate and time.time() - self.tentato > 300:   # all'avvio, o app fisse cambiate
                    self.tentato = time.time()
                    self.ricalcola()
                self.passo()
            except Exception as e:
                log("app più usate:", repr(e))
            time.sleep(self.PASSO)

    def riconoscitore(self):
        if time.time() - self._ric[0] > 600:   # menu Start, Steam e Store si rileggono ogni 10 minuti
            start = elenco_app()
            self._ric = (time.time(), uso_app.Riconoscitore(uso_app.collegamenti(start), giochi_steam(), app_store()))
        return self._ric[1]

    def passo(self):
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return
        li = _LASTINPUTINFO(ctypes.sizeof(_LASTINPUTINFO), 0)
        fermo = (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000 if user32.GetLastInputInfo(ctypes.byref(li)) else 0
        if fermo > 300 and not self.schermo_intero(hwnd):
            return
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            exe = psutil.Process(pid.value).exe() if psutil else ""
        except (psutil.Error, ValueError, OSError):
            exe = ""
        if uso_app.ignorata(exe):
            return
        voce = self.riconoscitore().voce(exe, id_app(hwnd))
        if voce:
            self.uso.conta(voce, self.PASSO)

    @staticmethod
    def schermo_intero(hwnd):
        if user32.GetWindowLongW(hwnd, -16) & 0x00C00000 == 0x00C00000:  # WS_CAPTION
            return False
        r, m = RECT(), CustodeGioco.monitor_di(hwnd)
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        return bool(m) and (r.l, r.t, r.r, r.b) == m

    def ricalcola(self):
        cfg = self.srv.cfg
        escludi = [a["target"] for a in cfg["app"]] + [a["nome"] for a in cfg["app"]]
        quante = max(0, min(8, int(cfg.get("app_automatiche", uso_app.QUANTE))))
        nuove = uso_app.scegli(self.uso.classifica(), uso_app.leggi_userassist(), self.riconoscitore(), escludi,
                               quante) if quante else []
        if nuove != self.srv.app_auto:
            self.srv.app_auto = nuove
            log("app più usate:", ", ".join(a["nome"] for a in nuove) or "nessuna")
            estrai_icone([a["target"] for a in nuove], aspetta=False)
            self.srv.campionatore.config_cambiata()
        self.calcolate = time.time()


class CustodeGioco(threading.Thread):
    """Ridà il primo piano al gioco a schermo intero dopo un tocco sul secondo monitor (2026-11-15: in FC 27 un
    tocco sul tablet con Artemis toglieva i comandi al gioco e serviva Alt+Tab). Si spegne con
    "torna_al_gioco": false in config.json."""

    apertura_fino = 0  # apri_sul_monitor sta sistemando una finestra: non la si disturba

    def __init__(self, cfg):
        super().__init__(daemon=True)
        self.cfg = cfg
        self.decisione = DecisioneGioco()
        self.area, self.area_letta = None, 0

    def run(self):
        while True:
            time.sleep(0.15)
            try:
                self.passo()
            except Exception as e:
                log("custode del gioco:", repr(e))
                time.sleep(5)

    def passo(self):
        ora = time.time()
        if ora - self.area_letta > 2:
            self.area, self.area_letta = monitor_virtuale(lavoro=False), ora
        if not self.area or self.cfg.get("torna_al_gioco") is False:
            self.decisione.gioco = None
            return
        davanti = user32.GetForegroundWindow()
        p = wt.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        sul_virtuale = self.area[0] <= p.x < self.area[2] and self.area[1] <= p.y < self.area[3]
        gioco = self.decisione.gioco
        pad_presente, pad_usato = self.controller() if gioco and davanti != gioco else (False, False)
        da_ridare = self.decisione.passo(
            ora, davanti, bool(davanti) and self.a_schermo_intero(davanti),
            bool(gioco) and bool(user32.IsWindow(gioco)), sul_virtuale, ora < CustodeGioco.apertura_fino,
            pad_usato, pad_presente)
        if da_ridare:
            self.ridai(da_ridare)

    @staticmethod
    def controller():
        """(c'è un controller XInput, qualcosa è premuto adesso). Le levette contano oltre la zona morta, così una
        levetta che deriva non riporta il gioco davanti da sola."""
        presente = usato = False
        for i in range(4):
            s = _XINPUT_STATE()
            if _xinput is None or _xinput.XInputGetState(i, ctypes.byref(s)) != 0:
                continue
            presente = True
            g = s.Gamepad
            if (g.wButtons or g.bLeftTrigger > 40 or g.bRightTrigger > 40
                    or max(abs(g.sThumbLX), abs(g.sThumbLY), abs(g.sThumbRX), abs(g.sThumbRY)) > 12000):
                usato = True
        return presente, usato

    def a_schermo_intero(self, hwnd):
        """Finestra senza barra del titolo grande quanto il suo monitor, su uno schermo vero (non il desktop)."""
        if user32.GetWindowLongW(hwnd, -16) & 0x00C00000 == 0x00C00000:  # WS_CAPTION
            return False
        c = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, c, 64)
        if c.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return False
        r, m = RECT(), self.monitor_di(hwnd)
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        if not m or (r.l, r.t, r.r, r.b) != m:
            return False
        return m != self.area

    @staticmethod
    def monitor_di(hwnd):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(mi)
        if not user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi)):
            return None
        return (mi.rcMonitor.l, mi.rcMonitor.t, mi.rcMonitor.r, mi.rcMonitor.b)

    def ridai(self, gioco):
        if user32.IsIconic(gioco):
            user32.ShowWindow(gioco, 9)  # SW_RESTORE
        m = self.monitor_di(gioco)
        if m:
            user32.SetCursorPos((m[0] + m[2]) // 2, (m[1] + m[3]) // 2)
        riuscito = False
        for _ in range(3):  # 2026-11-15: un tentativo su due andava a vuoto
            riuscito = metti_davanti(gioco)
            if riuscito:
                break
            time.sleep(0.3)
        log("gioco rimesso in primo piano dopo un tocco sul secondo monitor",
            "(riuscito)" if riuscito else "(Windows non l'ha permesso)")


# ---------------------------------------------------------------- app moderne (Microsoft Store / MSIX)

_cache_store = {"t": 0, "app": []}


def app_store():
    """App del menu Start che non hanno un collegamento .lnk (es. Claude, WhatsApp): si aprono con shell:AppsFolder."""
    if time.time() - _cache_store["t"] < 600:
        return _cache_store["app"]
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                           capture_output=True, timeout=30, creationflags=SENZA_FINESTRA)
        voci = json.loads(r.stdout.decode("utf-8") or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        log("app store:", repr(e))
        voci = []
    app = []
    for v in voci if isinstance(voci, list) else [voci]:
        nome, aid = v.get("Name", ""), v.get("AppID", "")
        # gli AppID con percorso o URL sono già coperti dai collegamenti del menu Start
        if not nome or not aid or "\\" in aid or "/" in aid or any(s in nome.lower() for s in SCARTA):
            continue
        app.append({"nome": nome, "target": "shell:AppsFolder\\" + aid})
    _cache_store.update(t=time.time(), app=app)
    return app


# ---------------------------------------------------------------- server HTTP

TIPI = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml",
        ".woff2": "font/woff2", ".json": "application/json", ".jpg": "image/jpeg",
        ".webmanifest": "application/manifest+json"}


# rete_locale e TAILSCALE importati da http_comune


def indirizzi_del_pc():
    """Indirizzi IPv4 del PC in rete locale e su Tailscale (100.x), per l'app su iPhone."""
    import socket
    trovati = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in trovati and not ip.startswith("127.") and not ip.startswith("169.254."):
                trovati.append(ip)
    except OSError:
        pass
    return sorted(trovati, key=lambda ip: (not ip.startswith("192.168."), ip))


def schede_per_tablet(ip):
    """Le schede di rete del PC per il Wake-on-LAN del tablet; dal cavo USB (127.0.0.1) tutte quelle in rete."""
    try:
        locale = ipaddress.ip_address(ip).is_loopback if ip else True
    except ValueError:
        locale = True
    try:
        return [{k: v for k, v in s.items() if k in ("mac", "broadcast", "wifi")}
                for s in risveglio.schede_wol(None if locale else ip)]
    except Exception as e:   # mai bloccare abbinamento o pannello per questo
        log("schede per il risveglio non lette:", repr(e))
        return []


# rete_locale importata da http_comune


class Gestore(BaseHTTPRequestHandler):
    server_version = "Pannello/1"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # -- risposte
    def manda(self, codice, corpo=b"", tipo="application/json", extra=None):
        if isinstance(corpo, (dict, list)):
            corpo = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        elif isinstance(corpo, str):
            corpo = corpo.encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        intestazioni = {"Cache-Control": "no-store" if tipo == "application/json" else "no-cache"}
        intestazioni.update(extra or {})
        for k, v in intestazioni.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def livello(self, q):
        """'pc' con la chiave del companion (e solo dal PC stesso), 'tablet' con quella del pannello."""
        token = self.headers.get("X-Token") or (q.get("t") or [""])[0]
        cfg = self.server.cfg
        if token and secrets.compare_digest(token, cfg["token_pc"]) \
                and ipaddress.ip_address(self.client_address[0]).is_loopback:
            return "pc"
        if token and secrets.compare_digest(token, cfg["token"]):
            # primo tablet arrivato con la chiave: l'abbinamento si chiude. Non vale per le richieste di Jarvis e del
            # pannello stesso (urllib di Python dal PC, con la chiave del tablet): su un PC senza tablet lo davano per
            # abbinato al primo giro (visto il 2026-12-16) e Jarvis non passava a microfono e casse del PC.
            interna = ipaddress.ip_address(self.client_address[0]).is_loopback and \
                (self.headers.get("User-Agent") or "").startswith("Python-urllib")
            if not cfg.get("abbinato") and not interna:
                cfg["abbinato"] = True
                salva_config(cfg)
                Abbinamento.chiudi()
                log("tablet abbinato:", self.client_address[0])
            return "tablet"
        return None

    def inoltra_jarvis(self, metodo):
        """Le chiamate /jarvis/* passano a Jarvis (porta 47802): così il visore usa un indirizzo solo, anche in HTTPS
        (una pagina https non può chiamare un http). Gli eventi (text/event-stream) passano man mano che arrivano."""
        import http.client
        n = int(self.headers.get("Content-Length") or 0)
        if n > 8 * 2**20:
            return self.manda(413, {"errore": "richiesta troppo grande"})
        corpo = self.rfile.read(n) if n else None
        intestazioni = {k: self.headers[k] for k in ("X-Token", "Content-Type", "Range", "Accept") if self.headers.get(k)}
        intestazioni["X-Jarvis-Da"] = self.client_address[0]   # chi scrive: il telefono non fa parlare il tablet
        try:
            c = http.client.HTTPConnection("127.0.0.1", PORTA_JARVIS, timeout=900)
            c.request(metodo, self.path, body=corpo, headers=intestazioni)
            r = c.getresponse()
        except OSError:
            return self.manda(502, {"errore": "Jarvis non risponde"})
        # eventi e diretta dello schermo passano man mano che arrivano (non a blocchi da 64 KB)
        eventi = (r.getheader("Content-Type") or "").startswith(("text/event-stream", "application/x-jarvis-fotogrammi",
                                                                  "application/x-jarvis-audio"))
        try:
            self.send_response(r.status)
            for k in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Cache-Control"):
                if r.getheader(k):
                    self.send_header(k, r.getheader(k))
            if eventi or not r.getheader("Content-Length"):
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            while True:
                pezzo = r.read1(65536) if eventi else r.read(65536)
                if not pezzo:
                    break
                self.wfile.write(pezzo)
                if eventi:
                    self.wfile.flush()
        except (ConnectionError, OSError):
            self.close_connection = True
        finally:
            c.close()

    def configura(self, azione, dati):
        """Configurazione guidata (web/configura.html): installazioni in sottofondo e cervello locale."""
        installazioni = {"base": configura.installa_base, "avvio": configura.installa_avvio,
                         "jarvis": configura.installa_jarvis, "casa": configura.installa_casa,
                         "gesti": configura.installa_gesti, "llama": configura.installa_llama}
        if azione == "installa":
            cosa = str(dati.get("cosa", ""))
            if cosa not in installazioni:
                raise ValueError(f"niente da installare con il nome {cosa}")

            def fai(lavoro, f=installazioni[cosa]):
                f(lavoro)
                if cosa == "jarvis":
                    avvia_custode_jarvis(self.server.cfg, controlla=False)
                    self.server.jarvis = True
            return configura.avvia_lavoro(cosa, fai, log)
        if azione == "modello":                       # impostazioni del cervello locale
            return {"impostazioni": modello_locale.salva(dati), "stato": modello_locale.stato()}
        if azione == "modello/scarica":
            if dati.get("link"):
                repo, file = modello_locale.da_link(dati["link"])
            else:
                voce = next((m for m in modello_locale.CATALOGO if m["id"] == dati.get("id")), None)
                if not voce:
                    raise ValueError("modello sconosciuto")
                repo, file = voce["repo"], voce["file"]
            return configura.avvia_lavoro("modello-scarica", lambda l: configura.scarica_modello(l, repo, file), log)
        if azione == "modello/misura":               # quanta memoria vuole un link prima di scaricarlo
            repo, file = modello_locale.da_link(dati.get("link"))
            return modello_locale.misura(repo, file)
        if azione == "modello/importa":
            percorso = dati.get("percorso") or sfoglia("Modelli GGUF|*.gguf", "Scegli un modello .gguf")
            if not percorso:
                return {"annullato": True}
            nome = modello_locale.importa_modello(percorso)
            if modello_locale.carica().get("modo") in ("", "nessuno"):
                modello_locale.salva({"modo": "gestito"})
            return {"modello": nome, "stato": modello_locale.stato()}
        if azione == "modello/avvia":
            return configura.avvia_lavoro("modello", configura.avvia_modello, log)
        if azione == "modello/ferma":
            modello_locale.ferma()
            return {"stato": modello_locale.stato()}
        if azione == "modello/prova":
            def prova(lavoro):
                lavoro.scrivi("Mando una domanda al modello…")
                r = modello_locale.prova()
                lavoro.scrivi(f"Risposta in {r['secondi']} s: {r['testo'][:150]}")
            return configura.avvia_lavoro("modello", prova, log)
        if azione == "nascondi":                      # "Non mi serve" / "Mostra"
            nascosti = configura.nascondi(self.server.cfg, str(dati.get("id", "")), bool(dati.get("nascosto", True)))
            salva_config(self.server.cfg)
            return {"nascosti": nascosti}
        if azione == "jarvis":                        # microfono, casse, cervello: anche a Jarvis spento
            return configura.imposta_jarvis(dati, self.server.cfg["token_pc"], PORTA_JARVIS, jarvis_risponde())
        if azione == "jarvis/dispositivi":            # microfoni e casse del PC (da Jarvis, che ha sounddevice)
            import urllib.request
            q = urllib.request.Request(f"http://127.0.0.1:{PORTA_JARVIS}/jarvis/dispositivi",
                                       headers={"X-Token": self.server.cfg["token"]})
            try:
                with urllib.request.urlopen(q, timeout=10) as r:
                    return json.loads(r.read())
            except OSError:
                return {"ingressi": [], "uscite": [], "errore": "Jarvis è spento: si usano quelli predefiniti di Windows"}
        if azione == "python312":
            configura.installa_python312()
            return {"ok": True}
        if azione == "claude":
            if dati.get("azione") == "installa":
                configura.installa_claude()
            else:
                configura.accedi_claude()
            return {"ok": True}
        raise ValueError("azione sconosciuta")

    def casa(self):
        """Luci e TV via Alexa (casa.py): una sola per server, creata al primo uso."""
        c = getattr(self.server, "casa", None)
        if c is None:
            c = self.server.casa = casa_alexa.Casa(QUI, log)
        c.stanze = lambda: self.server.cfg.get("casa_stanze") or {}
        c.scene = lambda: self.server.cfg.get("casa_scene") or []
        return c

    def holodesk(self):
        """Orchestratore unificato Maverick + Turbo + Holo Desk + Face Lock (creato al primo uso)."""
        hd = getattr(self.server, "holodesk_mgr", None)
        if hd is None:
            from jarvis.holodesk import GestoreHoloDesk

            def _sync_modulo(chiave, valore):
                cfg = self.server.cfg
                if cfg.get("jarvis") is not False:
                    threading.Thread(
                        target=a_jarvis,
                        args=(cfg, "/jarvis/impostazioni", {chiave: valore}, "holodesk"),
                        daemon=True,
                    ).start()

            def _invia_comando(testo):
                cfg = self.server.cfg
                if cfg.get("jarvis") is False:
                    return {"ok": False, "errore": "Jarvis spento"}
                if not testo:           # voce «Jarvis» del menu a V: comincia ad ascoltare
                    return a_jarvis(cfg, "/jarvis/tocca", {}, "holodesk")
                threading.Thread(
                    target=a_jarvis,
                    args=(cfg, "/jarvis/scrivi", {"testo": testo, "destinazione": "maverick"}, "holodesk"),
                    daemon=True,
                ).start()
                return {"ok": True, "inviato": True, "testo": testo}

            hd = self.server.holodesk_mgr = GestoreHoloDesk(
                QUI / "jarvis-dati",
                callback_modulo=_sync_modulo,
                callback_comando=_invia_comando,
                usa_webcam_reale=True,
            )
            hd.webcam_nome = str(self.server.cfg.get("webcam_nome") or "")
            hd.citta_meteo = str(self.server.cfg.get("citta_meteo") or "Roma")
            threading.Thread(target=self._allinea_holodesk_a_jarvis, args=(hd,), daemon=True).start()
            threading.Thread(target=self._sorveglia_pilota, args=(hd,), daemon=True,
                             name="holodesk-pilota").start()
        return hd

    def _sorveglia_pilota(self, hd):
        """Mentre Maverick lavora le mani di Holo Desk si fermano: il cursore mosso dalla mano gli spostava clic,
        trascinamenti e scorrimenti («quando è attivo holo desk o touch os non funziona maverick», 2026-12-19)."""
        import urllib.request
        while True:
            if not hd.holodesk_attivo or self.server.cfg.get("jarvis") is False:
                hd.pilota_occupato = False
                time.sleep(1.0)
                continue
            try:
                r = urllib.request.Request(f"http://127.0.0.1:{PORTA_JARVIS}/jarvis/stato",
                                           headers={"X-Token": self.server.cfg["token"]})
                with urllib.request.urlopen(r, timeout=2) as risposta:
                    d = json.loads(risposta.read() or b"{}")
                hd.pilota_occupato = bool((d.get("pilota") or {}).get("occupato"))
                imp = d.get("impostazioni") or {}
                if "pilota_attivo" in imp:          # Maverick acceso/spento da Jarvis, dal tablet o dall'app
                    hd.maverick_attivo = bool(imp["pilota_attivo"])
            except (OSError, ValueError):
                hd.pilota_occupato = False
            time.sleep(0.4)

    def _allinea_holodesk_a_jarvis(self, hd):
        """Maverick e Turbo di Holo Desk partivano sempre «Maverick acceso, Turbo spento», anche con il pilota spento
        in Jarvis: si leggono le impostazioni vere (pilota_attivo, turbo) una volta, alla creazione."""
        cfg = self.server.cfg
        if cfg.get("jarvis") is False:
            return
        import urllib.request
        try:
            r = urllib.request.Request(f"http://127.0.0.1:{PORTA_JARVIS}/jarvis/stato",
                                       headers={"X-Token": cfg["token"]})
            with urllib.request.urlopen(r, timeout=5) as risposta:
                imp = (json.loads(risposta.read() or b"{}").get("impostazioni") or {})
        except (OSError, ValueError):
            return
        with hd._blocco:
            if "pilota_attivo" in imp:
                hd.maverick_attivo = bool(imp["pilota_attivo"])
            if "turbo" in imp:
                hd.turbo = bool(imp["turbo"]) and hd.maverick_attivo

    def compiti_mgr(self):
        """Gestore compiti in background e ricerca profonda (creato al primo uso)."""
        cm = getattr(self.server, "compiti_obj", None)
        if cm is None:
            from jarvis.compiti import GestoreCompiti

            def _esegui(compito, bandiere, gestore):
                # Prima era un segnaposto (scriveva solo «Analisi richiesta: …»). Ora il compito va all'esecutore di
                # Jarvis (Claude Code), in coda o in parallelo se è già al lavoro: il risultato arriva nella chat.
                testo = str(compito.get("richiesta", "")).strip()
                if bandiere.get("ferma"):
                    return "Compito fermato dall'utente."
                cfg = self.server.cfg
                if cfg.get("jarvis") is False:
                    raise RuntimeError("Jarvis è spento: il compito resta da fare")
                agente = cm.agenti.get(compito.get("agente") or "generale")
                istruzioni = (agente.istruzioni if agente else "").strip()
                richiesta = (f"[Compito in background dalla scheda Compiti, agente «{compito.get('agente')}»] {testo}"
                             + (f"\n{istruzioni}" if istruzioni else ""))
                import urllib.request
                r = urllib.request.Request(
                    f"http://127.0.0.1:{PORTA_JARVIS}/jarvis/scrivi", method="POST",
                    data=json.dumps({"testo": richiesta[:2000], "destinazione": "esecutore"}).encode("utf-8"),
                    headers={"X-Token": cfg["token"], "Content-Type": "application/json"})
                with urllib.request.urlopen(r, timeout=15) as risposta:
                    esito_j = json.loads(risposta.read() or b"{}")
                if not esito_j.get("ok"):
                    raise RuntimeError("Jarvis non ha preso il compito")
                gestore.aggiorna_checkpoint(compito["id"], {"fase": "affidato"}, passo=1,
                                            riassunto="Affidato all'esecutore di Jarvis")
                return ("Affidato all'esecutore di Jarvis: il risultato arriva nella chat di Jarvis "
                        "(e a voce, se Jarvis sta parlando).")

            cm = self.server.compiti_obj = GestoreCompiti(QUI / "jarvis-dati", esegui_fn=_esegui)
        return cm

    def manda_mjpeg_holodesk(self):
        """Stream MJPEG locale della webcam di Holo Desk (solo dal PC)."""
        hd = self.holodesk()
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        ultimo_ts = 0.0
        try:
            while hd.holodesk_attivo:
                jpg = hd.frame_jpeg()
                if jpg and hd.ultimo_frame_ts != ultimo_ts:
                    ultimo_ts = hd.ultimo_frame_ts
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                     + str(len(jpg)).encode("ascii") + b"\r\n\r\n" + jpg + b"\r\n")
                    self.wfile.flush()
                else:
                    time.sleep(0.03)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def manda_sse_holodesk(self):
        """Stream SSE: le mani a ogni fotogramma della webcam (pacchetto corto), lo stato intero due volte al secondo."""
        hd = self.holodesk()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            fine, intero, giro = time.monotonic() + 900, 0.0, 0      # 15 minuti al massimo: il client riconnette da solo
            while time.monotonic() < fine:
                giro = hd.attendi_mani(giro, 0.25 if hd.holodesk_attivo else 0.5)
                if time.monotonic() - intero < 0.5:
                    if hd.holodesk_attivo:
                        self.wfile.write(b"data: " + json.dumps(hd.stato_mani(), ensure_ascii=False,
                                                                default=float).encode("utf-8") + b"\n\n")
                        self.wfile.flush()
                    continue
                intero = time.monotonic()
                camp = getattr(self.server, "campionatore", None)
                tel = dict(getattr(camp, "ultima", None) or {})
                pacchetto = hd.stato()
                pacchetto["telemetria"] = tel
                # default=float: un numero numpy rimasto nello stato non deve più chiudere il flusso della pagina
                self.wfile.write(b"data: " + json.dumps(pacchetto, ensure_ascii=False, default=float).encode("utf-8")
                                 + b"\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def do_OPTIONS(self):
        if self.path.startswith("/jarvis/"):
            return self.inoltra_jarvis("OPTIONS")
        self.manda(204)

    def corpo_json(self, limite=64 * 1024):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limite:
            raise ValueError("richiesta troppo grande")
        return json.loads(self.rfile.read(n) or b"{}")

    # -- GET
    def do_GET(self):
        if not rete_locale(self.client_address[0]):
            return self.manda(403, {"errore": "solo rete locale"})
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path.startswith("/jarvis/"):
            return self.inoltra_jarvis("GET")
        if u.path == "/lingua.json":   # la lingua scelta, per tutte le pagine (web/lingue.js): niente di riservato
            return self.manda(200, {"lingua": lingue.lingua(), "lingue": lingue.elenco()})
        if not u.path.startswith("/api/"):
            return self.statico(u.path, q)
        if u.path == "/api/abbina":
            # tablet collegato via USB (adb reverse: arriva da 127.0.0.1) mentre l'abbinamento è aperto
            if not ipaddress.ip_address(self.client_address[0]).is_loopback or not Abbinamento.aperto():
                return self.manda(403, {"errore": "abbinamento chiuso: aprilo dalle impostazioni sul PC"})
            return self.manda(200, Abbinamento.risposta(self.server.cfg, con_chiave=True))
        if u.path == "/api/xr/abbina":
            return self.manda(200, AbbinaVisore.esito(self.server.cfg, (q.get("id") or [""])[0], self.client_address[0]))
        if u.path in ("/api/abbina/rete", "/api/abbina/conferma"):
            if not getattr(self.server, "xr", False) or not XR["impronta"]:
                return self.manda(404, {"errore": "solo in HTTPS"})
            if u.path == "/api/abbina/rete":
                return self.manda(200, Abbinamento.esito_tls(self.server.cfg, (q.get("id") or [""])[0],
                                                             self.client_address[0]))
            nonce = (q.get("n") or [""])[0]
            if not Abbinamento.nonce_valido(nonce):
                return self.manda(400, {"errore": "nonce non valido"})
            import xr_https
            return self.manda(200, {"firma": xr_https.firma_conferma(self.server.cfg["token"], nonce, XR["impronta"])})
        livello = self.livello(q)
        if not livello:
            return self.manda(401, {"errore": "token mancante o sbagliato"})
        cfg = self.server.cfg
        if u.path == "/api/stato":
            return self.manda(200, self.server.campionatore.ultima or {})
        if u.path == "/api/gioco/ultimo":
            c = self.server.campionatore
            return self.manda(200, {"ultimo": c.gioco.ultimo or (c.storico.ultima if c.storico else None)})
        if livello == "pc" and u.path == "/api/pc/automazioni":
            c = self.server.campionatore
            return self.manda(200, {"automazioni": cfg.get("automazioni") or [],
                                    "profili_gioco": cfg.get("profili_gioco") or [],
                                    "tablet_gioco": cfg.get("tablet_gioco") is not False,
                                    "registro": (c.automi.registro if c.automi else [])[::-1],
                                    "storico": c.storico.per_pagina() if c.storico else None})
        if livello == "pc" and u.path == "/api/pc/gioco/confronto":
            st = self.server.campionatore.storico
            try:
                return self.manda(200, {"giochi": st.confronto(float((q.get("t") or ["0"])[0])) if st else []})
            except ValueError as e:
                return self.manda(400, {"errore": str(e)})
        if u.path == "/api/flusso":
            return self.flusso(self.headers.get("X-Token") or (q.get("t") or [""])[0], livello)
        if u.path == "/api/abitudini":
            return self.manda(200, self.proposte_abitudini())
        if u.path == "/api/config":
            return self.manda(200, {"app": cfg["app"], "scorciatoie": cfg["scorciatoie"],
                                    "profili_gioco": cfg.get("profili_gioco") or [],
                                    "tablet_gioco": cfg.get("tablet_gioco") is not False,
                                    "app_auto": getattr(self.server, "app_auto", []),
                                    "monitor": bool(cfg.get("monitor")),
                                    "monitor_app": cfg.get("monitor_app", []),
                                    "jarvis": {"porta": PORTA_JARVIS, "installato": self.server.jarvis},
                                    "wol": schede_per_tablet(self.client_address[0]),
                                    "casa": self.casa().per_pannello(cfg),
                                    "versione": self.server.campionatore.versione_config})
        if u.path == "/api/audio":
            try:
                return self.manda(200, audio_pc.stato(cfg.get("audio_nomi")))
            except ValueError as e:
                return self.manda(503, {"errore": str(e)})
        if u.path == "/api/elenco-app":
            return self.manda(200, catalogo())
        if u.path == "/api/casa/luci":
            try:
                return self.manda(200, self.casa().luci(aggiorna=(q.get("aggiorna") or [""])[0] == "1"))
            except ValueError as e:
                return self.manda(503, {"errore": str(e)})
        if u.path == "/api/casa":
            s = self.casa().stato(aggiorna=livello == "pc" and (q.get("aggiorna") or [""])[0] == "1")
            return self.manda(200, dict(s, pulsanti=casa_alexa.pulsanti(cfg)))
        if livello == "pc" and u.path == "/api/pc/risveglio":
            schede = risveglio.schede_wol()
            return self.manda(200, {"schede": schede, "diagnosi": risveglio.diagnosi(schede)})
        if u.path == "/api/icona":
            return self.icona((q.get("target") or [""])[0])
        if u.path == "/api/sentinella":
            s = self.server.sentinella
            try:
                quanti = max(1, min(200, int((q.get("quanti") or ["60"])[0])))
            except ValueError:
                quanti = 60
            ric = getattr(self.server, "riconosci", None)
            return self.manda(200, {"imp": s.impostazioni(), "tablet": s.stato_tablet(), "non_visti": s.non_visti,
                                    "riconoscimento": ric.stato() if ric else None,
                                    "eventi": s.elenco(quanti)})
        if u.path == "/api/gesti":
            return self.manda(200, self.server.gesti.stato())
        if u.path == "/api/ultron":
            g = self.server.gesti
            return self.manda(200, {"attiva": g.ultron(), "errore": g.errore, "installa": gesti_mano.INSTALLA,
                                    "ultimo_fotogramma": g.stato()["ultimo_fotogramma"]})
        if u.path == "/api/ultron/fotogramma" and ipaddress.ip_address(self.client_address[0]).is_loopback:
            # "Jarvis, cosa vedi?" col modello locale: l'ultimo fotogramma in memoria, solo per Jarvis sul PC
            f = self.server.gesti.ultimo_jpeg
            if not f:
                return self.manda(404, {"errore": "nessun fotogramma"})
            return self.manda(200, f[0], "image/jpeg", {"X-Rotazione": str(int(f[1]) % 360)})
        if u.path == "/api/sentinella/diretta":
            jpeg, perche = self.server.sentinella.diretta(self.client_address[0])
            if jpeg:
                return self.manda(200, jpeg, "image/jpeg", {"Cache-Control": "no-store"})
            return self.manda(503, {"errore": perche})
        if u.path == "/api/sentinella/file":
            f = self.server.sentinella.file((q.get("id") or [""])[0], (q.get("nome") or [""])[0])
            if not f:
                return self.manda(404, {"errore": "file non trovato"})
            tipo = {".wav": "audio/wav", ".mp4": "video/mp4"}.get(f.suffix, "image/jpeg")
            dati = f.read_bytes()
            extra = {"Cache-Control": "private, max-age=86400", "Accept-Ranges": "bytes"}
            pezzo = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
            if pezzo and (pezzo[1] or pezzo[2]):   # i lettori video chiedono il file a pezzi (per saltare)
                if pezzo[1]:
                    da, a = int(pezzo[1]), int(pezzo[2]) if pezzo[2] else len(dati) - 1
                else:
                    da, a = max(0, len(dati) - int(pezzo[2])), len(dati) - 1
                a = min(a, len(dati) - 1)
                if da > a:
                    return self.manda(416, b"", tipo, {"Content-Range": f"bytes */{len(dati)}"})
                extra["Content-Range"] = f"bytes {da}-{a}/{len(dati)}"
                return self.manda(206, dati[da:a + 1], tipo, extra)
            return self.manda(200, dati, tipo, extra)
        if livello == "pc" and u.path == "/api/pc/configura":
            ora = time.time()
            ip = [i for i, t in self.server.tablet.items() if ora - t < 30]
            amb = rileva.ambiente(modello_locale.gpu())
            camp = getattr(self.server, "campionatore", None)
            controlli = configura.controlli(cfg, jarvis_risponde, len(ip), ultima=getattr(camp, "ultima", None),
                                            tablet_ip=ip, carica_stato=getattr(LIMITATORE.get("l"), "stato", None),
                                            ambiente=amb)
            return self.manda(200, {"controlli": controlli, "ambiente": amb,
                                    "modello": modello_locale.stato(), "lavori": configura.lavori(),
                                    "abbinamento": Abbinamento.secondi_rimasti(),
                                    "richieste_tablet": Abbinamento.in_attesa(), "porta_jarvis": PORTA_JARVIS})
        if livello == "pc" and u.path == "/api/pc/configura/lavori":
            return self.manda(200, {"lavori": configura.lavori()})
        # ── Nuove API unificate: Holo Desk, Webcam, Audio, Meteo, Finestre, Compiti, Face Lock, Moduli ──
        if u.path == "/api/holodesk/stato":
            return self.manda(200, dict(self.holodesk().stato(), jarvis_chiuso=jarvis_chiuso_dall_utente()))
        if livello == "pc" and u.path == "/api/holodesk/video":
            return self.manda_mjpeg_holodesk()
        if livello == "pc" and u.path == "/api/holodesk/eventi":
            return self.manda_sse_holodesk()
        if livello == "pc" and u.path == "/api/holodesk/file":
            percorso = (q.get("percorso") or ["desktop"])[0]
            return self.manda(200, self.holodesk().elenca_file(percorso))
        # Holo Start: il sistema operativo dentro Holo Desk, a riquadri grandi per mani e tocco (solo dal PC)
        if livello == "pc" and u.path.startswith("/api/holodesk/sistema/"):
            from jarvis import holodesk_sistema as hs
            cosa = u.path.rsplit("/", 1)[-1]
            if cosa == "app":
                return self.manda(200, {"app": [{"id": a["id"], "nome": a["nome"]} for a in hs.elenca_app()]})
            if cosa == "finestre":
                return self.manda(200, {"finestre": hs.finestre()})
            if cosa == "rapide":
                return self.manda(200, hs.rapide())
            if cosa == "icona":
                app_id, hwnd = (q.get("app") or [""])[0], (q.get("hwnd") or [""])[0]
                png = hs.icona_app(app_id) if app_id else (hs.icona_finestra(int(hwnd)) if hwnd.isdigit() else None)
                if not png:
                    return self.manda(404, {"ok": False})
                return self.manda(200, png, "image/png", {"Cache-Control": "max-age=3600"})
            return self.manda(404, {"ok": False})
        if u.path == "/api/webcam":
            import webcam as wc_mod
            return self.manda(200, {"webcam": wc_mod.elenca_webcam(), "occupata_da": wc_mod.occupata_da(),
                                    "scelta": str(cfg.get("webcam_nome") or "")})
        if u.path == "/api/audio-dispositivi":
            from jarvis import dispositivi_audio
            return self.manda(200, dispositivi_audio.elenca(aggiorna=bool((q.get("aggiorna") or [""])[0])))
        if u.path == "/api/meteo":
            citta = (q.get("citta") or [self.holodesk().citta_meteo])[0]
            forza = bool((q.get("forza") or [""])[0])
            return self.manda(200, self.holodesk().meteo.previsione(citta, forza=forza))
        if livello == "pc" and u.path == "/api/finestre":
            from jarvis import finestre as fin_mod
            return self.manda(200, {"finestre": fin_mod.elenca_finestre(escludi_proprie=True),
                                    "monitor": len(fin_mod.monitor_aree())})
        if u.path == "/api/compiti":
            cm = self.compiti_mgr()
            return self.manda(200, {"compiti": cm.elenca(),
                                    "agenti": [{"nome": a.nome, "titolo": a.titolo, "descrizione": a.descrizione,
                                                "modalita": a.modalita} for a in cm.agenti.values()]})
        if u.path == "/api/facelock/stato":
            return self.manda(200, self.holodesk().facelock.stato())
        if u.path == "/api/moduli":
            hd = self.holodesk()
            st = hd.stato()
            return self.manda(200, {"moduli": st["moduli"], "stato": st,
                                    "webcam_scelta": str(cfg.get("webcam_nome") or ""),
                                    "ore_silenzio": cfg.get("ore_silenzio") or {"attive": False, "da": "23:00", "a": "07:00"},
                                    "citta_meteo": hd.citta_meteo})
        if livello == "pc" and u.path == "/api/pc/stato":
            ora = time.time()
            return self.manda(200, {"tablet": [{"ip": ip, "secondi_fa": round(ora - t)}
                                               for ip, t in self.server.tablet.items() if ora - t < 30],
                                    "porta": PORTA, "abbinamento": Abbinamento.secondi_rimasti(),
                                    "richieste_tablet": Abbinamento.in_attesa(),
                                    # per l'app Jarvis su iPhone e Apple Watch (solo dal PC stesso)
                                    "app_jarvis": {"indirizzi": indirizzi_del_pc(), "chiave": cfg["token"],
                                                   "cartella": str(WEB.resolve().parent),
                                                   "xr": dict(XR, richieste=AbbinaVisore.in_attesa())}})
        return self.manda(404, {"errore": "non trovato"})

    def icona(self, target):
        cfg = self.server.cfg
        noti = {a["target"] for a in cfg["app"] + cfg.get("monitor_app", []) + getattr(self.server, "app_auto", [])} \
            | {a["target"] for a in catalogo()}
        if target not in noti:
            return self.manda(404, {"errore": "icona sconosciuta"})
        if target.startswith("playnite://playnite/start/"):
            g = next((x for x in giochi_playnite() if x["target"] == target), None)
            f = Path(g["icona"]) if g and g.get("icona") else None
            if f and f.is_file() and f.suffix.lower() in (".png", ".jpg", ".jpeg", ".ico", ".webp"):
                tipi = {".png": "image/png", ".ico": "image/x-icon", ".webp": "image/webp"}
                return self.manda(200, f.read_bytes(), tipi.get(f.suffix.lower(), "image/jpeg"),
                                  {"Cache-Control": "max-age=86400"})
            return self.manda(404, {"errore": "icona non disponibile"})
        if target.startswith("steam://rungameid/"):
            f = immagine_steam(target)
            if f:
                return self.manda(200, f.read_bytes(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            return self.manda(404, {"errore": "icona non disponibile"})
        f = file_icona(target)
        if not f.exists():
            estrai_icone([target], aspetta=False)
        if not f.exists():
            return self.manda(404, {"errore": "icona non disponibile"})
        return self.manda(200, f.read_bytes(), "image/png", {"Cache-Control": "max-age=86400"})

    def statico(self, percorso, q=None):
        pagine = {"/": "index.html", "": "index.html", "/impostazioni": "impostazioni.html", "/xr": "xr.html",
                  "/configura": "configura.html", "/app": "app.html",
                  "/holodesk": "holodesk.html", "/moduli": "moduli.html",
                  "/automazioni": "automazioni.html"}
        # server HTTPS: l'indirizzo nudo apre Jarvis XR (il visore), "/?t=…&tablet=1" il pannello del tablet in Wi-Fi
        if getattr(self.server, "xr", False) and not (q or {}).get("tablet"):
            pagine.update({"/": "xr.html", "": "xr.html"})
        nome = pagine.get(percorso, percorso.lstrip("/"))
        radice, tipi = WEB, TIPI
        if nome.startswith("foto/"):       # le stesse foto e clip della pagina della repo (docs/), solo immagini
            radice, nome = WEB.parent / "docs", nome[5:]
            tipi = {".png": "image/png", ".gif": "image/gif", ".jpg": "image/jpeg"}
            if Path(nome).suffix.lower() not in tipi:
                return self.manda(404, "non trovato", "text/plain")
        f = (radice / nome).resolve()
        if radice.resolve() not in f.parents or not f.is_file():
            return self.manda(404, "non trovato", "text/plain")
        self.manda(200, f.read_bytes(), tipi.get(f.suffix.lower(), "application/octet-stream"))

    def flusso(self, token="", livello="tablet"):
        """Server-Sent Events: una lettura al secondo, finché il tablet resta collegato (e la sua chiave vale: dopo
        "Nuova chiave" il flusso si chiude e il tablet, rifiutato al giro dopo, si riabbina)."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        c = self.server.campionatore
        ip = self.client_address[0]
        ultima_t = None
        cfg = self.server.cfg
        self.close_connection = True   # finito il flusso si chiude anche la connessione (il tablet se ne accorge subito)
        try:
            while True:
                if livello == "tablet" and not secrets.compare_digest(token, cfg["token"]):
                    break
                with c.cond:
                    c.cond.wait_for(lambda: c.ultima is not None and c.ultima.get("t") != ultima_t, timeout=15)
                    dati = c.ultima
                if dati is None or dati.get("t") == ultima_t:
                    self.wfile.write(b": ping\n\n")
                else:
                    ultima_t = dati.get("t")
                    self.wfile.write(b"data: " + json.dumps(dati, ensure_ascii=False).encode("utf-8") + b"\n\n")
                self.wfile.flush()
                self.server.tablet[ip] = time.time()
        except (ConnectionError, OSError):
            pass

    # -- POST
    def scarta_corpo(self, limite=4 * 1024 * 1024):
        """Il corpo di una richiesta respinta prima di leggerlo si legge e si butta. Lasciato nel socket, alla
        chiusura Windows manda un reset e il client vede «connessione interrotta» invece della risposta (visto nei
        test: un fotogramma con il token sbagliato a volte non riceveva il 401)."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if 0 < n <= limite:
            self.rfile.read(n)
        elif n:
            self.close_connection = True

    def do_POST(self):
        if not rete_locale(self.client_address[0]):
            self.scarta_corpo()
            return self.manda(403, {"errore": "solo rete locale"})
        u = urlparse(self.path)
        if u.path.startswith("/jarvis/"):
            return self.inoltra_jarvis("POST")
        if u.path == "/api/xr/abbina":
            try:
                r = AbbinaVisore.nuova(self.server.cfg, self.client_address[0])
            except PermissionError as e:
                return self.manda(429, {"errore": str(e)})
            return self.manda(200, {"id": r["id"], "codice": r["codice"]})
        if u.path == "/api/abbina/rete":
            if not getattr(self.server, "xr", False) or not XR["impronta"]:
                return self.manda(404, {"errore": "solo in HTTPS"})
            try:
                dati = self.corpo_json()
                r = Abbinamento.richiesta_tls(self.client_address[0], str(dati.get("nonce", "")),
                                              str(dati.get("nome", "")))
            except ValueError as e:
                return self.manda(400, {"errore": str(e)})
            except PermissionError as e:
                return self.manda(403, {"errore": str(e)})
            return self.manda(200, {"id": r["id"], "stato": r["stato"]})
        q = parse_qs(u.query)
        livello = self.livello(q)
        if not livello:
            self.scarta_corpo()
            return self.manda(401, {"errore": "token mancante o sbagliato"})
        if u.path == "/api/sentinella/file":
            return self.file_sentinella(q)
        if u.path == "/api/sentinella/diretta":
            return self.diretta_sentinella()
        if u.path == "/api/gesti/fotogramma":
            return self.fotogramma_gesti(q)
        try:
            limite = 8 * 1024 * 1024 if (livello == "pc" and u.path == "/api/pc/backup/importa") else 64 * 1024
            dati = self.corpo_json(limite)
            if u.path == "/api/azione":
                return self.manda(200, self.azione(dati))
            if livello == "pc" and u.path == "/api/xr/consenti":
                deciso = AbbinaVisore.decidi(str(dati.get("id", "")), bool(dati.get("ok")))
                if deciso:
                    AbbinaVisore.chiudi_domanda(self.server.cfg)
                return self.manda(200, {"ok": deciso})
            if u.path == "/api/config":
                return self.manda(200, self.aggiorna_config(dati, livello))
            if livello == "pc" and u.path == "/api/pc/automazioni":
                return self.manda(200, self.salva_automazioni(dati))
            if livello == "pc" and u.path == "/api/pc/automazioni/prova":
                testo = str(dati.get("azione") or "")
                passi_automazione(testo)
                threading.Thread(target=prova_automazione, args=(self.server.cfg, self.casa, testo), daemon=True).start()
                return self.manda(200, {"ok": True})
            if livello == "pc" and u.path == "/api/pc/gioco/segno":
                st = self.server.campionatore.storico
                if not st:
                    raise ValueError("storico non disponibile")
                if dati.get("togli"):
                    st.togli_segno(float(dati["togli"]))
                else:
                    st.segna(dati.get("testo"))
                return self.manda(200, {"storico": st.per_pagina()})
            if u.path == "/api/audio":   # dal tablet o da Jarvis: uscita, volume e muto di un'app o di tutto il PC
                return self.manda(200, audio_pc.comanda(dati, self.server.cfg.get("audio_nomi")))
            if livello == "pc" and u.path == "/api/pc/audio/nomi":
                self.server.cfg["audio_nomi"] = audio_pc.pulisci_nomi(dati.get("nomi"))
                salva_config(self.server.cfg)
                return self.manda(200, {"nomi": self.server.cfg["audio_nomi"]})
            if u.path == "/api/abitudini/accetta":
                return self.manda(200, self.accetta_abitudine(dati, livello))
            if u.path == "/api/abitudini/rifiuta":
                self.server.abitudini.rifiuta(str(dati.get("testo", "")))
                return self.manda(200, {"ok": True})
            if u.path == "/api/casa":   # dal tablet, da Jarvis o dalle impostazioni: un comando ad Alexa
                return self.manda(200, self.comando_casa(dati))
            if u.path == "/api/casa/luci":   # dal tablet: accendi, spegni, luminosità
                return self.manda(200, self.casa().cambia_luci(dati.get("luci")))
            if u.path == "/api/casa/scena":
                return self.manda(200, self.scena_casa(dati))
            if livello == "pc" and u.path == "/api/pc/casa/stanze":
                self.server.cfg["casa_stanze"] = casa_alexa.stanze_valide(dati.get("stanze"))
                salva_config(self.server.cfg)
                return self.manda(200, self.casa().luci())
            if u.path == "/api/casa/azione":   # liste, sveglie, sensori, annunci, routine, musica (casa.py)
                return self.manda(200, self.casa().azione(dati))
            if livello == "pc" and u.path == "/api/pc/casa/accedi":
                return self.manda(200, self.casa().accedi(dati.get("email"), dati.get("password"), dati.get("codice")))
            if livello == "pc" and u.path == "/api/pc/casa/codice":   # il codice arrivato per SMS o email
                return self.manda(200, self.casa().accedi_codice(dati.get("codice")))
            if livello == "pc" and u.path == "/api/pc/casa/esci":
                return self.manda(200, self.casa().esci())
            if livello == "pc" and u.path == "/api/pc/casa/dispositivo":
                return self.manda(200, self.casa().scegli_dispositivo(dati.get("nome")))
            if livello == "pc" and u.path == "/api/pc/sentinella/riconoscimento":   # scarica il modello (3,8 MB)
                return self.manda(200, self.server.riconosci.installa())
            if u.path.startswith("/api/sentinella/"):
                return self.api_sentinella(u.path, dati)
            if u.path == "/api/ultron":   # da Jarvis ("attiva modalità Ultron") o dalle impostazioni
                attiva = self.server.gesti.imposta_ultron(bool(dati.get("attiva")))
                self.server.campionatore.sentinella_cambiata()   # al tablet subito: telecamera accesa o spenta
                cfg = self.server.cfg
                if cfg.get("jarvis") is not False:
                    threading.Thread(target=a_jarvis, args=(cfg, "/jarvis/ultron/stato", {"attiva": attiva}, "ultron"),
                                     daemon=True).start()
                ora = time.time()
                collegati = [ip for ip, t in self.server.tablet.items() if ora - t < 30]
                return self.manda(200, {"attiva": attiva, "tablet_collegato": bool(collegati),
                                        "sentinella": bool((self.server.sentinella.stato_tablet() or {}).get("attiva")),
                                        "errore": self.server.gesti.errore})
            if u.path == "/api/gesti/impostazioni":   # dalle impostazioni o dal tablet
                imp = self.server.gesti.cambia_impostazioni(dati)
                self.server.campionatore.sentinella_cambiata()   # al tablet subito: telecamera accesa o spenta
                return self.manda(200, {"imp": imp})
            if livello == "pc" and u.path.startswith("/api/pc/configura/"):
                return self.manda(200, self.configura(u.path.rsplit("/configura/", 1)[1], dati))
            if livello == "pc" and u.path == "/api/pc/lingua":   # dalle impostazioni o dalla configurazione guidata
                scelta = dati.get("lingua")
                if scelta not in lingue.LINGUE:
                    return self.manda(400, {"errore": "lingua non prevista"})
                self.server.cfg["lingua"] = scelta
                salva_config(self.server.cfg)
                return self.manda(200, {"lingua": scelta})
            if livello == "pc" and u.path == "/api/pc/abbina":
                Abbinamento.apri()
                return self.manda(200, {"abbinamento": Abbinamento.secondi_rimasti()})
            if livello == "pc" and u.path == "/api/pc/chiave/nuova":
                nuova_chiave(self.server.cfg)
                return self.manda(200, {"abbinamento": Abbinamento.secondi_rimasti()})
            if livello == "pc" and u.path == "/api/pc/abbina/consenti":   # tablet in Wi-Fi: Consenti / Rifiuta
                if not Abbinamento.decidi(str(dati.get("ip", "")), bool(dati.get("ok")), dati.get("codice")):
                    return self.manda(409, {"errore": "la richiesta non c'è più: riapri l'app sul tablet"})
                return self.manda(200, {"richieste_tablet": Abbinamento.in_attesa()})
            if livello == "pc" and u.path == "/api/pc/sfoglia":
                return self.manda(200, {"percorso": sfoglia()})
            if livello == "pc" and u.path == "/api/pc/prova":
                testo = sequenze.normalizza(dati.get("tasti", ""))
                sequenze.leggi(testo, leggi_tasti, casa_alexa.pulisci_comando)   # gli errori subito, alla pagina

                def prova():
                    try:
                        self.esegui_sequenza(testo)
                    except ValueError as e:
                        log("prova della scorciatoia:", e)
                threading.Timer(3, prova).start()
                return self.manda(200, {"ok": True})
            if livello == "pc" and u.path == "/api/pc/backup/esporta":
                inv = backup.esporta(QUI, str(dati.get("password") or ""), bool(dati.get("includi_segreti", False)))
                return self.manda(200, {"backup": inv})
            if livello == "pc" and u.path == "/api/pc/backup/importa":
                esito = backup.importa(QUI, dati.get("backup"), str(dati.get("password") or ""),
                                       bool(dati.get("includi_segreti", False)))
                nuova_cfg = carica_config()
                self.server.cfg.clear()
                self.server.cfg.update(nuova_cfg)
                self.server.campionatore.config_cambiata()
                log("backup ripristinato:", ", ".join(esito["ripristinati"]))
                return self.manda(200, esito)
            # ── POST unificate: Holo Desk, Webcam, Audio, Finestre, Compiti, Face Lock, Ore di silenzio ──
            if (livello == "pc" and u.path == "/api/pc/riavvia-pannello"
                    and ipaddress.ip_address(self.client_address[0]).is_loopback):
                # dal 2026-12-20 il pannello gira da amministratore (per toccare con le mani anche le app elevate): da
                # una shell normale non si può più fermare. Esce da solo con codice 3 e avvia-pannello.vbs, elevato
                # anche lui, lo fa ripartire dopo 5 s col codice nuovo. Solo dal PC stesso.
                log("riavvio del pannello chiesto dal PC")
                self.manda(200, {"ok": True, "riavvio": True})
                threading.Timer(0.5, lambda: os._exit(3)).start()
                return
            if livello == "pc" and u.path == "/api/holodesk/azione":
                # solo dal PC: accende webcam, mouse con le mani, Touch OS e manda comandi a Maverick (con la chiave
                # del tablet, che sul PC di casa è ancora quella dei test, sarebbe un telecomando per chiunque in rete)
                hd = self.holodesk()
                az = str(dati.get("azione") or "").lower()
                if az == "avvia":
                    return self.manda(200, hd.avvia_holodesk(demo=bool(dati.get("demo", False))))
                if az == "ferma":
                    return self.manda(200, hd.ferma_holodesk())
                if az == "webcam":
                    nome = str(dati.get("nome") or "").strip()
                    hd.webcam_nome = nome
                    self.server.cfg["webcam_nome"] = nome
                    salva_config(self.server.cfg)
                    return self.manda(200, {"ok": True, "webcam_nome": nome})
                if az == "citta_meteo":
                    citta = str(dati.get("citta") or "Roma").strip()
                    hd.citta_meteo = citta
                    self.server.cfg["citta_meteo"] = citta
                    salva_config(self.server.cfg)
                    return self.manda(200, {"ok": True, "citta_meteo": citta})
                return self.manda(200, hd.esegui_azione(dati))
            if livello == "pc" and u.path == "/api/holodesk/sistema/azione":
                from jarvis import holodesk_sistema as hs
                tipo = str(dati.get("tipo") or "")
                ok, extra = False, {}
                if tipo == "app":
                    ok = hs.avvia_app(str(dati.get("id") or ""))
                elif tipo == "finestra":
                    ok = hs.azione_finestra(int(dati.get("hwnd") or 0), str(dati.get("azione") or ""))
                elif tipo == "volume":
                    lv, mu = dati.get("livello"), dati.get("muto")
                    extra = hs.imposta_volume(None if lv is None else int(lv), None if mu is None else bool(mu))
                    ok = extra.get("livello") is not None
                elif tipo == "tema":
                    extra = {"tema_scuro": hs.imposta_tema_scuro(bool(dati.get("scuro")))}
                    ok = extra["tema_scuro"] is not None
                elif tipo == "tasto":
                    ok = hs.premi(str(dati.get("nome") or ""))
                elif tipo == "tastiera":
                    ok = hs.tastiera_touch()
                elif tipo == "impostazioni":
                    ok = hs.apri_impostazioni(str(dati.get("pagina") or ""))
                elif tipo == "energia":
                    ok = hs.energia(str(dati.get("azione") or ""), confermato=dati.get("conferma") is True)
                return self.manda(200, dict(extra, ok=bool(ok)))
            if livello == "pc" and u.path == "/api/holodesk/file/azione":
                hd = self.holodesk()
                az = str(dati.get("azione") or "").lower()
                if az == "apri":
                    return self.manda(200, hd.apri_file(str(dati.get("percorso") or "")))
                if az == "sposta":
                    return self.manda(200, hd.sposta_file(
                        str(dati.get("origine") or ""),
                        str(dati.get("destinazione") or ""),
                    ))
                return self.manda(400, {"ok": False, "errore": "Azione file non valida"})
            if livello == "pc" and u.path == "/api/audio-dispositivi/prova":
                from jarvis import dispositivi_audio
                return self.manda(200, dispositivi_audio.misura_microfono(str(dati.get("nome") or "")))
            if livello == "pc" and u.path == "/api/finestre/azione":
                from jarvis import finestre as fin_mod
                from jarvis.annulla import AZIONI_GLOBALI as _ann
                ris = fin_mod.esegui(str(dati.get("azione") or ""), app=str(dati.get("app") or ""),
                                     monitor=int(dati.get("monitor") or 1), registra_annulla=_ann.registra)
                return self.manda(200, {"esito": ris, "annulla_prossima": _ann.prossima()})
            if livello == "pc" and u.path == "/api/compiti":
                cm = self.compiti_mgr()
                return self.manda(200, cm.crea(str(dati.get("richiesta") or ""),
                                               agente=str(dati.get("agente") or "generale")))
            if livello == "pc" and u.path == "/api/compiti/ferma":
                cm = self.compiti_mgr()
                ok = cm.ferma(str(dati.get("id") or ""), concludi=bool(dati.get("concludi", False)))
                return self.manda(200, {"ok": ok})
            if livello == "pc" and u.path == "/api/silenzio":
                self.server.cfg["ore_silenzio"] = {
                    "attive": bool(dati.get("attive", False)),
                    "da": str(dati.get("da") or "23:00")[:5],
                    "a": str(dati.get("a") or "07:00")[:5],
                }
                salva_config(self.server.cfg)
                return self.manda(200, {"ok": True, "ore_silenzio": self.server.cfg["ore_silenzio"]})
            if livello == "pc" and u.path.startswith("/api/facelock/"):
                fl = self.holodesk().facelock
                sub = u.path.rsplit("/", 1)[1]
                if sub == "pin":
                    return self.manda(200, fl.imposta_pin(dati.get("pin", ""), dati.get("pin_attuale", "")))
                if sub == "abilita":
                    return self.manda(200, fl.imposta_abilitato(bool(dati.get("attivo", False))))
                if sub == "blocca":
                    return self.manda(200, fl.blocca())
                if sub == "sblocca":
                    return self.manda(200, fl.sblocca_pin(dati.get("pin", "")))
                if sub == "cancella":
                    return self.manda(200, fl.cancella_dati())
                if sub == "registra":
                    import webcam as wc_mod
                    w = wc_mod.Webcam(nome_preferito=self.holodesk().webcam_nome, veloce=True)
                    try:
                        if not w.apri():
                            return self.manda(400, {"ok": False, "errore": "Webcam non disponibile"})
                        f = None
                        for _ in range(5):
                            f = w.leggi()
                            if f is not None:
                                break
                        return self.manda(200, fl.registra_volto(f))
                    finally:
                        w.chiudi()
                if sub == "verifica":
                    import webcam as wc_mod
                    w = wc_mod.Webcam(nome_preferito=self.holodesk().webcam_nome, veloce=True)
                    try:
                        if not w.apri():
                            return self.manda(400, {"ok": False, "errore": "Webcam non disponibile"})
                        f = w.leggi()
                        return self.manda(200, fl.verifica_frame(f))
                    finally:
                        w.chiudi()
        except ValueError as e:
            return self.manda(400, {"errore": str(e)})
        except Exception as e:
            log("errore azione:", repr(e))
            return self.manda(500, {"errore": str(e)})
        return self.manda(404, {"errore": "non trovato"})

    def api_sentinella(self, percorso, d):
        s = self.server.sentinella
        if percorso == "/api/sentinella/stato":            # dal tablet: com'è messa la sentinella
            return self.manda(200, s.stato_dal_tablet(d, self.client_address[0]))
        if percorso == "/api/sentinella/comando":          # dal PC, da Jarvis o dalla pagina: accendi / spegni
            c = s.comanda(bool(d.get("attiva")), str(d.get("da") or "pc")[:20])
            ora = time.time()
            collegati = [ip for ip, t in self.server.tablet.items() if ora - t < 30]
            return self.manda(200, {"ok": True, "comando": c, "tablet_collegato": bool(collegati)})
        if percorso == "/api/sentinella/impostazioni":
            return self.manda(200, {"imp": s.cambia_impostazioni(d)})
        if percorso == "/api/sentinella/visti":
            s.segna_visti()
            return self.manda(200, {"ok": True})
        if percorso == "/api/sentinella/cancella":
            return self.manda(200, {"ok": s.cancella(str(d.get("id", "")))})
        if percorso == "/api/sentinella/riassunto":
            return self.manda(200, s.riassunto())
        return self.manda(404, {"errore": "non trovato"})

    def diretta_sentinella(self):
        """Un fotogramma della diretta dal tablet: resta in memoria finché qualcuno guarda."""
        n = int(self.headers.get("Content-Length") or 0)
        if n > 2**20:
            self.close_connection = True
            return self.manda(413, {"errore": "fotogramma troppo grande"})
        try:
            return self.manda(200, self.server.sentinella.ricevi_diretta(self.rfile.read(n) if n else b""))
        except ValueError as e:
            return self.manda(400, {"errore": str(e)})

    def file_sentinella(self, q):
        """Un file di un evento della sentinella (foto, fotogramma, audio), corpo grezzo."""
        n = int(self.headers.get("Content-Length") or 0)
        if n > 41 * 2**20:
            return self.manda(413, {"errore": "file troppo grande"})
        dati = self.rfile.read(n) if n else b""
        prendi = lambda k: (q.get(k) or [None])[0]  # noqa: E731
        try:
            valore = prendi("valore")
            r = self.server.sentinella.ricevi_file(prendi("id") or "", prendi("nome") or "", dati,
                                                   valore=float(valore) if valore else None, ora=prendi("ora"))
        except ValueError as e:
            return self.manda(400, {"errore": str(e)})
        except OSError as e:
            log("sentinella: file non salvato:", repr(e))
            return self.manda(500, {"errore": str(e)})
        return self.manda(200, r)

    def fotogramma_gesti(self, q):
        """Un fotogramma della telecamera davanti per i gesti (JPEG grezzo, non si salva). Risponde subito: se il PC
        ha visto una mano da poco il tablet continua a mandare."""
        n = int(self.headers.get("Content-Length") or 0)
        if n > gesti_mano.MAX_FOTOGRAMMA:
            self.close_connection = True
            return self.manda(413, {"errore": "fotogramma troppo grande"})
        dati = self.rfile.read(n) if n else b""
        try:
            rot = int((q.get("rot") or ["0"])[0])
        except ValueError:
            rot = 0
        try:
            return self.manda(200, self.server.gesti.fotogramma(dati, rot, (q.get("davanti") or ["1"])[0] != "0"))
        except ValueError as e:
            return self.manda(400, {"errore": str(e)})

    def azione(self, d):
        cfg = self.server.cfg
        tipo = d.get("tipo")
        if tipo == "app":
            voce = next((a for a in cfg["app"] if a["id"] == d.get("id")), None)
            if not voce:
                raise ValueError("app non configurata")
            avvio_normale.apri(voce["target"])
            log("apro", voce["nome"])
            self._abitudine("apri:" + voce["nome"])
            return {"ok": True}
        if tipo == "app_auto":   # una delle app più usate (uso_app.py): solo quelle calcolate qui
            voce = next((a for a in getattr(self.server, "app_auto", []) if a["id"] == d.get("id")), None)
            if not voce:
                raise ValueError("app non più tra le più usate")
            avvio_normale.apri(voce["target"])
            log("apro", voce["nome"], "(più usate)")
            self._abitudine("apri:" + voce["nome"])
            return {"ok": True}
        if tipo == "monitor_app":
            voce = next((a for a in cfg.get("monitor_app", []) if a["id"] == d.get("id")), None)
            if not voce:
                raise ValueError("app del secondo monitor non configurata")
            threading.Thread(target=apri_sul_monitor, args=(voce,), daemon=True).start()
            return {"ok": True}
        if tipo == "energia":
            modo = d.get("modo")
            if modo not in COMANDI_ENERGIA:
                raise ValueError("comando di spegnimento sconosciuto")
            threading.Thread(target=energia, args=(modo,), daemon=True).start()
            return {"ok": True}
        if tipo == "scorciatoia":
            voce = next((s for s in cfg["scorciatoie"] if s["id"] == d.get("id")), None)
            if not voce:
                raise ValueError("scorciatoia non configurata")
            self.esegui_sequenza(voce["tasti"])
            return {"ok": True}
        if tipo == "scorciatoia_gioco":
            profilo = next((p for p in cfg.get("profili_gioco") or [] if p["id"] == d.get("profilo")), None)
            voce = next((s for s in (profilo or {}).get("scorciatoie", []) if s["id"] == d.get("id")), None)
            if not voce:
                raise ValueError("scorciatoia del gioco non configurata")
            self.esegui_sequenza(voce["tasti"])
            return {"ok": True}
        if tipo == "media":
            tasto = d.get("tasto")
            if tasto not in ("volume_up", "volume_down", "volume_mute", "media_play_pause", "media_next", "media_prev"):
                raise ValueError("tasto multimediale sconosciuto")
            premi([VK[tasto]])
            return {"ok": True}
        if tipo == "casa":
            return self.comando_casa(d)
        if tipo == "portal":
            camp = self.server.campionatore
            if not camp.portal:
                raise ValueError("Portal Boost non disponibile")
            stato = camp.portal.comanda(str(d.get("azione") or ""), d.get("profilo"))
            camp.portal_cambiato()
            return {"ok": True, "portal": stato}
        if tipo == "jarvis":
            if d.get("azione") != "riapri":
                raise ValueError("azione di Jarvis sconosciuta")
            return {"ok": True, "riaperto": riapri_jarvis()}
        raise ValueError("azione sconosciuta")

    def scena_casa(self, d):
        """{"id"} la avvia, {"salva": nome} salva le luci come sono adesso, {"togli": id} la cancella."""
        cfg, casa = self.server.cfg, self.casa()
        if d.get("salva") or d.get("togli"):
            scene = cfg.get("casa_scene") or []
            cfg["casa_scene"] = casa.nuova_scena(d["salva"], scene) if d.get("salva") else \
                [s for s in scene if s["id"] != d["togli"]]
            salva_config(cfg)
            return casa.luci()
        return casa.esegui_scena(d.get("id") or "", da="tablet")

    def comando_casa(self, d):
        """{"id": "c2"} (un pulsante della finestra Casa) oppure {"comando": "spegni la tv"}."""
        if d.get("id"):
            voce = next((p for p in casa_alexa.pulsanti(self.server.cfg) if p["id"] == d.get("id")), None)
            if not voce:
                raise ValueError("pulsante della casa non configurato")
            comando = voce["comando"]
        else:
            comando = d.get("comando", "")
        da = str(d.get("da") or "pannello")[:20]
        risposta = self.casa().esegui(comando, da=da)
        if da not in ("scorciatoia", "sequenza", "gesto"):
            try:
                self._abitudine("alexa:" + casa_alexa.pulisci_comando(comando))
            except ValueError:
                pass
        return risposta

    def _abitudine(self, passo):
        """Un'azione fatta a mano: abitudini.py conta le sequenze ripetute e le propone come scorciatoia."""
        a = getattr(self.server, "abitudini", None)
        if a is not None:
            try:
                a.registra(passo)
            except Exception as e:
                log("abitudini:", repr(e))

    def proposte_abitudini(self):
        a = getattr(self.server, "abitudini", None)
        if a is None:
            return {"proposte": []}
        return {"proposte": a.proposte([x.get("tasti", "") for x in self.server.cfg["scorciatoie"]])}

    def accetta_abitudine(self, d, livello):
        """La proposta diventa una scorciatoia (in fondo alla griglia), passando dalla validazione di sempre."""
        testo = sequenze.normalizza(str(d.get("testo", "")))
        attuali = [dict(x) for x in self.server.cfg["scorciatoie"]]
        if len(attuali) >= 18:
            raise ValueError("ci sono già 18 scorciatoie: togline una dalle impostazioni")
        attuali.append({"nome": str(d.get("nome") or testo)[:30], "tasti": testo, "icona": "✨"})
        return self.aggiorna_config({"scorciatoie": attuali}, livello)

    def salva_automazioni(self, d):
        """Solo dal PC: regole, profili dei giochi e vista del tablet. Si controlla tutto prima di cambiare qualcosa."""
        cfg, nuovi = self.server.cfg, {}
        if "automazioni" in d:
            nuovi["automazioni"] = automazioni.pulisci(d["automazioni"], passi_automazione)
        if "profili_gioco" in d:
            nuovi["profili_gioco"] = pulisci_profili(d["profili_gioco"])
        if "tablet_gioco" in d:
            nuovi["tablet_gioco"] = bool(d["tablet_gioco"])
        cfg.update(nuovi)
        salva_config(cfg)
        self.server.campionatore.config_cambiata()
        return {"automazioni": cfg.get("automazioni") or [], "profili_gioco": cfg.get("profili_gioco") or [],
                "tablet_gioco": cfg.get("tablet_gioco") is not False}

    def esegui_sequenza(self, testo):
        """Una scorciatoia: una combinazione di tasti o più passi separati da ";" (sequenze.py)."""
        esegui_sequenza(self.server.cfg, self.casa, testo)

    def aggiorna_config(self, d, livello):
        cfg = self.server.cfg
        for chiave, prefisso, massimo in (("app", "a", 18), ("monitor_app", "m", 10)):
            if chiave not in d:
                continue
            noti = {a["target"]: a for a in catalogo()}
            noti.update({a["target"]: a for a in cfg.get(chiave, [])})
            nuove = []
            for i, a in enumerate(d[chiave][:massimo]):
                target = a.get("target")
                if target not in noti:
                    if livello != "pc":
                        raise ValueError("dal tablet si possono aggiungere solo app del menu Start o giochi Steam: "
                                         f"{a.get('nome')}")
                    target = target_valido_pc(target)
                nome = str(a.get("nome") or (noti.get(target) or {}).get("nome") or Path(target).stem)[:40]
                nuove.append({"id": f"{prefisso}{i}", "nome": nome, "target": target})
            cfg[chiave] = nuove
        if "scorciatoie" in d:
            cfg["scorciatoie"] = pulisci_scorciatoie(d["scorciatoie"], 18)
        if "casa" in d:
            cfg["casa"] = casa_alexa.pulsanti_validi(d["casa"])
        salva_config(cfg)
        if getattr(self.server, "conta_uso", None):   # le app fisse cambiate: le più usate si ricalcolano
            self.server.conta_uso.calcolate = self.server.conta_uso.tentato = 0
        self.server.campionatore.config_cambiata()
        log("config aggiornata da", livello)
        return {"app": cfg["app"], "scorciatoie": cfg["scorciatoie"], "monitor_app": cfg.get("monitor_app", []),
                "profili_gioco": cfg.get("profili_gioco") or [], "tablet_gioco": cfg.get("tablet_gioco") is not False,
                "app_auto": getattr(self.server, "app_auto", []), "casa": self.casa().per_pannello(cfg),
                "versione": self.server.campionatore.versione_config}


def pulisci_scorciatoie(elenco, massimo):
    nuove = []
    for i, s in enumerate(elenco[:massimo]):
        tasti = sequenze.normalizza(s.get("tasti", ""))
        sequenze.leggi(tasti, leggi_tasti, casa_alexa.pulisci_comando)   # ValueError se un passo non va
        elem = {"id": f"s{i}", "nome": str(s.get("nome") or tasti)[:30],
                "tasti": tasti, "icona": str(s.get("icona") or "⌨️")[:4]}
        voce = sequenze.pulisci_voce(s.get("voce", ""))
        if voce:
            elem["voce"] = voce
        nuove.append(elem)
    return nuove


def pulisci_profili(profili):
    """Le scorciatoie di ogni gioco: [{"gioco": parte del nome o del programma, "scorciatoie": [...]}]."""
    if not isinstance(profili, list) or len(profili) > 40:
        raise ValueError("al massimo 40 giochi")
    fuori = []
    for i, p in enumerate(profili):
        gioco = str((p or {}).get("gioco") or "").strip()[:60]
        if not gioco:
            raise ValueError("scrivi il nome del gioco")
        try:
            fuori.append({"id": f"g{i}", "gioco": gioco, "scorciatoie": pulisci_scorciatoie(p.get("scorciatoie") or [], 12)})
        except ValueError as e:
            raise ValueError(f"{gioco}: {e}") from None
    return fuori


def profilo_del_gioco(cfg, gioco):
    """id del profilo per il gioco in corso (il nome più lungo vince: "FC 27" prima di "FC"), o None."""
    trovati = [p for p in cfg.get("profili_gioco") or [] if automazioni.gioco_corrisponde(p["gioco"], gioco)]
    return max(trovati, key=lambda p: len(p["gioco"]))["id"] if trovati else None


def passi_automazione(testo):
    return sequenze.leggi(testo, leggi_tasti, casa_alexa.pulisci_comando)


def prova_automazione(cfg, casa, testo):
    try:
        esegui_sequenza(cfg, casa, testo, da="automazione")
    except Exception as e:
        log("prova dell'automazione:", repr(e))


def telefono_risponde(ip):
    """Un ping. Windows dà codice 0 anche per "host non raggiungibile" detto dal router: serve il TTL della risposta."""
    try:
        r = subprocess.run(["ping", "-n", "2", "-w", "1000", ip], capture_output=True, timeout=10,
                           creationflags=SENZA_FINESTRA)
        return b"TTL=" in r.stdout.upper()
    except (OSError, subprocess.TimeoutExpired):
        return False


def esegui_sequenza(cfg, casa, testo, da="scorciatoia"):
    """Una scorciatoia: una combinazione di tasti o più passi separati da ";" (sequenze.py). `casa()` dà Alexa."""
    passi = sequenze.leggi(testo, leggi_tasti, casa_alexa.pulisci_comando)

    def apri(nome):
        if re.match(r"^https?://", nome, re.I):
            avvio_normale.apri(nome)
            return
        voce = next((a for a in cfg["app"] if a["nome"].lower() == nome.lower()), None) \
            or next((a for a in cfg["app"] if nome.lower() in a["nome"].lower()), None)
        if not voce:
            raise ValueError(f"nella griglia non c'è un'app che si chiama {nome}")
        avvio_normale.apri(voce["target"])

    def scrivi(t):
        from jarvis import tastiera
        tastiera.scrivi(t)

    def davanti(nome):
        if not porta_davanti(nome):
            apri(nome)   # non è aperta: la si apre dalla griglia (ValueError se non c'è)

    sequenze.esegui(passi, {"tasti": premi, "apri": apri, "scrivi": scrivi,
                            "alexa": lambda c: casa().esegui(c, da=da), "davanti": davanti,
                            "jarvis": lambda c: comando_jarvis(cfg, c)}, time.sleep)


def _titolo(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _programma(hwnd):
    """Nome del programma della finestra, senza .exe ("claude", "chrome"); "" se non si sa."""
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        return Path(psutil.Process(pid.value).name()).stem.lower() if psutil else ""
    except Exception:
        return ""


def porta_davanti(nome):
    """"davanti:Claude": la finestra già aperta di quel programma (o, se no, con quel nome nel titolo), la più in
    alto, ripristinata se ridotta a icona e messa in primo piano. False se non ce n'è nessuna."""
    n = nome.strip().lower()
    finestre = finestre_principali()
    scelta = next((h for h in finestre if _programma(h) == n), None) \
        or next((h for h in finestre if n in _titolo(h).lower()), None)
    if not scelta:
        return False
    if user32.IsIconic(scelta):
        user32.ShowWindow(scelta, 9)   # SW_RESTORE
    metti_davanti(scelta)
    log("in primo piano:", nome, "->", _titolo(scelta)[:60])
    return True


JARVIS_GESTI = {"ascolta": ("/jarvis/tocca", {}), "zitto": ("/jarvis/taci", {}), "rapporto": ("/jarvis/rapporto", {}),
                "si": ("/jarvis/risposta", {"si": True}), "no": ("/jarvis/risposta", {"si": False})}


def comando_jarvis(cfg, cosa):
    """"jarvis:ascolta|si|no|zitto" (scorciatoie e gesti): a Jarvis, che gira a parte sulla porta 47802."""
    if cfg.get("jarvis") is False:
        raise ValueError("Jarvis è spento")
    percorso, corpo = JARVIS_GESTI[cosa]
    a_jarvis(cfg, percorso, corpo, chi="jarvis:" + cosa)


def valida_scorciatoia(testo):
    """Come si salva una scorciatoia (anche quelle dei gesti); ValueError se un passo non va."""
    t = sequenze.normalizza(testo)
    sequenze.leggi(t, leggi_tasti, casa_alexa.pulisci_comando)
    return t


def esegui_gesto(cfg, srv, nome, azione):
    """L'azione di un gesto davanti al tablet: una scorciatoia, anche con i passi jarvis: e davanti:."""
    esegui_sequenza(cfg, lambda: srv.casa, azione, da="gesto")


# ---------------------------------------------------------------- collegamento USB

def adb_reverse():
    """Se il tablet è collegato via USB con il debug attivo, gli rende raggiungibile il PC su
    127.0.0.1: niente firewall e niente rete. Se non c'è, il tablet usa la rete locale."""
    adb = carica.trova_adb()
    if not adb:
        return
    while True:
        for porta in (PORTA, PORTA_JARVIS):  # pannello e Jarvis (microfono e voce del tablet)
            try:
                subprocess.run([adb, "reverse", f"tcp:{porta}", f"tcp:{porta}"], capture_output=True, timeout=10,
                               creationflags=SENZA_FINESTRA)
            except (OSError, subprocess.TimeoutExpired):
                pass
        time.sleep(15)


# ---------------------------------------------------------------- Jarvis (comandi vocali)

def jarvis_installato():
    """Jarvis è facoltativo: serve requirements-jarvis.txt (installa.ps1 lo chiede)."""
    import importlib.util
    return all(importlib.util.find_spec(m) for m in ("openwakeword", "faster_whisper", "edge_tts", "sounddevice"))


_custode = {"avviato": False}
LIMITATORE = {}   # il limitatore di carica del tablet (la configurazione guidata ne legge lo stato)


def avvia_custode_jarvis(cfg, controlla=True):
    """Il custode di Jarvis, una volta sola (all'avvio, o subito dopo l'installazione dalla configurazione guidata)."""
    if _custode["avviato"] or cfg.get("jarvis") is False:
        return
    if controlla and not jarvis_installato():
        log("jarvis non attivo: non installato")
        return
    _custode["avviato"] = True
    threading.Thread(target=custode_jarvis, args=(cfg, False), daemon=True, name="custode-jarvis").start()


def custode_jarvis(cfg, controlla=True):
    """Tiene in vita server/jarvis in un processo a parte (librerie pesanti: se cade, il pannello non ne
    risente). python.exe e non pythonw: è quello consentito dal firewall sulla rete privata."""
    if cfg.get("jarvis") is False or (controlla and not jarvis_installato()):
        log("jarvis non attivo:", "disattivato in config.json" if cfg.get("jarvis") is False else "non installato")
        return
    muto = 0
    while True:
        if jarvis_chiuso_dall_utente():
            time.sleep(3)                 # si riapre aprendo Symbiodeck (app_desktop.py toglie il file)
            muto = 1                      # da amministratore: riaperto, si rilancia l'attività al primo controllo
            continue
        if attivita_jarvis():
            # Jarvis come amministratore (server/jarvis-amministratore.ps1): lo avvia e lo riavvia l'attività
            # pianificata; qui si controlla solo che risponda, e se tace da un minuto la si rilancia
            muto = 0 if jarvis_risponde() else muto + 1
            if muto == 2:
                log("jarvis (amministratore) non risponde: rilancio l'attività")
                subprocess.run(["schtasks", "/run", "/tn", ATTIVITA_JARVIS], capture_output=True,
                               creationflags=SENZA_FINESTRA)
            time.sleep(30)
            continue
        inizio = time.time()
        try:
            # il pannello è amministratore per le mani: Jarvis e Claude Code non devono ereditarlo
            p = avvio_normale.avvia([sys.executable, "-m", "jarvis"], cwd=str(QUI), avviso=lambda t: log("jarvis:", t),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            log("jarvis avviato, pid", p.pid)
            codice = p.wait()
            log("jarvis terminato, codice", codice)
        except OSError as e:
            log("jarvis non avviato:", e)
        time.sleep(10 if time.time() - inizio > 60 else 60)


ATTIVITA_JARVIS = "Pannello PC - Jarvis"


def jarvis_chiuso_dall_utente():
    """True se l'utente ha chiuso Jarvis dal menu (file lasciato da Jarvis, tolto da app_desktop.py o dal tablet)."""
    return (QUI / "jarvis-dati" / "chiuso-dall-utente").exists()


def riapri_jarvis():
    """«Riapri Jarvis» dal tablet (dal 2026-12-18): prima solo Symbiodeck sul PC toglieva il file, e dal tablet non
    c'era modo di riaccenderlo. Tolto il file, il custode lo rilancia da solo in pochi secondi (anche da
    amministratore, con l'attività pianificata). True se era davvero chiuso."""
    try:
        (QUI / "jarvis-dati" / "chiuso-dall-utente").unlink()
    except FileNotFoundError:
        return False
    log("jarvis riaperto dal tablet")
    return True


AUMID_POWERSHELL = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"


def xml_notifica(titolo, testo, immagine=None, apri=None):
    """La notifica di Windows (toast): titolo, testo, foto grande, clic che apre una cartella."""
    from xml.sax.saxutils import escape, quoteattr
    img = f"<image placement=\"hero\" src={quoteattr(Path(immagine).as_uri())}/>" if immagine else ""
    lancio = f" activationType=\"protocol\" launch={quoteattr(Path(apri).as_uri())}" if apri else ""
    return (f"<toast{lancio}><visual><binding template=\"ToastGeneric\"><text>{escape(titolo)}</text>"
            f"<text>{escape(testo)}</text>{img}</binding></visual></toast>")


def notifica_windows(titolo, testo, immagine=None, apri=None):
    """Mostra una notifica di Windows con le API di sistema (WinRT da PowerShell): niente librerie, niente rete,
    niente modelli. L'XML passa in base64 in una variabile d'ambiente, così gli accenti arrivano giusti."""
    import base64
    script = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
              "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
              "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
              "$x.LoadXml([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($env:NOTIFICA)));"
              "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:AUMID).Show("
              "[Windows.UI.Notifications.ToastNotification]::new($x))")
    xml = xml_notifica(titolo, testo, immagine, apri)
    env = dict(os.environ, NOTIFICA=base64.b64encode(xml.encode("utf-8")).decode(), AUMID=AUMID_POWERSHELL)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env=env,
                       capture_output=True, text=True, timeout=30, creationflags=SENZA_FINESTRA)
    if r.returncode != 0:
        log("notifica di Windows non mostrata:", (r.stderr or r.stdout).strip()[:300])
    return r.returncode == 0


def notifica_sentinella(ev, foto=None):
    """La notifica di Windows di un evento della sentinella: testo fisso, nessun modello."""
    tipo = ev.get("tipo")
    titolo = ("⚠ Sentinella ferma" if tipo == "ferma" else
              "🛡 Sentinella: " + (ev.get("cosa") if ev.get("cosa") in ("persona", "animale") else
                                  "movimento" if tipo == "movimento" else "rumore"))
    testo = descrivi_sentinella(ev)
    testo = testo[0].upper() + testo[1:]
    if ev.get("ritardo", 0) > 120:
        testo += f" (arrivato {round(ev['ritardo'] / 60)} min dopo: il PC era spento o irraggiungibile)"
    cartella = (SENTINELLA.evento(ev["id"]) or {}).get("cartella") if SENTINELLA else None
    return notifica_windows(titolo, testo, foto, cartella)


def avvisa_sentinella(cfg, ev):
    """Evento nuovo della sentinella: notifica di Windows (con la foto) e Jarvis (sul suo pannello, nel visore se è
    collegato e a voce se "voce" è acceso). Tutto con testi fissi: nessun modello, zero token. Gli eventi arrivati
    tardi (il PC dormiva e il tablet li aveva in coda) non si dicono a voce."""
    imp = SENTINELLA.impostazioni() if SENTINELLA else {}
    foto = SENTINELLA.file(ev["id"], "foto.jpg") if SENTINELLA else None
    if imp.get("notifica_pc", True):
        try:
            notifica_sentinella(ev, str(foto) if foto else None)
        except (OSError, subprocess.SubprocessError) as e:
            log("notifica di Windows non mostrata:", repr(e))
    if cfg.get("jarvis") is False:
        return
    corpo = {"id": ev["id"], "tipo": ev["tipo"], "testo": descrivi_sentinella(ev), "ritardo": ev.get("ritardo", 0),
             "voce": bool(imp.get("voce", False)) and ev.get("ritardo", 0) < 120,
             "foto": str(foto) if foto else ""}
    a_jarvis(cfg, "/jarvis/sentinella", corpo)


def a_jarvis(cfg, percorso, corpo, chi="sentinella"):
    import urllib.request
    r = urllib.request.Request(f"http://127.0.0.1:{PORTA_JARVIS}{percorso}", method="POST",
                               data=json.dumps(corpo).encode("utf-8"),
                               headers={"X-Token": cfg["token"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as risposta:
            risposta.read()
    except OSError as e:
        log(f"{chi}: Jarvis non avvisato:", repr(e))


def a_jarvis_pc(cfg, percorso, corpo, chi="gioco"):
    import urllib.request
    r = urllib.request.Request(f"http://127.0.0.1:{PORTA_JARVIS}{percorso}", method="POST",
                               data=json.dumps(corpo).encode("utf-8"),
                               headers={"X-Token": cfg["token_pc"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as risposta:
            risposta.read()
    except OSError as e:
        log(f"{chi}: Jarvis non avvisato:", repr(e))


def stato_sentinella_a_jarvis(cfg, stato):
    """La sentinella si accende, si arma o si spegne: la sfera di Jarvis diventa (o smette di essere) un allarme."""
    if cfg.get("jarvis") is not False:
        a_jarvis(cfg, "/jarvis/sentinella/stato", {"attiva": bool(stato.get("attiva")),
                                                    "armata": bool(stato.get("armata"))})


SENTINELLA = None   # Sentinella del server (main)


def guardia_sentinella():
    """Ogni 30 s: la sentinella accesa che smette di farsi sentire diventa un evento "ferma" (e un avviso)."""
    while True:
        time.sleep(30)
        try:
            SENTINELLA.controlla_silenzio()
        except Exception as e:
            log("sentinella: guardia:", repr(e))


def pulizia_sentinella():
    while True:
        try:
            SENTINELLA.pulisci()
        except Exception as e:
            log("sentinella: pulizia:", repr(e))
        time.sleep(6 * 3600)


def attivita_jarvis():
    """True se è registrata l'attività che avvia Jarvis come amministratore."""
    try:
        return subprocess.run(["schtasks", "/query", "/tn", ATTIVITA_JARVIS], capture_output=True, timeout=10,
                              creationflags=SENZA_FINESTRA).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def jarvis_risponde():
    import socket
    try:
        with socket.create_connection(("127.0.0.1", PORTA_JARVIS), timeout=3):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------- abbinamento del tablet

class Abbinamento:
    """Il tablet trova il PC da solo. Sulla porta UDP PORTA+1 risponde a "PANNELLO-PC?" (broadcast in rete locale)
    con porta e nome del PC: così un tablet già abbinato ritrova il PC anche se l'IP cambia. La chiave del pannello
    viaggia solo mentre l'abbinamento è aperto: i primi 10 minuti finché nessun tablet si è mai collegato, oppure
    10 minuti dal pulsante "Abbina un tablet" nelle impostazioni. Il primo tablet che entra con la chiave lo chiude.

    Col cavo USB (adb reverse, arriva da 127.0.0.1) la chiave si consegna da sola, insieme all'impronta del
    certificato HTTPS. In Wi-Fi no: qualsiasi dispositivo della rete può mandare "PANNELLO-PC?", e la chiave del
    tablet apre anche Jarvis. Idea dall'abbinamento con codice di Homedroid (GPL-3.0), riscritta da zero.

    Dal 2026-12-06 (sera), con l'HTTPS attivo (xr_https.py, idea da PhoneBox), in Wi-Fi la chiave non passa più in
    UDP né in chiaro: la risposta UDP porta solo porta HTTPS e impronta della chiave pubblica. Il tablet si collega
    in TLS fissando quell'impronta, sceglie un nonce e chiede l'abbinamento (POST /api/abbina/rete); tablet e PC
    mostrano lo stesso codice di 6 cifre (xr_https.codice_controllo) e si consente sul PC solo se i codici sono
    uguali. La chiave arriva poi sulla stessa connessione fissata (GET /api/abbina/rete). Un tablet già abbinato
    senza impronta la verifica con GET /api/abbina/conferma (HMAC con la sua chiave, xr_https.firma_conferma).
    Senza HTTPS (manca il pacchetto cryptography) resta il giro di prima: Consenti sul PC e chiave in UDP."""
    DURATA = 600
    ATTESA = 20          # s senza nuovi "PANNELLO-PC?": la richiesta sparisce (il tablet ne manda uno ogni 3 s)
    VALE_CONSENSO = 180  # s in cui un tablet consentito può ritirare la chiave
    MAX_RICHIESTE = 8
    _fino = 0.0
    _richieste = {}      # ip -> {"ip", "nome", "t0", "t", "stato": "attesa"|"ok"|"no"|"consegnata", "deciso",
                         #        e in TLS anche "id", "codice"}
    _blocco = threading.Lock()
    _avvisato_vecchio = set()

    @staticmethod
    def https():
        """True se il tablet in Wi-Fi deve passare dall'HTTPS con l'impronta fissata."""
        return bool(XR.get("attivo") and XR.get("impronta"))

    @staticmethod
    def nonce_valido(nonce):
        return bool(re.fullmatch(r"[A-Za-z0-9_-]{16,64}", nonce or ""))

    @classmethod
    def apri(cls):
        cls._fino = time.time() + cls.DURATA
        with cls._blocco:
            cls._richieste.clear()
        log("abbinamento aperto per", cls.DURATA, "s")

    @classmethod
    def chiudi(cls):
        cls._fino = 0.0
        with cls._blocco:
            cls._richieste.clear()

    @classmethod
    def _pulisci(cls, ora):
        for ip, r in list(cls._richieste.items()):
            if (r["stato"] == "attesa" and ora - r["t"] > cls.ATTESA) or \
                    (r["stato"] in ("ok", "no", "consegnata") and r["deciso"] and ora - r["deciso"] > cls.VALE_CONSENSO):
                del cls._richieste[ip]

    @classmethod
    def chiede_rete(cls, ip):
        """Un tablet in Wi-Fi chiede la chiave in UDP (giro senza HTTPS). True se è stato consentito sul PC."""
        ora = time.time()
        nuovo = False
        with cls._blocco:
            cls._pulisci(ora)
            r = cls._richieste.get(ip)
            if r is None:
                if len(cls._richieste) >= cls.MAX_RICHIESTE:
                    return False
                r = cls._richieste[ip] = {"ip": ip, "nome": "", "t0": ora, "t": ora, "stato": "attesa", "deciso": 0.0}
                nuovo = True
            r["t"] = ora
            ok = r["stato"] == "ok"
        if nuovo:
            log("un dispositivo in Wi-Fi chiede la chiave del pannello:", ip, "(da consentire sul PC)")
            threading.Thread(target=cls._nome, args=(ip,), daemon=True).start()
        return ok

    @classmethod
    def richiesta_tls(cls, ip, nonce, nome=""):
        """Il tablet, collegato in TLS con l'impronta fissata, chiede la chiave con il suo nonce. Ogni nuovo nonce
        rifà il codice e rimette la richiesta in attesa (un consenso vale solo per il codice che si è visto)."""
        if not cls.nonce_valido(nonce):
            raise ValueError("nonce non valido")
        if not cls.aperto():
            raise PermissionError("abbinamento chiuso: aprilo dalle impostazioni sul PC")
        import xr_https
        ora = time.time()
        nuovo = False
        with cls._blocco:
            cls._pulisci(ora)
            r = cls._richieste.get(ip)
            if r is None:
                if len(cls._richieste) >= cls.MAX_RICHIESTE:
                    raise PermissionError("troppe richieste: riprova tra qualche minuto")
                r = cls._richieste[ip] = {"ip": ip, "nome": "", "t0": ora, "stato": "attesa", "deciso": 0.0}
                nuovo = True
            if r.get("nonce") != nonce:
                r.update(nonce=nonce, id=secrets.token_urlsafe(12), stato="attesa", deciso=0.0, t0=ora,
                         codice=xr_https.codice_controllo(XR["impronta"], nonce))
                nuovo = True
            r["t"] = ora
            nome = re.sub(r"[^\w .()-]", "", nome)[:40].strip()
            if nome:
                r["nome"] = nome
            risposta = dict(r)
        if nuovo:
            log("un tablet in Wi-Fi chiede di abbinarsi:", ip, "codice", risposta["codice"], "(da consentire sul PC)")
            if not risposta["nome"]:
                threading.Thread(target=cls._nome, args=(ip,), daemon=True).start()
        return risposta

    @classmethod
    def esito_tls(cls, cfg, id_, ip):
        """Lo stato per il tablet che sta aspettando; la chiave una volta sola, solo a chi ha fatto la richiesta."""
        ora = time.time()
        with cls._blocco:
            cls._pulisci(ora)
            r = cls._richieste.get(ip)
            if not r or not id_ or not secrets.compare_digest(str(r.get("id", "")), id_):
                return {"stato": "sconosciuta"}
            r["t"] = ora   # il tablet che chiede l'esito è ancora lì: la richiesta resta in elenco
            esito = {"stato": r["stato"], "codice": r["codice"]}
            if r["stato"] == "ok":
                esito["token"] = cfg["token"]
                r["stato"] = "consegnata"
                log("chiave del pannello consegnata in HTTPS al tablet", ip)
            return esito

    @classmethod
    def _nome(cls, ip):
        """Il nome con cui il router conosce il dispositivo (es. "shield-tablet"), per riconoscerlo: facoltativo."""
        import socket
        try:
            nome = socket.gethostbyaddr(ip)[0]
        except (OSError, UnicodeError):
            return
        if nome and nome != ip:
            with cls._blocco:
                if ip in cls._richieste and not cls._richieste[ip]["nome"]:
                    cls._richieste[ip]["nome"] = nome[:60]

    @classmethod
    def in_attesa(cls):
        ora = time.time()
        with cls._blocco:
            cls._pulisci(ora)
            return [{"ip": r["ip"], "nome": r["nome"], "secondi": round(ora - r["t0"]), "codice": r.get("codice", "")}
                    for r in sorted(cls._richieste.values(), key=lambda r: r["t0"]) if r["stato"] == "attesa"]

    @classmethod
    def decidi(cls, ip, ok, codice=None):
        """Consenti / Rifiuta dal PC. Per le richieste in TLS le impostazioni rimandano il codice che hanno mostrato:
        se nel frattempo il tablet ne ha uno nuovo, il consenso non vale (si ridecide sul codice nuovo)."""
        with cls._blocco:
            r = cls._richieste.get(ip)
            if not r or r["stato"] != "attesa" or not cls.aperto():
                return False
            if ok and r.get("codice") and str(codice or "") != r["codice"]:
                return False
            r["stato"], r["deciso"] = ("ok" if ok else "no"), time.time()
        log("tablet in Wi-Fi", ip, "consentito" if ok else "rifiutato")
        return True

    @classmethod
    def aperto(cls):
        return time.time() < cls._fino

    @classmethod
    def secondi_rimasti(cls):
        return max(0, round(cls._fino - time.time()))

    @classmethod
    def risposta(cls, cfg, con_chiave, ip_tablet=None):
        r = {"pannello": 1, "porta": PORTA, "pc": os.environ.get("COMPUTERNAME", ""),
             "app_monitor": cfg.get("app_monitor", "Virtual Display"), "app_monitor_uuid": cfg.get("app_monitor_uuid", ""),
             # schede di rete con cui il tablet potrà accendere il PC (Wake-on-LAN, risveglio.py)
             "wol": schede_per_tablet(ip_tablet), "aperto": cls.aperto()}
        if cls.https():   # porta HTTPS e impronta da fissare: niente di segreto (il segreto è la chiave privata)
            r["https"] = XR["porta"]
            r["impronta"] = XR["impronta"]
        if con_chiave:
            r["token"] = cfg["token"]
        return r

    @classmethod
    def risposta_rete(cls, cfg, ip):
        """Risposta a "PANNELLO-PC?" arrivato in Wi-Fi. Con l'HTTPS attivo mai la chiave (la si chiede in TLS); senza,
        la chiave solo ad abbinamento aperto e tablet consentito."""
        if cls.https():
            if cls.aperto() and ip not in cls._avvisato_vecchio:
                cls._avvisato_vecchio.add(ip)
                log("tablet in Wi-Fi", ip, "trovato: se resta qui senza codice, la sua app è da aggiornare")
            return cls.risposta(cfg, con_chiave=False, ip_tablet=ip)
        consegna = cls.aperto() and cls.chiede_rete(ip)
        if consegna:
            log("chiave del pannello inviata al tablet", ip)
        return cls.risposta(cfg, con_chiave=consegna, ip_tablet=ip)

    @classmethod
    def ascolta(cls, cfg):
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(("0.0.0.0", PORTA + 1))
        except OSError as e:
            log("abbinamento UDP non disponibile:", e)
            return
        while True:
            try:
                dati, mittente = s.recvfrom(256)
                if dati.strip() != b"PANNELLO-PC?" or not rete_locale(mittente[0]):
                    continue
                s.sendto(json.dumps(cls.risposta_rete(cfg, mittente[0])).encode("utf-8"), mittente)
            except OSError:
                time.sleep(1)


def nuova_chiave(cfg):
    """"Nuova chiave" nelle impostazioni (idea da PhoneBox): la chiave del pannello cambia, quella vecchia non apre più
    niente (pannello, Jarvis, visore, app iPhone; i flussi aperti con quella si chiudono). Il tablet, rifiutato, si
    riabbina da solo: l'abbinamento si apre per 10 minuti (col cavo entra da solo, in Wi-Fi col codice). Visore e app
    iPhone vanno ricollegati a mano. Serve se la chiave potrebbe essere stata letta (prima dell'HTTPS in Wi-Fi
    viaggiava in chiaro) o se si è perso un dispositivo. La chiave delle impostazioni (token_pc) non cambia."""
    cfg["token"] = secrets.token_urlsafe(18)
    cfg["abbinato"] = False
    salva_config(cfg)
    Abbinamento.apri()
    log("chiave del pannello cambiata: tablet, visore e app iPhone vanno riabbinati")


def crea_collegamenti(cfg):
    """Collegamenti "Pannello PC - Impostazioni" e "Pannello PC - Configurazione" sul Desktop e nel menu Start (li
    usa installa.ps1), più "Symbiodeck": l'app desktop con tutto in una finestra (app_desktop.py)."""
    base = f"http://127.0.0.1:{int(cfg.get('porta', PORTA))}"
    collegamenti = {"Pannello PC - Impostazioni.url": f"{base}/impostazioni#{cfg['token_pc']}",
                    "Pannello PC - Configurazione.url": f"{base}/configura#{cfg['token_pc']}"}
    cartelle = [Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"))]
    try:
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)  # CSIDL_DESKTOPDIRECTORY (anche OneDrive)
        cartelle.append(Path(buf.value))
    except (AttributeError, OSError):
        cartelle.append(Path.home() / "Desktop")
    for c in cartelle:
        if c.is_dir():
            for nome, url in collegamenti.items():
                (c / nome).write_text(f"[InternetShortcut]\r\nURL={url}\r\n", encoding="utf-8")
                print("creato", c / nome)
    try:
        import app_desktop
        app_desktop.crea_collegamento(cartelle)
    except (ImportError, OSError) as e:
        print("collegamento Symbiodeck non creato:", e)


class ServerUnico(ThreadingHTTPServer):
    allow_reuse_address = False  # su Windows SO_REUSEADDR farebbe ascoltare due server sulla stessa porta


class ServerGemello(ServerUnico):
    """Il server HTTPS (tablet in Wi-Fi, visore): stesse API del principale e stesso stato, letto al momento della
    richiesta. Prima gli si copiavano alcuni attributi all'avvio e quelli aggiunti o cambiati dopo mancavano: la
    sentinella (2026-12-07), poi le app più usate e le proposte dalle abitudini, mai arrivate al tablet in Wi-Fi
    (2026-12-13). Suoi restano solo socket, indirizzo e "xr"; jarvis e casa, se un'API li cambia, cambiano sul
    principale."""
    principale = None
    CONDIVISI = ("jarvis", "casa")

    def __getattr__(self, nome):          # solo per quello che il server HTTPS non ha di suo
        if nome.startswith("__") or self.principale is None:
            raise AttributeError(nome)
        return getattr(self.principale, nome)

    def __setattr__(self, nome, valore):
        if nome in self.CONDIVISI and self.principale is not None:
            setattr(self.principale, nome, valore)
        else:
            super().__setattr__(nome, valore)


XR = {"attivo": False, "errore": "", "porta": 0, "breve": False, "impronta": ""}   # HTTPS (visore e tablet in Wi-Fi)


class AbbinaVisore:
    """Collegare il Quest senza copiare la chiave: il visore apre https://<IP del PC> e chiede di collegarsi, mostra
    un codice di 4 cifre e Jarvis lo chiede sul tablet ("Un visore vuole collegarsi, codice 4719: lo consento?",
    a voce o toccando). In alternativa si consente dalle impostazioni del PC. Una richiesta per volta, al massimo 6
    ogni 10 minuti, ognuna vale 3 minuti; la chiave si consegna una volta sola."""
    _richieste = {}
    _quando = []
    _blocco = threading.Lock()

    @classmethod
    def nuova(cls, cfg, ip):
        ora = time.time()
        with cls._blocco:
            cls._quando = [t for t in cls._quando if ora - t < 600]
            attive = [r for r in cls._richieste.values() if r["stato"] == "attesa" and ora - r["t"] < 180]
            # la richiesta in corso vale solo per chi l'ha fatta: un altro dispositivo non la riceve (né il suo id,
            # con cui ritirerebbe la chiave appena consentita)
            mia = [r for r in attive if r["ip"] == ip]
            if mia:
                return mia[0]
            if attive:
                raise PermissionError("un altro dispositivo sta già chiedendo di collegarsi: riprova tra qualche minuto")
            if len(cls._quando) >= 6:
                raise PermissionError("troppe richieste: riprova tra qualche minuto")
            cls._quando.append(ora)
            r = {"id": secrets.token_urlsafe(12), "codice": f"{secrets.randbelow(10000):04d}", "stato": "attesa",
                 "t": ora, "ip": ip}
            cls._richieste[r["id"]] = r
        log("visore chiede di collegarsi:", ip, "codice", r["codice"])
        threading.Thread(target=cls._chiedi_a_jarvis, args=(cfg, r), daemon=True).start()
        return r

    @classmethod
    def _chiedi_a_jarvis(cls, cfg, r):
        import urllib.request
        cifre = " ".join(r["codice"])
        corpo = {"domanda": f"Un visore vuole collegarsi al pannello. Il codice è {cifre}: lo vedi anche nel visore. "
                            "Lo consento?", "opzioni": ["Consenti", "Rifiuta"], "attesa": 170}
        try:
            q = urllib.request.Request(f"http://127.0.0.1:{PORTA_JARVIS}/jarvis/domanda",
                                       data=json.dumps(corpo).encode("utf-8"),
                                       headers={"X-Token": cfg["token"], "Content-Type": "application/json"})
            with urllib.request.urlopen(q, timeout=200) as risposta:
                testo = (json.loads(risposta.read()).get("risposta") or "").lower()
        except (OSError, ValueError):
            return   # Jarvis spento: resta il pulsante nelle impostazioni del PC
        if not testo:
            return
        no = re.search(r"\b(no|rifiut\w*|nega|non)\b", testo)
        si = re.search(r"\b(consent\w*|s[iì]|ok|va bene|certo|vai)\b", testo)
        cls.decidi(r["id"], bool(si and not no))

    @classmethod
    def decidi(cls, id_, ok):
        with cls._blocco:
            r = cls._richieste.get(id_)
            if not r or r["stato"] != "attesa":
                return False
            r["stato"] = "ok" if ok else "no"
        log("visore", r["ip"], "consentito" if ok else "rifiutato")
        return True

    @staticmethod
    def chiudi_domanda(cfg):
        """Deciso dalle impostazioni del PC: la domanda a voce di Jarvis ("Lo consento?") non serve più."""
        import urllib.request
        try:
            q = urllib.request.Request(f"http://127.0.0.1:{PORTA_JARVIS}/jarvis/domanda/chiudi", data=b"{}",
                                       headers={"X-Token": cfg["token"], "Content-Type": "application/json"})
            urllib.request.urlopen(q, timeout=5).close()
        except OSError:
            pass

    @classmethod
    def esito(cls, cfg, id_, ip):
        """Lo stato della richiesta; la chiave solo la prima volta che il visore la ritira, e solo a chi l'ha chiesta."""
        with cls._blocco:
            r = cls._richieste.get(id_)
            if not r or r["ip"] != ip:
                return {"stato": "sconosciuta"}
            if r["stato"] == "attesa" and time.time() - r["t"] > 180:
                r["stato"] = "scaduta"
            esito = {"stato": r["stato"], "codice": r["codice"]}
            if r["stato"] == "ok":
                esito["token"] = cfg["token"]
                r["stato"] = "consegnata"
            return esito

    @classmethod
    def in_attesa(cls):
        ora = time.time()
        return [{"id": r["id"], "codice": r["codice"], "ip": r["ip"]} for r in cls._richieste.values()
                if r["stato"] == "attesa" and ora - r["t"] < 180]


def rimanda_a_https():
    """Porta 80: chi scrive solo l'IP nel browser del visore (che prova prima http://) va alla pagina https."""
    class Rimanda(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            host = (self.headers.get("Host") or "").split(":")[0] or "localhost"
            self.send_response(301)
            self.send_header("Location", "https://" + host + "/" + ("" if self.path in ("/", "") else self.path.lstrip("/")))
            self.send_header("Content-Length", "0")
            self.end_headers()
    try:
        srv = ServerUnico(("0.0.0.0", 80), Rimanda)
        srv.daemon_threads = True
        log("porta 80: rimando a https per il visore")
        srv.serve_forever()
    except OSError as e:
        log("porta 80 non disponibile (nel visore scrivi https:// davanti all'IP):", e)


def avvia_https_xr(principale):
    """Le stesse pagine e API anche in HTTPS sulla porta 47443, con un certificato fatto qui (xr_https.py): il Quest
    apre la realtà mista solo da pagine sicure, così basta il Wi-Fi di casa."""
    try:
        import xr_https
        ctx = xr_https.contesto(indirizzi_del_pc())
        srv = None
        # prima la 443: sul visore basta scrivere l'IP, senza porta; se è occupata, la 47443
        for porta in (443, xr_https.PORTA_XR):
            try:
                srv = ServerGemello(("0.0.0.0", porta), Gestore)
                break
            except OSError as e:
                log("porta", porta, "non disponibile per Jarvis XR:", e)
        if srv is None:
            raise OSError("porte 443 e 47443 occupate")
        srv.daemon_threads = True
        # tutto quello che il Gestore usa viene dal principale (ServerGemello): dal 2026-12-06 il tablet in Wi-Fi passa
        # da qui
        srv.principale = principale
        srv.xr = True    # su questo server "/" è la pagina del visore
        xr_https.avvolgi(srv, ctx)
        XR.update(attivo=True, porta=srv.server_address[1], breve=srv.server_address[1] == 443,
                  impronta=xr_https.impronta())
        if XR["breve"]:
            threading.Thread(target=rimanda_a_https, daemon=True).start()
        log("Jarvis XR in HTTPS sulla porta", XR["porta"])
        srv.serve_forever()
    except ImportError:
        XR["errore"] = "manca il pacchetto cryptography: python -m pip install --user cryptography"
        log("HTTPS per Jarvis XR non attivo:", XR["errore"])
    except OSError as e:
        XR["errore"] = f"porta 47443 non disponibile: {e}"
        log("HTTPS per Jarvis XR non attivo:", XR["errore"])


def controlla_ganci_dopo(secondi=120):
    """Qualche minuto dopo l'avvio: se una DLL di ganci (RivaTuner) è entrata lo stesso, lo si scrive nel log."""
    time.sleep(secondi)
    try:
        import ganci
        entrati = ganci.dll_ganci()
        if entrati:
            log("ganci globali: dentro il pannello ci sono", ", ".join(entrati),
                "(il rilancio protetto non ha funzionato: guarda le righe «ganci globali» all'avvio)")
    except Exception as e:
        log("ganci globali: controllo non riuscito:", repr(e))


def main():
    # 2026-12-18: per primo, prima di ogni finestra. Di solito il processo è già nato protetto dal lanciatore in
    # cima al file; se il rilancio non è riuscito i ganci globali si bloccano almeno da qui in poi (server/ganci.py)
    try:
        import ganci
        bloccati, testo = ganci.blocca_ganci_globali()
        if "--collegamenti" not in sys.argv:
            log(testo)
        if bloccati:
            threading.Thread(target=controlla_ganci_dopo, daemon=True, name="controllo-ganci").start()
    except Exception as e:
        log("ganci globali non bloccati:", repr(e))
    try:
        from jarvis.esecutore import pulisci_ambiente
        pulisci_ambiente()      # avviato da una sessione di Claude Code: Jarvis non deve ereditarne le variabili
    except Exception as e:      # Jarvis non installato: il pannello va lo stesso
        log("ambiente non ripulito:", repr(e)[:120])
    if "--collegamenti" in sys.argv:  # solo crea config.json (se manca) e i collegamenti, poi esce
        crea_collegamenti(carica_config())
        return
    # una sola copia del server (attività pianificata all'accesso + eventuali avvii a mano)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = wt.HANDLE
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
    main.mutex = k32.CreateMutexW(None, False, "Local\\PannelloPCServer")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        log("server già in esecuzione: esco")
        return
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except (AttributeError, OSError):
        pass
    # l'Utilità di pianificazione avvia le attività a priorità "sotto il normale": con un gioco o un'installazione
    # pesante il pannello restava indietro (provato il 2026-11-24, un'estrazione di archivi a pieno carico)
    k32.SetPriorityClass(ctypes.c_void_p(k32.GetCurrentProcess()), 0x20)   # NORMAL_PRIORITY_CLASS
    cfg = carica_config()
    global PORTA
    PORTA = int(cfg.get("porta", PORTA))
    camp = Campionatore()
    global SENTINELLA
    SENTINELLA = Sentinella(Path(cfg["cartella_sentinella"]) if cfg.get("cartella_sentinella") else cartella_desktop(),
                            cfg, salva_config, log, avvisa=lambda ev: avvisa_sentinella(cfg, ev))
    try:
        SENTINELLA.migra(SENTINELLA_VECCHIA)
    except OSError as e:
        log("sentinella: eventi vecchi non spostati:", repr(e))
    log("sentinella: eventi in", SENTINELLA.cartella)
    SENTINELLA.cambiato = camp.sentinella_cambiata
    SENTINELLA.su_stato = lambda st: stato_sentinella_a_jarvis(cfg, st)
    camp.sentinella = SENTINELLA
    srv_pronto = {}   # il server nasce dopo: l'azione di un gesto lo trova qui (Alexa sta in srv.casa)
    gesti = gesti_mano.Gesti(cfg, salva_config, log, avvisa=camp.gesto_visto, valida=valida_scorciatoia,
                             esegui=lambda nome, azione: esegui_gesto(cfg, srv_pronto["srv"], nome, azione),
                             manda_scena=lambda d: a_jarvis(cfg, "/jarvis/ultron/vista", d, chi="ultron")
                             if cfg.get("jarvis") is not False else None)
    camp.gesti = gesti
    camp.portal = PortalBoost(cfg.get("portal_boost") or Path.home() / "Downloads" / "ps5-portal-relay")
    camp.su_fine_gioco = lambda r: a_jarvis_pc(cfg, "/jarvis/scheda-gioco", r) if cfg.get("jarvis") is not False else None
    camp.storico = storico_gioco.Storico(QUI / "partite.json")
    camp.profilo_gioco = lambda g: profilo_del_gioco(cfg, g)
    camp.start()
    threading.Thread(target=pulizia_sentinella, daemon=True, name="pulizia-sentinella").start()
    threading.Thread(target=guardia_sentinella, daemon=True, name="guardia-sentinella").start()
    threading.Thread(target=adb_reverse, daemon=True).start()
    LIMITATORE["l"] = carica.Limitatore(cfg, log)   # carica del tablet ferma all'87%, di nuovo accesa all'80%
    LIMITATORE["l"].start()
    if not cfg.get("abbinato") or "--abbina" in sys.argv:
        Abbinamento.apri()
    threading.Thread(target=Abbinamento.ascolta, args=(cfg,), daemon=True).start()
    threading.Thread(target=ascolta_windows, args=(camp,), daemon=True).start()
    try:
        import mouse_vero
        mouse_vero.avvia(camp.mouse_mosso, log)
    except Exception as e:   # senza, il visore usa solo il cambio a mano (mani giunte / pulsante)
        log("mouse vero non disponibile:", repr(e))
    threading.Thread(target=lambda: estrai_icone([a["target"] for a in cfg["app"]] + [a["target"] for a in elenco_app()]),
                     daemon=True).start()
    srv = ServerUnico(("0.0.0.0", PORTA), Gestore)
    srv.daemon_threads = True
    srv.tablet = {}
    Dock(cfg).start()
    CustodeGioco(cfg).start()
    srv.cfg = cfg
    srv.campionatore = camp
    srv.sentinella = SENTINELLA
    srv.riconosci = riconosci.Riconoscitore(log=log)
    SENTINELLA.guarda = srv.riconosci.guarda
    srv.gesti = gesti
    srv_pronto["srv"] = srv
    srv.casa = casa_alexa.Casa(QUI, log)
    camp.automi = automazioni.Motore(lambda: cfg.get("automazioni") or [],
                                     lambda r: esegui_sequenza(cfg, lambda: srv.casa, r["azione"], da="automazione"),
                                     log, telefono_risponde)
    srv.abitudini = abitudini.Abitudini(QUI / "abitudini.json")
    ContaUso(srv).start()
    srv.jarvis = cfg.get("jarvis") is not False and jarvis_installato()
    avvia_custode_jarvis(cfg)
    threading.Thread(target=avvia_https_xr, args=(srv,), daemon=True).start()
    log("pannello in ascolto sulla porta", PORTA)
    if "--stampa" in sys.argv:
        print(f"http://127.0.0.1:{PORTA}/?t={cfg['token']}")
        print(f"http://127.0.0.1:{PORTA}/impostazioni#{cfg['token_pc']}")
        print(f"http://127.0.0.1:{PORTA}/configura#{cfg['token_pc']}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
