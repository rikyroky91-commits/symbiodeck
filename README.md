# 🧬 SymbioDeck — an old Android tablet in symbiosis with your gaming PC, with Jarvis inside

*Live control deck, one-tap second monitor and a voice assistant that runs your PC. It sleeps and wakes together with the PC.*

![Windows](https://img.shields.io/badge/PC-Windows%2010%2F11-0078D6) ![Python](https://img.shields.io/badge/server-Python%20stdlib-3776AB) ![Android](https://img.shields.io/badge/tablet-Android%208%2B-3DDC84) ![Jarvis](https://img.shields.io/badge/Jarvis-Claude%20Code-D97757) ![No deps](https://img.shields.io/badge/web-no%20frameworks-lightgrey)

![SymbioDeck on an NVIDIA SHIELD Tablet: CPU, FPS and GPU with history, app launchers and shortcuts](docs/pannello.jpg)

<details><summary>Settings page on the PC (apps, shortcuts, second-monitor dock, tablet pairing)</summary>

![Settings page](docs/impostazioni.png)
</details>

**A slow, forgotten tablet gets a real job next to the PC.** On the outside it's an always-on companion screen with
live temperatures, FPS, CPU/GPU load, launchers, hotkeys and a one-tap second monitor. In the middle of it all sits
**Jarvis**: say *"Hey Jarvis"* to the tablet and your PC does what you ask.

### 🖥️ The deck
- 📊 **Live telemetry once per second**: CPU/GPU temperature, load, power, clocks, RAM/VRAM and **in-game FPS with
  1% lows**, read straight from MSI Afterburner / RivaTuner shared memory (falls back to `psutil` + `nvidia-smi`)
- 🚀 **Launchers and hotkeys you can swap in seconds**: drag-and-drop editor on the PC; Start-menu, Steam and
  Microsoft Store apps detected automatically; hotkeys recorded by pressing them; **multi-step shortcuts** like
  `win+d; wait 500; apri:Steam; alexa:spegni le luci` on a single button
- 🖥️ **Second monitor in one tap**: an [Apollo](https://github.com/ClassicOldSong/Apollo) virtual display through
  Artemis, with a dock of apps that open maximised on the tablet; touching the tablet doesn't steal focus from a
  fullscreen game; left or right placement and its own scaling
- ⏻ **Power button**: sleep, hibernate, restart or shut down the PC, and **wake it back up from the tablet**
  (Wake-on-LAN: the tablet learns the PC's network card while it's on)

---

## 🎙️ Jarvis — the voice in the middle

Say ***"Hey Jarvis"*** near the tablet, even with its screen off, and ask for anything: *"open Spotify"*, *"how much
space is left on C:?"*, *"clean the temp files"*. [Claude Code](https://claude.com/claude-code) does it on the PC and
Jarvis answers out loud through the tablet. It runs on your Claude subscription: no other API keys.

- 🗣️ **A real conversation**: local wake word (openWakeWord, double-checked by Whisper so it only wakes when *you*
  call it), local speech recognition (faster-whisper), you can interrupt it while it speaks, and after a question it
  keeps listening without "Hey Jarvis"
- 🛡️ **Safe by default**: irreversible actions (deleting, shutting down, uninstalling, sending…) need a spoken or
  tapped "yes", with "yes, always" / "no, never" rules; "undo the last change" restores edited files; logs never
  contain credentials
- 🧠 **Memory and briefing**: it remembers stable facts about you and your PC, and gives a morning briefing
- 🎮 **Gaming mode**: when a game runs it gets out of the way of the GPU and CPU
- 📴 **Emergency brain**: without Internet, or when Claude's usage limit is hit, it switches to a local model
  (llama.cpp) and comes back to Claude on its own
- ✨ **Animated Jarvis panel** on the tablet (swipe from the left edge): live state, transcript, typed commands, all
  settings (mic/speakers on tablet or PC, voice, model, confirmations…)
- 🏠 **Home lights and TVs through Alexa**: *"turn off the living room lights"* is handled locally, without any AI
  model. Purchases, calls and locks never pass through
- ✋ **Hand gestures**: the tablet's front camera watches your hand and the PC recognises 16 gestures locally with
  MediaPipe (open palm = Jarvis listens, thumbs up/down = answer it, fist = lights off, plus gaming ones: save
  replay, screenshot, record, Discord mute…). Frames are sent only when something moves; nothing is saved
- 🚨 **Sentinel mode**: *"Jarvis, turn on the sentinel"* and the tablet becomes a security camera. Motion or noise →
  photo and video clip with audio, sent **only to the PC**; night mode in black and white; Jarvis's orb turns into a
  red siren while it's armed
- 👁️ **Ultron mode**: *"Jarvis, activate Ultron mode"* and Jarvis stays aware of the room (faces, people, pets,
  sounds) through a cheap event cascade on the PC. **Claude never receives audio or video**: it only gets a short
  line about what happened around you, when you talk to it
- 🥽 **Jarvis XR for Quest 3**: the deck and Jarvis as holograms in your room (WebXR, nothing to install), with PC
  folders and the PC screen opened in front of you on request
- ⌚ **iPhone and Apple Watch**: a SwiftUI app with an Iron Man-style HUD (see the
  [jarvis-ios releases](https://github.com/rikyroky91-commits/symbiodeck/releases) and
  [docs/jarvis-iphone-apple-watch.md](docs/jarvis-iphone-apple-watch.md)); from outside home via Tailscale

---

### 🔗 Symbiosis and the rest
- 🔗 **Sleeps and wakes with the PC**: the tablet's screen turns off when the PC sleeps or shuts down and turns back
  on when it wakes (Windows power events, plus a silent-stream watchdog for sleeps Windows doesn't announce)
- 🔋 **Battery care**: the tablet lives on the PC's USB cable, so the PC stops charging at 87% and resumes at 80%
  (via adb on the tablet's charger chip; LineageOS userdebug)
- 📲 **Zero-config pairing**: the tablet finds the PC on its own over Wi-Fi (UDP broadcast) or USB (`adb reverse`);
  the access key is shared only in a 10-minute pairing window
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

**SymbioDeck** (l'app si chiama ancora *Pannello PC*): un vecchio tablet Android diventa il pannello sempre acceso
del PC da gioco: temperature, FPS, carico di CPU e GPU, app e scorciatoie personalizzabili e **secondo monitor con un
tocco**. Si spegne e si riaccende insieme al PC, e lo può anche accendere.

Nel mezzo c'è **Jarvis**: si dice "Hey Jarvis" al tablet (anche a schermo spento) e Claude Code esegue sul PC quello
che chiedi, rispondendo a voce. Chiede conferma prima di cancellare, spegnere o mandare qualcosa; ricorda, si fa da
parte quando giochi, senza Internet passa a un modello locale. Comanda luci e TV con Alexa, capisce i gesti della
mano, fa da telecamera di sicurezza (**sentinella**), con la **modalità Ultron** resta attento a chi c'è nella stanza
senza mandare audio o video a Claude, e si usa anche dal visore Quest 3, dall'iPhone e dall'Apple Watch.

Per provarlo: sul PC `installa.ps1`, sul tablet l'APK dalle
[Release](https://github.com/rikyroky91-commits/symbiodeck/releases/latest); il tablet trova il PC da solo.
La documentazione tecnica completa (in italiano) è in [LEGGIMI.md](LEGGIMI.md).
