🇬🇧 [English](README.md) · 🇮🇹 **Italiano**

# 🧬 SymbioDeck: il tuo vecchio tablet diventa il pannello di controllo del PC da gioco, con Jarvis dentro

*Dai una seconda vita a un tablet Android dimenticato in un cassetto: un pannello di gioco in diretta, un secondo
monitor con un tocco e un assistente vocale che **fa davvero le cose sul tuo PC**. Si spegne e si riaccende insieme al
PC, e lo può anche accendere.*

![Windows](https://img.shields.io/badge/PC-Windows%2010%2F11-0078D6) ![Python](https://img.shields.io/badge/server-Python%20stdlib-3776AB) ![Android](https://img.shields.io/badge/tablet-Android%208%2B-3DDC84) ![Jarvis](https://img.shields.io/badge/Jarvis-Claude%20Code-D97757) ![Quest 3](https://img.shields.io/badge/VR-Quest%203%20%C2%B7%20Moonlight-1C1E20) ![iPhone](https://img.shields.io/badge/iPhone%20%26%20Watch-SwiftUI-000000) ![Local first](https://img.shields.io/badge/privacy-prima%20in%20locale-3ddc97)

![Il pannello sul tablet: CPU, FPS con gli 1% low e GPU, app e scorciatoie](docs/pannello.png)

## ✨ Perché è diverso

- 🗣️ **Un assistente vocale che fa le cose.** *"Hey Jarvis, liberami un po' di spazio e apri Steam"*: non si limita a
  rispondere, lavora sul tuo PC con [Claude Code](https://claude.com/claude-code). Usa l'abbonamento Claude che hai
  già, senza chiavi API e senza costi in più.
- 💸 **Leggero sui token.** Jarvis dà a ogni lavoro il modello giusto. Un modello veloce e leggero (Haiku di
  partenza) parla e decide; solo il lavoro vero sul PC va a Opus con tutti gli strumenti di Claude Code. Una
  chiacchierata costa circa 4.100 token invece di 44.600 (−91%). Aggiornamenti, riassunti, notifiche, sentinella e
  attenzione alla stanza costano **zero token**, perché girano sul PC o sul modello locale. Il modello per ogni ruolo
  lo scegli nelle impostazioni. Jarvis tiene d'occhio anche la **quota di Claude** (sessione di 5 ore e limite
  settimanale, letti come fa `/usage` di Claude Code, senza spendere token): il tablet la mostra e al 90% (lo scegli
  tu) Jarvis passa al modello locale *prima* del limite, così il resto dell'abbonamento resta libero per le tue
  sessioni di Claude Code
- ♻️ **Nessun hardware nuovo.** Il vecchio tablet nel cassetto diventa uno schermo sempre acceso accanto al PC. Si
  spegne quando il PC dorme, si sveglia con lui, e la batteria resta in salute perché si carica solo tra l'80% e l'87%.
- 🔒 **Prima di tutto in locale.** Parola chiave, riconoscimento vocale, gesti, telecamera di sicurezza e attenzione
  alla stanza girano sul tuo PC. Niente Internet o crediti di Claude finiti? Jarvis passa da solo a un **modello di
  intelligenza artificiale locale** e torna indietro appena può. La modalità privata tiene tutto sul PC.
- 🎮 **Fatto per chi gioca.** FPS veri in gioco con gli 1% low, temperature e consumi. Jarvis si fa da parte e libera
  la scheda video mentre giochi, e toccare il tablet non ruba mai il fuoco a un gioco a schermo intero.
- 🥽 **Lo stesso Jarvis ovunque.** Ologrammi nella stanza con il **Meta Quest 3**, con lo schermo del PC portato
  dentro da un **motore Moonlight integrato**, un'app stile Iron Man per **iPhone e Apple Watch** e il tablet sulla scrivania. Da fuori casa funziona
  con Tailscale.
- 🧭 **Lo installa chiunque.** Doppio clic su `installa.cmd` e una configurazione guidata controlla il *tuo* PC
  (qualsiasi scheda video, RAM, Python, lingua, porte) e installa ogni pezzo con un clic, modello locale compreso.
- 🛡️ **Sicuro per come è fatto.** Tutto quello che non si può annullare (cancellare, spegnere, mandare) aspetta il tuo
  "sì". I file modificati si possono ripristinare e nei registri non finiscono mai le password.

## 🎙️ Jarvis, la voce al centro

![Jarvis sul tablet: la sfera animata, la conversazione e le azioni fatte sul PC](docs/jarvis-tablet.png)

Di' ***"Hey Jarvis"*** vicino al tablet, anche a schermo spento, e chiedi quello che vuoi: *"quanto spazio c'è sul
disco C?"*, *"cancella i file temporanei"*, *"apri Spotify"*, *"spegni le luci del soggiorno"*. Claude Code lo fa sul PC
e Jarvis risponde a voce dal tablet. Scorri dal bordo sinistro per vedere cosa sta facendo, passo per passo.

- 🗣️ **Una conversazione vera**: parola chiave in locale (openWakeWord, ricontrollata da Whisper così si accende solo
  quando lo chiami *tu*), riconoscimento vocale in locale (faster-whisper). Puoi parlargli sopra per interromperlo, e
  dopo una domanda resta in ascolto senza "Hey Jarvis"
- 🧠 **Memoria e buongiorno**: ricorda i fatti stabili su di te e sul tuo PC, e la mattina ti dice i promemoria del
  giorno, il meteo, lo spazio sul disco e le temperature
- 📴 **Cervello d'emergenza**: senza Internet o al limite d'uso di Claude subentra un modello locale (llama.cpp sulla
  tua scheda video), anche con una voce locale
- 💸 **Il modello giusto per ogni lavoro**: la voce è un Claude Code ridotto all'osso (niente strumenti, niente plugin,
  un suo prompt corto) che risponde in circa 1,4 s. Quando c'è un lavoro vero lo passa all'esecutore, il Claude Code
  completo con Opus. Gli esiti brevi li dice subito, senza un altro giro della voce (circa 4.000 token risparmiati a
  lavoro). Le frasi di aggiornamento e i riassunti li scrive il modello locale se è acceso, altrimenti li compone il
  PC. Il modello della voce e quello dell'esecutore (Opus, Sonnet o Haiku) e quanto ragionano si cambiano con un tocco
  nelle impostazioni
