# Pannello PC - installazione sul PC Windows (nessun permesso di amministratore richiesto)
# Uso:  doppio clic su installa.cmd
#   oppure:  tasto destro su installa.ps1 > "Esegui con PowerShell"
#   oppure:  powershell -ExecutionPolicy Bypass -File installa.ps1 [-SoloBase]
# -SoloBase: niente domande sulle parti facoltative (Jarvis, Alexa, gesti): si aggiungono dopo dalla
# Configurazione guidata, insieme al cervello locale di Jarvis.
param([switch]$SoloBase)
$ErrorActionPreference = "Stop"
$qui = Split-Path -Parent $MyInvocation.MyCommand.Path
$server = Join-Path $qui "server"

Write-Host "`n=== Pannello PC: installazione ===`n" -ForegroundColor Cyan

# 1. Python 3.9+
function Test-Python {
    # "python.exe" senza Python e' il collegamento al Microsoft Store (WindowsApps): non conta
    $p = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $p) { return $false }
    & python.exe -c "import sys" 2>$null
    return $LASTEXITCODE -eq 0
}
if (-not (Test-Python)) {
    Write-Host "Python non trovato." -ForegroundColor Yellow
    $si = $false
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        $si = (Read-Host "Lo installo adesso (Python 3.12 con winget, ~30 MB)? [S/n]") -notmatch '^[nN]'
    }
    if ($si) {
        winget install --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
        # il PATH nuovo vale per le finestre aperte dopo: lo si rilegge qui
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
    }
    if (-not (Test-Python)) {
        Write-Host "Installa Python da https://www.python.org/downloads/ (spunta 'Add python.exe to PATH'), poi rilancia." -ForegroundColor Yellow
        Read-Host "Premi Invio per chiudere"
        exit 1
    }
}
$versione = & python.exe -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$versione -lt [version]"3.9") { Write-Host "Serve Python 3.9 o piu' recente (trovato $versione)" -ForegroundColor Yellow; exit 1 }
Write-Host "[1/4] Python $versione trovato"

# 2. Dipendenze (psutil: CPU, RAM e rete quando MSI Afterburner non c'e')
& python.exe -m pip install --user --quiet --disable-pip-version-check -r (Join-Path $qui "requirements.txt")
Write-Host "[2/4] Dipendenze installate"

if (-not $SoloBase) {
    Write-Host "`nParti facoltative: Invio = salta. Si possono aggiungere quando vuoi dalla Configurazione guidata." -ForegroundColor Cyan
}
function Chiedi($domanda) { if ($SoloBase) { return "n" } return Read-Host $domanda }

# 2b. Jarvis (facoltativo): comandi vocali, circa 2-3 GB di librerie e modelli. Il cervello si sceglie dopo nella
# Configurazione guidata: Gemini (solo una chiave Google), Claude Code (abbonamento Claude) o tutto in locale.
$jarvis = Chiedi "Installare anche Jarvis, i comandi vocali ('Hey Jarvis')? Servono ~2-3 GB; poi scegli Gemini, Claude Code o solo locale. [s/N]"
if ($jarvis -match '^[sSyY]') {
    & python.exe -m pip install --user --quiet --disable-pip-version-check -r (Join-Path $qui "requirements-jarvis.txt")
    # librerie CUDA (~1 GB) solo con una scheda NVIDIA; se l'installazione non va, Jarvis usa il processore
    $nvidia = Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'NVIDIA' }
    if ($nvidia) {
        Write-Host "      Scheda NVIDIA trovata: riconoscimento vocale sulla scheda video"
        & python.exe -m pip install --user --quiet --disable-pip-version-check -r (Join-Path $qui "requirements-jarvis-nvidia.txt")
        if ($LASTEXITCODE -ne 0) { Write-Host "      Librerie NVIDIA non installate: Jarvis usera' il processore" -ForegroundColor Yellow }
    } else {
        Write-Host "      Nessuna scheda NVIDIA: il riconoscimento vocale usera' il processore"
    }
    & python.exe -c "import openwakeword.utils as u; u.download_models(model_names=['hey_jarvis'])"
    # voce italiana per la modalità emergenza (senza Internet)
    $piper = Join-Path $server "jarvis-dati\piper"
    New-Item -ItemType Directory -Force $piper | Out-Null
    & python.exe -m piper.download_voices --download-dir $piper it_IT-paola-medium
    if (-not (Get-Command claude -ErrorAction SilentlyContinue) -and -not (Test-Path "$env:USERPROFILE\.local\bin\claude.exe")) {
        Write-Host "      Claude Code non trovato: non serve se usi Gemini o solo il locale (si sceglie nella Configurazione guidata)." -ForegroundColor Yellow
    }
    Write-Host "      Jarvis installato: parte con il pannello. Sul tablet: scorri dal bordo sinistro verso destra."
}

