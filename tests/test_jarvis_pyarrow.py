"""Jarvis non carica pyarrow (server/jarvis/__init__.py): il mimalloc dentro arrow.dll usa lo slot TLS 63 senza
chiederlo, e in Jarvis quello slot è già di un'altra DLL (0xC0000005 in arrow.dll). Se pandas c'è, anche il caso vero:
lo slot 63 occupato come in Jarvis e pandas importato dopo jarvis, senza che arrow.dll entri nel processo.
python tests/test_jarvis_pyarrow.py"""
import importlib.util
import subprocess
import sys
from pathlib import Path

SERVER = str(Path(__file__).resolve().parent.parent / "server")
sys.path.insert(0, SERVER)
import jarvis  # noqa: E402,F401


def test_pyarrow_bloccato():
    assert "pyarrow" in sys.modules and sys.modules["pyarrow"] is None
    try:
        import pyarrow  # noqa: F401
    except ImportError:
        pass
    else:
        raise AssertionError("pyarrow si importa ancora")
    assert importlib.util.find_spec("pyarrow") is None   # chi controlla se c'è (pandas, sklearn) lo vede assente


# lo slot TLS 63 preso da "un'altra DLL" con un valore qualsiasi, come in Jarvis; poi jarvis e la catena di openWakeWord
PROVA_SLOT_63 = r"""
import ctypes, sys
sys.path.insert(0, sys.argv[1])
k = ctypes.WinDLL("kernel32")
k.TlsAlloc.restype = ctypes.c_uint32
k.TlsSetValue.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
k.GetModuleHandleW.restype = ctypes.c_void_p
while True:
    i = k.TlsAlloc()
    if i >= 63 or i == 0xFFFFFFFF:
        break
dati = ctypes.create_string_buffer(64)
if i == 63:
    k.TlsSetValue(63, ctypes.addressof(dati))
import jarvis
import pandas as pd
assert list(pd.Series(["hey", "jarvis"]).str.upper()) == ["HEY", "JARVIS"]
print("arrow" if k.GetModuleHandleW("arrow.dll") else "senza arrow")
"""


def test_con_lo_slot_63_occupato_arrow_non_entra():
    if sys.platform != "win32" or importlib.util.find_spec("pandas") is None:
        print("  (saltato: serve Windows con pandas)")
        return
    r = subprocess.run([sys.executable, "-c", PROVA_SLOT_63, SERVER], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    assert r.stdout.strip() == "senza arrow", r.stdout


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
