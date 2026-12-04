r"""Udito della modalità Ultron (dal 2026-12-04): YAMNet (521 suoni di AudioSet) in un processo a parte, con le stesse
librerie dei gesti (server\gesti-librerie: mediapipe non entra nel Python di Jarvis, vedi gesti_processo.py).

Lo avvia Jarvis (jarvis/ultron.py, Udito) solo con Ultron accesa. Protocollo: su stdin [4 byte lunghezza][PCM a 16 bit,
16 kHz, mono], circa un secondo per volta; su stdout una riga JSON per pezzo: {"classi": [["Speech", 0.91], ...], "ms": 3}
(le 6 più probabili, prese al massimo sui segmenti di 0,975 s). La prima riga è {"pronto": true} oppure {"errore": "..."}.
L'audio resta in memoria: niente su disco, niente trascrizioni (si riconoscono suoni, non parole).
Il modello (yamnet.tflite, ~4 MB) si scarica la prima volta in server\gesti-librerie; ci si può anche mettere a mano.
"""
import json
import struct
import sys
import time
import urllib.request
from pathlib import Path

LIBRERIE = Path(__file__).resolve().parent / "gesti-librerie"
MODELLO = LIBRERIE / "yamnet.tflite"
SORGENTI = ["https://storage.googleapis.com/mediapipe-models/audio_classifier/yamnet/float32/latest/yamnet.tflite"]
FREQ = 16000
MASSIMO = 10 * FREQ * 2      # 10 s al massimo per pezzo


def scarica_modello():
    if MODELLO.exists() and MODELLO.stat().st_size > 1_000_000:
        return
    LIBRERIE.mkdir(parents=True, exist_ok=True)
    tmp = MODELLO.with_suffix(".tmp")
    ultimo = None
    for url in SORGENTI:
        try:
            with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
                f.write(r.read())
            if tmp.stat().st_size > 1_000_000:
                tmp.replace(MODELLO)
                return
            ultimo = f"{url}: file troppo piccolo"
        except OSError as e:
            ultimo = f"{url}: {e}"
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"modello non scaricato: mettilo a mano in {MODELLO} ({ultimo})")


def classi_da(risultati, quante=6):
    """Risultati di AudioClassifier (uno per segmento) -> [[nome, punteggio]] col punteggio più alto per classe."""
    migliori = {}
    for r in risultati:
        for c in r.classifications[:1]:
            for k in c.categories:
                if k.score > migliori.get(k.category_name, 0.0):
                    migliori[k.category_name] = float(k.score)
    return [[n, round(p, 3)] for n, p in sorted(migliori.items(), key=lambda x: -x[1])[:quante]]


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
    sys.stdout = sys.stderr
    entrata = sys.stdin.buffer

    def scrivi(d):
        uscita.write(json.dumps(d).encode("ascii") + b"\n")
        uscita.flush()

    sys.path.insert(0, str(LIBRERIE))
    try:
        import mediapipe as mp
        import numpy as np
        scarica_modello()
        a = mp.tasks.audio
        classificatore = a.AudioClassifier.create_from_options(a.AudioClassifierOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(MODELLO)),
            running_mode=a.RunningMode.AUDIO_CLIPS, max_results=6, score_threshold=0.05))
        AudioData = mp.tasks.components.containers.AudioData
    except ImportError as e:
        scrivi({"errore": f"librerie mancanti ({e.name}): installa requirements-gesti.txt in server\\gesti-librerie"})
        return
    except Exception as e:
        scrivi({"errore": f"{type(e).__name__}: {e}"[:300]})
        return
    scrivi({"pronto": True})
    while True:
        testa = leggi(entrata, 4)
        if testa is None:
            break
        n = struct.unpack(">I", testa)[0]
        if n > MASSIMO:
            break
        pcm = leggi(entrata, n)
        if pcm is None:
            break
        inizio = time.perf_counter()
        try:
            onda = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
            r = classificatore.classify(AudioData.create_from_array(onda, FREQ))
            scrivi({"classi": classi_da(r), "ms": int((time.perf_counter() - inizio) * 1000)})
        except Exception as e:
            scrivi({"classi": [], "errore": f"{type(e).__name__}: {e}"[:200]})
    try:
        classificatore.close()
    except Exception:
        pass


if __name__ == "__main__":
    main()
