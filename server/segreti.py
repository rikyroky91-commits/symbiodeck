"""Protezione dei segreti a riposo con Windows DPAPI (più passaggio trasparente da valori in chiaro).

Idea da Mark-LVIII (core/secretstore.py, CC BY-NC 4.0, https://github.com/FatihMakes/Mark-LVIII),
riscritta da zero in italiano per SymbioDeck (GPLv3).

- Su Windows usa `CryptProtectData` / `CryptUnprotectData` legato all'utente Windows e al nome della chiave
  come entropia aggiuntiva: una copia rubata del JSON da un backup/sync non basta a leggere la chiave.
- Fuori da Windows lascia intatto il valore (salvo futura estensione keyring).
- Valori legacy in chiaro vengono letti senza errori e protetti al prossimo salvataggio.
"""
from __future__ import annotations

import base64
import ctypes
import sys
from ctypes import wintypes

PREFISSO_DPAPI = "dpapi1:"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob_da_bytes(dati: bytes) -> tuple[_DATA_BLOB, ctypes.Array]:
    buf = ctypes.create_string_buffer(dati, len(dati))
    return _DATA_BLOB(len(dati), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _bytes_da_blob(blob: _DATA_BLOB) -> bytes:
    if not blob.cbData or not blob.pbData:
        return b""
    return ctypes.string_at(blob.pbData, blob.cbData)


def disponibile() -> bool:
    return sys.platform == "win32"


def e_protetto(valore: str) -> bool:
    return isinstance(valore, str) and valore.startswith(PREFISSO_DPAPI)


def proteggi(valore: str, nome: str) -> str:
    """Restituisce 'dpapi1:<base64>' su Windows; altrimenti il valore invariato."""
    testo = str(valore or "")
    if not testo or e_protetto(testo) or not disponibile():
        return testo
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
        ]
        crypt32.CryptProtectData.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p

        b_in, _ref1 = _blob_da_bytes(testo.encode("utf-8"))
        b_ent, _ref2 = _blob_da_bytes(f"symbiodeck:{nome}".encode("utf-8"))
        b_out = _DATA_BLOB()
        ok = crypt32.CryptProtectData(
            ctypes.byref(b_in), f"SymbioDeck-{nome}", ctypes.byref(b_ent),
            None, None, 0x01, ctypes.byref(b_out)  # CRYPTPROTECT_UI_FORBIDDEN
        )
        if not ok:
            return testo
        try:
            cifrato = _bytes_da_blob(b_out)
        finally:
            kernel32.LocalFree(b_out.pbData)
        return PREFISSO_DPAPI + base64.b64encode(cifrato).decode("ascii")
    except Exception:
        return testo


def svela(valore: str, nome: str) -> str:
    """Decifra 'dpapi1:<base64>'; se è un valore in chiaro lo restituisce invariato; su errore ''."""
    testo = str(valore or "")
    if not testo:
        return ""
    if not e_protetto(testo):
        return testo
    if not disponibile():
        return ""
    try:
        grezzo = base64.b64decode(testo[len(PREFISSO_DPAPI):].encode("ascii"))
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
        ]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p

        b_in, _ref1 = _blob_da_bytes(grezzo)
        b_ent, _ref2 = _blob_da_bytes(f"symbiodeck:{nome}".encode("utf-8"))
        b_out = _DATA_BLOB()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(b_in), None, ctypes.byref(b_ent),
            None, None, 0x01, ctypes.byref(b_out)
        )
        if not ok:
            return ""
        try:
            chiaro = _bytes_da_blob(b_out)
        finally:
            kernel32.LocalFree(b_out.pbData)
        return chiaro.decode("utf-8")
    except Exception:
        return ""
