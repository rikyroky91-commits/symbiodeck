"""Luci e TV a voce, senza passare da Claude (dal 2026-11-29).

"Jarvis, spegni le luci del soggiorno", "accendi la tv", "luci della camera al 30 per cento", "di' ad Alexa di
chiudere le tapparelle": Jarvis riconosce la frase sul PC (capisci) e la passa così com'è ad Alexa attraverso il
pannello (POST /api/casa, server/casa.py). Zero token, e la frase non va a nessun modello: arriva solo ad Amazon,
come se l'avessi detta all'Echo. Le richieste più complicate le fa la voce di Jarvis con lo strumento casa().
"""
import json
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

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
# richieste per il PC anche se somigliano a quelle di Alexa ("metti le canzoni di natale su youtube", "non su
# alexa, sul pc"): vanno a Claude e all'esecutore, mai all'Echo (dal 2026-12-05)
_SUL_PC = re.compile(r"\b(?:pc|computer|portatile|desktop|windows|monitor|schermo|youtube|you tube|spotify|"
                     r"browser|chrome|edge|firefox|vlc|twitch|cuffie|auricolari|casse del pc)\b"
                     r"|\b(?:non|senza|niente)\b[^.;]{0,20}?\b(?:alexa|echo)\b")


def capisci(testo):
    """La frase (già in minuscolo, senza "jarvis") -> il comando da mandare ad Alexa, oppure None."""
    t = " ".join(str(testo or "").lower().replace("’", "'").split()).strip(" .!?,")
    m = _AD_ALEXA.match(t)
    if m:
        resto = re.sub(r"^se\s+", "", (m[1] or m[2]).strip(" .!?,"))
        resto = re.sub(r"^(\w+)re\b", lambda v: _IMPERATIVO.get(v[0], v[0]), resto)
        return resto if len(resto) >= 3 else None
    t = _DIETRO.sub("", _DAVANTI.sub("", t, count=1)).strip(" .!?,")
    m = _SCENA.match(t)              # una scena salvata dal tablet: il nome può contenere "gioco" o "tv"
    if m:
        return "scena:" + (m[1] or m[2]).strip()
    if _DEL_PC.search(t) or _SUL_PC.search(t):
        return None
    if not (_COMANDO.match(t) or _PERCENTO.match(t)):
        return None
    primo = t.split(" ", 1)
    primo[0] = _IMPERATIVO.get(primo[0], primo[0])
    return " ".join(primo)


def manda(comando, token, porta=47800, attesa=50):
    """POST /api/casa al pannello. (True, nome dell'Echo) oppure (False, motivo da dire)."""
    ok, d = manda_esito(comando, token, porta, attesa)
    return (True, d.get("echo", "")) if ok else (False, d)


def _nomi(n):
    if not n:
        return "nessuno"
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " e " + n[-1]


def racconta_casa(d):
    """Cosa dire dopo un comando di casa, dall'esito del pannello. Con gli apparecchi comandati direttamente lo
    stato si rilegge dopo il comando: si dice cosa è cambiato davvero (prima diceva "Fatto." anche se le luci
    restavano accese, 2026-12-07)."""
    if d.get("diretto"):
        acceso = d.get("operazione") == "accendi"
        fatti, rimasti, ignoti = d.get("fatti") or [], d.get("non_cambiati") or [], d.get("non_verificati") or []
        verbo = {"accendi": "Acces", "spegni": "Spent"}.get(d.get("operazione"))
        if verbo is None:
            frase = f"Luminosità impostata: {_nomi(fatti)}."
        elif len(fatti) > 3 and not rimasti:
            frase = f"{verbo}e tutte: {len(fatti)} luci."
        else:
            frase = f"{verbo}{'i' if len(fatti) > 1 else 'o'}: {_nomi(fatti)}."
        if rimasti:
            frase += f" Non ha risposto: {_nomi(rimasti)}."
        certi = [n for n in fatti if n not in ignoti]
        if ignoti and not certi:
            frase += " Alexa non mi dice lo stato, quindi non posso verificarlo."
        return frase
    if d.get("scena"):
        rimaste = d.get("non_cambiati") or []
        return f"Scena {d['scena']} attiva." + (f" Non ha risposto: {_nomi(rimaste)}." if rimaste else "")
    if d.get("routine"):
        return f"Fatto, ho avviato la routine {d['routine']}."
    # comando scritto all'Echo: arriva, ma lo stato non torna indietro
    return "L'ho chiesto ad Alexa, ma da qui non vedo se l'ha fatto."


