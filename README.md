🇬🇧 **English** · 🇮🇹 [Italiano](README.it.md)

# 🧬 SymbioDeck: your old tablet becomes the control deck of your gaming PC, with Jarvis inside

*Give a forgotten Android tablet a second life: a live gaming dashboard, a one-tap second monitor and a voice
assistant that **actually does things on your PC**. It sleeps and wakes together with the PC, and can even turn it on.*

![Windows](https://img.shields.io/badge/PC-Windows%2010%2F11-0078D6) ![Python](https://img.shields.io/badge/server-Python%20stdlib-3776AB) ![Android](https://img.shields.io/badge/tablet-Android%208%2B-3DDC84) ![Jarvis](https://img.shields.io/badge/Jarvis-Claude%20Code-D97757) ![Quest 3](https://img.shields.io/badge/VR-Quest%203%20%C2%B7%20Moonlight-1C1E20) ![iPhone](https://img.shields.io/badge/iPhone%20%26%20Watch-SwiftUI-000000) ![Local first](https://img.shields.io/badge/privacy-local%20first-3ddc97)

![The deck on the tablet: CPU, FPS with 1% lows and GPU, app launchers and hotkeys](docs/pannello.png)

## ✨ Why it's different

- 🗣️ **A voice assistant that gets things done.** *"Hey Jarvis, free up some space and open Steam"*: it doesn't just
  answer, it works on your PC through [Claude Code](https://claude.com/claude-code). It uses the Claude subscription you
  already have, with no API keys and no extra bills.
- 💸 **Light on tokens.** Jarvis gives each job the right model. A fast, light model (Haiku by default) talks and
  decides; only real work on the PC goes to Opus with the full Claude Code toolset. A chat costs about 4,100 tokens
  instead of 44,600 (−91%). Progress updates, summaries, notifications, the sentinel and the room watch cost **zero
  tokens**, because they run on the PC or on the local model. You pick the model for each role in the settings.
  Jarvis also watches your **Claude quota** (5-hour session and weekly limit, read like Claude Code's `/usage`, at no
  token cost): the tablet shows it, and at 90% (your choice) Jarvis moves to the local model *before* hitting the
  limit, so the rest of your subscription stays free for your own Claude Code sessions
- ♻️ **Zero new hardware.** That old tablet in the drawer becomes an always-on companion screen. It turns off when the
  PC sleeps, wakes with it, and keeps its battery healthy by charging only between 80% and 87%.
- 🔒 **Local first.** Wake word, speech recognition, gestures, security camera and room awareness all run on your PC.
  No Internet, or out of Claude credits? Jarvis switches to a **local AI model** by itself and comes back when it can.
  Private mode keeps everything on the PC.
- 🎮 **Built for gamers.** Real in-game FPS with 1% lows, temperatures and power draw. Jarvis steps aside and frees the
  GPU while you play, and touching the tablet never steals focus from a fullscreen game.
- 🥽 **The same Jarvis everywhere.** Holograms in your room on **Meta Quest 3**, with your PC screen streamed in by a
  **built-in Moonlight engine**, an Iron Man-style app for **iPhone and Apple Watch**, and the tablet on your desk. From outside your home it works
  through Tailscale.
- 🧭 **Anyone can set it up.** Double-click `installa.cmd` and a setup wizard checks *your* PC (any graphics card,
  RAM, Python, language, ports) and installs every piece with one click, local AI model included.
- 🛡️ **Safe by design.** Anything irreversible (deleting, shutting down, sending) waits for your "yes". Changed files
  can be undone, and logs never contain passwords.

## 🎙️ Jarvis, the voice in the middle

![Jarvis on the tablet: the animated orb, the conversation and the actions it took on the PC](docs/jarvis-tablet.png)

Say ***"Hey Jarvis"*** near the tablet, even with its screen off, and ask for anything: *"how much space is left on
C:?"*, *"clean the temp files"*, *"open Spotify"*, *"turn off the living room lights"*. Claude Code does it on the PC
and Jarvis answers out loud from the tablet. Swipe from the left edge to see what it's doing, step by step.

- 🗣️ **A real conversation**: local wake word (openWakeWord, double-checked by Whisper so it only wakes when *you* call
  it), local speech recognition (faster-whisper). You can talk over it to interrupt it, and after a question it keeps
  listening without "Hey Jarvis"
- 🧠 **Memory and morning briefing**: it remembers stable facts about you and your PC, and starts your day with
  today's reminders, the weather, disk space and temperatures
- 📴 **Emergency brain**: no Internet or Claude usage limit reached → a local model (llama.cpp on your GPU) takes over,
  with a local voice too
- 💸 **The right model for each job**: the voice is a minimal Claude Code (no tools, no plugins, its own short prompt)
  that answers in about 1.4 s. When there's real work it hands it to the executor, the full Claude Code with Opus.
  Short results are spoken straight away, without another voice turn (about 4,000 tokens saved per job). Progress
  lines and summaries are written by the local model when it's running, or put together on the PC. The model for the
  voice and for the executor (Opus, Sonnet or Haiku) and the reasoning effort are one tap in the settings
- 🏠 **Lights and TVs through Alexa**: *"turn off the living room lights"* goes straight to Alexa, with no AI model in
  between. Purchases, calls and locks never go through
- ✋ **Hand gestures**: the tablet's front camera watches your hand and the PC recognises 16 gestures with MediaPipe.
  Open palm = Jarvis listens, thumbs up/down = yes/no, fist = lights off, plus gaming ones (save replay, screenshot,
  record, mute Discord…). Frames leave the tablet only when something moves, and nothing is saved
- 🚨 **Sentinel mode**: *"Jarvis, turn on the sentinel"* and the tablet becomes a Ring-style security camera. Motion
  or noise records a photo and a video clip with audio, **saved only on your PC**: no cloud, no subscription. It has
  an automatic black-and-white night mode, and Jarvis's orb turns into a red siren while it's armed
- 👁️ **Ultron mode**: *"Jarvis, activate Ultron mode"* and Jarvis stays aware of the room: who's there, pets, the
  doorbell, the smoke alarm, which phones are home. A cascade of small local models does the watching. **Claude never
  receives audio or video**, only a one-line note when you talk to it, so it costs almost no tokens
- 🧩 **Talks to your other tools**: other Claude Code sessions can speak through Jarvis and ask you decisions out loud

## 🥽 Jarvis XR for Meta Quest 3

![Jarvis XR: telemetry, apps, conversation, reminders and media controls as holograms around the Jarvis orb](docs/jarvis-xr.png)

The deck and Jarvis become **holograms around you in mixed reality**: the orb in the middle, with telemetry, apps
and hotkeys, the conversation, reminders and media controls floating in an arc.

- **Nothing to install**: it's a WebXR page served by your PC over HTTPS. Type the PC's IP address in the Quest
  browser, confirm the 4-digit code on the tablet, and you're in
- **Hands or controllers**: tap the glass with your fingertip, pinch to move a panel, use both hands to resize it,
  pinch and hold the orb to talk
- **Your PC in front of you**: *"open the photos folder on the desktop"* and the folder flies out of the orb. Windows and
  the PC screen stream live into the headset, with the real mouse when you need it
- 🎬 **Moonlight built in** (native Quest app, in testing): the native Jarvis XR app (Meta Spatial SDK) has the
  Moonlight streaming engine inside. Your PC desktop and your games arrive at Moonlight quality *inside* mixed
  reality, among the holograms: resolution, fps, bitrate, HEVC/H.264/AV1, flat or curved screen, a cinema mode with a
  dark dome, and optional 2D→3D conversion on the headset. It uses Apollo on the PC: take the headset off and the
  session closes by itself and your monitor comes back
- 🪄 **Magic wand and virtual mouse**: pull them from a holster on your wrist. Circle anything with the wand (the PC
  screen, a window, a photo or your room) and Jarvis searches, describes or translates it. The virtual mouse follows
  your fingertip and moves the real PC cursor in the stream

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

## 🖥️ The deck

- 📊 **Live telemetry every second**: CPU/GPU temperature, load, power, clocks, RAM/VRAM and **in-game FPS with 1%
  lows**, read straight from MSI Afterburner / RivaTuner shared memory (falls back to `psutil` + `nvidia-smi`)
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

### 🔗 Symbiosis and the rest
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
   27B, the one we run on a 12 GB RTX 3080 Ti), or uses a server you already have (Ollama, llama-server). Jarvis switches to it without Internet, when Claude's usage limit is hit or
   in private mode. Zero tokens, nothing leaves the PC.
5. Optional extras: [Apollo](https://github.com/ClassicOldSong/Apollo) on the PC and Artemis on the tablet for the
   second monitor; root/system-app install for the full power-management features (see `LEGGIMI.md`).

> The interface is currently in Italian.

### Tech
Python (`http.server`, `ctypes` Win32: shared memory, power events, `keybd_event`, AppBar) · Server-Sent Events ·
vanilla JS / CSS · Java Android app (WebView, DevicePolicyManager, UDP discovery, camera, microphone) · Jarvis:
Claude Code, openWakeWord, Silero VAD, faster-whisper, MediaPipe, YAMNet, llama.cpp · three.js WebXR · Meta Spatial SDK + Moonlight · SwiftUI ·
PowerShell · Apollo / Artemis

The full technical documentation is in Italian: [LEGGIMI.md](LEGGIMI.md). 🇮🇹 Questa pagina in italiano: [README.it.md](README.it.md).
