"""Guardia di Jarvis: hook PreToolUse di Claude Code.

Claude Code la esegue prima di ogni strumento (vedi esecutore.py, file di impostazioni generato). Se l'azione
è irreversibile chiede a Jarvis di domandare conferma a voce all'utente e aspetta la risposta:
  sì -> l'azione procede, no / nessuna risposta -> l'azione viene rifiutata e Claude lo sa.
Livelli (impostazione "conferme"): "irreversibili" (predefinito), "sempre" (ogni azione che cambia qualcosa),
"mai". Solo libreria standard: parte a ogni strumento, deve essere veloce.

    python guardia.py   (JSON dell'hook su stdin)
"""
import json
import ntpath
import os
import re
import sys
import urllib.request

try:
    from . import annulla
except ImportError:          # avviata come script dall'hook di Claude Code
    import annulla

# parole brevi (del, rd, format...) contano solo all'inizio di un comando: "Immagini del mare" o
# "Get-Date -Format" non devono chiedere conferma
# Anche dentro cicli e condizioni (do, then, else), dopo altri comandi che ne lanciano uno (env, xargs, find -exec),
# dentro bash -c '...' o apici inversi, e col percorso davanti (/bin/rm)
_INIZIO = (r"(?:^\s*|[;&|(\n{`]\s*|\bcmd(?:\.exe)?\s+(?:/\w\s+)*/[ck]\s+[\"']?|"
           r"\b(?:do|then|else|sudo|env|nohup|exec|command|time)\s+|\bxargs\s+(?:-\S+\s+(?:\d+\s+)?)*|"
           r"\s-(?:exec|execdir|ok|okdir)\s+|\b(?:ba|z|da)?sh(?:\.exe)?\s+-\w*c\s+[\"']?|"
           r"\b(?:powershell|pwsh)(?:\.exe)?\b[^;|\n]*?\s-c(?:ommand)?\s+[\"']?)(?:/\S*/)?")
