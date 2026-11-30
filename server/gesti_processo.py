r"""MediaPipe Gesture Recognizer in un processo a parte, per i gesti davanti al tablet (gesti.py, dal 2026-11-30).

A parte perché le librerie native accanto a quelle di Jarvis hanno già fatto cadere un processo (dxcam, 2026-11-24)
e perché mediapipe porta con sé opencv-contrib-python, che nello stesso Python di Jarvis si pesterebbe i piedi con
opencv-python-headless. Le librerie stanno in server\gesti-librerie:

    $env:PIP_USER=0; python -m pip install --upgrade --target server\gesti-librerie -r requirements-gesti.txt

Il modello (gesture_recognizer.task, ~8 MB) si scarica la prima volta nella stessa cartella; ci si può anche mettere
a mano. Protocollo (gesti.Riconoscitore): su stdin [4 byte lunghezza][2 byte rotazione][1 byte 0][JPEG], su stdout
una riga JSON per fotogramma: {"mani": [{"gesto": "Open_Palm", "p": 0.91, "x": 0.42, "y": 0.37}], "ms": 14}.
La prima riga è {"pronto": true} oppure {"errore": "..."}. Le immagini restano in memoria: niente su disco.
"""
import json
import struct
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

LIBRERIE = Path(__file__).resolve().parent / "gesti-librerie"
MODELLO = LIBRERIE / "gesture_recognizer.task"
SORGENTI = [
    "https://huggingface.co/litert-community/MediaPipe-GestureRecognizer/resolve/main/gesture_recognizer.task",
    "https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/latest/"
    "gesture_recognizer.task",
]
PALMO = (0, 5, 9, 13, 17)   # polso e basi delle dita: il centro della mano, stabile anche quando chiudi le dita
# punti di MediaPipe per ogni dito (esclusi i pollici): (seconda falange, punta)
DITA = ((6, 8), (10, 12), (14, 16), (18, 20))


def _d(a, b):
    return ((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5


def dita_alzate(punti):
    """"01001" = pollice, indice, medio, anulare, mignolo alzati o no, e il pizzico (punta del pollice sulla punta
    dell'indice: il cerchio dell'ok). Distanze dal polso, quindi va bene anche con la mano girata."""
    polso, palmo = punti[0], max(_d(punti[0], punti[9]), 1e-6)
    pollice = _d(punti[4], punti[5]) > 0.55 * palmo and _d(punti[4], polso) > _d(punti[3], polso)
    altre = [_d(punti[punta], polso) > 1.1 * _d(punti[falange], polso) for falange, punta in DITA]
    dita = "".join("1" if a else "0" for a in [pollice] + altre)
    return dita, _d(punti[4], punti[8]) < 0.3 * palmo


def scarica_modello():
    if MODELLO.exists() and zipfile.is_zipfile(MODELLO):
        return
    LIBRERIE.mkdir(parents=True, exist_ok=True)
    tmp = MODELLO.with_suffix(".tmp")
    ultimo = None
    for url in SORGENTI:
        try:
            with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
                while True:
                    pezzo = r.read(65536)
                    if not pezzo:
                        break
                    f.write(pezzo)
            if zipfile.is_zipfile(tmp) and tmp.stat().st_size > 1_000_000:
                tmp.replace(MODELLO)
                return
            ultimo = f"{url}: file non valido"
        except OSError as e:
            ultimo = f"{url}: {e}"
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"modello non scaricato: mettilo a mano in {MODELLO} ({ultimo})")


def immagine(cv2, np, jpeg, rotazione):
    """JPEG -> RGB dritto. La rotazione è quella dell'EXIF del tablet: gradi in senso orario per vederla dritta."""
    bgr = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if bgr is None:
        raise ValueError("JPEG non leggibile")
    giri = (rotazione // 90) % 4
    if giri:
        bgr = np.rot90(bgr, k=-giri)
    return np.ascontiguousarray(bgr[:, :, ::-1])


def mani_da(r):
    """GestureRecognizerResult -> [{"gesto", "p", "x", "y", "dita", "pizzico", "s"}], centro del palmo in 0..1."""
    mani = []
    for i, punti in enumerate(r.hand_landmarks):
        migliore = r.gestures[i][0] if i < len(r.gestures) and r.gestures[i] else None
        dita, pizzico = dita_alzate(punti)
        mani.append({"gesto": migliore.category_name if migliore else "None",
                     "p": round(float(migliore.score), 3) if migliore else 0.0,
                     "x": round(sum(punti[k].x for k in PALMO) / len(PALMO), 4),
                     "y": round(sum(punti[k].y for k in PALMO) / len(PALMO), 4),
                     "dita": dita, "pizzico": pizzico,
                     # grandezza della mano (polso -> base del medio): cresce se la spingi verso il tablet
                     "s": round(_d(punti[0], punti[9]), 4)})
    return mani


def leggi(flusso, n):
    dati = b""
    while len(dati) < n:
        pezzo = flusso.read(n - len(dati))
        if not pezzo:
            return None
        dati += pezzo
    return dati


def main():
    uscita = sys.stdout.buffer
    sys.stdout = sys.stderr            # quello che stampano le librerie non deve rompere le risposte
    entrata = sys.stdin.buffer

    def scrivi(d):
        uscita.write(json.dumps(d).encode("ascii") + b"\n")
        uscita.flush()

    sys.path.insert(0, str(LIBRERIE))
    try:
        import cv2
        import mediapipe as mp
        import numpy as np
        scarica_modello()
        vision = mp.tasks.vision
        opzioni = vision.GestureRecognizerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(MODELLO)),
            running_mode=vision.RunningMode.VIDEO, num_hands=1,
            min_hand_detection_confidence=0.5, min_hand_presence_confidence=0.5, min_tracking_confidence=0.5)
        riconoscitore = vision.GestureRecognizer.create_from_options(opzioni)
    except ImportError as e:
        scrivi({"errore": f"librerie mancanti ({e.name}): installa requirements-gesti.txt in server\\gesti-librerie"})
        return
    except Exception as e:
        scrivi({"errore": f"{type(e).__name__}: {e}"[:300]})
        return
    scrivi({"pronto": True, "mediapipe": getattr(mp, "__version__", "?")})
    ultimo_ms = 0
    while True:
        testa = leggi(entrata, 7)
        if testa is None:
            break
        n, rotazione, _ = struct.unpack(">IHB", testa)
        jpeg = leggi(entrata, n)
        if jpeg is None:
            break
        inizio = time.perf_counter()
        try:
            rgb = immagine(cv2, np, jpeg, rotazione)
            ms = max(ultimo_ms + 1, int(time.monotonic() * 1000))   # in modalità VIDEO deve sempre crescere
            ultimo_ms = ms
            r = riconoscitore.recognize_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ms)
            scrivi({"mani": mani_da(r), "ms": int((time.perf_counter() - inizio) * 1000)})
        except Exception as e:
            scrivi({"mani": [], "errore": f"{type(e).__name__}: {e}"[:200]})
    try:
        riconoscitore.close()
    except Exception:
        pass


if __name__ == "__main__":
    main()
