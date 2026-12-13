"""LLM locale sul PC: zero token Claude. Quale e dove lo dice server/modello_locale.py (configurazione guidata: la
cartella del worker C:\\Users\\<utente>\\llm, llama.cpp scaricato dal pannello o un server esterno come Ollama).

Serve a due cose: frasi brevi (gli aggiornamenti "a che punto sono", quando il server è già acceso) e la modalità
emergenza (senza Internet o fuori dai limiti di Claude, vedi emergenza.py)."""
import json
import sys
import urllib.request
from pathlib import Path

try:
    import modello_locale
except ImportError:      # jarvis importato da fuori della cartella server
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import modello_locale


def indirizzo():
    return modello_locale.indirizzo()


def nome():
    return modello_locale.nome_modello()


def attivo(attesa=1.5):
    """True se il modello locale risponde (acceso dal worker, dal pannello o dalla modalità emergenza)."""
    return modello_locale.attivo(attesa)


def occupato(attesa=2):
    """True se llama-server sta lavorando a una richiesta adesso (/slots, is_processing). False se non si sa."""
    try:
        with urllib.request.urlopen(indirizzo() + "/slots", timeout=attesa) as r:
            return any(c.get("is_processing") for c in json.loads(r.read()))
    except Exception:
        return False


def contesto(attesa=2):
    """Token di contesto di llama-server per richiesta (GET /props), o None se non lo dice."""
    try:
        with urllib.request.urlopen(indirizzo() + "/props", timeout=attesa) as r:
            d = json.loads(r.read())
    except (OSError, ValueError):
        return None
    n = (d.get("default_generation_settings") or {}).get("n_ctx") or d.get("n_ctx")
    return int(n) if isinstance(n, (int, float)) and n > 0 else None


def frase(sistema, utente, max_token=80, attesa=15, una_riga=True):
    """Una risposta breve dal modello locale (API compatibile OpenAI di llama-server). None se non va."""
    corpo = {"model": nome(), "max_tokens": max_token, "temperature": 0.7,
             "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": utente}]}
    r = urllib.request.Request(indirizzo() + "/v1/chat/completions", data=json.dumps(corpo).encode("utf-8"),
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=attesa) as risposta:
            testo = json.loads(risposta.read())["choices"][0]["message"]["content"]
    except (OSError, ValueError, KeyError, IndexError):
        return None
    testo = (testo or "").strip().strip('"')
    if not una_riga:
        return testo or None
    return testo.splitlines()[0].strip() if testo else None


def vede(attesa=1.5):
    """True se llama-server è acceso con un modello che vede le immagini (avviato con --mmproj): GET /props."""
    try:
        with urllib.request.urlopen(indirizzo() + "/props", timeout=attesa) as r:
            d = json.loads(r.read())
    except (OSError, ValueError):
        return False
    return bool((d.get("modalities") or {}).get("vision"))


def descrivi(jpeg, domanda="Descrivi in due frasi brevi, in italiano, chi e cosa vedi in questa stanza.",
             max_token=120, attesa=40):
    """Modalità Ultron, "Jarvis, cosa vedi?": la foto al modello locale che vede (zero token Claude, niente esce
    dal PC). None se non va."""
    import base64
    contenuto = [{"type": "text", "text": domanda},
                 {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}]
    corpo = {"model": nome(), "max_tokens": max_token, "temperature": 0.3,
             "messages": [{"role": "user", "content": contenuto}]}
    r = urllib.request.Request(indirizzo() + "/v1/chat/completions", data=json.dumps(corpo).encode("utf-8"),
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=attesa) as risposta:
            testo = json.loads(risposta.read())["choices"][0]["message"]["content"]
    except (OSError, ValueError, KeyError, IndexError):
        return None
    return (testo or "").strip() or None
