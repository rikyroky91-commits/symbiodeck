"""Chi parla durante l'ascolto di seguito (dopo una risposta Jarvis ascolta senza «Hey Jarvis»).

Tre livelli di filtro sulle frasi senza parola chiave:
1. Voce vicina (`VoceUtente`): dBFS dopo «Hey Jarvis». Le voci molto più basse (TV, altra stanza) si scartano subito.
2. Impronta vocale (`ImprontaVoce`): firma spettrale (MFCC 16 bande Mel + pitch F0 via autocorrelazione in pura
   numpy/scipy, < 4 ms su CPU, zero PyTorch/modelli esterni). Impara la tua voce dopo «Hey Jarvis» (multi-profilo
   in `jarvis-dati/impronta-voce.json`) e scarta le voci altrui anche se vicine e allo stesso volume.
3. Contesto & chiamate (`in_chiamata`, `finestra_attiva_info`, `per_jarvis`): se c'è una call aperta (Teams, Zoom,
   Discord, Meet) o la frase + contesto (parlante, finestra attiva, ultimi 3 scambi, stato Maverick) non riguarda
   Jarvis, la frase viene scartata.
"""
import json
import math
import os
import re
from pathlib import Path

import numpy as np


def livello_db(rms):
    """dBFS di un rms tra 0 e 1."""
    return 20 * math.log10(max(float(rms), 1e-6))


def livello_frase(livelli):
    """Il volume del parlato di una frase: il 70° percentile dei blocchi con voce (le sillabe forti, non le code)."""
    v = sorted(livelli or [])
    if not v:
        return None
    return v[min(len(v) - 1, int(len(v) * 0.7))]


class VoceUtente:
    def __init__(self, file=None, margine_db=12.0):
        self.file = Path(file) if file else None
        self.margine_db = float(margine_db)
        self.livello = None
        self.n = 0
        if self.file:
            try:
                d = json.loads(self.file.read_text(encoding="utf-8"))
                self.livello, self.n = float(d["livello"]), int(d.get("n", 1))
            except (OSError, ValueError, KeyError, TypeError):
                pass

    def aggiorna(self, db):
        """Una frase detta dopo «Hey Jarvis»: è la tua voce. Media mobile (le prime frasi pesano di più)."""
        if db is None:
            return
        self.n += 1
        peso = max(0.2, 1.0 / self.n)
        self.livello = db if self.livello is None else self.livello + peso * (db - self.livello)
        if self.file:
            try:
                self.file.write_text(json.dumps({"livello": round(self.livello, 1), "n": min(self.n, 50)}),
                                     encoding="utf-8")
            except OSError:
                pass

    def lontana(self, db):
        """True se una frase di seguito è troppo bassa per essere tua. Senza riferimento non si scarta niente."""
        return self.livello is not None and db is not None and db < self.livello - self.margine_db


# ---------------------------------------------------------------- biometria vocale locale (MFCC + pitch F0)
_MEL_CACHE = {}


