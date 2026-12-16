🇬🇧 **English** · 🇮🇹 [Italiano](README.it.md)

# 🧬 SymbioDeck: Jarvis, a multimodal AI assistant that sees, hears and runs your PC by voice

> 📖 **New here or installing on another PC?** Read the **[Easy step-by-step guide](docs/GUIDA-FACILE.md)** (Italian, 3 minutes — works with Gemini Live, Claude, or 100% offline local models).

*The goal: an assistant that perceives the room the way a person does, understands what is in front of it, spots
problems and carries out even the hardest jobs on your PC **with nothing but your voice**. A Windows PC is the brain,
an old Android tablet becomes its eyes and ears, and a Meta Quest 3 brings it into mixed reality.*

![Windows](https://img.shields.io/badge/PC-Windows%2010%2F11-0078D6) ![Python](https://img.shields.io/badge/server-Python%20stdlib-3776AB) ![Maverick](https://img.shields.io/badge/Maverick-Gemini%20Live%2024%20kHz-35C8FF) ![Desktop App](https://img.shields.io/badge/app-Symbiodeck%20Desktop-FFB341) ![Jarvis](https://img.shields.io/badge/agent-Claude%20Code%20%2B%20MCP-D97757) ![Speech](https://img.shields.io/badge/speech-openWakeWord%20%C2%B7%20Whisper-6E56CF) ![Vision](https://img.shields.io/badge/perception-MediaPipe%20%C2%B7%20YAMNet-0097A7) ![Quest 3](https://img.shields.io/badge/mixed%20reality-Quest%203%20%C2%B7%20Moonlight-1C1E20) ![Android](https://img.shields.io/badge/tablet-Android%208%2B-3DDC84) ![iPhone](https://img.shields.io/badge/iPhone%20%26%20Watch-SwiftUI-000000) ![Local first](https://img.shields.io/badge/privacy-local%20first-3ddc97)

## 🎬 Clips

**Talk to it, it answers out loud and works on your PC.** Ask for something while it is busy and say *"meanwhile…"*:
the second task runs alongside in another agent.

![Jarvis demo: it hears the request, drives Spotify, answers, then runs a second task in parallel](docs/clip/jarvis-demo.gif)

**Maverick drives the screen in real time** with Gemini Live: it names the button it wants and Jarvis finds it
(UI Automation first, then vision), instead of clicking pixels by eye.

![SymbioDeck Maverick & Turbo Demo](docs/symbiodeck-maverick-demo.gif)

| Liquid glass, on every screen | The tablet deck | One choice for every model |
|---|---|---|
| ![Jarvis with the liquid glass look](docs/clip/jarvis-vetro.png) | ![The deck on the tablet](docs/clip/pannello-vetro.png) | ![Setup with the Gemini + Claude profile](docs/clip/configura-vetro.png) |

> No PC at hand? Open `web/index.html?demo=1` (served by the panel, or any static server): Jarvis plays the demo
> above with the real interface, connecting to nothing. `python docs/clip/gira_clip.py docs/clip` re-records these
> clips with headless Edge.

## ✨ New in December 2026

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

## 🎙️ A voice agent, not a chatbot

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

## ✈ Maverick & ⚡ Turbo — Visual screen control (Skydive-style)

**Maverick** (`pilota_attivo`) turns Jarvis into a real-time screen pilot powered by **`gemini-4-live`**, speaking back
with its **native 24 kHz voice** (`audio_live`) while watching the desktop stream.

| Maverick Live Overlay & Whiteboard v3 | Safety Gate Before Irreversible Clicks | Symbiodeck Desktop App |
|---|---|---|
| ![Maverick Overlay](docs/symbiodeck-maverick-overlay.png) | ![Safety Gate](docs/symbiodeck-gmail-guard.png) | ![Symbiodeck Desktop App](docs/symbiodeck-desktop-app.png) |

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

## 🖥️ Symbiodeck Desktop App & Universal Setup

- **Works out of the box on Windows 10/11 — even without a tablet**: `app_desktop.py` opens `web/app.html` in a clean
  standalone window (`Symbiodeck.lnk` on Desktop and Start Menu) with **Jarvis**, **Deck & Smart Home**, **Setup**, and
  one-click **✈ MAVERICK** / **⚡ TURBO** toggles
- **Pick any AI brain**: run on **Gemini Live** (Google API key only, no Claude Code needed), **Claude Code**, or
  **100% local offline** (`llama.cpp`)
- **Hardware-adaptive installer**: `installa.ps1` and `configura.py` split CUDA packages into `requirements-jarvis-nvidia.txt`
  and install them only if an NVIDIA GPU is detected (non-NVIDIA PCs run smoothly on CPU)

## 👁️ Sees and hears like a person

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

## ✋ Hand gestures

The tablet's front camera watches your hand and the PC recognises **16 gestures** with MediaPipe: open palm = Jarvis
listens, thumbs up/down = yes/no to a confirmation, fist = lights off, plus gaming ones (save replay, screenshot,
record, mute Discord…). Frames leave the tablet only when something moves, and nothing is saved.

## 🚨 Alarm and security

- **Sentinel mode**: *"Jarvis, turn on the sentinel"* and the tablet becomes a Ring-style security camera. Motion or
  noise records a photo and a video clip with audio, **saved only on your PC** (no cloud, no subscription), with an
  automatic black-and-white night mode. While it's armed Jarvis's orb turns into a red siren, on the tablet and in
  the headset
- **Room alarms**: in Ultron mode a real smoke alarm (heard in 4 windows over 12 s, so a film or a game doesn't
  trigger it) is announced out loud and on every Echo in the house, breaking glass is spoken too (not while gaming), and the doorbell,
  knocking or a baby crying are spoken while you game or wear the headset, when you probably can't hear them

## 🥽 Mixed reality on Meta Quest 3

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

## ⌚ Jarvis for iPhone and Apple Watch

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

## 🖥️ The deck on the tablet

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

<details><summary>Settings page on the PC: apps, shortcuts, second-monitor dock, Alexa, sentinel, Jarvis</summary>

![Settings page on the PC](docs/impostazioni.png)
</details>

### 🔗 Symbiosis and security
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

### Try it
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

> The interface is currently in Italian.

### Tech

| Layer | Technologies |
|---|---|
| Agent | Gemini Live (`gemini-4-live`, native 24 kHz audio + Maverick vision), Claude Code (voice model + Opus executor), custom MCP servers (`schermo_mcp`, UI Automation, mouse, keyboard, camera, headset, Alexa, memory), `llama.cpp` local fallback |
| Speech | openWakeWord, Silero VAD, faster-whisper, edge-tts / Piper |
| Perception | MediaPipe (hands, BlazeFace, EfficientDet-Lite0), YAMNet, local vision-language model via llama.cpp |
| Mixed reality | Meta Spatial SDK (Kotlin) + Moonlight engine, three.js WebXR, Apollo |
| PC server | Python standard library (`http.server`, `ctypes` Win32: shared memory, power events, `SendInput`, AppBar), Server-Sent Events, PowerShell |
| Clients | Java Android app (WebView, camera, microphone, UDP discovery, DevicePolicyManager), SwiftUI for iPhone and Apple Watch, vanilla JS / CSS |
| Security | HTTPS with certificate pinning, pairing code, token-protected API, Tailscale, spoken confirmations |

The full technical documentation is in Italian: [LEGGIMI.md](LEGGIMI.md). 🇮🇹 Questa pagina in italiano: [README.it.md](README.it.md).
