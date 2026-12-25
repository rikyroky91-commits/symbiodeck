"""Gestione affidabile delle webcam del PC (enumerazione per nome, cattura veloce PyAV/MSMF/DSHOW e controlli salute).

Idea da Mark-LVIII (core/cameras.py, CC BY-NC 4.0, https://github.com/FatihMakes/Mark-LVIII),
riscritta da zero in italiano per SymbioDeck (GPLv3).

Perché per nome e non per indice:
- OpenCV numera le webcam con interi instabili quando si collega una camera virtuale o si cambia porta USB.
- Su questo PC `Depstech webcam` convive con 7 webcam virtuali (Quest, OBS, NVIDIA Broadcast, GoPro).
- Ordine di apertura misurato su Windows (1280×720):
  1. **PyAV (`av`) DirectShow per nome (`video=<nome>`) con MJPG**: 0,73 s all'apertura, **31,3 fps** reali
     (funziona anche quando `opencv-python-headless` non include MSMF o non apre per indice!).
  2. **OpenCV Media Foundation (`CAP_MSMF`) per nome** con `OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS=0`.
  3. **OpenCV DirectShow / V4L2 fallback**.
- Quando non c'è una preferenza salvata, le webcam presenti nella lista Media Foundation (fisiche) vengono
  provate prima di quelle solo virtuali.
- Una virtuale non si prova mai da sola se ce n'è una fisica, e prima di aprirla qui dentro la si apre in un processo a
  parte: «Camera (NVIDIA Broadcast)» fa cadere avdevice con 0xC0000005, e il 2026-12-25 si è portata dietro il pannello.
- Al buio (stanza con la luce spenta, luminosità media 20 su 255) la webcam fisica va usata lo stesso: le mani si vedono.
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
import uuid
from pathlib import Path

os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")

DIFF_FERMA = 0.05       # variazione media minima tra due frame di una camera viva
SECONDI_FERMA = 2.5     # immagine identica oltre questo tempo = camera bloccata
SECONDI_SALTA = 30.0    # tempo di esclusione dopo un errore/blocco
PAZIENZA_PREF = 4.0     # secondi di attesa se la camera preferita è momentaneamente occupata
LUCE_POCA = 45.0        # luminosità media (0-255) sotto cui si avvisa: le mani si seguono, ma peggio
PROVA_VIRTUALE_S = 10.0 # quanto può durare la prova a parte di una webcam virtuale
RISCALDAMENTO = 3.0     # secondi massimi per il primo frame di Media Foundation

_blocco = threading.Lock()


class _CatturaPyAV:
    """Wrapper compatibile con read()/isOpened()/release() basato su PyAV (FFmpeg DirectShow MJPG)."""

    def __init__(self, nome: str, richiesta: tuple[int, int, int] = (1280, 720, 30)):
        import av
        self._nome = nome
        self._container = None
        self._iter = None
        self._aperta = False
        tentativi = [
            {"input_format": "mjpeg", "video_size": f"{richiesta[0]}x{richiesta[1]}", "framerate": str(richiesta[2])},
            {"video_size": f"{richiesta[0]}x{richiesta[1]}", "framerate": str(richiesta[2])},
            {},
        ]
        for opt in tentativi:
            try:
                cont = av.open(f"video={nome}", format="dshow", options=opt, timeout=(3.0, 2.0))
                stream = cont.streams.video[0]
                stream.thread_type = "AUTO"
                self._container = cont
                self._iter = cont.decode(video=0)
                self._aperta = True
                break
            except Exception:
                continue

    def isOpened(self) -> bool:
        return self._aperta and self._container is not None

    def read(self):
        if not self.isOpened():
            return False, None
        try:
            frame = next(self._iter)
            arr = frame.to_ndarray(format="bgr24")
            return True, arr
        except Exception:
            return False, None

    def release(self) -> None:
        self._aperta = False
        if self._container is not None:
            try:
                self._container.close()
            except Exception:
                pass
        self._container = None
        self._iter = None


def _nomi_directshow() -> list[str] | None:
    """Nomi delle webcam nell'ordine DirectShow (stesso indice di cv2.CAP_DSHOW)."""
    if sys.platform != "win32":
        return None
    try:
        import comtypes
        import comtypes.client
        from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
        from comtypes.automation import VARIANT
        from comtypes.persist import IPropertyBag
        from ctypes import POINTER, byref, c_ulong, c_void_p
    except Exception:
        return None

    class _IMoniker(IUnknown):
        _iid_ = GUID("{0000000F-0000-0000-C000-000000000046}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetClassID", (["out"], POINTER(GUID), "pClassID")),
            COMMETHOD([], HRESULT, "IsDirty"),
            COMMETHOD([], HRESULT, "Load", (["in"], c_void_p, "pStm")),
            COMMETHOD([], HRESULT, "Save", (["in"], c_void_p, "pStm"), (["in"], c_ulong, "fClearDirty")),
            COMMETHOD([], HRESULT, "GetSizeMax", (["out"], c_void_p, "pcbSize")),
            COMMETHOD([], HRESULT, "BindToObject", (["in"], c_void_p, "pbc"), (["in"], c_void_p, "pmkToLeft"),
                      (["in"], POINTER(GUID), "riidResult"), (["out"], POINTER(c_void_p), "ppvResult")),
            COMMETHOD([], HRESULT, "BindToStorage", (["in"], c_void_p, "pbc"), (["in"], c_void_p, "pmkToLeft"),
                      (["in"], POINTER(GUID), "riid"), (["out"], POINTER(POINTER(IPropertyBag)), "ppvObj")),
        ]

    class _IEnumMoniker(IUnknown):
        _iid_ = GUID("{00000102-0000-0000-C000-000000000046}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Next", (["in"], c_ulong, "celt"),
                      (["out"], POINTER(POINTER(_IMoniker)), "rgelt"),
                      (["out"], POINTER(c_ulong), "pceltFetched")),
        ]

    class _ICreateDevEnum(IUnknown):
        _iid_ = GUID("{29840822-5B84-11D0-BD3B-00A0C911CE86}")
        _methods_ = [
            COMMETHOD([], HRESULT, "CreateClassEnumerator", (["in"], POINTER(GUID), "clsidDeviceClass"),
                      (["out"], POINTER(POINTER(_IEnumMoniker)), "ppEnumMoniker"),
                      (["in"], c_ulong, "dwFlags")),
        ]

    nomi: list[str] = []
    try:
        comtypes.CoInitialize()
    except OSError:
        pass
    try:
        enumeratore = comtypes.client.CreateObject(
            GUID("{62BE5D10-60EB-11d0-BD3B-00A0C911CE86}"), interface=_ICreateDevEnum
        )
        cat_video = GUID("{860BB310-5D01-11d0-BD3B-00A0C911CE86}")
        elenco = enumeratore.CreateClassEnumerator(byref(cat_video), 0)
        if not elenco:
            return []
        while True:
            try:
                moniker, letti = elenco.Next(1)
            except Exception:
                break
            if not letti or not moniker:
                break
            nome = ""
            try:
                bag = moniker.BindToStorage(None, None, byref(IPropertyBag._iid_))
                nome = str(bag.Read("FriendlyName", VARIANT(), None) or "")
            except Exception:
                pass
            nomi.append(nome.strip())
        return nomi
    except Exception:
        return None


