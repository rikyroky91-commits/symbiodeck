# Symbiodeck: audit Skydive v2, Maverick e app desktop (2026-12-16, sessione cloud)

Nota per `~/memoria-claude` sul PC di casa. Dalla sessione cloud la cartella non si raggiunge, e il PC Windows non si
può collegare a una sessione cloud: questa nota sta nel repo e Claude Code sul PC la copia lì.

## Dove sta il lavoro
- Repo `rikyroky91-commits/symbiodeck`, branch `claude/nifty-lovelace-ietp36` (non ancora su `main`, nessuna PR).
- Commit: P0 (presa mouse, conferma clic, GDI+, sfera), P1 (voce Live, attesa adattiva, incolla, app dal menu Start,
  sfera compatta, requisiti NVIDIA), Lavagna v3, Turbo, Maverick e app desktop Symbiodeck.
- Dettagli e scelte: `LEGGIMI.md`, sezione Skydive, punti «Audit Skydive v2» e «Modalità Maverick e app desktop».

## Nomi decisi dall'utente
- **Maverick** = tutta la modalità pilota dello schermo (impostazione `pilota_attivo`, accesa di base).
- **Turbo** = la marcia veloce di Maverick (impostazione `turbo`, spenta di base): le frasi che iniziano con apri,
  chiudi, clicca, premi, scrivi, digita, incolla, seleziona, scorri, vai su/in, torna indietro vanno dritte al
  pilota senza il modello voce (~3 s in meno). Accendere Turbo accende Maverick.
- **Symbiodeck** = l'app desktop: `web/app.html` aperta da `server/app_desktop.py` con Edge `--app=`; collegamento
  `Symbiodeck.lnk` sul Desktop e nel menu Start. Schede Jarvis (pannello completo), Pannello e casa, Configurazione;
  tasti ✈ Maverick e ⚡ Turbo in alto. Funziona anche senza tablet.

## Scelte diverse dal piano di Antigravity (e perché)
- Presa del mouse con Raw Input (`mouse_vero.py`), non con l'hook `WH_MOUSE_LL`, che rallentava il mouse di tutto il PC.
- Conferma dei clic irreversibili (Invia, Elimina, Paga…) in `schermo_mcp.py`, non in `guardia.py`: l'hook non conosce
  la scala dello screenshot. Lettura UI Automation al massimo 250 ms; se non risponde, il clic passa.
- Attesa dopo un'azione adattiva (2,5–8 s), non 2,5 s fissi. Incolla sopra 60 caratteri, non 25.
- Modalità Live Diretta e doppio microfono NON fatti: microfono sempre aperto verso Google e eco da tarare
  sull'hardware vero. Al loro posto Turbo. Da riprendere solo con prove dal vivo.
- App desktop senza interfaccia nativa a parte: riusa le pagine del server (una sola copia delle impostazioni).

## Provato e non provato
- Provato su Linux: suite completa `python tests/tutti.py` 51 ok, 0 falliti, 11 saltati (solo Windows).
- Mai provato su Windows: Raw Input, UI Automation, appunti, dxcam, GDI+ (pillola), sfera compatta, avvio diretto
  delle app, «Prova adesso», voce di Gemini Live, Turbo a voce, tasti ✈/⚡ sul tablet, app Symbiodeck e il suo
  collegamento.

## Da fare
- Prove sul PC (elenco nel prompt `docs/prompt-claude-code-pc.md`), poi aggiornare LEGGIMI con Provato/Non provato.
- Unire il branch su `main` solo quando l'utente lo dice.
- Rinnovare `claude auth login` sul PC prima del 19–22 dicembre.

## Preferenze dell'utente viste in questa sessione
- Scrive in italiano; vuole conclusione prima, niente giri di parole, e che si contesti quello che non convince.
- Dà i nomi alle modalità (Maverick, Turbo, Symbiodeck): usarli tali e quali in interfaccia, voce e documenti.
