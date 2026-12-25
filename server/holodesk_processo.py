"""Tracking mani 2D/3D (fino a 2 mani, 21 punti) in locale tramite OpenCV DNN e modelli ONNX Apache-2.0.

Fonti dei modelli (OpenCV Model Zoo, https://github.com/opencv/opencv_zoo):
- `palm_detection_mediapipe_2023feb.onnx` (Apache-2.0, sha256 `78ff51c38496b7fc8b8ebdb6cc8c1abb02fa6c38427c6848254cdaba57fcce7c`)
- `handpose_estimation_mediapipe_2023feb.onnx` (Apache-2.0, sha256 `db0898ae717b76b075d9bf563af315b29562e11f8df5027a1ef07b02bef6d81c`)
- Facoltativo per parallasse viso / Face Lock: `face_detection_yunet_2023mar.onnx` (MIT) e
  `face_recognition_sface_2021dec_int8.onnx` (Apache-2.0).

Non richiede `mediapipe`: usa `opencv-python-headless` già in `requirements-jarvis.txt`.
Nessuna immagine lascia il PC.

Come segue una mano (rifatto il 2026-12-25, «ancora troppo imprecisi»):
- il rilevatore di palmi cerca, poi la mano si segue dal riquadro dei suoi stessi 21 punti (come fa MediaPipe). Prima il
  ritaglio veniva ogni volta dal rilevatore a 192 px, che balla di suo, e il tremolio finiva nel puntatore;
- i 21 punti si leggono dal fotogramma intero (1280×720), non da una copia a 640×360; se non si vede nessuna mano si
  cerca anche in un ritaglio ingrandito, per le mani lontane;
- le distanze sono in proporzioni vere (l'inquadratura è 16:9: prima quelle orizzontali valevano la metà) e la misura
  del palmo non cambia inclinando la mano (si confrontano i punti con quelli 3D in metri del modello);
- il puntatore ha un solo filtro, One Euro (G. Casiez, N. Roussel, D. Vogel, CHI 2012), che conta il tempo vero e non i
  fotogrammi: fermo quando la mano è ferma, senza ritardo quando corre.
"""
from __future__ import annotations

import hashlib
import math
import time
import urllib.request
from collections import deque
from pathlib import Path

CARTELLA_MODELLI = Path(__file__).resolve().parent / "holodesk-modelli"

MODELLI = {
    "palm_detection_mediapipe_2023feb.onnx": (
        "78ff51c38496b7fc8b8ebdb6cc8c1abb02fa6c38427c6848254cdaba57fcce7c",
        "https://github.com/opencv/opencv_zoo/raw/main/models/palm_detection_mediapipe/palm_detection_mediapipe_2023feb.onnx",
    ),
    "handpose_estimation_mediapipe_2023feb.onnx": (
        "db0898ae717b76b075d9bf563af315b29562e11f8df5027a1ef07b02bef6d81c",
        "https://github.com/opencv/opencv_zoo/raw/main/models/handpose_estimation_mediapipe/handpose_estimation_mediapipe_2023feb.onnx",
    ),
    "face_detection_yunet_2023mar.onnx": (
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    ),
    "face_recognition_sface_2021dec_int8.onnx": (
        "2b0e941e6f16cc048c20aee0c8e31f569118f65d702914540f7bfdc14048d78a",
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec_int8.onnx",
    ),
}

INDICI_DITA = ((6, 8), (10, 12), (14, 16), (18, 20))
INDICI_PALMO = (0, 5, 9, 13, 17)
CONNESSIONI_MANO = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
)


def _sha256(percorso: Path) -> str:
    h = hashlib.sha256()
    with open(percorso, "rb") as f:
        for pezzo in iter(lambda: f.read(65536), b""):
            h.update(pezzo)
    return h.hexdigest()


