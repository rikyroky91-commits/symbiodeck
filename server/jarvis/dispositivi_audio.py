"""Selezione dispositivi audio (microfono/altoparlanti) per nome con filtro WASAPI e test livello dal vivo.

Idea da Mark-LVIII (core/audio_devices.py, CC BY-NC 4.0, https://github.com/FatihMakes/Mark-LVIII),
riscritta da zero in italiano per SymbioDeck (GPLv3).

Perché per nome e non per indice:
- Quando attacchi/stacchi cuffie (es. PlayStation Link) o webcam, gli indici di `sounddevice` cambiano.
- Su Windows la stessa cuffia appare 4 volte (MME, DirectSound, WASAPI, WDM-KS); qui si filtra una sola
  host API (WASAPI preferita) e si nascondono gli alias finti ('Microsoft Sound Mapper', ecc.).
"""
from __future__ import annotations

import threading
import time

PREDEFINITO = ""
_ESCLUDI = (
    "microsoft sound mapper",
    "primary sound driver",
    "primary sound capture driver",
    "sysdefault",
    "dmix",
    "default",
)

_blocco = threading.Lock()
_cache: dict | None = None


def _scegli_api(sd, direzione: str):
    try:
        apis = list(sd.query_hostapis())
    except Exception:
        return None
    preferite = ("windows wasapi", "wasapi", "core audio", "pulseaudio", "pipewire", "alsa")
    for nome in preferite:
        for idx, api in enumerate(apis):
            if nome in str(api.get("name") or "").lower():
                canali = "max_input_channels" if direzione == "input" else "max_output_channels"
                try:
                    if any(d.get("hostapi") == idx and d.get(canali, 0) > 0 for d in sd.query_devices()):
                        return idx
                except Exception:
                    continue
    return None


def _elenca_direzione(sd, direzione: str) -> tuple[list[dict], int | None]:
    api_idx = _scegli_api(sd, direzione)
    canali = "max_input_channels" if direzione == "input" else "max_output_channels"
    visti: set[str] = set()
    out: list[dict] = []
    for i, d in enumerate(sd.query_devices()):
        if d.get(canali, 0) <= 0:
            continue
        if api_idx is not None and d.get("hostapi") != api_idx:
            continue
        nome = " ".join(str(d.get("name") or "").split()).strip()
        if not nome or nome.lower() in _ESCLUDI or nome in visti:
            continue
        visti.add(nome)
        out.append({"indice": i, "nome": nome, "canali": int(d.get(canali, 0)),
                    "freq": int(d.get("default_samplerate", 16000) or 16000)})
    return out, api_idx


def elenca(aggiorna: bool = False) -> dict:
    """Restituisce {'microfoni': [...], 'altoparlanti': [...]} filtrati e deduplicati."""
    global _cache
    with _blocco:
        if _cache is not None and not aggiorna:
            return _cache
    try:
        import sounddevice as sd
        mic, _api_in = _elenca_direzione(sd, "input")
        out, _api_out = _elenca_direzione(sd, "output")
        ris = {"ok": True, "microfoni": mic, "altoparlanti": out}
    except Exception as e:
        ris = {"ok": False, "errore": str(e), "microfoni": [], "altoparlanti": []}
    with _blocco:
        _cache = ris
    return ris


def risolvi(nome: str, direzione: str = "input") -> int | None:
    """Converte il nome salvato nell'indice corrente di sounddevice (None = predefinito di sistema)."""
    target = " ".join(str(nome or "").split()).strip()
    if not target:
        return None
    dati = elenca(aggiorna=False)
    lista = dati.get("microfoni" if direzione == "input" else "altoparlanti") or []
    for d in lista:
        if d["nome"] == target:
            return int(d["indice"])
    low = target.lower()
    for d in lista:
        if low in d["nome"].lower():
            return int(d["indice"])
    return None


def misura_microfono(nome: str = "", durata_s: float = 0.6) -> dict:
    """Legge per ~0,6 s e restituisce il livello RMS normalizzato (0..1) e picco."""
    try:
        import numpy as np
        import sounddevice as sd
        idx = risolvi(nome, "input") if nome else None
        freq = 16000
        if idx is not None:
            info = sd.query_devices(idx)
            freq = int(info.get("default_samplerate") or 16000)
        campioni = int(max(0.2, min(2.0, float(durata_s))) * freq)
        buf = sd.rec(campioni, samplerate=freq, channels=1, dtype="float32", device=idx)
        t0 = time.monotonic()
        sd.wait()
        arr = np.asarray(buf, dtype=np.float32).reshape(-1)
        rms = float(np.sqrt(np.mean(arr * arr))) if arr.size else 0.0
        picco = float(np.max(np.abs(arr))) if arr.size else 0.0
        return {"ok": True, "dispositivo": nome or "Predefinito", "rms": round(rms, 4),
                "picco": round(picco, 4), "durata_s": round(time.monotonic() - t0, 2)}
    except Exception as e:
        return {"ok": False, "errore": str(e)}
