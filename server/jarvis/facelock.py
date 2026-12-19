"""Face Lock opzionale (SPENTO di default, rispetta decisione 2026-12-04).

Idea da Mark-LVIII (core/inputlock.py e modelli OpenCV Model Zoo YuNet MIT / SFace Apache-2.0),
riscritta da zero in italiano per SymbioDeck (GPLv3).

Principi di sicurezza:
- **Opzionale e spento di default** (`facelock_attivo: false`).
- **PIN obbligatorio prima di poter bloccare all'avvio**: nessuno deve restare chiuso fuori se la
  webcam è staccata o cambia luce.
- Il PIN viene salvato solo come hash **PBKDF2-HMAC-SHA256 salato** (mai in chiaro), con rallentamento
  progressivo dopo 5 tentativi errati.
- Tutto resta 100% locale in `server/jarvis-dati/facelock.json` (fuori da git).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from pathlib import Path

CARTELLA_MODELLI = Path(__file__).resolve().parent.parent / "holodesk-modelli"
FILE_YUNET = CARTELLA_MODELLI / "face_detection_yunet_2023mar.onnx"
FILE_SFACE = CARTELLA_MODELLI / "face_recognition_sface_2021dec_int8.onnx"

SOGLIA_COSENO = 0.363       # soglia ufficiale OpenCV SFace
ITERAZIONI_PBKDF2 = 200_000
TENTATIVI_LIBERI = 5
PAUSA_BASE_S = 30.0
PAUSA_MAX_S = 300.0


def _hash_pin(pin: str, sale: bytes) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), sale, ITERAZIONI_PBKDF2)
    return base64.b64encode(dk).decode("ascii")


class FaceLock:
    """Blocco input locale opzionale basato su volto (YuNet+SFace) + PIN di riserva PBKDF2."""

    def __init__(self, cartella_dati: Path, modelli_dir: Path | None = None):
        self.file = Path(cartella_dati) / "facelock.json"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.modelli_dir = Path(modelli_dir or CARTELLA_MODELLI)
        self._blocco = threading.RLock()
        self._dati = self._carica()
        self._bloccato = False
        self._errori_pin = 0
        self._riprova_dopo = 0.0
        self._det = None
        self._rec = None

    def _carica(self) -> dict:
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _salva(self) -> None:
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._dati, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.file)

    def modelli_pronti(self) -> bool:
        return (self.modelli_dir / FILE_YUNET.name).is_file() and (self.modelli_dir / FILE_SFACE.name).is_file()

    def ha_pin(self) -> bool:
        return bool(self._dati.get("pin_hash") and self._dati.get("pin_sale"))

    def ha_volto(self) -> bool:
        emb = self._dati.get("embedding")
        return isinstance(emb, list) and len(emb) >= 64

    def bloccato(self) -> bool:
        with self._blocco:
            return self._bloccato

    def stato(self) -> dict:
        with self._blocco:
            return {
                "abilitato": bool(self._dati.get("abilitato", False)),
                "bloccato": self._bloccato,
                "ha_pin": self.ha_pin(),
                "ha_volto": self.ha_volto(),
                "modelli_pronti": self.modelli_pronti(),
                "attesa_pin_s": max(0, int(self._riprova_dopo - time.monotonic())),
            }

    def imposta_abilitato(self, attivo: bool) -> dict:
        with self._blocco:
            if attivo and not self.ha_pin():
                return {"ok": False, "errore": "Imposta prima un PIN di sblocco prima di attivare Face Lock."}
            self._dati["abilitato"] = bool(attivo)
            if not attivo:
                self._bloccato = False
            self._salva()
            return {"ok": True, **self.stato()}

    def imposta_pin(self, nuovo_pin: str, pin_attuale: str = "") -> dict:
        pin = str(nuovo_pin or "").strip()
        if not pin.isdigit() or not (4 <= len(pin) <= 12):
            return {"ok": False, "errore": "Il PIN deve avere da 4 a 12 cifre."}
        with self._blocco:
            if self.ha_pin() and not self._verifica_pin_interno(pin_attuale):
                return {"ok": False, "errore": "PIN attuale errato."}
            sale = secrets.token_bytes(16)
            self._dati["pin_sale"] = base64.b64encode(sale).decode("ascii")
            self._dati["pin_hash"] = _hash_pin(pin, sale)
            self._errori_pin = 0
            self._riprova_dopo = 0.0
            self._salva()
            return {"ok": True, "ha_pin": True}

    def _verifica_pin_interno(self, pin: str) -> bool:
        try:
            sale = base64.b64decode(self._dati["pin_sale"].encode("ascii"))
            atteso = str(self._dati["pin_hash"])
            calcolato = _hash_pin(str(pin or "").strip(), sale)
            return hmac.compare_digest(atteso, calcolato)
        except Exception:
            return False

    def blocca(self) -> dict:
        with self._blocco:
            if not self.ha_pin():
                return {"ok": False, "errore": "Configura prima un PIN di riserva."}
            self._bloccato = True
            return {"ok": True, "bloccato": True}

    def sblocca_pin(self, pin: str) -> dict:
        with self._blocco:
            ora = time.monotonic()
            if ora < self._riprova_dopo:
                return {"ok": False, "errore": f"Attendi {int(self._riprova_dopo - ora)} s prima di riprovare."}
            if self._verifica_pin_interno(pin):
                self._bloccato = False
                self._errori_pin = 0
                self._riprova_dopo = 0.0
                return {"ok": True, "bloccato": False}
            self._errori_pin += 1
            if self._errori_pin >= TENTATIVI_LIBERI:
                esponente = self._errori_pin - TENTATIVI_LIBERI
                self._riprova_dopo = ora + min(PAUSA_MAX_S, PAUSA_BASE_S * (2 ** esponente))
            return {"ok": False, "errore": "PIN errato."}

    def _inizializza_modelli(self) -> bool:
        if self._det is not None and self._rec is not None:
            return True
        if not self.modelli_pronti():
            return False
        import cv2
        self._det = cv2.FaceDetectorYN.create(str(self.modelli_dir / FILE_YUNET.name), "", (320, 240))
        self._rec = cv2.FaceRecognizerSF.create(str(self.modelli_dir / FILE_SFACE.name), "")
        return True

    def estrai_embedding(self, frame_bgr):
        import cv2
        import numpy as np
        if frame_bgr is None or not self._inizializza_modelli():
            return None
        h, w = frame_bgr.shape[:2]
        self._det.setInputSize((w, h))
        _ok, volti = self._det.detect(frame_bgr)
        if volti is None or len(volti) == 0:
            return None
        principale = max(volti, key=lambda v: float(v[2]) * float(v[3]))
        allineato = self._rec.alignCrop(frame_bgr, principale)
        feat = self._rec.feature(allineato)
        return np.asarray(feat, dtype=np.float32).reshape(-1)

    def registra_volto(self, frame_bgr) -> dict:
        emb = self.estrai_embedding(frame_bgr)
        if emb is None:
            return {"ok": False, "errore": "Nessun volto rilevato: guarda la webcam in buona luce."}
        with self._blocco:
            self._dati["embedding"] = [round(float(x), 6) for x in emb.tolist()]
            self._salva()
        return {"ok": True, "ha_volto": True}

    def verifica_frame(self, frame_bgr) -> dict:
        """Verifica un frame contro il volto salvato; se coincide sblocca."""
        if not self.ha_volto():
            return {"ok": False, "errore": "Nessun volto registrato."}
        import numpy as np
        emb = self.estrai_embedding(frame_bgr)
        if emb is None:
            return {"ok": False, "riconosciuto": False, "punteggio": 0.0}
        ref = np.asarray(self._dati["embedding"], dtype=np.float32)
        denom = float(np.linalg.norm(emb) * np.linalg.norm(ref)) or 1.0
        coseno = float(np.dot(emb, ref) / denom)
        match = coseno >= SOGLIA_COSENO
        if match:
            with self._blocco:
                self._bloccato = False
        return {"ok": True, "riconosciuto": match, "punteggio": round(coseno, 3), "bloccato": self.bloccato()}

    def cancella_dati(self) -> dict:
        with self._blocco:
            self._dati = {}
            self._bloccato = False
            self._errori_pin = 0
            self._riprova_dopo = 0.0
            try:
                self.file.unlink(missing_ok=True)
            except OSError:
                pass
        return {"ok": True, **self.stato()}
