#!/usr/bin/env bash
# Banco di prova senza visore: compila, installa nell'emulatore "banco", apre una pagina della vetrina e salva la foto.
# Uso: strumenti/vetrina.sh <pagina> <file.png> [altri argomenti per am start, es. --es percorso C:\Users]
#      SALTA_BUILD=1 per non ricompilare.
set -e
export MSYS_NO_PATHCONV=1
A=/c/platform-tools/adb.exe; E=emulator-5554
QUI="$(cd "$(dirname "$0")/.." && pwd)"
pagina="$1"; foto="$2"; shift 2
if [ -z "$SALTA_BUILD" ]; then
  export ANDROID_HOME="$LOCALAPPDATA/Android/Sdk"; export JAVA_HOME="$(ls -d /c/Program\ Files/*/jdk-17* | head -1)"
  (cd "$QUI" && ./gradlew --no-daemon -q assembleDebug 2>&1 | grep -E "^e: |What went wrong" -A2 | head -20)
  $A -s $E install -r "$(cygpath -w "$QUI/app/build/outputs/apk/debug/app-debug.apk")" | tail -1
fi
$A -s $E shell am force-stop it.rikyr.jarvisxr.nativo
$A -s $E shell am start -n it.rikyr.jarvisxr.nativo/it.rikyr.jarvisxr.VetrinaActivity --es pagina "$pagina" "$@" >/dev/null
sleep ${ATTESA:-7}
$A -s $E exec-out screencap -p > "$foto"
$A -s $E logcat -d -t 300 | grep -E "AndroidRuntime|FATAL" | tail -5 || true
echo "foto: $foto"