def _nomi_media_foundation() -> list[str] | None:
    """Nomi delle webcam fisiche nell'ordine Media Foundation (esclude virtuali solo-DirectShow)."""
    if sys.platform != "win32":
        return None
    from ctypes import HRESULT, POINTER, WINFUNCTYPE, byref, c_uint32, c_void_p, c_wchar_p

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", ctypes.c_uint32),
            ("Data2", ctypes.c_uint16),
            ("Data3", ctypes.c_uint16),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    def _guid(testo: str) -> _GUID:
        u = uuid.UUID(testo)
        g = _GUID()
        g.Data1, g.Data2, g.Data3 = u.fields[0], u.fields[1], u.fields[2]
        g.Data4[:] = list(u.bytes[8:])
        return g

    def _metodo(obj, idx: int, *argtypes):
        tabella = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
        return WINFUNCTYPE(HRESULT, c_void_p, *argtypes)(tabella[idx])

    tipo_sorgente = "c60ac5fe-252a-478f-a0ef-bc8fa5f7cad3"
    cattura_video = "8ac3587a-4ae7-42d8-99e0-0a6013eef90f"
    nome_amichevole = "60d0e559-52f8-4fa2-bbce-acdb34a8ec01"
    try:
        mfplat = ctypes.WinDLL("mfplat")
        mf = ctypes.WinDLL("mf")
        ole = ctypes.WinDLL("ole32")
        if mfplat.MFStartup(0x00020070, 0) < 0:
            return None
        attr = c_void_p()
        if mfplat.MFCreateAttributes(byref(attr), 1) < 0 or not attr:
            return None
        nomi: list[str] = []
        try:
            _metodo(attr, 24, POINTER(_GUID), POINTER(_GUID))(
                attr, byref(_guid(tipo_sorgente)), byref(_guid(cattura_video))
            )
            dispositivi, conteggio = POINTER(c_void_p)(), c_uint32()
            if mf.MFEnumDeviceSources(attr, byref(dispositivi), byref(conteggio)) < 0:
                return None
            for i in range(conteggio.value):
                disp = dispositivi[i]
                testo, lung = c_wchar_p(), c_uint32()
                try:
                    _metodo(disp, 13, POINTER(_GUID), POINTER(c_wchar_p), POINTER(c_uint32))(
                        disp, byref(_guid(nome_amichevole)), byref(testo), byref(lung)
                    )
                    nomi.append(str(testo.value or "").strip())
                    ole.CoTaskMemFree(testo)
                except OSError:
                    nomi.append("")
                _metodo(disp, 2)(disp)
            ole.CoTaskMemFree(dispositivi)
        finally:
            _metodo(attr, 2)(attr)
        return nomi
    except OSError:
        return None


