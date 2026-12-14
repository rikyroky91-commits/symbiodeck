"""Cervello locale di Jarvis: un modello sul PC, senza account e senza token (modalità emergenza e privata, frasi brevi).

Configurabile da chiunque nella configurazione guidata (/configura). Impostazioni in server/modello-locale.json (fuori
da git). Quattro modi:
- "nessuno":  niente modello locale;
- "cartella": una cartella con start-server.ps1 / stop-server.ps1 (quella del worker, C:\\Users\\<utente>\\llm): è il
  modo usato finora, scelto da solo se la cartella c'è;
- "gestito":  ci pensa il pannello. Scarica llama.cpp (build ufficiale di ggml-org per Windows: CUDA se c'è una scheda
  NVIDIA, se no Vulkan, se no CPU) e un modello GGUF da Hugging Face in server/llm, e avvia llama-server;
- "esterno":  un server già acceso da altri (llama-server, Ollama…) che parla l'API di Anthropic (/v1/messages), perché
  in emergenza Jarvis usa Claude Code puntato lì.

Lo usano sia il pannello (pannello.py, configurazione) sia Jarvis (jarvis/llm_locale.py, jarvis/emergenza.py).
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

SERVER = Path(__file__).resolve().parent
CONFIG = SERVER / "modello-locale.json"
CARTELLA = SERVER / "llm"                    # modo "gestito": bin\ (llama.cpp) e modelli\ (GGUF)
BIN = CARTELLA / "bin"
MODELLI = CARTELLA / "modelli"
PID = CARTELLA / "llama-server.pid"
CARTELLA_WORKER = Path.home() / "llm"        # modo "cartella" predefinito
MODI = ("nessuno", "cartella", "gestito", "esterno")
PREDEFINITE = {
    "modo": "",                                 # vuoto = scelto da solo (vedi modo())
    "indirizzo": "http://127.0.0.1:8099",       # gestito e cartella: sempre questo; esterno: quello scritto
    "nome": "worker",                           # nome del modello nelle richieste (alias di llama-server)
    "cartella": "",                             # modo cartella: vuoto = C:\Users\<utente>\llm
    "modello": "",                              # modo gestito: nome del file GGUF in server/llm/modelli
    "contesto": 32768,
    "gpu": "auto",                              # auto | cuda | vulkan | cpu (quale llama.cpp scaricare)
    "porta": 8099,                              # modo gestito: se è occupata da un altro programma se ne sceglie un'altra
}
SENZA_FINESTRA = 0x08000000 if os.name == "nt" else 0
AGENTE = {"User-Agent": "SymbioDeck"}
PORTA_GESTITO = 8099                            # la 8080 la usa spesso Steam

# Modelli consigliati, verificati su Hugging Face il 2026-12-05 (nome del file e dimensione). "vram" = memoria della
# scheda video che serve per il modello più 32K di contesto (cache q8_0). Il 27B è quello che usiamo noi.
CATALOGO = [
    {"id": "qwen3-4b", "nome": "Qwen3 4B Instruct", "repo": "unsloth/Qwen3-4B-Instruct-2507-GGUF",
     "file": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf", "mb": 2381, "vram": 4,
     "nota": "piccolo e veloce: va anche senza scheda video (lento) o con 4-6 GB"},
    {"id": "qwen3-8b", "nome": "Qwen3 8B", "repo": "unsloth/Qwen3-8B-GGUF",
     "file": "Qwen3-8B-Q4_K_M.gguf", "mb": 4794, "vram": 8, "nota": "buon equilibrio per schede da 8-10 GB"},
    {"id": "qwen3.8-27b", "nome": "Qwen3.8 27B (GSQ, IQ3_XXS)", "repo": "ISTA-DASLab/Qwen3.8-27B-GSQ-RCO-GGUF",
     "file": "Qwen3.8-27B-GSQ-RCO-IQ3_XXS.gguf", "mb": 9626, "vram": 12,
     "nota": "quello che usiamo noi su una RTX 3080 Ti da 12 GB: il più sveglio che ci sta"},
    {"id": "qwen3.8-27b-iq4", "nome": "Qwen3.8 27B (IQ4_XS)", "repo": "unsloth/Qwen3.8-27B-GGUF",
     "file": "Qwen3.8-27B-UD-IQ4_XS.gguf", "mb": 13688, "vram": 16, "nota": "più preciso, per schede da 16 GB"},
    {"id": "qwen3.8-27b-q4", "nome": "Qwen3.8 27B (Q4_K_XL)", "repo": "unsloth/Qwen3.8-27B-GGUF",
     "file": "Qwen3.8-27B-UD-Q4_K_XL.gguf", "mb": 16841, "vram": 24, "nota": "per schede da 24 GB"},
]


# ---------------------------------------------------------------- impostazioni

def carica():
    imp = dict(PREDEFINITE)
    try:
        salvate = json.loads(CONFIG.read_text(encoding="utf-8"))
        imp.update({k: v for k, v in salvate.items() if k in PREDEFINITE})
    except (OSError, ValueError):
        pass
    return imp


def salva(nuove):
    """Aggiorna le impostazioni (solo le chiavi note, con i controlli). Ritorna quelle complete."""
    imp = carica()
    for k, v in (nuove or {}).items():
        if k not in PREDEFINITE:
            continue
        if k == "modo" and v not in MODI + ("",):
            raise ValueError(f"modo non valido: {v}")
        if k == "gpu" and v not in ("auto", "cuda", "vulkan", "cpu"):
            raise ValueError(f"gpu non valida: {v}")
        if k == "indirizzo" and v and not re.match(r"^https?://[^\s/]+(:\d+)?/?$", str(v)):
            raise ValueError("indirizzo: http://host:porta")
        if k == "modello" and v and (Path(str(v)).name != str(v) or not str(v).lower().endswith(".gguf")):
            raise ValueError("modello: il nome di un file .gguf")
        imp[k] = int(v) if k in ("contesto", "porta") else str(v).strip()
    if not 1024 <= int(imp["porta"]) <= 65535:
        raise ValueError("porta: da 1024 a 65535")
    imp["contesto"] = max(4096, min(262144, int(imp["contesto"])))
    imp["indirizzo"] = imp["indirizzo"].rstrip("/") or PREDEFINITE["indirizzo"]
    imp["nome"] = imp["nome"] or "worker"
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(imp, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG)
    return imp


def cartella_worker(imp=None):
    imp = imp or carica()
    return Path(imp["cartella"]).expanduser() if imp.get("cartella") else CARTELLA_WORKER


def eseguibile():
    p = BIN / "llama-server.exe"
    return p if p.exists() else None


def modelli_scaricati():
    if not MODELLI.exists():
        return []
    return sorted(p.name for p in MODELLI.glob("*.gguf") if not p.name.startswith("mmproj"))


def modo(imp=None):
    """Il modo in uso. Se non è stato scelto: la cartella del worker se c'è, il pannello se ha già scaricato tutto,
    altrimenti nessuno."""
    imp = imp or carica()
    if imp.get("modo") in MODI:
        return imp["modo"]
    if (cartella_worker(imp) / "start-server.ps1").exists():
        return "cartella"
    if eseguibile() and modelli_scaricati():
        return "gestito"
    return "nessuno"


def indirizzo(imp=None):
    imp = imp or carica()
    m = modo(imp)
    if m == "esterno":
        return imp["indirizzo"]
    return f"http://127.0.0.1:{int(imp['porta']) if m == 'gestito' else PORTA_GESTITO}"   # cartella: lo script usa la 8099


def nome_modello(imp=None):
    imp = imp or carica()
    return imp["nome"] if modo(imp) == "esterno" else "worker"


# ---------------------------------------------------------------- stato

def attivo(attesa=1.5, imp=None):
    """True se il server risponde. llama-server ha /health; per gli altri (Ollama…) basta che risponda."""
    base = indirizzo(imp)
    try:
        with urllib.request.urlopen(base + "/health", timeout=attesa) as r:
            corpo = r.read()
        try:
            return json.loads(corpo).get("status", "ok") == "ok"
        except ValueError:
            return True
    except urllib.error.HTTPError as e:
        return e.code == 404 and modo(imp) == "esterno"   # server senza /health ma acceso
    except (OSError, ValueError):
        return False


def gpu():
    """La scheda video NVIDIA (nome, MB di memoria, driver) da nvidia-smi, o None."""
    exe = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
    try:
        r = subprocess.run([exe, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10, creationflags=SENZA_FINESTRA)
    except (OSError, subprocess.TimeoutExpired):
        return None
    righe = [r_.split(",") for r_ in r.stdout.strip().splitlines() if r_.count(",") >= 2]
    if r.returncode != 0 or not righe:
        return None
    nome, mb, driver = (x.strip() for x in max(righe, key=lambda x: float(x[1] or 0))[:3])
    return {"nome": nome, "mb": int(float(mb)), "driver": driver, "nvidia": True}


def scheda():
    """La scheda video da usare: NVIDIA (nvidia-smi), se no AMD o Intel dedicata (registro), se no None."""
    import rileva
    return rileva.scheda_migliore(gpu())


def ram():
    import rileva
    return rileva.ram_mb()


def catalogo(scheda=None, ram_mb=0):
    """I modelli consigliati, con quello più adatto segnato "consigliato". Con una scheda video dedicata conta la sua
    memoria; senza (solo processore o grafica integrata) conta la RAM, e si consiglia il più piccolo: sul processore
    un 27B scriverebbe una parola al secondo."""
    scaricati = set(modelli_scaricati())
    if scheda and scheda.get("dedicata", True) and scheda.get("mb"):
        gb = scheda["mb"] / 1024
        entra = [m["vram"] <= gb + 0.5 for m in CATALOGO]
        scelto = max([i for i, e in enumerate(entra) if e], default=0)
        nota = None
    else:
        gb_ram = (ram_mb or 0) / 1024
        entra = [m["mb"] / 1024 * 1.3 + 3 <= gb_ram * 0.75 for m in CATALOGO]   # modello + contesto + Windows
        entra[0] = True
        scelto = 0
        nota = "sul processore: lento"
    return [dict(m, consigliato=i == scelto, entra=entra[i], scaricato=m["file"] in scaricati,
                 **({"nota_ram": nota} if nota and entra[i] and i else {}))
            for i, m in enumerate(CATALOGO)]


def stato():
    imp = carica()
    m = modo(imp)
    sc, ram_mb = scheda(), ram()
    return {"impostazioni": imp, "modo": m, "indirizzo": indirizzo(imp), "nome": nome_modello(imp),
            "attivo": m != "nessuno" and attivo(1.0, imp), "llama": bool(eseguibile()),
            "versione_llama": (BIN / "versione.txt").read_text(encoding="utf-8").strip()
            if (BIN / "versione.txt").exists() else "",
            "modelli": modelli_scaricati(), "gpu": sc, "ram_mb": ram_mb, "catalogo": catalogo(sc, ram_mb),
            "tipo_gpu": tipo_gpu(imp, sc),
            "cartella_worker": str(cartella_worker(imp)),
            "cartella_worker_c_e": (cartella_worker(imp) / "start-server.ps1").exists(),
            "cartella": str(CARTELLA)}


# ---------------------------------------------------------------- scaricare

def _json(url, attesa=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENTE), timeout=attesa) as r:
        return json.loads(r.read())


def scegli_build(rilasci, tipo, driver=""):
    """Dai rilasci di llama.cpp (API di GitHub) il primo con i file per Windows: [(nome, url), …] e la versione.
    "latest" non va bene: ggml-org pubblica anche rilasci senza build (es. v1.1.1 del 2026-12-04)."""
    cuda = "13.5" if driver and int(driver.split(".")[0]) >= 580 else "12.4"   # CUDA 13 vuole il driver 580+
    for r in rilasci:
        nomi = {a["name"]: a["browser_download_url"] for a in r.get("assets", [])}
        if tipo == "cuda":
            prog = re.compile(rf"^llama-.+-bin-win-cuda-{re.escape(cuda)}-x64\.zip$")
            runtime = f"cudart-llama-bin-win-cuda-{cuda}-x64.zip"
        else:
            prog = re.compile(rf"^llama-.+-bin-win-{tipo}-x64\.zip$")
            runtime = None
        trovati = [n for n in nomi if prog.match(n)]
        if trovati and (runtime is None or runtime in nomi):
            file = [(trovati[0], nomi[trovati[0]])] + ([(runtime, nomi[runtime])] if runtime else [])
            return file, r.get("tag_name", "")
    raise RuntimeError(f"nessun llama.cpp per Windows ({tipo}) negli ultimi rilasci")


def scarica(url, dest, avanzamento=lambda fatto, totale: None, attesa=60):
    """Scarica in dest.part e poi rinomina; riprende da dove si era fermato (Range). Ritorna dest."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    parte = dest.with_name(dest.name + ".part")
    gia = parte.stat().st_size if parte.exists() else 0
    intest = dict(AGENTE)
    if gia:
        intest["Range"] = f"bytes={gia}-"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=intest), timeout=attesa) as r:
            if gia and r.status != 206:      # il server non riprende: da capo
                gia = 0
            totale = gia + int(r.headers.get("Content-Length") or 0)
            with open(parte, "ab" if gia else "wb") as f:
                fatto, ultimo = gia, 0.0
                while True:
                    pezzo = r.read(1 << 20)
                    if not pezzo:
                        break
                    f.write(pezzo)
                    fatto += len(pezzo)
                    if time.time() - ultimo > 0.5:
                        avanzamento(fatto, totale)
                        ultimo = time.time()
    except urllib.error.HTTPError as e:
        if e.code == 416 and gia > 0:
            parte.unlink(missing_ok=True)
            return scarica(url, dest, avanzamento=avanzamento, attesa=attesa)
        raise
    if totale and parte.stat().st_size < totale:
        raise RuntimeError(f"scaricamento interrotto: {parte.stat().st_size} byte su {totale}")
    avanzamento(totale or parte.stat().st_size, totale or parte.stat().st_size)
    os.replace(parte, dest)
    return dest