_GIT = r"\bgit(?:\.exe)?(?:\s+(?:-[cC]\s+(?:\"[^\"]*\"|'[^']*'|\S+)|--?\S+))*\s+"   # anche git -C cartella push
_COMANDI = [
    # cancellazioni
    (_INIZIO + r"(ri|rm|rmdir|rd|del|erase)\b", "cancellare dei file"),
    (r"\b(remove-item|clear-content|clear-recyclebin)\b|\[(system\.)?io\.(file|directory)\]::delete|\bos\.(remove|unlink|rmdir)\b|\bshutil\.rmtree\b",
     "cancellare dei file"),
    # robocopy /MIR e /PURGE cancellano nella destinazione, /MOVE nell'origine
    (r"\brobocopy(?:\.exe)?\b[^;|\n]*\s/(?:mir|purge|mov|move)\b|\brsync\b[^;|\n]*\s--(?:delete|remove-source)|"
     r"\bfind\b[^;|\n]*\s-delete\b", "cancellare dei file"),
    (r"\bgh(?:\.exe)?\s+[\w-]+\s+(?:delete|archive)\b|\bgh(?:\.exe)?\s+api\b[^;|\n]*(?:-X|--method)[\s=]*[\"']?delete\b",
     "eliminare qualcosa su GitHub"),
    (r"\bremove-\w+", "rimuovere qualcosa"),
    (r"\b(shred|cipher\s+/w|sdelete)\b", "cancellare dei dati in modo definitivo"),
    # spegnimento
    (r"\b(shutdown|stop-computer|restart-computer|logoff|setsuspendstate)\b|powrprof", "spegnere o riavviare il PC"),
    # dischi e sistema
    (_INIZIO + r"format(\.com)?\s+[a-z]:|\b(format-volume|diskpart|clear-disk|initialize-disk|bcdedit|mountvol)\b", "modificare i dischi"),
    (r"\breg(\.exe)?\s+(add|delete|import|restore|load|unload)\b|\b(set|new|remove)-itemproperty\b.*\bhk(lm|cu|cr|u)\b|\bregedit\b",
     "modificare il registro di sistema"),
    (r"\b(set-mppreference|add-mppreference|netsh\s+advfirewall|set-netfirewall\w*|set-executionpolicy|icacls|takeown)\b",
     "cambiare impostazioni di sicurezza"),
    (r"\bsc(\.exe)?\s+(delete|config|stop)\b|\b(stop|set)-service\b|\bschtasks\s+/(delete|change)\b|\bunregister-scheduledtask\b",
     "cambiare servizi o attività di sistema"),
    # programmi
    (r"\b(uninstall-\w+|winget\s+uninstall|choco\s+uninstall|scoop\s+uninstall|msiexec\s+/x)\b|\bpip\s+uninstall\b|\bnpm\s+(uninstall|rm)\s+-g\b",
     "disinstallare un programma"),
    # git
    (_GIT + r"push\b", "pubblicare con git push"),
    (_GIT + r"(reset\s+--hard|clean\s+-\w*f|checkout\s+--\s|restore\s|branch\s+-D|rebase|stash\s+(drop|clear))",
     "scartare modifiche con git"),
    # messaggi e soldi
    (r"\b(send-mailmessage|sendmail|smtplib)\b", "inviare un'email"),
    (r"\b(kill|taskkill|stop-process)\b.*(-force|/f)\b", "chiudere a forza un programma"),
    # comandi offuscati o scaricati ed eseguiti, e file che controllano la guardia stessa
    (r"\bpowershell(?:\.exe)?\b.*\s-(?:e|ec|enc|encodedcommand)\b|\bfrombase64string\b|\b(?:iex|invoke-expression)\b|"
     r"\b(?:certutil|bitsadmin)\b", "eseguire un comando ad alto rischio"),
    (r"\bpython(?:\d*(?:\.\d+)?)?(?:\.exe)?\b.*-(?:c|m)\b.*\b(?:urllib|requests|http\.client|socket|subprocess|exec|eval)\b|"
     r"\bnode(?:\.exe)?\b.*-e\b.*\b(?:fetch|https?|child_process)\b|"
     r"\b(?:curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b.*\|\s*(?:iex|invoke-expression|sh|bash|powershell|pwsh|cmd)\b|"
     r"\biex\s*\(", "eseguire un comando ad alto rischio"),
    # aprire un programma è normale (esecutore.md dice di usare Start-Process e start); a rischio è aprire una shell,
    # uno script o un installatore, o chiedere i permessi di amministratore
    (r"(?:\b(?:start-process|saps)\b|" + _INIZIO + r"start\s)[^;|\n]*(?:\s-verb\b|"
     r"\b(?:powershell|pwsh|cmd|wscript|cscript|mshta|rundll32|regsvr32|msiexec)\b|"
     r"\.(?:ps1|bat|cmd|vbs|vbe|js|jse|wsf|hta|msi|reg|scr)\b)", "eseguire un comando ad alto rischio"),
    # rispondere da soli a una conferma di Jarvis: la deve dare l'utente
    (r"/jarvis/(?:interno/)?conferma|\bx-(?:interno|conferma-hud)\b|\bjarvis_(?:interno|hud)\b",
     "eseguire un comando ad alto rischio sulle conferme di Jarvis"),
    # spegnere le conferme: solo l'utente, dal pannello
    (r"/jarvis/impostazioni\b|\bconferme\b[\\\"'\s]*[:=][\\\"'\s]*mai\b|\bconferma_alta\b",
     "eseguire un comando ad alto rischio sulle conferme di Jarvis"),
    (r"guardia\.py|impostazioni-claude\.json|permessi\.json|jarvis\.json|[\\/]startup[\\/]",
     "eseguire un comando ad alto rischio su file protetti"),
]
_COMANDI = [(re.compile(p, re.I), d) for p, d in _COMANDI]

_MCP_PERICOLOSI = re.compile(r"(send|post|publish|reply|delete|remove|trash|create_event|update_event|purchase|buy|pay|"
                             r"transfer|share|invite|archive|merge|push|upload)", re.I)
_MCP_LETTURA_SCHERMO = {"schermi", "screenshot", "finestre", "controlli", "annota", "aggiorna_lista", "pulisci_annotazioni",
                        "aggiorna_annotazione", "sottotitolo"}
