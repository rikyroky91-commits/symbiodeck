"""Quanta memoria vuole un GGUF prima di scaricarlo (server/misura_gguf.py, 2026-12-11, idea da all-uncensored-ai):
lettura dell'intestazione, cache KV di modelli densi, ibridi e a finestra scorrevole, lettura a pezzi da un finto
Hugging Face con Range, verdetto sulla scheda video e avviso nello scaricamento. Niente rete vera.
python tests/test_misura_gguf.py"""
import http.server
import struct
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parent / "server"))
import configura  # noqa: E402
import misura_gguf as mg  # noqa: E402
import modello_locale as ml  # noqa: E402


# ---------------------------------------------------------------- un GGUF finto

def _testo(s):
    b = s.encode("utf-8")
    return struct.pack("<Q", len(b)) + b


def _valore(v):
    if isinstance(v, str):
        return struct.pack("<I", 8) + _testo(v)
    if isinstance(v, list) and v and isinstance(v[0], str):
        return struct.pack("<I", 9) + struct.pack("<IQ", 8, len(v)) + b"".join(_testo(x) for x in v)
    if isinstance(v, list):
        return struct.pack("<I", 9) + struct.pack("<IQ", 4, len(v)) + b"".join(struct.pack("<I", x) for x in v)
    return struct.pack("<I", 4) + struct.pack("<I", v)


def gguf(chiavi):
    corpo = b"".join(_testo(k) + _valore(v) for k, v in chiavi.items())
    return b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) + struct.pack("<Q", len(chiavi)) + corpo


DENSO = {"general.architecture": "llama", "llama.block_count": 32, "llama.attention.head_count": 32,
         "llama.attention.head_count_kv": 8, "llama.embedding_length": 4096}
IBRIDO = {"general.architecture": "qwen35", "qwen35.block_count": 64, "qwen35.attention.head_count": 24,
          "qwen35.attention.head_count_kv": 4, "qwen35.attention.key_length": 256,
          "qwen35.attention.value_length": 256, "qwen35.full_attention_interval": 4, "general.size_label": "27B"}


# ---------------------------------------------------------------- intestazione e cache KV

def test_intestazione():
    meta = mg.metadati(gguf(dict(DENSO, **{"general.name": "Prova", "tokenizer.ggml.tokens": ["a", "b", "c"]})))
    assert meta["general.name"] == "Prova" and meta["llama.block_count"] == 32
    assert "tokenizer.ggml.tokens" not in meta                           # le liste di testi si saltano
    try:
        mg.metadati(b"PK\x03\x04" + b"\0" * 40)
        assert False, "non è un GGUF"
    except ValueError:
        pass
    try:
        mg.metadati(gguf(DENSO)[:60])
        assert False, "intestazione tagliata"
    except mg._Corto:
        pass


def test_costo_kv():
    assert mg.costo_kv(DENSO) == (32 * 8 * (128 + 128) * 2, 0)          # 128 KB a token, come Llama 3 8B
    assert mg.costo_kv(IBRIDO) == (16 * 4 * (256 + 256) * 2, 0)         # attenzione solo in 1 strato su 4
    per_strato = dict(IBRIDO)
    per_strato.pop("qwen35.full_attention_interval")
    per_strato["qwen35.attention.head_count_kv"] = [0, 0, 0, 4] * 16
    assert mg.costo_kv(per_strato) == mg.costo_kv(IBRIDO)
    gemma = {"general.architecture": "gemma3", "gemma3.block_count": 6, "gemma3.attention.head_count": 8,
             "gemma3.attention.head_count_kv": 4, "gemma3.attention.key_length": 256,
             "gemma3.attention.value_length": 256, "gemma3.attention.sliding_window": 1024}
    pieno, fissi = mg.costo_kv(gemma)
    assert pieno == 1 * 4 * 512 * 2                                   # solo lo strato globale cresce
    assert fissi == 5 * 4 * 512 * 2 * 1024                            # 5 strati a finestra: costo fisso
    assert mg.costo_kv({"general.architecture": "boh"}) is None
    assert mg.costo_kv({}) is None


# ---------------------------------------------------------------- lettura da un finto Hugging Face

class FintoHF(http.server.BaseHTTPRequestHandler):
    file = {}                   # percorso -> (byte veri, byte dichiarati)
    richieste = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        FintoHF.richieste.append((self.path, self.headers.get("Range")))
        if self.path not in FintoHF.file:
            self.send_response(404)
            self.end_headers()
            return
        dati, totale = FintoHF.file[self.path]
        inizio, fine = 0, len(dati) - 1
        if self.headers.get("Range"):
            a, b = self.headers["Range"].split("=")[1].split("-")
            inizio, fine = int(a), min(int(b), len(dati) - 1)
        pezzo = dati[inizio:fine + 1]
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {inizio}-{fine}/{totale}")
        self.send_header("Content-Length", str(len(pezzo)))
        self.end_headers()
        self.wfile.write(pezzo)


