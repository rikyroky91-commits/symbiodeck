#!/usr/bin/env bash
# Prova sul Quest senza indossarlo: sveglia, finge il visore in testa (sensore di prossimità), apre l'app con
# eventuali comandi di prova, fa una foto dal visore e la scarica, poi rimette il sensore com'era.
# Uso: strumenti/visore.sh <file.jpg> [argomenti per am start, es. --es prova esplora]   INSTALLA=1 per installare prima.
set -e
A=/c/platform-tools/adb.exe; Q=2G0YC5ZH6K02NQ; PK=it.rikyr.jarvisxr.nativo
QUI="$(cd "$(dirname "$0")/.." && pwd)"
foto="$1"; shift
if [ -n "$INSTALLA" ]; then $A -s $Q install -r "$(cygpath -w "$QUI/app/build/outputs/apk/debug/app-debug.apk")" | tail -1; fi
$A -s $Q shell input keyevent KEYCODE_WAKEUP
$A -s $Q logcat -c
$A -s $Q shell am force-stop $PK
$A -s $Q shell am start -n $PK/it.rikyr.jarvisxr.JarvisXrActivity "$@" >/dev/null
sleep 2
$A -s $Q shell am broadcast -a com.oculus.vrpowermanager.prox_close >/dev/null
sleep ${ATTESA:-12}
prima=$(MSYS_NO_PATHCONV=1 $A -s $Q shell ls -t /sdcard/Oculus/Screenshots | head -1)
$A -s $Q shell am startservice -n com.oculus.metacam/.capture.CaptureService -a TAKE_SCREENSHOT >/dev/null
sleep 4
ultima=$(MSYS_NO_PATHCONV=1 $A -s $Q shell ls -t /sdcard/Oculus/Screenshots | head -1 | tr -d '\r')
P=$($A -s $Q shell pidof $PK | tr -d '\r')
echo "pid $P  POSE_INVALID $($A -s $Q logcat -d --pid=$P | grep -c POSE_INVALID)  scartati $($A -s $Q logcat -d --pid=$P | grep -c XR_FRAME_DISCARDED)"
$A -s $Q logcat -d | grep -E "JarvisXR|AndroidRuntime" | tail -${RIGHE:-8} | cut -c1-200
[ "$ultima" != "$prima" ] && MSYS_NO_PATHCONV=1 $A -s $Q pull "/sdcard/Oculus/Screenshots/$ultima" "$foto" | tail -1 || echo "nessuna foto nuova"
$A -s $Q shell am broadcast -a com.oculus.vrpowermanager.automation_disable >/dev/null