def assicura_modelli(nomi=("palm_detection_mediapipe_2023feb.onnx",
                           "handpose_estimation_mediapipe_2023feb.onnx"),
                     cartella: Path | None = None) -> dict:
    dest = Path(cartella or CARTELLA_MODELLI)
    dest.mkdir(parents=True, exist_ok=True)
    mancanti: list[str] = []
    for nome in nomi:
        atteso, url = MODELLI[nome]
        p = dest / nome
        if p.is_file() and _sha256(p) == atteso:
            continue
        tmp = p.with_suffix(".tmp")
        try:
            with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
                while True:
                    b = r.read(65536)
                    if not b:
                        break
                    f.write(b)
            if _sha256(tmp) == atteso:
                tmp.replace(p)
            else:
                tmp.unlink(missing_ok=True)
                mancanti.append(f"{nome} (hash non valido)")
        except Exception as e:
            tmp.unlink(missing_ok=True)
            mancanti.append(f"{nome} ({e})")
    return {"ok": not mancanti, "mancanti": mancanti, "cartella": str(dest)}


def _genera_ancore():
    """Genera le 2016 ancore SSD per MediaPipe Palm Detection 192×192 (stride 8 ×2 + stride 16 ×6)."""
    import numpy as np
    ancore = []
    for passo, rep in ((8, 2), (16, 6)):
        g = 192 // passo
        for y in range(g):
            cy = (y + 0.5) / g
            for x in range(g):
                cx = (x + 0.5) / g
                for _ in range(rep):
                    ancore.append((cx, cy))
    return np.asarray(ancore, dtype=np.float32)


def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


SOGLIE_PIZZICO = (0.28, 0.46)       # chiuso sotto la prima, riaperto sopra la seconda (in palmi); «Calibra» le adatta


def misura_palmo(lm, mondo=None) -> float:
    """Polso -> base del medio, nelle unità di `lm`. Coi punti 3D del modello (`mondo`, metri) la misura resta la stessa
    anche inclinando la mano: scala = quanto sono grandi i punti sullo schermo rispetto a quelli veri."""
    diretto = _dist(lm[0], lm[9])
    if not mondo:
        return max(diretto, 1e-4)

    def ampiezza(p):        # solo i punti del palmo, che è rigido: le dita piegate non devono cambiare la misura
        p = [p[i] for i in INDICI_PALMO]
        mx, my = sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p)
        return math.sqrt(sum((q[0] - mx) ** 2 + (q[1] - my) ** 2 for q in p))
    vera = math.dist(mondo[0], mondo[9])
    amp = ampiezza(mondo)
    if vera < 0.02 or amp < 1e-3:
        return max(diretto, 1e-4)
    return max(ampiezza(lm) / amp * vera, diretto, 1e-4)