_TASTI_PERICOLOSI = {"alt+f4", "shift+delete", "shift+canc", "ctrl+alt+del", "ctrl+alt+delete",
                      "win+r", "win+x", "win+l", "ctrl+alt+end", "ctrl+shift+esc"}
_SOLO_LETTURA = {"Read", "Glob", "Grep", "WebSearch", "WebFetch", "TodoWrite", "Task", "Agent", "ToolSearch",
                 "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "ListMcpResources", "ReadMcpResource"}
_CARTELLE_SISTEMA = re.compile(r"^[a-z]:\\(windows|program files( \(x86\))?|programdata)\\", re.I)

# cartelle che controllano la guardia e Jarvis: modificarle senza conferma vorrebbe dire spegnere i controlli
_SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CARTELLE_PROTETTE = [_SERVER, os.path.join(os.path.expanduser("~"), ".claude"),
                      os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"),
                      os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs\Startup")]


def _normalizza_percorso(percorso, cwd=""):
    """Percorso reale senza prefissi \\\\?\\ ; UNC grezzi restano riconoscibili (iniziano con \\\\)."""
    p = os.path.expandvars(str(percorso or "")).strip()
    for prefisso in ("\\\\?\\UNC\\", "//?/UNC/"):
        if p.upper().startswith(prefisso.upper()):
            return "\\\\" + p[len(prefisso):]
    for prefisso in ("\\\\?\\", "//?/"):
        if p.startswith(prefisso):
            p = p[len(prefisso):]
    if p.startswith(("\\\\", "//")):
        return p
    if os.name != "nt" and re.match(r"^[a-z]:[\\/]", p, re.I):
        return ntpath.normpath(p)   # percorso Windows letto altrove (test su Linux): niente cwd né realpath
    if cwd and not os.path.isabs(p):
        p = os.path.join(cwd, p)
    return os.path.normpath(os.path.realpath(p)) if p else ""


def _protetto(normale):
    if normale.startswith(("\\\\", "//")):
        return True
    n = os.path.normcase(normale)
    for c in _CARTELLE_PROTETTE:
        if "%" in c:
            continue
        base = os.path.normcase(os.path.normpath(os.path.realpath(c)))
        if n == base or n.startswith(base + os.sep):
            return True
    return False


def _normalizza_tasti(combo):
    parti = [p.strip().lower() for p in str(combo or "").split("+") if p.strip()]
    mod = sorted(p for p in parti if p in {"ctrl", "alt", "shift", "win"})
    altri = [p for p in parti if p not in {"ctrl", "alt", "shift", "win"}]
    return "+".join(mod + altri)


def _valuta_schermo_azione(azione, i, livello):
    if azione in _MCP_LETTURA_SCHERMO:
        return None
    if azione == "tasti":
        combo = str(i.get("combinazione", ""))
        # anche la lista va normalizzata: "ctrl+alt+delete" diventa "alt+ctrl+delete" e prima sfuggiva
        if _normalizza_tasti(combo) in {_normalizza_tasti(t) for t in _TASTI_PERICOLOSI}:
            return f"premere la combinazione {combo}"
        return "usare schermo: tasti" if livello == "sempre" else None
    if azione == "sequenza_tasti":
        passi = i.get("passi")
        if not isinstance(passi, list) or not passi or len(passi) > 80:
            return "eseguire una sequenza di tasti non valida o troppo lunga"
        vietati = {_normalizza_tasti(t) for t in _TASTI_PERICOLOSI}
        for p in passi:
            combo = p if isinstance(p, str) else (
                p[0] if isinstance(p, (list, tuple)) and p else (
                    (p.get("tasti") or p.get("combinazione") or "") if isinstance(p, dict) else ""
                )
            )
            if _normalizza_tasti(combo) in vietati:
                return f"premere la combinazione {combo} nella sequenza di tasti"
        return f"eseguire una sequenza di {len(passi)} tasti" if livello == "sempre" else None
    if azione == "scrivi":
        testo = str(i.get("testo", ""))
        for regola, descrizione in _COMANDI:
            if regola.search(testo):
                return f"scrivere un comando potenzialmente pericoloso sullo schermo ({descrizione}): {_breve(testo, 60)}"
        return f"scrivere sullo schermo: {_breve(testo, 40)}" if livello == "sempre" else None
    if azione == "apri_app":
        nome = str(i.get("nome", ""))
        for regola, descrizione in _COMANDI:
            if regola.search(nome):
                return f"aprire dal menu Start un comando potenzialmente pericoloso ({descrizione}): {_breve(nome, 60)}"
        return f"aprire l'app {_breve(nome, 40)}" if livello == "sempre" else None
    if azione in ("apri_url", "apri_sito"):
        url = str(i.get("url") or i.get("sito") or "")
        return f"aprire il sito {_breve(url, 60)}" if livello == "sempre" else None
    if azione == "cerca_su":
        return (f"cercare {_breve(str(i.get('cosa', '')), 40)} su {_breve(str(i.get('sito') or 'google'), 20)}"
                if livello == "sempre" else None)
    if azione == "passi":
        azioni = i.get("azioni")
        if not isinstance(azioni, list) or not azioni or len(azioni) > 25:
            return "eseguire una sequenza non valida o troppo lunga sullo schermo"
        motivi = []
        for idx, passo in enumerate(azioni, 1):
            if not isinstance(passo, dict):
                return f"eseguire {len(azioni)} passi sullo schermo (passo {idx} non valido)"
            tipo = str(passo.get("azione") or passo.get("tipo") or "").strip().lower()
            motivo = _valuta_schermo_azione(tipo, passo, livello)
            if motivo:
                motivi.append(f"passo {idx}: {motivo}")
        if motivi:
            return f"eseguire {len(azioni)} passi sullo schermo ({'; '.join(motivi[:3])})"
        return f"eseguire {len(azioni)} passi sullo schermo" if livello == "sempre" else None
    return f"usare schermo: {azione.replace('_', ' ')}" if livello == "sempre" else None


def valuta(nome, ingresso, livello="irreversibili", cwd=""):
    """Restituisce la descrizione dell'azione da confermare, oppure None se può procedere da sola."""
    if livello == "mai":
        return None
    i = ingresso or {}
    if nome in ("Bash", "PowerShell"):
        comando = str(i.get("command", ""))
        for regola, descrizione in _COMANDI:
            if regola.search(comando):
                return f"{descrizione}: {_breve(i.get('description') or comando)}"
        return f"eseguire: {_breve(i.get('description') or comando)}" if livello == "sempre" else None
    if nome in ("Write", "Edit", "NotebookEdit"):
        percorso = str(i.get("file_path") or i.get("notebook_path") or "")
        normale = _normalizza_percorso(percorso, cwd)
        if normale and (_CARTELLE_SISTEMA.match(normale) or _protetto(normale)):
            return f"modificare un file di sistema o protetto: {percorso}"
        if nome == "Write" and normale and os.path.exists(normale):
            return f"sovrascrivere il file {os.path.basename(normale)}"
        return f"scrivere il file {os.path.basename(normale)}" if livello == "sempre" else None
    if nome.startswith("mcp__"):
        parti = nome.split("__")
        azione = parti[-1]
        if len(parti) >= 3 and parti[1] == "schermo":
            return _valuta_schermo_azione(azione, i, livello)
        if _MCP_PERICOLOSI.search(azione):
            return f"usare {parti[1]}: {azione.replace('_', ' ')}"
        return None if livello != "sempre" or re.match(r"(get|list|read|search|find|query)", azione, re.I) \
            else f"usare {parti[1]}: {azione.replace('_', ' ')}"
    if nome in _SOLO_LETTURA:
        return None
    return f"usare lo strumento {nome}" if livello == "sempre" else None


# azioni per cui "sì, sempre" non si può dire (troppo gravi o troppo larghe): si chiede ogni volta
SEMPRE_VIETATO = ("modificare i dischi", "modificare il registro", "cambiare impostazioni di sicurezza",
                  "spegnere o riavviare", "cancellare dei dati in modo definitivo", "disinstallare",
                  "cambiare servizi", "scartare modifiche", "eliminare qualcosa su GitHub", "inviare un'email", "modificare un file di sistema",
                  "eseguire un comando ad alto rischio", "usare ")


# azioni ad alto rischio: la conferma a voce non basta, serve il tocco sul tablet (impostazione "conferma_alta").
# Una TV o un'altra persona che dice "sì" non deve poter formattare un disco (idea da jarvis-desktop e jarvis-fr)
ALTO_RISCHIO = ("modificare i dischi", "modificare il registro", "cambiare impostazioni di sicurezza",
                "cancellare dei dati in modo definitivo", "cambiare servizi", "modificare un file di sistema",
                "eseguire un comando ad alto rischio")


def alto_rischio(descrizione):
    return any(descrizione.startswith(v) for v in ALTO_RISCHIO)


def impronta(nome, ingresso, descrizione, cartella=""):
    """Chiave stretta dell'azione per le decisioni ricordate: tipo + comando (o percorso) esatto + cartella."""
    i = ingresso or {}
    tipo = descrizione.split(":")[0].strip()
    if nome in ("Bash", "PowerShell"):
        oggetto = " ".join(str(i.get("command", "")).split()).lower()
    elif nome in ("Write", "Edit", "NotebookEdit"):
        oggetto = os.path.normcase(os.path.normpath(os.path.expandvars(
            str(i.get("file_path") or i.get("notebook_path") or ""))))
    else:
        oggetto = nome
    return f"{nome}|{tipo}|{os.path.normcase(cartella or '')}|{oggetto}"[:1000]


def sempre_permesso(descrizione):
    """True se per questa azione l'utente può rispondere "sì, sempre"."""
    return not any(descrizione.startswith(v) for v in SEMPRE_VIETATO)


def _breve(s, n=120):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "…"


def chiedi_a_jarvis(descrizione, attesa=110, impronta_azione="", sempre_ok=False, alto=False):
    """True se l'utente conferma (o l'aveva permesso per sempre). Senza Jarvis raggiungibile: no (più prudente).
    110 s: le conferme da lontano (telefono, orologio) ne aspettano 100."""
    porta = os.environ.get("JARVIS_PORTA", "47802")
    chiave = os.environ.get("JARVIS_INTERNO", "")
    richiesta = urllib.request.Request(f"http://127.0.0.1:{porta}/jarvis/interno/conferma",
                                       data=json.dumps({"descrizione": descrizione, "impronta": impronta_azione,
                                                         "sempre_ok": sempre_ok, "alto": alto}).encode("utf-8"),
                                       headers={"Content-Type": "application/json", "X-Interno": chiave})
    try:
        with urllib.request.urlopen(richiesta, timeout=attesa) as r:
            return bool(json.loads(r.read()).get("ok"))
    except (OSError, ValueError):
        return False


def controlla_azione_diretta(nome, ingresso, livello="irreversibili", chiedi_fn=None, cwd=""):
    """Controllo in-process fail-closed (usato dal Pilota Gemini): restituisce (ok, motivo)."""
    descrizione = valuta(nome, ingresso or {}, livello=livello, cwd=cwd)
    if not descrizione:
        return True, ""
    if chiedi_fn is None:
        return False, f"Conferma richiesta ma non disponibile: {descrizione}"
    ok = bool(chiedi_fn(
        descrizione,
        impronta_azione=impronta(nome, ingresso or {}, descrizione, cwd),
        sempre_ok=sempre_permesso(descrizione),
        alto=alto_rischio(descrizione),
    ))
    return (True, "") if ok else (False, f"Azione rifiutata dall'utente: {descrizione}")


def _livello():
    """Livello delle conferme dalle impostazioni di Jarvis (letto ogni volta: si cambia dal tablet)."""
    try:
        with open(os.environ.get("JARVIS_CONFIG", ""), encoding="utf-8") as f:
            return json.load(f).get("conferme") or "irreversibili"
    except (OSError, ValueError, AttributeError):
        return "irreversibili"


def _leggi_ingresso():
    # os.read/os.write e non sys.stdin/stdout: con pythonw.exe (nessuna finestra) sys.stdout può essere None
    pezzi = []
    while True:
        p = os.read(0, 65536)
        if not p:
            return b"".join(pezzi)
        pezzi.append(p)


# strumenti che la voce (sessione principale) può usare da sola: tutto il resto lo fa l'esecutore
_DELLA_VOCE = {"Agent", "Task", "ToolSearch", "TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet",
               "TaskStop", "SendMessage", "ListAgents"}


def solo_esecutore(dati):
    """Con JARVIS_DELEGA=1 la voce non usa strumenti: i compiti li fa il sotto-agente "esecutore", con il suo
    modello e il suo livello di ragionamento (impostati a parte nel pannello). Restituisce il rifiuto o None."""
    if os.environ.get("JARVIS_DELEGA") != "1" or dati.get("agent_type") or dati.get("agent_id"):
        return None
    # strumenti del visore (aprire cose, guardare con la telecamera): veloci, la voce li usa da sola, come dice
    # persona.md. Prima passavano dall'esecutore (Opus): una foto chiesta a voce costava ~15 s in più
    if dati.get("tool_name", "") in _DELLA_VOCE or dati.get("tool_name", "").startswith("mcp__visore__"):
        return None
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": ("Tu sei la voce: non usare strumenti. Affida questo compito al sotto-agente "
                                     "esecutore (strumento Agent, subagent_type \"esecutore\") con istruzioni "
                                     "complete, e intanto di' una frase breve all'utente."),
    }}


