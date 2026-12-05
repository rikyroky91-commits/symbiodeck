"""Configurazione guidata (pagina /configura, solo dal PC con la chiave delle impostazioni).

Controlla cosa c'è e cosa manca (pannello, tablet, Jarvis, cervello locale, extra) e installa le parti facoltative in
sottofondo, con l'avanzamento che la pagina legge ogni secondo: le stesse cose di installa.ps1, ma con un clic, così
chi salta una domanda all'installazione la può fare dopo. Il cervello locale sta in modello_locale.py.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import modello_locale

SERVER = Path(__file__).resolve().parent
RADICE = SERVER.parent
SENZA_FINESTRA = 0x08000000 if os.name == "nt" else 0
NUOVA_CONSOLE = 0x00000010 if os.name == "nt" else 0
RELEASE_APK = "https://github.com/rikyroky91-commits/symbiodeck/releases/latest"
PROGRAMMI_X86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
PROGRAMMI = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
LIBRERIE_JARVIS = ("openwakeword", "faster_whisper", "edge_tts", "sounddevice")


# ---------------------------------------------------------------- lavori in sottofondo

class Lavoro:
    """Un'installazione o uno scaricamento: testo, avanzamento (byte o righe), le ultime righe del registro."""

    def __init__(self, nome):
        self.nome, self.testo, self.fatto, self.totale = nome, "Avvio…", 0, 0
        self.righe, self.errore, self.finito, self.inizio = [], "", False, time.time()

    def scrivi(self, testo, fatto=0, totale=0):
        self.testo, self.fatto, self.totale = testo, fatto, totale
        if not self.righe or self.righe[-1] != testo:
            if self.righe and self.righe[-1].split(" ")[0] == testo.split(" ")[0] == "Scarico":
                self.righe[-1] = testo        # "Scarico x" ripetuto con i byte: una riga sola
            else:
                self.righe = (self.righe + [testo])[-60:]

    def stato(self):
        return {"nome": self.nome, "testo": self.testo, "fatto": self.fatto, "totale": self.totale,
                "righe": self.righe[-14:], "errore": self.errore, "finito": self.finito,
                "secondi": round(time.time() - self.inizio)}


LAVORI = {}
_blocco = threading.Lock()


def avvia_lavoro(nome, funzione, log=print):
    """Fa partire funzione(lavoro) in un thread. Uno per nome alla volta."""
    with _blocco:
        gia = LAVORI.get(nome)
        if gia and not gia.finito:
            raise RuntimeError("già in corso")
        lavoro = LAVORI[nome] = Lavoro(nome)

    def corri():
        try:
            funzione(lavoro)
            lavoro.scrivi("✓ Fatto")
        except Exception as e:
            lavoro.errore = str(e) or repr(e)
            lavoro.scrivi("✗ " + lavoro.errore)
            log(f"configura: {nome} non riuscito:", repr(e))
        finally:
            lavoro.finito = True

    threading.Thread(target=corri, daemon=True, name=f"configura-{nome}").start()
    return lavoro.stato()


def lavori():
    return {n: l.stato() for n, l in LAVORI.items()}


def esegui(lavoro, cmd, env=None, cwd=None, attesa=3600):
    """Un comando con l'uscita riga per riga nel registro del lavoro. Errore se non finisce bene."""
    lavoro.scrivi("$ " + " ".join(str(c) for c in cmd)[:200])
    p = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", env=env, cwd=cwd, creationflags=SENZA_FINESTRA,
                         stdin=subprocess.DEVNULL)
    fine = time.time() + attesa
    for riga in p.stdout:
        riga = riga.strip()
        if riga:
            lavoro.scrivi(riga[:200])
        if time.time() > fine:
            p.kill()
            raise RuntimeError("troppo tempo")
    if p.wait() != 0:
        raise RuntimeError(f"comando non riuscito (codice {p.returncode}): {' '.join(str(c) for c in cmd)[:120]}")


def pip(lavoro, requisiti, python=None, destinazione=None):
    cmd = [python or sys.executable, "-m", "pip", "install", "--upgrade", "--disable-pip-version-check",
           "--progress-bar", "off", "-r", str(RADICE / requisiti)]
    env = dict(os.environ)
    if destinazione:
        # --target e non --user: il Python dello Store (e pip.ini con user=yes) aggiungerebbe --user, che con --target
        # dà errore (come in installa.ps1)
        cmd += ["--target", str(destinazione)]
        env["PIP_USER"] = "0"
    else:
        cmd += ["--user"]
    esegui(lavoro, cmd, env=env)


# ---------------------------------------------------------------- le singole installazioni

def installa_base(lavoro):
    pip(lavoro, "requirements.txt")