def _webcam_v4l(radice: Path = Path("/sys/class/video4linux")) -> list[dict] | None:
    if not radice.is_dir():
        return None
    uscita: list[dict] = []
    for nodo in radice.glob("video*"):
        try:
            n = int(nodo.name[5:])
        except ValueError:
            continue
        try:
            if (nodo / "index").read_text().strip() not in ("", "0"):
                continue
        except OSError:
            pass
        try:
            nome = (nodo / "name").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            nome = ""
        uscita.append({"indice": n, "nome": nome or f"Webcam {n + 1}", "fisica": True})
    return sorted(uscita, key=lambda c: c["indice"])


def backend_predefinito() -> int:
    import cv2
    if sys.platform == "win32":
        return cv2.CAP_DSHOW
    if sys.platform.startswith("linux"):
        return getattr(cv2, "CAP_V4L2", cv2.CAP_ANY)
    return cv2.CAP_ANY


def _dividi_duplicato(nome: str) -> tuple[str, int]:
    base, occ = nome, 1
    if nome.endswith(")") and " (" in nome:
        testa, _, coda = nome.rpartition(" (")
        if coda[:-1].isdigit():
            base, occ = testa, max(1, int(coda[:-1]))
    return base, occ


def apri_pyav(nome: str, richiesta: tuple[int, int, int] = (1280, 720, 30)):
    """Apre la webcam DirectShow per nome usando PyAV (MJPG ad alto fps su Windows)."""
    if sys.platform != "win32" or not nome:
        return None
    base, _occ = _dividi_duplicato(nome)
    try:
        cap = _CatturaPyAV(base, richiesta)
        if cap.isOpened():
            return cap
    except Exception:
        pass
    return None


def apri_indice(indice: int, richiesta: tuple[int, int, int] | None = None):
    import cv2
    cap = cv2.VideoCapture(int(indice), backend_predefinito())
    if not cap.isOpened():
        cap.release()
        return None
    if richiesta:
        try:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(richiesta[0]))
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(richiesta[1]))
            cap.set(cv2.CAP_PROP_FPS, int(richiesta[2]))
        except Exception:
            pass
    return cap


def apri_veloce(indice: int, richiesta: tuple[int, int, int] | None = None):
    """Apre la webcam indicata nel modo più veloce disponibile (PyAV per nome, poi MSMF per nome)."""
    if sys.platform != "win32":
        return None
    want = richiesta or (1280, 720, 30)
    cams = elenca_webcam()
    nome = next((c["nome"] for c in cams if c["indice"] == int(indice)), "")
    # 1) PyAV DirectShow MJPG (31 fps misurati sulla Depstech webcam)
    if nome:
        cap = apri_pyav(nome, want)
        if cap is not None:
            return cap
    # 2) OpenCV Media Foundation per nome
    import cv2
    mf = _nomi_media_foundation()
    if not mf or not nome:
        return None
    base, occ = _dividi_duplicato(nome)
    trovate = [i for i, n in enumerate(mf) if n == base]
    if len(trovate) < occ:
        return None
    parametri = [
        cv2.CAP_PROP_FRAME_WIDTH, int(want[0]),
        cv2.CAP_PROP_FRAME_HEIGHT, int(want[1]),
        cv2.CAP_PROP_FPS, int(want[2]),
    ]
    try:
        cap = cv2.VideoCapture(trovate[occ - 1], cv2.CAP_MSMF, parametri)
    except Exception:
        return None
    if not cap.isOpened():
        cap.release()
        return None
    scadenza = time.monotonic() + RISCALDAMENTO
    while time.monotonic() < scadenza:
        try:
            ok, frame = cap.read()
        except Exception:
            ok, frame = False, None
        if ok and frame is not None:
            return cap
        time.sleep(0.05)
    cap.release()
    return None


