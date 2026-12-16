"""App desktop di Symbiodeck: web/app.html (Jarvis completo, pannello, casa, configurazione e i tasti Maverick e
Turbo) in una finestra sua, senza barre del browser. Funziona anche senza tablet.

Non è un programma a parte con un'altra interfaccia da tenere allineata: è la stessa pagina del server, aperta da
Edge o Chrome in modalità app (`--app=`), che su Windows 10/11 c'è sempre. Se il server del pannello è spento lo
avvia (attività pianificata «Pannello PC», se no avvia-pannello.vbs) e aspetta che risponda.

    pythonw app_desktop.py [--scheda jarvis|pannello|configura]

Il collegamento «Symbiodeck» sul Desktop e nel menu Start lo crea `pannello.py --collegamenti`
(crea_collegamento qui sotto). La chiave del PC resta in config.json: non sta nel collegamento."""
import json
import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

QUI = Path(__file__).resolve().parent
CONFIG = QUI / "config.json"
# «Chiudi Jarvis» (menu della sfera o dell'icona vicino all'orologio) lascia questo file: il pannello non riavvia
# Jarvis finché c'è. Aprire Symbiodeck lo toglie, e Jarvis riparte in pochi secondi.
JARVIS_CHIUSO = QUI / "jarvis-dati" / "chiuso-dall-utente"
PORTA = 47800
SCHEDE = ("jarvis", "pannello", "configura")
NOME = "Symbiodeck"


def browser_candidati(env=None):
    """I browser che sanno aprire una pagina come app (--app=), in ordine: Edge, Chrome, Brave."""
    env = os.environ if env is None else env
    radici = [env.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA") if env.get(k)]
    relativi = (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
                r"BraveSoftware\Brave-Browser\Application\brave.exe")
    return [os.path.join(r, rel) for rel in relativi for r in radici]


def trova_browser(env=None, esiste=os.path.isfile):
    return next((p for p in browser_candidati(env) if esiste(p)), None)


def indirizzo(chiave, porta=PORTA, scheda=""):
    q = f"?scheda={scheda}" if scheda in SCHEDE else ""
    return f"http://127.0.0.1:{int(porta)}/app{q}#{chiave}"


def comando(browser, url):
    return [browser, f"--app={url}", "--window-size=1360,880"]


def leggi_config(percorso=CONFIG):
    try:
        return json.loads(Path(percorso).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def risponde(porta, attesa=1.0):
    try:
        with socket.create_connection(("127.0.0.1", int(porta)), timeout=attesa):
            return True
    except OSError:
        return False


def python_console(eseguibile=None):
    """python.exe accanto a quello che esegue l'app (il collegamento usa pythonw.exe): il pannello parte con lo
    stesso Python, quindi con le stesse librerie anche in un ambiente virtuale. python.exe e non pythonw: è quello
    consentito dal firewall sulla rete privata."""
    p = Path(eseguibile or sys.executable)
    console = p.with_name("python.exe")
    return str(console if console.is_file() else p)


def avvia_server(porta, aspetta=20.0, avvia=None, risponde=risponde):
    """Il server del pannello, se è spento: True quando risponde."""
    if risponde(porta):
        return True
    if avvia is None:
        def avvia():
            nascosto = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            r = subprocess.run(["schtasks", "/Run", "/TN", "Pannello PC"], capture_output=True, check=False,
                               creationflags=nascosto)
            if r.returncode != 0:
                subprocess.Popen(["wscript.exe", str(QUI / "avvia-pannello.vbs"), python_console()], cwd=str(QUI))
    try:
        avvia()
    except OSError:
        return False
    fine = time.monotonic() + aspetta
    while time.monotonic() < fine:
        if risponde(porta):
            return True
        time.sleep(0.5)
    return False


def apri(scheda="", cfg=None, browser=None, lancia=subprocess.Popen, apri_url=webbrowser.open, server=avvia_server):
    """Apre la finestra dell'app. Senza chiave nel config.json (pannello mai avviato) apre lo stesso: la pagina dice
    cosa fare. Restituisce il comando usato (o l'indirizzo, se nessun browser sa fare le app)."""
    cfg = leggi_config() if cfg is None else cfg
    porta = int(cfg.get("porta", PORTA))
    server(porta)
    url = indirizzo(cfg.get("token_pc", ""), porta, scheda)
    browser = browser or trova_browser()
    if browser:
        cmd = comando(browser, url)
        lancia(cmd)
        return cmd
    apri_url(url)
    return url


def _icona():
    """symbiodeck.ico accanto a questo file, dall'icona di Jarvis (serve Pillow; senza, il collegamento usa quella di
    Python)."""
    ico = QUI / "symbiodeck.ico"
    if ico.is_file():
        return str(ico)
    try:
        from PIL import Image
        Image.open(QUI.parent / "web" / "icone" / "jarvis-xr-192.png").save(
            ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128)])
        return str(ico)
    except Exception:   # Pillow mancante o PNG illeggibile: l'icona non è indispensabile
        return ""


def crea_collegamento(cartelle, python=None):
    """«Symbiodeck.lnk» in ogni cartella (Desktop, menu Start): pythonw app_desktop.py, senza finestre nere. I valori
    passano a PowerShell come variabili d'ambiente, non dentro lo script."""
    python = Path(python or sys.executable)
    finestra = python.with_name("pythonw.exe")
    eseguibile = str(finestra if finestra.is_file() else python)
    icona = _icona() or eseguibile
    script = ("$w = New-Object -ComObject WScript.Shell; $s = $w.CreateShortcut($env:SD_LNK); "
              "$s.TargetPath = $env:SD_EXE; $s.Arguments = $env:SD_ARG; $s.WorkingDirectory = $env:SD_DIR; "
              "$s.IconLocation = $env:SD_ICO; $s.Description = $env:SD_DESC; $s.Save()")
    fatti = []
    for c in cartelle:
        if not Path(c).is_dir():
            continue
        lnk = Path(c) / f"{NOME}.lnk"
        env = dict(os.environ, SD_LNK=str(lnk), SD_EXE=eseguibile, SD_ARG=f'"{QUI / "app_desktop.py"}"',
                   SD_DIR=str(QUI), SD_ICO=icona,
                   SD_DESC="Symbiodeck: Jarvis, Maverick, pannello e configurazione in una finestra")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env=env, check=False,
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0:
            fatti.append(lnk)
            print("creato", lnk)
        else:
            print("collegamento non creato:", lnk, (r.stderr or b"").decode("utf-8", "replace")[:200])
    return fatti


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        JARVIS_CHIUSO.unlink()
    except OSError:
        pass
    scheda = argv[argv.index("--scheda") + 1] if "--scheda" in argv[:-1] else ""
    apri(scheda)


if __name__ == "__main__":
    main()