def copia_per_annullare(dati):
    """Prima di scrivere o modificare un file, la copia per "annulla l'ultima modifica" (annulla.py)."""
    if dati.get("tool_name") not in ("Write", "Edit", "NotebookEdit") or not os.environ.get("JARVIS_CONFIG"):
        return
    i = dati.get("tool_input") or {}
    percorso = i.get("file_path") or i.get("notebook_path")
    if percorso:
        cartella = os.path.join(os.path.dirname(os.environ["JARVIS_CONFIG"]), "jarvis-dati", "annulla")
        annulla.registra(cartella, percorso, str(dati.get("session_id", "")))


def _nega(motivo):
    esito = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                    "permissionDecisionReason": motivo}}
    os.write(1, json.dumps(esito, ensure_ascii=False).encode("utf-8"))


def main():
    # fail-closed: se la guardia non riesce a leggere o valutare l'azione, l'azione non parte
    try:
        dati = json.loads(_leggi_ingresso().decode("utf-8") or "{}")
        if not isinstance(dati, dict):
            raise ValueError("ingresso non valido")
    except (ValueError, OSError, UnicodeError):
        return _nega("La guardia non ha potuto leggere l'azione: per prudenza non la eseguo.")
    try:
        _valuta_e_rispondi(dati)
    except Exception as e:  # noqa: BLE001 - qualunque errore imprevisto = niente via libera
        _nega(f"La guardia ha avuto un errore ({type(e).__name__}): per prudenza non eseguo l'azione.")


def _valuta_e_rispondi(dati):
    rifiuto = solo_esecutore(dati)
    if rifiuto:
        os.write(1, json.dumps(rifiuto, ensure_ascii=False).encode("utf-8"))
        return
    descrizione = valuta(dati.get("tool_name", ""), dati.get("tool_input") or {}, _livello(), dati.get("cwd", ""))
    if not descrizione:
        copia_per_annullare(dati)
        return  # nessuna uscita: decide la modalità dei permessi (qui: procede)
    ok = chiedi_a_jarvis(descrizione, impronta_azione=impronta(dati.get("tool_name", ""), dati.get("tool_input"),
                                                               descrizione, dati.get("cwd", "")),
                         sempre_ok=sempre_permesso(descrizione), alto=alto_rischio(descrizione))
    if ok:
        copia_per_annullare(dati)   # la copia solo se l'azione parte davvero (altrimenti "annulla" ripristina un fantasma)
    esito = {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow" if ok else "deny",
        "permissionDecisionReason": ("L'utente ha confermato a voce." if ok else
                                     "L'utente NON ha confermato (ha detto no o non ha risposto): non farlo e "
                                     "non riprovare in altro modo; diglielo in una frase."),
    }}
    os.write(1, json.dumps(esito, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
