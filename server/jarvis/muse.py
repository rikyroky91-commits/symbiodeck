"""Muse di Meta (Meta Model API) dentro Jarvis (dal 2026-12-07, richiesta dell'utente: "integra tutti e tre i punti").

Tre usi, tutti facoltativi e spenti da soli se manca la chiave:
1. cervello di riserva: quando la quota di Claude sta per finire (o Claude è fuori dai limiti) Jarvis passa a Muse
   Spark invece che al modello locale, se Internet c'è. Lo stesso Claude Code del cervello locale (emergenza.py),
   puntato a https://api.meta.ai, che parla anche il formato Anthropic: strumenti, guardia e schermo restano uguali.
   Non usa la scheda video, quindi va anche mentre giochi;
2. lavori leggeri e frequenti (fatti da ricordare, lezioni, frasi di aggiornamento, riassunti): Muse Ember, il più
   economico, al posto di Haiku. Così si consuma meno quota di Claude;
3. seconda opinione: una domanda a Muse Spark, anche guardando lo schermo, e "cosa vedi?" di Ultron quando sul PC
   non c'è un modello che vede.

Chiave: https://dev.meta.ai -> API keys, poi in server/jarvis-dati/muse.json {"chiave": "..."} (fuori da git) o
nella variabile d'ambiente MODEL_API_KEY. Mai in modalità privata (lì niente esce dal PC). Le immagini vanno solo ai
modelli Standard (il modo "contributor", più economico, lascia a Meta il permesso di allenarsi sui contenuti).
API compatibile con OpenAI: POST https://api.meta.ai/v1/chat/completions, "Authorization: Bearer <chiave>".
Solo libreria standard.
"""
import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://api.meta.ai"
FILE = Path(__file__).resolve().parent.parent / "jarvis-dati" / "muse.json"
MODELLO = "muse-spark-1.3"        # cervello e seconda opinione
LEGGERO = "muse-ember-1.0"        # lavori leggeri: il più economico
CON_CONTRIBUTOR = {"muse-spark-1.3", "muse-spark-1.2"}   # gli unici che hanno la variante "-contributor"


def chiave():
    k = os.environ.get("MODEL_API_KEY", "").strip()
    if k:
        return k
    try:
        return str(json.loads(FILE.read_text(encoding="utf-8")).get("chiave") or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


def salva_chiave(valore):
    """Dalle impostazioni: la chiave nel file fuori da git ("" la toglie)."""
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps({"chiave": str(valore or "").strip()}), encoding="utf-8")


def pronto(imp):
    """Muse si può usare: c'è la chiave, è acceso nelle impostazioni e non si è in modalità privata."""
    return bool(imp.get("muse", True)) and not imp.get("privata") and bool(chiave())


def modello(imp, leggero=False, immagini=False):
    m = imp.get("muse_leggero" if leggero else "muse_modello") or (LEGGERO if leggero else MODELLO)
    if imp.get("muse_contributor") and not immagini and m in CON_CONTRIBUTOR:
        m += "-contributor"
    return m


def chiedi(messaggi, imp, leggero=False, max_token=400, ragionamento="minimal", attesa=40, immagini=False):
    """Una risposta di Muse (testo), o None se non va. Nessuna eccezione verso Jarvis."""
    k = chiave()
    if not k:
        return None
    # Muse ragiona prima di rispondere e i token del ragionamento contano nell'uscita: margine di 1024
    corpo = {"model": modello(imp, leggero, immagini), "messages": messaggi,
             "max_completion_tokens": max_token + 1024, "reasoning_effort": ragionamento}

    def manda(c):
        r = urllib.request.Request(BASE + "/v1/chat/completions", data=json.dumps(c).encode("utf-8"),
                                   headers={"Authorization": "Bearer " + k, "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=attesa) as risposta:
            return json.loads(risposta.read())
    try:
        try:
            d = manda(corpo)
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise
            # campo non accettato da questo modello: la forma più semplice di OpenAI
            d = manda({"model": corpo["model"], "messages": messaggi, "max_tokens": max_token + 1024})
        testo = d["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as e:
        try:
            dettaglio = e.read()[:200].decode("utf-8", "replace")
        except OSError:
            dettaglio = ""
        ULTIMO_ERRORE[0] = f"HTTP {e.code} {dettaglio}".strip()
        return None
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        ULTIMO_ERRORE[0] = repr(e)[:200]
        return None
    ULTIMO_ERRORE[0] = ""
    if isinstance(testo, list):    # contenuto a parti
        testo = "".join(p.get("text", "") for p in testo if isinstance(p, dict))
    return (testo or "").strip() or None


ULTIMO_ERRORE = [""]


def frase(sistema, utente, imp, max_token=400, attesa=30):
    """Lavoro leggero (Muse Ember): come llm_locale.frase, ma testo intero. Il "developer" al posto del "system",
    come consigliano i documenti di Meta."""
    return chiedi([{"role": "developer", "content": sistema}, {"role": "user", "content": utente}], imp,
                  leggero=True, max_token=max_token, attesa=attesa)


def guarda(domanda, imp, jpeg=(), sistema="", max_token=500, attesa=60):
    """Seconda opinione di Muse Spark, con zero o più immagini JPEG (screenshot, foto)."""
    parti = [{"type": "text", "text": domanda}]
    for j in jpeg or ():
        parti.append({"type": "image_url",
                      "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(j).decode()}})
    messaggi = ([{"role": "developer", "content": sistema}] if sistema else []) + [{"role": "user", "content": parti}]
    return chiedi(messaggi, imp, max_token=max_token, ragionamento="low", attesa=attesa, immagini=bool(jpeg))


def schermata(numero=1, lato=1568):
    """JPEG dello schermo (1 = principale), lato lungo al massimo `lato`. None se non si può."""
    try:
        import io

        import mss
        from PIL import Image
        with mss.mss() as m:
            s = m.monitors[numero if 1 <= numero < len(m.monitors) else 1]
            grezza = m.grab(s)
        img = Image.frombytes("RGB", grezza.size, grezza.bgra, "raw", "BGRX")
        scala = min(1.0, lato / max(img.width, img.height))
        if scala < 1:
            img = img.resize((int(img.width * scala), int(img.height * scala)), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)
        return buf.getvalue()
    except Exception:   # noqa: BLE001  (niente schermo, librerie mancanti)
        return None


def ambiente_claude_code(imp):
    """Le variabili per far parlare Claude Code con Muse (cervello di riserva, emergenza.EsecutoreMuse)."""
    m = modello(imp)
    return {"ANTHROPIC_BASE_URL": BASE, "ANTHROPIC_AUTH_TOKEN": chiave(), "ANTHROPIC_MODEL": m,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": modello(imp, leggero=True), "ANTHROPIC_DEFAULT_SONNET_MODEL": m,
            "ANTHROPIC_DEFAULT_OPUS_MODEL": m}
