"""Quanta memoria vuole un modello GGUF prima di scaricarlo: peso del file più la memoria della conversazione (cache
KV), letta dall'intestazione vera del file su Hugging Face.

Idea e formula da all-uncensored-ai (uai/kv.py, https://github.com/51bodila/all-uncensored-ai, MIT,
Copyright (c) 2026 51bodila), riscritte per il pannello: llama-server con cache q8_0 (non f16 come Ollama), una sola
richiesta per avere intestazione e peso del file (Content-Range), nessun file di cache su disco.

Come si fa: si chiedono a Hugging Face i primi MB del file (Range), si leggono le chiavi dell'intestazione GGUF
(strati, teste KV, lunghezza di chiavi e valori, finestra scorrevole) e si salta il resto. Per token di contesto:

    byte = somma sugli strati con attenzione di teste_kv * (lunghezza_chiave + lunghezza_valore) * 2   (f16)

- modelli ibridi (Qwen3.5 e successivi, Qwen3-Next): l'attenzione c'è solo ogni N strati (`full_attention_interval`)
  oppure il numero di teste KV è una lista con 0 negli strati senza;
- strati a finestra scorrevole (Gemma): tengono solo gli ultimi `sliding_window` token, quindi costano una quantità
  fissa che non cresce con il contesto.
Le riserve (buffer di calcolo, memoria che Windows tiene sulla scheda) sono stime: il verdetto dice "al limite" quando
ci si sta dentro per meno di mezzo GB. Il proiettore delle immagini (mmproj) non è contato.
"""
import re
import struct
import urllib.error
import urllib.parse
import urllib.request

AGENTE = {"User-Agent": "SymbioDeck"}
PRIMA_LETTURA = 2 << 20         # 2 MB: quasi sempre bastano; se il vocabolario è lungo si rilegge di più
MASSIMA_LETTURA = 32 << 20
ATTESA = 15

# byte di cache per valore rispetto a f16: q8_0 = blocchi di 32 valori in 34 byte, q4_0 = 32 valori in 18 byte
CACHE = {"f16": 1.0, "q8_0": 34 / 64, "q4_0": 18 / 64}
COMPUTO_MB = 600                # buffer di calcolo di llama-server con -fa on e -np 1 (stima)
SCHERMO_MB = 500                # memoria della scheda già usata da Windows e dal desktop (stima)
MARGINE_MB = 512                # sotto questo margine il verdetto è "al limite"
CONTESTI = (65536, 32768, 16384, 8192)
KB_PER_MILIARDO = 16            # stima di ripiego (f16) se l'architettura non dice le teste: per eccesso

_misurati = {}                  # (repo, file) -> misura: un link incollato due volte non si rilegge


class _Corto(Exception):
    """I byte letti finiscono prima dell'intestazione."""


_SCALARI = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


def metadati(buf):
    """Le chiavi dell'intestazione GGUF (versione 2 o più). Le liste lunghe (il vocabolario) si saltano.
    _Corto se buf non basta, ValueError se non è un GGUF."""
    if buf[:4] != b"GGUF":
        raise ValueError("non è un file GGUF")
    pos = 4

    def prendi(n):
        nonlocal pos
        if pos + n > len(buf):
            raise _Corto()
        pezzo = buf[pos:pos + n]
        pos += n
        return pezzo

    def numero(fmt):
        return struct.unpack(fmt, prendi(struct.calcsize(fmt)))[0]

    def testo():
        return prendi(numero("<Q")).decode("utf-8", "replace")

    def valore(tipo):
        if tipo == 8:
            return testo()
        if tipo == 9:
            interno, n = numero("<I"), numero("<Q")
            if interno in _SCALARI:
                if n <= 4096:
                    return [numero(_SCALARI[interno]) for _ in range(n)]
                prendi(struct.calcsize(_SCALARI[interno]) * n)
                return None
            for _ in range(n):
                valore(interno)
            return None
        if tipo in _SCALARI:
            return numero(_SCALARI[tipo])
        raise ValueError(f"tipo GGUF sconosciuto: {tipo}")

    versione = numero("<I")
    if versione < 2:
        raise ValueError(f"GGUF versione {versione} non supportata")
    numero("<Q")                 # quanti tensori: non serve
    meta = {}
    for _ in range(numero("<Q")):
        chiave = testo()
        v = valore(numero("<I"))
        if v is not None:
            meta[chiave] = v
    return meta


