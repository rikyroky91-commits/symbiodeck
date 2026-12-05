"""Cosa ha di diverso questo PC (configurazione guidata): così ogni passo parte da quello che c'è davvero, non dal
PC su cui è nato il pannello (RTX 3080 Ti, Python dello Store, Windows in italiano, tablet con root via USB).

Tutto in sola lettura e senza permessi di amministratore: registro di Windows, psutil, PowerShell per il profilo di rete.
"""
import ctypes
import json
import locale
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

SENZA_FINESTRA = 0x08000000 if os.name == "nt" else 0
CLASSE_VIDEO = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
PORTE = {47800: "pannello", 47802: "Jarvis", 8099: "cervello locale"}
NOSTRI = ("python", "pythonw", "llama-server")      # processi che possono stare sulle nostre porte
_cache = {}


def _in_cache(chiave, secondi, funzione):
    t, v = _cache.get(chiave, (0, None))
    if time.time() - t > secondi:
        v = funzione()
        _cache[chiave] = (time.time(), v)
    return v


# ---------------------------------------------------------------- schede video e memoria

def marca(nome):
    n = (nome or "").lower()
    if "nvidia" in n or "geforce" in n or "quadro" in n or "rtx" in n:
        return "nvidia"
    if "amd" in n or "radeon" in n:
        return "amd"
    if "intel" in n or re.search(r"\barc\b", n):
        return "intel"
    return "altro"


def schede_registro():
    """Le schede video dal registro (driver installati): nome e memoria vera (qwMemorySize: Win32_VideoController si
    ferma a 4 GB). Le schede virtuali (Apollo, Virtual Desktop, Meta…) non hanno memoria e restano fuori."""
    try:
        import winreg
    except ImportError:
        return []
    schede = []
    try:
        classe = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASSE_VIDEO)
    except OSError:
        return []
    i = 0
    while True:
        try:
            sotto = winreg.EnumKey(classe, i)
        except OSError:
            break
        i += 1
        try:
            k = winreg.OpenKey(classe, sotto)
            nome = winreg.QueryValueEx(k, "DriverDesc")[0]
        except OSError:
            continue
        mem = None
        for valore in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
            try:
                v = winreg.QueryValueEx(k, valore)[0]
                mem = int.from_bytes(v[:8], "little") if isinstance(v, bytes) else int(v)
                break
            except (OSError, ValueError, TypeError):
                continue
        if not mem:
            continue
        mb = mem // 2**20
        schede.append({"nome": nome, "marca": marca(nome), "mb": mb, "dedicata": mb >= 2048})
    return schede


def ram_mb():
    try:
        import psutil
        return psutil.virtual_memory().total // 2**20
    except Exception:
        class Stato(ctypes.Structure):
            _fields_ = [("l", ctypes.c_ulong), ("carico", ctypes.c_ulong), ("totale", ctypes.c_ulonglong),
                        ("libera", ctypes.c_ulonglong), ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong),
                        ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
        s = Stato()
        s.l = ctypes.sizeof(Stato)
        try:
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return s.totale // 2**20
        except (AttributeError, OSError):
            return 0


def scheda_migliore(nvidia=None, registro=None):
    """La scheda da usare per il modello locale: NVIDIA da nvidia-smi (memoria e driver esatti), se no la dedicata più
    grande del registro (AMD, Intel Arc), se no None (solo processore o grafica integrata)."""
    if nvidia:
        return dict(nvidia, marca="nvidia", dedicata=True)
    dedicate = [s for s in (registro if registro is not None else schede_registro()) if s["dedicata"]]
    return max(dedicate, key=lambda s: s["mb"]) if dedicate else None


# ---------------------------------------------------------------- Python, Windows, cartelle

def tipo_python(percorso=None):
    p = (percorso or sys.executable).lower()
    if "windowsapps" in p or "pythonsoftwarefoundation" in p:
        return "Microsoft Store"
    if re.search(r"\\programs\\python\\python3\d+", p) or "\\program files\\python" in p:
        return "python.org"
    if "conda" in p:
        return "Anaconda"
    return "altro"


def pythons():
    """Le versioni che il lanciatore "py" conosce: [{"versione": "3.12", "percorso": …}]."""
    if not shutil.which("py"):
        return []
    try:
        r = subprocess.run(["py", "-0p"], capture_output=True, text=True, timeout=15, creationflags=SENZA_FINESTRA)
    except (OSError, subprocess.TimeoutExpired):
        return []
    trovati = []
    for riga in r.stdout.splitlines():
        m = re.search(r"-V:(\d+\.\d+)\S*\s+\*?\s*(.+\.exe)", riga)
        if m:
            trovati.append({"versione": m.group(1), "percorso": m.group(2).strip(), "tipo": tipo_python(m.group(2))})
    return trovati


def lingua_windows():
    try:
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return locale.windows_locale.get(lcid, str(lcid))
    except (AttributeError, OSError):
        return locale.getlocale()[0] or ""


def desktop():
    """La cartella Desktop vera (anche in OneDrive, anche con Windows in un'altra lingua)."""
    from sentinella import cartella_desktop
    return cartella_desktop().parent