def installa_avvio(lavoro):
    """L'attività pianificata "Pannello PC" all'accesso (come installa.ps1, senza amministratore)."""
    vbs = SERVER / "avvia-pannello.vbs"
    script = ("$a = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument ('\"' + $env:VBS + '\"') "
              "-WorkingDirectory $env:CARTELLA; $t = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME; "
              "$r = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
              "-ExecutionTimeLimit ([TimeSpan]::Zero); Register-ScheduledTask -TaskName 'Pannello PC' -Action $a "
              "-Trigger $t -Settings $r -Force | Out-Null; 'attività registrata'")
    esegui(lavoro, ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
           env=dict(os.environ, VBS=str(vbs), CARTELLA=str(SERVER)))


def installa_jarvis(lavoro):
    pip(lavoro, "requirements-jarvis.txt")
    lavoro.scrivi("Scarico la parola chiave \"Hey Jarvis\"…")
    esegui(lavoro, [sys.executable, "-c",
                    "import openwakeword.utils as u; u.download_models(model_names=['hey_jarvis'])"])
    lavoro.scrivi("Scarico la voce italiana per quando Internet non c'è (Piper)…")
    piper = SERVER / "jarvis-dati" / "piper"
    piper.mkdir(parents=True, exist_ok=True)
    esegui(lavoro, [sys.executable, "-m", "piper.download_voices", "--download-dir", piper, "it_IT-paola-medium"])


def python_casa():
    """Il Python per Alexa: la libreria vuole il 3.12 o più nuovo. [eseguibile, argomenti…] o None."""
    if sys.version_info >= (3, 12):
        return [sys.executable]
    if shutil.which("py"):
        for minore in range(16, 11, -1):
            r = subprocess.run(["py", f"-3.{minore}", "-c", "pass"], capture_output=True, creationflags=SENZA_FINESTRA)
            if r.returncode == 0:
                return ["py", f"-3.{minore}"]
    return None


def installa_casa(lavoro):
    py = python_casa()
    if not py:
        raise RuntimeError("serve Python 3.12 o più nuovo: installalo (winget install Python.Python.3.12) e riprova")
    if py == [sys.executable]:
        pip(lavoro, "requirements-casa.txt")
    else:
        # in server\casa-librerie, dove casa.py le cerca: il Python dello Store nasconde AppData\Roaming ai processi
        # che avvia, e l'altro Python non vedrebbe le librerie installate con --user
        esegui(lavoro, py + ["-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "--progress-bar",
                             "off", "--target", SERVER / "casa-librerie", "-r", RADICE / "requirements-casa.txt"],
               env=dict(os.environ, PIP_USER="0"))


def installa_gesti(lavoro):
    pip(lavoro, "requirements-gesti.txt", destinazione=SERVER / "gesti-librerie")
    lavoro.scrivi("Provo il riconoscitore (scarica il modello)…")
    r = subprocess.run([sys.executable, str(SERVER / "gesti_processo.py")], input="", capture_output=True, text=True,
                       timeout=300, creationflags=SENZA_FINESTRA)
    prima = (r.stdout or "").strip().splitlines()[:1]
    if not prima or '"pronto"' not in prima[0]:
        raise RuntimeError("riconoscitore non pronto: " + ((r.stderr or r.stdout or "")[-200:]))


def installa_llama(lavoro):
    modello_locale.installa_llama(lavoro.scrivi)


def scarica_modello(lavoro, repo, file):
    modello_locale.scarica_modello(repo, file, lavoro.scrivi)
    if modello_locale.carica().get("modo") in ("", "nessuno"):
        modello_locale.salva({"modo": "gestito"})


def avvia_modello(lavoro):
    lavoro.scrivi("Accendo il modello locale (il primo avvio carica il modello: anche un minuto)…")
    modello_locale.avvia(log=lambda *a: lavoro.scrivi(" ".join(str(x) for x in a)))
    lavoro.scrivi("Provo una domanda…")
    r = modello_locale.prova()
    lavoro.scrivi(f"Risposta in {r['secondi']} s: {r['testo'][:150]}")


# ---------------------------------------------------------------- controlli

def _modulo(nome):
    try:
        return importlib.util.find_spec(nome) is not None
    except (ImportError, ValueError):
        return False


def jarvis_librerie():
    """In un processo nuovo: le librerie installate adesso con --user il pannello già acceso non le vede."""
    if all(_modulo(m) for m in LIBRERIE_JARVIS):
        return True
    try:
        return subprocess.run([sys.executable, "-c", "import " + ", ".join(LIBRERIE_JARVIS)], capture_output=True,
                              timeout=60, creationflags=SENZA_FINESTRA).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def trova_claude():
    candidati = [shutil.which("claude"), str(Path.home() / ".local" / "bin" / "claude.exe"),
                 os.path.expandvars(r"%APPDATA%\npm\claude.cmd")]
    return next((c for c in candidati if c and os.path.exists(c)), None)