# 2c. Casa (facoltativo): luci e TV di Alexa dal pannello e da Jarvis
$casa = Chiedi "Comandare luci e TV di Alexa dal tablet e da Jarvis? Poche librerie, l'accesso ad Alexa si fa poi nelle impostazioni. [s/N]"
if ($casa -match '^[sSyY]') {
    # aioamazondevices vuole Python 3.12 o piu' nuovo: se python.exe e' piu' vecchio si usa un altro Python (py -3.1x),
    # che casa.py avvia a parte (server\casa_processo.py). Il pannello e Jarvis restano sul loro Python.
    & python.exe -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
    if ($LASTEXITCODE -eq 0) { $pyCasa = @("python.exe") } elseif (Get-Command py.exe -ErrorAction SilentlyContinue) {
        $pyCasa = $null
        foreach ($m in 16..12) {
            & py.exe "-3.$m" -c "pass" 2>$null
            if ($LASTEXITCODE -eq 0) { $pyCasa = @("py.exe", "-3.$m"); break }
        }
    } else { $pyCasa = $null }
    if ($pyCasa) {
        $exe, $resto = $pyCasa
        if ($exe -eq "python.exe") {
            & python.exe -m pip install --user --quiet --disable-pip-version-check -r (Join-Path $qui "requirements-casa.txt")
        } else {
            # non con --user: il Python dello Store (il pannello) nasconde AppData\Roaming ai processi che avvia, e il
            # 3.12 non vedrebbe le sue librerie. In server\casa-librerie, dove casa.py le cerca. PIP_USER=0 come per i gesti.
            $env:PIP_USER = "0"
            & $exe @resto -m pip install --upgrade --quiet --disable-pip-version-check --target (Join-Path $server "casa-librerie") -r (Join-Path $qui "requirements-casa.txt")
            Remove-Item Env:PIP_USER
        }
        Write-Host "      Casa installata ($($pyCasa -join ' ')): collega Alexa dalle impostazioni del pannello, sezione Casa."
    } else {
        Write-Host "      Casa NON installata: serve Python 3.12 o piu' nuovo (winget install Python.Python.3.12), poi rilancia."
    }
}

# 2d. Gesti (facoltativo): la telecamera davanti del tablet guarda la mano, questo PC riconosce il gesto (MediaPipe)
$gesti = Chiedi "Comandare il PC con i gesti davanti al tablet (Jarvis, luci, replay e screenshot nei giochi...)? ~500 MB di librerie, tutto in locale. [s/N]"
if ($gesti -match '^[sSyY]') {
    # in una cartella a parte (server\gesti-librerie): non tocca le librerie di Jarvis. PIP_USER=0 perche' il Python
    # dello Store (e pip.ini con user=yes) aggiunge --user, che con --target da' errore
    $env:PIP_USER = "0"
    & python.exe -m pip install --upgrade --quiet --disable-pip-version-check --target (Join-Path $server "gesti-librerie") -r (Join-Path $qui "requirements-gesti.txt")
    Remove-Item Env:PIP_USER
    # primo avvio del riconoscitore: scarica il modello e controlla che tutto parta
    $prova = $null | & python.exe (Join-Path $server "gesti_processo.py") | Select-Object -First 1
    if ($prova -match '"pronto"') { Write-Host "      Gesti installati: si accendono dalle impostazioni del pannello, sezione Gesti." }
    else { Write-Host "      Gesti NON pronti: $prova" -ForegroundColor Yellow }
}

# 3. Avvio automatico all'accesso a Windows (attivita' pianificata dell'utente corrente)
$azione = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$(Join-Path $server 'avvia-pannello.vbs')`"" -WorkingDirectory $server
$quando = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$regole = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName "Pannello PC" -Action $azione -Trigger $quando -Settings $regole -Force | Out-Null
Write-Host "[3/4] Avvio automatico configurato (Utilita' di pianificazione > 'Pannello PC')"

# 4. Configurazione, collegamenti alle impostazioni e primo avvio
& python.exe (Join-Path $server "pannello.py") --collegamenti
Start-ScheduledTask -TaskName "Pannello PC"
Start-Sleep -Seconds 3
Write-Host "[4/4] Server avviato`n"

Write-Host "Ora sul tablet Android:" -ForegroundColor Green
Write-Host "  1. installa PannelloPC.apk (dalla pagina Releases del progetto su GitHub)"
Write-Host "  2. aprila: entro 10 minuti trova questo PC da sola, sulla stessa rete Wi-Fi o col cavo USB"
Write-Host "     (se Windows chiede di consentire Python nel firewall, scegli 'Reti private')"
Write-Host "  3. per abbinare un altro tablet piu' tardi: 'Pannello PC - Configurazione' > 'Apri l'abbinamento'`n"
Write-Host "Si apre Symbiodeck (collegamento sul Desktop e nel menu Start) sulla Configurazione guidata: cosa manca," -ForegroundColor Green
Write-Host "Jarvis, Claude Code e il cervello locale (un modello sulla scheda video, scaricato con un clic).`n" -ForegroundColor Green
# l'app desktop Symbiodeck sulla scheda Configurazione; se non c'è, il collegamento alla pagina come prima
try { & python.exe (Join-Path $server "app_desktop.py") --crea-exe 2>$null | Out-Null } catch {}
$app = Get-ChildItem ([Environment]::GetFolderPath("Desktop")) -Filter "Symbiodeck.lnk" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($app) {
    & python.exe (Join-Path $server "app_desktop.py") --scheda configura
} else {
    $link = Get-ChildItem ([Environment]::GetFolderPath("Desktop")) -Filter "Pannello PC - Configurazione.url" -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $link) { $link = Get-ChildItem ([Environment]::GetFolderPath("Desktop")) -Filter "Pannello PC - Impostazioni.url" -ErrorAction SilentlyContinue | Select-Object -First 1 }
    if ($link) { Start-Process $link.FullName }
}
