"""Audio del PC: volume di ogni app e uscita (cuffie, casse, TV) dal tablet e a voce (2026-12-23, piano punto 19).

Core Audio di Windows con comtypes, già usato per la webcam. L'uscita predefinita si cambia con IPolicyConfig, che
Microsoft non documenta ma che usano da anni EarTrumpet e SoundSwitch: se un aggiornamento la toglie, cambiare uscita
dà un errore e il resto continua. Tutto gira in un thread solo: gli oggetti COM non passano da un thread all'altro.

La parte che sceglie (trova_uscita, trova_app) è pura e si prova ovunque: tests/test_audio_casa_sentinella.py.
"""
import re
import sys
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as Scaduto

ATTESA = 8
# come l'utente chiama un'uscita -> parole che si trovano nel nome che le dà Windows
# nell'ordine: il PlayStation Link (cuffie) per Windows è "Altoparlanti (PlayStation Link Adapter)"
TIPI = {
    "cuffie": ("cuffi", "auricolar", "headphone", "headset", "earphone", "airpods", "buds", "pulse", "playstation link"),
    "controller": ("dualsense", "wireless controller", "dualshock", "gamepad"),
    "tv": ("tv", "hdmi", "bravia", "nvidia high definition", "display audio", "televis"),
    "casse": ("altoparlant", "speaker", "casse", "soundbar", "realtek", "monitor audio"),
}
# uscite finte dei programmi di streaming: si scelgono solo per nome
_VIRTUALE = re.compile(r"\b(?:virtual\w*|steam streaming|vb audio|voicemeeter|cable input|sonar)\b")
SINONIMI = {"cuffia": "cuffie", "auricolari": "cuffie", "auricolare": "cuffie", "cuffiette": "cuffie", "headset": "cuffie",
            "cassa": "casse", "altoparlanti": "casse", "altoparlante": "casse", "speaker": "casse", "soundbar": "casse",
            "televisione": "tv", "televisore": "tv", "tele": "tv"}
_ARTICOLI = re.compile(r"^(?:(?:il|lo|la|i|gli|le|un|una|mie|miei|mia|mio|dell[ae]?|del|dei|di)\s+|l'\s*)+")