def manda_esito(comando, token, porta=47800, attesa=50):
    """POST /api/casa al pannello. (True, esito del pannello) oppure (False, motivo da dire)."""
    r = urllib.request.Request(f"http://127.0.0.1:{porta}/api/casa", method="POST",
                               data=json.dumps({"comando": comando, "da": "jarvis"}).encode("utf-8"),
                               headers={"X-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=attesa) as risposta:
            return True, json.loads(risposta.read())
    except urllib.error.HTTPError as e:
        try:
            return False, json.loads(e.read()).get("errore") or f"errore {e.code}"
        except ValueError:
            return False, f"errore {e.code}"
    except (OSError, ValueError):
        return False, "il pannello sul PC non risponde"


# ---------------------------------------------------------------- il resto di Alexa (dal 2026-11-29)
# Liste, sveglie, sensori, annunci, routine, musica e le domande da passare ad Alexa+: Jarvis le capisce da solo
# (capisci_altro), le chiede al pannello (azione, POST /api/casa/azione) e dice il risultato (racconta). Zero token.

_NOME_LISTA = r"lista(?: della| delle| dei| di)?(?:\s+(spesa|cose da fare|[\w ]+?))?"
_AGGIUNGI = re.compile(rf"^(?:aggiungi|metti|segna|scrivi)\s+(.+?)\s+(?:alla|nella|sulla|in)\s+{_NOME_LISTA}$")
_TOGLI = re.compile(rf"^(?:togli|cancella|spunta|leva|elimina)\s+(.+?)\s+dalla\s+{_NOME_LISTA}$")
_LEGGI = re.compile(rf"^(?:cosa c'è|che c'è|cosa ho|cosa manca|leggi(?:mi)?|dimmi)\s+(?:nella |sulla |la )?{_NOME_LISTA}$")
_SVEGLIE = re.compile(r"^(?:a che ora|quando)\s+(?:suona|è|ho|c'è|ho messo)\s+(?:la |le )?svegli[ae]\b.*"
                      r"|^(?:che|quali|quante) (?:sveglie|timer)\b.*"
                      r"|^(?:quanto manca (?:al|alla fine del) timer|ho (?:delle |una )?svegli[ae]\b.*)")
_SENSORI = re.compile(r"^(?:che |quanta )?temperatura (?:c'è|ci sono|fa|abbiamo)\b(.*)$"
                      r"|^quanti gradi (?:ci sono|fa|abbiamo)\b(.*)$")
_ANNUNCIO = re.compile(r"^(?:annuncia|fai un annuncio|annuncio)\s+(?:a tutti\s+|in (?:tutta la )?casa\s+)?"
                       r"(?:che\s+)?(.{3,})$"
                       r"|^(?:di'|dì|dici|di) a tutti(?: in casa)?\s+(?:che\s+)?(.{3,})$")
_ROUTINE = re.compile(r"^(?:avvia|fai partire|lancia|esegui|attiva)\s+(?:la\s+)?routine\s+(.{2,})$")
_SCENA = re.compile(r"^(?:avvia|attiva|metti|imposta|accendi)\s+(?:la\s+)?scena\s+(.{2,30})$|^scena\s+(.{2,30})$")
_MUSICA = re.compile(r"^(?:(metti in pausa|pausa|ferma|stoppa|stop|riprendi|fai ripartire|rimetti)\s+(?:la\s+)?musica"
                     r"|(prossima|salta(?: la)?|cambia(?: la)?)\s+canzone|canzone\s+(successiva|precedente))$")
_ALEXA_PIU = re.compile(r"^(?:che tempo (?:fa|farà|fara)|com'è il tempo|che tempo c'è|previsioni(?: del tempo)?|"
                        r"meteo|(?:dammi |dimmi |leggi(?:mi)? )?(?:le )?(?:ultime )?notizie|com'è il traffico|"
                        r"traffico|(?:cosa|che) (?:ho|c'è) (?:in|nel) (?:calendario|agenda)|(?:che|quali) impegni ho)"
                        r"\b.*$")
_ARTICOLO = re.compile(r"^(?:il|lo|la|i|gli|le|un|uno|una|del|dello|della|dei|degli|delle)\s+|^(?:l|un|dell)'\s*")
_MUSICA_ALEXA = re.compile(r"^(?:metti|suona|fammi sentire|riproduci)\s+(?:un po' di |della |dei |delle |la |le |il )?"
                           r"(?:musica|canzon\w*|playlist|radio|album|podcast)\b.*$"
                           r"|^(?:alza|abbassa)\s+(?:il\s+)?volume\s+(?:di alexa|dell'echo|degli echo)\b.*$")
_DEL_PC_TEMP = re.compile(r"\b(?:pc|computer|cpu|gpu|processore|scheda video|disco|ssd|tablet|nvme)\b")


def capisci_altro(testo, routine=()):
    """La frase (minuscola, senza "jarvis") -> (azione, argomenti) per il pannello, oppure None.
    routine: i nomi delle routine di Alexa (una frase uguale al nome la avvia: "buonanotte")."""
    t = " ".join(str(testo or "").lower().replace("’", "'").split()).strip(" .!?,")
    t = _DIETRO.sub("", _DAVANTI.sub("", t, count=1)).strip(" .!?,")
    if len(t) < 3:
        return None
    m = _AGGIUNGI.match(t)
    if m:
        return "aggiungi", {"cosa": _ARTICOLO.sub("", m[1]), "lista": (m[2] or "spesa").strip()}
    m = _TOGLI.match(t)
    if m:
        return "spunta", {"cosa": _ARTICOLO.sub("", m[1]), "lista": (m[2] or "spesa").strip()}
    m = _LEGGI.match(t)
    if m:
        return "lista", {"lista": (m[1] or "spesa").strip()}
    if _SVEGLIE.match(t):
        return "sveglie", {}
    m = _SENSORI.match(t)
    if m and not _DEL_PC_TEMP.search(t):
        dove = re.sub(r"^(?:in|nel|nella|della|del)\s+", "", (m[1] or m[2] or "").strip(" ?"))
        return "sensori", {"dove": dove}
    m = _ANNUNCIO.match(t)
    if m:
        return "annuncio", {"testo": (m[1] or m[2]).strip(), "echo": "tutti"}
    m = _ROUTINE.match(t)
    if m:
        return "routine", {"nome": m[1]}
    for nome in routine:
        if nome and t == " ".join(str(nome).lower().split()).strip(" .!?"):
            return "routine", {"nome": nome}
    if _SUL_PC.search(t):   # musica, video, meteo e notizie sul PC: li fa l'esecutore, non l'Echo
        return None
    m = _MUSICA.match(t)
    if m:
        parola = m[1] or m[2] or m[3] or ""
        comando = ("pausa" if parola in ("metti in pausa", "pausa") else
                   "stop" if parola in ("ferma", "stoppa", "stop") else
                   "riprendi" if parola in ("riprendi", "fai ripartire", "rimetti") else
                   "indietro" if parola == "precedente" else "avanti")
        return "musica", {"comando": comando}
    if _ALEXA_PIU.match(t) or _MUSICA_ALEXA.match(t):
        return "chiedi", {"comando": t}
    return None


def azione(nome, token, porta=47800, attesa=50, **args):
    """POST /api/casa/azione al pannello. (True, dati) oppure (False, motivo da dire)."""
    r = urllib.request.Request(f"http://127.0.0.1:{porta}/api/casa/azione", method="POST",
                               data=json.dumps(dict(args, azione=nome, da="jarvis")).encode("utf-8"),
                               headers={"X-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=attesa) as risposta:
            return True, json.loads(risposta.read())
    except urllib.error.HTTPError as e:
        try:
            return False, json.loads(e.read()).get("errore") or f"errore {e.code}"
        except ValueError:
            return False, f"errore {e.code}"
    except (OSError, ValueError):
        return False, "il pannello sul PC non risponde"


_cache = {"pronta": (0.0, False), "routine": (0.0, [])}


def pronta(token, porta=47800):
    """Alexa installata e collegata (chiesto al pannello al massimo ogni minuto)."""
    alle, valore = _cache["pronta"]
    if time.time() - alle < 60:
        return valore
    r = urllib.request.Request(f"http://127.0.0.1:{porta}/api/casa", headers={"X-Token": token})
    try:
        with urllib.request.urlopen(r, timeout=3) as risposta:
            d = json.loads(risposta.read())
            valore = bool(d.get("installata") and d.get("collegata"))
    except (OSError, ValueError):
        valore = False
    _cache["pronta"] = (time.time(), valore)
    return valore


def routine_note(token, porta=47800):
    """I nomi delle routine di Alexa, aggiornati ogni 10 minuti in un altro thread (la prima volta: nessuno)."""
    alle, nomi = _cache["routine"]
    if time.time() - alle > 600:
        _cache["routine"] = (time.time(), nomi)

        def leggi():
            ok, d = azione("routine_elenco", token, porta, attesa=60)
            if ok:
                _cache["routine"] = (time.time(), [str(n) for n in d.get("routine") or []])
        threading.Thread(target=leggi, name="routine-alexa", daemon=True).start()
    return nomi


def _elenca(voci):
    voci = [str(v) for v in voci if v]
    if len(voci) <= 1:
        return "".join(voci)
    return ", ".join(voci[:-1]) + " e " + voci[-1]


def _quando(iso, adesso=None):
    try:
        q = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return str(iso or "")
    if adesso is None:
        adesso = datetime.now(q.tzinfo) if q.tzinfo else datetime.now()
    elif q.tzinfo and not adesso.tzinfo:
        q = q.astimezone().replace(tzinfo=None)
    ora = f"{q.hour}:{q.minute:02d}"
    if q.date() == adesso.date():
        return f"alle {ora}"
    if q.date() == (adesso + timedelta(days=1)).date():
        return f"domani alle {ora}"
    giorni = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
    return f"{giorni[q.weekday()]} alle {ora}" if (q - adesso).days < 6 else f"il {q.day}/{q.month} alle {ora}"


def _gradi(v):
    try:
        return f"{float(v):.1f}".removesuffix(".0").replace(".", ",")
    except (TypeError, ValueError):
        return str(v)


def racconta(nome, dati, args=None, adesso=None):
    """Quello che Jarvis dice dopo un'azione riuscita (anche il testo per gli strumenti della voce)."""
    args = args or {}
    lista = dati.get("lista", "lista")
    if nome == "lista":
        voci = dati.get("elementi") or []
        if not voci:
            return f"La {lista} è vuota."
        resto = f", e altre {len(voci) - 15} cose." if len(voci) > 15 else "."
        return f"Nella {lista}: {_elenca(voci[:15])}{resto}"
    if nome == "aggiungi":
        return f"Aggiunto {dati.get('aggiunto', '')} alla {lista}."
    if nome == "spunta":
        return f"Tolto {dati.get('spuntato', '')} dalla {lista}."
    if nome == "sveglie":
        voci = dati.get("sveglie") or []
        if not voci:
            return "Sugli Echo non ci sono sveglie, timer o promemoria."
        tipi = {"alarm": "sveglia", "timer": "timer", "reminder": "promemoria"}
        frasi = []
        for p in voci[:4]:
            tipo = str(p.get("tipo", "")).lower()
            tipo = next((v for k, v in tipi.items() if k in tipo), tipo or "sveglia")
            etichetta = f" \"{p['etichetta']}\"" if p.get("etichetta") else ""
            frasi.append(f"{tipo}{etichetta} {_quando(p.get('quando', ''), adesso)} su {p.get('echo', '')}")
        testo = _elenca(frasi)
        return testo[:1].upper() + testo[1:] + "."
    if nome == "sensori":
        dove = str(args.get("dove") or "").lower()
        temp = [s for s in dati.get("sensori") or [] if "temp" in str(s.get("nome", "")).lower()]
        if dove:
            temp = [s for s in temp if dove in str(s.get("echo", "")).lower()] or temp
        if not temp:
            return "Nessun Echo ha un sensore di temperatura."
        testo = _elenca([f"{_gradi(s.get('valore'))} gradi su {s.get('echo', '')}" for s in temp[:4]])
        return testo[:1].upper() + testo[1:] + "."
    if nome == "storico":
        voci = dati.get("storico") or []
        if not voci:
            return "Alexa non ha richieste recenti."
        r = voci[0]
        chi = f" di {r['chi']}" if r.get("chi") else ""
        return f"L'ultima richiesta ad Alexa{chi}: \"{r.get('detto', '')}\", su {r.get('echo', '')}."
    if nome == "annuncio":
        return f"Annunciato su {dati.get('dove', 'Alexa')}."
    if nome == "routine":
        return f"Routine {dati.get('routine', '')} avviata."
    if nome == "routine_elenco":
        nomi = dati.get("routine") or []
        return f"Le routine di Alexa: {_elenca(nomi)}." if nomi else "Su Alexa non ci sono routine."
    if nome == "liste":
        return f"Le liste di Alexa: {_elenca(dati.get('liste') or [])}."
    return "Fatto."


class PausaMusica:
    """Mentre parli a Jarvis la musica degli Echo va in pausa, poi riparte (solo quella che stava suonando).
    attivo(True/False) a ogni cambio di stato: lavora in un thread, così Jarvis non aspetta Amazon."""

    def __init__(self, token, log=print, abilitata=lambda: True, pronta_fn=None, azione_fn=None):
        self.token, self.log, self.abilitata = token, log, abilitata
        self._pronta = pronta_fn or (lambda: pronta(self.token()))
        self._azione = azione_fn or (lambda nome, **a: azione(nome, self.token(), attesa=30, **a))
        self._blocco = threading.Lock()
        self._attivo = False
        self._salta = False
        self.fermati = []

    def dimentica(self):
        """La musica l'hai scelta tu in questa conversazione ("metti jazz", "riprendi"): alla fine non si riprende
        quella messa in pausa da Jarvis."""
        self._salta = True

    def attivo(self, si):
        if si == self._attivo:
            return
        self._attivo = si
        if si:
            self._salta = False
        if si and not (self.abilitata() and self._pronta()):
            return
        threading.Thread(target=self._fai, args=(si,), name="pausa-musica", daemon=True).start()

    def _fai(self, si):
        with self._blocco:   # una pausa ancora in corso finisce prima della ripresa
            if si:
                if self.fermati or not self._attivo:
                    return
                ok, d = self._azione("pausa_musica")
                if ok and d.get("fermati"):
                    self.fermati = list(d["fermati"])
                    self.log("musica degli Echo in pausa:", len(self.fermati))
                if not self._attivo and self.fermati:   # la conversazione è già finita intanto
                    self._riprendi()
            elif self.fermati:
                self._riprendi()

    def _riprendi(self):
        fermati, self.fermati = self.fermati, []
        if self._salta:
            self.log("musica degli Echo: non la riprendo, l'hai cambiata tu")
            return
        ok, d = self._azione("riprendi_musica", seriali=fermati)
        self.log("musica degli Echo ripresa" if ok else f"musica degli Echo non ripresa: {d}")
