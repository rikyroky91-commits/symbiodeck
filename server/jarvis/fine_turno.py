"""Fine del turno capita dalla voce, non solo dal silenzio (dal 2026-12-11).

Idea e modello da Smart Turn v3.2 di Pipecat (https://github.com/pipecat-ai/smart-turn, BSD 2-Clause, Daily): un
modello da 8 MB (int8, encoder di Whisper Tiny) che ascolta gli ultimi 8 s di audio e dice se chi parla ha FINITO,
dall'intonazione e dal ritmo, senza aspettare la trascrizione. Supporta 23 lingue, italiano compreso, e sul
processore impiega qualche decina di millisecondi.

Prima Jarvis chiudeva la frase dopo "pausa" secondi di silenzio fissi (1,8 s), o "pausa_rapida" (0,8 s) se Whisper
aveva già trascritto una domanda completa. Ora, a 0,32 s di silenzio, Smart Turn giudica la frase: se è finita la
frase si chiude subito; se no si aspetta come prima (anche di più se la trascrizione anticipata la vede sospesa). A
1 s di silenzio si chiede di nuovo, perché con più silenzio dopo il giudizio cambia.

Le caratteristiche log-mel sono quelle di WhisperFeatureExtractor(chunk_length=8) rifatte in numpy, come in
pipecat/audio/turn/smart_turn/_whisper_features.py (BSD 2-Clause, Daily; parti derivate da Hugging Face
Transformers, Apache 2.0). Niente torch né transformers: solo numpy e onnxruntime (già usati da openWakeWord).

Il modello si scarica una volta dal pacchetto pipecat-ai su PyPI (che lo contiene) e si controlla con lo SHA-256;
chi non ha Internet lo mette a mano in jarvis-dati/modelli/. Se manca o si rompe, Jarvis torna alla pausa fissa.
"""
import hashlib
import io
import threading
import urllib.request
import zipfile
from pathlib import Path

import numpy as np

CARTELLA = Path(__file__).resolve().parent.parent / "jarvis-dati" / "modelli"
NOME = "smart-turn-v3.2-cpu.onnx"
SHA256 = "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f"
# pipecat-ai 1.18.0 contiene il modello in pipecat/audio/turn/smart_turn/data/ (versione fissata: il file non cambia)
PACCHETTO = ("https://files.pythonhosted.org/packages/45/47/05daa6f23a358b23ae62337a087ebfa609ba862fd9d0cc7a69cfe3b"
             "64a97/pipecat_ai-1.18.0-py3-none-any.whl")
DENTRO = "pipecat/audio/turn/smart_turn/data/smart-turn-v3.2-cpu.onnx"

FREQ = 16000
SECONDI = 8

# quando chiedere, in blocchi da 80 ms di silenzio dopo il parlato
PRIMO_CONTROLLO = 4        # 0,32 s
SECONDO_CONTROLLO = 12     # 0,96 s


# ------------------------------------------------------------ caratteristiche di Whisper (numpy)
def _hz_mel(f):
    f = np.atleast_1d(np.asarray(f, dtype=np.float64))
    m = 3.0 * f / 200.0
    log = f >= 1000.0
    m[log] = 15.0 + np.log(f[log] / 1000.0) * (27.0 / np.log(6.4))
    return m


def _mel_hz(m):
    m = np.atleast_1d(np.asarray(m, dtype=np.float64))
    f = 200.0 * m / 3.0
    log = m >= 15.0
    f[log] = 1000.0 * np.exp((np.log(6.4) / 27.0) * (m[log] - 15.0))
    return f