def tipo_gpu(imp=None, sc=False):
    """Quale llama.cpp: CUDA per NVIDIA, Vulkan per AMD e Intel dedicate, CPU senza scheda dedicata."""
    imp = imp or carica()
    if imp["gpu"] != "auto":
        return imp["gpu"]
    sc = scheda() if sc is False else sc     # None = nessuna scheda dedicata
    if not sc:
        return "cpu"
    return "cuda" if sc.get("marca") == "nvidia" else "vulkan"


def estrai_zip_sicuro(archivio, destinazione):
    """Estrae uno zip verificando che nessun file esca dalla cartella di destinazione (anti-ZipSlip)."""
    dest = Path(destinazione).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    for info in archivio.infolist():
        if info.is_dir():
            (dest / info.filename).resolve().relative_to(dest)
            (dest / info.filename).mkdir(parents=True, exist_ok=True)
            continue
        obiettivo = (dest / info.filename).resolve()
        if not obiettivo.is_relative_to(dest):
            raise RuntimeError(f"percorso non sicuro nell'archivio: {info.filename}")
        obiettivo.parent.mkdir(parents=True, exist_ok=True)
        with archivio.open(info, "r") as src, open(obiettivo, "wb") as dst:
            shutil.copyfileobj(src, dst)


def installa_llama(avanzamento=lambda testo, fatto=0, totale=0: None):
    """Scarica l'ultima build di llama.cpp per Windows in server/llm/bin. Ritorna la versione."""
    imp = carica()
    tipo = tipo_gpu(imp)
    nvidia = gpu() or {}
    avanzamento(f"Cerco l'ultima versione di llama.cpp ({tipo})…")
    rilasci = _json("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10")
    file, versione = scegli_build(rilasci, tipo, nvidia.get("driver", ""))
    ferma()
    temp = CARTELLA / "scaricati"
    nuova = CARTELLA / "bin.nuova"
    shutil.rmtree(nuova, ignore_errors=True)
    for nome, url in file:
        z = scarica(url, temp / nome, lambda f, t, n=nome: avanzamento(f"Scarico {n}", f, t))
        avanzamento(f"Estraggo {nome}…")
        with zipfile.ZipFile(z) as archivio:
            estrai_zip_sicuro(archivio, nuova)
        z.unlink()
    # alcune build mettono tutto in una sottocartella: si porta su
    exe = next(nuova.rglob("llama-server.exe"), None)
    if exe is None:
        raise RuntimeError("llama-server.exe non trovato nell'archivio")
    if exe.parent != nuova:
        for p in exe.parent.iterdir():
            dest_p = nuova / p.name
            if dest_p.exists():
                shutil.rmtree(dest_p) if dest_p.is_dir() else dest_p.unlink()
            shutil.move(str(p), str(dest_p))
    (nuova / "versione.txt").write_text(f"{versione} {tipo}", encoding="utf-8")
    shutil.rmtree(BIN, ignore_errors=True)
    os.replace(nuova, BIN)
    shutil.rmtree(temp, ignore_errors=True)
    avanzamento(f"llama.cpp {versione} ({tipo}) installato")
    return versione


