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


def ha_nvidia() -> bool:
    """C'è una scheda NVIDIA con il suo driver (nvidia-smi risponde)?"""
    try:
        import modello_locale
        return bool(modello_locale.gpu())
    except Exception:
        return False


def installa_jarvis(lavoro):
    pip(lavoro, "requirements-jarvis.txt")
    if ha_nvidia():
        # le librerie CUDA (~1 GB) solo con una scheda NVIDIA, e senza bloccare: se non vanno Jarvis usa il processore
        lavoro.scrivi("Scheda NVIDIA trovata: aggiungo il riconoscimento vocale sulla scheda video…")
        try:
            pip(lavoro, "requirements-jarvis-nvidia.txt")
        except Exception as e:
            lavoro.scrivi(f"Librerie NVIDIA non installate ({e}): Jarvis userà il processore.")
    else:
        lavoro.scrivi("Nessuna scheda NVIDIA: il riconoscimento vocale userà il processore.")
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
    try:                                     # solo un avviso: se non si riesce a misurare si scarica lo stesso
        lavoro.scrivi(modello_locale.misura(repo, file)["testo"])
    except Exception as e:
        print("configura: misura non disponibile:", repr(e), file=sys.stderr)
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
    trovato = next((c for c in candidati if c and os.path.exists(c)), None)
    if trovato:
        return trovato
    try:                        # quello che porta con sé l'app Claude per Windows (jarvis/esecutore.py)
        from jarvis.esecutore import claude_app_desktop
        return claude_app_desktop()
    except Exception:
        return None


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