def _banco_mel(n_fft=400, n_mel=80, freq=FREQ):
    """Banco di filtri mel triangolari, normalizzati Slaney: (n_fft // 2 + 1, n_mel)."""
    mel = np.linspace(_hz_mel(0.0)[0], _hz_mel(freq / 2.0)[0], n_mel + 2)
    filtri = _mel_hz(mel)
    fft = np.linspace(0, freq // 2, n_fft // 2 + 1)
    diff = np.diff(filtri)
    pendenze = filtri[None, :] - fft[:, None]
    giu = -pendenze[:, :-2] / diff[:-1]
    su = pendenze[:, 2:] / diff[1:]
    banco = np.maximum(0.0, np.minimum(giu, su))
    banco *= (2.0 / (filtri[2:n_mel + 2] - filtri[:n_mel]))[None, :]
    return banco


_FINESTRA = np.hanning(401)[:-1]          # Hann periodica come torch.hann_window(400)
_MEL = _banco_mel()


def caratteristiche(audio):
    """Audio float a 16 kHz, già di 8 s -> log-mel (80, 800) float32 come WhisperFeatureExtractor(chunk_length=8,
    do_normalize=True)."""
    x = np.asarray(audio, dtype=np.float32)
    n = FREQ * SECONDI
    x = np.pad(x, (0, n - x.size)) if x.size < n else x[:n]
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
    p = np.pad(x.astype(np.float64), (200, 200), mode="reflect")
    finestre = np.lib.stride_tricks.sliding_window_view(p, 400)[::160]
    potenza = (np.abs(np.fft.rfft(finestre * _FINESTRA, axis=-1)) ** 2).T
    log = np.log10(np.maximum(1e-10, _MEL.T @ potenza))[:, :-1]
    log = np.maximum(log, log.max() - 8.0)
    return ((log + 4.0) / 4.0).astype(np.float32)


def ultimi_8s(audio):
    """Gli ultimi 8 s; se è più corto, zeri DAVANTI (l'audio sta in fondo, come nell'allenamento)."""
    n = FREQ * SECONDI
    a = np.asarray(audio, dtype=np.float32)
    return a[-n:] if a.size >= n else np.pad(a, (n - a.size, 0))


# ------------------------------------------------------------ modello
def _sha(percorso):
    h = hashlib.sha256()
    with open(percorso, "rb") as f:
        for pezzo in iter(lambda: f.read(1 << 20), b""):
            h.update(pezzo)
    return h.hexdigest()


def scarica(cartella=CARTELLA, url=PACCHETTO, attesa=120):
    """Scarica il pacchetto di pipecat, ne estrae solo il modello e controlla lo SHA-256. Ritorna il percorso."""
    dest = Path(cartella) / NOME
    if dest.exists() and _sha(dest) == SHA256:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "SymbioDeck"}),
                                timeout=attesa) as r:
        dati = r.read()
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        modello = z.read(DENTRO)
    if hashlib.sha256(modello).hexdigest() != SHA256:
        raise RuntimeError("Smart Turn: il modello scaricato non è quello atteso (SHA-256 diverso)")
    tmp = dest.with_suffix(".tmp")
    tmp.write_bytes(modello)
    tmp.replace(dest)
    return dest


class FineTurno:
    """Smart Turn sul processore. probabilita(pcm) -> 0..1 (1 = la frase è finita) o None se non è disponibile.
    Thread-safe; si carica in un thread a parte e intanto risponde None (Jarvis usa la pausa fissa)."""

    def __init__(self, log=print, cartella=CARTELLA, scarica_se_manca=True):
        self.log = log
        self.cartella = Path(cartella)
        self.sessione = None
        self.errore = None
        self.blocco = threading.Lock()
        self._scarica = scarica_se_manca
        self._avviato = False

    def prepara(self):
        """Avvia il caricamento (e se serve lo scaricamento) in sottofondo, una volta sola."""
        if self._avviato:
            return
        self._avviato = True
        threading.Thread(target=self._carica, daemon=True).start()

    def _carica(self):
        try:
            percorso = self.cartella / NOME
            if not percorso.exists():
                if not self._scarica:
                    raise FileNotFoundError(f"manca {percorso}")
                self.log("fine turno: scarico Smart Turn v3.2 (8 MB, una volta)")
                percorso = scarica(self.cartella)
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            so.inter_op_num_threads = 1
            so.intra_op_num_threads = 2
            so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            self.sessione = ort.InferenceSession(str(percorso), sess_options=so,
                                                 providers=["CPUExecutionProvider"])
            self.log("fine turno: Smart Turn pronto")
        except Exception as e:
            self.errore = e
            self.log("fine turno: Smart Turn non disponibile, resta la pausa fissa:", repr(e))

    @property
    def pronto(self):
        return self.sessione is not None

    def probabilita(self, pcm):
        """pcm: int16 o float a 16 kHz (l'intera frase, con il silenzio finale). None se il modello non c'è."""
        if self.sessione is None:
            return None
        a = np.asarray(pcm)
        if a.dtype == np.int16:
            a = a.astype(np.float32) / 32768.0
        x = caratteristiche(ultimi_8s(a))[None, :, :]
        with self.blocco:
            uscita = self.sessione.run(None, {"input_features": x})
        return float(np.asarray(uscita[0]).reshape(-1)[0])


def controllo_dovuto(silenzio, gia_chiesti):
    """Il numero del controllo da fare ora (0 o 1) se a questo silenzio (in blocchi da 80 ms) tocca a Smart Turn,
    altrimenti None. gia_chiesti: quanti controlli sono già partiti per questo silenzio."""
    if gia_chiesti == 0 and silenzio == PRIMO_CONTROLLO:
        return 0
    if gia_chiesti == 1 and silenzio == SECONDO_CONTROLLO:
        return 1
    return None