def da_link(testo):
    """Un modello da un link di Hugging Face (…/blob/main/x.gguf o …/resolve/main/x.gguf) o "utente/repo:file.gguf".
    Ritorna (repo, file): file può stare in una sottocartella del repo."""
    testo = (testo or "").strip()
    m = re.match(r"^https?://huggingface\.co/([\w.-]+/[\w.-]+)/(?:blob|resolve)/[\w.-]+/(.+\.gguf)(?:\?.*)?$", testo, re.I)
    if not m:
        m = re.match(r"^([\w.-]+/[\w.-]+):([^\s:]+\.gguf)$", testo, re.I)
    if not m:
        raise ValueError("serve un link di Hugging Face a un file .gguf, es. "
                         "https://huggingface.co/unsloth/Qwen3-8B-GGUF/blob/main/Qwen3-8B-Q4_K_M.gguf")
    repo, file = m.group(1), m.group(2)
    if ".." in file or file.startswith("/"):
        raise ValueError("percorso non valido")
    return repo, file


def misura(repo, file, contesto=None):
    """Quanta memoria vuole un GGUF di Hugging Face prima di scaricarlo e se ci sta in questo PC (misura_gguf.py):
    legge solo l'inizio del file. Contesto: quello delle impostazioni se non è dato."""
    import misura_gguf
    return misura_gguf.verdetto(misura_gguf.leggi(repo, file), contesto or carica()["contesto"], scheda(), ram())