- 🏠 **Luci e TV con Alexa**: *"spegni le luci del soggiorno"* va dritto ad Alexa, senza nessun modello di intelligenza
  artificiale in mezzo. Acquisti, chiamate e serrature non passano mai
- ✋ **Gesti della mano**: la telecamera davanti del tablet guarda la mano e il PC riconosce 16 gesti con MediaPipe.
  Mano aperta = Jarvis ascolta, pollice su/giù = sì/no, pugno = luci spente, più quelli per giocare (salva il replay,
  screenshot, registra, muto su Discord…). I fotogrammi escono dal tablet solo quando qualcosa si muove, e non si
  salva niente
- 🚨 **Sentinella**: *"Jarvis, attiva la sentinella"* e il tablet diventa una telecamera di sicurezza come una Ring.
  Un movimento o un rumore registrano una foto e una clip video con audio, **salvate solo sul tuo PC**: niente cloud,
  niente abbonamento. Ha una modalità notte automatica in bianco e nero, e mentre è armata la sfera di Jarvis diventa
  una sirena rossa
- 👁️ **Modalità Ultron**: *"Jarvis, attiva modalità Ultron"* e Jarvis resta attento alla stanza: chi c'è, gli animali,
  il campanello, l'allarme antifumo, quali telefoni sono in casa. A guardare è una cascata di piccoli modelli locali.
  **Claude non riceve mai audio o video**, solo una riga quando gli parli, quindi non costa quasi nessun token
