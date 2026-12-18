"""Niente ganci globali di altri programmi dentro il pannello (2026-12-18).

Il 2026-12-18 alle 21:30 il pannello è caduto con 0xC0000374 (heap corrotto, codice -1073740940 nel log). Nel dump
(%LOCALAPPDATA%\\CrashDumps\\python3.11.exe.4688.dmp) il thread che cade sta dentro RTSSHooks64.dll, il gancio
CBT di RivaTuner (RTSSCBTProc): Windows lo carica in ogni programma con una finestra, quindi anche nel pannello, che
ne ha due invisibili (spegnimento/sospensione e mouse vero) più la dock. Dentro RTSSCBTProc RivaTuner libera memoria
(GetModuleHandleA -> RtlFreeHeap) e lì Windows trova l'heap rotto e chiude il processo.

Al pannello i ganci di RivaTuner non servono (gli FPS li legge dalla memoria condivisa, vedi rivatuner.py). Windows
ha una protezione che spegne i punti di estensione "vecchi" (ganci globali SetWindowsHookEx, AppInit_DLLs, IME
vecchi, LSP di Winsock): DisableExtensionPoints, la stessa che Edge e Chrome usano per non farsi iniettare DLL.
Provato il 2026-12-18 con RTSS acceso: in un Python normale RTSSHooks64.dll c'è già alla prima riga di codice,
quindi accenderla da dentro arriva tardi; un Python nato con la protezione accesa invece non la carica mai.
Per questo `pannello.py`, lanciato dal guardiano, fa da lanciatore: rilancia se stesso con la protezione accesa
fin dalla nascita (rilancia_protetto), aspetta il figlio e ne restituisce il codice di uscita al guardiano. Il
figlio è in un job object che lo chiude se il lanciatore viene terminato; i programmi che il pannello avvia
(Jarvis, adb...) escono dal job da soli e sopravvivono come prima.
Non servono i permessi di amministratore e non tocca gli altri programmi.
"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess

PROCESS_EXTENSION_POINT_DISABLE_POLICY = 6      # valore di PROCESS_MITIGATION_POLICY
PROC_THREAD_ATTRIBUTE_MITIGATION_POLICY = 0x00020007
EXTENSION_POINT_DISABLE_ALWAYS_ON = 1 << 32     # PROCESS_CREATION_MITIGATION_POLICY_EXTENSION_POINT_DISABLE_ALWAYS_ON
EXTENDED_STARTUPINFO_PRESENT, CREATE_SUSPENDED = 0x00080000, 0x00000004
JOB_KILL_ON_JOB_CLOSE, JOB_SILENT_BREAKAWAY_OK = 0x2000, 0x1000
VARIABILE_FIGLIO = "PANNELLO_PROTETTO"          # nel figlio: niente secondo rilancio, anche se il controllo sbaglia
# DLL di ganci noti: se dopo l'avvio sono comunque nel processo, il pannello lo scrive nel log
DLL_GANCI = ("RTSSHooks64.dll", "RTSSHooks.dll")
ultimo_errore = None                            # perché l'ultimo rilancio non è riuscito (il pannello lo scrive)


class _POLITICA(ctypes.Structure):
    # PROCESS_MITIGATION_EXTENSION_POINT_DISABLE_POLICY: un DWORD di flag, il bit 0 è DisableExtensionPoints
    _fields_ = [("Flags", wt.DWORD)]


class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
                ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
                ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
                ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE),
                ("hStdError", wt.HANDLE)]


class _STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", _STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class _PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD),
                ("dwThreadId", wt.DWORD)]


class _LIMITI_BASE(ctypes.Structure):       # JOBOBJECT_BASIC_LIMIT_INFORMATION
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD)]


class _LIMITI(ctypes.Structure):            # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("BasicLimitInformation", _LIMITI_BASE), ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _kernel32():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.SetProcessMitigationPolicy.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
    k32.SetProcessMitigationPolicy.restype = wt.BOOL
    k32.GetProcessMitigationPolicy.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
    k32.GetProcessMitigationPolicy.restype = wt.BOOL
    k32.GetCurrentProcess.restype = wt.HANDLE
    k32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
    k32.GetModuleHandleW.restype = wt.HMODULE
    k32.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wt.DWORD, wt.DWORD,
                                                      ctypes.POINTER(ctypes.c_size_t)]
    k32.InitializeProcThreadAttributeList.restype = wt.BOOL
    k32.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                                              ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
    k32.UpdateProcThreadAttribute.restype = wt.BOOL
    k32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    k32.DeleteProcThreadAttributeList.restype = None
    k32.CreateProcessW.argtypes = [wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL, wt.DWORD,
                                   ctypes.c_void_p, wt.LPCWSTR, ctypes.c_void_p,
                                   ctypes.POINTER(_PROCESS_INFORMATION)]
    k32.CreateProcessW.restype = wt.BOOL
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wt.LPCWSTR]
    k32.CreateJobObjectW.restype = wt.HANDLE
    k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
    k32.SetInformationJobObject.restype = wt.BOOL
    k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
    k32.AssignProcessToJobObject.restype = wt.BOOL
    k32.ResumeThread.argtypes = [wt.HANDLE]
    k32.ResumeThread.restype = wt.DWORD
    k32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
    k32.TerminateProcess.restype = wt.BOOL
    k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    k32.WaitForSingleObject.restype = wt.DWORD
    k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    k32.GetExitCodeProcess.restype = wt.BOOL
    k32.CloseHandle.argtypes = [wt.HANDLE]
    k32.CloseHandle.restype = wt.BOOL
    return k32


def codice_con_segno(codice):
    """Il codice di uscita di Windows (DWORD) come intero con segno, quello che os._exit accetta:
    0xC0000374 -> -1073740940, come lo scrive il guardiano nel log."""
    codice &= 0xFFFFFFFF
    return codice - (1 << 32) if codice >= 1 << 31 else codice


def deve_rilanciare():
    """True nel processo lanciato dal guardiano, False nel figlio già protetto (o fuori da Windows)."""
    if os.name != "nt" or os.environ.get(VARIABILE_FIGLIO):
        return False
    try:
        return not ganci_bloccati()
    except (AttributeError, OSError):
        return False


def rilancia_protetto(comando, attesa=0xFFFFFFFF):
    """Avvia [comando] (lista di argomenti) con i ganci globali bloccati dalla nascita, aspetta che finisca e
    ritorna il suo codice di uscita con segno. None se non si è potuto avviare (motivo in ultimo_errore): allora
    il chiamante va avanti da solo, senza protezione dalla nascita."""
    global ultimo_errore
    k32 = _kernel32()
    n = ctypes.c_size_t(0)
    k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(n))
    lista = (ctypes.c_byte * n.value)()
    if not k32.InitializeProcThreadAttributeList(lista, 1, 0, ctypes.byref(n)):
        ultimo_errore = f"InitializeProcThreadAttributeList, errore {ctypes.get_last_error()}"
        return None
    job = pi = None
    try:
        politica = ctypes.c_uint64(EXTENSION_POINT_DISABLE_ALWAYS_ON)
        if not k32.UpdateProcThreadAttribute(lista, 0, PROC_THREAD_ATTRIBUTE_MITIGATION_POLICY,
                                             ctypes.byref(politica), ctypes.sizeof(politica), None, None):
            ultimo_errore = f"UpdateProcThreadAttribute, errore {ctypes.get_last_error()}"
            return None
        si = _STARTUPINFOEXW()
        si.StartupInfo.cb = ctypes.sizeof(si)
        si.lpAttributeList = ctypes.addressof(lista)
        pi = _PROCESS_INFORMATION()
        riga = ctypes.create_unicode_buffer(subprocess.list2cmdline(comando))
        os.environ[VARIABILE_FIGLIO] = "1"      # il figlio eredita l'ambiente del lanciatore
        try:
            if not k32.CreateProcessW(None, riga, None, None, False, EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED,
                                      None, None, ctypes.byref(si), ctypes.byref(pi)):
                ultimo_errore = f"CreateProcess, errore {ctypes.get_last_error()}"
                pi = None
                return None
        finally:
            os.environ.pop(VARIABILE_FIGLIO, None)
        # il figlio muore con il lanciatore (Stop-Process sul lanciatore non lascia un pannello orfano sulla
        # porta); i suoi figli, con SILENT_BREAKAWAY_OK, restano fuori dal job e sopravvivono
        job = k32.CreateJobObjectW(None, None)
        if job:
            limiti = _LIMITI()
            limiti.BasicLimitInformation.LimitFlags = JOB_KILL_ON_JOB_CLOSE | JOB_SILENT_BREAKAWAY_OK
            if not (k32.SetInformationJobObject(job, 9, ctypes.byref(limiti), ctypes.sizeof(limiti))  # Extended
                    and k32.AssignProcessToJobObject(job, pi.hProcess)):
                ultimo_errore = f"job object non applicato, errore {ctypes.get_last_error()}"
        k32.ResumeThread(pi.hThread)
        if k32.WaitForSingleObject(pi.hProcess, attesa) != 0:      # WAIT_OBJECT_0
            k32.TerminateProcess(pi.hProcess, 1)
            k32.WaitForSingleObject(pi.hProcess, 5000)
        codice = wt.DWORD()
        k32.GetExitCodeProcess(pi.hProcess, ctypes.byref(codice))
        return codice_con_segno(codice.value)
    finally:
        k32.DeleteProcThreadAttributeList(lista)
        if pi is not None:
            k32.CloseHandle(pi.hThread)
            k32.CloseHandle(pi.hProcess)
        if job:
            k32.CloseHandle(job)


def ganci_bloccati():
    """True se Windows non carica più ganci globali in questo processo."""
    k32 = _kernel32()
    p = _POLITICA()
    if not k32.GetProcessMitigationPolicy(k32.GetCurrentProcess(), PROCESS_EXTENSION_POINT_DISABLE_POLICY,
                                          ctypes.byref(p), ctypes.sizeof(p)):
        return False
    return bool(p.Flags & 1)


def blocca_ganci_globali():
    """Accende la protezione da dentro (se il processo non è nato già protetto); ritorna (riuscito, testo per il
    log). Da dentro vale solo per le DLL che arrivano dopo: una già caricata resta dov'è."""
    try:
        if ganci_bloccati():
            gia = dll_ganci()
            return True, "ganci globali bloccati dalla nascita del processo" + (
                "; eppure già caricati: " + ", ".join(gia) if gia else "")
        k32 = _kernel32()
        p = _POLITICA(1)
        if not k32.SetProcessMitigationPolicy(PROCESS_EXTENSION_POINT_DISABLE_POLICY, ctypes.byref(p),
                                              ctypes.sizeof(p)):
            return False, f"ganci globali non bloccati (errore {ctypes.get_last_error()})"
        gia = dll_ganci()
        testo = "ganci globali bloccati solo da adesso" + (f" (rilancio protetto non riuscito: {ultimo_errore})"
                                                           if ultimo_errore else "")
        if gia:
            testo += "; già caricati prima: " + ", ".join(gia)
        return ganci_bloccati(), testo
    except (AttributeError, OSError) as e:      # Windows troppo vecchio o fuori da Windows
        return False, f"ganci globali non bloccati: {e!r}"


def dll_ganci():
    """Le DLL di ganci note già caricate in questo processo."""
    k32 = _kernel32()
    return [n for n in DLL_GANCI if k32.GetModuleHandleW(n)]