def scarica_modello(repo, file, avanzamento=lambda testo, fatto=0, totale=0: None, nome_locale=None):
    """Scarica un GGUF da Hugging Face in server/llm/modelli e lo sceglie. Ritorna il nome del file."""
    nome_locale = nome_locale or file.rsplit("/", 1)[-1]
    url = f"https://huggingface.co/{repo}/resolve/main/{file}"
    scarica(url, MODELLI / nome_locale, lambda f, t: avanzamento(f"Scarico {nome_locale}", f, t))
    salva({"modello": nome_locale})
    avanzamento(f"{nome_locale} pronto")
    return nome_locale


def importa_modello(percorso):
    """Un GGUF già sul PC: lo collega (hard link, se no copia) in server/llm/modelli e lo sceglie."""
    p = Path(percorso).expanduser()
    if not p.is_file() or p.suffix.lower() != ".gguf":
        raise ValueError(f"non è un file .gguf: {p}")
    dest = MODELLI / p.name
    MODELLI.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        try:
            os.link(p, dest)
        except OSError:
            shutil.copy2(p, dest)
    salva({"modello": p.name})
    return p.name


# ---------------------------------------------------------------- accendere e spegnere

def comando_gestito(imp=None):
    imp = imp or carica()
    exe = eseguibile()
    if not exe:
        raise RuntimeError("llama.cpp non è installato (configurazione guidata > Cervello locale)")
    modello = imp.get("modello") or (modelli_scaricati() or [""])[0]
    if not modello or not (MODELLI / modello).exists():
        raise RuntimeError("nessun modello scaricato (configurazione guidata > Cervello locale)")
    cmd = [str(exe), "-m", str(MODELLI / modello), "--host", "127.0.0.1", "--port", str(int(imp["porta"])),
           "--alias", "worker", "-c", str(imp["contesto"]), "--jinja", "--reasoning", "off", "--no-webui",
           "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1", "--temp", "0.3", "--top-p", "0.9", "--top-k", "20"]
    versione = (BIN / "versione.txt").read_text(encoding="utf-8") if (BIN / "versione.txt").exists() else ""
    if versione.endswith(" cpu"):
        cmd += ["-ngl", "0"]
    else:
        cmd += ["-ngl", "99", "-fa", "on"]
    return cmd