def impostazioni_jarvis():
    """jarvis.json letto da qui (Jarvis può essere spento): microfono, casse, quando usare il cervello locale."""
    try:
        return json.loads((SERVER / "jarvis.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def controlli(cfg, jarvis_risponde=lambda: False, tablet_visti=0, ultima=None, tablet_ip=(), carica_stato=None,
              ambiente=None):
    """Lo stato di ogni passo per la pagina. Ogni voce: id, titolo, ok (True = c'è, False = manca, None =
    facoltativo), dettaglio. Parte da quello che c'è su questo PC (ambiente = rileva.ambiente())."""
    import rileva

    def voce(id_, titolo, ok, dettaglio="", **extra):
        return dict(id=id_, titolo=titolo, ok=ok, dettaglio=dettaglio, **extra)

    amb = ambiente or {}
    exe = trova_claude()
    connesso, abbonamento = claude_accesso(exe)
    librerie = jarvis_librerie()
    afterburner = (PROGRAMMI_X86 / "MSI Afterburner" / "MSIAfterburner.exe").exists()
    rtss = (PROGRAMMI_X86 / "RivaTuner Statistics Server" / "RTSS.exe").exists()
    py = sys.version_info
    pyinfo = amb.get("python") or {"tipo": rileva.tipo_python()}
    sens = rileva.sensori(ultima, afterburner, rtss, bool(modello_locale.gpu()))
    imp_j = impostazioni_jarvis()
    solo_locale = imp_j.get("emergenza") == "sempre"
    # solo Gemini (voce e Maverick, dal 2026-12-16): Claude Code serve soltanto per i compiti lunghi, non è un passo
    # che manca
    solo_gemini = imp_j.get("modello_voce") == "gemini" and imp_j.get("modello_pilota") in ("live", "gemini")
    # senza tablet e senza una scelta a mano Jarvis usa microfono e casse del PC (jarvis/principale.py)
    senza_tablet = not cfg.get("abbinato")
    dove = {k: imp_j.get(k) or ("pc" if senza_tablet else "tablet") for k in ("microfono", "casse")}
    pubbliche = [r["scheda"] for r in amb.get("rete", []) if not r["privata"]]
    conflitti = amb.get("conflitti", [])
    usb = any(ip in ("127.0.0.1", "::1") for ip in tablet_ip)
    wifi = [ip for ip in tablet_ip if ip not in ("127.0.0.1", "::1")]
    adb = bool(shutil.which("adb") or any(os.path.exists(p) for p in (
        r"C:\platform-tools\adb.exe", os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"))))
    carica_ok = any(v.get("carica") is not None for v in (carica_stato or {}).values())
    py_casa = python_casa()
    return {
        "pannello": [
            voce("python", "Python", py >= (3, 9), f"{py.major}.{py.minor}.{py.micro} ({pyinfo['tipo']})"
                 + ("" if py >= (3, 9) else ": serve il 3.9 o più nuovo")),
            voce("psutil", "Libreria psutil (CPU, RAM, rete)", _modulo("psutil")),
            voce("avvio", "Parte da solo all'accesso a Windows", attivita("Pannello PC"),
                 "attività pianificata \"Pannello PC\""),
            voce("sensori", "Cosa arriva al tablet", True if sens["funziona"] and not sens["manca"] else None,
                 sens.get("nota") or ("c'è: " + ", ".join(sens["funziona"])
                                      + (". Manca: " + "; ".join(sens["manca"]) if sens["manca"] else "")),
                 **({"link": "https://www.msi.com/Landing/afterburner"} if not afterburner else {})),
            voce("rete", "Rete", False if pubbliche else True,
                 ("rete \"Pubblica\" su " + ", ".join(pubbliche) + ": Windows blocca il tablet. Impostazioni di Windows > "
                  "Rete e Internet > la tua rete > Tipo di profilo: Privata") if pubbliche else
                 ("privata: il tablet può trovare il PC" if amb.get("rete") else "")),
            voce("porte", "Porte del pannello", False if conflitti else True,
                 "; ".join(f"la {c['porta']} ({c['per']}) è occupata da {c['processo']}" for c in conflitti)
                 + (": chiudi quel programma, o cambia \"porta\" in config.json (il cervello locale ne sceglie "
                    "un'altra da solo)" if conflitti else "") or "47800 pannello, 47802 Jarvis, 8099 cervello locale"),
        ],
        "tablet": [
            # senza tablet il resto funziona (Maverick, voce dal PC): è facoltativo, non un passo che manca
            voce("abbinato", "Tablet abbinato", True if cfg.get("abbinato") else None,
                 ("collegato via USB" if usb else "") + (" e " if usb and wifi else "")
                 + (("in Wi-Fi (" + ", ".join(wifi) + ")") if wifi else "")
                 + ("" if tablet_visti else ("non collegato adesso" if cfg.get("abbinato") else
                                             "facoltativo: senza tablet Jarvis ascolta e parla con il PC")),
                 link=RELEASE_APK),
            voce("carica", "Carica ferma all'87% e schermo che segue il PC", True if carica_ok else None,
                 "attivo" if carica_ok else
                 "facoltativo: serve un tablet con root (LineageOS userdebug) collegato via USB"
                 + ("" if adb else " e adb sul PC (Android platform-tools)")
                 + ". Senza, il resto funziona: il tablet resta acceso e carica normalmente"),
        ],
        "jarvis": [
            voce("librerie", "Librerie di Jarvis (~3 GB)", librerie, "" if librerie else "si installano da qui"),
            voce("claude", "Claude Code", True if exe else (None if solo_gemini else False),
                 (exe + (" (quello dell'app Claude)" if "Claude-Data" in exe else "")) if exe else
                 "facoltativo con solo Gemini: serve per i compiti lunghi" if solo_gemini else
                 "serve anche per il solo cervello locale: è gratis, l'abbonamento no",
                 link="https://claude.com/claude-code"),
            voce("accesso", "Accesso a Claude",
                 None if (solo_locale or solo_gemini) and not connesso else (connesso if exe else False),
                 "non serve: Jarvis usa solo il cervello locale" if solo_locale and not connesso else
                 "facoltativo: con solo Gemini serve per i compiti lunghi" if solo_gemini and not connesso else
                 # il Claude Code dell'app Claude non ha un accesso suo: l'app lo dà solo alle sue sessioni
                 "manca l'accesso, una volta sola: «Accedi a Claude» (l'app Claude non lo passa a Jarvis)"
                 if exe and "Claude-Data" in exe and not connesso else
                 (f"abbonamento {abbonamento}" if connesso and abbonamento else
                  "" if connesso else "senza abbonamento Claude: \"Solo cervello locale\" qui sotto"),
                 solo_locale=solo_locale),
            voce("audio", "Dove ascolta e parla",  True,
                 f"microfono: {'PC' if dove['microfono'] == 'pc' else 'tablet'} · "
                 f"casse: {'PC' if dove['casse'] == 'pc' else 'tablet'} · parla e capisce l'italiano",
                 microfono=dove["microfono"], casse=dove["casse"],
                 microfono_pc=imp_j.get("microfono_pc", ""), casse_pc=imp_j.get("casse_pc", "")),
            voce("acceso", "Jarvis acceso", jarvis_risponde() if librerie else False,
                 "disattivato in config.json" if cfg.get("jarvis") is False else ""),
        ],
        "extra": [
            voce("casa", "Casa: luci e TV con Alexa", True if (SERVER / "casa-librerie").exists()
                 or _modulo("aioamazondevices") else None,
                 "poi l'accesso ad Amazon nelle impostazioni, sezione Casa" if py_casa else
                 "serve Python 3.12 o più nuovo (la libreria di Alexa non va sul " +
                 f"{py.major}.{py.minor}): installalo, il pannello resta sul suo", python312=bool(py_casa)),
            voce("gesti", "Gesti della mano davanti al tablet (~500 MB)",
                 True if (SERVER / "gesti-librerie" / "mediapipe").exists() else None,
                 "poi si accendono nelle impostazioni, sezione Gesti"),
            voce("apollo", "Apollo (secondo monitor)", True if (PROGRAMMI / "Apollo" / "sunshine.exe").exists()
                 else None, "e Artemis sul tablet", link="https://github.com/ClassicOldSong/Apollo/releases/latest"),
            voce("xr", "Jarvis XR per Meta Quest 3", None, "nelle impostazioni, sezione Jarvis: niente da installare"),
            voce("iphone", "Jarvis su iPhone e Apple Watch", None,
                 "nelle impostazioni, sezione Jarvis; l'app dalle release jarvis-ios", link=RELEASE_APK.rsplit("/", 1)[0]),
        ],
        "nascosti": list(cfg.get("configura_nascosti") or []),
        "jarvis_imp": {
            "emergenza": imp_j.get("emergenza", "auto"),
            "modello_emergenza": imp_j.get("modello_emergenza", "27b"),
            "cartella_lavoro": imp_j.get("cartella_lavoro", ""),
            "modello_pilota": imp_j.get("modello_pilota", "live"),
            "modello_voce": imp_j.get("modello_voce", "haiku"),
            "velocita_pilota": imp_j.get("velocita_pilota", "normale"),
            "profilo_modelli": imp_j.get("profilo_modelli", "personalizzato"),
            "gemini_pronto": _gemini_pronto(),
        },
    }


def _gemini_pronto():
    try:
        from jarvis import gemini
        return bool(gemini.chiave())
    except Exception:
        return False


# ---------------------------------------------------------------- terminale per le cose interattive

def apri_terminale(comando):
    """Una finestra di PowerShell visibile (accesso a Claude: si apre il browser e serve l'utente)."""
    subprocess.Popen(["powershell.exe", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", comando],
                     creationflags=NUOVA_CONSOLE, cwd=str(RADICE))


def accedi_claude():
    exe = trova_claude()
    if not exe:
        raise RuntimeError("Claude Code non è installato")
    apri_terminale("& '" + exe.replace("'", "''") + "' auth login")   # un apostrofo nel nome utente (D'Amico)


def installa_claude():
    # l'installatore ufficiale per Windows (https://claude.com/claude-code), poi l'accesso nella stessa finestra
    apri_terminale("irm https://claude.ai/install.ps1 | iex; "
                   "& \"$env:USERPROFILE\\.local\\bin\\claude.exe\" auth login")


def installa_python312():
    apri_terminale("winget install --id Python.Python.3.12 --scope user --accept-package-agreements "
                   "--accept-source-agreements; 'Fatto: torna alla configurazione guidata e premi Installa'")


NASCONDIBILI = {"tablet", "casa", "gesti", "apollo", "xr", "iphone", "afterburner"}


def nascondi(cfg, id_, nascosto=True):
    """"Non mi serve": il passo o la voce sparisce dalla pagina (e non conta come mancante). In config.json."""
    if id_ not in NASCONDIBILI:
        raise ValueError(f"non si può nascondere {id_}")
    nascosti = set(cfg.get("configura_nascosti") or [])
    nascosti = nascosti | {id_} if nascosto else nascosti - {id_}
    cfg["configura_nascosti"] = sorted(nascosti)
    return cfg["configura_nascosti"]


CHIAVI_JARVIS = {"emergenza": ("auto", "sempre", "mai"), "microfono": ("tablet", "pc"), "casse": ("tablet", "pc"),
                 "modello_emergenza": ("27b", "27b-mtp"), "microfono_pc": None, "casse_pc": None, "cartella_lavoro": None,
                 "modello_pilota": ("live", "gemini", "sonnet", "haiku"),
                 "velocita_pilota": ("prudente", "normale", "razzo"),
                 "profilo_modelli": ("personalizzato", "gemini_claude", "solo_claude", "gemini", "locale"),
                 "gemini_chiave": None}


def imposta_jarvis(dati, token, porta, acceso):
    """Le impostazioni di Jarvis che servono alla configurazione (cervello, microfono e casse, cartella di lavoro).
    Jarvis acceso: gliele manda lui (le salva e le applica subito). Spento: si scrivono in jarvis.json, che legge
    all'avvio. La chiave Gemini si salva separatamente in jarvis-dati/gemini.json, mai in jarvis.json."""
    nuove = {}
    chiave_gemini = None
    ha_chiave_gemini = False
    for k, v in (dati or {}).items():
        if k not in CHIAVI_JARVIS:
            raise ValueError(f"impostazione di Jarvis non prevista qui: {k}")
        if k == "gemini_chiave":
            ha_chiave_gemini = True
            chiave_gemini = str(v or "").strip()[:300]
            continue
        if CHIAVI_JARVIS[k] and v not in CHIAVI_JARVIS[k]:
            raise ValueError(f"valore non valido per {k}: {v}")
        if k == "cartella_lavoro" and v and not Path(str(v)).expanduser().is_dir():
            raise ValueError(f"la cartella non esiste: {v}")
        nuove[k] = str(v)
    if ha_chiave_gemini:
        from jarvis import gemini
        gemini.salva_chiave(chiave_gemini)
    if not nuove:
        return {"salvate": {"gemini_chiave": bool(chiave_gemini)}, "dove": "jarvis-dati/gemini.json"}
    if acceso:
        import urllib.error
        import urllib.request
        r = urllib.request.Request(f"http://127.0.0.1:{porta}/jarvis/impostazioni", method="POST",
                                   data=json.dumps(nuove).encode("utf-8"),
                                   headers={"X-Token": token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=15) as risposta:
                risposta.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Jarvis non le ha accettate: {e.read()[:200].decode('utf-8', 'replace')}")
        return {"salvate": nuove, "dove": "jarvis"}
    imp = impostazioni_jarvis()
    from jarvis import profili   # un profilo scelto a Jarvis spento: tutti i suoi valori in jarvis.json
    imp.update(profili.espandi(nuove, imp))
    f = SERVER / "jarvis.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(imp, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, f)
    return {"salvate": nuove, "dove": "jarvis.json"}
