🇬🇧 [English](README.md) · 🇮🇹 **Italiano**

# 🧬 SymbioDeck

**Il PC Windows che ti ascolta, vede lo schermo e si comanda anche con le mani.** Dici che cosa vuoi e lo fa Jarvis, a
voce. Maverick usa mouse e tastiera al posto tuo. Con una webcam, Touch OS e Holo Desk mettono Windows davanti alle tue
mani. Basta il PC: tablet, iPhone, Apple Watch e Quest 3 sono in più.

![Windows](https://img.shields.io/badge/PC-Windows%2010%2F11-0078D6) ![Python](https://img.shields.io/badge/server-Python%20stdlib-3776AB) ![Maverick](https://img.shields.io/badge/Maverick-Gemini%20Live%2024%20kHz-35C8FF) ![App Desktop](https://img.shields.io/badge/app-Symbiodeck%20Desktop-FFB341) ![Jarvis](https://img.shields.io/badge/agente-Claude%20Code%20%2B%20MCP-D97757) ![Voce](https://img.shields.io/badge/voce-openWakeWord%20%C2%B7%20Whisper-6E56CF) ![Percezione](https://img.shields.io/badge/percezione-MediaPipe%20%C2%B7%20YAMNet-0097A7) ![Quest 3](https://img.shields.io/badge/realt%C3%A0%20mista-Quest%203%20%C2%B7%20Moonlight-1C1E20) ![Android](https://img.shields.io/badge/tablet-Android%208%2B-3DDC84) ![iPhone](https://img.shields.io/badge/iPhone%20%26%20Watch-SwiftUI-000000) ![Local first](https://img.shields.io/badge/privacy-prima%20in%20locale-3ddc97)

**[Guarda](#-guarda-che-cosa-fa)** · **[Comincia](#-comincia-in-tre-passi)** · **[L'app](#-lapp-symbiodeck)** · **[Tutte le funzioni](#-tutte-le-funzioni)** · **[Le mani](#-le-mani-da-vicino)** · **[Come funziona](#-come-funziona)** · **[Guida facile](docs/GUIDA-FACILE.md)**

## 🎬 Guarda che cosa fa

| 🎙️ Gli parli e lavora sul PC | ✈ Maverick usa lo schermo al posto tuo |
|---|---|
| ![Demo di Jarvis](docs/clip/jarvis-demo.gif) | ![Demo di Maverick](docs/symbiodeck-maverick-demo.gif) |
| **✋ Touch OS: tutto Windows con le mani** | **🖐️ Holo Desk: una scrivania fatta per le mani** |
| ![Demo di Touch OS](docs/clip/touch-os.gif) | ![Demo di Holo Desk](docs/clip/holo-desk.gif) |

<sub>Nelle clip dati, cartelle e finestre sono finti. In quelle delle mani il movimento è simulato: una mano disegnata passa
davanti al riconoscimento vero, che la segue e comanda la scena come farebbe con la tua. Non è una ripresa dal vivo.</sub>

## 🚀 Comincia in tre passi

1. Scarica questa repo e fai doppio clic su **`installa.cmd`**. Non servono permessi di amministratore.
2. Si apre la configurazione guidata: verde è pronto, rosso manca (c'è il pulsante per installarlo), grigio è facoltativo.
3. Apri **Symbiodeck** dal Desktop e segui il giro dell'app, due minuti. Poi di' *«Hey Jarvis»*.

Ti serve un'intelligenza, a scelta: una chiave **Gemini** (la più veloce), **Claude Code**, oppure un modello **locale**
che gira sul tuo PC senza Internet. Se qualcosa non torna c'è la [guida a prova di errore](docs/GUIDA-FACILE.md).

<details><summary><b>I passi nel dettaglio, con tablet, cervello locale e secondo monitor</b></summary>


1. **PC (Windows 10/11)**: scarica questo repository e fai doppio clic su **`installa.cmd`**. Non servono permessi di
   amministratore. Se manca Python si offre di installarlo (winget), poi fa partire il server all'accesso e apre la
   **configurazione guidata**. Facoltativo: [MSI Afterburner](https://www.msi.com/Landing/afterburner) per gli FPS e
   la temperatura della CPU.
2. **🧭 Configurazione guidata** (*Pannello PC - Configurazione* sul Desktop): prima mostra cosa ha trovato sul *tuo*
   PC (scheda video di qualsiasi marca, RAM, Python, lingua di Windows, rete, porte occupate) e adatta ogni passo a
   quello. Luci verdi, rosse e grigie dicono cosa è pronto, cosa manca e cosa è facoltativo; ogni pezzo mancante è a
   un clic, installato in sottofondo con la barra di avanzamento. Niente tablet? Jarvis usa microfono e casse del PC.
   Niente abbonamento Claude? Jarvis può andare solo con il cervello locale. Non ti servono Alexa, gesti, visore o
   iPhone? *Non mi serve*.
3. **Tablet (Android 8+)**: installa `PannelloPC.apk` dall'[ultima release](https://github.com/rikyroky91-commits/symbiodeck/releases/latest)
   e aprila. Trova il PC da sola mentre l'abbinamento è aperto (configurazione → **📲 Apri l'abbinamento**): col cavo
   USB si collega subito, in Wi-Fi la configurazione ti chiede di **consentirlo**.
4. **🧠 Cervello locale per Jarvis** (facoltativo, nella configurazione): il pannello scarica llama.cpp (CUDA per
   NVIDIA, Vulkan per AMD/Intel, altrimenti CPU) e il modello più adatto alla tua scheda video o alla RAM (da Qwen3 4B
   fino a Qwen 3.8 27B, quello che usiamo su una RTX 3080 Ti da 12 GB), oppure usa un server che hai già (Ollama,
   llama-server). Jarvis ci passa senza Internet, vicino al limite d'uso di Claude o in modalità privata. Zero token,
   niente esce dal PC.
5. Extra facoltativi: [Apollo](https://github.com/ClassicOldSong/Apollo) sul PC e Artemis sul tablet per il secondo
   monitor; installazione come app di sistema (root) per tutte le funzioni di alimentazione (vedi `LEGGIMI.md`).

</details>

## 🧭 L'app Symbiodeck

Tutto parte da qui, anche se è la prima volta. Un **tour guidato** ti mostra dove sta ogni cosa, ogni funzione ha i suoi
passi e le frasi da provare, e in basso c'è sempre un consiglio adatto alla pagina in cui sei.

![Il tour guidato dell'app](docs/app/tour.gif)

| Inizio: chiedi, primi passi, idea del giorno | Scopri: ogni funzione spiegata |
|---|---|
| ![Pagina Inizio](docs/app/inizio.png) | ![Pagina Scopri](docs/app/scopri.png) |
| **Mani: gesti e calibrazione** | **Impostazioni in parole semplici** |
| ![Pagina Mani](docs/app/mani.png) | ![Pagina Impostazioni](docs/app/impostazioni.png) |

- Le impostazioni mostrano prima quelle che servono a tutti. Le altre compaiono con «Mostra anche le avanzate» o cercandole.
- L'app è in **sette lingue**: italiano, inglese, tedesco, spagnolo, francese, russo e cinese. I dettagli delle funzioni sono
  in italiano e inglese; i comandi istantanei a voce si dicono in italiano.

## 📚 Tutte le funzioni

Sono le stesse che trovi nell'app alla voce **Scopri**, dove ognuna ha i passi e quello che serve.

<!-- funzioni: scritte da docs/clip/elenco_funzioni.py, non a mano -->

### Parlare con Jarvis

![Jarvis capisce la richiesta, guida Spotify, risponde e fa un secondo lavoro accanto](docs/clip/jarvis-demo.gif)

| Funzione | Che cosa fa | Provala |
|---|---|---|
| **Parla con Jarvis** | Dici «Hey Jarvis» e chiedi: ti risponde a voce e, se serve, lavora sul PC al posto tuo. | «Hey Jarvis, che tempo fa domani?» |
| **Lavori veri sul PC** | Affidagli un compito intero: file, programmi, ricerche, configurazioni. Lo fa un agente potente e ti racconta com'è andata. | «Liberami un po' di spazio sul disco» |
| **Due lavori insieme** | Mentre lavora puoi chiedergli altro: va in coda, oppure parte subito accanto se dici «nel frattempo». | «Nel frattempo cerca un volo per Parigi» |
| **Dettatura** | Scrive nella finestra davanti quello che dici, senza passare da nessun modello in rete. | «Inizia dettatura» |
| **Promemoria, timer e buongiorno** | Ti ricorda le cose all'ora giusta e al mattino ti fa il punto: impegni, meteo, stato del PC. | «Ricordami alle 18 di chiamare Marco» |
| **Si ricorda di te** | Impara le cose stabili su di te e i suoi errori, e le usa nelle conversazioni dopo. Decidi tu cosa tiene. | «Ricorda che lavoro da casa il venerdì» |
| **Note per ogni app** | Insegnagli una regola che vale solo in un programma: la ricorda quando quel programma è davanti. | «Nota per WhatsApp: niente punto finale» |
| **Tabelle e grafici invece di parole** | Quando la risposta è un confronto o un elenco, Jarvis te la disegna sul tablet o nel visore. | «Confrontami queste tre schede video in una tabella» |

### Maverick: lo schermo fa da solo

![Maverick lavora sullo schermo](docs/symbiodeck-maverick-demo.gif)

![Prima di Invia aspetta il tuo sì](docs/symbiodeck-gmail-guard.png)

| Funzione | Che cosa fa | Provala |
|---|---|---|
| **Maverick** | Il pilota: vede lo schermo e usa mouse e tastiera al posto tuo. Trova i pulsanti per nome e controlla che il clic abbia funzionato. | «Apri le impostazioni Bluetooth» |
| **Turbo** | La marcia veloce di Maverick: «apri», «clicca», «scrivi» vanno dritti allo schermo, circa tre secondi prima. | «Attiva il turbo» |
| **Comandi istantanei** | I comandi di tutti i giorni in pochi centesimi di secondo, senza Internet e senza consumare niente. | «Scorri giù» |
| **Fammi vedere dove** | Disegna frecce, cerchi e passi numerati sullo schermo: impari a farlo tu, lui non tocca niente. | «Fammi vedere dove cambio lo sfondo» |
| **Finestre per nome** | Sposta, affianca, riduci o chiudi una finestra dicendone il nome, e annulla se cambi idea. | «Affianca Firefox a sinistra» |
| **Prima di Invia, Elimina, Paga** | Quello che non si può annullare aspetta il tuo sì. Se intanto la finestra cambia, non clicca. | «Sì, procedi» |
| **Lavora in sottofondo** | Maverick usa una finestra senza prenderti il mouse, oppure vede solo l'app che scegli. | In Impostazioni, «Maverick e lo schermo», mostra le avanzate. |
| **Ricerca approfondita** | Un agente legge più pagine, controlla ogni citazione e ti prepara un riassunto con le fonti. | «Fai una ricerca approfondita sulle pompe di calore» |
| **Siti e ricerche dirette** | «Apri YouTube» o «cerca cuffie su Amazon»: la pagina giusta si apre subito, senza passare dal mouse. | «Apri YouTube» |
| **Annulla le modifiche ai file** | Se Jarvis ha cambiato un file e non ti piace, rimette tutto com'era. | «Annulla l'ultima modifica» |

### Comandare con le mani

![Touch OS: doppio clic, finestra presa e agganciata, zoom e menu](docs/clip/touch-os.gif)

![Holo Desk: pannelli e app presi con le mani](docs/clip/holo-desk.gif)

| Funzione | Che cosa fa | Provala |
|---|---|---|
| **Touch OS** | Tutto Windows diventa un monitor touch: muovi la mano davanti alla webcam e pizzichi per cliccare. | Accendi Touch OS e mettiti dove la webcam vede bene la mano. |
| **Holo Desk** | Una scrivania olografica a tutto schermo: pannelli, cartelle e app che sposti e ingrandisci con due mani. | Nella pagina Mani premi «Apri Holo Desk»: si apre a tutto schermo. |
| **Menu con la V** | Indice e medio alzati e fermi: compare un menu attorno alla mano con otto azioni, tastiera e Jarvis compresi. | Alza indice e medio e tieni ferma la mano. |
| **Calibra la mano** | Venti secondi per adattare cursore e pizzico alla tua mano e alla distanza della webcam. | Nella pagina Mani premi «Calibra la tua mano». |
| **Gesti davanti al tablet** | Sedici gesti: mano aperta per parlare, pollice su o giù per sì e no, pugno per le luci. | «Attiva i gesti» |

### Casa e sicurezza

![Ogni funzione si spiega da sola nell'app](docs/app/sentinella.png)

| Funzione | Che cosa fa | Provala |
|---|---|---|
| **Luci, TV e Alexa** | Comanda la casa a voce o dal tablet: passa dritto ad Alexa, senza intelligenza artificiale in mezzo. | «Spegni le luci del salone» |
| **Sentinella** | Il tablet diventa una telecamera di sicurezza: foto e video dei movimenti, salvati solo sul tuo PC. | «Attiva la sentinella» |
| **Modalità Ultron** | Jarvis si accorge della stanza: chi c'è, un campanello, un vetro rotto. Tutto riconosciuto sul PC. | «Attiva modalità Ultron» |
| **Guarda e capisce** | Mostragli un oggetto o un'etichetta: scatta una foto, dopo averti chiesto il permesso, e te la spiega. | «Guarda questa scheda e dimmi che modello è» |
| **Face Lock** | Blocca mouse e tastiera quando ti allontani e li sblocca col tuo volto. C'è sempre un PIN di riserva. | Apri Face Lock e imposta prima un PIN. |
| **Automazioni** | Quando succede una cosa, il PC ne fa altre: parte un gioco e si abbassano le luci. | Apri Automazioni e premi «Aggiungi automazione». |

### Tablet, telefono e visore

![Il PC in realtà mista con Quest 3](docs/jarvis-xr.png)

| Funzione | Che cosa fa | Provala |
|---|---|---|
| **Il tablet come pannello** | Un vecchio tablet Android diventa un pannello sempre acceso: dati del PC, app e scorciatoie da toccare. | Installa PannelloPC.apk sul tablet. |
| **Tablet come secondo monitor** | Uno schermo in più per Windows sul tablet, con una barra di app pronte. | Installa Apollo sul PC e Artemis sul tablet. |
| **iPhone e Apple Watch** | Parli con Jarvis dal telefono o dal polso, in casa o fuori, e confermi le azioni. | Installa l'app dalla pagina delle versioni. |
| **Quest 3 in realtà mista** | Jarvis e il PC diventano ologrammi nella stanza: finestre, giochi e una bacchetta per cerchiare le cose. | «Aprimi la cartella delle foto» |

### Il PC sotto controllo

![Il pannello sul tablet](docs/pannello.png)

| Funzione | Che cosa fa | Provala |
|---|---|---|
| **Temperature, FPS e memoria** | Processore, scheda video, memoria e fotogrammi in diretta. Se scaldano troppo te lo dice. | «Rapporto sui sistemi» |
| **App e scorciatoie** | Un tocco apre un'app, preme una combinazione o fa una catena di azioni, luci comprese. | «Avvia modalità cinema» |
| **Quando giochi** | Jarvis si fa da parte: libera la scheda video, non ruba il fuoco e a fine partita ti dice com'è andata. | «Com'è andata la sessione?» |
| **Accendi e spegni da lontano** | Sospendi, riavvia, spegni e riaccendi il PC dal tablet. | «Metti il PC in sospensione» |
| **Meteo** | Il tempo della tua città, senza chiavi né account. | «Che tempo fa?» |
| **Quanto tempo al PC** | Ti dice quanto hai giocato, lavorato o guardato video oggi. I dati restano sul PC. | «Quanto ho giocato oggi?» |
| **Volume delle app e uscita audio** | Abbassi solo Discord, o passi dalle casse alle cuffie, a voce o dal tablet. | «Volume di Discord al 30» |
| **Storico delle partite** | Fotogrammi e temperature di ogni partita, e il confronto prima e dopo una modifica al PC. | Gioca almeno tre minuti: la partita si salva da sola. |

### Intelligenza e privacy

![Una scelta per tutti i modelli](docs/clip/configura-vetro.png)

| Funzione | Che cosa fa | Provala |
|---|---|---|
| **Scegli il cervello** | Gemini per la velocità, Claude per i lavori difficili, oppure tutto sul tuo PC. Un tocco imposta tutto. | Apri Impostazioni, «Cervello e consumi». |
| **Cervello locale** | Un modello che gira sulla tua scheda video: subentra da solo senza Internet o quando finisce la quota. | In Installazione scarica il modello adatto al tuo PC. |
| **Modalità privata** | Tutto resta sul PC: voce, cervello e memoria. Niente esce, nemmeno una parola. | «Modalità privata» |
| **Ore di silenzio** | Di notte niente avvisi spontanei; i promemoria che hai messo tu suonano lo stesso. | In Strumenti apri «Ore di silenzio». |
| **Voce per Claude Code** | Le tue sessioni di Claude Code parlano con la voce di Jarvis e ti chiedono le decisioni. | In Tablet e casa, sezione Jarvis, copia il comando di collegamento. |
| **Impara da te** | Si segna gli errori che gli fai notare e i lavori che ripeti, e la volta dopo fa meglio. | «Ricordati che quando detto un messaggio faccio pause lunghe» |
| **Copia di sicurezza** | Tutte le impostazioni in un file cifrato, da rimettere su un altro PC o dopo una reinstallazione. | Apri Installazione, «Copia di sicurezza», e scegli una password. |
| **In sette lingue** | App, tablet e pagine in italiano, inglese, spagnolo, francese, tedesco, russo e cinese. | Scegli la lingua in basso a sinistra. |

<!-- fine funzioni -->

## ✋ Le mani, da vicino

Una webcam normale, niente guanti né visore. La **mano di vetro** che vedi nelle clip è quella che compare davvero sullo
schermo: sta sul punto che tocca, le dita si accendono man mano che il pizzico si chiude e il pulsante si illumina **prima**
che tu lo prema. L'idea viene dai visori Meta Quest e Apple Vision Pro.

| Gesto | Che cosa fa |
|---|---|
| Muovi la mano | Sposta il puntatore. Quando rallenti diventa più preciso |
| Pizzica e lascia | Clic. Due volte di fila: doppio clic |
| Pizzica e alza la mano | Scorre in giù, come il dito sul telefono. Abbassandola risale. Anche in Esplora file |
| Pizzica, tieni e muovi | Trascina file e pannelli. In un elenco parti di lato, o tieni fermo un attimo prima di muoverti |
| Pugno fermo su una finestra | La prendi e la sposti. Sul bordo si aggancia a metà schermo, in alto lo riempie |
| Due mani in pizzico | Allontanale per ingrandire, avvicinale per rimpicciolire |
| Vittoria tenuta ferma | Apre il menu attorno alla mano |
| Esc due volte | Spegne tutto, sempre |

**La prima volta fai «Calibra la tua mano»** (venti secondi): adatta puntatore e pizzico a te. Se la mano disegnata ti dà
fastidio, spegni «Mostra la mano» e resta solo il puntatore.

## 🧠 Come funziona

```mermaid
flowchart LR
  subgraph S["Sensi"]
    T["Tablet Android<br/>telecamera · microfono · altoparlante"]
    Q["Meta Quest 3<br/>mani · telecamera passthrough"]
    I["iPhone · Apple Watch"]
  end
  subgraph B["Cervello: il PC Windows"]
    P["Percezione locale<br/>openWakeWord · Silero VAD · faster-whisper<br/>MediaPipe · YAMNet"]
    R["Regole locali<br/>nessun modello, zero token"]
    V["Modello della voce<br/>Claude veloce, circa 1,4 s"]
    M["Maverick + Turbo<br/>Gemini Live 24 kHz · DXGI"]
    E["Agente esecutore<br/>Claude Code + Opus<br/>MCP: schermo · mouse · tastiera · telecamera"]
    L["LLM locale<br/>llama.cpp sulla GPU"]
    D["App Desktop Symbiodeck<br/>Windows 10/11 (Edge/Chrome)"]
  end
  T --> P
  Q --> P
  I --> V
  D --> V
  P --> R
  P --> V
  P -. "⚡ Turbo: apri/clicca/scrivi" .-> M
  V --> M
  V --> E
  V -. "senza rete o vicino alla quota" .-> L
  M --> W["Windows · app · file · casa"]
  E --> W
```

Ogni livello si sveglia solo quando quello sotto, più economico, ha visto o sentito qualcosa. Parola chiave,
riconoscimento vocale, gesti e attenzione alla stanza girano sul PC; a Claude arriva solo testo, e solo quando gli
parli.

## 🔎 Approfondimenti

Apri quello che ti interessa.

<details><summary><b>🎙️ Un agente vocale, non un chatbot</b></summary>

Di' ***"Hey Jarvis"*** vicino al tablet, anche a schermo spento, e chiedi un lavoro vero: *"liberami un po' di spazio
e apri Steam"*, *"installa l'ultimo driver della scheda video"*, *"scopri perché il PC è lento"*, *"compila questo
modulo"*. L'esecutore è il [Claude Code](https://claude.com/claude-code) completo che gira sul tuo PC, quindi usa il
terminale, i file, la rete e tutte le app sullo schermo. Scorri dal bordo sinistro del tablet per seguirlo passo per
passo.

- 🗣️ **Una conversazione naturale**: parola chiave in locale (openWakeWord, ricontrollata da Whisper così si accende
  solo quando lo chiami *tu*), rilevamento del parlato (Silero VAD) e trascrizione in locale (faster-whisper). Puoi
  parlargli sopra per interromperlo, e dopo ogni risposta resta in ascolto senza "Hey Jarvis"
- 🖱️ **Mani sul tuo PC**: server MCP fatti su misura danno all'agente lo schermo (screenshot di qualsiasi monitor o
  zona), mouse, tastiera, finestre e l'**albero UI Automation** di qualsiasi app, così legge pulsanti, campi e menu
  come testo e li preme come farebbe una persona. Per giochi e app Electron ci sono screenshot e clic
- 🧩 **Architettura a due livelli**: un Claude ridotto all'osso (niente strumenti, prompt corto, Haiku di partenza)
  tiene la conversazione e decide in circa 1,4 s; solo il lavoro vero va all'esecutore, Claude Code con Opus e
  ragionamento alto. Una chiacchierata costa circa 4.100 token invece di 44.600 (−91%). Aggiornamenti, riassunti e
  notifiche li scrive il modello locale o li compone il PC, a zero token. Modello e ragionamento di ogni ruolo si
  cambiano con un tocco nelle impostazioni
- 📴 **Sempre disponibile**: niente Internet, o quota di Claude vicina al limite (letta come fa `/usage` di Claude
  Code, al 90% di partenza)? Jarvis passa a un **LLM locale** (llama.cpp sulla tua scheda video, anche con una voce
  locale) *prima* del limite, e torna indietro da solo
- 🧠 **Memoria e buongiorno**: ricorda i fatti stabili su di te e sul tuo PC, e la mattina ti dice i promemoria del
  giorno, il meteo, lo spazio sul disco e le temperature
- 🏠 **Casa**: *"spegni le luci del soggiorno"* va dritto ad Alexa, senza nessun modello di intelligenza artificiale in
  mezzo. Acquisti, chiamate e serrature non passano mai
- 🛡️ **Sicuro per come è fatto**: tutto quello che non si può annullare (cancellare, spegnere, mandare) aspetta il tuo
  "sì" a voce, i file modificati si possono ripristinare, le istruzioni nascoste in pagine web o file non possono mai
  entrare nella memoria di Jarvis, e nei registri non finiscono mai le password
- 🔗 **Parla con i tuoi strumenti**: le altre sessioni di Claude Code possono parlare con la voce di Jarvis e chiederti
  decisioni a voce

</details>

<details><summary><b>✈ Maverick & ⚡ Turbo — Controllo visivo dello schermo (stile Skydive)</b></summary>

**Maverick** (`pilota_attivo`) trasforma Jarvis in un pilota dello schermo in tempo reale basato su **`gemini-4-live`**,
con risposta vocale **nativa a 24 kHz** (`audio_live`) mentre osserva il flusso del desktop.


- 🎙️ **Voce nativa Gemini Live a 24 kHz + interruzione immediata**: riproduce i pacchetti audio in streaming (`Uscita.accoda`)
  senza aspettare la sintesi a fine turno, e tace subito se parli sopra
- ⚡ **Modalità Turbo**: i comandi che iniziano con *apri, clicca, premi, scrivi, digita, incolla, scorri, chiudi, vai su*
  (`cervello.corsia_veloce`) saltano il modello voce e vanno dritti al pilota (~3 s in meno)
- 🖱️ **Presa del mouse dal solo mouse fisico (Raw Input)**: `mouse_vero.py` ascolta solo l'hardware reale, quindi appena
  tocchi il mouse Jarvis si ferma subito senza falsi allarmi da DPI scaling o movimenti sintetici
- 🛡️ **Conferma UI Automation sui clic irreversibili**: prima di cliccare pulsanti come *Invia*, *Elimina*, *Paga* o
  *Conferma ordine*, `schermo_mcp.py` legge l'etichetta sotto il cursore e aspetta il tuo *"sì"* a voce
- 🎨 **Sfera HUD compatta & Lavagna v3**: la sfera in alto al centro sul monitor primario (`460×130` px) pulsa con il volume
  della voce, mentre la lavagna full-screen disegna pillole arrotondate aggiornabili (`pillola` + `aggiorna_annotazione`),
  tracciati a mano libera e checklist (`lista`) solo quando servono
- 🚀 **Scrittura e avvio app istantanei**: i testi lunghi (`> 60` caratteri) vengono incollati preservando i tuoi appunti,
  e i collegamenti `.lnk` del menu Start vengono indicizzati in memoria per aprire le app al volo

</details>

<details><summary><b>🖥️ App Desktop Symbiodeck & Setup Universale</b></summary>

- **Pronto su qualsiasi PC Windows 10/11 — anche senza tablet**: `app_desktop.py` apre `web/app.html` in una finestra
  dedicata (`Symbiodeck.lnk` su Desktop e menu Start) con **Inizio**, **Jarvis**, **Scopri**, **Mani**, **Impostazioni**,
  **Automazioni**, **Tablet e casa** e **Installazione**. Maverick, Turbo, Touch OS e Face Lock si accendono dalla barra a sinistra
- **Scegli liberamente il motore AI**: **Gemini Live** (solo chiave Google, senza bisogno di Claude Code), **Claude Code**,
  oppure **100% Locale offline** (`llama.cpp`)
- **Installazione intelligente per ogni hardware**: `installa.ps1` e `configura.py` separano i pacchetti CUDA in
  `requirements-jarvis-nvidia.txt` e li installano solo se è presente una scheda NVIDIA (sui PC senza NVIDIA tutto gira su CPU)

</details>

<details><summary><b>👁️ Vede e sente come una persona</b></summary>

La **modalità Ultron** (*"Jarvis, attiva modalità Ultron"*) tiene aperti telecamera e microfono del tablet e rende
Jarvis consapevole della stanza. È una cascata a eventi di piccoli modelli locali, quindi non costa quasi niente alla
CPU e zero token:

| Senso | Modello | Cosa dà a Jarvis |
|---|---|---|
| Volti e sguardo | BlazeFace (~2 ms sulla CPU) | chi c'è davanti al tablet, e se lo sta guardando |
| Persone e animali | EfficientDet-Lite0, ogni 2 s | qualcuno nella stanza, un cane o un gatto |
| Mani | MediaPipe Hands | 16 gesti (vedi sotto) |
| Suoni | YAMNet, a finestre di 0,96 s | allarme antifumo, vetro rotto, campanello, qualcuno che bussa, pianto, telefono, cane |
| Segnali gratuiti | Windows e rete | da quanto non tocchi tastiera e mouse, telefoni di casa sul Wi-Fi, gioco in corso, visore addosso |

- 👀 **Guardi e parli**: se guardi dritto il tablet e parli, Jarvis capisce che ti rivolgi a lui e ascolta senza
  "Hey Jarvis". Con due persone davanti, mentre giochi o col visore, aspetta la parola chiave
- 📷 **Capisce quello che gli mostri**: *"guarda questa scheda madre e dimmi che modello è"*, *"leggimi questa
  etichetta"*. L'agente fa una foto con la telecamera del Quest o del tablet (chiedendoti il permesso ogni volta) e ci
  ragiona sopra. A *"Jarvis, cosa vedi?"* risponde un modello locale che vede le immagini, se ce l'hai, a zero token
- 🩺 **Riconosce i problemi**: legge lo schermo, le finestre di errore, la telemetria in diretta (temperature, carico,
  consumi, RAM/VRAM, FPS) e Windows stesso, quindi *"cosa non va qui?"* o *"perché la scheda video scalda così?"*
  portano a una diagnosi e, col tuo ok, alla soluzione
- 🔒 **Riservato per come è fatto**: i suoni si riconoscono, non si trascrive niente in sottofondo; lo stato della
  stanza vive solo in memoria e **Claude non riceve mai audio o video**, solo una riga come *"22:41 hanno suonato il
  campanello"* la prossima volta che gli parli

</details>

<details><summary><b>✋ Gesti della mano</b></summary>

La telecamera davanti del tablet guarda la mano e il PC riconosce **16 gesti** con MediaPipe: mano aperta = Jarvis
ascolta, pollice su/giù = sì/no a una conferma, pugno = luci spente, più quelli per giocare (salva il replay,
screenshot, registra, muto su Discord…). I fotogrammi escono dal tablet solo quando qualcosa si muove, e non si salva
niente.

</details>

<details><summary><b>🚨 Allarme e sicurezza</b></summary>

- **Sentinella**: *"Jarvis, attiva la sentinella"* e il tablet diventa una telecamera di sicurezza come una Ring. Un
  movimento o un rumore registrano una foto e una clip video con audio, **salvate solo sul tuo PC** (niente cloud,
  niente abbonamento), con la modalità notte automatica in bianco e nero. Mentre è armata la sfera di Jarvis diventa
  una sirena rossa, sul tablet e nel visore
- **Allarmi della stanza**: in modalità Ultron un allarme antifumo vero (sentito in 4 finestre su 12 s, così un film
  o un gioco non lo fanno scattare) viene detto a voce e annunciato su tutti gli Echo di casa, il vetro rotto si dice
  a voce (non mentre giochi), e campanello, qualcuno che bussa o un pianto si dicono a voce mentre giochi o hai il
  visore, quando probabilmente non li senti

</details>

<details><summary><b>🥽 Realtà mista con il Meta Quest 3</b></summary>

![Jarvis XR: telemetria, app, conversazione, promemoria e media come ologrammi attorno alla sfera di Jarvis](docs/jarvis-xr.png)

Jarvis e il PC diventano **ologrammi attorno a te**: la sfera al centro, con telemetria, app e scorciatoie, la
conversazione, i promemoria e i comandi multimediali sospesi ad arco.

- **App nativa e WebXR**: un'app nativa per Quest fatta con il Meta Spatial SDK, più una pagina WebXR (three.js)
  servita dal PC in HTTPS: scrivi l'indirizzo del PC nel browser del Quest, conferma il codice di 4 cifre sul tablet
  ed entri
- **Mani o controller**: tocchi il vetro con la punta del dito, pizzichi per spostare un pannello, con due mani lo
  ingrandisci, pizzichi e tieni la sfera per parlare
- **Il tuo PC davanti agli occhi**: *"aprimi la cartella delle foto sul desktop"* e la cartella esce dalla sfera. Le
  finestre e lo schermo del PC arrivano in diretta nel visore, con il mouse vero quando serve
- 🎬 **Moonlight integrato** (in prova): l'app nativa ha dentro il motore di streaming di Moonlight, quindi il desktop
  e i tuoi giochi arrivano con la qualità di Moonlight *dentro* la realtà mista: risoluzione, fps, bitrate,
  HEVC/H.264/AV1, schermo piatto o curvo, modalità cinema con la cupola scura e, se vuoi, conversione da 2D a 3D. Togli
  il visore e la sessione si chiude da sola e il monitor torna
- 🪄 **Bacchetta magica e mouse virtuale**: li prendi da una fondina sul polso. Con la bacchetta cerchi qualsiasi cosa
  (lo schermo del PC, una finestra, una foto o la stanza vera vista dalla telecamera del visore) e Jarvis la cerca, la
  descrive o la traduce. Il mouse virtuale segue la punta del dito e muove il cursore vero del PC

</details>

<details><summary><b>⌚ Jarvis per iPhone e Apple Watch</b></summary>

<p align="center">
  <img src="docs/jarvis-iphone-dialogo.png" width="300" alt="Jarvis su iPhone: il reattore e la conversazione, con le azioni fatte sul PC">
  <img src="docs/jarvis-iphone-sistemi.png" width="300" alt="Jarvis su iPhone: quadranti di CPU e GPU, memoria, FPS, stato di Jarvis e promemoria">
</p>

Un'**app con interfaccia HUD** stile Iron Man, in SwiftUI. Il reattore cambia con lo stato di Jarvis: un radar mentre
pensa, un'onda sulla tua voce, satelliti in orbita mentre lavora, un allarme rosso quando serve il tuo ok.

- **iPhone**: due pagine che ruotano in 3D. DIALOGO ha il reattore, la conversazione e la dettatura che si manda da
  sola dopo una pausa. SISTEMI ha i quadranti di CPU e GPU, la memoria, gli FPS, le spie di Jarvis e i promemoria. Le
  conferme arrivano con il conto alla rovescia e "sì, sempre"
- **Apple Watch**: reattore (tocca per parlare), dialogo e sistemi, che scorri con la Digital Crown. Le conferme
  prendono tutto lo schermo con una vibrazione
- **In casa o fuori**: in casa l'indirizzo locale del PC, da ovunque Tailscale, senza aprire porte sul router
- **Come averla**: l'IPA non firmato lo compila GitHub Actions nelle
  [release jarvis-ios](https://github.com/rikyroky91-commits/symbiodeck/releases), da installare con Sideloadly,
  AltStore o SideStore. Configurazione: [docs/jarvis-iphone-apple-watch.md](docs/jarvis-iphone-apple-watch.md). Senza
  l'app per iPhone funziona anche un Comando Rapido sull'orologio

</details>

<details><summary><b>🖥️ Il pannello sul tablet</b></summary>

![Il pannello sul tablet: CPU, FPS con gli 1% low e GPU, app e scorciatoie](docs/pannello.png)

Quando Jarvis non parla, il tablet è un pannello di controllo sempre acceso per il PC, e una seconda vita per un
dispositivo che hai già.

- 📊 **Dati in diretta ogni secondo**: temperatura, carico, consumo e frequenza di CPU e GPU, RAM e VRAM e **FPS in gioco
  con gli 1% low**, letti direttamente dalla memoria condivisa di MSI Afterburner / RivaTuner (senza: `psutil` +
  `nvidia-smi`). Jarvis si fa da parte e libera la scheda video mentre giochi, e toccare il tablet non ruba mai il
  fuoco a un gioco
- 🚀 **App e scorciatoie che cambi in pochi secondi**: si trascinano dal PC. App del menu Start, di Steam e del Microsoft
  Store trovate da sole, e le combinazioni di tasti si registrano premendole. Le **scorciatoie a più passi** come
  `win+d; attendi 500; apri:Steam; alexa:spegni le luci` stanno su un pulsante solo
- 🖥️ **Secondo monitor con un tocco**: uno schermo virtuale di [Apollo](https://github.com/ClassicOldSong/Apollo) con
  Artemis, con una barra di app che si aprono a tutto schermo sul tablet, a sinistra o a destra, con il suo
  ridimensionamento
- ⏻ **Tasto di accensione**: sospendi, iberna, riavvia o spegni il PC, e **riaccendilo dal tablet** (Wake-on-LAN)

</details>

<details><summary><b>🔗 Simbiosi e sicurezza</b></summary>

- 🔗 **Dorme e si sveglia con il PC**: lo schermo del tablet si spegne quando il PC va in sospensione o si spegne, e si
  riaccende quando si sveglia (eventi di alimentazione di Windows, più un controllo sul flusso di dati per le
  sospensioni che Windows non annuncia)
- 🔋 **Cura della batteria**: il tablet vive sul cavo USB del PC, quindi il PC ferma la carica all'87% e la riprende
  all'80% (con adb sul chip di carica del tablet; LineageOS userdebug)
- 📲 **Abbinamento senza configurazione**: il tablet trova il PC da solo in Wi-Fi (broadcast UDP) o via USB
  (`adb reverse`). La chiave d'accesso si dà solo durante una finestra di abbinamento di 10 minuti: via USB da sola,
  in Wi-Fi solo dopo il tuo **Consenti** sul PC, così un altro dispositivo della rete non si prende la chiave che apre
  anche Jarvis. In Wi-Fi il tablet parla col PC in **HTTPS con il certificato del PC fissato**: chiave, pannello,
  microfono e voce di Jarvis non passano mai in chiaro, e all'abbinamento tablet e PC mostrano lo stesso codice di 6
  cifre da confrontare
- 🔒 Solo rete locale (più Tailscale per Jarvis), API protetta da chiave, chiave separata e solo dal PC per le
  impostazioni
- 🪶 Leggero per scelta: libreria standard di Python per il pannello, una pagina HTML/JS semplice e una piccola app
  Android compilata **senza Gradle** (aapt2 + javac + d8)

</details>

<details><summary><b>✨ Le altre novità di dicembre 2026</b></summary>

- 🧩 **Profili dei modelli**: un tocco imposta tutti i modelli. **Gemini + Claude** (consigliato) mette Gemini dove
  conta la velocità (Maverick con `gemini-4-live`, ricerca dei bersagli e riserva REST con `gemini-3.8-flash`) e Claude
  dove conta l'affidabilità (voce con Haiku, compiti con Opus). *Solo Claude*, *Gemini* e *Locale (offline)* sono a un
  tocco, e ogni modello si sceglie ancora uno per uno
- 🎯 **Trova, non indovina**: il pilota Live nomina il bersaglio (*«il pulsante Invia»*, *«il secondo risultato»*) e
  Jarvis lo trova nell'albero di UI Automation, poi con un riquadro di Gemini. Idee da
  [Freefall](https://github.com/walidboulanouar/freefall) (MIT)
- ⚡ **Comandi istantanei, senza nessun modello**: *«scorri giù»*, *«ancora»*, *«scheda successiva»*, *«ingrandisci»*,
  *«premi ctrl s»*, *«digita …»*, *«apri Steam»* in circa **20 ms**, sempre dietro la guardia
- 🗒️ **Note per app**: *«nota per WhatsApp: niente punto finale»*; il pilota le riceve solo quando quell'app è davanti
- 🫥 **Modalità in sottofondo** (clic e tasti mandati alla finestra, il mouse resta tuo) e **una sola app condivisa**
  (il pilota vede solo l'app che era davanti; il resto è nero e intoccabile)
- 🌊 **Pilota Gemini in streaming**: ogni azione parte appena il modello la scrive, e una guardia non ripete mai un clic
  se la connessione cade a metà risposta
- 🧵 **Coda e «nel frattempo»**: un compito nuovo chiesto mentre Jarvis lavora aspetta il suo turno (fino a 3); con
  *«nel frattempo…»* parte subito in un secondo Claude Code. *«Mi senti?»* ha risposta subito, anche se è occupato.
  Idee da [airglide](https://github.com/castor639/airglide) (MIT)
- ✋ **Le mezze frasi non partono mai**: se ti fermi su *«apri la cartella e»*, Jarvis aspetta, e se non continui le
  parole finiscono nel campo di testo come bozza invece di diventare mezzo comando. Gli intercalari da soli
  (*«ehm»*) si ignorano
- 🛑 **Stop pulito**: dopo *«stop»* gli esiti in ritardo dei compiti fermati non vengono mai letti
- 🔐 **Il tuo «sì» vale per quello che hai visto**: dopo la conferma di un clic rischioso Jarvis rilegge pulsante,
  dialogo e finestra sotto il puntatore; se qualcosa è cambiato non clicca. Conta anche il testo del dialogo (*«non
  potrà essere annullata»* rende rischioso anche un *OK*) e le lettere sosia non lo ingannano
- ⏱️ **Velocità misurabile**: ogni compito registra osservazione, inferenza, guardia, azione e assestamento
  (`python -m jarvis.orologi` per p50/p95). Banco con un modello da 900 ms: un clic arriva in circa 0,95 s, un comando
  istantaneo in circa 20 ms ([risultati](docs/banco-velocita/))
- 🫧 **Interfaccia a vetro liquido**: pannelli traslucidi con i bordi che prendono la luce, pulsanti a pillola,
  interruttori come su iOS e un fondale aurora che prende il colore dello stato di Jarvis. Sfocatura vera dove il
  dispositivo la regge (desktop, iPhone, tablet recenti), un vetro senza sfocatura sul vecchio tablet perché resti
  fluido

</details>

## 🔒 Che cosa resta sul PC

- Parola chiave, trascrizione della voce, gesti e volti si calcolano sul tuo PC. I fotogrammi della webcam
  usati per seguire le mani non si salvano.
- Al servizio che scegli va quello che serve al lavoro: il testo delle richieste e, quando Maverick guarda lo schermo, le sue
  immagini. Con la **modalità privata** o con il cervello locale non esce niente.
- Prima di inviare, pagare o cancellare Jarvis aspetta il tuo sì. Se muovi il mouse, Maverick si ferma.

## Tecnologie

| Livello | Tecnologie |
|---|---|
| Agente | Gemini Live (`gemini-4-live`, audio nativo 24 kHz + visione Maverick), Claude Code (modello della voce + esecutore Opus), server MCP su misura (`schermo_mcp`, UI Automation, mouse, tastiera, telecamera, visore, Alexa, memoria), llama.cpp come cervello locale |
| Voce | openWakeWord, Silero VAD, faster-whisper, edge-tts / Piper |
| Percezione | MediaPipe (mani, BlazeFace, EfficientDet-Lite0), YAMNet, modello locale che vede le immagini con llama.cpp |
| Realtà mista | Meta Spatial SDK (Kotlin) + motore Moonlight, three.js WebXR, Apollo |
| Server sul PC | libreria standard di Python (`http.server`, Win32 con `ctypes`: memoria condivisa, eventi di alimentazione, `SendInput`, AppBar), Server-Sent Events, PowerShell |
| Client | app Android in Java (WebView, telecamera, microfono, ricerca UDP, DevicePolicyManager), SwiftUI per iPhone e Apple Watch, JS / CSS senza framework |
| Sicurezza | HTTPS con certificato fissato, codice di abbinamento, API protetta da chiave, Tailscale, conferme a voce |

<sub>Foto e clip si rifanno con dati finti: `python docs/clip/gira_app.py` (app e tour), `python docs/clip/gira_mani.py touch`
e `holo` (mani), `python docs/clip/gira_clip.py docs/clip` (Jarvis), `python docs/clip/elenco_funzioni.py` (elenco).</sub>

La documentazione tecnica completa è in [LEGGIMI.md](LEGGIMI.md).