def porta_libera(imp, log=print):
    """Se la porta del modello è presa da un altro programma (non llama-server) se ne sceglie una libera e si salva."""
    import rileva
    porta = int(imp["porta"])
    chi = rileva.chi_ascolta((porta,)).get(porta)
    if not chi or chi.lower().startswith("llama-server"):
        return imp
    libere = rileva.chi_ascolta(tuple(range(8100, 8200)))
    nuova = next((p for p, n in libere.items() if n is None), None)
    if not nuova:
        raise RuntimeError(f"la porta {porta} è occupata da {chi} e non ne trovo una libera")
    log(f"porta {porta} occupata da {chi}: uso la {nuova}")
    return salva({"porta": nuova})


def _pid_vivo(pid):
    try:
        import psutil
        p = psutil.Process(pid)
        return p.is_running() and "llama-server" in p.name().lower()
    except Exception:
        return False


def avvia(profilo="", attesa=300, log=print, guardiano=False):
    """Accende il modello locale e aspetta che risponda. True se l'ha acceso adesso (allora va spento con ferma()).
    guardiano: nella cartella del worker lascia lo spegnimento dopo 20 min senza richieste (fuori dall'emergenza)."""
    imp = carica()
    m = modo(imp)
    if m == "nessuno":
        raise RuntimeError("nessun modello locale configurato (configurazione guidata > Cervello locale)")
    if attivo(2, imp):
        return False
    if m == "esterno":
        raise RuntimeError(f"il server {imp['indirizzo']} non risponde: va acceso a mano")
    if m == "cartella":
        script = cartella_worker(imp) / "start-server.ps1"
        if not script.exists():
            raise RuntimeError(f"manca {script}")
        argomenti = ["-Mode", profilo] if profilo else []
        # L'uscita dello script in un file e non in una pipe: llama-server, lanciato con Start-Process, eredita le
        # maniglie aperte e con una pipe avvia() aspettava la fine dell'uscita, cioè lo spegnimento di llama-server:
        # non tornava mai, neanche col server pronto (2026-12-13, prova della modalità gioco del worker).
        with tempfile.TemporaryFile() as uscita:
            try:
                subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
                               + argomenti, stdin=subprocess.DEVNULL, stdout=uscita, stderr=subprocess.STDOUT,
                               timeout=attesa, creationflags=SENZA_FINESTRA,
                               # in emergenza è il cervello di Jarvis: lo spegnimento dopo 20 min senza richieste di
                               # start-server.ps1 (2026-12-12) non deve toglierlo. Gli altri script ignorano la
                               # variabile.
                               env=os.environ if guardiano else dict(os.environ, LLM_SENZA_SPEGNIMENTO="1"))
            except subprocess.TimeoutExpired:
                pass   # si guarda se risponde lo stesso
            uscita.seek(0)
            testo = uscita.read().decode("utf-8", "replace")
        if not attivo(5, imp):
            raise RuntimeError(testo[-300:] or "llama-server non risponde")
        return True
    imp = porta_libera(imp, log)
    cmd = comando_gestito(imp)
    CARTELLA.mkdir(parents=True, exist_ok=True)
    registro = open(CARTELLA / "llama-server.log", "wb")
    p = subprocess.Popen(cmd, stdout=registro, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         creationflags=SENZA_FINESTRA, cwd=str(BIN))
    registro.close()
    PID.write_text(str(p.pid), encoding="utf-8")
    log("llama-server avviato, pid", p.pid)
    fine = time.time() + attesa
    while time.time() < fine:
        if p.poll() is not None:
            coda = (CARTELLA / "llama-server.log").read_text(encoding="utf-8", errors="replace")[-400:]
            raise RuntimeError(f"llama-server si è chiuso (codice {p.returncode}): {coda}")
        if attivo(2, imp):
            return True
        time.sleep(1)
    raise RuntimeError(f"llama-server non pronto dopo {attesa} s (registro: {CARTELLA / 'llama-server.log'})")


