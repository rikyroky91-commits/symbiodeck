r"""MediaPipe Gesture Recognizer in un processo a parte, per i gesti davanti al tablet (gesti.py, dal 2026-11-30).

A parte perché le librerie native accanto a quelle di Jarvis hanno già fatto cadere un processo (dxcam, 2026-11-24)
e perché mediapipe porta con sé opencv-contrib-python, che nello stesso Python di Jarvis si pesterebbe i piedi con
opencv-python-headless. Le librerie stanno in server\gesti-librerie:

    $env:PIP_USER=0; python -m pip install --upgrade --target server\gesti-librerie -r requirements-gesti.txt

Il modello (gesture_recognizer.task, ~8 MB) si scarica la prima volta nella stessa cartella; ci si può anche mettere
a mano. Protocollo (gesti.Riconoscitore): su stdin [4 byte lunghezza][2 byte rotazione][1 byte richieste][JPEG], su
stdout una riga JSON per fotogramma: {"mani": [{"gesto": "Open_Palm", "p": 0.91, "x": 0.42, "y": 0.37}], "ms": 14}.
La prima riga è {"pronto": true} oppure {"errore": "..."}. Le immagini restano in memoria: niente su disco.

Modalità Ultron (dal 2026-12-04): il byte delle richieste chiede anche i volti (bit 1: BlazeFace, ~2 ms) e chi c'è
(bit 2: EfficientDet-Lite0, persone e animali, ~20-40 ms, al massimo ogni 2 s). Risposta in più:
{"volti": [{"x", "y", "w", "fronte"}], "oggetti": [{"nome": "person", "p": 0.8}]}; "fronte" va da 0 (di profilo) a 1
(guarda dritto il tablet). I due modelli si scaricano al primo uso; se non vanno i gesti funzionano lo stesso
("errore_scena" nella risposta).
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
VOLTI = LIBRERIE / "blaze_face_short_range.tflite"
OGGETTI = LIBRERIE / "efficientdet_lite0.tflite"
SORGENTI_SCENA = {
    VOLTI: ["https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/latest/"
            "blaze_face_short_range.tflite"],
    OGGETTI: ["https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/int8/latest/"
              "efficientdet_lite0.tflite"],
}
CHIEDI_VOLTI, CHIEDI_OGGETTI = 1, 2
# chi conta nella stanza (classi COCO di EfficientDet): il resto (tazze, sedie...) non serve e non si manda
CHI = ["person", "cat", "dog", "bird"]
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


def scarica_modello(modello=MODELLO, sorgenti=SORGENTI, minimo=1_000_000, zip_=True):
    if modello.exists() and (zipfile.is_zipfile(modello) if zip_ else modello.stat().st_size >= minimo):
        return
    LIBRERIE.mkdir(parents=True, exist_ok=True)
    tmp = modello.with_suffix(".tmp")
    ultimo = None
    for url in sorgenti:
        try:
            with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
                while True:
                    pezzo = r.read(65536)
                    if not pezzo:
                        break
                    f.write(pezzo)
            if (zipfile.is_zipfile(tmp) or not zip_) and tmp.stat().st_size > minimo:
                tmp.replace(modello)
                return
            ultimo = f"{url}: file non valido"
        except OSError as e:
            ultimo = f"{url}: {e}"
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"modello non scaricato: mettilo a mano in {modello} ({ultimo})")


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


def fronte(punti):
    """Quanto un volto guarda dritto la telecamera, dai punti di BlazeFace (0 occhio destro, 1 sinistro, 2 naso):
    col viso girato il naso si avvicina a uno dei due occhi. 1 = dritto, 0 = di profilo."""
    if len(punti) < 3:
        return 0.0
    a, b = abs(punti[2].x - punti[0].x), abs(punti[1].x - punti[2].x)
    return round(min(a, b) / max(a, b, 1e-6), 3)


def volti_da(r, larghezza, altezza):
    """DetectionResult di BlazeFace -> [{"x", "y", "w", "fronte"}]: centro e larghezza in 0..1."""
    volti = []
    for d in r.detections:
        bb = d.bounding_box
        volti.append({"x": round((bb.origin_x + bb.width / 2) / larghezza, 3),
                      "y": round((bb.origin_y + bb.height / 2) / max(altezza, 1), 3),
                      "w": round(bb.width / larghezza, 3), "fronte": fronte(d.keypoints or [])})
    return volti


def oggetti_da(r):
    return [{"nome": d.categories[0].category_name, "p": round(float(d.categories[0].score), 2)}
            for d in r.detections if d.categories]


class Scena:
    """Volti e chi c'è (Ultron): i modelli si caricano solo la prima volta che servono."""

    def __init__(self, mp):
        self.mp = mp
        self.volti = self.oggetti = None
        self.errore = ""

    def _volti(self):
        if self.volti is None:
            scarica_modello(VOLTI, SORGENTI_SCENA[VOLTI], 100_000, zip_=False)
            v = self.mp.tasks.vision
            self.volti = v.FaceDetector.create_from_options(v.FaceDetectorOptions(
                base_options=self.mp.tasks.BaseOptions(model_asset_path=str(VOLTI)), min_detection_confidence=0.5))
        return self.volti

    def _oggetti(self):
        if self.oggetti is None:
            scarica_modello(OGGETTI, SORGENTI_SCENA[OGGETTI], 1_000_000, zip_=False)
            v = self.mp.tasks.vision
            self.oggetti = v.ObjectDetector.create_from_options(v.ObjectDetectorOptions(
                base_options=self.mp.tasks.BaseOptions(model_asset_path=str(OGGETTI)), max_results=6,
                score_threshold=0.4, category_allowlist=CHI))
        return self.oggetti

    def guarda(self, immagine, larghezza, altezza, richieste):
        fuori = {}
        try:
            if richieste & CHIEDI_VOLTI:
                fuori["volti"] = volti_da(self._volti().detect(immagine), larghezza, altezza)
            if richieste & CHIEDI_OGGETTI:
                fuori["oggetti"] = oggetti_da(self._oggetti().detect(immagine))
        except Exception as e:      # modello mancante o guasto: i gesti continuano
            self.errore = f"{type(e).__name__}: {e}"[:200]
            fuori["errore_scena"] = self.errore
        return fuori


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
    scena = Scena(mp)
    ultimo_ms = 0
    while True:
        testa = leggi(entrata, 7)
        if testa is None:
            break
        n, rotazione, richieste = struct.unpack(">IHB", testa)
        jpeg = leggi(entrata, n)
        if jpeg is None:
            break
        inizio = time.perf_counter()
        try:
            rgb = immagine(cv2, np, jpeg, rotazione)
            ms = max(ultimo_ms + 1, int(time.monotonic() * 1000))   # in modalità VIDEO deve sempre crescere
            ultimo_ms = ms
            foto = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            r = riconoscitore.recognize_for_video(foto, ms)
            fuori = {"mani": mani_da(r)}
            if richieste:
                fuori.update(scena.guarda(foto, rgb.shape[1], rgb.shape[0], richieste))
            fuori["ms"] = int((time.perf_counter() - inizio) * 1000)
            scrivi(fuori)
        except Exception as e:
            scrivi({"mani": [], "errore": f"{type(e).__name__}: {e}"[:200]})
    try:
        riconoscitore.close()
    except Exception:
        pass


if __name__ == "__main__":
    main()
