"""Luci e TV a voce, senza passare da Claude (dal 2026-11-29).

"Jarvis, spegni le luci del soggiorno", "accendi la tv", "luci della camera al 30 per cento", "di' ad Alexa di
chiudere le tapparelle": Jarvis riconosce la frase sul PC (capisci) e la passa così com'è ad Alexa attraverso il
pannello (POST /api/casa, server/casa.py). Zero token, e la frase non va a nessun modello: arriva solo ad Amazon,
come se l'avessi detta all'Echo. Le richieste più complicate le fa la voce di Jarvis con lo strumento casa().
"""
import json
import re
import urllib.error
import urllib.request

_COSE = (r"(?:luc[ei]|lampad\w*|lampion\w*|lumin\w*|abat-?jour|faretti|led|strisci[ae] led|tv|tiv[uù]|"
         r"televisor[ei]|televisione|tele|condizionator[ei]|climatizzator[ei]|ventilator[ei]|stufa|stufett\w*|"
         r"pres[ae] (?:smart|intelligent\w*|della|del|in)|tapparell\w*|serrand\w*|tend[ae]|soundbar|casse)")
_VERBI = (r"(?:accendi|spegni|spengi|alza|abbassa|imposta|metti|regola|attenua|aumenta|diminuisci|riduci|cambia|"
          r"apri|chiudi|sposta|accender\w*|spegner\w*|alzar\w*|abbassar\w*|aprir\w*|chiuder\w*|impostar\w*|metter\w*)")
_COMANDO = re.compile(rf"^{_VERBI}\b.*\b{_COSE}\b.*$")
_PERCENTO = re.compile(rf"^(?:le |la |il |i |gli )?{_COSE}\b.*\b(?:al|a) \d{{1,3}}\s*(?:%|per ?cento)$")
_AD_ALEXA = re.compile(r"^(?:di'|dì|di|dici|dille|chiedi|domanda)\s+(?:ad|a)\s+alexa\s+(?:di\s+|che\s+)?(.{3,})$"
                       r"|^alexa[,\s]+(.{3,})$")
_DAVANTI = re.compile(r"^(?:per favore |per piacere |ehi |senti |dai |ora |adesso )*"
                      r"(?:(?:mi |ci )?(?:puoi|potresti|riesci a|vorrei che|devi|fammi il favore di) )?(?:mi |ci )?")
_DIETRO = re.compile(r"\s*(?:,?\s*(?:per favore|per piacere|grazie|grazie mille|dai))+$")
_IMPERATIVO = {"accendere": "accendi", "spegnere": "spegni", "alzare": "alza", "abbassare": "abbassa", "aprire": "apri",
               "chiudere": "chiudi", "impostare": "imposta", "mettere": "metti"}
# cose del PC che non sono di Alexa (anche se la frase contiene "luci" o "tv")
_DEL_PC = re.compile(r"\b(?:pc|computer|monitor|schermo|tablet|sentinella|jarvis|visore|tastiera|mouse|rgb|"
                     r"secondo monitor|gioco|steam|pannello)\b")


def capisci(testo):
    """La frase (già in minuscolo, senza "jarvis") -> il comando da mandare ad Alexa, oppure None."""
    t = " ".join(str(testo or "").lower().replace("’", "'").split()).strip(" .!?,")
    m = _AD_ALEXA.match(t)
    if m:
        resto = re.sub(r"^se\s+", "", (m[1] or m[2]).strip(" .!?,"))
        resto = re.sub(r"^(\w+)re\b", lambda v: _IMPERATIVO.get(v[0], v[0]), resto)
        return resto if len(resto) >= 3 else None
    t = _DIETRO.sub("", _DAVANTI.sub("", t, count=1)).strip(" .!?,")
    if _DEL_PC.search(t):
        return None
    if not (_COMANDO.match(t) or _PERCENTO.match(t)):
        return None
    primo = t.split(" ", 1)
    primo[0] = _IMPERATIVO.get(primo[0], primo[0])
    return " ".join(primo)


def manda(comando, token, porta=47800, attesa=50):
    """POST /api/casa al pannello. (True, nome dell'Echo) oppure (False, motivo da dire)."""
    r = urllib.request.Request(f"http://127.0.0.1:{porta}/api/casa", method="POST",
                               data=json.dumps({"comando": comando, "da": "jarvis"}).encode("utf-8"),
                               headers={"X-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=attesa) as risposta:
            d = json.loads(risposta.read())
            return True, d.get("echo", "")
    except urllib.error.HTTPError as e:
        try:
            return False, json.loads(e.read()).get("errore") or f"errore {e.code}"
        except ValueError:
            return False, f"errore {e.code}"
    except (OSError, ValueError):
        return False, "il pannello sul PC non risponde"