def claude_accesso(exe):
    """(connesso, tipo di abbonamento) da `claude auth status`. Niente email: la pagina non ne ha bisogno."""
    if not exe:
        return False, ""
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=30,
                           creationflags=SENZA_FINESTRA)
        d = json.loads(r.stdout or "{}")
        return bool(d.get("loggedIn")), d.get("subscriptionType") or d.get("authMethod") or ""
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return (Path.home() / ".claude" / ".credentials.json").exists(), ""


def attivita(nome):
    try:
        return subprocess.run(["schtasks", "/query", "/tn", nome], capture_output=True, timeout=10,
                              creationflags=SENZA_FINESTRA).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def controlli(cfg, jarvis_risponde=lambda: False, tablet_visti=0):
    """Lo stato di ogni passo per la pagina. Ogni voce: id, titolo, ok (True/False/None = facoltativo), dettaglio."""
    def voce(id_, titolo, ok, dettaglio="", **extra):
        return dict(id=id_, titolo=titolo, ok=ok, dettaglio=dettaglio, **extra)

    exe = trova_claude()
    connesso, abbonamento = claude_accesso(exe)
    librerie = jarvis_librerie()
    afterburner = (PROGRAMMI_X86 / "MSI Afterburner" / "MSIAfterburner.exe").exists()
    rtss = (PROGRAMMI_X86 / "RivaTuner Statistics Server" / "RTSS.exe").exists()
    py = sys.version_info
    return {
        "pannello": [
            voce("python", "Python", py >= (3, 9), f"{py.major}.{py.minor}.{py.micro}"
                 + ("" if py >= (3, 9) else ": serve il 3.9 o più nuovo (winget install Python.Python.3.12)")),
            voce("psutil", "Libreria psutil (CPU, RAM, rete)", _modulo("psutil")),
            voce("avvio", "Parte da solo all'accesso a Windows", attivita("Pannello PC"),
                 "attività pianificata \"Pannello PC\""),
            voce("afterburner", "MSI Afterburner (temperatura della CPU)", True if afterburner else None,
                 "" if afterburner else "facoltativo: senza, niente temperatura della CPU",
                 link="https://www.msi.com/Landing/afterburner"),
            voce("rtss", "RivaTuner (FPS nei giochi)", True if rtss else None,
                 "" if rtss else "facoltativo: si installa insieme ad Afterburner"),
        ],
        "tablet": [
            voce("abbinato", "Tablet abbinato", bool(cfg.get("abbinato")),
                 f"{tablet_visti} collegato adesso" if tablet_visti else "", link=RELEASE_APK),
        ],
        "jarvis": [
            voce("librerie", "Librerie di Jarvis (~3 GB)", librerie, "" if librerie else "si installano da qui"),
            voce("claude", "Claude Code", bool(exe), exe or "", link="https://claude.com/claude-code"),
            voce("accesso", "Accesso a Claude", connesso if exe else False,
                 f"abbonamento {abbonamento}" if connesso and abbonamento else ""),
            voce("acceso", "Jarvis acceso", jarvis_risponde() if librerie else False,
                 "disattivato in config.json" if cfg.get("jarvis") is False else ""),
        ],
        "extra": [
            voce("casa", "Casa: luci e TV con Alexa", True if (SERVER / "casa-librerie").exists()
                 or _modulo("aioamazondevices") else None, "poi l'accesso ad Amazon nelle impostazioni, sezione Casa"),
            voce("gesti", "Gesti della mano davanti al tablet (~500 MB)",
                 True if (SERVER / "gesti-librerie" / "mediapipe").exists() else None,
                 "poi si accendono nelle impostazioni, sezione Gesti"),
            voce("apollo", "Apollo (secondo monitor)", True if (PROGRAMMI / "Apollo" / "sunshine.exe").exists()
                 else None, "e Artemis sul tablet", link="https://github.com/ClassicOldSong/Apollo/releases/latest"),
        ],
    }


# ---------------------------------------------------------------- terminale per le cose interattive

def apri_terminale(comando):
    """Una finestra di PowerShell visibile (accesso a Claude: si apre il browser e serve l'utente)."""
    subprocess.Popen(["powershell.exe", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", comando],
                     creationflags=NUOVA_CONSOLE, cwd=str(RADICE))


def accedi_claude():
    exe = trova_claude()
    if not exe:
        raise RuntimeError("Claude Code non è installato")
    apri_terminale(f"& '{exe}' auth login")


def installa_claude():
    # l'installatore ufficiale per Windows (https://claude.com/claude-code), poi l'accesso nella stessa finestra
    apri_terminale("irm https://claude.ai/install.ps1 | iex; "
                   "& \"$env:USERPROFILE\\.local\\bin\\claude.exe\" auth login")