- 🧩 **Parla con i tuoi strumenti**: le altre sessioni di Claude Code possono parlare con la voce di Jarvis e chiederti
  decisioni a voce

## 🥽 Jarvis XR per Meta Quest 3

![Jarvis XR: telemetria, app, conversazione, promemoria e media come ologrammi attorno alla sfera di Jarvis](docs/jarvis-xr.png)

Il pannello e Jarvis diventano **ologrammi attorno a te in realtà mista**: la sfera al centro, con telemetria, app e
scorciatoie, la conversazione, i promemoria e i comandi multimediali sospesi ad arco.

- **Niente da installare**: è una pagina WebXR servita dal tuo PC in HTTPS. Scrivi l'indirizzo IP del PC nel browser
  del Quest, conferma il codice di 4 cifre sul tablet ed entri
- **Mani o controller**: tocchi il vetro con la punta del dito, pizzichi per spostare un pannello, con due mani lo
  ingrandisci, pizzichi e tieni la sfera per parlare
- **Il tuo PC davanti agli occhi**: *"aprimi la cartella delle foto sul desktop"* e la cartella esce dalla sfera. Le
  finestre e lo schermo del PC arrivano in diretta nel visore, con il mouse vero quando serve
- 🎬 **Moonlight integrato** (app nativa per Quest, in prova): l'app nativa di Jarvis XR (Meta Spatial SDK) ha dentro
  il motore di streaming di Moonlight. Il desktop del PC e i tuoi giochi arrivano con la qualità di Moonlight *dentro*
  la realtà mista, in mezzo agli ologrammi: risoluzione, fps, bitrate, HEVC/H.264/AV1, schermo piatto o curvo,
  modalità cinema con la cupola scura e, se vuoi, conversione da 2D a 3D fatta dal visore. Sul PC usa Apollo: togli il
  visore e la sessione si chiude da sola e il monitor torna
- 🪄 **Bacchetta magica e mouse virtuale**: li prendi da una fondina sul polso. Con la bacchetta cerchi qualsiasi cosa
  (lo schermo del PC, una finestra, una foto o la stanza) e Jarvis la cerca, la descrive o la traduce. Il mouse
  virtuale segue la punta del dito e muove il cursore vero del PC nello streaming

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

## 🖥️ Il pannello

- 📊 **Dati in diretta ogni secondo**: temperatura, carico, consumo e frequenza di CPU e GPU, RAM e VRAM e **FPS in gioco
  con gli 1% low**, letti direttamente dalla memoria condivisa di MSI Afterburner / RivaTuner (senza: `psutil` +
  `nvidia-smi`)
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

### 🔗 Simbiosi e il resto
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
   llama-server). Jarvis ci passa senza Internet, al limite d'uso di Claude o in modalità privata. Zero token, niente
   esce dal PC.
5. Extra facoltativi: [Apollo](https://github.com/ClassicOldSong/Apollo) sul PC e Artemis sul tablet per il secondo
   monitor; installazione come app di sistema (root) per tutte le funzioni di alimentazione (vedi `LEGGIMI.md`).

> Per ora l'interfaccia è in italiano.

### Tecnologie
Python (`http.server`, Win32 con `ctypes`: memoria condivisa, eventi di alimentazione, `keybd_event`, AppBar) ·
Server-Sent Events · JS / CSS senza framework · app Android in Java (WebView, DevicePolicyManager, ricerca UDP,
telecamera, microfono) · Jarvis: Claude Code, openWakeWord, Silero VAD, faster-whisper, MediaPipe, YAMNet, llama.cpp ·
three.js WebXR · Meta Spatial SDK + Moonlight · SwiftUI · PowerShell · Apollo / Artemis

La documentazione tecnica completa è in [LEGGIMI.md](LEGGIMI.md).