def semplice(testo):
    t = unicodedata.normalize("NFKD", str(testo or "").lower().replace("’", "'"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w' ]+", " ", t).split())


def chiave_uscita(nome):
    """Il nome senza il numero che Windows cambia spostando la presa ("2- PlayStation Link Adapter")."""
    return re.sub(r"\b\d+ (?=\w)", "", semplice(nome))


def tipo_uscita(nome):
    n = semplice(nome)
    if _VIRTUALE.search(n):
        return "virtuale"
    return next((t for t, parole in TIPI.items() if any(re.search(r"\b" + re.escape(p), n) for p in parole)), "")


def pulisci_nomi(nomi):
    """I nomi scelti dall'utente per le uscite: {chiave_uscita: "cuffie"}. ValueError se non vanno."""
    if not isinstance(nomi, dict) or len(nomi) > 40:
        raise ValueError("nomi delle uscite non validi")
    puliti = {}
    for k, v in nomi.items():
        v = " ".join(str(v or "").split())[:30]
        if v:
            if v.lower() in (x.lower() for x in puliti.values()):
                raise ValueError(f"due uscite si chiamano \"{v}\"")
            puliti[chiave_uscita(k)[:120]] = v
    return puliti


def trova_uscita(voluta, uscite, nomi=None):
    """L'uscita che corrisponde a un id, a un nome o a come la chiama l'utente ("cuffie"). ValueError se nessuna o più."""
    if not uscite:
        raise ValueError("Windows non vede nessuna uscita audio")
    esatta = next((u for u in uscite if u["id"] == voluta), None)
    if esatta:
        return esatta
    v = _ARTICOLI.sub("", semplice(voluta))
    if not v:
        raise ValueError("quale uscita?")
    nomi = nomi or {}
    tua = [u for u in uscite if _ARTICOLI.sub("", semplice(nomi.get(chiave_uscita(u["nome"]), ""))) == v]
    if tua:
        return tua[0]
    tipo = SINONIMI.get(v, v)
    # chi ha già un nome tuo non è "le casse" di nessun altro
    simili = [u for u in uscite if tipo_uscita(u["nome"]) == tipo and chiave_uscita(u["nome"]) not in nomi] \
        if tipo in TIPI else [u for u in uscite if v in semplice(u["nome"])]
    if len(simili) == 1:
        return simili[0]
    nomi = ", ".join(u["nome"] for u in simili or uscite)
    raise ValueError(f"più uscite possibili: {nomi}" if simili else f"nessuna uscita \"{v}\": ci sono {nomi}")


def trova_app(voluta, app):
    """L'app che sta usando l'audio, per id o per nome. ValueError se non c'è o se è ambigua."""
    esatta = next((a for a in app if a["id"] == voluta), None)
    if esatta:
        return esatta
    v = _ARTICOLI.sub("", semplice(voluta))
    compatta = v.replace(" ", "")
    simili = [a for a in app if compatta and (compatta in semplice(a["nome"]).replace(" ", "") or
                                              compatta in semplice(a["id"]).replace(" ", ""))]
    if len(simili) == 1:
        return simili[0]
    if simili:
        raise ValueError("più app possibili: " + ", ".join(a["nome"] for a in simili))
    raise ValueError(f"{voluta} non sta usando l'audio adesso")


def percento(v):
    try:
        v = int(round(float(v)))
    except (TypeError, ValueError, OverflowError):
        raise ValueError("il volume è un numero da 0 a 100") from None
    return max(0, min(100, v))


# ---------------------------------------------------------------- Core Audio
_tipi = None


def _definizioni():
    """Le interfacce COM, una volta sola (l'ordine dei metodi è quello delle vtable di Windows)."""
    global _tipi
    if _tipi:
        return _tipi
    import ctypes
    from ctypes import POINTER, c_float, c_int, c_uint, c_void_p
    from types import SimpleNamespace

    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

    def m(nome, *args):
        return COMMETHOD([], HRESULT, nome, *args)

    def dentro(t):
        return (["in"], t)

    def fuori(t):
        return (["out"], POINTER(t))

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", c_uint)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                    ("p", c_void_p), ("p2", c_void_p)]

    class IPropertyStore(IUnknown):
        _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        _methods_ = [m("GetCount", fuori(c_uint)), m("GetAt", dentro(c_uint), dentro(POINTER(PROPERTYKEY))),
                     m("GetValue", dentro(POINTER(PROPERTYKEY)), dentro(POINTER(PROPVARIANT)))]

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [m("Activate", dentro(POINTER(GUID)), dentro(c_uint), dentro(c_void_p), fuori(c_void_p)),
                     m("OpenPropertyStore", dentro(c_uint), fuori(POINTER(IPropertyStore))),
                     m("GetId", fuori(c_void_p)), m("GetState", fuori(c_uint))]

    class IMMDeviceCollection(IUnknown):
        _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
        _methods_ = [m("GetCount", fuori(c_uint)), m("Item", dentro(c_uint), fuori(POINTER(IMMDevice)))]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [m("EnumAudioEndpoints", dentro(c_int), dentro(c_uint), fuori(POINTER(IMMDeviceCollection))),
                     m("GetDefaultAudioEndpoint", dentro(c_int), dentro(c_int), fuori(POINTER(IMMDevice)))]

    class IAudioEndpointVolume(IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [m("RegisterControlChangeNotify", dentro(c_void_p)), m("UnregisterControlChangeNotify", dentro(c_void_p)),
                     m("GetChannelCount", fuori(c_uint)), m("SetMasterVolumeLevel", dentro(c_float), dentro(c_void_p)),
                     m("SetMasterVolumeLevelScalar", dentro(c_float), dentro(c_void_p)),
                     m("GetMasterVolumeLevel", fuori(c_float)), m("GetMasterVolumeLevelScalar", fuori(c_float)),
                     m("SetChannelVolumeLevel", dentro(c_uint), dentro(c_float), dentro(c_void_p)),
                     m("SetChannelVolumeLevelScalar", dentro(c_uint), dentro(c_float), dentro(c_void_p)),
                     m("GetChannelVolumeLevel", dentro(c_uint), fuori(c_float)),
                     m("GetChannelVolumeLevelScalar", dentro(c_uint), fuori(c_float)),
                     m("SetMute", dentro(c_int), dentro(c_void_p)), m("GetMute", fuori(c_int))]

    class ISimpleAudioVolume(IUnknown):
        _iid_ = GUID("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")
        _methods_ = [m("SetMasterVolume", dentro(c_float), dentro(c_void_p)), m("GetMasterVolume", fuori(c_float)),
                     m("SetMute", dentro(c_int), dentro(c_void_p)), m("GetMute", fuori(c_int))]

    class IAudioSessionControl2(IUnknown):
        _iid_ = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
        _methods_ = [m("GetState", fuori(c_int)), m("GetDisplayName", fuori(c_void_p)),
                     m("SetDisplayName", dentro(c_void_p), dentro(c_void_p)), m("GetIconPath", fuori(c_void_p)),
                     m("SetIconPath", dentro(c_void_p), dentro(c_void_p)), m("GetGroupingParam", fuori(GUID)),
                     m("SetGroupingParam", dentro(c_void_p), dentro(c_void_p)),
                     m("RegisterAudioSessionNotification", dentro(c_void_p)),
                     m("UnregisterAudioSessionNotification", dentro(c_void_p)),
                     m("GetSessionIdentifier", fuori(c_void_p)), m("GetSessionInstanceIdentifier", fuori(c_void_p)),
                     m("GetProcessId", fuori(c_uint)), COMMETHOD([], c_int, "IsSystemSoundsSession")]

    class IAudioSessionEnumerator(IUnknown):
        _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
        _methods_ = [m("GetCount", fuori(c_int)), m("GetSession", dentro(c_int), fuori(POINTER(IUnknown)))]

    class IAudioSessionManager2(IUnknown):
        _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
        _methods_ = [m("GetAudioSessionControl", dentro(c_void_p), dentro(c_uint), fuori(c_void_p)),
                     m("GetSimpleAudioVolume", dentro(c_void_p), dentro(c_uint), fuori(c_void_p)),
                     m("GetSessionEnumerator", fuori(POINTER(IAudioSessionEnumerator)))]

    class IPolicyConfig(IUnknown):
        _iid_ = GUID("{F8679F50-850A-41CF-9C72-430F290290C8}")
        _methods_ = [m(n) for n in ("GetMixFormat", "GetDeviceFormat", "ResetDeviceFormat", "SetDeviceFormat",
                                    "GetProcessingPeriod", "SetProcessingPeriod", "GetShareMode", "SetShareMode",
                                    "GetPropertyValue", "SetPropertyValue")] + \
                    [m("SetDefaultEndpoint", dentro(ctypes.c_wchar_p), dentro(c_int))]

    _tipi = SimpleNamespace(**{k: v for k, v in locals().items() if isinstance(v, type)})
    return _tipi


def _stringa(p):
    """Un LPWSTR restituito da Windows (memoria da liberare) come testo."""
    import ctypes
    if not p:
        return ""
    try:
        return ctypes.wstring_at(p)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(ctypes.c_void_p(p))


def _enumeratore():
    import comtypes
    return comtypes.CoCreateInstance(comtypes.GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"),
                                     _definizioni().IMMDeviceEnumerator, comtypes.CLSCTX_ALL)


def _attiva(dev, interfaccia):
    import ctypes

    import comtypes
    p = dev.Activate(ctypes.byref(interfaccia._iid_), comtypes.CLSCTX_ALL, None)
    return ctypes.cast(p, ctypes.POINTER(interfaccia))


def _nome_uscita(dev):
    import ctypes

    from comtypes import GUID
    t = _definizioni()
    chiave = t.PROPERTYKEY(GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 14)   # PKEY_Device_FriendlyName
    v = t.PROPVARIANT()
    dev.OpenPropertyStore(0).GetValue(ctypes.byref(chiave), ctypes.byref(v))
    try:
        return ctypes.wstring_at(v.p) if v.vt == 31 and v.p else ""
    finally:
        ctypes.windll.ole32.PropVariantClear(ctypes.byref(v))


def _dispositivi():
    """[(IMMDevice, id, nome, predefinita)] delle uscite accese."""
    en = _enumeratore()
    try:
        scelta = _stringa(en.GetDefaultAudioEndpoint(0, 1).GetId())
    except OSError:
        scelta = ""
    insieme, fuori = en.EnumAudioEndpoints(0, 1), []           # eRender, DEVICE_STATE_ACTIVE
    for i in range(insieme.GetCount()):
        dev = insieme.Item(i)
        id_ = _stringa(dev.GetId())
        fuori.append((dev, id_, _nome_uscita(dev) or "Uscita audio", id_ == scelta))
    return fuori


def _nome_processo(pid):
    import psutil
    try:
        return psutil.Process(pid).name()
    except (psutil.Error, OSError):
        return ""


def _sessioni(dispositivi):
    """{id app: {"nome", "volumi": [ISimpleAudioVolume], "attiva"}}: un'app può avere più sessioni."""
    t, app = _definizioni(), {}
    for dev, *_ in dispositivi:
        try:
            elenco = _attiva(dev, t.IAudioSessionManager2).GetSessionEnumerator()
            quante = elenco.GetCount()
        except OSError:
            continue
        for i in range(quante):
            try:
                s = elenco.GetSession(i)
                c = s.QueryInterface(t.IAudioSessionControl2)
                stato, pid = c.GetState(), c.GetProcessId()
                if stato == 2:          # scaduta: l'app è chiusa
                    continue
                if c.IsSystemSoundsSession() == 0 or not pid:
                    id_, nome = "suoni-di-windows", "Suoni di Windows"
                else:
                    processo = _nome_processo(pid)
                    if not processo:
                        continue
                    id_ = processo.lower()
                    nome = re.sub(r"\.exe$", "", processo, flags=re.I)
                    nome = nome[:1].upper() + nome[1:]
                a = app.setdefault(id_, {"nome": nome, "volumi": [], "attiva": False})
                a["volumi"].append(s.QueryInterface(t.ISimpleAudioVolume))
                a["attiva"] = a["attiva"] or stato == 1
            except OSError:
                continue
    return app


def _foto():
    dispositivi = _dispositivi()
    t = _definizioni()
    stato = {"uscite": [{"id": i, "nome": n, "scelta": s} for _, i, n, s in dispositivi], "app": [],
             "volume": None, "muto": None}
    scelta = next((d for d, _, _, s in dispositivi if s), None)
    if scelta is not None:
        ep = _attiva(scelta, t.IAudioEndpointVolume)
        stato["volume"], stato["muto"] = round(ep.GetMasterVolumeLevelScalar() * 100), bool(ep.GetMute())
    sessioni = _sessioni(dispositivi)
    for id_, a in sessioni.items():
        stato["app"].append({"id": id_, "nome": a["nome"], "attiva": a["attiva"],
                             "volume": round(max(v.GetMasterVolume() for v in a["volumi"]) * 100),
                             "muto": all(v.GetMute() for v in a["volumi"])})
    stato["app"].sort(key=lambda a: (not a["attiva"], a["id"] == "suoni-di-windows", a["nome"].lower()))
    return stato, dispositivi, sessioni


def _uscita(voluta, nomi):
    import comtypes
    stato, *_ = _foto()
    u = trova_uscita(voluta, stato["uscite"], nomi)
    try:
        pc = comtypes.CoCreateInstance(comtypes.GUID("{870AF99C-171D-4F9E-AF0D-E63DF40C2BC9}"),
                                       _definizioni().IPolicyConfig, comtypes.CLSCTX_ALL)
        for ruolo in (0, 1, 2):          # suoni, multimedia, comunicazioni
            pc.SetDefaultEndpoint(u["id"], ruolo)
    except OSError as e:
        raise ValueError(f"Windows non ha cambiato uscita: {e}") from None
    return dict(_foto()[0], messaggio=f"Audio su {(nomi or {}).get(chiave_uscita(u['nome'])) or u['nome']}")


def _volume(app, livello, muto, di):
    stato, dispositivi, sessioni = _foto()
    if app:
        a = trova_app(app, stato["app"])
        controlli, ora, nome = sessioni[a["id"]]["volumi"], a["volume"], a["nome"]
        metti = [(v.SetMasterVolume, v.SetMute) for v in controlli]
    else:
        scelta = next((d for d, _, _, s in dispositivi if s), None)
        if scelta is None:
            raise ValueError("Windows non vede nessuna uscita audio")
        ep = _attiva(scelta, _definizioni().IAudioEndpointVolume)
        ora, nome, metti = stato["volume"], "Volume del PC", [(ep.SetMasterVolumeLevelScalar, ep.SetMute)]
    if di is not None:
        livello = max(0, min(100, ora + int(di)))
    for volume, silenzio in metti:
        if livello is not None:
            volume(livello / 100, None)
        if muto is not None:
            silenzio(1 if muto else 0, None)
    detto = f"{nome}: {'muto' if muto else str(livello if livello is not None else ora) + '%'}"
    return dict(_foto()[0], messaggio=detto)


# ---------------------------------------------------------------- un thread solo
_blocco = threading.Lock()
_lavoratore = None
_pronto = threading.local()


def _con_com(f, args):
    if not getattr(_pronto, "si", False):
        import comtypes
        comtypes.CoInitialize()          # niente CoUninitialize: il thread vive quanto il pannello
        _pronto.si = True
    return f(*args)


def _fai(f, *args):
    global _lavoratore
    if sys.platform != "win32":
        raise ValueError("l'audio si comanda solo da Windows")
    with _blocco:
        if _lavoratore is None:
            _lavoratore = ThreadPoolExecutor(1, thread_name_prefix="audio-pc")
    try:
        return _lavoratore.submit(_con_com, f, args).result(ATTESA)
    except Scaduto:
        raise ValueError("Windows non risponde sull'audio") from None
    except ImportError:
        raise ValueError("manca comtypes: python -m pip install --user comtypes") from None
    except OSError as e:
        raise ValueError(f"Windows non ha risposto sull'audio: {e}") from None


def stato(nomi=None):
    """Volume, uscite e app. Le uscite finte (streaming) in fondo; "detta" è il nome scelto dall'utente."""
    s = _fai(lambda: _foto()[0])
    return vesti(s, nomi)


def vesti(s, nomi=None):
    for u in s["uscite"]:
        u["detta"] = (nomi or {}).get(chiave_uscita(u["nome"]), "")
        u["virtuale"] = tipo_uscita(u["nome"]) == "virtuale"
    s["uscite"].sort(key=lambda u: (u["virtuale"], not u["detta"], u["nome"].lower()))
    return s


def comanda(d, nomi=None):
    """{"uscita": "cuffie"} oppure {"app": "discord"|"" (tutto il PC), "volume": 0-100 | "di": ±n, "muto": bool}."""
    if d.get("uscita"):
        return vesti(_fai(_uscita, str(d["uscita"])[:200], nomi), nomi)
    livello = None if d.get("volume") is None else percento(d["volume"])
    di = None if d.get("di") is None else max(-100, min(100, int(d["di"])))
    muto = None if d.get("muto") is None else bool(d["muto"])
    if livello is None and di is None and muto is None:
        raise ValueError("cosa cambio? uscita, volume o muto")
    if muto is None and (livello or (di or 0) > 0):
        muto = False                     # alzare il volume di un'app muta la fa risentire
    return vesti(_fai(_volume, str(d.get("app") or "")[:120], livello, muto, di), nomi)
