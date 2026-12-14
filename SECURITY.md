# Sicurezza — SymbioDeck

## Modello di fiducia e perimetro

- **Rete**: i server del PC (`pannello.py` sulla porta `47800` / `47443`, `jarvis` sulla `47802`) accettano solo indirizzi locali (`RFC 1918`, loopback e `100.64.0.0/10` Tailscale).
- **Token del tablet (`token`)**: equivale al controllo del PC (può inviare comandi a Jarvis e confermare azioni `conferma_alta` con il tocco sul tablet). Non va esposto su reti non fidate senza TLS fissato.
- **Token del PC (`token_pc`)**: accettato esclusivamente da `127.0.0.1` / `::1` per configurazione, abbinamento, backup ed eseguibili (`claude_exe`, `cartella_lavoro`).
- **TLS fissato (SPKI pinning)**: in Wi-Fi tablet e visore usano HTTPS sulla porta `47443` con pinning della chiave pubblica (`server/xr_https.py`, `Sicurezza.java`, `SicurezzaXr.kt`).

## Guardrail dell'agente (`server/jarvis/guardia.py`)

- L'esecutore Claude Code usa l'hook `PreToolUse` (`guardia.py`) in modalità fail-closed:
  - errori di parsing/lettura o modifiche ai file di controllo (`server/`, `jarvis-dati/`, `.claude/`, `Startup`) e comandi ad alto rischio richiedono sempre conferma;
  - evitare l'esecuzione permanente come Amministratore (`server/jarvis-amministratore.ps1`) nell'uso quotidiano.

## Segnalazioni

Per segnalare vulnerabilità o comportamenti anomali apri una issue privata o contatta il proprietario del repository prima della divulgazione pubblica.
