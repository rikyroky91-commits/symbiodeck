# Piano: Jarvis veloce come Skydive

*Bozza del 15 dicembre 2026. Riferimento: Skydive di OpenAI, annunciato il 14 dicembre 2026.*

## Obiettivo

Jarvis deve usare l'interfaccia grafica di Windows a voce con la fluidità di Skydive: passi rapidi, correzioni al
volo, e lo schermo che mostra cosa sta per fare. Le funzioni ci sono quasi tutte. Il lavoro vero è la **velocità per
passo** e la **sovrimpressione sullo schermo**.

Obiettivo misurabile: da circa 5-10 s per azione GUI (stima, da misurare) a **1-2 s per azione** nei compiti di
sola interfaccia, senza perdere affidabilità.

Non è un obiettivo: raggiungere i 300 clic al minuto di Skydive. Quella velocità viene da modello, rete e client
progettati insieme da OpenAI. Jarvis passa da Claude Code e resta legato al tempo di un turno del modello.

## Cosa fa Skydive (fonti pubbliche)

- Comandi il computer parlando: vede lo schermo, clicca, scrive, naviga le app. Solo app ChatGPT per macOS, utenti
  Pro, fuori da UE, Regno Unito e Svizzera. Windows annunciato senza data.
- 10x più veloce del computer use di ChatGPT secondo The National (compiti in circa 2 minuti invece di 11); 17x
  secondo TechCrunch, 26x nel livello Fastest (300 clic al minuto).
- Correzioni a voce mentre lavora ("change direction on the go").
- Sovrimpressione: disegna sullo schermo per spiegare cosa fa, fa schizzi, annota le app.
- Sicurezza in tempo reale: una sonda sulle attivazioni interne del modello segnala i comportamenti sospetti, un
  secondo sistema li riesamina e può bloccare l'azione prima che avvenga.
- Schermo e audio non vengono salvati.
- Non si sa se legge lo schermo da screenshot, dall'albero di accessibilità o da entrambi.

## Confronto con Jarvis oggi

| Skydive | Jarvis | Stato |
|---|---|---|
| Controllo a voce di app e finestre | `server/jarvis/schermo_mcp.py`: screenshot, clic, tasti, finestre, UI Automation | Fatto |
| Correzioni durante il lavoro | `cervello.py` `_affida`: un nuovo `esegui` mentre l'esecutore lavora si accoda al compito | Fatto |
| Stop a voce | "stop", "fermati", "basta" chiamano `interrompi()` (`principale.py`) | Fatto |
| Controllo di sicurezza per ogni azione | `guardia.py` come hook PreToolUse, conferma a voce per le azioni irreversibili | Fatto, in altro modo |
| Velocità | Ogni azione GUI è un turno di Opus (`modello_compiti`, effort `medium`) dentro Claude Code, con screenshot di verifica in un turno a parte | **Manca** |
| Sovrimpressione e annotazioni | Nessuna sul monitor del PC | **Manca** |
| Niente schermo salvato | Gli screenshot restano in memoria in `schermo_mcp.py`, ma probabilmente finiscono nelle sessioni di Claude Code salvate su disco | **Da verificare** |

## Fasi

### Fase 1: meno turni per azione

**File:** `server/jarvis/schermo_mcp.py`, `server/jarvis/esecutore.md`.

1. `clic`, `trascina`, `scorri`, `scrivi`, `tasti`, `usa_controllo`: nuovo parametro `guarda` (predefinito `True`).
   Dopo l'azione attende che lo schermo si assesti (fino a 400 ms, finché due catture consecutive non cambiano più)
   e restituisce lo screenshot del risultato. La verifica non costa più un turno.
2. Nuovo strumento `passi(azioni: list)`: una serie di azioni (`clic`, `scrivi`, `tasti`, `scorri`, `attendi`) in
   una sola chiamata, con un solo screenshot finale. Si ferma al primo errore e dice a che passo si è fermato.
   Serve per le sequenze prevedibili: aprire un menu, scegliere una voce, scrivere, confermare.
3. `esecutore.md`: spiegare quando usare `passi` e che lo screenshot dopo un'azione è già la verifica.

**Rischi:** screenshot dopo ogni azione = più token per turno. Mitigazione: con `guarda=True` la cattura è a 1024 px
sul lato lungo, quella piena si chiede con `screenshot`. `passi` aggira il controllo azione per azione: la guardia
deve vedere ogni passo (vedi sotto).

**Sicurezza:** `guardia.py` oggi controlla la chiamata allo strumento. Con `passi` deve ricevere e valutare
l'intera lista; se un solo passo richiede conferma, si chiede conferma per la lista intera con la descrizione dei
passi.

**Fatto quando:** un compito di prova (vedi Misure) richiede almeno il 40% di turni in meno, con lo stesso esito.

### Fase 2: modalità pilota

**File:** `server/jarvis/esecutore.py`, `server/jarvis/cervello.py`, `server/jarvis/voce_mcp.py` (o dove è definito
lo strumento `esegui` della voce), `server/jarvis/principale.py` (`PREDEFINITE`), nuovo `server/jarvis/pilota.md`.

1. Un secondo processo Claude Code, il **pilota**, accanto all'esecutore:
   - modello `modello_pilota` (predefinito `sonnet`, provare `haiku`), effort `effort_pilota` (predefinito `low`);
   - solo il server MCP `schermo` (niente visore, niente Chrome) e `--allowedTools` limitato a `mcp__schermo__*`;
   - prompt corto (`pilota.md`): solo interfaccia, niente terminale, niente file;
   - stessa guardia (`_file_impostazioni`), stesso preavvio a zero token.