def classifica_gesto(lm: list[list[float]], era_pizzico: bool = False, aspetto: float = 1.0, mondo=None,
                     soglie: tuple[float, float] = SOGLIE_PIZZICO) -> dict:
    """Analizza i 21 landmark normalizzati (0..1) e restituisce gesto, dita alzate, pizzico e cursore.

    `aspetto` = larghezza / altezza dell'inquadratura (le misure sono in altezze), `mondo` = i 21 punti 3D in metri."""
    norm = lm
    lm = [(p[0] * aspetto, p[1]) for p in norm]
    polso = lm[0]
    palmo = misura_palmo(lm, mondo)
    pollice_aperto = _dist(lm[4], lm[5]) > 0.62 * palmo and _dist(lm[4], polso) > _dist(lm[3], polso)
    altre = [_dist(lm[punta], polso) > 1.12 * _dist(lm[fal], polso) for fal, punta in INDICI_DITA]
    dita = [pollice_aperto] + altre
    dita_str = "".join("1" if x else "0" for x in dita)

    # Pizzico con isteresi (pollice+indice = clic/trascina, pollice+medio = clic destro). Dal vivo il 2026-12-19: pizzichi
    # veri 0,06-0,25 e indice piegato abbassando la mano 0,29-0,31, che dava clic falsi
    dist_pizzico = _dist(lm[4], lm[8]) / palmo
    if mondo and not era_pizzico:
        # dita puntate verso la camera: sullo schermo le punte si coprono, nello spazio sono lontane
        vera = max(math.dist(mondo[0], mondo[9]), 0.02)
        dist_pizzico = max(dist_pizzico, 0.5 * math.dist(mondo[4], mondo[8]) / vera)
    pizzico = dist_pizzico < (soglie[1] if era_pizzico else soglie[0])
    if pizzico and not era_pizzico and not any(altre) and _dist(lm[8], lm[5]) < 0.5 * palmo:
        pizzico = False         # pugno: il pollice sta sopra l'indice, ma l'indice è chiuso contro il palmo
    dist_medio = _dist(lm[4], lm[12]) / palmo
    # pollice+medio = clic destro solo con anulare o mignolo stesi (come un «OK» col medio). Con il solo indice alzato il
    # pollice appoggia sul medio piegato: prima diventava pinch_medio e puntare col dito faceva clic destri (provato
    # dal vivo il 2026-12-19 con la Depstech)
    pinch_medio = (not pizzico) and dist_medio < 0.34 and (altre[2] or altre[3])

    cx = sum(norm[i][0] for i in INDICI_PALMO) / len(INDICI_PALMO)
    cy = sum(norm[i][1] for i in INDICI_PALMO) / len(INDICI_PALMO)
    # Cursore sulle nocche di indice e medio (5 e 9): non si muovono quando pizzichi o pieghi il dito. Con la punta
    # dell'indice il cursore saltava a ogni pizzico (punta -> punto medio) e scendeva piegando il dito (2026-12-19)
    ux = (norm[5][0] + norm[9][0]) * 0.5
    uy = (norm[5][1] + norm[9][1]) * 0.5

    gesto = "neutro"
    if pizzico:
        gesto = "pinch"
    elif pinch_medio:
        gesto = "pinch_medio"
    elif dita_str in ("11111", "01111"):
        # con la mano aperta verso la webcam il pollice spesso non risulta «aperto» (dal vivo usciva sempre 01111):
        # resta mano aperta, così lo swipe funziona
        gesto = "mano_aperta"
    elif dita_str == "00000":
        gesto = "pugno"
    elif dita_str == "01000":
        gesto = "indice"
    elif dita_str in ("01100", "11100"):
        gesto = "vittoria"      # col pollice piegato di lato la V usciva «tre dita» e il menu non si apriva
    elif dita_str == "10000":
        # Pollice su o giù rispetto alla base del pollice/polso
        dy = lm[4][1] - lm[2][1]
        gesto = "pollice_su" if dy < -0.25 * palmo else ("pollice_giu" if dy > 0.25 * palmo else "neutro")
    elif dita_str == "01110":
        gesto = "tre_dita"

    return {
        "gesto": gesto,
        "dita": dita_str,
        "pizzico": bool(pizzico),
        "pinch_medio": bool(pinch_medio),
        "dist_pizzico": round(dist_pizzico, 3),
        "dist_medio": round(dist_medio, 3),
        "palmo_scala": round(palmo, 4),
        "centro": [round(cx, 4), round(cy, 4)],
        "cursore": [round(ux, 5), round(uy, 5)],
    }


class _OneEuro:
    """Filtro One Euro su un punto 2D: taglio basso a mano ferma (niente tremolio), alto a mano veloce (niente ritardo).

    I valori sono in palmi al secondo, così vale lo stesso vicino e lontano dalla camera."""

    def __init__(self, taglio: float = 1.1, beta: float = 4.0, taglio_vel: float = 2.0):
        self.taglio, self.beta, self.taglio_vel = taglio, beta, taglio_vel
        self.azzera()

    def azzera(self) -> None:
        self.x = self.y = self.t = None
        self.vx = self.vy = 0.0

    @staticmethod
    def _alfa(taglio, dt):
        k = 2 * math.pi * taglio * dt
        return k / (k + 1)

    def aggiorna(self, xy, t: float, unita: float = 1.0, aspetto: float = 1.0) -> list[float]:
        """`unita` = quanto è lungo un palmo nelle coordinate di xy (in altezze dell'inquadratura)."""
        x, y = float(xy[0]), float(xy[1])
        if self.x is None or t - self.t > 0.4:
            self.x, self.y, self.t, self.vx, self.vy = x, y, t, 0.0, 0.0
            return [x, y]
        dt = min(0.2, max(1e-3, t - self.t))
        self.t = t
        a = self._alfa(self.taglio_vel, dt)
        self.vx += a * ((x - self.x) / dt - self.vx)
        self.vy += a * ((y - self.y) / dt - self.vy)
        vel = math.hypot(self.vx * aspetto, self.vy) / max(1e-3, unita)
        a = self._alfa(self.taglio + self.beta * vel, dt)
        self.x += a * (x - self.x)
        self.y += a * (y - self.y)
        return [round(self.x, 5), round(self.y, 5)]


