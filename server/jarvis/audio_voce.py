"""Volume delle app e uscita audio a voce, senza modelli (2026-12-23, piano punto 19).

"metti l'audio sulle cuffie", "passa alle casse", "volume di Discord al 30", "alza il volume di Spotify", "muta Chrome".
Jarvis capisce la frase qui e la passa al pannello (POST /api/audio, server/audio_pc.py)."""
import json
import re
import urllib.error
import urllib.request

_USCITA = re.compile(r"^(?:metti|manda|sposta|passa|porta|fammi sentire)\s+(?:l'audio|il suono|l'uscita audio|tutto l'audio)\s+"
                     r"(?:del pc\s+)?(?:sull[ae]|sugli|sul|sui|su|nell[ae]|negli|in|all[ae]|agli|al|ai|a|dall[ae]|dagli|dal)\s+(.{2,40})$"
                     r"|^(?:passa|cambia)\s+(?:all[ae]|agli|al|ai|sull[ae]|sugli|sul)\s+"
                     r"(cuffi[ae]|cuffiette|auricolar[ei]|casse|altoparlanti|soundbar)$")
_LIVELLO = re.compile(r"^(?:(?:metti|imposta|porta|alza|abbassa|regola)\s+)?(?:il\s+)?volume\s+(?:di\s+|del\s+|dell[ao']\s*|della\s+)"
                      r"(.{2,40}?)\s+(?:al|a)\s+(\d{1,3})\s*(?:%|per ?cento)?$")
_SU_GIU = re.compile(r"^(alza|aumenta|abbassa|diminuisci|riduci)\s+(?:un po'\s+)?(?:il\s+)?volume\s+(?:di\s+|del\s+|dell[ao']\s*|della\s+)(.{2,40})$")
_MUTO = re.compile(r"^(?:muta|silenzia|metti (?:in )?muto|togli l'audio (?:a|ad|di))\s+(.{2,40})$")
_RISENTI = re.compile(r"^(?:smuta|togli il muto (?:a|ad|di)|rimetti l'audio (?:a|ad|di)|riattiva l'audio di)\s+(.{2,40})$")
_TUTTO = re.compile(r"^(?:il\s+)?(?:pc|computer|windows|tutto)$")
# il volume dell'Echo, dei microfoni e la voce di Jarvis non sono di qui
_NON_QUI = re.compile(r"\b(?:alexa|echo|microfon\w*|jarvis|tablet|visore|telefono|notifiche)\b")


def capisci(testo):
    """La frase (minuscola, senza "jarvis") -> il corpo per /api/audio, oppure None."""
    t = " ".join(str(testo or "").lower().replace("’", "'").split()).strip(" .!?,")
    t = re.sub(r"^(?:per favore |mi |puoi |ora |adesso )+", "", t)
    t = re.sub(r"[ ,]+(?:per favore|grazie)$", "", t)
    if _NON_QUI.search(t):
        return None
    m = _USCITA.match(t)
    if m:
        return {"uscita": (m[1] or m[2]).strip()}

    def app(nome):
        return "" if _TUTTO.match(nome.strip()) else nome.strip()
    m = _LIVELLO.match(t)
    if m:
        return {"app": app(m[1]), "volume": min(100, int(m[2]))}
    m = _SU_GIU.match(t)
    if m:
        return {"app": app(m[2]), "di": 15 if m[1] in ("alza", "aumenta") else -15}
    m = _RISENTI.match(t)
    if m:
        return {"app": app(m[1]), "muto": False}
    m = _MUTO.match(t)
    if m:
        return {"app": app(m[1]), "muto": True}
    return None


def manda(corpo, token, porta=47800, attesa=12):
    """POST /api/audio al pannello: (True, cosa è cambiato) oppure (False, motivo)."""
    r = urllib.request.Request(f"http://127.0.0.1:{porta}/api/audio", method="POST", data=json.dumps(corpo).encode("utf-8"),
                               headers={"X-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=attesa) as risposta:
            return True, json.loads(risposta.read()).get("messaggio") or "Fatto"
    except urllib.error.HTTPError as e:
        try:
            return False, json.loads(e.read()).get("errore") or f"errore {e.code}"
        except ValueError:
            return False, f"errore {e.code}"
    except (OSError, ValueError):
        return False, "il pannello sul PC non risponde"
