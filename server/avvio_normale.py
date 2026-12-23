"""Aprire app e file con i privilegi normali dell'utente anche quando il pannello gira da amministratore (2026-12-23).

Dal 2026-12-20 il pannello è elevato perché le mani di Holo Desk devono poter toccare anche le app elevate. Però tutto
quello che un processo elevato apre nasce elevato: un gioco, il browser o Jarvis avviati dal tablet avevano i
privilegi di amministratore. Qui si parte invece con il token di Esplora risorse (la sessione normale dell'utente),
la strada consigliata da Microsoft (CreateProcessWithTokenW). Senza privilegi elevati non cambia niente.

    python avvio_normale.py <file, app o indirizzo>     (usato da apri(): lo apre e basta)
"""
import ctypes
import os
import subprocess
import sys
from ctypes import wintypes as wt

SENZA_FINESTRA = 0x08000000


def elevato():
    """True se questo processo gira da amministratore."""
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


class _STARTUPINFO(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
                ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
                ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
                ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE),
                ("hStdError", wt.HANDLE)]


class _PROCESSINFO(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]


class Processo:
    """Il minimo di subprocess.Popen che serve al custode di Jarvis: pid e wait()."""

    def __init__(self, k32, maniglia, pid):
        self._k32, self._h, self.pid = k32, maniglia, pid

    def wait(self):
        codice = wt.DWORD(0)
        self._k32.WaitForSingleObject(self._h, 0xFFFFFFFF)
        self._k32.GetExitCodeProcess(self._h, ctypes.byref(codice))
        self.chiudi()
        return codice.value

    def chiudi(self):
        if self._h:
            self._k32.CloseHandle(self._h)
            self._h = None


def _avvia_con_token_shell(argomenti, cwd=None):
    """Avvia un programma con il token di Esplora risorse. OSError se Windows non lo permette."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    u32.GetShellWindow.restype = wt.HWND
    u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    k32.OpenProcess.restype = wt.HANDLE
    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    adv.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
    adv.DuplicateTokenEx.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                     ctypes.POINTER(wt.HANDLE)]
    adv.CreateProcessWithTokenW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPCWSTR, wt.LPWSTR, wt.DWORD, ctypes.c_void_p,
                                            wt.LPCWSTR, ctypes.POINTER(_STARTUPINFO), ctypes.POINTER(_PROCESSINFO)]

    def errore():
        return ctypes.WinError(ctypes.get_last_error())

    finestra = u32.GetShellWindow()
    pid = wt.DWORD(0)
    if finestra:
        u32.GetWindowThreadProcessId(finestra, ctypes.byref(pid))
    if not pid.value:
        raise OSError("Esplora risorse non è acceso")
    hp = k32.OpenProcess(0x1000, False, pid.value)            # PROCESS_QUERY_LIMITED_INFORMATION
    if not hp:
        raise errore()
    token, copia = wt.HANDLE(), wt.HANDLE()
    try:
        if not adv.OpenProcessToken(hp, 0x0002, ctypes.byref(token)):                  # TOKEN_DUPLICATE
            raise errore()
        # QUERY | DUPLICATE | ASSIGN_PRIMARY | ADJUST_DEFAULT | ADJUST_SESSIONID
        if not adv.DuplicateTokenEx(token, 0x018B, None, 2, 1, ctypes.byref(copia)):
            raise errore()
        si, pi = _STARTUPINFO(), _PROCESSINFO()
        si.cb = ctypes.sizeof(si)
        riga = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(a) for a in argomenti]))
        if not adv.CreateProcessWithTokenW(copia, 0, None, riga, SENZA_FINESTRA, None,
                                           str(cwd) if cwd else None, ctypes.byref(si), ctypes.byref(pi)):
            raise errore()
        k32.CloseHandle(pi.hThread)
        return Processo(k32, pi.hProcess, pi.dwProcessId)
    finally:
        for h in (token, copia, wt.HANDLE(hp)):
            if h.value:
                k32.CloseHandle(h)


def apri(target):
    """Come os.startfile, ma l'app non eredita i privilegi di amministratore del pannello."""
    target = str(target)
    if not elevato():
        os.startfile(target)  # noqa: S606
        return
    try:
        _avvia_con_token_shell([sys.executable, os.path.abspath(__file__), target]).chiudi()
    except OSError:
        # explorer.exe passa la richiesta all'Esplora risorse già acceso, che non è elevato
        subprocess.Popen(["explorer.exe", target], close_fds=True)


def avvia(argomenti, cwd=None, avviso=None, **altro):
    """Come subprocess.Popen (senza finestra), ma senza privilegi di amministratore. Se Windows non lo permette parte
    lo stesso, elevato come prima, e `avviso(testo)` lo dice."""
    if elevato():
        try:
            return _avvia_con_token_shell(argomenti, cwd)
        except OSError as e:
            if avviso:
                avviso(f"avvio senza privilegi non riuscito ({e}): parte da amministratore")
    return subprocess.Popen(argomenti, cwd=cwd, creationflags=SENZA_FINESTRA, **altro)


if __name__ == "__main__":
    os.startfile(sys.argv[1])  # noqa: S606