def costo_kv(meta):
    """(byte per token di contesto, byte fissi) della cache KV in f16, o None se l'intestazione non lo dice."""
    arch = meta.get("general.architecture")
    if not arch:
        return None

    def g(nome):
        return meta.get(f"{arch}.{nome}")

    strati, teste, teste_kv = g("block_count"), g("attention.head_count"), g("attention.head_count_kv")
    if teste_kv is None:
        teste_kv = teste
    if not strati or teste_kv is None:
        return None
    strati = int(strati)
    if isinstance(teste, list):
        teste = max(teste) if teste else None
    larghezza = g("embedding_length")
    dim_testa = larghezza // teste if larghezza and teste else 128
    chiave, val = g("attention.key_length") or dim_testa, g("attention.value_length") or dim_testa
    chiave_f = g("attention.key_length_swa") or chiave
    val_f = g("attention.value_length_swa") or val

    if isinstance(teste_kv, list):               # per strato; 0 = strato senza cache
        per_strato = [int(h) for h in teste_kv[:strati]]
    else:
        per_strato = [int(teste_kv)] * strati
        ogni = g("full_attention_interval")
        if ogni and int(ogni) > 1:                # ibrido: attenzione solo ogni N strati
            per_strato = [h if (i + 1) % int(ogni) == 0 else 0 for i, h in enumerate(per_strato)]

    finestra, schema = g("attention.sliding_window"), g("attention.sliding_window_pattern")
    if finestra and not isinstance(schema, list):
        if arch == "gemma3":                      # 5 strati a finestra, poi 1 globale
            schema = [(i + 1) % 6 != 0 for i in range(strati)]
        elif isinstance(schema, int) and schema > 1:
            schema = [(i + 1) % schema != 0 for i in range(strati)]
        else:
            schema = None
    pieno = scorrevole = 0
    for i, h in enumerate(per_strato):
        if finestra and schema and i < len(schema) and schema[i]:
            scorrevole += h * (chiave_f + val_f) * 2
        else:
            pieno += h * (chiave + val) * 2
    return int(pieno), int(scorrevole * int(finestra or 0))


def _miliardi(meta):
    """Parametri in miliardi da general.size_label ("27B", "26B-A4B", "8x7B"), o None."""
    etichetta = str(meta.get("general.size_label") or "")
    m = re.match(r"^(?:(\d+)x)?(\d+(?:\.\d+)?)B", etichetta, re.I)
    if not m:
        return None
    return float(m.group(2)) * int(m.group(1) or 1)


def _scarica_intestazione(url, attesa=ATTESA):
    """(metadati, byte del file intero) leggendo solo l'inizio del file."""
    quanti = PRIMA_LETTURA
    while True:
        r = urllib.request.Request(url, headers=dict(AGENTE, Range=f"bytes=0-{quanti - 1}"))
        with urllib.request.urlopen(r, timeout=attesa) as risposta:
            intervallo = risposta.headers.get("Content-Range") or ""
            m = re.search(r"/(\d+)\s*$", intervallo)
            totale = int(m.group(1)) if m else int(risposta.headers.get("Content-Length") or 0)
            buf = risposta.read(quanti)
        try:
            return metadati(buf), totale
        except _Corto:
            if len(buf) < quanti or quanti >= MASSIMA_LETTURA:
                raise ValueError("intestazione GGUF troppo lunga o file rovinato")
            quanti = min(quanti * 4, MASSIMA_LETTURA)