def _numerate(massimo: int = 6) -> list[dict]:
    out: list[dict] = []
    for i in range(massimo):
        cap = apri_indice(i)
        if cap is not None:
            cap.release()
            out.append({"indice": i, "nome": f"Webcam {i + 1}", "fisica": True})
    return out


def elenca_webcam() -> list[dict]:
    """Restituisce [{'indice': int, 'nome': str, 'fisica': bool}] in ordine stabile DirectShow/V4L."""
    with _blocco:
        if sys.platform == "win32":
            nomi = _nomi_directshow()
            mf = set(_nomi_media_foundation() or [])
            if nomi is not None:
                cams = [
                    {"indice": i, "nome": n or f"Webcam {i + 1}", "fisica": (n in mf) if mf else True}
                    for i, n in enumerate(nomi)
                ]
            else:
                cams = _numerate()
        else:
            cams = _webcam_v4l()
            if cams is None:
                cams = _numerate()
    visti: dict[str, int] = {}
    for c in cams:
        visti[c["nome"]] = visti.get(c["nome"], 0) + 1
        if visti[c["nome"]] > 1:
            c["nome"] = f"{c['nome']} ({visti[c['nome']]})"
    return cams


def indice_da_nome(nome: str, cams: list[dict] | None = None) -> int | None:
    nome = str(nome or "").strip()
    if not nome:
        return None
    elenco = cams if cams is not None else elenca_webcam()
    for c in elenco:
        if c["nome"] == nome:
            return int(c["indice"])
    norm = nome.lower()
    for c in elenco:
        if norm in c["nome"].lower():
            return int(c["indice"])
    return None