def schiarisci(img):
    """Al buio (media sotto 73) alza la luce prima del riconoscimento: errore sui punti da 2,6 a 1,4 px a media 20."""
    import cv2
    guadagno = min(6.0, 95.0 / max(4.0, float(img[::16, ::16].mean())))
    return cv2.convertScaleAbs(img, alpha=guadagno) if guadagno > 1.3 else img


class TrackerMani:
    """Motore locale ONNX per il rilevamento fino a 2 mani a ~20–30 fps con OpenCV DNN."""

    RICERCA_OGNI = 4            # con una mano già seguita, la seconda si cerca un fotogramma su quattro

    def __init__(self, cartella_modelli: Path | None = None, soglia_palmo: float = 0.55,
                 soglia_mano: float = 0.5, massimo_mani: int = 2):
        self.cartella = Path(cartella_modelli or CARTELLA_MODELLI)
        self.soglia_palmo = soglia_palmo
        self.soglia_mano = soglia_mano
        self.massimo_mani = massimo_mani
        self._palm_net = None
        self._hand_net = None
        self._ancore = None
        self._era_pizzico = [False, False]
        self._filtri = [_OneEuro(), _OneEuro()]
        self.soglie = SOGLIE_PIZZICO    # le adatta «Calibra» alla mano di chi usa (holodesk.py)
        self._seguite: list[tuple] = []         # riquadri delle mani viste nel fotogramma prima
        self._giro = 0
        self._gesto_prec = ["", ""]
        self._gesto_da = [0.0, 0.0]
        self._storia_palmo = [deque(maxlen=10), deque(maxlen=10)]
        self._ultimo_swipe = 0.0

    def pronto(self) -> bool:
        return (
            (self.cartella / "palm_detection_mediapipe_2023feb.onnx").is_file()
            and (self.cartella / "handpose_estimation_mediapipe_2023feb.onnx").is_file()
        )

    def _carica(self) -> bool:
        if self._palm_net is not None and self._hand_net is not None:
            return True
        if not self.pronto():
            return False
        import cv2
        self._palm_net = cv2.dnn.readNetFromONNX(str(self.cartella / "palm_detection_mediapipe_2023feb.onnx"))
        self._hand_net = cv2.dnn.readNetFromONNX(str(self.cartella / "handpose_estimation_mediapipe_2023feb.onnx"))
        self._ancore = _genera_ancore()
        return True

    @staticmethod
    def _riquadro_dai_punti(pts) -> tuple:
        """Il prossimo riquadro da guardare, dai 21 punti di adesso in pixel (come landmarks_to_roi di MediaPipe): dita
        in su, centrato sulla mano, il doppio del palmo e delle prime falangi."""
        ax = (pts[5][0] + pts[13][0] + 2 * pts[9][0]) / 4 - pts[0][0]
        ay = (pts[5][1] + pts[13][1] + 2 * pts[9][1]) / 4 - pts[0][1]
        ang = math.atan2(ay, ax) + math.pi / 2
        c, se = math.cos(-ang), math.sin(-ang)
        # le punte delle dita non contano: chiudendo la mano il riquadro (e quindi la lettura) farebbe un salto
        rot = [(pts[i][0] * c - pts[i][1] * se, pts[i][0] * se + pts[i][1] * c)
               for i in (0, 1, 2, 3, 5, 6, 9, 10, 13, 14, 17, 18)]
        x0, x1 = min(p[0] for p in rot), max(p[0] for p in rot)
        y0, y1 = min(p[1] for p in rot), max(p[1] for p in rot)
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2 - 0.1 * (y1 - y0)
        return (mx * c + my * se, -mx * se + my * c, 2.0 * max(x1 - x0, y1 - y0), ang, 1.0)

    @staticmethod
    def _stessa_mano(a, b) -> bool:
        return math.hypot(a[0] - b[0], a[1] - b[1]) < 0.32 * max(a[2], b[2])

    def _cerca_palmi(self, img_rgb) -> list:
        """Palmi nell'inquadratura intera; se non ce n'è, anche in un ritaglio quadrato ingrandito (a turno sinistra,
        centro e destra): una mano a due metri nell'immagine intera a 192 px è grande sei pixel."""
        palmi = self._rileva_palmi(img_rgb)
        h, w = img_rgb.shape[:2]
        if palmi or self._seguite or h < 480 or w <= h:
            return palmi
        lato = int(h * 0.75)
        x0 = [(w - lato) // 2, 0, (w - lato) // 2, w - lato][self._giro % 4]
        y0 = (h - lato) // 2
        return [(p[0] + x0, p[1] + y0) + tuple(p[2:]) for p in self._rileva_palmi(img_rgb[y0:y0 + lato, x0:x0 + lato])]

    def _trova_mani(self, img_rgb) -> list[dict]:
        """Le mani del fotogramma: prima quelle già seguite, poi (se ne manca una) quelle nuove."""
        self._giro += 1
        mani: list[dict] = []

        def prova(riquadro):
            m = self._stima_mano(img_rgb, riquadro)
            if m is None or any(self._stessa_mano(m["riquadro"], altra["riquadro"]) for altra in mani):
                return
            mani.append(m)
        for riq in self._seguite:
            prova(riq)
        if len(mani) < self.massimo_mani and (not mani or self._giro % self.RICERCA_OGNI == 0):
            for p in self._cerca_palmi(img_rgb):
                if len(mani) >= self.massimo_mani:
                    break
                if not any(self._stessa_mano(p, m["riquadro"]) for m in mani):
                    prova(p)
        self._seguite = [m["riquadro"] for m in mani]
        return mani

    def _rileva_palmi(self, img_rgb):
        import cv2
        import numpy as np
        h, w = img_rgb.shape[:2]
        lato = max(h, w)
        pad_h = (lato - h) // 2
        pad_w = (lato - w) // 2
        quadro = np.zeros((lato, lato, 3), dtype=np.uint8)
        quadro[pad_h:pad_h + h, pad_w:pad_w + w] = img_rgb
        piccola = cv2.resize(quadro, (192, 192), interpolation=cv2.INTER_LINEAR)
        blob = (piccola.astype(np.float32) / 255.0)[None, ...]
        self._palm_net.setInput(blob)
        uscite = self._palm_net.forward(self._palm_net.getUnconnectedOutLayersNames())
        # OpenCV 5 può restituire le uscite in qualsiasi ordine: distinguiamo per forma
        reg, conf = None, None
        for u in uscite:
            if u.shape[-1] == 18:
                reg = u[0]
            elif u.shape[-1] == 1:
                conf = u[0, :, 0]
        if reg is None or conf is None:
            return []
        logit = np.clip(conf, -50.0, 50.0)
        punteggi = 1.0 / (1.0 + np.exp(-logit))
        idx = np.where(punteggi >= self.soglia_palmo)[0]
        if idx.size == 0:
            return []
        reg_s = reg[idx]
        anc_s = self._ancore[idx]
        scores_s = punteggi[idx]

        cx = reg_s[:, 0] / 192.0 + anc_s[:, 0]
        cy = reg_s[:, 1] / 192.0 + anc_s[:, 1]
        bw = reg_s[:, 2] / 192.0
        bh = reg_s[:, 3] / 192.0
        kp = reg_s[:, 4:].reshape(-1, 7, 2) / 192.0 + anc_s[:, None, :]

        boxes = [[float(cx[i] - bw[i] * 0.5), float(cy[i] - bh[i] * 0.5),
                  float(bw[i]), float(bh[i])] for i in range(len(idx))]
        keep = cv2.dnn.NMSBoxes(boxes, scores_s.tolist(), self.soglia_palmo, 0.3)
        if len(keep) == 0:
            return []
        keep = np.asarray(keep).reshape(-1)[:self.massimo_mani]
        ris = []
        for k in keep:
            # Converte da quadro padded a coordinate reali px immagine
            sx, sy = (cx[k] * lato - pad_w), (cy[k] * lato - pad_h)
            w_px, h_px = bw[k] * lato, bh[k] * lato
            k0 = (kp[k, 0, 0] * lato - pad_w, kp[k, 0, 1] * lato - pad_h)  # polso
            k2 = (kp[k, 2, 0] * lato - pad_w, kp[k, 2, 1] * lato - pad_h)  # base medio
            angolo = math.atan2(k2[1] - k0[1], k2[0] - k0[0]) + math.pi / 2.0
            shift_y = -0.4 * h_px
            dx = shift_y * (-math.sin(angolo))
            dy = shift_y * math.cos(angolo)
            ris.append((float(sx + dx), float(sy + dy), float(max(w_px, h_px) * 2.6), float(angolo),
                        float(scores_s[k])))
        return ris

    def _stima_mano(self, img_rgb, palmo):
        import cv2
        import numpy as np
        h, w = img_rgb.shape[:2]
        cx, cy, lato, angolo, _sc = palmo
        lato = max(32.0, lato)
        cos_a, sin_a = math.cos(-angolo), math.sin(-angolo)
        # Matrice affine 224×224 -> immagine (e inversa per i landmark)
        scala = 224.0 / lato
        M = np.array([
            [cos_a * scala, -sin_a * scala, 112.0 - (cx * cos_a - cy * sin_a) * scala],
            [sin_a * scala,  cos_a * scala, 112.0 - (cx * sin_a + cy * cos_a) * scala],
        ], dtype=np.float32)
        crop = cv2.warpAffine(img_rgb, M, (224, 224), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
        blob = (crop.astype(np.float32) / 255.0)[None, ...]
        self._hand_net.setInput(blob)
        nomi = self._hand_net.getUnconnectedOutLayersNames()
        # per nome, non per ordine: Identity = punti nel ritaglio (0..224), _1 = c'è una mano, _2 = quale, _3 = punti 3D
        # in metri. Due uscite hanno la stessa forma e OpenCV 5 non garantisce in che ordine le dà
        per_nome = {str(n).split(":")[0]: u for n, u in zip(nomi, self._hand_net.forward(nomi))}
        lm_arr = per_nome.get("Identity")
        if lm_arr is None or lm_arr.size != 63:
            return None
        lm_arr = lm_arr.reshape(21, 3)
        conf_val = float(per_nome["Identity_1"].reshape(-1)[0]) if "Identity_1" in per_nome else 0.0
        hand_val = float(per_nome["Identity_2"].reshape(-1)[0]) if "Identity_2" in per_nome else 0.5
        if conf_val < self.soglia_mano:
            return None
        mondo = per_nome.get("Identity_3")
        mondo = [[float(v) for v in p] for p in mondo.reshape(21, 3)] if mondo is not None and mondo.size == 63 else None
        if mondo and math.dist(mondo[0], mondo[9]) < 0.02:
            mondo = None
        M_inv = cv2.invertAffineTransform(M)
        pts_norm, pts_px = [], []
        # numeri Python, non numpy: M_inv è float32 e con NumPy 2 i conti restano float32, che json non sa scrivere.
        # Appena compariva una mano cadevano lo stato, il flusso della pagina e il pacchetto di Touch OS (2026-12-19)
        mi = [[float(v) for v in riga] for riga in M_inv]
        for i in range(21):
            x224, y224, z224 = float(lm_arr[i, 0]), float(lm_arr[i, 1]), float(lm_arr[i, 2])
            xi = mi[0][0] * x224 + mi[0][1] * y224 + mi[0][2]
            yi = mi[1][0] * x224 + mi[1][1] * y224 + mi[1][2]
            pts_px.append((xi, yi))
            # z sulla stessa scala di x (0..1 della larghezza): il ritaglio è largo `lato` pixel su 224
            pts_norm.append([round(max(0.0, min(1.0, xi / w)), 5),
                             round(max(0.0, min(1.0, yi / h)), 5),
                             round(z224 * lato / 224.0 / w, 4)])
        return {"punti": pts_norm, "conf": round(float(conf_val), 3), "mondo": mondo,
                "riquadro": self._riquadro_dai_punti(pts_px),
                "lato": "destra" if hand_val >= 0.5 else "sinistra"}

    def _assegna_slot(self, stimate: list, t_ora: float) -> list[int]:
        """Ogni mano tiene il suo slot da un fotogramma all'altro (il rilevatore le dà in ordine di punteggio, che
        cambia: prima le due mani si scambiavano filtri, pizzico e puntatore a ogni fotogramma)."""
        centri = [((m["punti"][0][0] + m["punti"][9][0]) / 2, (m["punti"][0][1] + m["punti"][9][1]) / 2)
                  for m in stimate]
        prec = getattr(self, "_centri_slot", [None, None])
        vivi = [c if c is not None and t_ora - c[2] <= 0.5 else None for c in prec]

        def costo(c, s):
            return 0.05 if vivi[s] is None else math.hypot(c[0] - vivi[s][0], c[1] - vivi[s][1])

        if len(centri) == 1:
            slot = [min((0, 1), key=lambda s: (vivi[s] is None, costo(centri[0], s)))]
        elif len(centri) == 2:
            dritto = costo(centri[0], 0) + costo(centri[1], 1)
            storto = costo(centri[0], 1) + costo(centri[1], 0)
            slot = [0, 1] if dritto <= storto else [1, 0]
        else:
            slot = []
        for c, s in zip(centri, slot):
            prec[s] = (c[0], c[1], t_ora)
        self._centri_slot = prec
        return slot

    def analizza(self, frame_bgr, specchia: bool = True, ora: float | None = None) -> dict:
        """Analizza un frame BGR e restituisce mani, gesti, cursore smussato ed eventuali swipe."""
        t0 = time.monotonic()
        t_ora = t0 if ora is None else ora
        if frame_bgr is None or not self._carica():
            return {"mani": [], "swipe": "", "ms": 0.0, "modelli_pronti": self.pronto()}
        import cv2
        img = schiarisci(cv2.flip(frame_bgr, 1) if specchia else frame_bgr)
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        aspetto = rgb.shape[1] / max(1, rgb.shape[0])
        mani_out = []
        swipe = ""
        stimate = self._trova_mani(rgb)
        for m, slot in zip(stimate, self._assegna_slot(stimate, t_ora)):
            info = classifica_gesto(m["punti"], era_pizzico=self._era_pizzico[slot], aspetto=aspetto,
                                    mondo=m["mondo"], soglie=self.soglie)
            self._era_pizzico[slot] = info["pizzico"]
            cursore = self._filtri[slot].aggiorna(info["cursore"], t_ora, info["palmo_scala"], aspetto)
            if info["gesto"] != self._gesto_prec[slot]:
                self._gesto_prec[slot] = info["gesto"]
                self._gesto_da[slot] = t_ora
            tenuta_ms = int((t_ora - self._gesto_da[slot]) * 1000)

            # Rileva swipe con mano aperta
            storia = self._storia_palmo[slot]
            if info["gesto"] == "mano_aperta":
                storia.append((t_ora, info["centro"][0], info["centro"][1]))
                if len(storia) >= 4 and (t_ora - self._ultimo_swipe) > 0.75:
                    t_i, xi, yi = storia[0]
                    dt = t_ora - t_i
                    if 0.08 <= dt <= 0.65:
                        dx, dy = info["centro"][0] - xi, info["centro"][1] - yi
                        if abs(dx) > 0.22 and abs(dx) > 1.6 * abs(dy):
                            swipe = "swipe_dx" if dx > 0 else "swipe_sx"
                            self._ultimo_swipe = t_ora
                            storia.clear()
                        elif abs(dy) > 0.22 and abs(dy) > 1.6 * abs(dx):
                            swipe = "swipe_giu" if dy > 0 else "swipe_su"
                            self._ultimo_swipe = t_ora
                            storia.clear()
            else:
                storia.clear()

            mani_out.append({
                "slot": slot,
                "lato": m["lato"],
                "conf": m["conf"],
                "punti": m["punti"],
                **info,
                "cursore": cursore,
                "inizio_gesto": round(self._gesto_da[slot], 3),
                "tenuta_ms": tenuta_ms,
            })

        # Se una mano sparisce, resetta stato del suo slot
        slot_visti = {m["slot"] for m in mani_out}
        for s in (0, 1):
            if s not in slot_visti:
                self._era_pizzico[s] = False
                self._gesto_prec[s] = ""
                self._gesto_da[s] = 0.0
                self._filtri[s].azzera()
                self._storia_palmo[s].clear()

        mani_out.sort(key=lambda m: m["slot"])
        return {
            "mani": mani_out,
            "swipe": swipe,
            "ms": round((time.monotonic() - t0) * 1000.0, 1),
            "modelli_pronti": True,
        }