2. La voce ha due strumenti: `esegui` (come oggi, all'esecutore) e `pilota` (compiti di sola interfaccia: "apri le
   impostazioni del Bluetooth e collega le cuffie", "metti in pausa e vai al minuto 3"). Nel dubbio, `esegui`.
3. Se il pilota si blocca (3 azioni senza progressi, o un compito che richiede terminale o file), passa il compito
   all'esecutore con il riassunto di cosa ha già fatto.
4. Impostazioni nel pannello: modello ed effort del pilota, interruttore per disattivarlo.

**Rischi:** un modello più piccolo sbaglia di più, e un lavoro rifatto costa più di uno lento (è il motivo per cui
oggi l'esecutore è Opus, vedi il commento in `PREDEFINITE`). Mitigazione: passaggio automatico all'esecutore al primo
segno di difficoltà, e misure prima di cambiare il predefinito.

**Fatto quando:** sui compiti di prova il pilota è almeno 3 volte più veloce dell'esecutore con un tasso di successo
non inferiore di più di 10 punti.

### Fase 3: sovrimpressione sullo schermo

**File:** nuovo `server/jarvis/sovrimpressione.py` (processo separato), `server/jarvis/schermo_mcp.py`.

1. Finestra trasparente a tutto schermo su ogni monitor: `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST |
   WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE`. Non ruba il fuoco e i clic la attraversano. Esclusa dagli screenshot con
   `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`, così il modello non vede i propri disegni.
2. `schermo_mcp.py` le parla via pipe locale o UDP su 127.0.0.1:
   - **cursore fantasma**: un cerchio nel punto del clic, 300 ms prima del clic (attesa regolabile, 0 per il livello
     più veloce);
   - **didascalia**: una riga in basso con cosa sta facendo, presa da `trame.descrivi_azione`;
   - **bordo colorato** attorno allo schermo mentre Jarvis ha il controllo di mouse e tastiera.
3. Nuovo strumento `annota(forme, secondi)`: riquadri, frecce, cerchi e testo in coordinate dell'ultimo
   screenshot, per le richieste in cui l'utente vuole vedere, non far fare ("fammi vedere dove si cambia il DNS").
4. **Freno di emergenza**: Esc tenuto premuto per 1 s (hook di tastiera a basso livello nella sovrimpressione)
   interrompe pilota ed esecutore, come "stop" a voce.
5. Non durante i giochi a schermo intero: si usa il rilevamento della modalità gioco che già esiste.

**Rischi:** le finestre in primo piano possono interferire con i giochi e con le app a schermo intero esclusivo;
`WDA_EXCLUDEFROMCAPTURE` richiede Windows 10 2004 o successivo.

**Fatto quando:** il cursore fantasma e la didascalia compaiono a ogni azione, non compaiono negli screenshot, Esc
tenuto premuto ferma il lavoro entro 1 s.

### Fase 4: schermo non salvato e screenshot più leggeri

1. Verificare se le immagini restituite da `schermo_mcp.py` finiscono nei file di sessione di Claude Code
   (`~/.claude/projects/...`). Se sì: per il pilota, sessione non salvata o pulizia delle immagini dalla sessione a
   fine compito; per l'esecutore, opzione nel pannello.
2. Cattura più leggera: 1024-1280 px sul lato lungo per il pilota invece di 1568, e cattura della sola finestra
   attiva quando basta.
3. Più UI Automation, meno immagini: dopo `usa_controllo` restituire la lettura testuale aggiornata della finestra
   invece dello screenshot, quando la finestra ha controlli leggibili.

## Misure

Prima di ogni fase e dopo, sullo stesso PC, cinque compiti di prova ripetuti tre volte:

1. Aprire Impostazioni, andare in Bluetooth, attivare o disattivare il Bluetooth.
2. Nel Blocco note: scrivere tre righe, salvare sul Desktop con un nome dato.
3. In Esplora file: creare una cartella, rinominarla, spostarci un file.
4. In Chrome: cercare una pagina e aprire il terzo risultato.
5. In un'app Electron (Discord o Spotify): portare in primo piano e fare un'azione dal menu.

Per ogni prova: tempo totale, numero di turni del modello, token, esito (riuscito, riuscito con aiuto, fallito).
I numeri vanno in `jarvis.log` con un'etichetta, così il confronto si fa con lo stesso registro.

## Cosa non facciamo

- **Sonda sulle attivazioni del modello** come Skydive: con Claude non si può. La guardia sugli strumenti resta il
  controllo, ed è già per azione.
- **Computer use tramite l'API di Anthropic** invece che tramite Claude Code: sarebbe più veloce (niente prompt di
  sistema di Claude Code, streaming diretto), ma consuma token a pagamento invece della quota dell'abbonamento. Da
  riconsiderare solo se le fasi 1 e 2 non bastano.

## Ordine e test

Fase 1, poi 2, poi 3. La 4 si può fare in parallelo. Il codice Windows (ctypes, finestre, hook di tastiera) gira solo
su Windows: i test vanno in `tests/` con la stessa regola degli altri (saltati fuori da Windows) e girano nella CI su
`windows-latest`. Il comportamento reale si verifica sul PC.

## Fonti

- [TechCrunch, 14 dicembre 2026](https://techcrunch.com/2026/12/14/openais-skydive-offers-high-speed-voice-controlled-computer-use/)
- [The National, 15 dicembre 2026](https://www.thenationalnews.com/future/technology/2026/12/15/openai-launches-skydive-as-fastest-way-for-ai-to-operate-a-computer/)
- [OpenAI su X](https://x.com/OpenAI/status/2132557295125139942)
