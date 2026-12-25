🇬🇧 **English** · 🇮🇹 [Italiano](README.it.md)

# 🧬 SymbioDeck

**The Windows PC that listens, sees its own screen and can be driven with your hands.** Say what you want and Jarvis does it,
by voice. Maverick uses the mouse and keyboard for you. With a webcam, Touch OS and Holo Desk put Windows in front of your
hands. The PC is enough: tablet, iPhone, Apple Watch and Quest 3 are extras.

![Windows](https://img.shields.io/badge/PC-Windows%2010%2F11-0078D6) ![Python](https://img.shields.io/badge/server-Python%20stdlib-3776AB) ![Maverick](https://img.shields.io/badge/Maverick-Gemini%20Live%2024%20kHz-35C8FF) ![Desktop App](https://img.shields.io/badge/app-Symbiodeck%20Desktop-FFB341) ![Jarvis](https://img.shields.io/badge/agent-Claude%20Code%20%2B%20MCP-D97757) ![Speech](https://img.shields.io/badge/speech-openWakeWord%20%C2%B7%20Whisper-6E56CF) ![Vision](https://img.shields.io/badge/perception-MediaPipe%20%C2%B7%20YAMNet-0097A7) ![Quest 3](https://img.shields.io/badge/mixed%20reality-Quest%203%20%C2%B7%20Moonlight-1C1E20) ![Android](https://img.shields.io/badge/tablet-Android%208%2B-3DDC84) ![iPhone](https://img.shields.io/badge/iPhone%20%26%20Watch-SwiftUI-000000) ![Local first](https://img.shields.io/badge/privacy-local%20first-3ddc97)

**[Watch](#-see-what-it-does)** · **[Start](#-start-in-three-steps)** · **[The app](#-the-symbiodeck-app)** · **[Every feature](#-every-feature)** · **[Hands](#-hands-up-close)** · **[How it works](#-how-it-works)** · **[Easy guide (Italian)](docs/GUIDA-FACILE.md)**

## 🎬 See what it does

| 🎙️ Talk to it, it works on your PC | ✈ Maverick uses the screen for you |
|---|---|
| ![Jarvis demo](docs/clip/jarvis-demo.gif) | ![Maverick demo](docs/symbiodeck-maverick-demo.gif) |
| **✋ Touch OS: all of Windows with your hands** | **🖐️ Holo Desk: a desk made for hands** |
| ![Touch OS demo](docs/clip/touch-os.gif) | ![Holo Desk demo](docs/clip/holo-desk.gif) |

<sub>Data, folders and windows in the clips are made up. In the hand clips the movement is simulated: a drawn hand passes in
front of the real recognition engine, which tracks it and drives the scene as it would with yours. It is not live footage.</sub>

## 🚀 Start in three steps

1. Download this repo and double-click **`installa.cmd`**. No admin rights needed.
2. The setup wizard opens: green is ready, red is missing (there is a button to install it), grey is optional.
3. Open **Symbiodeck** from the Desktop and take the two-minute tour. Then say *"Hey Jarvis"*.

You need one AI, your choice: a **Gemini** key (the fastest), **Claude Code**, or a **local** model that runs on your PC
without Internet.

<details><summary><b>The steps in detail, with tablet, local brain and second monitor</b></summary>


1. **PC (Windows 10/11)**: download this repo and double-click **`installa.cmd`**. No admin rights needed. If Python is
   missing it offers to install it (winget), then sets the server to start at login and opens the **setup wizard**.
   Optional: [MSI Afterburner](https://www.msi.com/Landing/afterburner) for FPS and CPU temperature.
2. **🧭 Setup wizard** (*Pannello PC - Configurazione* on the Desktop): it first shows what it found on *your* PC
   (graphics card of any brand, RAM, Python, Windows language, network, busy ports) and adapts every step to it.
   Green, red and grey lights show what's ready, missing or optional; every missing piece is one click away,
   installed in the background with a progress bar. No tablet? Jarvis uses the PC's microphone and speakers. No Claude
   subscription? Jarvis can run on the local brain only. Don't need Alexa, gestures, VR or iPhone? *Non mi serve*.
3. **Tablet (Android 8+)**: install `PannelloPC.apk` from the
   [latest release](https://github.com/rikyroky91-commits/symbiodeck/releases/latest) and open it. It finds the PC by
   itself while pairing is open (wizard → **📲 Apri l'abbinamento**): over USB it connects straight away, over Wi-Fi
   the wizard asks you to **Allow** it.
4. **🧠 Local brain for Jarvis** (optional, in the wizard): the panel downloads llama.cpp (CUDA for NVIDIA, Vulkan
   for AMD/Intel, CPU otherwise) and the model that best fits your graphics card or RAM (from Qwen3 4B up to Qwen 3.8
   27B, the one we run on a 12 GB RTX 3080 Ti), or uses a server you already have (Ollama, llama-server). Jarvis
   switches to it without Internet, when Claude's usage limit is near or in private mode. Zero tokens, nothing
   leaves the PC.
5. Optional extras: [Apollo](https://github.com/ClassicOldSong/Apollo) on the PC and Artemis on the tablet for the
   second monitor; root/system-app install for the full power-management features (see `LEGGIMI.md`).

</details>

## 🧭 The Symbiodeck app

Everything starts here, even on day one. A **guided tour** shows where things are, every feature has its steps and phrases to
try, and a tip that fits the page you are on is always at the bottom.

![The guided tour of the app](docs/app/tour-en.gif)

| Home: ask, first steps, idea of the day | Discover: every feature explained |
|---|---|
| ![Home page](docs/app/inizio-en.png) | ![Discover page](docs/app/scopri-en.png) |
| **Hands: gestures and calibration** | **Settings in plain words** |
| ![Hands page](docs/app/mani-en.png) | ![Settings page](docs/app/impostazioni-en.png) |

- Settings first show the ones everybody needs. The rest appear with "Show advanced ones too", or by searching.
- The app speaks **seven languages**: Italian, English, German, Spanish, French, Russian and Chinese. Feature details are in
  Italian and English; instant voice commands are spoken in Italian.

## 📚 Every feature

The same ones you find in the app under **Discover**, where each has its steps and what it needs. Phrases are in Italian, the
language Jarvis is tuned for.

<!-- funzioni: scritte da docs/clip/elenco_funzioni.py, non a mano -->

### Talk to Jarvis

![Jarvis hears the request, drives Spotify, answers and runs a second job alongside](docs/clip/jarvis-demo.gif)

| Feature | What it does | Try it |
|---|---|---|
| **Talk to Jarvis** | Say “Hey Jarvis” and ask: it answers out loud and, when needed, works on the PC for you. | «Hey Jarvis, che tempo fa domani?» |
| **Real work on your PC** | Hand over a whole task: files, programs, research, setup. A powerful agent does it and tells you how it went. | «Liberami un po' di spazio sul disco» |
| **Two jobs at once** | While it works you can ask for more: it queues up, or starts right away if you say “nel frattempo” (meanwhile). | «Nel frattempo cerca un volo per Parigi» |
| **Dictation** | Types what you say into the front window, without any online model. | «Inizia dettatura» |
| **Reminders, timers and good morning** | Reminds you on time and in the morning sums things up: agenda, weather, PC health. | «Ricordami alle 18 di chiamare Marco» |
| **It remembers you** | Learns stable facts about you and its own mistakes, and uses them later. You decide what it keeps. | «Ricorda che lavoro da casa il venerdì» |
| **Notes per app** | Teach it a rule that only applies in one program: it remembers it when that program is in front. | «Nota per WhatsApp: niente punto finale» |
| **Tables and charts instead of words** | When the answer is a comparison or a list, Jarvis draws it on the tablet or in the headset. | «Confrontami queste tre schede video in una tabella» |

### Maverick: hands-free screen

![Maverick at work on the screen](docs/symbiodeck-maverick-demo.gif)

![Before Send it waits for your yes](docs/symbiodeck-gmail-guard.png)

| Feature | What it does | Try it |
|---|---|---|
| **Maverick** | The pilot: it sees the screen and uses mouse and keyboard for you. It finds buttons by name and checks that the click worked. | «Apri le impostazioni Bluetooth» |
| **Turbo** | Maverick's fast lane: “open”, “click”, “write” go straight to the screen, about three seconds sooner. | «Attiva il turbo» |
| **Instant commands** | Everyday commands in a few hundredths of a second, offline and free. | «Scorri giù» |
| **Show me where** | Draws arrows, circles and numbered steps on screen: you learn to do it, it touches nothing. | «Fammi vedere dove cambio lo sfondo» |
| **Windows by name** | Move, snap, minimize or close a window by saying its name, and undo if you change your mind. | «Affianca Firefox a sinistra» |
| **Before Send, Delete, Pay** | Anything that can't be undone waits for your yes. If the window changes meanwhile, it won't click. | «Sì, procedi» |
| **Works in the background** | Maverick uses a window without taking your mouse, or only sees the app you choose. | In Settings, “Maverick and the screen”, show the advanced ones. |
| **Deep research** | An agent reads several pages, checks every quote and prepares a summary with sources. | «Fai una ricerca approfondita sulle pompe di calore» |
| **Sites and direct searches** | “Apri YouTube” or “cerca cuffie su Amazon”: the right page opens at once, without using the mouse. | «Apri YouTube» |
| **Undo file changes** | If Jarvis changed a file and you don't like it, everything goes back as it was. | «Annulla l'ultima modifica» |

### Control with your hands

![Touch OS: double click, grab and snap a window, zoom and menu](docs/clip/touch-os.gif)

![Holo Desk: panels and apps in your hands](docs/clip/holo-desk.gif)

| Feature | What it does | Try it |
|---|---|---|
| **Touch OS** | All of Windows becomes a touch screen: move your hand in front of the webcam and pinch to click. | Turn on Touch OS and sit where the webcam sees your hand well. |
| **Holo Desk** | A full-screen holographic desk: panels, folders and apps you move and resize with two hands. | On the Hands page press “Open Holo Desk”: it fills the screen. |
| **The V menu** | Index and middle finger up and still: a menu appears around your hand with eight actions, keyboard and Jarvis included. | Raise index and middle finger and hold still. |
| **Calibrate your hand** | Twenty seconds to fit pointer and pinch to your hand and to the webcam distance. | On the Hands page press “Calibrate your hand”. |
| **Gestures in front of the tablet** | Sixteen gestures: open hand to talk, thumb up or down for yes and no, fist for the lights. | «Attiva i gesti» |

### Home and security

![Every feature explains itself in the app](docs/app/sentinella-en.png)

| Feature | What it does | Try it |
|---|---|---|
| **Lights, TV and Alexa** | Control your home by voice or tablet: it goes straight to Alexa, with no AI in between. | «Spegni le luci del salone» |
| **Sentinel** | The tablet becomes a security camera: photos and videos of movement, saved only on your PC. | «Attiva la sentinella» |
| **Ultron mode** | Jarvis notices the room: who is there, a doorbell, broken glass. All recognized on the PC. | «Attiva modalità Ultron» |
| **Looks and understands** | Show it an object or a label: it takes a photo, after asking you, and explains it. | «Guarda questa scheda e dimmi che modello è» |
| **Face Lock** | Locks mouse and keyboard when you walk away and unlocks with your face. There is always a backup PIN. | Open Face Lock and set a PIN first. |
| **Automations** | When one thing happens the PC does others: a game starts and the lights go down. | Open Automations and press “Add automation”. |

### Tablet, phone and headset

![Your PC in mixed reality on Quest 3](docs/jarvis-xr.png)

| Feature | What it does | Try it |
|---|---|---|
| **The tablet as a panel** | An old Android tablet becomes an always-on panel: PC stats, apps and shortcuts to tap. | Install PannelloPC.apk on the tablet. |
| **Tablet as a second monitor** | An extra Windows screen on the tablet, with a bar of ready apps. | Install Apollo on the PC and Artemis on the tablet. |
| **iPhone and Apple Watch** | Talk to Jarvis from your phone or wrist, at home or away, and confirm actions. | Install the app from the releases page. |
| **Quest 3 mixed reality** | Jarvis and your PC become holograms in the room: windows, games and a wand to circle things. | «Aprimi la cartella delle foto» |

### Your PC at a glance

![The deck on the tablet](docs/pannello.png)

| Feature | What it does | Try it |
|---|---|---|
| **Temperatures, FPS and memory** | CPU, graphics card, memory and frames live. It warns you when they run too hot. | «Rapporto sui sistemi» |
| **Apps and shortcuts** | One tap opens an app, presses a key combo or runs a chain of actions, lights included. | «Avvia modalità cinema» |
| **While you play** | Jarvis steps aside: frees the graphics card, never steals focus and tells you how the session went. | «Com'è andata la sessione?» |
| **Power from afar** | Sleep, restart, shut down and wake the PC from the tablet. | «Metti il PC in sospensione» |
| **Weather** | The weather in your city, no keys or accounts. | «Che tempo fa?» |
| **Time spent on the PC** | It tells you how long you played, worked or watched videos today. The data stays on the PC. | «Quanto ho giocato oggi?» |
| **App volume and audio output** | Turn down just Discord, or switch from speakers to headphones, by voice or from the tablet. | «Volume di Discord al 30» |
| **Game history** | Frame rate and temperatures of every game, and a before/after comparison when you change the PC. | Play for at least three minutes: the game is saved by itself. |

### Intelligence and privacy

![One choice for every model](docs/clip/configura-vetro.png)

| Feature | What it does | Try it |
|---|---|---|
| **Choose the brain** | Gemini for speed, Claude for hard work, or everything on your PC. One tap sets it all. | Open Settings, “Brain and usage”. |
| **Local brain** | A model that runs on your graphics card: it steps in when there is no Internet or the quota runs out. | In Setup download the model that suits your PC. |
| **Private mode** | Everything stays on the PC: voice, brain and memory. Nothing leaves, not a single word. | «Modalità privata» |
| **Quiet hours** | No spontaneous alerts at night; reminders you set still ring. | In Tools open “Quiet hours”. |
| **A voice for Claude Code** | Your Claude Code sessions speak with Jarvis' voice and ask you for decisions. | In Tablet and home, Jarvis section, copy the link command. |
| **Learns from you** | It notes the mistakes you point out and does better next time. | «Ricordati che quando detto un messaggio faccio pause lunghe» |
| **Backup** | All settings in one encrypted file, to restore on another PC or after a reinstall. | Open Setup, “Backup”, and choose a password. |
| **In seven languages** | App, tablet and pages in Italian, English, Spanish, French, German, Russian and Chinese. | Pick the language at the bottom left. |

<!-- fine funzioni -->

## ✋ Hands, up close

An ordinary webcam, no gloves and no headset. The **glass hand** in the clips is the one you really see on screen: it sits on
the point it touches, the fingertips light up as the pinch closes, and the button glows **before** you press it. The idea
comes from Meta Quest and Apple Vision Pro.

| Gesture | What it does |
|---|---|
| Move your hand | Moves the pointer. Slow down and it gets more precise |
| Pinch and release | Click. Twice in a row: double click |
| Pinch and raise your hand | Scrolls down, like a finger on a phone. Lower it to go back up. In File Explorer too |
| Pinch, hold and move | Drag files and panels. In a list start sideways, or hold still for a moment before moving |
| Still fist on a window | Grab it and move it. At the side edge it snaps to half the screen, at the top it fills it |
| Two hands pinching | Move them apart to zoom in, together to zoom out |
| Victory sign, held still | Opens the menu around your hand |
| Esc twice | Turns everything off, always |

**The first time, run "Calibrate your hand"** (twenty seconds): it adapts pointer and pinch to you. If the drawn hand gets in
your way, turn off "Show the hand" and only the pointer stays.

## 🧠 How it works

```mermaid
flowchart LR
  subgraph S["Senses"]
    T["Android tablet<br/>camera · microphone · speaker"]
    Q["Meta Quest 3<br/>hands · passthrough camera"]
    I["iPhone · Apple Watch"]
  end
  subgraph B["Brain: the Windows PC"]
    P["Local perception<br/>openWakeWord · Silero VAD · faster-whisper<br/>MediaPipe · YAMNet"]
    R["Local rules<br/>no model, zero tokens"]
    V["Voice model<br/>fast Claude, about 1.4 s"]
    M["Maverick + Turbo<br/>Gemini Live 24 kHz · DXGI"]
    E["Executor agent<br/>Claude Code + Opus<br/>MCP: screen · mouse · keyboard · camera"]
    L["Local LLM<br/>llama.cpp on the GPU"]
    D["Symbiodeck Desktop App<br/>Windows 10/11 (Edge/Chrome)"]
  end
  T --> P
  Q --> P
  I --> V
  D --> V
  P --> R
  P --> V
  P -. "⚡ Turbo: open/click/type" .-> M
  V --> M
  V --> E
  V -. "offline or near the quota" .-> L
  M --> W["Windows · apps · files · smart home"]
  E --> W
```

Every layer wakes up only when the cheaper one below it has seen or heard something. Wake word, speech recognition,
gestures and room awareness run on the PC; Claude only gets text, and only when you talk to it.

## 🔎 Going deeper

Open what you care about.

<details><summary><b>🎙️ A voice agent, not a chatbot</b></summary>

Say ***"Hey Jarvis"*** near the tablet, even with its screen off, and ask for real work: *"free up some space and open
Steam"*, *"install the latest GPU driver"*, *"find out why the PC is slow"*, *"fill in this form"*. The executor is the
full [Claude Code](https://claude.com/claude-code) running on your PC, so it can use the shell, the file system, the web
and every app on screen. Swipe from the left edge of the tablet to follow it step by step.

- 🗣️ **A natural conversation**: local wake word (openWakeWord, double-checked by Whisper so it only wakes when *you*
  call it), voice activity detection (Silero VAD) and local transcription (faster-whisper). You can talk over it to
  interrupt it, and after each answer it keeps listening without "Hey Jarvis"
- 🖱️ **Hands on your PC**: custom MCP servers give the agent the screen (screenshots of any monitor or region), mouse,
  keyboard, windows and the **UI Automation tree** of any app, so it reads buttons, fields and menus as text and
  presses them like a person would. Games and Electron apps fall back to screenshots and clicks
- 🧩 **Two-tier architecture**: a lean Claude (no tools, short prompt, Haiku by default) holds the conversation and
  decides in about 1.4 s; only real work goes to the executor, Claude Code with Opus and high reasoning. A chat costs
  about 4,100 tokens instead of 44,600 (−91%). Progress lines, summaries and notifications are written by the local
  model or put together on the PC, at zero tokens. Model and reasoning effort for each role are one tap in the settings
- 📴 **Always available**: no Internet, or the Claude quota close to its limit (read like Claude Code's `/usage`, at
  90% by default)? Jarvis moves to a **local LLM** (llama.cpp on your GPU, with a local voice too) *before* hitting
  the limit, and comes back by itself
- 🧠 **Memory and morning briefing**: it remembers stable facts about you and your PC, and starts your day with
  today's reminders, the weather, disk space and temperatures
- 🏠 **Smart home**: *"turn off the living room lights"* goes straight to Alexa, with no AI model in between.
  Purchases, calls and locks never go through
- 🛡️ **Safe by design**: anything irreversible (deleting, shutting down, sending) waits for your spoken "yes", changed
  files can be undone, hidden instructions in web pages or files can never become part of Jarvis's memory, and logs
  never contain passwords
- 🔗 **Talks to your other tools**: other Claude Code sessions can speak through Jarvis and ask you decisions out loud

</details>

<details><summary><b>✈ Maverick & ⚡ Turbo — Visual screen control (Skydive-style)</b></summary>

**Maverick** (`pilota_attivo`) turns Jarvis into a real-time screen pilot powered by **`gemini-4-live`**, speaking back
with its **native 24 kHz voice** (`audio_live`) while watching the desktop stream.


- 🎙️ **Native 24 kHz Gemini Live voice + barge-in**: streams audio straight to speakers (`Uscita.accoda`) instead of
  waiting for turn-end synthesis, and stops immediately if you interrupt
- ⚡ **Turbo mode**: commands starting with *open, click, type, paste, scroll, close, go to* (`cervello.corsia_veloce`)
  bypass the intermediate voice model and go straight to the screen pilot (~3 s faster)
- 🖱️ **Physical mouse takeover (Raw Input)**: `mouse_vero.py` monitors real hardware mouse movement and clicks, so
  touching your mouse stops Maverick immediately without false positives from DPI scaling or synthetic moves
- 🛡️ **UI Automation safety gate on clicks**: before left-clicking buttons like *Send*, *Delete*, *Pay* or *Confirm order*,
  `schermo_mcp.py` inspects the target via UI Automation and waits for your spoken *"yes"*
- 🎨 **Compact HUD & Whiteboard v3**: the floating orb (`460×130` px on the primary monitor) pulses with your voice,
  while the full-screen whiteboard renders rounded pills (`pillola` + live `aggiorna_annotazione`), freehand sketches
  (`tracciato`) and step checklists (`lista`) on demand
- 🚀 **Instant typing & app launch**: long single-line text (`> 60` chars) is pasted cleanly while preserving your
  clipboard, and Start Menu `.lnk` shortcuts are indexed in memory for direct launch

</details>

<details><summary><b>🖥️ Symbiodeck Desktop App & Universal Setup</b></summary>

- **Works out of the box on Windows 10/11 — even without a tablet**: `app_desktop.py` opens `web/app.html` in a clean
  standalone window (`Symbiodeck.lnk` on Desktop and Start Menu) with **Home**, **Jarvis**, **Discover**, **Hands**,
  **Settings**, **Automations**, **Tablet and home** and **Setup**. Maverick, Turbo, Touch OS and Face Lock switch on from the sidebar
- **Pick any AI brain**: run on **Gemini Live** (Google API key only, no Claude Code needed), **Claude Code**, or
  **100% local offline** (`llama.cpp`)
- **Hardware-adaptive installer**: `installa.ps1` and `configura.py` split CUDA packages into `requirements-jarvis-nvidia.txt`
  and install them only if an NVIDIA GPU is detected (non-NVIDIA PCs run smoothly on CPU)

</details>

<details><summary><b>👁️ Sees and hears like a person</b></summary>

**Ultron mode** (*"Jarvis, activate Ultron mode"*) keeps the tablet's camera and microphone open and makes Jarvis
aware of the room. It is built as an event-driven cascade of small local models, so it costs almost no CPU and no
tokens:

| Sense | Model | What it gives Jarvis |
|---|---|---|
| Faces and gaze | BlazeFace (~2 ms on the CPU) | who is in front of the tablet, and whether they are looking at it |
| People and pets | EfficientDet-Lite0, every 2 s | someone in the room, a dog or a cat |
| Hands | MediaPipe Hands | 16 gestures (see below) |
| Sounds | YAMNet, in 0.96 s windows | smoke alarm, breaking glass, doorbell, knocking, crying, phone ringing, barking |
| Free signals | Windows and network | keyboard and mouse idle time, phones at home on the Wi-Fi, game running, headset on |

- 👀 **Look and talk**: when you look straight at the tablet and speak, Jarvis knows you are talking to it and listens
  without "Hey Jarvis". When two people are in front of it, or you are gaming or in VR, it waits for the wake word
- 📷 **Understands what you show it**: *"look at this motherboard and tell me the model"*, *"read me this label"*.
  The agent takes a photo through the Quest's or the tablet's camera (asking your permission every time) and
  reasons on it. *"Jarvis, what do you see?"* is answered by a local vision-language model when you have one, at zero
  tokens
- 🩺 **Spots problems**: it reads the screen, error dialogs, live telemetry (temperatures, load, power, RAM/VRAM, FPS)
  and Windows itself, so *"what's wrong with this?"* or *"why is the GPU so hot?"* leads to a diagnosis and, with
  your OK, to the fix
- 🔒 **Private by design**: sounds are recognised, never transcribed in the background; the room state lives only in
  memory, and **Claude never receives audio or video**, only a one-line note such as *"22:41, the doorbell rang"*
  when you next talk to it

</details>

<details><summary><b>✋ Hand gestures</b></summary>

The tablet's front camera watches your hand and the PC recognises **16 gestures** with MediaPipe: open palm = Jarvis
listens, thumbs up/down = yes/no to a confirmation, fist = lights off, plus gaming ones (save replay, screenshot,
record, mute Discord…). Frames leave the tablet only when something moves, and nothing is saved.

</details>

<details><summary><b>🚨 Alarm and security</b></summary>

- **Sentinel mode**: *"Jarvis, turn on the sentinel"* and the tablet becomes a Ring-style security camera. Motion or
  noise records a photo and a video clip with audio, **saved only on your PC** (no cloud, no subscription), with an
  automatic black-and-white night mode. While it's armed Jarvis's orb turns into a red siren, on the tablet and in
  the headset
- **Room alarms**: in Ultron mode a real smoke alarm (heard in 4 windows over 12 s, so a film or a game doesn't
  trigger it) is announced out loud and on every Echo in the house, breaking glass is spoken too (not while gaming), and the doorbell,
  knocking or a baby crying are spoken while you game or wear the headset, when you probably can't hear them

</details>

<details><summary><b>🥽 Mixed reality on Meta Quest 3</b></summary>

![Jarvis XR: telemetry, apps, conversation, reminders and media controls as holograms around the Jarvis orb](docs/jarvis-xr.png)

Jarvis and the PC become **holograms around you**: the orb in the middle, with telemetry, apps and hotkeys, the
conversation, reminders and media controls floating in an arc.

- **Native app and WebXR**: a native Quest app built on the Meta Spatial SDK, plus a WebXR page (three.js) served by
  the PC over HTTPS: type the PC's address in the Quest browser, confirm the 4-digit code on the tablet, and you're in
- **Hands or controllers**: tap the glass with your fingertip, pinch to move a panel, use both hands to resize it,
  pinch and hold the orb to talk
- **Your PC in front of you**: *"open the photos folder on the desktop"* and the folder flies out of the orb. Windows
  and the PC screen stream live into the headset, with the real mouse when you need it
- 🎬 **Moonlight built in** (in testing): the native app has the Moonlight streaming engine inside, so your desktop
  and your games arrive at Moonlight quality *inside* mixed reality: resolution, fps, bitrate, HEVC/H.264/AV1, flat
  or curved screen, a cinema mode with a dark dome, and optional 2D→3D conversion. Take the headset off and the
  session closes by itself and your monitor comes back
- 🪄 **Magic wand and virtual mouse**: pull them from a holster on your wrist. Circle anything with the wand (the PC
  screen, a window, a photo or your real room through the passthrough camera) and Jarvis searches, describes or
  translates it. The virtual mouse follows your fingertip and moves the real PC cursor

</details>

<details><summary><b>⌚ Jarvis for iPhone and Apple Watch</b></summary>

<p align="center">
  <img src="docs/jarvis-iphone-dialogo.png" width="300" alt="Jarvis on iPhone: the reactor and the conversation, with the actions done on the PC">
  <img src="docs/jarvis-iphone-sistemi.png" width="300" alt="Jarvis on iPhone: CPU and GPU gauges, memory, FPS, Jarvis status and reminders">
</p>

An Iron Man-style **HUD app** in SwiftUI. The reactor changes with Jarvis's state: a radar while it thinks, a wave on
your voice, satellites in orbit while it works, a red alarm when it needs your OK.

- **iPhone**: two pages that rotate in 3D. DIALOGUE has the reactor, the conversation and dictation that sends by
  itself after a pause. SYSTEMS has CPU/GPU gauges, memory, FPS, Jarvis's status lights and reminders. Confirmations
  come with a countdown and "yes, always"
- **Apple Watch**: reactor (tap to talk), dialogue and systems, scrolled with the Digital Crown. Confirmations take over
  the screen with a haptic tap
- **At home or away**: the PC's local address at home, Tailscale from anywhere, with no ports opened on the router
- **Get it**: the unsigned IPA is built by GitHub Actions in the
  [jarvis-ios releases](https://github.com/rikyroky91-commits/symbiodeck/releases), to sideload with Sideloadly,
  AltStore or SideStore. Setup: [docs/jarvis-iphone-apple-watch.md](docs/jarvis-iphone-apple-watch.md). No iPhone
  app? A Siri Shortcut on the Watch works too

</details>

<details><summary><b>🖥️ The deck on the tablet</b></summary>

![The deck on the tablet: CPU, FPS with 1% lows and GPU, app launchers and hotkeys](docs/pannello.png)

When Jarvis isn't talking, the tablet is an always-on control deck for the PC, and a second life for hardware you
already own.

- 📊 **Live telemetry every second**: CPU/GPU temperature, load, power, clocks, RAM/VRAM and **in-game FPS with 1%
  lows**, read straight from MSI Afterburner / RivaTuner shared memory (falls back to `psutil` + `nvidia-smi`).
  Jarvis steps aside and frees the GPU while you play, and touching the tablet never steals focus from a game
- 🚀 **Launchers and hotkeys you can swap in seconds**: drag-and-drop editor on the PC. Start menu, Steam and
  Microsoft Store apps are found automatically, and hotkeys are recorded by pressing them. **Multi-step shortcuts**
  like `win+d; wait 500; apri:Steam; alexa:spegni le luci` fit on a single button
- 🖥️ **Second monitor in one tap**: an [Apollo](https://github.com/ClassicOldSong/Apollo) virtual display through
  Artemis, with a dock of apps that open maximised on the tablet, on the left or right, with its own scaling
- ⏻ **Power button**: sleep, hibernate, restart or shut down the PC, and **wake it back up from the tablet**
  (Wake-on-LAN)

</details>

<details><summary><b>🔗 Symbiosis and security</b></summary>

- 🔗 **Sleeps and wakes with the PC**: the tablet's screen turns off when the PC sleeps or shuts down and turns back
  on when it wakes (Windows power events, plus a silent-stream watchdog for sleeps Windows doesn't announce)
- 🔋 **Battery care**: the tablet lives on the PC's USB cable, so the PC stops charging at 87% and resumes at 80%
  (via adb on the tablet's charger chip; LineageOS userdebug)
- 📲 **Zero-config pairing**: the tablet finds the PC on its own over Wi-Fi (UDP broadcast) or USB (`adb reverse`).
  The access key is shared only in a 10-minute pairing window: over USB by itself, over Wi-Fi only after you click
  **Allow** on the PC, so another device on your network can't grab the key that also opens Jarvis. Over Wi-Fi the
  tablet talks to the PC over **HTTPS with the PC's certificate pinned**: the key, the panel, Jarvis's microphone and
  voice never travel in clear text, and when pairing, the tablet and the PC show the same 6-digit code to compare
- 🔒 Local network only (plus Tailscale for Jarvis), token-protected API, separate PC-only key for the settings page
- 🪶 Lightweight by design: Python standard library for the deck, a vanilla HTML/JS page, and a tiny Android app built
  **without Gradle** (aapt2 + javac + d8)

</details>

<details><summary><b>✨ Everything else new in December 2026</b></summary>

- 🧩 **Model profiles**: one tap sets every model. **Gemini + Claude** (recommended) puts Gemini where speed matters
  (Maverick on `gemini-4-live`, target finding and REST fallback on `gemini-3.8-flash`) and Claude where reliability
  matters (voice on Haiku, tasks on Opus). *Claude only*, *Gemini* and *Local (offline)* are one tap away, and every
  model can still be picked one by one
- 🎯 **Find, don't guess**: the Live pilot names its target (*"the Send button"*, *"the second result"*) and Jarvis
  resolves it from the UI Automation tree, then from a Gemini bounding box. Ideas from
  [Freefall](https://github.com/walidboulanouar/freefall) (MIT)
- ⚡ **Instant commands, no model at all**: *"scroll down"*, *"more"*, *"next tab"*, *"zoom in"*, *"press ctrl s"*,
  *"type …"*, *"open Steam"* run in about **20 ms**, still behind the safety gate
- 🗒️ **Notes per app**: *"note for WhatsApp: no full stop at the end"*; the pilot gets them only when that app is in front
- 🫥 **Background mode** (clicks and keys sent to the window, your mouse stays yours) and **one-app sharing** (the
  pilot sees only the app that was in front; everything else is black and off limits)
- 🌊 **Streaming Gemini pilot**: each action starts as soon as the model writes it, and a stream guard never repeats a
  click if the connection drops mid-answer
- 🧵 **Queue and "meanwhile"**: a new task asked while Jarvis works waits its turn (up to 3); *"meanwhile…"* starts it
  right away in a second Claude Code. *"Can you hear me?"* is answered at once, even while busy. Ideas from
  [airglide](https://github.com/castor639/airglide) (MIT)
- ✋ **Half sentences never run**: if you stop on *"open the folder and"*, Jarvis waits, and if you do not go on the
  words land in the text box as a draft instead of becoming half a command. Lone fillers (*"uhm"*) are ignored
- 🛑 **Clean stop**: after *"stop"*, late results from stopped tasks are never read out
- 🔐 **Your "yes" is bound to what you saw**: after you confirm a risky click, Jarvis re-reads the button, dialog and
  window under the pointer; if anything changed, it does not click. Dialog text counts too (*"cannot be undone"*
  makes even an *OK* risky) and look-alike letters cannot fool it
- ⏱️ **Speed you can measure**: every task logs observation, inference, safety check, action and settle time
  (`python -m jarvis.orologi` for p50/p95). Bench with a 900 ms model: a click lands in ~0.95 s, an instant command in
  ~20 ms ([results](docs/banco-velocita/))
- 🫧 **Liquid glass interface**: translucent panels with light-catching edges, pill buttons, iOS-style switches and an
  aurora backdrop that takes Jarvis's state colour. Real backdrop blur where the device can afford it (desktop,
  iPhone, recent tablets), a blur-free glass on the old tablet so it stays smooth

</details>

## 🔒 What stays on your PC

- Wake word, speech transcription, gestures and faces are computed on your PC. The webcam frames
  used to follow your hands are not saved.
- The service you choose gets what the job needs: the text of your requests and, when Maverick watches the screen, pictures of
  it. In **private mode**, or with the local brain, nothing leaves the PC.
- Before sending, paying or deleting, Jarvis waits for your yes. If you move the mouse, Maverick stops.

## Tech

| Layer | Technologies |
|---|---|
| Agent | Gemini Live (`gemini-4-live`, native 24 kHz audio + Maverick vision), Claude Code (voice model + Opus executor), custom MCP servers (`schermo_mcp`, UI Automation, mouse, keyboard, camera, headset, Alexa, memory), `llama.cpp` local fallback |
| Speech | openWakeWord, Silero VAD, faster-whisper, edge-tts / Piper |
| Perception | MediaPipe (hands, BlazeFace, EfficientDet-Lite0), YAMNet, local vision-language model via llama.cpp |
| Mixed reality | Meta Spatial SDK (Kotlin) + Moonlight engine, three.js WebXR, Apollo |
| PC server | Python standard library (`http.server`, `ctypes` Win32: shared memory, power events, `SendInput`, AppBar), Server-Sent Events, PowerShell |
| Clients | Java Android app (WebView, camera, microphone, UDP discovery, DevicePolicyManager), SwiftUI for iPhone and Apple Watch, vanilla JS / CSS |
| Security | HTTPS with certificate pinning, pairing code, token-protected API, Tailscale, spoken confirmations |

<sub>Photos and clips are re-recorded with made-up data: `python docs/clip/gira_app.py` (app and tour),
`python docs/clip/gira_mani.py touch` and `holo` (hands), `python docs/clip/gira_clip.py docs/clip` (Jarvis),
`python docs/clip/elenco_funzioni.py` (feature list).</sub>

The full technical documentation is in Italian: [LEGGIMI.md](LEGGIMI.md). 🇮🇹 Questa pagina in italiano: [README.it.md](README.it.md).
