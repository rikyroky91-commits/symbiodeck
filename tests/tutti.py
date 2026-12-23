"""Esegue tutti i test tests/test_*.py uno per uno e stampa il riepilogo: python tests/tutti.py (da qualsiasi cartella)."""
import subprocess
import sys
from pathlib import Path

# Su Windows la console è cp1252: senza questo il riepilogo cade al primo carattere che non sa scrivere.
for flusso in (sys.stdout, sys.stderr):
    if hasattr(flusso, "reconfigure"):
        flusso.reconfigure(errors="replace")

CARTELLA = Path(__file__).resolve().parent
# importano moduli che usano le API di Windows (ctypes.windll, percorsi con la lettera del disco): fuori da Windows
# non possono girare, e la CI su Linux li salta invece di darli per falliti (su windows-latest girano tutti)
SOLO_WINDOWS = {"test_abbinamento", "test_configura", "test_custode", "test_ganci", "test_jarvis_riapri",
                "test_jarvis_ultron", "test_mouse_vero", "test_pannello_casa", "test_pannello_gesti",
                "test_playnite", "test_portal_boost", "test_rivatuner", "test_sentinella", "test_visore_ridotta"}
ok = falliti = saltati = 0

for f in sorted(CARTELLA.glob("test_*.py")):
    if sys.platform != "win32" and f.stem in SOLO_WINDOWS:
        print(f"SALTATO {f.stem} (solo Windows)")
        saltati += 1
        continue
    risultato = subprocess.run([sys.executable, str(f)], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", cwd=str(CARTELLA.parent))
    if risultato.returncode == 0:
        print(f"OK {f.stem}")
        ok += 1
    else:
        print(f"FALLITO {f.stem}")
        uscita = (risultato.stderr or risultato.stdout).strip().splitlines()
        for riga in uscita[-10:]:
            print(f"  {riga}")
        falliti += 1

print(f"{ok} ok, {falliti} falliti" + (f", {saltati} saltati (solo Windows)" if saltati else ""))
sys.exit(1 if falliti else 0)