def profilo_rete():
    """[{"scheda", "privata"}]: su una rete "Pubblica" Windows blocca il tablet che cerca il PC."""
    script = "Get-NetConnectionProfile | Select-Object InterfaceAlias,NetworkCategory | ConvertTo-Json -Compress"
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True,
                           timeout=20, creationflags=SENZA_FINESTRA)
        d = json.loads(r.stdout or "[]")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []
    d = d if isinstance(d, list) else [d]
    return [{"scheda": x.get("InterfaceAlias", ""), "privata": x.get("NetworkCategory") in (1, 2)} for x in d]


def chi_ascolta(porte=tuple(PORTE)):
    """Porta -> nome del processo che ci ascolta (None = libera)."""
    occupate = {p: None for p in porte}
    try:
        import psutil
        for c in psutil.net_connections(kind="tcp"):
            if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port in occupate:
                try:
                    occupate[c.laddr.port] = psutil.Process(c.pid).name() if c.pid else "?"
                except psutil.Error:
                    occupate[c.laddr.port] = "?"
    except Exception:
        import socket
        for p in porte:
            with socket.socket() as s:
                s.settimeout(0.3)
                if s.connect_ex(("127.0.0.1", p)) == 0:
                    occupate[p] = "?"
    return occupate


def porte_in_conflitto(occupate):
    """Le nostre porte prese da un altro programma: [{"porta", "per", "processo"}]."""
    return [{"porta": p, "per": PORTE.get(p, ""), "processo": nome} for p, nome in occupate.items()
            if nome and not any(nome.lower().startswith(n) for n in NOSTRI)]


def percorsi():
    """La cartella del progetto e dell'utente: spazi, accenti e apostrofi sono gestiti, qui si segnalano soltanto."""
    progetto = Path(__file__).resolve().parent.parent
    note = []
    for nome, p in (("progetto", progetto), ("utente", Path.home())):
        s = str(p)
        if " " in s or "'" in s or not s.isascii():
            note.append(f"la cartella {nome} ha spazi o lettere accentate ({s}): va bene, è gestito")
        if "onedrive" in s.lower():
            note.append(f"la cartella {nome} è in OneDrive: meglio fuori, OneDrive sincronizza anche i modelli scaricati")
    return {"progetto": str(progetto), "utente": str(Path.home()), "note": note}


# ---------------------------------------------------------------- sensori (dai dati veri del pannello)

def sensori(ultima, afterburner, rtss, nvidia):
    """Cosa arriva al tablet e cosa manca, con il motivo e come rimediare. ultima = ultima lettura del pannello."""
    if not ultima:
        return {"fonte": "", "funziona": [], "manca": [], "nota": "il pannello non ha ancora letto i sensori"}
    cpu, gpu = ultima.get("cpu") or {}, ultima.get("gpu") or {}
    fonte = ultima.get("fonte")
    funziona, manca = ["carico della CPU e RAM"], []
    if gpu.get("carico") is not None:
        funziona.append("carico e temperatura della scheda video")
    elif nvidia:
        manca.append("scheda video: nvidia-smi non risponde")
    else:
        manca.append("scheda video (non è NVIDIA): la legge MSI Afterburner, anche AMD e Intel"
                     if fonte != "afterburner" else "scheda video: in Afterburner attiva il monitoraggio della GPU")
    if cpu.get("temp") is not None:
        funziona.append("temperatura della CPU")
    elif fonte == "afterburner":
        manca.append("temperatura della CPU: in Afterburner > Impostazioni > Monitoraggio spunta "
                     "\"Temperatura CPU\" (con alcuni processori AMD serve anche HWiNFO collegato ad Afterburner)")
    elif afterburner:
        manca.append("temperatura della CPU: MSI Afterburner è installato ma non è acceso")
    else:
        manca.append("temperatura della CPU: Windows non la dà, serve MSI Afterburner")
    stato_rtss = ultima.get("rtss")
    if stato_rtss == "ok" or (ultima.get("fps") or {}).get("ora") is not None:
        funziona.append("FPS nei giochi")
    elif rtss:
        manca.append("FPS: RivaTuner è installato ma non sta misurando (va acceso, con il rilevamento attivo)")
    else:
        manca.append("FPS nei giochi: servono RivaTuner Statistics Server (si installa con Afterburner)")
    return {"fonte": fonte or "", "funziona": funziona, "manca": manca}


# ---------------------------------------------------------------- tutto insieme

def ambiente(nvidia=None):
    """Il riassunto per la pagina (alcune parti lente si tengono per un minuto)."""
    registro = _in_cache("registro", 300, schede_registro)
    scelta = scheda_migliore(nvidia, registro)
    occupate = chi_ascolta()
    return {
        "schede": registro, "scheda": scelta, "ram_mb": ram_mb(),
        "python": {"versione": ".".join(map(str, sys.version_info[:3])), "tipo": tipo_python(),
                   "percorso": sys.executable, "altri": _in_cache("pythons", 300, pythons)},
        "windows": {"lingua": lingua_windows(), "desktop": str(desktop())},
        "rete": _in_cache("rete", 60, profilo_rete),
        "porte": {str(p): n for p, n in occupate.items()}, "conflitti": porte_in_conflitto(occupate),
        "percorsi": percorsi(),
    }
