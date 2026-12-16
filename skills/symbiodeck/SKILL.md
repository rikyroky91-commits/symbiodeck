---
name: symbiodeck
description: Verifica la prontezza di SymbioDeck/Jarvis con `dottore --json` e collega gli strumenti MCP (`schermo_mcp.py`, `jarvis_mcp.py`) a Claude Code, Codex, Cursor o OpenCode senza alterare le altre configurazioni.
---

# SymbioDeck / Jarvis — Setup e Integrazione MCP

## 1. Verifica locale (`dottore`)

Dalla cartella `server` del progetto, esegui prima la diagnostica strutturata in locale (non invia mai chiavi, prompt o pixel dello schermo):

```powershell
cd server
python -m jarvis.dottore --json
```

Se `status` è `"issues"`, applica i comandi elencati in `next_steps` o nei singoli `fix`.

## 2. Collega SymbioDeck come server MCP (non distruttivo)

Sempre da `server`, stampa la configurazione stdio esatta per il tuo ambiente Python corrente:

```powershell
python -m jarvis.dottore --mcp-config
python -m jarvis.dottore --mcp-config --format toml
```

Regole quando modifichi il file del client (`~/.claude.json`, `.mcp.json`, `.cursor/mcp.json`, `~/.codex/config.toml`, OpenCode):
- Aggiungi solo le voci `symbiodeck-schermo` / `symbiodeck-jarvis` senza toccare provider, modelli o chiavi esistenti.
- Non sovrascrivere variabili globali come `ANTHROPIC_BASE_URL` o `OPENAI_BASE_URL`.

## 3. Sicurezza operativa e controllo locale

- **Presa di controllo istantanea**: spostando il mouse fisico oltre la soglia o premendo doppio `Esc` (o `Esc` tenuto 1 s, o `STOP` sul widget) il pilota si ferma subito.
- **Scheda locale `Conferma / Annulla`**: le azioni irreversibili o ad alto rischio aprono una card sull'HUD Windows che accetta **solo clic fisici reali** (`LLMHF_INJECTED == 0`); nessuna chiamata MCP può confermare al posto dell'utente.
- **Overlay escluso dagli screenshot**: la finestra di sovrimpressione usa `WDA_EXCLUDEFROMCAPTURE`, quindi il modello non vede i propri disegni né la card di conferma.
