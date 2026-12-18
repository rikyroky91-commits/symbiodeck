"""Pannello nato con i ganci globali bloccati (2026-12-18, server/ganci.py): il figlio è protetto e non si rilancia,
il codice di uscita arriva intero al guardiano (anche quello dell'heap corrotto), RivaTuner non entra, il figlio muore
con il lanciatore ma i programmi che avvia (Jarvis, adb) sopravvivono. Solo Windows: python tests/test_ganci.py"""
import ctypes
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent / "server"
sys.path.insert(0, str(SERVER))
import ganci  # noqa: E402

PY = sys.executable


def _figlio(codice_python):
    """Esegue codice_python in un Python nato protetto; ritorna il codice di uscita."""
    return ganci.rilancia_protetto([PY, "-c", f"import sys; sys.path.insert(0, {str(SERVER)!r}); {codice_python}"],
                                   attesa=60000)


def _vivo(pid):
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = ctypes.c_void_p
    h = k32.OpenProcess(0x1000 | 0x00100000, False, pid)    # QUERY_LIMITED_INFORMATION | SYNCHRONIZE
    if not h:
        return False
    try:
        return k32.WaitForSingleObject(ctypes.c_void_p(h), 0) == 0x102     # WAIT_TIMEOUT: ancora vivo
    finally:
        k32.CloseHandle(ctypes.c_void_p(h))


def _aspetta_file(p, secondi=20):
    fine = time.time() + secondi
    while time.time() < fine:
        if p.exists() and p.read_text().strip():
            return p.read_text().strip()
        time.sleep(0.1)
    raise AssertionError(f"{p} non scritto")


def test_codice_con_segno():
    assert ganci.codice_con_segno(0) == 0
    assert ganci.codice_con_segno(0xC0000374) == -1073740940     # heap corrotto, come nel log del guardiano
    assert ganci.codice_con_segno(0xFFFFFFFF) == -1              # Stop-Process
    assert ganci.codice_con_segno(-1) == -1


def test_questo_processo_non_e_protetto_e_rilancerebbe():
    assert not ganci.ganci_bloccati()
    assert ganci.deve_rilanciare()


def test_figlio_protetto_e_codici_di_uscita():
    # nel figlio la protezione c'è dalla nascita, non si rilancia di nuovo e la variabile del figlio è impostata
    assert _figlio("import ganci, os; os._exit(7 if ganci.ganci_bloccati() and not ganci.deve_rilanciare()"
                   " and os.environ.get(ganci.VARIABILE_FIGLIO) else 1)") == 7
    assert ganci.VARIABILE_FIGLIO not in os.environ, "la variabile del figlio non resta nel lanciatore"
    assert _figlio("import os; os._exit(-1073740940)") == -1073740940
    assert _figlio("import os; os._exit(0)") == 0
    assert _figlio("import ganci, os; ok, t = ganci.blocca_ganci_globali(); "
                   "os._exit(0 if ok and 'dalla nascita' in t else 1)") == 0


# un Python che crea una finestra e smaltisce i messaggi: è il momento in cui il gancio CBT di RivaTuner entra.
# Esce con 9 se dentro c'è una DLL di ganci.
FINESTRA = (
    "import ctypes, time, ctypes.wintypes as wt, ganci, os; u = ctypes.windll.user32; "
    "u.CreateWindowExW.restype = wt.HWND; "
    "u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD] + [ctypes.c_int] * 4 "
    "+ [wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]; "
    "h = u.CreateWindowExW(0, 'STATIC', 'prova ganci', 0x10000000, 0, 0, 40, 40, None, None, None, None); "
    "m = wt.MSG(); fine = time.time() + 4\n"
    "while time.time() < fine:\n"
    "    while u.PeekMessageW(ctypes.byref(m), None, 0, 0, 1): u.DispatchMessageW(ctypes.byref(m))\n"
    "    time.sleep(0.02)\n"
    "os._exit(9 if ganci.dll_ganci() else 0)")


def test_rivatuner_non_entra():
    """Provato il 2026-12-18 con RTSS acceso: il Python normale con una finestra si prende RTSSHooks64.dll (il
    pannello, avviato da wscript, l'ha già alla prima riga), quello nato protetto no."""
    normale = subprocess.run([PY, "-c", f"import sys; sys.path.insert(0, {str(SERVER)!r}); {FINESTRA}"]).returncode
    if normale != 9:
        print("  (RivaTuner spento o con Python escluso: provo solo che il figlio protetto non ha DLL di ganci)")
    assert _figlio(FINESTRA) == 0, "DLL di ganci nel figlio protetto"


def test_figlio_muore_col_lanciatore_ma_i_suoi_programmi_no():
    cartella = Path(tempfile.mkdtemp(prefix="test-ganci-"))
    pid_figlio, pid_nipote = cartella / "figlio.txt", cartella / "nipote.txt"
    nipote = f"import subprocess, sys, os, time; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); " \
             f"open({str(pid_nipote)!r}, 'w').write(str(p.pid)); open({str(pid_figlio)!r}, 'w').write(str(os.getpid())); " \
             f"time.sleep(60)"
    lanciatore = subprocess.Popen([PY, "-c", f"import sys; sys.path.insert(0, {str(SERVER)!r}); import ganci, os; "
                                   f"os._exit(ganci.rilancia_protetto([sys.executable, '-c', {nipote!r}]))"])
    try:
        figlio = int(_aspetta_file(pid_figlio))
        nip = int(_aspetta_file(pid_nipote))
        assert _vivo(figlio) and _vivo(nip)
        lanciatore.kill()                       # come Stop-Process sul processo del guardiano
        lanciatore.wait(10)
        fine = time.time() + 10
        while _vivo(figlio) and time.time() < fine:
            time.sleep(0.1)
        assert not _vivo(figlio), "il pannello protetto è rimasto orfano"
        assert _vivo(nip), "un programma avviato dal pannello (es. Jarvis) è morto con lui"
    finally:
        for p in (pid_figlio, pid_nipote):
            try:
                os.kill(int(p.read_text()), 9)
            except (OSError, ValueError):
                pass
        if lanciatore.poll() is None:
            lanciatore.kill()


def test_pannello_ha_il_lanciatore():
    testo = (SERVER / "pannello.py").read_text(encoding="utf-8")
    inizio = testo.index("ganci.deve_rilanciare()")
    assert inizio < testo.index("import abitudini"), "il rilancio va fatto prima di caricare il resto del pannello"
    assert "--collegamenti" in testo[inizio - 400:inizio]


if __name__ == "__main__":
    test_codice_con_segno()
    test_questo_processo_non_e_protetto_e_rilancerebbe()
    test_figlio_protetto_e_codici_di_uscita()
    test_rivatuner_non_entra()
    test_figlio_muore_col_lanciatore_ma_i_suoi_programmi_no()
    test_pannello_ha_il_lanciatore()
    print("ok")