def ferma():
    """Spegne il modello locale acceso dal pannello o dalla cartella del worker (libera la scheda video)."""
    imp = carica()
    m = modo(imp)
    if m == "cartella":
        script = cartella_worker(imp) / "stop-server.ps1"
        if script.exists():
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                           capture_output=True, timeout=60, creationflags=SENZA_FINESTRA)
        return
    if m == "gestito" or PID.exists():
        try:
            pid = int(PID.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return
        if _pid_vivo(pid):
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30,
                           creationflags=SENZA_FINESTRA)
        PID.unlink(missing_ok=True)


def prova(attesa=120, imp=None):
    """Una domanda vera con l'API di Anthropic (/v1/messages), come la fa Claude Code in emergenza."""
    imp = imp or carica()
    corpo = {"model": nome_modello(imp), "max_tokens": 40,
             "messages": [{"role": "user", "content": "Rispondi solo con: Ciao, sono il cervello locale di Jarvis."}]}
    r = urllib.request.Request(indirizzo(imp) + "/v1/messages", data=json.dumps(corpo).encode("utf-8"),
                               headers={"Content-Type": "application/json", "x-api-key": "jarvis-locale",
                                        "anthropic-version": "2023-06-01"})
    inizio = time.time()
    try:
        with urllib.request.urlopen(r, timeout=attesa) as risposta:
            d = json.loads(risposta.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"il server risponde {e.code}: serve l'API di Anthropic (/v1/messages). "
                           f"{e.read()[:200].decode('utf-8', 'replace')}")
    except (OSError, ValueError) as e:
        motivo = getattr(e, "reason", e)
        if isinstance(motivo, ConnectionRefusedError) or "10061" in str(motivo):
            raise RuntimeError(f"nessun server in ascolto su {indirizzo(imp)}: è acceso?")
        raise RuntimeError(f"il server {indirizzo(imp)} non risponde: {motivo}")
    testo = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text").strip()
    return {"testo": testo, "secondi": round(time.time() - inizio, 1)}
