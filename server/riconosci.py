"""Persona, animale o altro nella foto della sentinella (2026-12-23, piano punto 22). Tutto sul PC, niente internet.

Modello NanoDet-Plus di OpenCV Zoo (Apache-2.0, 3,8 MB, 80 oggetti di COCO) con OpenCV, già installato per i gesti.
Non sta nella repo: si scarica una volta dalle impostazioni («Installa il riconoscimento») e si controlla l'impronta.
Senza modello la sentinella funziona come prima e avvisa per ogni movimento.
La decodifica segue nanodet.py di OpenCV Zoo.
"""
import hashlib
import threading
import urllib.request
from pathlib import Path

CARTELLA = Path(__file__).resolve().parent / "holodesk-modelli"
NOME = "object_detection_nanodet_2022nov.onnx"
SHA256 = "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186"
URL = "https://github.com/opencv/opencv_zoo/raw/main/models/object_detection_nanodet/" + NOME
LATO, PASSI, REG = 416, (8, 16, 32), 7
SOGLIA = 0.45
PERSONA, ANIMALI = 0, range(14, 24)          # classi di COCO: 0 persona, 14-23 dall'uccello alla giraffa


def riassumi(trovati):
    """[(classe, fiducia)] -> {"cosa": "persona"|"animale"|"altro", "fiducia"}. Una persona vale più di un animale."""
    for cosa, classi in (("persona", (PERSONA,)), ("animale", ANIMALI)):
        f = [c for k, c in trovati if k in classi and c >= SOGLIA]
        if f:
            return {"cosa": cosa, "fiducia": round(max(f), 2)}
    return {"cosa": "altro", "fiducia": None}


def decodifica(uscite, soglia=SOGLIA):
    """Le uscite della rete -> [(classe, fiducia, (x1, y1, x2, y2))] nel quadrato di 416 punti, senza doppioni."""
    import cv2
    import numpy as np
    riquadri, punteggi = [], []
    # OpenCV 5 dà prima tutte le classi e poi tutte le distanze, altre versioni le alternano: si abbinano per forma
    per_forma = {u.shape[-2:]: u for u in uscite}
    for passo in PASSI:
        n = LATO // passo
        classi, distanze = per_forma[(n * n, 80)].reshape(n * n, 80), per_forma[(n * n, 4 * (REG + 1))].reshape(-1, REG + 1)
        e = np.exp(distanze - distanze.max(axis=1, keepdims=True))
        d = ((e / e.sum(axis=1, keepdims=True)) @ np.arange(REG + 1)).reshape(-1, 4) * passo
        xx, yy = np.meshgrid(np.arange(n) * passo, np.arange(n) * passo)
        cx, cy = xx.ravel() + 0.5 * (passo - 1), yy.ravel() + 0.5 * (passo - 1)
        riquadri.append(np.clip(np.column_stack((cx - d[:, 0], cy - d[:, 1], cx + d[:, 2], cy + d[:, 3])), 0, LATO))
        punteggi.append(classi)
    riquadri, punteggi = np.concatenate(riquadri), np.concatenate(punteggi)
    classe, fiducia = punteggi.argmax(axis=1), punteggi.max(axis=1)
    wh = riquadri.copy()
    wh[:, 2:] -= wh[:, :2]
    tieni = cv2.dnn.NMSBoxes(wh.tolist(), fiducia.astype(float).tolist(), soglia, 0.6)
    return [(int(classe[i]), float(fiducia[i]), tuple(float(v) for v in riquadri[i])) for i in np.array(tieni).ravel()]


class Riconoscitore:
    def __init__(self, cartella=CARTELLA, log=print):
        self.file, self.log = Path(cartella) / NOME, log
        self._rete = None
        self._blocco = threading.Lock()
        self._installa = threading.Lock()
        self.errore = None

    def pronto(self):
        return self.file.is_file()

    def stato(self):
        return {"pronto": self.pronto(), "errore": self.errore}

    def installa(self, apri=urllib.request.urlopen):
        """Scarica il modello (3,8 MB) e lo tiene solo se l'impronta è quella attesa."""
        with self._installa:
            if self.pronto():
                return self.stato()
            tmp = self.file.with_suffix(".tmp")
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                with apri(URL, timeout=60) as r:
                    dati = r.read(20 * 2**20)
                if hashlib.sha256(dati).hexdigest() != SHA256:
                    raise ValueError("il file scaricato non è quello atteso")
                tmp.write_bytes(dati)
                tmp.replace(self.file)
                self.errore = None
                self.log("sentinella: riconoscimento installato")
            except (OSError, ValueError) as e:
                tmp.unlink(missing_ok=True)
                self.errore = f"riconoscimento non installato: {e}"
                raise ValueError(self.errore) from None
            return self.stato()

    def _trova(self, immagine):
        import cv2
        import numpy as np
        h, w = immagine.shape[:2]
        scala = LATO / max(h, w)
        nw, nh = max(1, round(w * scala)), max(1, round(h * scala))
        quadro = np.zeros((LATO, LATO, 3), np.float32)
        x, y = (LATO - nw) // 2, (LATO - nh) // 2
        quadro[y:y + nh, x:x + nw] = cv2.cvtColor(cv2.resize(immagine, (nw, nh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        quadro = (quadro - np.float32([103.53, 116.28, 123.675])) / np.float32([57.375, 57.12, 58.395])
        with self._blocco:
            if self._rete is None:
                self._rete = cv2.dnn.readNetFromONNX(str(self.file))
            self._rete.setInput(cv2.dnn.blobFromImage(quadro))
            uscite = self._rete.forward(self._rete.getUnconnectedOutLayersNames())
        return [(k, c) for k, c, _ in decodifica(uscite)]

    def guarda(self, file):
        """Una foto (.jpg) o una clip (.mp4, 8 fotogrammi sparsi). None se non si può dire (modello o file mancanti)."""
        if not self.pronto():
            return None
        try:
            import cv2
            import numpy as np
            file = Path(file)
            if file.suffix != ".mp4":
                im = cv2.imdecode(np.frombuffer(file.read_bytes(), np.uint8), cv2.IMREAD_COLOR)   # raddrizza con l'EXIF
                return None if im is None else riassumi(self._trova(im))
            trovati, video = [], cv2.VideoCapture(str(file))
            try:
                quanti = int(video.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                for i in range(8):
                    video.set(cv2.CAP_PROP_POS_FRAMES, quanti * i // 8)
                    ok, im = video.read()
                    if ok:
                        trovati += self._trova(im)
                        if riassumi(trovati)["cosa"] == "persona":
                            break
            finally:
                video.release()
            return riassumi(trovati) if quanti else None
        except Exception as e:            # la sentinella avvisa anche se il riconoscimento si rompe
            self.errore = f"riconoscimento: {e!r}"[:200]
            self.log("sentinella:", self.errore)
            return None
