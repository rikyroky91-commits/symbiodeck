🇬🇧 [English](README.md) · 🇮🇹 **Italiano**

# 🧬 SymbioDeck: Jarvis, un assistente AI multimodale che vede, sente e comanda il PC con la voce

> 📖 **Nuovo qui o vuoi installarlo su un altro PC?** Leggi la **[Guida facile a prova di errore](docs/GUIDA-FACILE.md)** (3 minuti, funziona con Gemini Live, Claude oppure 100% locale offline).

*L'obiettivo: un assistente che percepisce la stanza come una persona, capisce cosa ha davanti, riconosce i problemi
ed esegue sul PC anche i lavori più difficili **soltanto con la voce**. Il PC Windows è il cervello, un vecchio tablet
Android diventa i suoi occhi e le sue orecchie, e il Meta Quest 3 lo porta nella realtà mista.*

![Windows](https://img.shields.io/badge/PC-Windows%2010%2F11-0078D6) ![Python](https://img.shields.io/badge/server-Python%20stdlib-3776AB) ![Maverick](https://img.shields.io/badge/Maverick-Gemini%20Live%2024%20kHz-35C8FF) ![App Desktop](https://img.shields.io/badge/app-Symbiodeck%20Desktop-FFB341) ![Jarvis](https://img.shields.io/badge/agente-Claude%20Code%20%2B%20MCP-D97757) ![Voce](https://img.shields.io/badge/voce-openWakeWord%20%C2%B7%20Whisper-6E56CF) ![Percezione](https://img.shields.io/badge/percezione-MediaPipe%20%C2%B7%20YAMNet-0097A7) ![Quest 3](https://img.shields.io/badge/realt%C3%A0%20mista-Quest%203%20%C2%B7%20Moonlight-1C1E20) ![Android](https://img.shields.io/badge/tablet-Android%208%2B-3DDC84) ![iPhone](https://img.shields.io/badge/iPhone%20%26%20Watch-SwiftUI-000000) ![Local first](https://img.shields.io/badge/privacy-prima%20in%20locale-3ddc97)

## 🎬 Clip

**Gli parli, ti risponde a voce e lavora sul PC.** Se gli chiedi qualcosa mentre è occupato e dici *«nel
frattempo…»*, il secondo compito parte accanto in un altro agente.

![Demo di Jarvis: capisce la richiesta, guida Spotify, risponde, poi fa un secondo compito in parallelo](docs/clip/jarvis-demo.gif)

**Maverick guida lo schermo in tempo reale** con Gemini Live: nomina il pulsante che vuole e Jarvis lo trova (prima
UI Automation, poi la vista), invece di cliccare pixel a occhio.

![SymbioDeck Maverick & Turbo Demo](docs/symbiodeck-maverick-demo.gif)

| Vetro liquido, su ogni schermo | Il pannello sul tablet | Una scelta per tutti i modelli |
|---|---|---|
| ![Jarvis con l'effetto vetro](docs/clip/jarvis-vetro.png) | ![Il pannello sul tablet](docs/clip/pannello-vetro.png) | ![Configurazione con il profilo Gemini + Claude](docs/clip/configura-vetro.png) |

> Niente PC a portata di mano? Apri `web/index.html?demo=1` (dal pannello o da un qualsiasi server statico): Jarvis
> recita la demo qui sopra con l'interfaccia vera, senza collegarsi a niente. `python docs/clip/gira_clip.py
> docs/clip` rigira queste clip con Edge senza finestra.

## ✨ Novità di dicembre 2026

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

## 🎙️ Un agente vocale, non un chatbot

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

## ✈ Maverick & ⚡ Turbo — Controllo visivo dello schermo (stile Skydive)

**Maverick** (`pilota_attivo`) trasforma Jarvis in un pilota dello schermo in tempo reale basato su **`gemini-4-live`**,
con risposta vocale **nativa a 24 kHz** (`audio_live`) mentre osserva il flusso del desktop.

| Sovrimpressione Maverick & Lavagna v3 | Blocco sicurezza prima dei clic irreversibili | App Desktop Symbiodeck |
|---|---|---|
| ![Sovrimpressione Maverick](docs/symbiodeck-maverick-overlay.png) | ![Blocco sicurezza clic](docs/symbiodeck-gmail-guard.png) | ![App Desktop Symbiodeck](docs/symbiodeck-desktop-app.png) |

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

## 🖥️ App Desktop Symbiodeck & Setup Universale

- **Pronto su qualsiasi PC Windows 10/11 — anche senza tablet**: `app_desktop.py` apre `web/app.html` in una finestra
  dedicata (`Symbiodeck.lnk` su Desktop e menu Start) con **Jarvis**, **Pannello e casa**, **Configurazione** e i tasti
  rapidi **✈ MAVERICK** / **⚡ TURBO**
- **Scegli liberamente il motore AI**: **Gemini Live** (solo chiave Google, senza bisogno di Claude Code), **Claude Code**,
  oppure **100% Locale offline** (`llama.cpp`)
- **Installazione intelligente per ogni hardware**: `installa.ps1` e `configura.py` separano i pacchetti CUDA in
  `requirements-jarvis-nvidia.txt` e li installano solo se è presente una scheda NVIDIA (sui PC senza NVIDIA tutto gira su CPU)

## 👁️ Vede e sente come una persona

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

## ✋ Gesti della mano

La telecamera davanti del tablet guarda la mano e il PC riconosce **16 gesti** con MediaPipe: mano aperta = Jarvis
ascolta, pollice su/giù = sì/no a una conferma, pugno = luci spente, più quelli per giocare (salva il replay,
screenshot, registra, muto su Discord…). I fotogrammi escono dal tablet solo quando qualcosa si muove, e non si salva
niente.

## 🚨 Allarme e sicurezza

- **Sentinella**: *"Jarvis, attiva la sentinella"* e il tablet diventa una telecamera di sicurezza come una Ring. Un
  movimento o un rumore registrano una foto e una clip video con audio, **salvate solo sul tuo PC** (niente cloud,
  niente abbonamento), con la modalità notte automatica in bianco e nero. Mentre è armata la sfera di Jarvis diventa
  una sirena rossa, sul tablet e nel visore
- **Allarmi della stanza**: in modalità Ultron un allarme antifumo vero (sentito in 4 finestre su 12 s, così un film
  o un gioco non lo fanno scattare) viene detto a voce e annunciato su tutti gli Echo di casa, il vetro rotto si dice
  a voce (non mentre giochi), e campanello, qualcuno che bussa o un pianto si dicono a voce mentre giochi o hai il
  visore, quando probabilmente non li senti

## 🥽 Realtà mista con il Meta Quest 3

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

## ⌚ Jarvis per iPhone e Apple Watch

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

## 🖥️ Il pannello sul tablet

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

<details><summary>Impostazioni sul PC: app, scorciatoie, barra del secondo monitor, Alexa, sentinella, Jarvis</summary>

![Impostazioni sul PC](docs/impostazioni.png)
</details>

### 🔗 Simbiosi e sicurezza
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

### Provalo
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

> L'interfaccia web supporta 6 lingue (inglese, italiano, tedesco, spagnolo, francese, russo, cinese). La voce e i comandi di Jarvis sono ottimizzati in italiano.

### Tecnologie

| Livello | Tecnologie |
|---|---|
| Agente | Gemini Live (`gemini-4-live`, audio nativo 24 kHz + visione Maverick), Claude Code (modello della voce + esecutore Opus), server MCP su misura (`schermo_mcp`, UI Automation, mouse, tastiera, telecamera, visore, Alexa, memoria), llama.cpp come cervello locale |
| Voce | openWakeWord, Silero VAD, faster-whisper, edge-tts / Piper |
| Percezione | MediaPipe (mani, BlazeFace, EfficientDet-Lite0), YAMNet, modello locale che vede le immagini con llama.cpp |
| Realtà mista | Meta Spatial SDK (Kotlin) + motore Moonlight, three.js WebXR, Apollo |
| Server sul PC | libreria standard di Python (`http.server`, Win32 con `ctypes`: memoria condivisa, eventi di alimentazione, `SendInput`, AppBar), Server-Sent Events, PowerShell |
| Client | app Android in Java (WebView, telecamera, microfono, ricerca UDP, DevicePolicyManager), SwiftUI per iPhone e Apple Watch, JS / CSS senza framework |
| Sicurezza | HTTPS con certificato fissato, codice di abbinamento, API protetta da chiave, Tailscale, conferme a voce |

La documentazione tecnica completa è in [LEGGIMI.md](LEGGIMI.md).
