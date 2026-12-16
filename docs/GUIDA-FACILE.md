# 📖 Guida facile a SymbioDeck / Jarvis (a prova di errore)

Benvenuto! Questa guida ti spiega passo per passo come installare e usare **Jarvis** su **qualsiasi PC Windows**, senza paura di sbagliare o di rompere qualcosa.

---

## 1. Cosa ti serve (anche solo un PC Windows)

- Un PC con **Windows 10 o Windows 11**.
- Un **microfono** e delle **casse** (o cuffie) collegati al PC.
- **Tutto il resto è facoltativo**:
  - Se hai un vecchio **tablet Android** puoi usarlo come schermo/microfono secondario, ma se non ce l'hai nella pagina di configurazione basta cliccare **"Non ho un tablet"**.
  - **Meta Quest 3** e **iPhone / Apple Watch** sono extra facoltativi.

---

## 2. Installazione in 3 minuti (3 clic)

1. Scarica o clona questa cartella sul tuo PC.
2. Fai **doppio clic** su **`installa.cmd`** (nella cartella principale).
3. Si aprirà da sola nel browser la **Configurazione guidata** (`http://127.0.0.1:47800/configura`).
   - **Luce verde** = tutto pronto.
   - **Luce rossa** = clicca il pulsante **Installa** lì accanto e aspetta che finisca.
   - **Luce grigia** = cosa facoltativa (puoi ignorarla).

   - Le librerie per la scheda video **NVIDIA** (~1 GB) si installano da sole **solo se il PC ne ha una**: su PC con
     AMD, Intel o senza scheda video Jarvis usa il processore, senza errori.
4. Quando Jarvis è acceso, nel **Passo 3** clicca **▶ Prova adesso**: in pochi secondi controlla che il microfono
   mandi suono, accende la sfera in alto sullo schermo principale, legge le misure dello schermo (l'immagine non va da
   nessuna parte) e ti dice «Eccomi». Ogni voce ha ✓ o ✗ con cosa controllare.

> 💡 Se Windows ti chiede il permesso del Firewall per Python, scegli **"Reti private"**.

---

## 3. Scegli il tuo modello AI (cambiabile quando vuoi)

Nel **Passo 3 (Jarvis)** della Configurazione guidata puoi scegliere quale cervello usare su questo PC con un clic:

### ⚡ Opzione A — Gemini Live (Consigliata: la più veloce, stile Skydive)
Jarvis vede lo schermo in streaming continuo e risponde in diretta, senza consumare la quota di Claude.
1. Vai su [aistudio.google.com/apikey](https://aistudio.google.com/apikey) e clicca **Create API key** (è gratis per iniziare).
2. Copia la chiave (inizia con `AIza...`).
3. Nella Configurazione guidata incollala in **Chiave API Gemini** e clicca **Salva chiave Gemini**.
4. Fine! Il motore viene impostato automaticamente su **Live (streaming)**.

### 🧠 Opzione B — Claude Code (se hai già Claude Pro o Max)
1. Nella Configurazione guidata clicca **Installa Claude Code** (se manca) e fai l'accesso nella finestra che si apre (`claude auth login`).
2. Nel pannello **Motore AI di questo PC** clicca **Claude Code** (oppure scegli **Sonnet** / **Haiku** nelle impostazioni).

### 💻 Opzione C — 100% Locale / Offline (nessun abbonamento, nessun cloud)
Perfetto se non vuoi chiavi API o vuoi lavorare senza Internet (gira sulla scheda video del tuo PC):
1. Nel pannello **Motore AI di questo PC** clicca **Solo locale (offline)**.
2. Scendi al **Passo 4 (Cervello locale)**: clicca **Installa llama.cpp**, poi scarica il modello con l'etichetta verde **consigliato** (scelto apposta per la memoria della tua scheda video).
3. Se hai già **Ollama** o un altro server locale, scegli *"Ho già un server"* e inserisci l'indirizzo.

> 🔄 Puoi cambiare motore e velocità (**Prudente**, **Normale**, **Razzo**) in qualunque momento sia dalla Configurazione guidata sia dalle **Impostazioni**.

---

## 4. Come parlare a Jarvis e capire la sua grafica

Quando Jarvis lavora sullo schermo, vedi una **sfera olografica animata in alto al centro** e un **alone luminoso** attorno al monitor. Ogni colore e animazione ti dice cosa sta facendo in quel momento:

| Colore | Animazione | Cosa sta facendo Jarvis |
|---|---|---|
| **Ciano (`#39D5FF`)** | Anello sonoro reattivo alla voce | **In ascolto**: ti sta sentendo |
| **Ambra (`#FFB341`)** | Anelli veloci con 3 satelliti orbitali | **Sta pensando**: elabora la richiesta |
| **Azzurro (`#60A5FA`)** | Impulso + cursore lampeggiante `▍` | **Sta scrivendo**: digita testo o scorciatoie |
| **Ciano + ripple oro** | Mirino olografico + scia fluida | **Sta cliccando**: muove il cursore e agisce sulle app |
| **Viola (`#C084FC`)** | Scintilla orbitale | **Sta disegnando**: mostra cerchi, frecce o checklist sullo schermo |
| **Verde (`#4DFFB8`)** | 6 barre equalizzatore vocali | **Sta parlando**: ti risponde a voce |
| **Rosso (`#FF5468`)** | Onda radar | **Conferma o Stop**: aspetta un tuo "sì" oppure si è fermato |

### Frasi pronte da provare subito
- *"Hey Jarvis, apri Impostazioni e accendi il Bluetooth"*
- *"Hey Jarvis, apri Blocco note e scrivi la lista della spesa"*
- *"Hey Jarvis, fammi vedere dove si cambia il DNS"* → **disegna frecce/cerchi sullo schermo senza cliccare**
- *"Modalità razzo"* → va alla massima velocità
- *"Vai più piano"* → modalità prudente (più facile da seguire con gli occhi)

### 🛑 I 4 modi per fermarlo all'istante (zero paura di sbagliare!)
Se Jarvis sta facendo qualcosa che non vuoi, puoi fermarlo **in meno di 1 secondo** in 4 modi diversi:
1. **Muovi il mouse**: appena sposti la mano, Jarvis si ferma subito e ti cede il controllo.
2. **Premi `Esc` due volte** (oppure tienilo premuto 1 secondo).
3. **Clicca il tasto rosso `■` (STOP)** dentro la pillola sotto la sfera in alto.
4. **Di' "stop"** (o *"fermati"*, *"basta"*) a voce.

Inoltre, prima di azioni pericolose (cancellare file, chiudere finestre con `Alt+F4`, comandi di sistema) e prima di
cliccare pulsanti come **Invia**, **Elimina**, **Paga**, **Acquista** o **Svuota cestino**, Jarvis si ferma da solo e
ti chiede **conferma a voce**.

> Il mouse conta solo se lo muovi **tu** con la mano: i movimenti fatti da Jarvis o da programmi di controllo remoto
> non lo fermano, e quello che hai fatto col mouse prima di dargli il comando non conta.

---

## 5. Problemi comuni e soluzioni in 10 secondi

- **"Non ho un tablet Android, posso usarlo lo stesso?"**
  Sì! Nella Configurazione guidata (Passo 2) clicca **"Non ho un tablet"**: userà microfono e casse del PC.
- **"Non ho una chiave Gemini, si blocca tutto?"**
  No: se manca la chiave Gemini, Jarvis usa automaticamente Claude Code (o il modello locale se impostato).
- **"Con Gemini Live sento una voce diversa da quella di Jarvis"**
  È la voce di Gemini Live, che parla mentre lavora (risposte 2-4 secondi prima). Se preferisci sempre la voce di
  Jarvis: Impostazioni → **Voce di Gemini Live** → no.
- **"Dove trovo tutte le impostazioni sul PC?"**
  Apri **Symbiodeck** (collegamento sul Desktop e nel menu Start): una finestra con Jarvis completo (conversazione,
  Parla, Stop, tutte le sue impostazioni), Pannello e casa, Configurazione guidata, e in alto i tasti ✈ Maverick e
  ⚡ Turbo. Funziona anche senza tablet: imposta il microfono del PC e conferma le azioni con un clic su Sì.
- **"Cos'è la modalità Maverick?"**
  È il pilota dello schermo: Jarvis usa mouse, tastiera e annotazioni sul PC. Si accende e spegne col tasto ✈
  (tablet, nel pannello di Jarvis in alto, o app Symbiodeck) oppure a voce: «Jarvis, modalità Maverick» /
  «disattiva Maverick». Spenta, i comandi sullo schermo li fa l'esecutore, più lento.
- **"Voglio che i comandi sullo schermo partano prima"**
  Accendi **Turbo**, la marcia veloce di Maverick (tasto ⚡, oppure «Jarvis, turbo»; per spegnerlo «disattiva
  turbo»). Le frasi che iniziano con apri, chiudi, clicca, premi, scrivi, scorri, vai su… vanno dritte al pilota:
  circa 3 secondi in meno. Le domande, la musica, le luci e «cerca…» passano come sempre da Jarvis. Accendere Turbo
  accende anche Maverick. Se una richiesta finisce nel posto sbagliato, spegni Turbo.
- **"Jarvis non mi sente"**
  Controlla nel Passo 3 / Impostazioni che sia selezionato il microfono giusto (`PC` o `Tablet`) e che Windows non abbia il microfono in muto.
- **"Si muove troppo veloce / troppo lento"**
  Di' *"vai più piano"* oppure *"modalità razzo"*, oppure cambia **Velocità pilota schermo** nella Configurazione guidata.
- **"Gli screenshot restano salvati da qualche parte?"**
  No per default: il pilota non salva sessioni e le immagini vengono pulite automaticamente (`salva_schermo = False`).
