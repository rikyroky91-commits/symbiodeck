"""App desktop di Symbiodeck: web/app.html (inizio con tour e primi passi, Jarvis, tutte le funzioni spiegate, mani,
impostazioni, tablet e casa, installazione) in una finestra sua, senza barre del browser. Funziona anche senza tablet.

Non è un programma a parte con un'altra interfaccia da tenere allineata: è la stessa pagina del server, aperta da
Edge o Chrome in modalità app (`--app=`), che su Windows 10/11 c'è sempre. Se il server del pannello è spento lo
avvia (attività pianificata «Pannello PC», se no avvia-pannello.vbs) e aspetta che risponda.

    pythonw app_desktop.py [--scheda inizio|jarvis|scopri|mani|regola|holodesk|moduli|automazioni|pannello|configura]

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
SCHEDE = ("inizio", "jarvis", "scopri", "mani", "regola", "holodesk", "moduli", "automazioni", "pannello", "configura")   # = PAGINE di web/app.js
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


def trova_csc():
    """Trova il compilatore C# integrato in Windows (.NET Framework 4.x), senza installare nulla."""
    if os.name != "nt":
        return None
    root = Path(os.environ.get("SystemRoot") or r"C:\Windows")
    for sub in ("Microsoft.NET\\Framework64", "Microsoft.NET\\Framework"):
        base = root / sub
        if not base.is_dir():
            continue
        for csc in sorted(base.glob("v4*\\csc.exe"), reverse=True):
            if csc.is_file():
                return str(csc)
    return None


def _c_string(s: str) -> str:
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def compila_exe(destinazione=None, python=None, portabile=False):
    """Compila il launcher nativo `Symbiodeck.exe` (~27 KB, zero console, icona inclusa) usando csc.exe di Windows.
    Con portabile=True non incorpora percorsi locali del PC (ideale per distribuirlo nella repo)."""
    csc = trova_csc()
    if not csc:
        return None
    dest = Path(destinazione) if destinazione else (QUI.parent / f"{NOME}.exe")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if portabile:
        default_pyw, default_root = "", ""
    else:
        py_path = Path(python or sys.executable)
        pyw = py_path.with_name("pythonw.exe")
        default_pyw = str(pyw if pyw.is_file() else py_path)
        default_root = str(QUI.parent)
    ico = _icona()

    cs = f"""using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class SymbiodeckLauncher {{
    static readonly string DefaultRoot = {_c_string(default_root)};
    static readonly string DefaultPyw = {_c_string(default_pyw)};

    [STAThread]
    static int Main(string[] args) {{
        string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\\\');
        string script = Path.Combine(baseDir, "server\\\\app_desktop.py");
        if (!File.Exists(script) && !string.IsNullOrEmpty(DefaultRoot)) {{
            script = Path.Combine(DefaultRoot, "server\\\\app_desktop.py");
        }}
        if (!File.Exists(script)) {{
            MessageBox.Show("Symbiodeck non trovato.\\nEsegui installa.cmd nella cartella del progetto.",
                            "Symbiodeck", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return 1;
        }}
        string rootDir = Path.GetDirectoryName(Path.GetDirectoryName(script));
        string pyw = null;
        string[] cand = new string[] {{
            DefaultPyw,
            Path.Combine(rootDir, ".venv\\\\Scripts\\\\pythonw.exe"),
            Path.Combine(Path.GetDirectoryName(rootDir) ?? "", "symbiodeck-venv\\\\Scripts\\\\pythonw.exe")
        }};
        foreach (string c in cand) {{
            if (!string.IsNullOrEmpty(c) && File.Exists(c)) {{ pyw = c; break; }}
        }}
        if (pyw == null) pyw = "pythonw.exe";

        string extra = "";
        foreach (string a in args) {{
            extra += " \\"" + a.Replace("\\"", "\\\\\\"") + "\\"";
        }}
        var psi = new ProcessStartInfo {{
            FileName = pyw,
            Arguments = "\\"" + script + "\\"" + extra,
            WorkingDirectory = Path.Combine(rootDir, "server"),
            UseShellExecute = false,
            CreateNoWindow = true
        }};
        try {{
            Process.Start(psi);
            return 0;
        }} catch {{
            try {{
                psi.FileName = "pyw.exe";
                Process.Start(psi);
                return 0;
            }} catch {{
                string inst = Path.Combine(rootDir, "installa.cmd");
                if (File.Exists(inst)) {{
                    if (MessageBox.Show("Python non trovato. Vuoi avviare installa.cmd?", "Symbiodeck",
                                        MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes) {{
                        Process.Start(new ProcessStartInfo {{ FileName = inst, UseShellExecute = true }});
                    }}
                }} else {{
                    MessageBox.Show("Python non trovato. Installa Python 3.12 o avvia installa.cmd.",
                                    "Symbiodeck", MessageBoxButtons.OK, MessageBoxIcon.Error);
                }}
                return 1;
            }}
        }}
    }}
}}
"""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        cs_file = Path(td) / "SymbiodeckLauncher.cs"
        cs_file.write_text(cs, encoding="utf-8")
        cmd = [csc, "/nologo", "/optimize+", "/target:winexe", f"/out:{dest}",
               "/r:System.Windows.Forms.dll"]
        if ico and Path(ico).is_file():
            cmd.append(f"/win32icon:{ico}")
        cmd.append(str(cs_file))
        r = subprocess.run(cmd, capture_output=True, text=True, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not dest.is_file():
            raise RuntimeError((r.stdout or r.stderr or "compilazione exe fallita")[:400])
    return dest


def crea_collegamento(cartelle, python=None):
    """«Symbiodeck.lnk» in ogni cartella (Desktop, menu Start): usa Symbiodeck.exe se presente, altrimenti pythonw."""
    exe_locale = QUI.parent / f"{NOME}.exe"
    if exe_locale.is_file():
        eseguibile, argomento = str(exe_locale), ""
        icona = _icona() or eseguibile
    else:
        python = Path(python or sys.executable)
        finestra = python.with_name("pythonw.exe")
        eseguibile = str(finestra if finestra.is_file() else python)
        argomento = f'"{QUI / "app_desktop.py"}"'
        icona = _icona() or eseguibile
    script = ("$w = New-Object -ComObject WScript.Shell; $s = $w.CreateShortcut($env:SD_LNK); "
              "$s.TargetPath = $env:SD_EXE; $s.Arguments = $env:SD_ARG; $s.WorkingDirectory = $env:SD_DIR; "
              "$s.IconLocation = $env:SD_ICO; $s.Description = $env:SD_DESC; $s.Save()")
    fatti = []
    for c in cartelle:
        if not Path(c).is_dir():
            continue
        lnk = Path(c) / f"{NOME}.lnk"
        env = dict(os.environ, SD_LNK=str(lnk), SD_EXE=eseguibile, SD_ARG=argomento,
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
    if "--crea-exe" in argv:
        portabile = "--portabile" in argv
        args_p = [a for a in argv if a != "--portabile"]
        idx = args_p.index("--crea-exe")
        dest = args_p[idx + 1] if idx + 1 < len(args_p) and not args_p[idx + 1].startswith("-") else None
        out = compila_exe(dest, portabile=portabile)
        print("creato exe:", out)
        return out
    try:
        JARVIS_CHIUSO.unlink()
    except OSError:
        pass
    scheda = argv[argv.index("--scheda") + 1] if "--scheda" in argv[:-1] else ""
    apri(scheda)


if __name__ == "__main__":
    main()
