# Piano: Jarvis veloce come Skydive (e oltre)

*Bozza iniziale del 15 dicembre 2026 — **Implementato su `main` il 15 dicembre 2026**. Riferimento: Skydive di OpenAI, annunciato il 14 dicembre 2026.*

## Obiettivo

Jarvis usa l'interfaccia grafica di Windows a voce con la fluidità di Skydive: passi rapidi, correzioni al
volo, presa di controllo immediata da parte dell'utente, sovrimpressione nativa esclusa dagli screenshot e
privacy delle catture.

## Confronto con Skydive (stato attuale)

| Funzionalità | OpenAI Skydive | SymbioDeck / Jarvis (implementato) |
|---|---|---|
| Controllo a voce di app e finestre | Solo macOS (Pro, fuori UE/UK/CH) | `server/jarvis/schermo_mcp.py` su Windows: screenshot (schermo, zona, `finestra_attiva=True`), `clic`, `trascina`, `scorri`, `scrivi`, `tasti`, `passi`, UI Automation (`controlli` / `usa_controllo`) |
| Azioni + verifica in un solo turno | Flusso continuo | `guarda=True` di default su tutte le azioni GUI (auto-assestamento + screenshot rapido 1024 px o controlli UIA aggiornati senza immagini) |
| Sequenze multi-azione | Sì | Strumento `passi(azioni)` fino a 25 azioni in una chiamata, stop al primo errore con indice esatto |
| Correzioni a voce in corsa | Sì ("change direction on the go") | `cervello._affida` / `_affida_pilota` + `PilotaGemini.accoda` |
| Pilota veloce + escalation | Modello dedicato | `server/jarvis/pilota.py` + `pilota_live.py` tri-engine: `PilotaLive` (Gemini Live API `BidiGenerateContent` su `gemini-4-live`: WebSocket continuo con fotogrammi `dxcam`/`mss` + audio PCM 24 kHz, strumenti bloccanti), `PilotaGemini` (`gemini-3.8-flash` REST: non supporta Live) e `PilotaClaude` (Sonnet/Haiku `--no-session-persistence`), con escalation automatica `[PASSA_ESECUTORE]` |
| Velocità regolabile | Normal / Fastest | 3 livelli (`prudente`, `normale`, `razzo`) anche a voce a zero token ("modalità razzo", "vai più piano", "velocità normale") |
| Sovrimpressione e annotazioni | Alone, pillola con Stop, disegni sul desktop | `server/jarvis/sovrimpressione.py` (Win32 Layered + GDI+, click-through, `WDA_EXCLUDEFROMCAPTURE`): alone perimetrale sfumato + staffe angolari HUD, **sfera olografica rotante di Jarvis** in alto al centro con colori di stato, pillola HUD con **pulsante STOP cliccabile** (`WH_MOUSE_LL`), cursore olografico animato (scia + ripple), `annota` (9 forme: `cerchio`, `riquadro`, `freccia`, `evidenzia`, `testo`, `passo`, `tracciato`, `lista` spuntabile via `aggiorna_lista`, `fumetto`); si nasconde automaticamente nei giochi |
| Freno di emergenza e takeover | Doppio Esc + movimento mouse | Rilevamento spostamento mouse (`PRESA_CONTROLLO_UTENTE`) + hook `WH_KEYBOARD_LL` su Esc (sia **doppio Esc** rapido sia **Esc tenuto 1 s**) + "stop" a voce |
| Sicurezza per azione | Doppia verifica | `server/jarvis/guardia.py`: ispezione batch di ogni passo in `passi`, blocco tasti pericolosi (`alt+f4`, `win+r`, `shift+delete`), comandi distruttivi in `scrivi`, e `controlla_azione_diretta` fail-closed anche in `PilotaGemini` |
| Privacy schermo | Schermo non salvato | `PilotaClaude` usa `--no-session-persistence`, `PilotaGemini` non salva su disco; con `salva_schermo=False` (default) `pulisci_immagini_sessione` rimuove gli screenshot base64 dai `.jsonl` dell'esecutore |

## Fasi completate

- **Fase 1 (`server/jarvis/schermo_mcp.py`, `esecutore.md`)**: `guarda=True`, `_attendi_assestamento`, `passi`, `annota` / `pulisci_annotazioni`, `finestra_attiva=True`, `PRESA_CONTROLLO_UTENTE`, 3 velocità, IPC UDP non bloccante.
- **Fase 2 (`server/jarvis/guardia.py`)**: valutazione batch di `passi`, blocco combinazioni e testi pericolosi, esenzione sola lettura per `annota`/`pulisci_annotazioni`/`screenshot`/`controlli`, controllo in-process `controlla_azione_diretta`.
- **Fase 3 (`server/jarvis/sovrimpressione.py`)**: processo separato Win32/GDI+ escluso dalla cattura (`WDA_EXCLUDEFROMCAPTURE`), `RilevatoreFreno` (doppio Esc + Esc tenuto), `StatoSovrimpressione`, `GestoreSovrimpressione`.
- **Fase 4 (`server/jarvis/pilota.py`, `pilota.md`, `cervello.py`, `principale.py`, `web/`)**: `PilotaClaude` + `PilotaGemini`, `voce_mcp.pilota`, `gemini.py` (`pilota`), `trame.descrivi_azione`, `pulisci_immagini_sessione`, `formatta_metriche` (`[PILOTA_METRICHE]`), impostazioni UI + traduzioni complete in 6 lingue.

## Da verificare sul PC di casa (con RTX 3080 Ti e monitor fisico)

1. Rendering visivo della sovrimpressione Win32 + GDI+ su monitor reale ed esclusione effettiva negli screenshot (`WDA_EXCLUDEFROMCAPTURE`).
2. Hook `WH_KEYBOARD_LL` reale su doppio Esc e Esc tenuto 1 s durante un'azione GUI.
3. Spostamento reale del mouse (`PRESA_CONTROLLO_UTENTE`) e benchmark sui 5 compiti di prova (Impostazioni Bluetooth, Blocco note, Esplora file, Chrome, app Electron) leggendo `[PILOTA_METRICHE]` in `jarvis.log`.