def leggi(repo, file, base="https://huggingface.co", attesa=ATTESA):
    """Peso e cache KV di un GGUF su Hugging Face: {"mb_file", "kv_token", "kv_fissi", "architettura", "stimata"}.
    kv_token e kv_fissi sono byte in f16. Eccezione (rete, non è un GGUF) se non si riesce."""
    chiave = (repo.lower(), file)
    if chiave in _misurati:
        return _misurati[chiave]
    url = f"{base}/{urllib.parse.quote(repo, safe='/')}/resolve/main/{urllib.parse.quote(file, safe='/')}"
    meta, totale = _scarica_intestazione(url, attesa)
    costo, stimata = costo_kv(meta), False
    if not costo or not any(costo):
        miliardi = _miliardi(meta) or (totale / 1e9 * 2 if totale else 8)   # ~4 bit per peso: per eccesso
        costo, stimata = (int(KB_PER_MILIARDO * miliardi * 1024), 0), True
    misura = {"mb_file": round(totale / 2 ** 20), "kv_token": costo[0], "kv_fissi": costo[1],
              "architettura": meta.get("general.architecture", ""), "stimata": stimata}
    _misurati[chiave] = misura
    return misura


def memoria_mb(misura, contesto, cache="q8_0"):
    """MB che servono con quel contesto: file + cache KV + buffer di calcolo."""
    kv = (misura["kv_token"] * int(contesto) + misura["kv_fissi"]) * CACHE.get(cache, 1.0) / 2 ** 20
    return round(misura["mb_file"] + kv + COMPUTO_MB)


def _gb(mb):
    return f"{mb / 1024:.1f}".replace(".", ",") + " GB"


def _k(contesto):
    return f"{int(contesto) // 1024}K"


def verdetto(misura, contesto, scheda=None, ram_mb=0, cache="q8_0"):
    """Ci sta? Con una scheda video dedicata conta la sua memoria, senza conta la RAM (come catalogo()).
    Ritorna la misura con: "serve_mb", "disponibile_mb", "ci_sta", "al_limite", "massimo" (contesto più grande che ci
    sta, 0 se nessuno) e "testo" da mostrare."""
    if scheda and scheda.get("dedicata", True) and scheda.get("mb"):
        disponibile, dove = scheda["mb"] - SCHERMO_MB, f"nella scheda da {_gb(scheda['mb'])}"
    elif ram_mb:
        disponibile, dove = int(ram_mb * 0.75) - 3072, f"nella RAM ({_gb(ram_mb)}, sul processore: lento)"
    else:
        disponibile, dove = 0, ""
    serve = memoria_mb(misura, contesto, cache)
    massimo = next((c for c in CONTESTI if memoria_mb(misura, c, cache) <= disponibile), 0)
    largo = next((c for c in CONTESTI if memoria_mb(misura, c, cache) + MARGINE_MB <= disponibile), 0)
    ci_sta = bool(disponibile) and serve <= disponibile
    al_limite = ci_sta and disponibile - serve < MARGINE_MB
    testo = f"Pesa {_gb(misura['mb_file'])}; con {_k(contesto)} di conversazione servono circa {_gb(serve)}"
    if misura.get("stimata"):
        testo += " (stima: il file non dice com'è fatta la sua memoria)"
    if not disponibile:
        testo += "."
    elif al_limite:
        testo += f": ci sta {dove}, ma al limite"
        if largo and largo < contesto:
            testo += f" (con {_k(largo)} stai largo)"
        testo += "."
    elif ci_sta:
        testo += f": ci sta {dove}."
    elif massimo:
        testo += f": non ci sta {dove}, con {_k(massimo)} sì."
    else:
        testo += f": non ci sta {dove} nemmeno con {_k(CONTESTI[-1])}: girerebbe in parte sul processore, molto più lento."
    return dict(misura, serve_mb=serve, disponibile_mb=disponibile, ci_sta=ci_sta, al_limite=al_limite,
                massimo=massimo, contesto=int(contesto), testo=testo)
