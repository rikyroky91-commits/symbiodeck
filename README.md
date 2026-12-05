# 🧬 SymbioDeck: your old tablet becomes the control deck of your gaming PC, with Jarvis inside

*Give a forgotten Android tablet a second life: a live gaming dashboard, a one-tap second monitor and a voice
assistant that **actually does things on your PC**. It sleeps and wakes together with the PC, and can even turn it on.*

![Windows](https://img.shields.io/badge/PC-Windows%2010%2F11-0078D6) ![Python](https://img.shields.io/badge/server-Python%20stdlib-3776AB) ![Android](https://img.shields.io/badge/tablet-Android%208%2B-3DDC84) ![Jarvis](https://img.shields.io/badge/Jarvis-Claude%20Code-D97757) ![Quest 3](https://img.shields.io/badge/VR-Quest%203%20WebXR-1C1E20) ![iPhone](https://img.shields.io/badge/iPhone%20%26%20Watch-SwiftUI-000000) ![Local first](https://img.shields.io/badge/privacy-local%20first-3ddc97)

![The deck on the tablet: CPU, FPS with 1% lows and GPU, app launchers and hotkeys](docs/pannello.png)

## ✨ Why it's different

- 🗣️ **A voice assistant that gets things done.** *"Hey Jarvis, free up some space and open Steam"*: it doesn't just
  answer, it works on your PC through [Claude Code](https://claude.com/claude-code). It uses the Claude subscription you
  already have, with no API keys and no extra bills.
- ♻️ **Zero new hardware.** That old tablet in the drawer becomes an always-on companion screen. It turns off when the
  PC sleeps, wakes with it, and keeps its battery healthy by charging only between 80% and 87%.
- 🔒 **Local first.** Wake word, speech recognition, gestures, security camera and room awareness all run on your PC.
  No Internet, or out of Claude credits? Jarvis switches to a **local AI model** by itself and comes back when it can.
  Private mode keeps everything on the PC.
- 🎮 **Built for gamers.** Real in-game FPS with 1% lows, temperatures and power draw. Jarvis steps aside and frees the
  GPU while you play, and touching the tablet never steals focus from a fullscreen game.
- 🥽 **The same Jarvis everywhere.** Holograms in your room on **Meta Quest 3** (a web page, nothing to install), an
  Iron Man-style app for **iPhone and Apple Watch**, and the tablet on your desk. From outside your home it works
  through Tailscale.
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

## ⌚ Jarvis for iPhone and Apple Watch

<!-- ios-screenshots -->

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
  The access key is shared only in a 10-minute pairing window
- 🔒 Local network only (plus Tailscale for Jarvis), token-protected API, separate PC-only key for the settings page
- 🪶 Lightweight by design: Python standard library for the deck, a vanilla HTML/JS page, and a tiny Android app built
  **without Gradle** (aapt2 + javac + d8)

### Try it
1. **PC (Windows 10/11)**: download this repo, right-click `installa.ps1` → *Run with PowerShell*. It installs the
   only dependency, sets the server to start at login and opens the settings page. No admin rights needed.
   Optional: [MSI Afterburner](https://www.msi.com/Landing/afterburner) for FPS and CPU temperature.
2. **Tablet (Android 8+)**: install `PannelloPC.apk` from the
   [latest release](https://github.com/rikyroky91-commits/symbiodeck/releases/latest) and open it. It finds the PC by
   itself. To pair another tablet later: settings → **📲 Abbina un tablet**.
3. **Jarvis**: answer "s" when `installa.ps1` asks (≈3 GB: `requirements-jarvis.txt`), install Claude Code and run
   `claude auth login` once. `installa.ps1` also offers the gestures and Alexa extras.
4. Optional extras: [Apollo](https://github.com/ClassicOldSong/Apollo) on the PC and Artemis on the tablet for the
   second monitor; root/system-app install for the full power-management features (see `LEGGIMI.md`).

> The interface is currently in Italian.

### Tech
Python (`http.server`, `ctypes` Win32: shared memory, power events, `keybd_event`, AppBar) · Server-Sent Events ·
vanilla JS / CSS · Java Android app (WebView, DevicePolicyManager, UDP discovery, camera, microphone) · Jarvis:
Claude Code, openWakeWord, Silero VAD, faster-whisper, MediaPipe, YAMNet, llama.cpp · three.js WebXR · SwiftUI ·
PowerShell · Apollo / Artemis

---

## 🇮🇹 In breve

**SymbioDeck** (l'app si chiama ancora *Pannello PC*) dà una seconda vita a un vecchio tablet Android: diventa il
pannello sempre acceso del PC da gioco, con temperature, FPS veri con gli 1% low, carico di CPU e GPU, app e
scorciatoie personalizzabili e **secondo monitor con un tocco**. Si spegne e si riaccende insieme al PC, e lo può
anche accendere.

Al centro c'è **Jarvis**: dici "Hey Jarvis" al tablet (anche a schermo spento) e Claude Code **fa davvero** quello che
chiedi sul PC, rispondendo a voce, con l'abbonamento Claude che hai già. Cosa lo rende unico:
- **tutto in locale quando serve**: parola chiave, voce, gesti, telecamera e stanza girano sul PC; senza Internet o
  senza crediti passa da solo a un **modello locale** sulla scheda video;
- **pensato per chi gioca**: si fa da parte quando giochi e non ruba mai il fuoco al gioco;
- **sicuro**: prima di cancellare, spegnere o mandare qualcosa chiede il tuo sì, e le modifiche si possono annullare;
- **ovunque**: ologrammi nel visore **Quest 3** (una pagina web, niente da installare), app stile Iron Man per
  **iPhone e Apple Watch**, da fuori casa con Tailscale;
- **e in più**: luci e TV con Alexa, 16 gesti della mano, **sentinella** (telecamera di sicurezza con clip solo sul
  tuo PC, senza abbonamenti) e **modalità Ultron** (sa chi c'è nella stanza senza mai mandare audio o video a Claude).

Per provarlo: sul PC `installa.ps1`, sul tablet l'APK dalle
[Release](https://github.com/rikyroky91-commits/symbiodeck/releases/latest); il tablet trova il PC da solo.
La documentazione tecnica completa (in italiano) è in [LEGGIMI.md](LEGGIMI.md).