def _server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FintoHF)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_lettura_a_pezzi_e_peso_del_file():
    srv, base = _server()
    try:
        vocabolario = ["parola%06d" % i for i in range(200_000)]          # ~3,4 MB: non basta la prima lettura
        dati = gguf(dict(IBRIDO, **{"tokenizer.ggml.tokens": vocabolario})) + b"\0" * 1000
        FintoHF.file["/org/Modello-GGUF/resolve/main/sotto/Modello-IQ3.gguf"] = (dati, 9626 * 2 ** 20)
        FintoHF.richieste.clear()
        mg._misurati.clear()
        m = mg.leggi("org/Modello-GGUF", "sotto/Modello-IQ3.gguf", base=base)
        assert m["mb_file"] == 9626 and m["kv_token"] == 65536 and m["kv_fissi"] == 0
        assert m["architettura"] == "qwen35" and not m["stimata"]
        assert len(FintoHF.richieste) == 2                                 # 2 MB, poi 8 MB
        assert FintoHF.richieste[0][1] == "bytes=0-%d" % (mg.PRIMA_LETTURA - 1)
        assert mg.leggi("org/Modello-GGUF", "sotto/Modello-IQ3.gguf", base=base) is m
        assert len(FintoHF.richieste) == 2                                 # la seconda volta niente rete

        # architettura senza teste: stima dai parametri (per eccesso)
        FintoHF.file["/org/X/resolve/main/x.gguf"] = (gguf({"general.architecture": "nuova",
                                                            "general.size_label": "8x7B"}), 26 * 2 ** 30)
        s = mg.leggi("org/X", "x.gguf", base=base)
        assert s["stimata"] and s["kv_token"] == 16 * 56 * 1024

        FintoHF.file["/org/Y/resolve/main/y.gguf"] = (b"<html>non trovato</html>", 25)
        try:
            mg.leggi("org/Y", "y.gguf", base=base)
            assert False, "non è un GGUF"
        except ValueError:
            pass
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- verdetto

QWEN_27B = {"mb_file": 9626, "kv_token": 65536, "kv_fissi": 0, "architettura": "qwen35", "stimata": False}


def test_verdetto_sulla_scheda():
    ti = {"nome": "RTX 3080 Ti", "mb": 12288}
    v = mg.verdetto(QWEN_27B, 32768, ti)
    # 9626 + 65536 * 32768 * 34/64 / 2^20 (= 1088) + 600 di calcolo; la scheda ne ha 12288 - 500
    assert v["serve_mb"] == 11314 and v["disponibile_mb"] == 11788
    assert v["ci_sta"] and v["al_limite"] and v["massimo"] == 32768
    assert "ma al limite (con 16K stai largo)" in v["testo"] and "9,4 GB" in v["testo"], v["testo"]

    v = mg.verdetto(QWEN_27B, 65536, ti)
    assert not v["ci_sta"] and v["massimo"] == 32768 and "non ci sta" in v["testo"] and "con 32K sì" in v["testo"]

    v = mg.verdetto(QWEN_27B, 8192, ti)
    assert v["ci_sta"] and not v["al_limite"] and v["testo"].endswith("ci sta nella scheda da 12,0 GB.")

    v = mg.verdetto(QWEN_27B, 8192, {"mb": 8192})
    assert not v["ci_sta"] and v["massimo"] == 0 and "molto più lento" in v["testo"]

    v = mg.verdetto(QWEN_27B, 32768, None, ram_mb=32 * 1024)               # senza scheda dedicata conta la RAM
    assert v["ci_sta"] and "sul processore: lento" in v["testo"]
    v = mg.verdetto(QWEN_27B, 32768, {"mb": 512, "dedicata": False}, ram_mb=8 * 1024)
    assert not v["ci_sta"]

    assert mg.memoria_mb(QWEN_27B, 32768, "f16") > mg.memoria_mb(QWEN_27B, 32768, "q8_0")
    assert "stima" in mg.verdetto(dict(QWEN_27B, stimata=True), 8192, ti)["testo"]


def test_avviso_prima_di_scaricare():
    t = Path(tempfile.mkdtemp())

    class Lavoro:
        def __init__(self):
            self.righe = []

        def scrivi(self, testo, *a):
            self.righe.append(testo)

    with mock.patch.multiple(ml, CONFIG=t / "modello-locale.json", CARTELLA=t / "llm", MODELLI=t / "llm" / "modelli"), \
            mock.patch.object(ml, "scheda", lambda: {"mb": 12288}), mock.patch.object(ml, "ram", lambda: 32768), \
            mock.patch.object(ml, "scarica_modello", lambda repo, file, avanza: avanza("scaricato")):
        mg._misurati[("org/m", "m.gguf")] = QWEN_27B
        l = Lavoro()
        configura.scarica_modello(l, "org/m", "m.gguf")
        assert l.righe[0].startswith("Pesa 9,4 GB; con 32K") and l.righe[-1] == "scaricato", l.righe
        assert ml.misura("org/m", "m.gguf", 8192)["contesto"] == 8192

        with mock.patch.object(mg, "leggi", mock.Mock(side_effect=OSError("niente rete"))):
            l = Lavoro()
            configura.scarica_modello(l, "org/n", "n.gguf")                 # senza misura si scarica lo stesso
            assert l.righe == ["scaricato"]


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