def _banco_mel(sr=16000, n_fft=512, n_mel=20):
    chiave = (sr, n_fft, n_mel)
    if chiave in _MEL_CACHE:
        return _MEL_CACHE[chiave]
    hz_min, hz_max = 80.0, 7600.0
    mel_min = 2595.0 * np.log10(1.0 + hz_min / 700.0)
    mel_max = 2595.0 * np.log10(1.0 + hz_max / 700.0)
    mels = np.linspace(mel_min, mel_max, n_mel + 2)
    hz = 700.0 * (10.0 ** (mels / 2595.0) - 1.0)
    bins = np.floor((n_fft + 1) * hz / sr).astype(int)
    fb = np.zeros((n_mel, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mel + 1):
        f0, f1, f2 = bins[m - 1], bins[m], bins[m + 1]
        if f1 > f0:
            fb[m - 1, f0:f1] = (np.arange(f0, f1) - f0) / max(1, f1 - f0)
        if f2 > f1:
            fb[m - 1, f1:f2] = (f2 - np.arange(f1, f2)) / max(1, f2 - f1)
    # Matrice DCT-II (16 coefficienti, escluso il c0 energetico)
    k = np.arange(1, 17)[:, None]
    n = np.arange(n_mel)[None, :]
    dct = np.cos(np.pi * k * (n + 0.5) / n_mel).astype(np.float32) * math.sqrt(2.0 / n_mel)
    _MEL_CACHE[chiave] = (fb, dct)
    return fb, dct


def _stima_pitch(frame, sr=16000):
    """Pitch fondamentale (70–350 Hz) via autocorrelazione normalizzata sul singolo frame."""
    f = frame - np.mean(frame)
    energia = float(np.dot(f, f))
    if energia < 1e-6:
        return 0.0
    ac = np.correlate(f, f, mode="full")[len(f) - 1:]
    lag_min = int(sr / 350)
    lag_max = min(len(ac) - 1, int(sr / 70))
    if lag_max <= lag_min:
        return 0.0
    seg = ac[lag_min:lag_max + 1]
    idx = int(np.argmax(seg))
    if float(seg[idx]) < 0.35 * energia:
        return 0.0
    return float(sr / (lag_min + idx))


def estrai_firma(pcm, sr=16000):
    """Estrae {vec: 32 float (media+std di 16 MFCC), pitch: Hz mediano} da PCM int16/float32 a 16 kHz.
    None se l'audio vocale utile è troppo breve (< 0,35 s)."""
    if pcm is None or len(pcm) == 0:
        return None
    x = np.asarray(pcm)
    if x.dtype == np.int16 or np.max(np.abs(x)) > 2.0:
        x = x.astype(np.float32) / 32768.0
    else:
        x = x.astype(np.float32)
    win, hop, n_fft = 400, 160, 512
    if len(x) < win * 10:
        return None
    # Framing vettorizzato
    n_frame = 1 + (len(x) - win) // hop
    idx = np.arange(win)[None, :] + np.arange(n_frame)[:, None] * hop
    frames = x[idx]
    energie = np.mean(frames ** 2, axis=1)
    soglia = max(1e-5, float(np.percentile(energie, 40)) * 0.6)
    attivi = frames[energie > soglia]
    if len(attivi) < 18:   # ~0,35 s di parlato vero
        return None
    finestra = np.hanning(win).astype(np.float32)
    spettro = np.abs(np.fft.rfft(attivi * finestra, n=n_fft, axis=1)) ** 2
    fb, dct = _banco_mel(sr, n_fft, 20)
    log_mel = np.log(np.maximum(spettro @ fb.T, 1e-7))
    mfcc = log_mel @ dct.T
    # Cepstral Mean Normalization per compensare differenze di stanza/microfono, più media grezza per il timbro
    vec = np.concatenate([np.mean(mfcc, axis=0), np.std(mfcc, axis=0)])
    norma = float(np.linalg.norm(vec))
    if norma < 1e-6:
        return None
    vec = (vec / norma).tolist()
    passo = max(1, len(attivi) // 18)
    pitch_list = [p for f in attivi[::passo] if (p := _stima_pitch(f, sr)) > 0]
    pitch = float(np.median(pitch_list)) if pitch_list else 0.0
    return {"vec": [round(float(v), 5) for v in vec], "pitch": round(pitch, 1)}


def similarita_firme(a, b) -> float:
    """Similarità [0..1] tra due firme (0.75 timbro MFCC + 0.25 vicinanza pitch F0)."""
    if not a or not b:
        return 0.0
    va = np.asarray(a["vec"], dtype=np.float32)
    vb = np.asarray(b["vec"], dtype=np.float32)
    na, nb = float(np.linalg.norm(va)), float(np.linalg.norm(vb))
    if na < 1e-6 or nb < 1e-6:
        return 0.0
    cos_sim = max(0.0, float(np.dot(va, vb) / (na * nb)))
    pa, pb = float(a.get("pitch") or 0.0), float(b.get("pitch") or 0.0)
    if pa > 0 and pb > 0:
        semitoni = abs(12.0 * math.log2(pa / pb))
        pitch_sim = max(0.0, 1.0 - semitoni / 12.0)
        return round(0.75 * cos_sim + 0.25 * pitch_sim, 3)
    return round(cos_sim, 3)


class ImprontaVoce:
    """Riconoscimento del parlante multi-profilo (100% locale, persistito in jarvis-dati/impronta-voce.json)."""

    def __init__(self, file=None):
        self.file = Path(file) if file else None
        self.profili = {}
        if self.file:
            try:
                dati = json.loads(self.file.read_text(encoding="utf-8"))
                self.profili = dict(dati.get("profili") or {})
            except (OSError, ValueError, KeyError, TypeError):
                self.profili = {}

    def _salva(self):
        if not self.file:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps({"profili": self.profili}, indent=2, ensure_ascii=False),
                                 encoding="utf-8")
        except OSError:
            pass

    def aggiorna(self, pcm, nome="proprietario", sr=16000):
        firma = estrai_firma(pcm, sr=sr)
        if firma is None:
            return False
        cur = self.profili.get(nome)
        if not cur:
            self.profili[nome] = {"vec": firma["vec"], "pitch": firma["pitch"], "n": 1}
        else:
            n = int(cur.get("n", 1)) + 1
            peso = max(0.15, 1.0 / n)
            v_old = np.asarray(cur["vec"], dtype=np.float32)
            v_new = np.asarray(firma["vec"], dtype=np.float32)
            v_m = v_old + peso * (v_new - v_old)
            norm = float(np.linalg.norm(v_m))
            if norm > 1e-6:
                v_m = v_m / norm
            p_old = float(cur.get("pitch") or 0.0)
            p_new = float(firma["pitch"] or 0.0)
            pitch = p_new if p_old <= 0 else (p_old if p_new <= 0 else p_old + peso * (p_new - p_old))
            self.profili[nome] = {
                "vec": [round(float(v), 5) for v in v_m.tolist()],
                "pitch": round(pitch, 1),
                "n": min(n, 60),
            }
        self._salva()
        return True

    def azzera(self, nome=None):
        if nome is None:
            self.profili = {}
        else:
            self.profili.pop(nome, None)
        self._salva()

    def identifica(self, pcm, sr=16000):
        if not self.profili:
            return None, 1.0
        firma = estrai_firma(pcm, sr=sr)
        if firma is None:
            return None, 0.0
        migliore, max_score = None, -1.0
        for nome, ref in self.profili.items():
            s = similarita_firme(firma, ref)
            if s > max_score:
                migliore, max_score = nome, s
        return migliore, max(0.0, float(max_score))

    def stessa_voce(self, pcm, soglia=0.58, sr=16000):
        """(True/False, nome_o_vuoto, punteggio). Senza profili salvati restituisce True (non blocca al primo avvio)."""
        if not self.profili:
            return True, "", 1.0
        nome, score = self.identifica(pcm, sr=sr)
        if nome is None:
            return True, "", 0.0   # frase troppo corta per estrarre firma: decide l'ascolto successivo
        return score >= float(soglia), nome, score


# ---------------------------------------------------------------- contesto Windows (finestra attiva + chiamate)
_APP_CHIAMATA = ("ms-teams", "teams", "zoom", "discord", "webex", "skype")
_TITOLI_CHIAMATA = re.compile(r"(google meet|zoom meeting|microsoft teams|chiamata|call with|in chiamata)", re.I)


def finestra_attiva_info() -> str:
    """'<exe> — <titolo>' della finestra davanti su Windows, '' altrove o se non leggibile."""
    if os.name != "nt":
        return ""
    try:
        import ctypes
        import ctypes.wintypes as wt
        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        if not hwnd:
            return ""
        buf = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(hwnd, buf, 256)
        titolo = " ".join(buf.value.split())[:120]
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        try:
            import psutil
            exe = psutil.Process(int(pid.value)).name()
        except Exception:
            pass
        if exe and titolo:
            return f"{exe} — {titolo}"
        return titolo or exe
    except Exception:
        return ""


def in_chiamata() -> bool:
    """True se c'è una chiamata attiva davanti (Teams, Zoom, Discord, Meet) così Jarvis non si intromette."""
    info = finestra_attiva_info().lower()
    if not info:
        return False
    if any(app in info for app in _APP_CHIAMATA) and _TITOLI_CHIAMATA.search(info):
        return True
    if "google meet" in info or "zoom meeting" in info:
        return True
    return False


# ---------------------------------------------------------------- filtro di contesto LLM
SISTEMA_CONTESTO = (
    "Sei il filtro dell'ascolto di Jarvis, l'assistente vocale di un PC Windows (con pilota visivo Maverick). "
    "Dopo una risposta Jarvis tiene il microfono aperto e può sentire la stanza: altre persone, TV, video, chiamate. "
    "Ti fornisco la frase sentita senza «Hey Jarvis» e il contesto reale (ultima risposta di Jarvis, eventuale parlante "
    "riconosciuto, finestra attiva sullo schermo, ultimi scambi). Decidi se la frase è rivolta a Jarvis/Maverick "
    "(risposta a una domanda, comando per il PC, seguito coerente) oppure se è rumore/conversazione altrui. "
    "Rispondi SOLO SI o NO.")

_JARVIS = re.compile(r"\b(?:jarvis|jarvi|giarvis|gervis|maverick)\b", re.I)


def per_jarvis_senza_modello(testo):
    """True / False quando basta una regola, None quando serve il modello."""
    t = " ".join(str(testo or "").split()).strip(" .,!?")
    if not t:
        return False
    if _JARVIS.search(t):
        return True
    return None


def chiedi_contesto(testo, ultimo_detto="", contesto=None):
    righe = [f"Ultima cosa detta da Jarvis: «{ultimo_detto or '(niente)'}»"]
    if isinstance(contesto, dict):
        if contesto.get("parlante"):
            sc = contesto.get("punteggio_voce")
            extra = f" ({sc:.2f})" if isinstance(sc, (int, float)) else ""
            righe.append(f"Parlante stimato: {contesto['parlante']}{extra}")
        if contesto.get("finestra"):
            righe.append(f"Finestra davanti sul PC: {contesto['finestra']}")
        if contesto.get("maverick"):
            righe.append(f"Stato Maverick: {contesto['maverick']}")
        if contesto.get("ultimi_scambi"):
            righe.append("Ultimi scambi: " + " | ".join(contesto["ultimi_scambi"][-3:]))
    righe.append(f"Frase sentita: «{testo}»")
    return "\n".join(righe)


def leggi_si_no(risposta):
    """True (sì), False (no), None (risposta strana: si tiene la frase)."""
    r = str(risposta or "").strip().strip("*«»\"' .").upper()
    if r.startswith(("SI", "SÌ", "YES")):
        return True
    if r.startswith("NO"):
        return False
    return None


def per_jarvis(testo, ultimo_detto="", chiedi=None, contesto=None):
    """La frase di seguito era per Jarvis? `chiedi(sistema, testo)` → risposta del modello (o None). Nel dubbio sì:
    perdere una tua frase è peggio che rispondere a una frase della stanza."""
    regola = per_jarvis_senza_modello(testo)
    if regola is not None:
        return regola
    if chiedi is None:
        return True
    try:
        esito = leggi_si_no(chiedi(SISTEMA_CONTESTO, chiedi_contesto(testo, ultimo_detto, contesto)))
    except Exception:
        esito = None
    return True if esito is None else esito
