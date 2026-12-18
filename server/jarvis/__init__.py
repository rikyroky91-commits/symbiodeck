"""Jarvis: comandi vocali per il PC (vedi LEGGIMI.md, sezione "Jarvis")."""
import sys

# pyarrow fuori da Jarvis (2026-12-18). Ce lo porterebbe openWakeWord: openwakeword -> sklearn -> pandas 3 -> pyarrow.
# Il mimalloc dentro pyarrow 24 (arrow.dll) usa lo slot TLS 63 del thread senza chiederlo a Windows: in Jarvis, con
# più di 300 DLL, quello slot è già di un'altra DLL, e mimalloc legge (e scrive) i suoi dati. Si vedeva come
# 0xC0000005 in arrow.dll al caricamento (l'eccezione la ferma Windows, ma lascia un dump) e di nuovo all'uscita, dove
# invece il processo cade. Jarvis pyarrow non lo usa; pandas e sklearn senza pyarrow vanno lo stesso. Se qualcuno l'ha
# già importato non si tocca. Vedi il LEGGIMI, «Jarvis che cadeva dentro pyarrow».
sys.modules.setdefault("pyarrow", None)