def _ritaglio_centro(frame):
    import numpy as np
    h, w = frame.shape[:2]
    return frame[h // 2 - h // 6:h // 2 + h // 6, w // 2 - w // 6:w // 2 + w // 6].astype(np.int16)


def _cambia(a, b) -> bool:
    import numpy as np
    return a.shape == b.shape and float(np.abs(a - b).mean()) > DIFF_FERMA


def come_filma(cap, tentativi: int = 16) -> str:
    """"viva" (immagini vere in movimento), "buia" (si muovono ma è quasi nero: luce spenta) o "" (ferma, nera, niente)."""
    import numpy as np
    prec = None
    mossi = buie = 0
    for _ in range(max(4, tentativi)):
        try:
            ok, frame = cap.read()
        except Exception:
            ok, frame = False, None
        if ok and frame is not None and frame.size:
            cur = _ritaglio_centro(frame)
            if prec is not None and _cambia(prec, cur):
                if float(np.std(frame)) > 10.0:
                    mossi += 1
                    if mossi >= 3:
                        return "viva"
                else:
                    buie += 1
            prec = cur
        time.sleep(0.02)
    return "buia" if buie >= 3 else ""


def sta_filmando(cap, tentativi: int = 16) -> bool:
    """Verifica che la camera mandi immagini vere in movimento (scarta schermate fisse, nere o otturatore)."""
    return come_filma(cap, tentativi) == "viva"


_modi_virtuali: dict[str, str] = {}      # nome → "pyav" | "indice" | "" (nessun modo sicuro), provati una volta sola


def _prova_a_parte(nome: str, indice: int, modo: str) -> bool:
    """Apre la webcam in un altro processo: se il suo driver cade, cade solo quello."""
    import subprocess
    try:
        r = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--prova", modo, nome, str(int(indice))],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=PROVA_VIRTUALE_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def modo_virtuale(nome: str, indice: int) -> str:
    if nome not in _modi_virtuali:
        _modi_virtuali[nome] = next((m for m in ("pyav", "indice") if _prova_a_parte(nome, indice, m)), "")
    return _modi_virtuali[nome]


def _nome_amichevole_app(app_id: str) -> str:
    s = str(app_id or "")
    if "#" in s or s.lower().endswith(".exe"):
        n = s.replace("#", "\\").split("\\")[-1]
        return n[:-4] if n.lower().endswith(".exe") else n
    return s.split("_")[0].split(".")[-1]


def _possessori_windows() -> list[str]:
    import winreg
    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"
    proprio = {Path(sys.executable).name.lower()}
    out: list[str] = []

    def _scorre(percorso: str) -> None:
        try:
            chiave = winreg.OpenKey(winreg.HKEY_CURRENT_USER, percorso)
        except OSError:
            return
        with chiave:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(chiave, i)
                except OSError:
                    break
                i += 1
                if sub == "NonPackaged":
                    _scorre(percorso + "\\" + sub)
                    continue
                try:
                    with winreg.OpenKey(chiave, sub) as k:
                        inizio = winreg.QueryValueEx(k, "LastUsedTimeStart")[0]
                        fine = winreg.QueryValueEx(k, "LastUsedTimeStop")[0]
                except OSError:
                    continue
                if inizio and not fine:
                    exe = sub.replace("#", "\\").split("\\")[-1].lower()
                    if exe not in proprio:
                        out.append(_nome_amichevole_app(sub))

    _scorre(base)
    return out


def _possessori_linux() -> list[str]:
    out: list[str] = []
    io = os.getpid()
    radice = Path("/proc")
    if not radice.is_dir():
        return out
    for p in radice.iterdir():
        if not p.name.isdigit() or int(p.name) == io:
            continue
        try:
            for fd in (p / "fd").iterdir():
                if os.readlink(fd).startswith("/dev/video"):
                    out.append((p / "comm").read_text().strip())
                    break
        except OSError:
            continue
    return out


def occupata_da() -> str:
    """Restituisce il nome dell'app che sta usando la webcam in questo momento, oppure ''."""
    try:
        if sys.platform == "win32":
            trovate = _possessori_windows()
        elif sys.platform.startswith("linux"):
            trovate = _possessori_linux()
        else:
            trovate = []
    except Exception:
        trovate = []
    return trovate[0] if trovate else ""


class Webcam:
    """Stream webcam resiliente: preferisce camere fisiche, apre per nome (PyAV → MSMF → DSHOW)."""

    def __init__(self, nome_preferito: str = "", indice_preferito: int | None = None,
                 veloce: bool = True, richiesta: tuple[int, int, int] = (1280, 720, 30)):
        self.nome_preferito = str(nome_preferito or "").strip()
        self.indice_preferito = indice_preferito
        self.veloce = bool(veloce)
        self.richiesta = richiesta
        self.modalita = ""      # "pyav" | "msmf" | "dshow"
        self.cap = None
        self.indice: int | None = None
        self.nome: str = ""
        self._escluse: dict[int, float] = {}
        self._prec = None
        self._ferma_da: float | None = None
        self._blocco = threading.Lock()
        self._fps_misurati = 0.0
        self.luce: float | None = None                  # luminosità media 0-255 dell'ultimo secondo
        self._n_frame = 0
        self._t_fps = time.monotonic()

    def _ordine(self, cams: list[dict]) -> list[dict]:
        """La scelta dell'utente, poi le fisiche. Le virtuali solo se di fisiche non ce n'è."""
        ora = time.monotonic()
        pref = indice_da_nome(self.nome_preferito, cams) if self.nome_preferito else self.indice_preferito
        ordinata = [c for c in cams if c["indice"] == pref] if pref is not None else []
        fisiche = [c for c in cams if c.get("fisica", True)]
        ordinata.extend(c for c in (fisiche or cams) if c not in ordinata)
        return [c for c in ordinata if self._escluse.get(c["indice"], 0.0) <= ora]

    def _apri_una(self, c: dict):
        """(cattura, "viva"|"buia") oppure (None, "")."""
        fisica = c.get("fisica", True)
        modo = "" if fisica else modo_virtuale(c["nome"], c["indice"])
        if not fisica and not modo:
            return None, ""
        prove = []
        if self.veloce and (fisica or modo == "pyav"):
            prove.append(("pyav", lambda: apri_pyav(c["nome"], self.richiesta)))
        if self.veloce and fisica:
            prove.append(("msmf", lambda: apri_veloce(c["indice"], self.richiesta)))
        if fisica or modo == "indice":
            prove.append(("dshow", lambda: apri_indice(c["indice"], self.richiesta)))
        for nome_modo, apri in prove:
            cap = apri()
            if cap is None:
                continue
            if nome_modo == "msmf" and isinstance(cap, _CatturaPyAV):      # già provata un attimo fa
                cap.release()
                continue
            come = come_filma(cap)
            if come == "viva" or (come == "buia" and fisica):
                self.modalita = nome_modo
                return cap, come
            cap.release()
        return None, ""

    def _tieni(self, c: dict, cap) -> bool:
        self.cap, self.indice, self.nome = cap, c["indice"], c["nome"]
        self._prec, self._ferma_da = None, None
        self._t_fps, self._n_frame = time.monotonic(), 0
        return True

    def apri(self) -> bool:
        with self._blocco:
            if self.cap is not None:
                return True
            cams = elenca_webcam()
            pref = indice_da_nome(self.nome_preferito, cams) if self.nome_preferito else self.indice_preferito
            if pref is not None and self._escluse.get(pref, 0.0) <= time.monotonic():
                entry = next((c for c in cams if c["indice"] == pref), None)
                if entry is not None:
                    scadenza = time.monotonic() + PAZIENZA_PREF
                    while True:
                        cap, _come = self._apri_una(entry)
                        if cap is not None:             # scelta dall'utente: va bene anche al buio
                            return self._tieni(entry, cap)
                        if time.monotonic() >= scadenza or _modi_virtuali.get(entry["nome"]) == "":
                            self._escluse[pref] = time.monotonic() + SECONDI_SALTA / 3
                            break
                        time.sleep(0.35)
            buia = None                                 # la prima fisica al buio: si usa se nessuna vede meglio
            for c in self._ordine(cams):
                if c["indice"] == pref:
                    continue
                cap, come = self._apri_una(c)
                if cap is not None and come == "viva":
                    if buia is not None:
                        buia[1].release()
                    return self._tieni(c, cap)
                if cap is not None and buia is None:
                    buia = (c, cap, self.modalita)
                    continue
                if cap is not None:
                    cap.release()
                self._escluse[c["indice"]] = time.monotonic() + SECONDI_SALTA
            if buia is not None:
                self.modalita = buia[2]
                return self._tieni(buia[0], buia[1])
            return False

    def leggi(self):
        if not self.apri():
            return None
        try:
            ok, frame = self.cap.read()
        except Exception:
            ok, frame = False, None
        if not ok or frame is None:
            self._rilascia_per_errore()
            return None
        cur = _ritaglio_centro(frame)
        ora = time.monotonic()
        if self._prec is not None and not _cambia(self._prec, cur):
            self._ferma_da = self._ferma_da or ora
            if ora - self._ferma_da > SECONDI_FERMA:
                self._rilascia_per_errore()
                return None
        else:
            self._ferma_da = None
        self._prec = cur
        if self._n_frame == 0:                          # una volta al secondo circa
            self.luce = float(frame[::16, ::16].mean())
        self._n_frame += 1
        dt = ora - self._t_fps
        if dt >= 1.0:
            self._fps_misurati = round(self._n_frame / dt, 1)
            self._n_frame = 0
            self._t_fps = ora
        return frame

    def stato(self) -> dict:
        return {
            "aperta": self.cap is not None,
            "indice": self.indice,
            "nome": self.nome,
            "modalita": self.modalita,
            "fps": self._fps_misurati,
            "poca_luce": self.cap is not None and self.luce is not None and self.luce < LUCE_POCA,
            "occupata_da": occupata_da() if self.cap is None else "",
        }

    def _rilascia_per_errore(self) -> None:
        if self.indice is not None:
            self._escluse[self.indice] = time.monotonic() + SECONDI_SALTA
        self.chiudi()

    def chiudi(self) -> None:
        with self._blocco:
            if self.cap is not None:
                try:
                    self.cap.release()
                except Exception:
                    pass
            self.cap = None
            self.indice = None
            self.modalita = ""
            self._prec = None
            self._ferma_da = None


def _prova(modo: str, nome: str, indice: int) -> int:
    cap = apri_pyav(nome) if modo == "pyav" else apri_indice(indice, (1280, 720, 30))
    if cap is None:
        return 2
    visti = sum(1 for _ in range(8) if cap.read()[0])
    cap.release()
    return 0 if visti >= 3 else 3


if __name__ == "__main__" and len(sys.argv) == 5 and sys.argv[1] == "--prova":
    sys.exit(_prova(sys.argv[2], sys.argv[3], int(sys.argv[4])))
