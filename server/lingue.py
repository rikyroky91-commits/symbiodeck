"""Lingue di pannello e Jarvis: italiano (l'originale), inglese, cinese, russo, tedesco, francese, spagnolo.

I testi sono scritti in italiano nel codice; web/lingue/<codice>.json traduce ogni frase italiana nella lingua scelta
(stesso file per le pagine, web/lingue.js, e per le frasi fisse che Jarvis dice a voce, T()). Una frase con parti che
cambiano usa {0}, {1}…: "Occhio: {0} è a {1} gradi da più di mezzo minuto.".
La scelta sta in server/config.json ("lingua"); se manca vale quella di Windows (inglese se non è tra queste).
Le risposte di Claude e del cervello locale non passano da qui: il prompt dice loro in che lingua parlare (istruzione()).
"""
import json
import locale
import re
from pathlib import Path

QUI = Path(__file__).resolve().parent
CONFIG = QUI / "config.json"
CARTELLA = QUI.parent / "web" / "lingue"

# nome: come si chiama nella sua lingua (menu); in_lingua: per le frasi "Jarvis risponde in …" tradotte;
# inglese: per il prompt di Claude; whisper: codice del riconoscimento vocale; voce: voce neurale di edge-tts
LINGUE = {
    "it": {"nome": "Italiano", "in_lingua": "italiano", "inglese": "Italian", "whisper": "it",
           "voce": "it-IT-DiegoNeural"},
    "en": {"nome": "English", "in_lingua": "English", "inglese": "English", "whisper": "en",
           "voce": "en-GB-RyanNeural"},
    "zh": {"nome": "中文", "in_lingua": "中文", "inglese": "Simplified Chinese (Mandarin)", "whisper": "zh",
           "voce": "zh-CN-YunxiNeural"},
    "ru": {"nome": "Русский", "in_lingua": "по-русски", "inglese": "Russian", "whisper": "ru",
           "voce": "ru-RU-DmitryNeural"},
    "de": {"nome": "Deutsch", "in_lingua": "Deutsch", "inglese": "German", "whisper": "de",
           "voce": "de-DE-ConradNeural"},
    "fr": {"nome": "Français", "in_lingua": "français", "inglese": "French", "whisper": "fr",
           "voce": "fr-FR-HenriNeural"},
    "es": {"nome": "Español", "in_lingua": "español", "inglese": "Spanish", "whisper": "es",
           "voce": "es-ES-AlvaroNeural"},
}

_cache = {}


def _con_cache(chiave, percorso, leggi):
    """Rilegge il file solo se è cambiato (la lingua si può cambiare mentre pannello e Jarvis girano)."""
    try:
        quando = percorso.stat().st_mtime
    except OSError:
        quando = None
    vecchio = _cache.get(chiave)
    if vecchio and vecchio[0] == quando:
        return vecchio[1]
    try:
        valore = leggi() if quando is not None else None
    except (OSError, ValueError):
        valore = None
    _cache[chiave] = (quando, valore)
    return valore


def di_windows():
    """La lingua dell'interfaccia di Windows tra quelle supportate (inglese se non c'è)."""
    codice = ""
    try:
        import ctypes
        codice = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    except (AttributeError, OSError):
        codice = locale.getlocale()[0] or ""
    codice = (codice or "").lower()[:2]
    return codice if codice in LINGUE else "en"


def lingua():
    """Il codice della lingua scelta: config.json "lingua", se no quella di Windows."""
    cfg = _con_cache("config", CONFIG, lambda: json.loads(CONFIG.read_text(encoding="utf-8"))) or {}
    scelta = cfg.get("lingua") if isinstance(cfg, dict) else None
    return scelta if scelta in LINGUE else di_windows()


def info(codice=None):
    return LINGUE[codice or lingua()]


def elenco():
    return {k: v["nome"] for k, v in LINGUE.items()}


def _dizionario(codice):
    if codice == "it":
        return None
    f = CARTELLA / f"{codice}.json"
    return _con_cache("diz-" + codice, f, lambda: _prepara(json.loads(f.read_text(encoding="utf-8"))))


def _prepara(d):
    esatte, modelli = {}, []
    for k, v in d.items():
        if k.startswith("_"):
            continue
        if re.search(r"\{\d\}", k):
            ordine = [int(x) for x in re.findall(r"\{(\d)\}", k)]
            modello = re.escape(k)
            modello = re.sub(r"\\\{\d\\\}", "(.+?)", modello)
            modelli.append((re.compile("^" + modello + "$", re.S), v, ordine))
        else:
            esatte[k] = v
    modelli.sort(key=lambda m: -len(m[0].pattern))
    return esatte, modelli


_DAVANTI = re.compile(r"^([^\w\"'«“(¿¡]+)(.*)$", re.S)


def T(testo, codice=None):
    """La frase italiana `testo` nella lingua scelta; com'è se non c'è la traduzione (o se è già in un'altra lingua)."""
    codice = codice or lingua()
    if codice == "it" or not testo:
        return testo
    diz = _dizionario(codice)
    if not diz:
        return testo
    esatte, modelli = diz

    def cerca(t):
        if t in esatte:
            return esatte[t]
        for re_, a, ordine in modelli:
            m = re_.match(t)
            if m:
                valori = {n: m.group(j + 1) for j, n in enumerate(ordine)}
                return re.sub(r"\{(\d)\}", lambda x: T(valori.get(int(x.group(1)), ""), codice), a)
        return None

    t = testo.strip()
    r = cerca(t)
    if r is None:
        m = _DAVANTI.match(t)
        if m and m.group(2):
            r2 = cerca(m.group(2))
            if r2 is not None:
                r = m.group(1) + r2
    if r is None:
        return testo
    i = testo.find(t)
    return testo[:i] + r + testo[i + len(t):]


def istruzione(codice=None):
    """Riga da aggiungere ai prompt di Claude e del cervello locale (vuota in italiano: i prompt sono in italiano)."""
    codice = codice or lingua()
    if codice == "it":
        return ""
    nome = LINGUE[codice]["inglese"]
    return ("\n\n# Language\nThe user speaks " + nome + ". Always answer, speak and write in " + nome
            + ", whatever the language of these instructions. Keep names of apps, files and commands as they are.\n")
