"""Jarvis: il cuore. Ascolta la parola chiave, capisce la richiesta, la passa a Claude Code e risponde a voce.

    cd server
    python -m jarvis                 avvio normale (lo fa pannello.py)
    python -m jarvis --scrivi "..."  manda una richiesta scritta e dice la risposta, poi esce (prova)

Stati: spento, riposo (aspetta "Ehi Jarvis"), ascolto, penso (trascrizione), lavoro (Claude Code),
parlo, conferma (aspetta sì/no), seguito (dopo una risposta ascolta ancora qualche secondo senza parola chiave).
"""
import ipaddress
import itertools
import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np

from . import annulla, audio, audio_voce, bacchetta, casa_voce, chi_parla, consapevolezza, diario, fine_turno, gemini, istantanei, lezioni, \
    llm_locale, memoria, muse, note_app, profili, schede, siti, tastiera, ultron, visore
from .cervello import Cervello
from .emergenza import CervelloLocale, CervelloMuse, Emergenza, SintesiLocale, SintesiMaschile
from .esecutore import cartella_lavoro_valida, claude_valido, trova_claude
from .memoria import UTENTE, Memoria
from .allena_parola import Registrazione
from .permessi import Permessi
from .promemoria import Promemoria, capisci as capisci_promemoria
from .quota import QuotaClaude
from .sicurezza import oscura
from .sovrimpressione import GestoreSovrimpressione
from .trame import Frasi, Interruzione, riconosci_correzione_ascolto, risposta_conferma
from .voce_claude import ALLUCINAZIONI, MODELLI_STT, MODELLI_STT_CPU, VOCI, Sintesi, Trascrittore

SERVER = Path(__file__).resolve().parent.parent
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))
from http_comune import TAILSCALE, calcola_range, livello_token, origine_cors, rete_locale  # noqa: E402
import sequenze  # noqa: E402
import sessione_gioco  # noqa: E402
CONFIG_PANNELLO = SERVER / "config.json"
CONFIG = SERVER / "jarvis.json"
DATI = SERVER / "jarvis-dati"
REGISTRO = SERVER / "jarvis.log"
PORTA = 47802

PREDEFINITE = {
    "attivo": True,
    # la voce parla e smista (i lavori veri li fa l'esecutore): Haiku risponde prima e consuma meno. L'esecutore resta
    # Opus, che sbaglia meno con schermo, finestre e browser (un lavoro rifatto è la cosa più lenta e più cara), con
    # ragionamento medio: ogni passo pensa meno, e un compito ne fa molti (2026-11-29)
    "modello_voce": "haiku",       # chi parla: risponde subito (opus | sonnet | haiku | gemini)
    "gemini_modello": "gemini-3.8-flash",
    "effort_voce": "low",          # low | medium | high | xhigh | max
    "modello_compiti": "opus",     # l'esecutore dei compiti veri (sotto-agente): come Claude Code nell'app
    "effort_compiti": "medium",
    "pilota_attivo": True,         # modalità Maverick: il pilota rapido dello schermo (stile Skydive); tasto ✈ sul
                                   # tablet e nell'app desktop. Spenta: i comandi sullo schermo li fa l'esecutore
    "modello_pilota": "live",      # live | sonnet | haiku | gemini
    "gemini_live_modello": "gemini-4-live",   # gemini-3.8-flash non supporta Live; il 4 è il più preciso (provato)
    "effort_pilota": "low",        # low | medium | high
    "velocita_pilota": "normale",  # prudente | normale | razzo
    "sovrimpressione": True,       # finestra trasparente click-through esclusa dagli screenshot
    "presa_controllo_mouse": True, # se l'utente sposta il mouse, Jarvis si ferma subito
    "salva_schermo": False,        # False: rimuove gli screenshot base64 dalle sessioni dell'esecutore
    "modelli_scelti": "",          # data dell'ultima scelta di modelli applicata a un jarvis.json già esistente
    "chrome": True,                # Claude in Chrome (--chrome): navigare e usare siti nel Chrome dell'utente
    "microfono": "tablet",         # tablet | pc
    "microfono_pc": "",
    "casse": "tablet",             # tablet | pc
    "casse_pc": "",
    "volume": 90,
    "voce": VOCI[0],
    "velocita": 5,
    "tono": -2,
    "sensibilita": 0.5,            # soglia di openWakeWord: più bassa = si attiva più facilmente
    "verifica_parola": True,       # sotto "parola_sicura" Whisper controlla che sia stato detto davvero "Jarvis"
    "parola_sicura": 0.9,          # da qui in su la parola chiave basta da sola (detta bene: 0,93-0,97)
    # da qui in su basta anche un Whisper che non ha capito parole ("Grazie.", vuoto: le sue invenzioni sull'audio
    # corto). Registro del 2026-11-26: "Hey Jarvis" vero a 0,83 trascritto "Grazie." e scartato; le attivazioni a
    # vuoto mentre si parlava d'altro erano tutte tra 0,40 e 0,51
    "parola_quasi_sicura": 0.75,
    "seguito": 10,                 # secondi in cui ascolta ancora dopo aver finito di rispondere
    "filtro_impronta_voce": True,  # distingue il timbro della tua voce dalle voci altrui / TV nell'ascolto seguito
    "soglia_impronta_voce": 0.58,
    "filtro_in_chiamata": True,    # in chiamata (Teams/Zoom/Discord/Meet) in seguito risponde solo a «Hey Jarvis»
    "pausa": 1.8,                  # secondi di silenzio che chiudono una frase (più lunga: puoi pensare)
    # frase lasciata a metà ("…e", "…perché", "…,"): si aspetta ancora questo, così non parte a elaborare mentre
    # stai pensando (2026-12-07: "mentre parlo smette di ascoltare e perde dei pezzi")
    "pausa_sospesa": 1.2,
    "attesa_bozza": 6,             # frase a metà ("apri la cartella e"): secondi in più prima di farne una bozza
    "telefono_parla": False,       # True: l'opzione "Parla anche dal tablet a casa" dell'app per iPhone vale
    # Muse di Meta (muse.py; serve la chiave in jarvis-dati/muse.json): riserva, lavori leggeri, seconda opinione
    "muse": False,                 # sospeso il 2026-12-08: la chiave di Meta si paga a parte (vedi LEGGIMI)
    "muse_riserva": True,          # quota o limiti di Claude: Muse invece del modello locale (se c'è Internet)
    "muse_leggeri": True,          # fatti da ricordare, lezioni, aggiornamenti, riassunti: Muse Ember invece di Haiku
    "muse_vista": True,            # "cosa vedi?" senza modello locale che vede: la foto va a Muse (mai in privata)
    "muse_modello": "muse-spark-1.3",
    "muse_leggero": "muse-ember-1.0",
    "muse_contributor": False,     # prezzi bassi in cambio del permesso a Meta di allenarsi sui testi (mai immagini)
    "lezioni": True,               # Jarvis impara dai suoi errori e dalle tue domande (lezioni.py)
    # velocità a costo zero (nessun token in più, solo un po' di calcolo sul PC):
    "anticipa_trascrizione": True, # Whisper comincia a trascrivere al primo mezzo secondo di silenzio
    "pausa_rapida": 0.8,           # una domanda già completa ("…?") si chiude dopo questo silenzio invece di "pausa"
    "fine_turno": True,            # Smart Turn (fine_turno.py): capisce dalla voce che hai finito, a 0,3 s di silenzio
    "soglia_fine_turno": 0.8,      # al primo controllo (0,3 s) serve questa certezza; al secondo (1 s) basta 0,5
    "esito_diretto": True,         # esito breve dell'esecutore detto subito, senza un altro turno della voce
    "turbo": False,                # Maverick turbo: «apri, clicca, scrivi…» dritti al pilota, senza il modello voce
    "holodesk_attivo": False,      # Holo Desk (webcam PC + mani ONNX + pannelli + Maverick integrato)
    "facelock_attivo": False,      # Face Lock opzionale (YuNet+SFace + PIN PBKDF2): spento di default
    "webcam_nome": "",             # Nome webcam PC scelta per Holo Desk / Face Lock
    "ore_silenzio": {"attive": False, "da": "23:00", "a": "07:00"},   # silenciano gli avvisi spontanei
    "istantanei": True,            # «scorri giù», «ancora», «premi invio», «scheda successiva»: senza nessun modello
    # dal 2026-12-16: vedi LEGGIMI «Pilota più preciso e più veloce»
    "profilo_modelli": "personalizzato",   # personalizzato | gemini_claude | solo_claude | gemini | locale (profili.py)
    "verifica_esito": "auto",      # auto: prima di dire «fatto» Maverick ricontrolla lo schermo se ha un dubbio | mai
    "coordinate_live": "trova",    # trova: il pilota Live nomina il bersaglio (trova.py) | libere: clic dove vede
    "gemini_trova_modello": "",    # modello che trova il bersaglio sullo schermo ("" = gemini_modello)
    "pilota_streaming": True,      # pilota Gemini: ogni azione parte appena arriva, mentre il modello scrive ancora
    "tolleranza_puntatore": "normale",   # assistiva: la deriva di controller e visori non ferma il pilota
    "schermo_condiviso": "tutto",  # app: il pilota vede e tocca solo l'app che era davanti (solo_app.py)
    "input_pilota": "guida",       # sottofondo: clic e tasti come messaggi, il mouse resta tuo (sottofondo.py)
                                   # (~3 s in meno); vale solo con Maverick acceso
    "audio_live": True,            # il pilota Gemini Live parla con la sua voce (24 kHz) mentre lavora, senza risintesi
    "rinfresca_voce": 20,          # minuti senza turni dopo cui la voce riparte leggera (con riassunto); 0 = mai
    "preavvio": True,              # voce ed esecutore avviati prima della domanda (zero token)
    "conferme": "irreversibili",   # irreversibili | sempre | mai
    "stt": "auto",
    "stt_cpu": "parakeet",         # modello del processore (gioco, modello locale): Parakeet veloce e preciso,
                                   # medium (Whisper, ~3,5 s a frase), small (Whisper, veloce ma sbaglia)
    "accendi_schermo": False,
    "aec_pc": True,                # cancellazione dell'eco sul PC (eco.py): toglie la sua voce dal microfono
    "interrompibile": True,        # mentre parla continua ad ascoltare: se gli parli sopra si ferma
    "eco": True,                   # cancellazione dell'eco sul tablet (modalità "chiamata" di Android)
    "emergenza": "auto",           # auto (senza Internet o fuori dai limiti) | sempre | mai
    "quota_claude": True,          # legge la quota dell'abbonamento (sessione di 5 ore e settimana), quota.py
    "soglia_quota": 90,            # % di quota oltre cui Jarvis passa al cervello locale prima del limite (0 = mai)
    "modello_emergenza": "27b",    # 27b (32K di contesto) | 27b-mtp (più veloce, 16K)
    "modalita_gioco": True,        # quando giochi: scheda video libera, niente modello locale
    "consegna_app": True,          # ogni conversazione compare subito nell'app Claude (progetto pc-panel)
    "cartella_lavoro": "",         # dove lavora Claude Code (vuoto: la cartella pc-panel)
    "aggiornamenti": True,         # mentre l'esecutore lavora in silenzio, ogni tanto dice a che punto è
    "aggiornamenti_primo": 8,      # secondi dopo la prima risposta della voce ("Ci guardo") per il primo aggiornamento
    "aggiornamenti_ogni": 20,      # secondi tra un aggiornamento e l'altro (solo se l'esecutore ha fatto qualcosa)
    "privata": False,              # modalità privata: tutto resta sul PC (cervello, voce, memoria), mai Claude
    "conferma_alta": "tocco",      # azioni ad alto rischio: tocco (solo dal tablet) | voce
    "avvisi_temperatura": True,    # avvisa a voce se processore o scheda video scaldano troppo
    "soglia_cpu": 90,              # gradi
    "soglia_gpu": 85,
    "citta": "",                   # per il meteo del briefing del mattino (vuoto: niente meteo)
    "memoria": True,               # ricorda fatti stabili tra una conversazione e l'altra (memoria.py)
    "diario": True,                # una riga di diario per conversazione e un'identità che cresce (diario.py)
    "ragionamento_locale": False,  # il modello locale ragiona prima di rispondere (più lento, vedi LEGGIMI)
    "claude_exe": "",
    # Alexa collegata al pannello (server/casa.py, dal 2026-11-29)
    "chiedi_ad_alexa": True,       # meteo, notizie, traffico, calendario e musica: risponde Alexa(+) dall'Echo, 0 token
    "pausa_echo": True,            # mentre parli a Jarvis la musica degli Echo va in pausa, poi riparte
    # modalità Ultron (jarvis/ultron.py, dal 2026-12-04): accesa e spenta a voce, lo stato lo tiene il pannello
    "ultron_sguardo": True,        # guardi il tablet e parli: ascolta senza "Hey Jarvis"
    "ultron_fronte": 0.6,          # quanto dritto devi guardare il tablet (0,3 basta girarsi un po', 0,9 dritto)
    "ultron_vuota_min": 10,        # minuti di stanza vuota dopo cui spegne gli schermi (0 = mai)
    "ultron_schermi": True,
    "ultron_echo": True,           # gli allarmi (antifumo) anche come annuncio su tutti gli Echo
    "ultron_sentinella": True,     # tutti i telefoni fuori casa da 20 minuti e stanza vuota: accende la sentinella
    "ultron_telefoni": [],         # [{"nome": "Marco", "ip": "192.168.1.50", "mac": "aa:bb:cc:dd:ee:ff"}]
}
SCELTE = {
    "modello_voce": ["opus", "sonnet", "haiku", "gemini"], "modello_compiti": ["opus", "sonnet", "haiku"],
    "effort_voce": ["low", "medium", "high", "xhigh", "max"], "effort_compiti": ["low", "medium", "high", "xhigh", "max"],
    "modello_pilota": ["live", "sonnet", "haiku", "gemini"], "effort_pilota": ["low", "medium", "high"],
    "velocita_pilota": ["prudente", "normale", "razzo"],
    "microfono": ["tablet", "pc"], "casse": ["tablet", "pc"], "conferme": ["irreversibili", "sempre", "mai"],
    "stt": MODELLI_STT, "stt_cpu": MODELLI_STT_CPU, "voce": VOCI, "emergenza": ["auto", "sempre", "mai"],
    "modello_emergenza": ["27b", "27b-mtp"], "conferma_alta": ["tocco", "voce"],
    "profilo_modelli": profili.SCELTE, "coordinate_live": ["trova", "libere"],
    "tolleranza_puntatore": ["normale", "assistiva"], "schermo_condiviso": ["tutto", "app"],
    "input_pilota": ["guida", "sottofondo"], "verifica_esito": ["auto", "mai"],
}
# frasi brevi che Jarvis dice spesso: la loro voce si prepara all'avvio e si tiene (niente attesa della sintesi)
_CIELO = {0: "sereno", 10: "poco nuvoloso", 20: "nebbia o foschia", 40: "nebbia", 50: "pioviggine",
          60: "pioggia", 70: "neve", 80: "rovesci", 90: "temporali"}
FRASI_PRONTE = ("Procedo.", "D'accordo, lascio stare.", "Va bene, mi fermo.", "Non ho capito: sì o no?",
                "Ci guardo.", "Vediamo un po'.", "Fatto.", "Un attimo.")
# comandi detti a voce che non vanno mai a Claude (accendere la privacy non deve passare da Internet)
_PRIVATA_SI = re.compile(r"^(?:(?:attiva|accendi|passa|entra|vai|metti(?:ti)?|usa)\b.*\b)?"
                         r"(?:modalit[aà] (?:privata|locale)|solo (?:in )?locale|privacy (?:totale|massima))$")
_DETTATURA_SI = re.compile(r"^(?:(?:inizia|avvia|attiva|comincia)\w* (?:a |la )?)?(?:dettatura|detta|"
                           r"scrivi (?:quello )?che (?:ti )?dico|scrivi sotto dettatura)$")
_DETTATURA_NO = re.compile(r"^(?:fine|basta|stop|chiudi|termina|esci dalla) (?:la )?dettatura$|^smetti di scrivere$|^(?:stop|basta)$")
_A_CAPO = re.compile(r"^(?:a capo|nuova riga|invio)$")
_CANCELLA_PAROLA = re.compile(r"^cancella (?:l'ultima )?parola$")
_BRIEFING = re.compile(r"^(?:buongiorno|buon giorno|briefing|com'è la giornata|com'è la mia giornata|"
                       r"dammi il briefing|cosa c'è oggi)$")
_ANNULLA = re.compile(r"^(?:annulla (?:l'ultima modifica|le (?:ultime )?modifiche)|rimetti (?:tutto )?com'era|"
                      r"ripristina i file|torna come prima)$")
# modalità sentinella del tablet (server/sentinella.py, Sentinella.java): accesa e spenta senza passare da Claude
# Anche con parole intorno o sentita un po' male (dal vivo il 2026-12-26: «Alexa, disattiva Alexa. Hey Jarvis, disattiva
# modalità Sentinella» andava ad Alexa, «Oppure, hey Jarvis, disettiamo della sentinella» al pilota dello schermo).
_SENT_PRIMA = (r"^(?:(?:no|ok|okay|sì|allora|oppure|dai|senti|adesso|ora|e|per favore|per piacere|"
               r"ti ho detto(?: di)?|ho detto(?: di)?|(?:mi )?(?:puoi|potresti|devi)|voglio che)\b[\s,.!:]*)*")
_SENT_DOPO = (r"\w*(?: (?:subito|adesso|ora|pure|per favore|un attimo|mi|questa|quella|la|il|lo))*"
              r"(?: mod\w+| modo)?(?: (?:di|della|la))? sentinella"
              r"(?:[\s,.!]+(?:del tablet|per favore|per piacere|grazie|subito|adesso|ora|dai))*$")
_SENTINELLA_NO = re.compile(_SENT_PRIMA + r"(?:dis[aei]tt|spegn|spengi|ferma|togli|disinseri|disarm|chiud|stacca)" + _SENT_DOPO)
_SENTINELLA_SI = re.compile(_SENT_PRIMA + r"(?:attiv|accend|avvia|mett|inseri|arma|fai partire)" + _SENT_DOPO
                            + r"|^(?:la )?modalit[aà] sentinella$")


def comando_sentinella(testo):
    """True = accendi, False = spegni, None = non è un comando della sentinella. Quello che viene prima dell'ultimo
    «Jarvis» era detto ad altri (o lasciato a metà): conta solo il comando dopo."""
    t = " ".join(str(testo or "").lower().replace("’", "'").split()).strip(" .!,")
    t = re.sub(r"^.*\bjarvis\b[\s,.!:]*(?=\S)", "", t)
    if _SENTINELLA_NO.match(t):
        return False
    return True if _SENTINELLA_SI.match(t) else None


_SENTINELLA_STATO = re.compile(r"^(?:com'?è|come va|com'?è messa|qual è lo stato|stato|cosa ha (?:visto|sentito)|"
                               r"(?:ha|hai) visto qualcosa|novità|è attiva|è accesa)\b.*\bsentinella\b.*$"
                               r"|^(?:la )?sentinella (?:ha (?:visto|sentito)|è attiva|è accesa)\b.*$")
# gesti davanti al tablet (server/gesti.py): accesi e spenti senza passare da Claude
_GESTI_NO = re.compile(r"^(?:disattiva|spegni|ferma|togli|chiudi|stacca)\w*\b.*\bgesti(?: per favore| grazie)?$")
_GESTI_SI = re.compile(r"^(?:attiva|accendi|avvia|metti|fai partire)\w*\b.*\bgesti(?: per favore| grazie)?$")
# "Jarvis, rapporto": stato del PC detto subito, senza modelli (anche dal gesto 🤟, server/gesti.py)
_RAPPORTO = re.compile(r"^(?:dammi |fammi )?(?:un |il )?(?:rapporto(?: di stato| sui sistemi| sul pc)?|status(?: report)?"
                       r"|stato dei sistemi|diagnostica(?: rapida)?)(?: per favore| grazie)?$")
_PRIVATA_NO = re.compile(r"^(?:(?:esci|disattiva|spegni|togli|chiudi)\b.*\bmodalit[aà] (?:privata|locale)"
                         r"|torna (?:a|con) claude|modalit[aà] normale)$")
_MAV = r"mave?ri(?:ck|k|c)"   # «Maverick» come lo scrive il riconoscimento vocale
_ACCENDI, _SPEGNI = r"(?:attiva|accendi|metti|avvia)", r"(?:disattiva|spegni|togli|ferma|esci dalla)"
_MAVERICK_SI = re.compile(rf"^(?:{_ACCENDI} (?:la )?(?:modalit[aà] )?{_MAV}|modalit[aà] {_MAV}|{_MAV})$")
_MAVERICK_NO = re.compile(rf"^(?:{_SPEGNI} (?:la )?(?:modalit[aà] )?{_MAV}|{_MAV} spent[oa]|basta {_MAV})$")
_TURBO_SI = re.compile(rf"^(?:{_ACCENDI} (?:il |la )?(?:modalit[aà] )?(?:{_MAV} )?turbo|(?:modalit[aà] )?(?:{_MAV} )?turbo"
                       rf"|turbo {_MAV})$")
_TURBO_NO = re.compile(rf"^(?:{_SPEGNI} (?:il |la )?(?:modalit[aà] )?(?:{_MAV} )?turbo|turbo spento|basta turbo)$")
_VELOCITA_RAZZO = re.compile(r"^(?:pilota (?:pi[uù] )?veloce|modalit[aà] razzo|vai (?:pi[uù] )?veloce)$", re.I)
_VELOCITA_PRUDENTE = re.compile(r"^(?:pilota prudente|vai (?:pi[uù] )?piano|rallenta(?: il pilota)?)$", re.I)
_VELOCITA_NORMALE = re.compile(r"^(?:velocit[aà] normale|pilota normale)$", re.I)
_SESSIONE_GIOCO = re.compile(
    r"^(?:com['’]?[eè]\s+andat[ao]\s+(?:la\s+sessione(?:\s+di\s+gioco)?|il\s+gioco)"
    r"|(?:dimmi|mostra|dammi)\s+(?:il\s+)?(?:riepilogo\s+(?:della\s+)?sessione(?:\s+di\s+gioco)?|l['’]?ultima\s+sessione\s+di\s+gioco)"
    r"|ultima\s+sessione\s+di\s+gioco)$",
    re.I,
)


def _riduci_foto(jpeg, lato=1568):
    """Lato lungo al massimo 1568 px (quanto Claude guarda senza ridurre da sé), JPEG di nuovo."""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(jpeg))
    im.load()
    if max(im.size) <= lato and im.format == "JPEG":
        return jpeg
    im = im.convert("RGB")
    im.thumbnail((lato, lato))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue()


def log(*parti):
    # chiavi, token e password non finiscono mai in chiaro nel registro (che contiene ogni frase detta)
    riga = time.strftime("%Y-%m-%d %H:%M:%S ") + oscura(" ".join(str(p) for p in parti))
    try:
        with open(REGISTRO, "a", encoding="utf-8") as f:
            f.write(riga + "\n")
    except OSError:
        pass
    if sys.stdout:
        try:
            print(riga, flush=True)
        except (OSError, ValueError):
            pass


# parole dopo cui una frase non è finita, anche se Whisper ci mette il punto di domanda
_SOSPESE = {"e", "o", "ma", "che", "di", "a", "da", "in", "con", "su", "per", "tra", "fra", "il", "lo", "la", "i",
            "gli", "le", "un", "uno", "una", "del", "della", "dei", "al", "alla", "nel", "nella", "se", "quando",
            "perché", "poi", "anche", "come", "cioè", "tipo", "ehm", "allora", "quindi", "oppure", "mio", "mia"}


_IMPARATO = re.compile(r"^(?:cosa|che cosa|che) (?:hai imparato|stai imparando|impari)\b.*"
                       r"|^(?:dimmi|elenca|leggi) (?:le )?(?:cose che hai imparato|lezioni)\b.*")


# preposizioni articolate e attacchi di richiesta: dopo questi la frase non è finita (dal 2026-12-16, idea da airglide,
# https://github.com/castor639/airglide, MIT, `VoiceEndpoint.swift`, TaskCompleteness: openEndings e leadIns)
_SOSPESE |= {"sul", "sullo", "sulla", "sui", "sugli", "sulle", "dal", "dallo", "dalla", "dai", "dagli", "dalle",
             "nello", "nei", "negli", "nelle", "allo", "ai", "agli", "alle", "dello", "degli", "delle", "col", "coi",
             "verso", "senza", "tuo", "tua", "suo", "sua", "nostro", "nostra", "quel", "ogni", "mi", "ti", "ci", "vi",
             "puoi", "potresti", "può", "voglio", "vorrei", "devo", "devi", "fammi", "mettimi", "vorresti"}
_ATTACCHI = [tuple(a.split()) for a in ("e poi", "e dopo", "mi serve", "ho bisogno di", "ti chiedo di", "sai se",
                                        "per favore", "puoi per favore")]
# parole che da sole non sono una richiesta: si buttano e si resta in ascolto
_RIEMPITIVI = {"ehm", "eh", "uhm", "mmm", "mh", "ah", "oh", "ehi", "hey", "jarvis", "allora", "dunque", "cioè",
               "tipo", "boh", "beh"}


_MI_SENTI = re.compile(r"^(?:mi senti|mi ascolti|ci sei|sei li|sei lì|sei ancora li|sei ancora lì|mi hai sentito|"
                       r"funzioni|sei sveglio)(?: jarvis)?$")


def frase_sospesa(testo):
    """True se la trascrizione finisce a metà ("Devo vedere se l'iPad e", "perché...", "allora,", "puoi"): chi parla
    sta pensando e continuerà, quindi la frase non si chiude con la pausa normale."""
    t = (testo or "").strip()
    if not t:
        return False
    if t.endswith((",", "...", "…", "-", ":")):
        return True
    parole = re.findall(r"[\wàèéìòù']+", t.lower())
    if not parole:
        return False
    return parole[-1] in _SOSPESE or any(tuple(parole[-len(a):]) == a for a in _ATTACCHI)


def solo_riempitivi(testo):
    """True se nella frase ci sono solo intercalari o il nome ("Ehm…", "Jarvis?", "Allora"): non è una richiesta."""
    parole = re.findall(r"[\wàèéìòù']+", (testo or "").lower())
    return bool(parole) and all(p in _RIEMPITIVI for p in parole)


def domanda_completa(testo):
    """True se la trascrizione è una domanda finita ("Che ore sono?"): allora basta una pausa breve per chiuderla.
    Un'esitazione dopo una domanda completa è rara; dopo "e", "di", "che" la frase continua quasi sempre."""
    t = (testo or "").strip()
    if not t.endswith("?"):
        return False
    parole = re.findall(r"[\wàèéìòù']+", t.lower())
    return len(parole) >= 2 and parole[-1] not in _SOSPESE


# ritocchi da applicare una volta anche a un jarvis.json già salvato (che ha i valori di prima), in ordine
RITOCCHI = [("2026-11-29", {"modello_voce": "haiku", "effort_compiti": "medium"}),
            ("2026-11-29b", {"aggiornamenti_ogni": 20}),
            ("2026-12-07", {"pausa": 1.8}),
            ("2026-12-11", {"stt_cpu": "parakeet"})]


def aggiorna_modelli(imp):
    """Applica i ritocchi non ancora applicati. Dopo, quello che cambi dal pannello resta. True se ha cambiato
    qualcosa."""
    date = [d for d, _v in RITOCCHI]
    fatto = imp.get("modelli_scelti") or ""
    da_fare = RITOCCHI[date.index(fatto) + 1:] if fatto in date else RITOCCHI
    for data, valori in da_fare:
        imp.update(valori, modelli_scelti=data)
    return bool(da_fare)


ANCORA = "Ancora un attimo: "
RIPETI_AGGIORNAMENTO_S = 60


def frase_dall_azione(azione, detti=()):
    """L'aggiornamento composto sul PC dall'ultima azione dell'esecutore (trame.descrivi_azione): subito, senza
    modelli. Le descrizioni dei comandi le scrive Claude, spesso in inglese: non si leggono."""
    a = azione or ""
    nome = a.split(" ", 1)[1].strip() if " " in a else ""
    if a.startswith("Eseguo"):
        frase = "Sto lanciando un comando sul PC."
    elif a.startswith("Leggo una pagina"):
        frase = "Sto leggendo una pagina web."
    elif a.startswith("Cerco in rete"):
        frase = "Sto cercando in rete."
    elif a.startswith("Leggo"):
        frase = f"Sto leggendo {nome}." if 0 < len(nome) <= 30 else "Sto leggendo un file."
    elif a.startswith("Scrivo"):
        frase = f"Sto scrivendo {nome}." if 0 < len(nome) <= 30 else "Sto scrivendo un file."
    elif a.startswith("Modifico"):
        frase = f"Sto modificando {nome}." if 0 < len(nome) <= 30 else "Sto modificando un file."
    elif a.startswith("Cerco"):
        frase = "Sto cercando tra i file."
    elif a.startswith("Uso schermo"):
        frase = "Sto guardando lo schermo." if "screenshot" in a or "controlli" in a else "Sto usando mouse e tastiera."
    elif "chrome" in a.lower():
        frase = "Sto lavorando nel browser."
    elif a.startswith("Uso visore"):
        frase = "Sto preparando il visore."
    elif a:
        frase = "Ci sto lavorando."
    else:
        frase = "Ci sto ancora ragionando."
    if frase in detti:
        frase = {"Ci sto ancora ragionando.": "Sto ancora pensando a come farlo.",
                 "Ci sto lavorando.": "Sono ancora al lavoro."}.get(frase, ANCORA + frase[0].lower() + frase[1:])
    return frase


class Aggiornamento(str):
    """Una frase "a che punto sono": se quando tocca a lei il lavoro è già finito, non si dice più."""


def carica_impostazioni():
    imp = dict(PREDEFINITE)
    try:
        salvate = json.loads(CONFIG.read_text(encoding="utf-8"))
        # impostazioni di prima della divisione voce/compiti
        if "modello_claude" in salvate:
            salvate.setdefault("modello_compiti", salvate["modello_claude"])
        if "effort" in salvate:
            salvate.setdefault("effort_compiti", salvate["effort"])
        imp.update({k: v for k, v in salvate.items() if k in PREDEFINITE})  # chiavi vecchie ignorate
    except (OSError, ValueError):
        pass
    return imp


# Senza tablet (dal 2026-12-16): chi usa solo il PC (Maverick e la voce, niente tablet) non deve sapere che microfono
# e casse partono «dal tablet». Finché non si è mai abbinato un tablet e non li si è scelti a mano, Jarvis ascolta e
# parla con quelli del PC. Questa scelta automatica non si salva in jarvis.json: al primo tablet abbinato (anche dopo
# l'installazione, con Jarvis già acceso) si torna al tablet come sempre.
AUDIO_AUTOMATICO = set()


def audio_senza_tablet(imp):
    """Mette microfono e casse sul PC se non c'è mai stato un tablet e non sono scelti in jarvis.json."""
    AUDIO_AUTOMATICO.clear()
    if tablet_abbinato():
        return
    try:
        salvate = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        salvate = {}
    for k in ("microfono", "casse"):
        if k not in salvate:
            imp[k] = "pc"
            AUDIO_AUTOMATICO.add(k)


def tablet_abbinato():
    try:
        return bool(json.loads(CONFIG_PANNELLO.read_text(encoding="utf-8")).get("abbinato"))
    except (OSError, ValueError, AttributeError):
        return True             # config del pannello illeggibile: si resta come prima


def salva_impostazioni(imp):
    tmp = CONFIG.with_suffix(".tmp")
    da_salvare = {k: v for k, v in imp.items() if k not in AUDIO_AUTOMATICO}
    tmp.write_text(json.dumps(da_salvare, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, CONFIG)


# «Failed to authenticate: this login reached its time limit…», «Please run /login», «Not logged in»
ACCESSO_CLAUDE = re.compile(r"authenticat|auth login|/login|log(ged)? ?in\b|oauth", re.I)


class Jarvis:
    ultron_attiva = False          # modalità Ultron (vedi __init__); qui anche per chi crea Jarvis a pezzi (i test)
    TABLET_MANCA_S = 20            # senza tablet da così: la voce passa alle casse del PC

    def __init__(self):
        DATI.mkdir(exist_ok=True)
        self.imp = carica_impostazioni()
        audio_senza_tablet(self.imp)
        if aggiorna_modelli(self.imp) or not CONFIG.exists():
            salva_impostazioni(self.imp)
        if AUDIO_AUTOMATICO:
            log("nessun tablet abbinato: microfono e casse del PC")
            threading.Thread(target=self._aspetta_tablet, daemon=True, name="aspetta-tablet").start()
        self.chiave_interna = secrets.token_urlsafe(18)
        # la conosce solo la sovrimpressione: la chiave interna ce l'hanno anche l'esecutore e i server MCP, che
        # altrimenti potrebbero darsi da soli il Sì della scheda Conferma / Annulla
        self.chiave_hud = secrets.token_urlsafe(18)
        self.stato = "riposo" if self.imp["attivo"] else "spento"
        self.eventi = []           # (id, dict) per il flusso SSE del pannello
        self.cond = threading.Condition()
        self.n_evento = 0
        self.blocchi = queue.Queue(maxsize=200)
        self.tablet = audio.Tablet(lambda b: self._blocco("tablet", b))
        self.mic_pc = audio.MicPC(lambda b: self._blocco("pc", b))
        self.casse_pc = audio.CassePC()
        self.uscita = audio.Uscita(self.casse_pc, self.tablet)
        self.blocco_audio_pc = threading.Lock()
        self.tablet_c_e = True         # finché la guardia non vede che manca (all'avvio gli si dà il tempo di arrivare)
        self._tablet_visto = time.monotonic()
        self._mic_prove, self._mic_riprova = 0, 0.0
        # lo speaker del Quest: Jarvis XR si collega come un altro "tablet" (stesse trame), senza microfono
        self.visore_audio = audio.Tablet(lambda *a: None)
        # il microfono del Quest (app nativa, "Hey Jarvis" senza toccare la sfera): conta solo col visore addosso
        self.mic_visore = audio.Tablet(lambda b: self._blocco("visore", b))
        self.stt = Trascrittore(self.imp, log)
        self.fine_turno = fine_turno.FineTurno(log)
        self.schede = schede.Schede()
        self.tts = Sintesi(self.imp, log)
        self.in_gioco = False
        self.memoria = Memoria(DATI / "fatti.json", estrai=self._estrai, log=log,
                               attiva=lambda: bool(self.imp.get("memoria", True)))
        memoria.ATTUALE = self.memoria      # i prompt di voce, esecutore e cervello locale la includono
        # lezioni dai suoi errori e dalle domande (lezioni.py): anche loro in fondo ai prompt
        # la tua voce, misurata dopo «Hey Jarvis»: nell'ascolto di seguito le voci molto più basse si scartano
        self.voce_utente = chi_parla.VoceUtente(DATI / "voce-utente.json", self.imp.get("margine_voce_db", 12))
        self.impronta_voce = chi_parla.ImprontaVoce(DATI / "impronta-voce.json")
        self.ultimo_parlante = ""
        self.lezioni = lezioni.Lezioni(DATI / "lezioni.json", estrai=self._estrai, log=log,
                                       attiva=lambda: bool(self.imp.get("lezioni", True)))
        memoria.ALTRI_BLOCCHI[:] = [lambda: consapevolezza.identita(self.imp), self.lezioni.blocco_prompt]
        # diario delle conversazioni e identità che Jarvis riscrive ogni qualche giorno (diario.py): solo nei prompt
        # di chi parla, non dell'esecutore
        self.diario = diario.Diario(DATI / "diario.json", estrai=self._estrai, fatti=self.memoria.richiamabili,
                                    lezioni=lambda: [l["testo"] for l in self.lezioni.buone()], log=log,
                                    attiva=lambda: bool(self.imp.get("diario", True)))
        memoria.SOLO_VOCE[:] = [consapevolezza.elenco, self.diario.blocco_prompt]
        self.importazione = {}              # import della memoria da un'altra AI (importa_memoria)
        self.permessi = Permessi(DATI / "permessi.json", log)
        self.promemoria = Promemoria(DATI / "promemoria.json", di=lambda t: self.di_quando_ci_sei(t), log=log,
                                     evento=lambda **d: self.evento(**d))
        self.voce_pronta = {}      # (testo, voce, velocita, tono, online) -> pcm, per le frasi brevi
        self.caldo = {"cpu": 0, "gpu": 0, "avvisato": 0.0}
        self.dettatura = False     # "detta": quello che dici si scrive nella finestra in primo piano, senza IA
        self.blocco_domande = threading.Lock()   # una conferma o domanda per volta
        self.meteo = {"t": 0, "testo": ""}
        self.musica_echo = casa_voce.PausaMusica(lambda: token_pannello()[0], log,
                                                 abilitata=lambda: bool(self.imp.get("pausa_echo", True)))
        self.visori = 0            # visori (Quest, web/xr.js) collegati al flusso di eventi
        self.visore_immersivo = False   # l'utente è dentro Jarvis XR (sessione immersiva): microfono del tablet spento
        self.foto_attese = {}      # id -> {"pronta": Event, "jpeg": bytes}: foto chieste a visore o tablet
        self.bacchetta = bacchetta.Bacchetta()   # quello che cerchi con la bacchetta magica nel visore
        self.emergenza = Emergenza(self, log)
        self.claude_valido = True          # False dopo un errore di accesso, finché un turno non va a buon fine
        # quota dell'abbonamento Claude: niente letture in modalità privata o con la lettura spenta
        self.quota = QuotaClaude(DATI / "quota-claude.json", log,
                                 permesso=lambda: bool(self.imp.get("quota_claude")) and self.online_permesso(),
                                 cambiata=self._quota_cambiata)
        self.tts_locale = SintesiLocale(log)
        self.tts_riserva = SintesiMaschile(log)
        self.claude = None
        self.blocco_cervello = threading.Lock()
        self.overlay = GestoreSovrimpressione(PORTA, self.chiave_interna, log=log, chiave_hud=self.chiave_hud)
        self.cambia_cervello(locale=False)
        self.frasi = Frasi()
        self.da_dire = queue.Queue()
        self.richieste = queue.Queue()
        self.conferma = None       # {"id", "descrizione", "esito": Event, "ok"}
        self.livello = 0.0
        self.parola = None
        self.risposta = ""
        self.ultima_azione = ""
        self.domanda = False       # l'ultima frase detta era una domanda
        self.richiesta = ""        # ultima richiesta dell'utente (per gli aggiornamenti)
        self.azioni = []           # (ora, descrizione) delle azioni del turno in corso
        self.fine_parlato = 0.0    # quando Jarvis ha smesso di parlare l'ultima volta
        self.detti = []            # aggiornamenti già detti in questo turno
        self.gen_voce = 0          # cresce a ogni interruzione: le frasi già pronte di prima si buttano
        self.scarta = False        # turno interrotto: il resto della risposta di Claude non si dice
        self.pronte = queue.Queue(maxsize=2)
        self.ultima_attivita = time.time()  # ultima richiesta o parola chiave
        self.conversazione = False          # dopo "Hey Jarvis": ascolta sempre finché la conversazione è viva
        self.in_gioco = False               # modalità gioco (ciclo_gpu)
        self.worker_da_riaccendere = False  # worker spento per un gioco mentre lavorava: si riaccende dopo
        self.blocco_worker = threading.Lock()  # gioco che va e viene in fretta: spegnimenti e riaccensioni in fila
        self.inizio_turno = 0.0             # quando è partita l'ultima richiesta a Claude
        self.solo_remoto = False            # richiesta da telefono/orologio: a casa non si parla
        self.di_casa = set()                # indirizzi di tablet e visore (hanno aperto l'altoparlante o il microfono)
        self.utente_parla = False           # il microfono sta raccogliendo una frase (per unire le esitazioni)
        # modalità Ultron (jarvis/ultron.py): tutti i sensi accesi, stato in memoria, regole locali
        self.ultron_attiva = False
        self.stanza = ultron.Stanza(fronte=self.imp["ultron_fronte"])
        self.orecchio = ultron.Orecchio(ultron.Udito(), self._ultron_suoni, log)
        self.telefoni = ultron.Telefoni(self.imp["ultron_telefoni"])
        self.trattenuti = []                # frasi tenute da parte mentre la stanza è vuota (promemoria, annunci)
        self.schermi_spenti = False
        self.sentinella_ultron = False      # la sentinella l'ha accesa Ultron (tutti fuori): la spegne lui al ritorno

    # ------------------------------------------------------------ eventi per il pannello
    def evento(self, **d):
        with self.cond:
            self.n_evento += 1
            self.eventi = (self.eventi + [(self.n_evento, dict(d, t=time.time()))])[-200:]
            self.cond.notify_all()

    def imposta_stato(self, stato):
        if stato != self.stato:
            self.stato = stato
            self.evento(stato=stato)
            self._aggiorna_microfono()
            if stato == "ascolto":
                scalda = getattr(getattr(self, "claude", None), "scalda_pilota", None)
                if scalda is not None:
                    scalda()          # in sottofondo: connessione di Maverick già aperta quando finisci la frase
            musica = getattr(self, "musica_echo", None)
            if musica is not None:
                musica.attivo(stato not in ("riposo", "spento"))
            if hasattr(self, "overlay") and self.imp.get("sovrimpressione", True):
                mappa_att = {"penso": "pensa", "lavoro": "pensa", "ascolto": "ascolto",
                             "seguito": "seguito", "parlo": "parlo", "conferma": "conferma"}
                # il widget di Jarvis (sfera in alto al centro) segue sempre lo stato: ascolto, penso, parlo...
                self.overlay.imposta_presenza(mappa_att.get(stato, ""))
                if getattr(getattr(self, "claude", None), "lavora_in_sottofondo", lambda: False)():
                    self.overlay.imposta_attivo(True, self.ultima_azione, stato_jarvis=stato,
                                                attivita=mappa_att.get(stato, ""))

    def istantanea(self):
        return {"stato": self.stato, "impostazioni": self.impostazioni_pubbliche(),
                "tablet": self._stato_audio(),
                "conferma": self.conferma and self.conferma.get("pubblico"),
                "claude": bool(trova_claude(self.imp.get("claude_exe", ""))),
                "claude_accesso": self.claude_valido,
                "azione": self.ultima_azione, "sottofondo": self.claude.lavora_in_sottofondo(),
                "emergenza": {"attiva": self.emergenza.attiva, "motivo": self.emergenza.motivo},
                "quota": self.quota.stato(),
                "privata": bool(self.imp.get("privata")), "promemoria": self.promemoria.elenco(),
                "visore": self.visori > 0,
                "gioco": self.in_gioco,
                "pilota": {
                    "attivo": bool(self.imp.get("pilota_attivo", True)),
                    "velocita": self.imp.get("velocita_pilota", "normale"),
                    "occupato": bool(getattr(getattr(self.claude, "pilota", None), "occupato", False)),
                },
                "allarme": getattr(self, "allarme", None) or {"attiva": False, "armata": False},
                "ultron": {"attiva": bool(getattr(self, "ultron_attiva", False))},
                "schede": self._schede().recenti(),
                "eco": self.uscita.aec.stato() if self.uscita.aec is not None else None}

    def impostazioni_pubbliche(self):
        imp = dict(self.imp)
        return imp

    # ------------------------------------------------------------ impostazioni
    def cambia(self, nuove):
        if nuove.get("claude_exe") and not claude_valido(nuove["claude_exe"]):
            raise ValueError("percorso di Claude Code non valido")
        if nuove.get("cartella_lavoro") and not cartella_lavoro_valida(nuove["cartella_lavoro"]):
            raise ValueError("cartella di lavoro non valida")
        nuove = profili.espandi(nuove, self.imp)   # un profilo scelto imposta tutti i suoi modelli
        copia = dict(self.imp)
        for k, v in nuove.items():
            if k not in PREDEFINITE:
                continue
            if k in SCELTE and v not in SCELTE[k]:
                raise ValueError(f"valore non valido per {k}: {v}")
            tipo = type(PREDEFINITE[k])
            copia[k] = tipo(v) if tipo is not bool else bool(v)
        copia["volume"] = max(0, min(150, int(copia["volume"])))
        copia["sensibilita"] = max(0.1, min(0.95, float(copia["sensibilita"])))
        copia["parola_sicura"] = max(0.5, min(1.01, float(copia["parola_sicura"])))
        copia["seguito"] = max(0, min(30, int(copia["seguito"])))
        copia["pausa"] = max(0.6, min(4.0, float(copia["pausa"])))
        copia["pausa_rapida"] = max(0.5, min(copia["pausa"], float(copia["pausa_rapida"])))
        copia["soglia_fine_turno"] = max(0.5, min(0.99, float(copia["soglia_fine_turno"])))
        copia["rinfresca_voce"] = max(0, min(240, int(copia["rinfresca_voce"])))
        copia["ultron_fronte"] = max(0.3, min(0.95, float(copia["ultron_fronte"])))
        copia["ultron_vuota_min"] = max(0, min(240, int(copia["ultron_vuota_min"])))
        soglia = int(copia["soglia_quota"])
        copia["soglia_quota"] = 0 if soglia <= 0 else max(50, min(100, soglia))
        if not all(isinstance(e, dict) and e.get("ip") for e in copia["ultron_telefoni"]):
            raise ValueError("ultron_telefoni: un elenco di {nome, ip, mac}")
        self.imp = copia
        AUDIO_AUTOMATICO.difference_update(nuove)      # scelti a mano: da ora si salvano
        salva_impostazioni(self.imp)
        self._applica()
        self.evento(impostazioni=self.impostazioni_pubbliche())
        if "stt" in nuove:
            threading.Thread(target=self._prepara_stt, daemon=True).start()
        if "privata" in nuove:
            log("modalità privata:", self.imp["privata"])
            threading.Thread(target=self.emergenza.valuta, daemon=True).start()
        if "soglia_quota" in nuove or "quota_claude" in nuove:
            self.evento(quota=self.quota.stato())
            threading.Thread(target=self.emergenza.valuta, daemon=True).start()

    def online_permesso(self):
        """False in modalità privata: niente Claude, Haiku, edge-tts. Ogni uscita verso Internet passa da qui."""
        return not self.imp.get("privata")

    def _applica(self):
        self.uscita.dove = self.imp["casse"]
        self.uscita.volume = self.imp["volume"] / 100
        self.tablet.comando(accendi_schermo=self.imp["accendi_schermo"], eco=self.imp["eco"])
        if not self.imp["attivo"]:
            self.imposta_stato("spento")
        elif self.stato == "spento":
            self.imposta_stato("riposo")
        if hasattr(self, "overlay"):
            self.overlay.imposta_pausa(not self.imp["attivo"])
        self._dispositivi_pc()
        self._aec()
        self._aggiorna_microfono()
        self._sincronizza_overlay()
        if hasattr(self, "stanza"):
            self.stanza.soglia_fronte = self.imp["ultron_fronte"]
            self.telefoni.imposta(self.imp["ultron_telefoni"])

    def azione_menu(self, azione, testo="", destinazione="esecutore"):
        """Una voce del menu della sfera: ferma, pausa, riprendi, apri (l'app Symbiodeck), chiudi (Jarvis esce e il
        pannello non lo riavvia finché non si apre Symbiodeck), scrivi (il campo: sceglie esecutore/maverick/auto)."""
        log("menu della sfera:", azione)
        if azione == "scrivi":
            if not testo:
                return False
            log(f"scritto ({destinazione}):", testo[:200])
            self.evento(utente=testo)
            if self.claude is not None and hasattr(self.claude, "affida_scritto"):
                try:
                    self.claude.affida_scritto(testo, destinazione=destinazione)
                except TypeError:
                    self.claude.affida_scritto(testo)
            else:
                self.scrivi(testo)              # senza esecutore (profilo solo voce): come il campo del tablet
            return True
        if azione == "ferma":
            self.claude.ferma_lavoro()
        elif azione in ("pausa", "riprendi"):
            self.cambia({"attivo": azione == "riprendi"})
        elif azione == "apri":
            subprocess.Popen([sys.executable, str(SERVER / "app_desktop.py")], cwd=str(SERVER),
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        elif azione == "impostazioni":
            subprocess.Popen([sys.executable, str(SERVER / "app_desktop.py"), "--scheda", "pannello"],
                             cwd=str(SERVER), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        elif azione == "chiudi":
            try:
                (DATI / "chiuso-dall-utente").write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
            except OSError as e:
                log("chiusura: file non scritto, il pannello riavvierà Jarvis:", e)
            try:
                self.claude.ferma()
            except Exception:
                pass
            if hasattr(self, "overlay"):
                self.overlay.ferma()
            threading.Timer(0.5, lambda: os._exit(0)).start()
        else:
            return False
        return True

    def _aspetta_tablet(self, ogni=10):
        """Con l'audio sul PC solo perché non c'era un tablet: al primo tablet abbinato si passa al tablet."""
        while AUDIO_AUTOMATICO:
            time.sleep(ogni)
            if AUDIO_AUTOMATICO and tablet_abbinato():
                for k in list(AUDIO_AUTOMATICO):
                    self.imp[k] = PREDEFINITE[k]
                AUDIO_AUTOMATICO.clear()
                log("tablet abbinato: microfono e casse tornano al tablet")
                self._applica()
                self.evento(impostazioni=self.impostazioni_pubbliche())

    def _aec(self):
        voluta = bool(self.imp.get("aec_pc"))
        if voluta and self.uscita.aec is None:
            try:
                from .eco import CancellaEco
                self.uscita.aec = CancellaEco(log, file_ritardo=DATI / "eco-ritardo.json")
                log("cancellazione dell'eco sul PC: attiva")
            except Exception as e:
                log("cancellazione dell'eco sul PC non disponibile:", repr(e))
        elif not voluta and self.uscita.aec is not None:
            self.uscita.aec = None
            log("cancellazione dell'eco sul PC: spenta")

    def _dispositivi_pc(self):
        """Apre o chiude microfono e casse del PC in un thread a parte: certi dispositivi virtuali (es. il
        microfono di Virtual Desktop) restano appesi per sempre all'apertura e bloccherebbero Jarvis."""
        with self.blocco_audio_pc:
            self._apri_audio_pc()

    def _apri_audio_pc(self):
        def lavoro(cosa, apri, oggetto, nome):
            try:
                oggetto.avvia(nome) if apri else oggetto.ferma()
            except Exception as e:
                log(cosa, "del PC non disponibile:", repr(e))
                self.evento(errore=f"{cosa.capitalize()} del PC non disponibile")
        for cosa, apri, oggetto, nome in (
                ("microfono", self.imp["microfono"] == "pc" and self.imp["attivo"], self.mic_pc, self.imp["microfono_pc"]),
                ("casse", self.imp["casse"] == "pc" or not self.tablet_c_e, self.casse_pc, self.imp["casse_pc"])):
            t = threading.Thread(target=lavoro, args=(cosa, apri, oggetto, nome), daemon=True)
            t.start()
            t.join(4)
            if t.is_alive():
                log(cosa, "del PC: il dispositivo non risponde")
                self.evento(errore=f"{cosa.capitalize()} del PC: il dispositivo non risponde, scegline un altro")

    def _stato_audio(self):
        """Chi sente e chi parla adesso: per le pagine (tablet, Symbiodeck)."""
        return {"altoparlante": self.tablet.collegato(), "microfono": self.tablet.microfono_attivo(),
                "pc": self.mic_pc.vivo()}

    def _guardia_audio(self, ogni=3.0):
        """Il tablet va e viene, il microfono del PC può ammutolire (sospensione, webcam staccata): ci si accorge e si
        rimedia da soli (2026-12-25: tablet spento, e Jarvis non sentiva e non parlava senza dire perché)."""
        while True:
            time.sleep(ogni)
            try:
                self._giro_audio(time.monotonic())
            except Exception as e:
                log("guardia dell'audio:", repr(e))

    def _giro_audio(self, ora):
        c_e = self.tablet.collegato()
        if c_e:
            self._tablet_visto = ora
        elif self.tablet_c_e and ora - self._tablet_visto < self.TABLET_MANCA_S:
            c_e = True                  # un attimo di Wi-Fi, o l'avvio: non è «sparito»
        if c_e != self.tablet_c_e:
            self.tablet_c_e = c_e
            if self.imp["casse"] == "tablet":
                log("tablet collegato: la voce torna sul tablet" if c_e else
                    "il tablet non c'è: finché manca la voce esce dalle casse del PC")
                self._dispositivi_pc()
            self.evento(tablet=self._stato_audio())
        if self.imp["microfono"] != "pc" or not self.imp["attivo"]:
            self._mic_prove = 0
            return
        if self.mic_pc.vivo():
            if self._mic_prove:
                log("microfono del PC: di nuovo a posto")
                self._mic_prove = 0
                self.evento(tablet=self._stato_audio())
            return
        if ora < self._mic_riprova:
            return
        self._mic_prove += 1
        self._mic_riprova = ora + min(60, 5 * 2 ** min(self._mic_prove - 1, 4))
        log(f"microfono del PC muto: lo riapro (tentativo {self._mic_prove})")
        self.evento(tablet=self._stato_audio())
        if self._mic_prove >= 2:       # forse è stato staccato e riattaccato: l'elenco dei dispositivi va riletto
            with self.blocco_audio_pc:
                self.mic_pc.ferma()
                self.casse_pc.ferma()
                audio.rinfresca_dispositivi()
        self._dispositivi_pc()

    def _aggiorna_microfono(self):
        # con il visore addosso si parla dal Quest: il microfono del tablet si spegne, se no sente la stessa voce
        self.tablet.vuoi_microfono(self.imp["attivo"] and self.imp["microfono"] == "tablet"
                                   and not self.visore_immersivo)

    def imposta_visore(self, immersivo):
        """Jarvis XR dice se l'utente ha il visore addosso, dentro la sessione (ogni 4 s finché è così: è anche il
        battito che la guardia_visore aspetta), o se l'ha tolto / la sessione è finita / il visore si è scollegato."""
        immersivo = bool(immersivo)
        if immersivo:
            self.visore_battito = time.time()
            if not getattr(self, "_guardia_visore_avviata", False):
                self._guardia_visore_avviata = True
                threading.Thread(target=self._guardia_visore, daemon=True, name="guardia-visore").start()
        if immersivo == self.visore_immersivo:
            return
        self.visore_immersivo = immersivo
        log("visore in uso: microfono del tablet spento, voce dal Quest" if immersivo
            else "visore tolto: microfono e voce di nuovo sul tablet")
        self.uscita.visore = self.visore_audio if immersivo else None
        self._aggiorna_microfono()
        # la sentinella del tablet sa che il microfono è spento per via del visore (non lo riapre per sé)
        self.tablet.comando(visore=immersivo)
        self.evento(visore_immersivo=immersivo)

    def _guardia_visore(self):
        """Visore tolto dalla testa: il Quest nasconde la sessione e la pagina si ferma, i battiti smettono. Dopo 12 s
        senza battito voce e microfono tornano sul tablet (anche se la pagina non ha fatto in tempo a dirlo)."""
        while True:
            time.sleep(2)
            if self.visore_immersivo and time.time() - getattr(self, "visore_battito", 0) > 12:
                log("visore: nessun segnale da 12 s (tolto o in pausa)")
                self.imposta_visore(False)

    # ------------------------------------------------------------ sentinella del tablet
    def comanda_sentinella(self, attiva):
        """"Jarvis, attiva la sentinella": il pannello passa il comando al tablet (nel suo flusso)."""
        r = api_pannello("/api/sentinella/comando", {"attiva": attiva, "da": "jarvis"})
        if r is None:
            self.di("Il pannello sul PC non risponde: la sentinella non riesco a comandarla.")
        elif not r.get("tablet_collegato"):
            self.di("Il tablet non è collegato al PC: la sentinella si accende dal tablet.")
        elif not attiva:
            self.di("Sentinella spenta.")
        else:
            armamento = int(((stato_sentinella() or {}).get("imp") or {}).get("armamento", 20))
            frase = (f"Sentinella attivata: fra {armamento} secondi comincio a sorvegliare con la telecamera e il "
                     "microfono del tablet." if armamento else "Sentinella attivata: sorveglio da adesso.")
            if self.visore_immersivo:
                frase += " Finché hai il visore il microfono del tablet resta spento: guardo solo con la telecamera."
            self.di(frase)
        self._torna_libero()

    def comanda_gesti(self, attivi):
        """"Jarvis, attiva i gesti": la telecamera del tablet guarda la mano (server/gesti.py, nel pannello)."""
        r = api_pannello("/api/gesti/impostazioni", {"attivi": attivi})
        if r is None:
            self.di("Il pannello sul PC non risponde: i gesti non riesco a comandarli.")
        elif not attivi:
            self.di("Gesti spenti: la telecamera del tablet si spegne.")
        else:
            self.di("Gesti attivi: tieni fermo un gesto davanti al tablet per un attimo, oppure passa la mano di lato.")
        self._torna_libero()

    # ------------------------------------------------------------ modalità Ultron (jarvis/ultron.py)
    def ultron_dal_pannello(self, attiva):
        """Ultron accesa o spenta dal pannello di Jarvis sul tablet (interruttore nelle impostazioni), senza voce."""
        r = api_pannello("/api/ultron", {"attiva": bool(attiva)})
        if r is None:
            raise ValueError("il pannello sul PC non risponde")
        self.imposta_ultron(bool(r.get("attiva")))
        return dict(self.ultron_stato(), tablet_collegato=bool(r.get("tablet_collegato")),
                    sentinella=bool(r.get("sentinella")), errore_vista=r.get("errore") or "")

    def ultron_stato(self):
        """Per il pannello di Jarvis: accesa o no, cosa sa adesso, gli ultimi eventi, i problemi."""
        d = {"attiva": bool(self.ultron_attiva), "udito": "" if not self.ultron_attiva else
             (self.orecchio.udito.errore or ("in ascolto" if self.orecchio.udito.attivo() else "in attesa di suoni"))}
        if self.ultron_attiva:
            d["riassunto"] = self.ambiente()
            d["eventi"] = self.stanza.ultimi_eventi(8)
            d["trattenuti"] = len(self.trattenuti)
        return d

    def comanda_ultron(self, attiva):
        """"Jarvis, attiva modalità Ultron": il pannello accende la telecamera del tablet per Ultron, qui l'udito."""
        r = api_pannello("/api/ultron", {"attiva": attiva})
        if r is None:
            self.di("Il pannello sul PC non risponde: la modalità Ultron non riesco a comandarla.")
            self._torna_libero()
            return
        self.imposta_ultron(bool(r.get("attiva")))
        if not attiva:
            self.di("Modalità Ultron spenta.")
        else:
            frase = "Modalità Ultron attiva. Vedo e sento quello che succede qui intorno, e niente esce da questo PC."
            if not r.get("tablet_collegato"):
                frase += " Però il tablet non è collegato: per ora non vedo niente."
            elif r.get("sentinella"):
                frase += " La sentinella è accesa: la telecamera la uso quando la spegni."
            if self.visore_immersivo:
                frase += " Finché hai il visore il microfono del tablet resta spento."
            if r.get("errore"):
                frase += " Attenzione: la vista ha un problema, guarda le impostazioni dei gesti."
            self.di(frase)
        self._torna_libero()

    def imposta_ultron(self, attiva):
        """Ultron accesa o spenta (lo dice il pannello, che tiene lo stato): udito, sfera e regole."""
        attiva = bool(attiva)
        if attiva == self.ultron_attiva:
            return {"ok": True}
        self.ultron_attiva = attiva
        log("ultron:", "accesa" if attiva else "spenta")
        if attiva:
            self.stanza = ultron.Stanza(fronte=self.imp["ultron_fronte"])
        else:
            self.orecchio.ferma()
            trattenuti, self.trattenuti = self.trattenuti, []
            if trattenuti:                  # niente frasi perse: quelle tenute da parte si dicono adesso
                self.di_subito(" ".join(trattenuti))
        self.evento(ultron={"attiva": attiva})
        return {"ok": True}

    def ultron_vista(self, d):
        """Il riassunto di quello che vede la telecamera del tablet (dal pannello, quando cambia o ogni 2 s)."""
        if self.ultron_attiva:
            self.stanza.vista(d)
        return {"ok": True}

    def _sguardo_vale(self):
        """Ascolto senza "Hey Jarvis" mentre lo guardi: non in gioco (guardi il monitor e magari parli in chat
        vocale), non col visore e non se davanti al tablet c'è più di una persona (parlate tra voi)."""
        return (self.ultron_attiva and self.imp.get("ultron_sguardo", True) and not self.uscita.parla
                and not self.conferma and not self.in_gioco and not self.visore_immersivo
                and self.stanza.guarda_ora() and self.stanza.da_solo())

    def _ultron_suoni(self, classi):
        """Dall'udito (thread a parte): le classi di YAMNet di un pezzo d'audio. Un suono importante = avviso."""
        if not self.ultron_attiva:
            return
        for chiave in self.stanza.suoni(classi):
            frase = ultron.SUONI[chiave]["frase"]
            log("ultron: sentito", chiave, classi[:3])
            self.evento(avviso="👁 Ultron: " + frase, ultron_suono=chiave)
            modo = ultron.avviso_a_voce(chiave, self.in_gioco, self.visore_immersivo)
            if modo:
                self.di_subito(frase)
            if modo == "urgente" and self.imp.get("ultron_echo", True) and casa_voce.pronta(token_pannello()[0]):
                threading.Thread(target=self.alexa_locale, args=("annuncio", {"testo": frase, "echo": "tutti"}, False),
                                 daemon=True).start()

    def _sentinella_accesa(self):
        return bool((getattr(self, "allarme", None) or {}).get("attiva"))

    def di_quando_ci_sei(self, testo):
        """Promemoria e annunci: con Ultron e la stanza vuota (o la sentinella accesa: non ci sei) si tengono da
        parte e si dicono quando torni."""
        if self.ultron_attiva and not self.visore_immersivo and (self._sentinella_accesa()
                                                                 or not self.stanza.presente()):
            log("ultron: stanza vuota, lo dico quando torni:", testo)
            self.trattenuti = (self.trattenuti + [testo])[-10:]
            self.evento(avviso="👁 Ultron: lo dico quando torni: " + testo[:120])
            return
        self.di_subito(testo)

    def vedi(self):
        """"Jarvis, cosa vedi?": il modello locale che vede (se llama-server lo ha), se no la Stanza. Zero token."""
        descrizione = None
        if not self.in_gioco and llm_locale.vede():
            jpeg = fotogramma_ultron()
            if jpeg:
                descrizione = llm_locale.descrivi(jpeg)
        elif self.imp.get("muse_vista", True) and muse.pronto(self.imp):
            # nessun modello che vede sul PC (o si gioca): la foto a Muse Spark, solo perché l'hai chiesto
            jpeg = fotogramma_ultron()
            if jpeg:
                descrizione = muse.guarda("Descrivi in due frasi brevi, in italiano, chi e cosa vedi in questa "
                                          "stanza.", self.imp, [jpeg], max_token=150, attesa=30)
        resto = self.stanza.riassunto(telefoni=self.telefoni.frase(), gioco=self.in_gioco, vista=not descrizione)
        self.di(((descrizione + " ") if descrizione else "") + resto)
        self._torna_libero()

    def seconda_opinione(self, domanda, schermo=False):
        """Lo strumento seconda_opinione della voce: Muse Spark risponde a una domanda, guardando lo schermo se
        serve. {"ok", "risposta"}."""
        if not muse.pronto(self.imp):
            return {"ok": False, "risposta": "Muse non è configurato: serve la chiave della Meta Model API "
                                             "(impostazioni di Jarvis sul PC) e la modalità privata spenta."}
        immagini = []
        if schermo:
            jpeg = muse.schermata()
            if jpeg:
                immagini.append(jpeg)
        self.evento(azione="Chiedo a Muse di Meta" + (" guardando lo schermo" if immagini else ""))
        r = muse.guarda(domanda, self.imp, immagini,
                        sistema="Sei Muse, consultato da Jarvis (assistente vocale italiano) per una seconda "
                                "opinione. Rispondi in italiano, breve e concreto, dicendo quanto sei sicuro.")
        log("muse:", (domanda[:80] + (" [schermo]" if immagini else "")), "->", (r or muse.ULTIMO_ERRORE[0])[:120])
        return {"ok": bool(r), "risposta": r or f"Muse non ha risposto: {muse.ULTIMO_ERRORE[0][:120]}"}

    def ambiente(self):
        """Lo strumento `ambiente` di Claude (visore_mcp.py): quello che Ultron sa adesso, in poche righe."""
        if not self.ultron_attiva:
            return "Modalità Ultron spenta: non so cosa c'è intorno. L'utente la accende dicendo 'attiva modalità Ultron'."
        return self.stanza.riassunto(telefoni=self.telefoni.frase(), gioco=self.in_gioco)

    def ciclo_ultron(self):
        """Ogni 5 s, solo con Ultron: tastiera e mouse, frasi tenute da parte, schermi, telefoni e sentinella."""
        ultimi_telefoni = 0.0
        while True:
            time.sleep(5)
            if self.ultron_attiva:
                ultimi_telefoni = self.passo_ultron(time.time(), ultimi_telefoni)

    def passo_ultron(self, ora, ultimi_telefoni=0.0, inattivo=None):
        self.stanza.inattivita(ultron.secondi_inattivo() if inattivo is None else inattivo, ora)
        if self.visore_immersivo:
            self.stanza.qualcuno(ora, "col visore")
        presente = self.stanza.presente(ora) and not self._sentinella_accesa()
        if presente:                        # sei tornato: i suoni importanti di quando non c'eri e i promemoria
            via = self.stanza.mentre_via()
            if via or self.trattenuti:
                trattenuti, self.trattenuti = self.trattenuti, []
                self.di_subito("Mentre non c'eri: " + " ".join(([via[0].upper() + via[1:] + "."] if via else [])
                                                               + trattenuti))
        if presente:
            self.schermi_spenti = False
        vuota = self.imp.get("ultron_vuota_min", 10)
        if (vuota and self.imp.get("ultron_schermi", True) and not self.schermi_spenti and not self.in_gioco
                and self.stanza.vuota_da(ora) >= vuota * 60 and not schermo_intero()):
            self.schermi_spenti = True
            if ultron.spegni_schermi():
                log("ultron: stanza vuota da", vuota, "minuti, schermi spenti")
                self.stanza.evento("schermi", "schermi spenti perché la stanza era vuota", ora)
        if self.telefoni.elenco and ora - ultimi_telefoni >= 60:
            ultimi_telefoni = ora
            self._ultron_telefoni(ora)
        return ultimi_telefoni

    def _ultron_telefoni(self, ora):
        cambi = self.telefoni.controlla()
        for nome, cosa in cambi:
            log("ultron: telefono", nome, cosa)
            self.stanza.evento("telefono", f"{nome} {'in casa' if cosa == 'arrivato' else 'fuori casa'}", ora)
        sentinella = self._sentinella_accesa()
        if any(c == "arrivato" for _n, c in cambi) and self.sentinella_ultron:
            self.sentinella_ultron = False
            if sentinella and api_pannello("/api/sentinella/comando", {"attiva": False, "da": "ultron"}):
                self.di_subito("Bentornati. Ho spento la sentinella che avevo acceso quando siete usciti.")
        elif (self.imp.get("ultron_sentinella", True) and not sentinella and self.telefoni.tutti_fuori()
              and self.stanza.vuota_da(ora) >= 600):
            r = api_pannello("/api/sentinella/comando", {"attiva": True, "da": "ultron"})
            if r and r.get("tablet_collegato"):
                self.sentinella_ultron = True
                log("ultron: tutti fuori casa, sentinella accesa")
                self.stanza.evento("sentinella", "tutti fuori casa: sentinella accesa", ora)

    def rapporto(self):
        """Rapporto di stato alla Iron Man (gesto 🤟 o "Jarvis, rapporto"): CPU, GPU, memoria e FPS dai dati che il
        pannello legge ogni secondo. Niente modelli e niente token: la frase si compone qui."""
        self.di(frase_rapporto(stato_pannello()))
        self._torna_libero()

    def comanda_audio(self, corpo):
        """"Jarvis, metti l'audio sulle cuffie", "volume di Discord al 30": lo fa il pannello (server/audio_pc.py)."""
        log("audio (locale):", json.dumps(corpo, ensure_ascii=False)[:120])
        self.evento(azione="Audio del PC")
        ok, dettaglio = audio_voce.manda(corpo, token_pannello()[0])
        self.di(f"{dettaglio}." if ok else f"Non ci sono riuscito: {dettaglio}.")
        self._torna_libero()

    def comanda_casa(self, comando, dire=True):
        """"Jarvis, spegni le luci del soggiorno": il comando va ad Alexa attraverso il pannello (server/casa.py)."""
        log("casa (locale):", comando)
        self.evento(azione="Alexa: " + comando[:80])
        ok, esito = casa_voce.manda_esito(comando, token_pannello()[0])
        dettaglio = casa_voce.racconta_casa(esito) if ok else f"Alexa non l'ha fatto: {esito}."
        if not ok or (isinstance(esito, dict) and esito.get("non_cambiati")):
            self.lezioni.segnale(f"comando di casa '{comando}' non riuscito del tutto: {dettaglio}")
        if dire:     # comando capito da Jarvis senza Claude: il turno finisce qui (se no lo chiude la voce)
            self.lezioni.dopo_il_turno(comando, dettaglio)
        if dire:
            self.di(dettaglio)
            self._torna_libero()
        return ok, dettaglio

    def alexa_locale(self, nome, args, dire=True):
        """Il resto di Alexa senza modelli: (azione, argomenti) da casa_voce.capisci_altro. (ok, testo da dire)."""
        log("alexa (locale):", nome, json.dumps(args, ensure_ascii=False)[:120])
        self.evento(azione=f"Alexa: {nome}")
        tablet = token_pannello()[0]
        if nome in ("chiedi", "musica"):   # musica scelta da te: quella messa in pausa da Jarvis non riparte
            self.musica_echo.dimentica()
        if nome == "chiedi":     # la domanda va ad Alexa(+) com'è: risponde lei dall'Echo, Jarvis tace
            ok, dettaglio = casa_voce.manda(args["comando"], tablet)
            testo = "Te lo dice Alexa." if ok else f"Alexa non risponde: {dettaglio}."
            if dire and not ok:
                self.di(testo)
            elif dire:
                # niente seguito: Jarvis sentirebbe la risposta dell'Echo come una frase tua
                self.conversazione = False
                self.imposta_stato("riposo")
                return ok, testo
        else:
            ok, dati = casa_voce.azione(nome, tablet, **args)
            testo = casa_voce.racconta(nome, dati, args) if ok else f"Alexa: {dati}."
            if dire:
                self.di(testo)
        if dire:
            self._torna_libero()
        return ok, testo

    def esegui_scorciatoia_vocale(self, s):
        """Esegue una scorciatoia configurata nel pannello tramite frase vocale (0 token)."""
        log("scorciatoia (locale):", s.get("id"), s.get("nome"))
        self.evento(azione="Scorciatoia: " + str(s.get("nome") or s.get("id", ""))[:60])
        r = api_pannello("/api/azione", {"tipo": "scorciatoia", "id": s["id"]})
        if r is None:
            self.di("Il pannello sul PC non risponde.")
        else:
            self.di(f"Fatto: {s.get('nome') or 'scorciatoia'}.")
        self._torna_libero()
        return True

    def racconta_sentinella(self):
        r = api_pannello("/api/sentinella/riassunto", {})
        if r is None:
            self.di("Il pannello sul PC non risponde.")
        else:
            t = r.get("tablet")
            if not t:
                stato = "Non so com'è la sentinella: il tablet non si fa sentire."
            elif not t.get("attiva"):
                stato = "La sentinella è spenta."
            elif not t.get("armata"):
                stato = "La sentinella si sta attivando."
            else:
                stato = "La sentinella sta sorvegliando" + ("." if t.get("rumore") else ", solo con la telecamera.")
            n, ultimo = r.get("oggi", 0), r.get("ultimo")
            if n and ultimo:
                cosa = "un movimento" if ultimo.get("tipo") == "movimento" else "un rumore"
                ora = time.strftime("%H:%M", time.localtime(ultimo.get("ora") or time.time()))
                eventi = f" Oggi ha registrato {n} {'evento' if n == 1 else 'eventi'}, l'ultimo {cosa} alle {ora}."
            else:
                eventi = " Oggi nessun evento."
            self.di(stato + eventi)
        self._torna_libero()

    def stato_sentinella(self, d):
        """Il tablet ha acceso, armato o spento la sentinella (lo dice il pannello): finché è attiva la sfera di Jarvis
        (tablet, visore) è un allarme rosso a sirena."""
        nuovo = {"attiva": bool(d.get("attiva")), "armata": bool(d.get("armata"))}
        if nuovo != getattr(self, "allarme", None):
            self.allarme = nuovo
            log("sentinella:", "attiva" if nuovo["attiva"] else "spenta", "(sorveglia)" if nuovo["armata"] else "")
            self.evento(allarme=nuovo)
        return {"ok": True}

    def sentinella_evento(self, d):
        """Il pannello avvisa: il tablet ha visto un movimento o sentito un rumore. Sul pannello di Jarvis e nel
        visore (avviso volante; se lo indossi si apre anche la foto), e a voce (al massimo ogni 45 s)."""
        testo = str(d.get("testo", "")).strip()[:200] or "un evento"
        log("sentinella:", d.get("id", ""), testo)
        if d.get("tipo") == "ferma":
            testo = testo[0].upper() + testo[1:]
        self.evento(avviso=f"🛡 Sentinella: {testo}", sentinella={"id": str(d.get("id", ""))[:40],
                                                                  "tipo": str(d.get("tipo", ""))[:20]})
        adesso = time.time()
        if d.get("voce") and self.imp.get("attivo") and adesso - getattr(self, "_voce_sentinella", 0) > 45:
            self._voce_sentinella = adesso
            self.di_subito(f"Attenzione: la sentinella ha registrato {testo}.")
        if self.visore_immersivo and d.get("foto"):
            self.mostra_nel_visore({"cosa": "file", "percorso": str(d["foto"])})
        return {"ok": True}

    # ------------------------------------------------------------ telecamere (visore e tablet)
    def guarda(self, motivo, dispositivo="auto", attesa_foto=20):
        """Una foto dalla telecamera del visore (se l'utente lo indossa) o del tablet, solo col suo permesso ogni
        volta. Restituisce {"ok", "messaggio", "jpeg"} (jpeg in base64, lato lungo al massimo 1568 px)."""
        import base64
        if dispositivo not in ("visore", "tablet"):
            dispositivo = "visore" if self.visore_immersivo else "tablet"
        if dispositivo == "visore" and not self.visori:
            return {"ok": False, "messaggio": "Il visore non è collegato (Jarvis XR non è aperto)."}
        if dispositivo == "tablet" and not self.tablet.collegato():
            return {"ok": False, "messaggio": "Il tablet non è collegato a Jarvis."}
        nome = "del visore" if dispositivo == "visore" else "del tablet"
        motivo = " ".join(str(motivo).split())[:120] or "guardare"
        # "usare ..." non accetta "sì, sempre" (guardia.SEMPRE_VIETATO): il permesso si chiede ogni volta
        if not self.chiedi_conferma(f"usare la telecamera {nome}: {motivo}", sempre_ok=False):
            return {"ok": False, "messaggio": "L'utente non ha dato il permesso di usare la telecamera."}
        id_ = secrets.token_hex(6)
        attesa = {"pronta": threading.Event(), "jpeg": None, "errore": ""}
        self.foto_attese[id_] = attesa
        try:
            if dispositivo == "visore":
                self.evento(telecamera={"id": id_})
            else:
                self.tablet.comando_una_volta(foto=id_)
            self.evento(azione=f"Telecamera {nome}: {motivo}")
            if not attesa["pronta"].wait(attesa_foto) or not attesa["jpeg"]:
                return {"ok": False, "messaggio": attesa["errore"] or f"La telecamera {nome} non ha mandato la foto."}
            jpeg = _riduci_foto(attesa["jpeg"])
        finally:
            self.foto_attese.pop(id_, None)
        log("foto dalla telecamera", nome, f"{len(jpeg) // 1024} KB:", motivo)
        return {"ok": True, "messaggio": f"Foto dalla telecamera {nome}.", "jpeg": base64.b64encode(jpeg).decode()}

    def foto_arrivata(self, id_, jpeg, errore=""):
        a = self.foto_attese.get(id_)
        if not a:
            return False
        a["jpeg"], a["errore"] = jpeg, errore
        a["pronta"].set()
        return True

    def _prepara_stt(self):
        try:
            self.stt.prepara()
            self.stt.precarica_cpu()
        except Exception as e:
            log("stt non disponibile:", repr(e))
            self.evento(errore="Riconoscimento vocale non disponibile")

    # ------------------------------------------------------------ audio in ingresso
    registrazione = None   # allena_parola: finché c'è, il microfono va nel file e Jarvis non ascolta

    def registra_parola(self, etichetta, secondi):
        if self.registrazione is not None:
            raise ValueError("c'è già una registrazione in corso")
        self.registrazione = Registrazione(etichetta, secondi, self._parola_registrata)
        log("registrazione di prova iniziata:", etichetta)
        self._suona("attivo")

    def _parola_registrata(self, percorso, secondi):
        self.registrazione = None
        log("registrazione di prova finita:", f"{secondi:.0f} s", percorso or "(dal microfono non è arrivato niente)")
        self._suona("fine")

    def _blocco(self, da, blocco):
        if not self.imp["attivo"]:
            return
        if da == "visore":
            # il microfono del Quest vale solo mentre l'utente ha il visore addosso (battito di Jarvis XR); l'eco
            # della voce di Jarvis la toglie il Quest stesso (cancellazione dell'eco di Android)
            if not self.visore_immersivo:
                return
            # mentre Jarvis parla dallo speaker del Quest il suo microfono non conta: senza un segnale di riferimento
            # sul PC la sua stessa voce potrebbe sembrare l'utente che lo interrompe
            if self.uscita.parla or time.monotonic() < (self.uscita.fine_audio or 0.0) + 0.4:
                return
        else:
            if da != self.imp["microfono"]:
                return
            if self.visore_immersivo and (da == "tablet" or self.mic_visore.microfono_attivo()):
                return   # col visore si parla dal Quest: niente due microfoni mescolati
        if self.uscita.aec is not None and da != "visore":
            try:
                blocco = self.uscita.aec.pulisci(blocco, time.monotonic())
            except Exception as e:
                log("cancellazione dell'eco non riuscita, la spengo:", repr(e))
                self.uscita.aec = None
        registrazione = self.registrazione
        if registrazione is not None:
            registrazione.aggiungi(blocco)
            return
        try:
            self.blocchi.put_nowait(blocco)
        except queue.Full:
            try:
                self.blocchi.get_nowait()  # in ritardo: si butta il più vecchio
            except queue.Empty:
                pass

    def ciclo_ascolto(self):
        """Thread unico che consuma il microfono: parola chiave sempre, frase intera quando serve."""
        from openwakeword.model import Model
        from openwakeword.vad import VAD
        try:
            import openwakeword.utils
            openwakeword.utils.download_models(model_names=["hey_jarvis"])
        except Exception as e:
            log("modelli openWakeWord non scaricati:", repr(e))
        self.parola = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        vad = VAD()
        frase, parlato, silenzio, inizio_ascolto, ultimo_livello = [], False, 0, 0.0, 0.0
        livelli_frase, stato_frase = [], None     # volume del parlato e stato in cui è cominciata (chi_parla.py)
        if not hasattr(self, "voce_utente"):     # Jarvis fatto a mano (prove): un riferimento vuoto, non filtra
            self.voce_utente = chi_parla.VoceUtente()
        if not hasattr(self, "impronta_voce"):
            self.impronta_voce = chi_parla.ImprontaVoce()
        dopo_attivazione = 0.0
        sopra_voce, interruzione = [], Interruzione()
        # con la cancellazione dell'eco sul PC: un'Interruzione a parte che impara solo dal segnale già pulito e
        # solo a cancellazione agganciata (se imparasse mentre il filtro converge, crederebbe l'eco molto più forte)
        interruzione_pulita, epoca_eco, aec_prima = Interruzione(), None, None
        # parola chiave incerta: Whisper controlla gli ultimi 2 s in un altro thread; intanto si tiene da parte quello
        # che segue, così se era davvero "Jarvis" la richiesta detta di fila non si perde
        prima, verifica = [], None
        # trascrizione anticipata: al primo mezzo secondo di silenzio Whisper parte su quello che hai detto; se
        # riprendi a parlare si butta. A fine frase il testo è già pronto (o quasi), e una domanda completa si chiude
        # prima (pausa_rapida). Solo calcolo sul PC, nessun token
        anticipo = None
        # Ultron: mi guardi e parli -> ascolto senza parola chiave. sguardo_da = quando è partita la frase; alla fine
        # vale solo se l'hai guardato per almeno metà del tempo (se no si butta, senza Whisper né Claude)
        sguardo_da, voce_sguardo = None, 0
        # Smart Turn: a 0,32 s e a 0,96 s di silenzio giudica dalla voce se la frase è finita (in un altro thread)
        turno, ft = None, getattr(self, "fine_turno", None)
        if ft is not None and self.imp.get("fine_turno", True):
            ft.prepara()
        while True:
            try:
                blocco = self.blocchi.get(timeout=1)
            except queue.Empty:
                continue
            ora = time.time()
            prima.append(blocco)
            del prima[:-25]                                  # 2 s
            if self.stato == "parlo" or self.uscita.parla:
                inizio_ascolto = 0                           # il seguito si conta da quando ha finito di parlare
            if verifica is not None:
                if verifica["esito"] is None and ora - verifica["t"] < 10:
                    verifica["dopo"].append(blocco)
                else:
                    if verifica["esito"]:
                        parlato, silenzio = self._attivato_dopo_verifica(verifica["dopo"], vad)
                        frase = verifica["dopo"] if parlato else verifica["dopo"][-4:]
                        inizio_ascolto = ora
                    verifica = None
            rms = float(np.sqrt(np.mean((blocco.astype(np.float32) / 32768) ** 2)))
            self.ultimo_blocco_mic = time.time()
            if self.ultron_attiva:           # l'udito di Ultron: pezzi da ~1 s a YAMNet, in un altro thread
                self.orecchio.blocco(blocco, rms, self.uscita.parla or self.stato == "parlo")
            self.livello = max(rms * 6, self.livello * 0.6)
            if self.imp.get("sovrimpressione", True) and hasattr(self, "overlay"):
                # la sfera pulsa con la voce: quella dell'utente o, mentre parla, quella di Jarvis
                voce = self.livello if not self.uscita.parla else max(self.livello, self.uscita.livello_uscita(0.2) * 5)
                self.overlay.imposta_livello(min(1.0, voce) if self.stato not in ("riposo", "spento") else 0.0)
            if ora - ultimo_livello > 0.1:
                ultimo_livello = ora
                self.evento(livello=round(min(1.0, self.livello), 3))

            # parola chiave (anche mentre parla o lavora: "Ehi Jarvis" lo interrompe)
            punteggio = self.parola.predict(blocco).get("hey_jarvis", 0)
            # mentre parla la parola chiave è più severa, se la sua voce rientra dal microfono: molto senza
            # cancellazione, poco con quella del PC agganciata (simulato: sulla sola eco pulita resta sotto 0,05)
            aec = self.uscita.aec
            if aec is not aec_prima:
                aec_prima, epoca_eco, interruzione_pulita = aec, None, Interruzione()
            pulita = aec is not None and aec.affidabile()
            soglia = self.imp["sensibilita"]
            if self.uscita.parla and not self.tablet.aec:
                soglia += 0.1 if pulita else (0.25 if self.imp["microfono"] == self.imp["casse"] else 0)
            if 0.15 <= punteggio < soglia and ora - getattr(self, "_quasi_parola", 0.0) > 3:
                # «dicendo hey jarvis non mi ascolta» (2026-12-16): senza questo non si sapeva se la parola arrivava
                # appena sotto la soglia (sensibilità da abbassare, eco, rumore) o per niente
                self._quasi_parola = ora
                log(f"parola chiave sotto la soglia: {float(punteggio):.2f} (serve {soglia:.2f})")
            if punteggio >= soglia and ora - dopo_attivazione > 1.5 and self.stato != "spento":
                dopo_attivazione = ora
                self.parola.reset()
                log("parola chiave", round(float(punteggio), 2))
                if self.imp.get("verifica_parola", True) and punteggio < self.imp.get("parola_sicura", 0.9):
                    if verifica is None:     # una per volta
                        verifica = {"esito": None, "dopo": [], "t": ora}
                        threading.Thread(target=self._verifica_parola,
                                         args=(np.concatenate(prima), verifica, float(punteggio)),
                                         daemon=True).start()
                    continue
                verifica = None              # detta bene: la verifica in corso non serve più
                sguardo_da = None
                self._attivato()
                frase, parlato, silenzio, inizio_ascolto = [], False, 0, ora
                vad.reset_states()
                continue

            # mentre Jarvis parla si continua ad ascoltare: una voce vera, più forte dell'eco, lo interrompe
            # (anche nelle pause tra una frase e l'altra: lo stato resta "parlo" finché la risposta non è finita)
            if self.stato == "parlo" and self.imp.get("interrompibile", True):
                prob = float(vad.predict(blocco, frame_size=640))
                sopra_voce.append(blocco)
                # l'inizio della frase non si perde: 800 ms; 1,6 s se l'audio è già pulito dall'eco (con eco molto
                # forte l'interruzione scatta più tardi: provato al 60%, la frase perdeva "Aspetta, fermati")
                del sopra_voce[:-(20 if aec is not None else 10)]
                if aec is not None:
                    if aec.epoca != epoca_eco:          # il filtro è ripartito: si reimpara
                        epoca_eco, interruzione_pulita = aec.epoca, Interruzione()
                    # a cancellazione non agganciata niente interruzione a voce (resta "Hey Jarvis")
                    scatta = pulita and interruzione_pulita.passo(prob, rms, self.uscita.livello_uscita(),
                                                                  self._fattore_eco())
                    k = interruzione_pulita.eco
                else:
                    scatta = interruzione.passo(prob, rms, self.uscita.livello_uscita(), self._fattore_eco())
                    k = interruzione.eco
                if scatta:
                    log("interrotto mentre parlava", f"(voce {rms:.3f}, eco {k:.3f})")
                    self.lezioni.segnale("l'utente lo ha interrotto mentre parlava (risposta lunga o sbagliata?)")
                    self._interrompi_voce()
                    frase, parlato, silenzio, inizio_ascolto = list(sopra_voce), True, 0, ora
                    sopra_voce = []
                continue
            if interruzione.blocchi > 10 or interruzione_pulita.blocchi > 10:   # ha appena finito di parlare
                if aec is not None:
                    log("eco della voce dopo la cancellazione:", aec.stato(), f"(rimasta {interruzione_pulita.eco:.3f})")
                else:
                    log(f"eco della voce: {interruzione.eco:.3f} (microfono/uscita; con cancellazione efficace < 0,15)")
            interruzione.azzera()
            interruzione_pulita.azzera()
            # Ultron: a riposo, mentre lo guardi, il rilevatore di voce gira; due blocchi di voce di fila = ascolta
            if self.stato == "riposo" and verifica is None and self._sguardo_vale():
                voce_sguardo = voce_sguardo + 1 if vad.predict(blocco, frame_size=640) > 0.5 else 0
                if voce_sguardo >= 2:
                    voce_sguardo = 0
                    log("ultron: mi guardi e parli: ascolto senza parola chiave")
                    self._attivato(suono=False)          # il suono coprirebbe le tue parole
                    frase, parlato, silenzio, inizio_ascolto = prima[-6:], True, 0, ora
                    sguardo_da = ora - 0.5
                    self.utente_parla = True
                    anticipo = None
                    continue
            else:
                voce_sguardo = 0
            ascolta = ("ascolto", "seguito", "conferma") + (("penso", "lavoro") if self.conversazione else ())
            # il tempo per rispondere si conta da quando Jarvis ha FINITO di parlare (prima contava da quando
            # cominciava: dopo una risposta lunga il seguito era già scaduto e serviva di nuovo "Hey Jarvis";
            # "deve essere come una discussione continua", 2026-11-26)
            if self.stato not in ascolta:
                self.utente_parla = False
                inizio_ascolto = 0
                livelli_frase, stato_frase = [], None
                continue
            if self.uscita.parla or self._coda_eco(aec):
                inizio_ascolto = 0
                continue  # suoni brevi (attivazione, conferma) e la loro eco: non si ascoltano
            if not inizio_ascolto:
                inizio_ascolto = ora
            voce = vad.predict(blocco, frame_size=640) > 0.5
            frase.append(blocco)
            if voce:
                if not parlato:
                    stato_frase = self.stato
                livelli_frase.append(chi_parla.livello_db(rms))
                parlato, silenzio = True, 0
                self.utente_parla = True
                anticipo = None              # hai ripreso a parlare: quella trascrizione non vale più
                turno = None                 # e anche il giudizio di Smart Turn
            elif parlato:
                silenzio += 1
                if ft is not None and ft.pronto and self.imp.get("fine_turno", True):
                    turno = turno or {"chiesti": 0, "p": [None, None]}
                    quale = fine_turno.controllo_dovuto(silenzio, turno["chiesti"])
                    if quale is not None:
                        turno["chiesti"] += 1
                        threading.Thread(target=self._giudica_turno, args=(np.concatenate(frase), turno, quale),
                                         daemon=True).start()
                if anticipo is None and self.stato != "conferma" and self.imp.get("anticipa_trascrizione", True) \
                        and (silenzio == max(3, round(min(0.5, self.imp["pausa"] * 0.5) / 0.08))
                             or self._p_turno(turno)) \
                        and not getattr(self, "_anticipo_in_corso", False):
                    anticipo = {"fatto": threading.Event(), "testo": None, "errore": None}
                    threading.Thread(target=self._anticipa, args=(np.concatenate(frase), anticipo),
                                     daemon=True).start()
            if not parlato:
                frase = frase[-4:]  # 320 ms prima dell'inizio, per non tagliare la prima sillaba
                if self.stato in ("penso", "lavoro") or self.claude.lavora_in_sottofondo() or self.dettatura:
                    inizio_ascolto = ora  # mentre lavora la conversazione non scade: puoi aggiungere quando vuoi
                    continue
                # dopo una domanda di Jarvis ("Come glielo mando?") si aspetta di più la risposta: almeno 15 s
                seguito = max(self.imp["seguito"], ATTESA_DOMANDA) if self.domanda else self.imp["seguito"]
                attesa = {"ascolto": 6, "conferma": 10}.get(self.stato, seguito)
                if ora - inizio_ascolto > attesa:
                    sguardo_da = None
                    if self.stato == "conferma":
                        self._risposta_conferma(None)
                    else:
                        self.conversazione = False
                        self.imposta_stato("riposo")
                        self._suona("fine")
                    inizio_ascolto = 0
                continue
            durata = len(frase) * audio.BLOCCO_IN / audio.FREQ_IN
            rapida = anticipo is not None and anticipo["fatto"].is_set() and silenzio >= round(
                self.imp.get("pausa_rapida", 0.8) / 0.08) and domanda_completa(anticipo["testo"])
            pausa = self.imp["pausa"]
            if anticipo is not None and anticipo["fatto"].is_set() and frase_sospesa(anticipo["testo"]):
                pausa += self.imp.get("pausa_sospesa", 1.2)
            finita = self._turno_finito(turno, anticipo)
            if rapida or finita or silenzio >= round(pausa / 0.08) or durata > 40:  # la frase è finita
                if rapida:
                    log("frase chiusa prima: domanda completa", f"({silenzio * 0.08:.1f}s di silenzio)")
                elif finita:
                    log(f"frase chiusa prima: fine turno (p={finita:.2f}, {silenzio * 0.08:.2f}s di silenzio)")
                turno = None
                pcm = np.concatenate(frase)
                inizio_prima = inizio_ascolto
                frase, parlato, silenzio, inizio_ascolto = [], False, 0, 0
                self.utente_parla = False
                vad.reset_states()
                tipo_voce = "voce"
                db, sf = chi_parla.livello_frase(livelli_frase), stato_frase
                livelli_frase, stato_frase = [], None
                if sf == "ascolto":          # detta dopo «Hey Jarvis»: è la tua voce, alla tua distanza e col tuo timbro
                    self.voce_utente.aggiorna(db)
                    if self.imp.get("filtro_impronta_voce", True):
                        self.impronta_voce.aggiorna(pcm, "proprietario")
                    self.ultimo_parlante = "proprietario"
                elif sf in ("seguito", "penso", "lavoro"):
                    if self.imp.get("filtro_in_chiamata", True) and chi_parla.in_chiamata():
                        log("chiamata attiva davanti: in seguito rispondo solo a «Hey Jarvis»")
                        inizio_ascolto = inizio_prima
                        anticipo = None
                        continue
                    if self.imp.get("filtro_voce_lontana", True) and self.voce_utente.lontana(db):
                        log(f"voce lontana, non la ascolto: {db:.0f} dB (la tua: {self.voce_utente.livello:.0f} dB)")
                        inizio_ascolto = inizio_prima    # il tempo per rispondere non si allunga
                        anticipo = None
                        continue
                    if self.imp.get("filtro_impronta_voce", True):
                        ok_v, chi_v, score_v = self.impronta_voce.stessa_voce(
                            pcm, self.imp.get("soglia_impronta_voce", 0.58))
                        if not ok_v:
                            log(f"voce diversa dal proprietario ({score_v:.2f}), non la ascolto")
                            inizio_ascolto = inizio_prima
                            anticipo = None
                            continue
                        self.ultimo_parlante = f"{chi_v} ({score_v:.2f})" if chi_v else ""
                if sf == "seguito":
                    tipo_voce = "voce_seguito"   # senza parola chiave: si guarda il contesto (chi_parla.per_jarvis)
                if sguardo_da is not None:
                    quota = self.stanza.sguardo_tra(sguardo_da, ora)
                    sguardo_da = None
                    if quota < 0.5:          # parlavi con qualcun altro, girato: non era per Jarvis
                        log(f"ultron: frase scartata, guardavi il tablet solo il {quota:.0%} del tempo")
                        self.conversazione = False
                        self.imposta_stato("riposo")
                        anticipo = None
                        continue
                    tipo_voce = "voce_sguardo"
                self.domanda = False         # hai risposto: la prossima risposta di Jarvis decide di nuovo
                if self.stato == "conferma":
                    threading.Thread(target=self._capisci_conferma, args=(pcm,), daemon=True).start()
                else:
                    if self.stato not in ("lavoro",):
                        self.imposta_stato("penso")
                    self._suona("capito")
                    self.richieste.put((tipo_voce, (pcm, anticipo)) if anticipo is not None else (tipo_voce, pcm))
                anticipo = None

    def _giudica_turno(self, pcm, turno, quale):
        """Thread: Smart Turn sulla frase fin qui (qualche decina di ms sul processore)."""
        try:
            turno["p"][quale] = self.fine_turno.probabilita(pcm)
        except Exception as e:
            log("fine turno: errore, resta la pausa fissa:", repr(e))
            self.fine_turno.sessione = None  # fino al riavvio: pausa fissa

    def _p_turno(self, turno):
        """La probabilità di Smart Turn se dice che la frase è finita, altrimenti 0. Al primo controllo (0,32 s di
        silenzio) serve "soglia_fine_turno", al secondo (0,96 s) basta 0,5."""
        if not turno or not self.imp.get("fine_turno", True):
            return 0
        soglie = (self.imp.get("soglia_fine_turno", 0.8), 0.5)
        for p, soglia in zip(turno["p"], soglie):
            if p is not None and p >= soglia:
                return p
        return 0

    def _turno_finito(self, turno, anticipo):
        """Si chiude la frase per Smart Turn? Ritorna la probabilità o 0. Appena Smart Turn dice "finita" parte la
        trascrizione anticipata; se il riconoscimento è veloce (scheda video, Parakeet) si aspetta quel testo, che
        vince sempre se finisce a metà ("…e", "allora,"). Col riconoscimento lento si chiude subito: se continui a
        parlare entro 10 s la risposta si butta e Claude riceve la frase intera (come prima)."""
        p = self._p_turno(turno)
        if not p:
            return 0
        if anticipo is not None and anticipo["fatto"].is_set():
            return 0 if frase_sospesa(anticipo["testo"]) else p
        if anticipo is not None and self._stt_veloce():
            return 0
        return p

    def _stt_veloce(self):
        veloce = getattr(getattr(self, "stt", None), "veloce", None)
        try:
            return bool(veloce()) if callable(veloce) else False
        except Exception:
            return False

    def _anticipa(self, pcm, anticipo):
        """Thread: la trascrizione anticipata (una per volta: sul processore dura ~3,5 s)."""
        self._anticipo_in_corso = True
        try:
            anticipo["testo"] = self.stt.trascrivi(pcm)
        except Exception as e:
            anticipo["errore"] = e
        finally:
            self._anticipo_in_corso = False
            anticipo["fatto"].set()

    def _trascrivi_frase(self, dato):
        """Testo di una frase del microfono: quello della trascrizione anticipata se c'è (se serve la si aspetta),
        se no Whisper adesso."""
        if isinstance(dato, tuple):
            pcm, anticipo = dato
            if anticipo["fatto"].wait(30) and anticipo["errore"] is None and anticipo["testo"] is not None:
                return anticipo["testo"]
            return self.stt.trascrivi(pcm)
        return self.stt.trascrivi(dato)

    def _coda_eco(self, aec):
        """Appena finito un suono o una frase, la sua eco arriva ancora al microfono per il ritardo casse ->
        microfono più il riverbero. Senza cancellazione agganciata quella coda non si ascolta: provato il
        2026-11-24, l'eco del suono di attivazione è diventata un "Sì!" (durante una conferma avrebbe approvato)."""
        if aec is not None and aec.affidabile():
            return False
        ritardo = aec.ritardo if aec is not None else 0.6
        return time.monotonic() < self.uscita.fine_audio + ritardo + 0.3

    def _fattore_eco(self):
        """Quanto più forte dell'eco deve essere una voce per interrompere. Con la cancellazione dell'eco del
        tablet (microfono e casse sullo stesso tablet) basta meno."""
        # simulato con voci vere (2026-11-23): 1,6 non scatta mai sulla sola eco, né con né senza la
        # cancellazione del tablet; con la cancellazione si ferma 0,4-0,8 s dopo che la persona parla
        return 1.6

    def _zittisci(self):
        """Smette di parlare e butta tutto il resto della risposta: le frasi in coda, quelle già sintetizzate
        (gen_voce) e quello che Claude sta ancora scrivendo."""
        self.gen_voce += 1
        self.uscita.taci()
        self._svuota(self.da_dire)
        self._svuota(self.pronte)
        self.frasi = Frasi()
        if self.claude.occupato:          # stava ancora scrivendo la risposta: il resto non serve
            self.scarta = True
            self.claude.interrompi()
        self.uscita.riprendi()

    def _interrompi_voce(self):
        self._zittisci()
        self.conversazione = True
        self.imposta_stato("ascolto")
        self.evento(interrotto=True)

    def _suona(self, nome):
        threading.Thread(target=self.uscita.riproduci, args=(audio.suono(nome),), daemon=True).start()

    def _attivato(self, suono=True):
        if self.conferma:
            return
        if self.stato == "parlo" or self.claude.occupato:
            # "Hey Jarvis" mentre parla o prepara la risposta: si zittisce del tutto e ascolta (prima la frase già
            # sintetizzata e il resto della risposta ripartivano dopo il suono, sopra la richiesta nuova)
            self._zittisci()
        self.uscita.riprendi()
        self.conversazione = True
        self.solo_remoto = False
        self.imposta_stato("ascolto")
        self.tablet.comando(attivato=time.time())
        # solo un suono, niente "Dimmi" a voce: mentre parla non ascolta, e si perderebbe l'inizio
        if suono:
            self._suona("attivo")

    def _verifica_parola(self, pcm, verifica, punteggio=0.0):
        """Thread: c'è davvero "Jarvis" nell'audio della parola chiave? Se Whisper non va: no (meglio una parola
        chiave da ripetere che Jarvis che si accende mentre si parla d'altro). Con un punteggio alto basta che
        Whisper non abbia capito parole vere (una delle sue invenzioni): non si stava parlando d'altro."""
        try:
            detto, testo = self.stt.dice_jarvis(pcm)
            if not detto and punteggio >= self.imp.get("parola_quasi_sicura", 0.75) \
                    and ALLUCINAZIONI.match(testo.lower().strip(" .,!?")):
                detto = True
                testo += " (nessuna parola vera, punteggio alto)"
        except Exception as e:
            detto, testo = False, f"(verifica non riuscita: {e!r})"[:160]
        log("parola chiave", "confermata" if detto else "scartata", f"da Whisper: {testo!r}")
        verifica["esito"] = detto

    def _attivato_dopo_verifica(self, dopo, vad):
        """Parola chiave confermata: si attiva e si riprende quello che l'utente ha detto mentre si verificava.
        Restituisce (sta parlando, blocchi di silenzio dopo la voce); se parla già, niente suono (coprirebbe le
        sue parole)."""
        vad.reset_states()
        parlato, silenzio = False, 0
        for b in dopo:
            if vad.predict(b, frame_size=640) > 0.5:
                parlato, silenzio = True, 0
            elif parlato:
                silenzio += 1
        self._attivato(suono=not parlato)
        self.utente_parla = parlato
        return parlato, silenzio

    @staticmethod
    def _svuota(q):
        try:
            while True:
                q.get_nowait()
        except queue.Empty:
            pass

    # ------------------------------------------------------------ richieste (voce o testo)
    def ciclo_richieste(self):
        while True:
            tipo, dato = self.richieste.get()
            try:
                if tipo in ("voce", "voce_sguardo", "voce_seguito"):
                    t0 = time.time()
                    testo = self._trascrivi_frase(dato)
                    log("capito", f"({time.time() - t0:.1f}s{', anticipato' if isinstance(dato, tuple) else ''}):",
                        testo)
                    corretto = siti.correggi_ascolto(testo)     # «Averreddit» → «vai su Reddit»
                    if corretto != testo:
                        log("nome di sito sentito male:", repr(testo), "->", repr(corretto))
                        testo = corretto
                    if tipo == "voce_seguito" and self.imp.get("filtro_contesto", True) \
                            and not self._per_jarvis(testo):
                        log("frase della stanza, non per Jarvis:", repr(testo))
                        if not self.claude.occupato and not self.claude.lavora_in_sottofondo():
                            self.imposta_stato("seguito" if self.conversazione else "riposo")
                        continue
                    if tipo == "voce_sguardo" and not frase_per_jarvis(testo):
                        log("ultron: senza parola chiave e troppo corta o vuota, lascio stare:", repr(testo))
                        if not self.claude.occupato and not self.claude.lavora_in_sottofondo():
                            self.conversazione = False
                            self.imposta_stato("riposo")
                        continue
                    testo = self._unisci_seguito(testo)
                    if solo_riempitivi(testo):
                        log("solo intercalari, nessuna richiesta:", repr(testo))
                        testo = ""
                    if not testo:
                        if not self.claude.occupato and not self.claude.lavora_in_sottofondo():
                            self.imposta_stato("seguito" if self.conversazione else "riposo")
                        continue
                elif tipo == "bacchetta":        # pulsante della scheda nel visore: richiesta già scritta
                    testo = dato[0]
                else:
                    testo = dato
                self.evento(utente=testo)
                if tipo != "bacchetta":
                    self.lezioni.domanda(testo)     # le domande e le correzioni insegnano qualcosa
                if tipo != "bacchetta" and self._comando_locale(testo):
                    continue
                if _BRIEFING.match(re.sub(r"^(?:ehi |hey )?jarvis\W*", "",
                                          " ".join(testo.lower().replace("’", "'").split()).strip(" .!?,"))):
                    log("briefing del mattino")
                    testo = self.briefing()
                if testo.lower().strip(" .!") in ("stop", "fermati", "basta", "annulla", "lascia stare"):
                    self.claude.interrompi()
                    self.claude.ferma_lavoro()
                    self.conversazione = False
                    self.imposta_stato("riposo")
                    self.di("Va bene, mi fermo.")
                    continue
                corr = riconosci_correzione_ascolto(testo)
                if corr is not None:
                    self.claude.interrompi()
                    self.claude.ferma_lavoro()
                    self._butta_frasi_in_coda("correzione ascolto")
                    if not corr:
                        self.conversazione = True
                        self.di("Scusa, ho capito male. Dimmi pure.")
                        continue
                    log("correzione ascolto ->", corr[:200])
                    testo = corr
                # hai continuato a parlare dopo una pausa mentre la voce aveva appena cominciato a rispondere:
                # quella risposta si butta e Claude riceve anche il pezzo nuovo (la richiesta di prima resta nella
                # conversazione, interrotta). Se lavora da più tempo, il pezzo nuovo si accoda e basta.
                # anche a risposta già scritta ma non ancora detta (aspettava che finissi di parlare)
                non_detta = self.stato in ("penso", "lavoro") and not (self.pronte.empty() and self.da_dire.empty())
                if (self.claude.occupato or non_detta) and time.time() - self.inizio_turno < 10:
                    log("continua a parlare: riparto con la frase intera")
                    self.lezioni.segnale("ha cominciato a rispondere mentre l'utente non aveva finito di parlare")
                    self.gen_voce += 1
                    self.uscita.taci()
                    self._svuota(self.da_dire)
                    self._svuota(self.pronte)
                    self.uscita.riprendi()
                    self.scarta = True
                    if self.claude.occupato:
                        self.claude.interrompi()
                    limite = time.time() + 6
                    while self.claude.occupato and time.time() < limite:
                        time.sleep(0.1)
                    self.scarta = False
                    testo = "(continuo quello che stavo dicendo) " + testo
                # richiesta nuova: quello che restava da dire del turno prima è superato (provato il 2026-12-16:
                # «Non ho scritto niente: aspetto il testo dettato…» detto DOPO che l'utente aveva già dettato)
                self._butta_frasi_in_coda("richiesta nuova: frasi vecchie non ancora dette buttate")
                self.risposta, self.ultima_azione = "", ""
                self.imposta_stato("lavoro")
                self.richiesta, self.azioni, self.detti = testo, [], []
                self.ultima_attivita = time.time()
                self.fine_parlato = time.time()
                self.inizio_turno = time.time()
                # Ultron: quello che è successo intorno da prima (di solito niente: 0 token in più)
                nota = self.stanza.nota_per_claude() if self.ultron_attiva else ""
                self._chiedi(testo + ("\n" + nota if nota else ""),
                             dato[1] if tipo == "bacchetta" else self.bacchetta.prendi())
            except Exception as e:
                log("errore richiesta:", traceback.format_exc())
                self.imposta_stato("riposo")
                self.di("Scusa, qualcosa è andato storto: " + str(e)[:120])

    def _chiedi(self, testo, ritaglio=None):
        """La domanda a Claude; con un ritaglio della bacchetta in attesa, gliela si allega."""
        if not ritaglio:
            self.claude.chiedi(testo)
            return
        self.evento(bacchetta={"presa": ritaglio["id"]}, azione="Guardo quello che hai cerchiato")
        if self.emergenza.attiva:    # il cervello sul PC non vede le immagini (e in privata nulla esce)
            self.claude.chiedi(f"{testo} (L'utente ha cerchiato qualcosa con la bacchetta: non puoi vedere "
                               f"immagini, digli che il ritaglio è salvato in {ritaglio['percorso']}.)")
            return
        self.claude.chiedi(testo + "\n" + bacchetta.nota_per_claude(ritaglio), ritaglio["jpeg"], ritaglio["percorso"])

    def ritaglio_bacchetta(self, q, corpo):
        """Il disegno fatto con la bacchetta: si prende l'immagine, si ritaglia e si salva (non esce niente dal PC)."""
        import base64
        p = {k: v[0] for k, v in q.items()}
        fonte = p.get("fonte", "")
        s, anteprima = self.bacchetta.nuovo(fonte, bacchetta.leggi_punti(p.get("punti")), p, corpo)
        log("bacchetta:", fonte, "->", s["percorso"])
        return {"id": s["id"], "percorso": s["percorso"], "anteprima": base64.b64encode(anteprima).decode()}

    def azione_bacchetta(self, d):
        id_ = str(d.get("id", ""))
        cosa = str(d.get("azione", ""))
        if cosa == "annulla":
            return {"ok": self.bacchetta.annulla(id_)}
        if cosa not in bacchetta.RICHIESTE:
            raise ValueError("azione sconosciuta")
        s = self.bacchetta.prendi(id_)
        if not s:
            raise ValueError("quel ritaglio non c'è più: rifai il cerchio")
        self.solo_remoto = False
        self.conversazione = True
        self.uscita.riprendi()
        self.richieste.put(("bacchetta", (bacchetta.RICHIESTE[cosa], s)))
        return {"ok": True}

    def _comando_locale(self, testo):
        """Richieste gestite sul PC senza mandarle a nessun modello: modalità privata e promemoria. True se gestita."""
        t = " ".join(testo.lower().replace("’", "'").split()).strip(" .!?,")
        t = re.sub(r"^(?:ehi |hey )?jarvis\W*", "", t)
        if self.dettatura:
            return self._detta(testo, t)
        if _MI_SENTI.match(t):
            # risposta subito, anche mentre lavora: niente modello e niente coda (idea da airglide)
            occupato = self.claude.occupato or self.claude.lavora_in_sottofondo()
            self.di("Sì, ti sento." + (" Sto ancora lavorando." if occupato else ""))
            self._torna_libero()
            return True
        su_di_se = consapevolezza.rispondi(testo, getattr(self, "imp", None))
        if su_di_se:      # «chi sei», «cosa sai fare», «come si usa Touch OS»: dal catalogo, senza modello
            log("domanda su di sé:", testo[:80])
            self.evento(jarvis=su_di_se)
            for frase in re.split(r"(?<=[.!?:]) +", su_di_se):     # una alla volta: la prima si sente subito
                self.da_dire.put(frase)
            self.da_dire.put(None)
            self._torna_libero()
            return True
        if _DETTATURA_SI.match(t):
            self.dettatura = True
            self.conversazione = True
            log("dettatura iniziata")
            self.evento(dettatura=True)
            self.di("Detta pure: scrivo nella finestra davanti. Per finire di' fine dettatura.")
            self.imposta_stato("ascolto")
            return True
        if _IMPARATO.match(t):
            self.di(self.lezioni.racconta())
            self._torna_libero()
            return True
        if _ANNULLA.match(t):
            threading.Thread(target=self.annulla_modifiche, daemon=True).start()
            return True
        sentinella = comando_sentinella(t)
        if sentinella is not None:
            threading.Thread(target=self.comanda_sentinella, args=(sentinella,), daemon=True).start()
            return True
        if _SENTINELLA_STATO.match(t):
            threading.Thread(target=self.racconta_sentinella, daemon=True).start()
            return True
        if _GESTI_NO.match(t) or _GESTI_SI.match(t):
            threading.Thread(target=self.comanda_gesti, args=(not _GESTI_NO.match(t),), daemon=True).start()
            return True
        if _RAPPORTO.match(t):
            threading.Thread(target=self.rapporto, daemon=True).start()
            return True
        if ultron.ULTRON_NO.match(t) or ultron.ULTRON_SI.match(t):
            threading.Thread(target=self.comanda_ultron, args=(not ultron.ULTRON_NO.match(t),), daemon=True).start()
            return True
        if getattr(self, "ultron_attiva", False) and ultron.VEDI.match(t):
            threading.Thread(target=self.vedi, daemon=True).start()
            return True
        # volume delle app e uscita audio del PC: prima di Alexa, che si prenderebbe "metti l'audio sulla tv"
        suono = audio_voce.capisci(t)
        if suono:
            threading.Thread(target=self.comanda_audio, args=(suono,), daemon=True).start()
            return True
        # luci e TV di casa: dritte ad Alexa, senza nessun modello (anche in modalità privata: la frase va solo ad
        # Amazon, come se l'avessi detta all'Echo)
        comando = casa_voce.capisci(t)
        if comando:
            threading.Thread(target=self.comanda_casa, args=(comando,), daemon=True).start()
            return True
        # il resto di Alexa (liste, sveglie, sensori, annunci, routine, musica, meteo e notizie): solo se è collegata
        tablet = token_pannello()[0]
        if casa_voce.pronta(tablet):
            altro = casa_voce.capisci_altro(t, casa_voce.routine_note(tablet))
            if altro and not (altro[0] == "chiedi" and not self.imp.get("chiedi_ad_alexa", True)):
                threading.Thread(target=self.alexa_locale, args=altro, daemon=True).start()
                return True
        if _PRIVATA_NO.match(t):
            if self.imp.get("privata"):
                self.cambia({"privata": False})
                self.di("Modalità privata spenta: torno a Claude.")
            else:
                self.di("Non ero in modalità privata.")
            return True
        if _PRIVATA_SI.match(t):
            if not self.imp.get("privata"):
                self.cambia({"privata": True})
                self.di("Modalità privata: da adesso resta tutto su questo PC.")
            else:
                self.di("Sono già in modalità privata.")
            return True
        if _TURBO_SI.match(t) or _TURBO_NO.match(t):
            acceso = bool(_TURBO_SI.match(t))
            self.cambia({"turbo": True, "pilota_attivo": True} if acceso else {"turbo": False})
            self.di("Maverick turbo: apri, clicca e scrivi vanno dritti al pilota." if acceso else "Turbo spento.")
            return True
        if _MAVERICK_SI.match(t) or _MAVERICK_NO.match(t):
            acceso = bool(_MAVERICK_SI.match(t))
            self.cambia({"pilota_attivo": acceso})
            self.di("Modalità Maverick: il pilota prende mouse e tastiera." if acceso
                    else "Modalità Maverick spenta: i comandi sullo schermo li fa l'esecutore.")
            return True
        if _VELOCITA_RAZZO.match(t):
            self.cambia({"velocita_pilota": "razzo"})
            self.di("Pilota in modalità razzo.")
            return True
        if _VELOCITA_PRUDENTE.match(t):
            self.cambia({"velocita_pilota": "prudente"})
            self.di("Pilota in modalità prudente.")
            return True
        if _VELOCITA_NORMALE.match(t):
            self.cambia({"velocita_pilota": "normale"})
            self.di("Velocità del pilota normale.")
            return True
        sc = sequenze.cerca_vocale(testo, scorciatoie_pannello())
        if sc:
            return self.esegui_scorciatoia_vocale(sc)
        if self._nota_app(testo):
            return True
        if self.imp.get("istantanei", True) and os.name == "nt":
            try:
                passi = self._istantanei().capisci(testo)
            except Exception as e:
                log("comandi istantanei:", repr(e))
                passi = None
            if passi:
                if istantanei.sito_ribadito(testo):      # «ti ho detto Reddit»: il lavoro partito prima era sbagliato
                    self.claude.interrompi()
                    self.claude.ferma_lavoro()
                    self._butta_frasi_in_coda("correzione ascolto")
                threading.Thread(target=self._esegui_istantaneo, args=(passi,), daemon=True).start()
                return True
        if _SESSIONE_GIOCO.match(t):
            d = leggi_pannello("/api/gioco/ultimo") or {}
            ultimo = d.get("ultimo")
            if ultimo:
                self.mostra_scheda(sessione_gioco.scheda(ultimo))
            self.di(sessione_gioco.frase(ultimo))
            self._torna_libero()
            return True
        richiesta = capisci_promemoria(testo)
        if richiesta:
            log("promemoria (locale):", richiesta.get("tipo"), testo)
            self.di(self.promemoria.rispondi(richiesta))
            self._torna_libero()
            return True
        if self.imp.get("privata") and not getattr(self.claude, "locale", False):
            motivo = ("stai giocando, e il cervello locale lo accendo quando finisci" if self.in_gioco
                      else "il cervello locale non è ancora pronto")
            self.di(f"Sono in modalità privata e {motivo}. Claude non lo uso.")
            self._torna_libero()
            return True
        return False

    def _detta(self, originale, t):
        """In dettatura: scrive la frase nella finestra in primo piano (mai a un modello)."""
        if _DETTATURA_NO.match(t):
            self.dettatura = False
            log("dettatura finita")
            self.evento(dettatura=False)
            self.di("Fine dettatura.")
            return True
        if _A_CAPO.match(t):
            tastiera.premi(tastiera.INVIO)
        elif _CANCELLA_PAROLA.match(t):
            tastiera.premi(tastiera.CTRL, tastiera.BACKSPACE)
        else:
            tastiera.scrivi(originale.strip() + " ")
            self.evento(azione="Scritto: " + originale.strip()[:80])
        self.imposta_stato("ascolto")
        return True

    def annulla_modifiche(self):
        cartella = DATI / "annulla"
        gruppo = annulla.ultimo_gruppo(cartella)
        if not gruppo:
            self.di("Non ho modifiche ai file da annullare.")
            return
        nomi = list(dict.fromkeys(os.path.basename(v["percorso"]) for v in gruppo))
        elenco = ", ".join(nomi[:4]) + (f" e altri {len(nomi) - 4}" if len(nomi) > 4 else "")
        if not self.chiedi_conferma(f"rimettere com'erano {len(nomi)} file: {elenco}"):
            return
        rimessi, tolti, falliti = annulla.ripristina(cartella, gruppo)
        log("annullate le modifiche:", rimessi, tolti, falliti)
        parti = []
        if rimessi:
            parti.append(f"ho rimesso com'erano {', '.join(rimessi[:4])}")
        if tolti:
            parti.append(f"ho tolto i file nuovi {', '.join(tolti[:4])} (sono in jarvis-dati, non cancellati)")
        if falliti:
            parti.append(f"non sono riuscito con {', '.join(falliti[:4])}")
        self.di(("; ".join(parti) or "Fatto") + ".")

    def briefing(self):
        """Il testo da mandare al cervello per il briefing del mattino: i dati li raccoglie il PC."""
        from datetime import datetime
        from .promemoria import ora_parlata
        oggi = datetime.now().date()
        di_oggi = [f"{ora_parlata(datetime.fromtimestamp(v['quando']))}: {v['testo']}"
                   for v in self.promemoria.voci if datetime.fromtimestamp(v["quando"]).date() == oggi]
        righe = [f"Promemoria di oggi: {'; '.join(di_oggi) if di_oggi else 'nessuno'}."]
        ieri = self.diario.del_giorno(1) if self.imp.get("diario", True) else []
        if ieri:
            righe.append("Dal diario, ieri: " + "; ".join(ieri[-3:]) + " (citalo solo se serve, in poche parole).")
        meteo = self.leggi_meteo()
        if meteo:
            righe.append(f"Meteo: {meteo}.")
        try:
            import shutil
            libero = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").free / 2**30
            righe.append(f"Spazio libero sul disco di sistema: {libero:.0f} GB.")
        except OSError:
            pass
        d = stato_pannello() or {}
        temp = [f"{n} {(d.get(k) or {}).get('temp'):.0f} °C" for k, n in (("cpu", "processore"), ("gpu", "scheda video"))
                if (d.get(k) or {}).get("temp")]
        if temp:
            righe.append("Temperature: " + ", ".join(temp) + ".")
        extra = ("" if getattr(self.claude, "locale", False) else
                 " Se l'esecutore può leggere calendario e posta (connettori collegati), affidagli di controllare gli "
                 "impegni di oggi e le mail importanti e aggiungili quando arrivano; se non può, non dirlo.")
        return ("[Briefing del mattino chiesto dall'utente] Dati raccolti dal PC:\n" + "\n".join(righe) +
                "\nFai un buongiorno di massimo 30 secondi con le cose che contano, senza elencare tutto." + extra)

    def leggi_meteo(self):
        """Meteo di oggi per la città nelle impostazioni (Open-Meteo, gratis, senza chiave). Mai in privata."""
        citta = (self.imp.get("citta") or "").strip()
        if not citta or not self.online_permesso():
            return ""
        if time.time() - self.meteo["t"] < 1800 and self.meteo.get("citta") == citta:
            return self.meteo["testo"]
        import urllib.parse
        import urllib.request
        try:
            with urllib.request.urlopen("https://geocoding-api.open-meteo.com/v1/search?count=1&language=it&name="
                                        + urllib.parse.quote(citta), timeout=4) as r:
                luogo = json.loads(r.read())["results"][0]
            url = ("https://api.open-meteo.com/v1/forecast?timezone=auto&forecast_days=1"
                   f"&latitude={luogo['latitude']}&longitude={luogo['longitude']}"
                   "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"
                   "&current=temperature_2m")
            with urllib.request.urlopen(url, timeout=4) as r:
                m = json.loads(r.read())
            g = m["daily"]
            testo = (f"{citta}: ora {m['current']['temperature_2m']:.0f} gradi, minima {g['temperature_2m_min'][0]:.0f}, "
                     f"massima {g['temperature_2m_max'][0]:.0f}, pioggia {g['precipitation_probability_max'][0]}%, "
                     f"{_CIELO.get(g['weather_code'][0] // 10 * 10, 'tempo variabile')}")
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            log("meteo non disponibile:", repr(e)[:120])
            return ""
        self.meteo = {"t": time.time(), "testo": testo, "citta": citta}
        return testo

    def mostra_nel_visore(self, d):
        """Dalla voce, dall'esecutore o dal cervello locale (visore_mcp.py): apre nel visore una cartella, un file,
        una finestra o lo schermo. Restituisce un messaggio per chi l'ha chiesto."""
        if not self.visori:
            return {"ok": False, "messaggio": "Il visore non è collegato (l'app Jarvis XR non è aperta)."}
        cosa = str(d.get("cosa", ""))
        if cosa == "cartella":
            percorso = visore.risolvi_cartella(d.get("nome") or d.get("percorso") or "", d.get("dove") or "")
            if not percorso:
                return {"ok": False, "messaggio": "Cartella non trovata: fatti dare il percorso esatto dall'esecutore "
                                                  "e richiamami con quello."}
            try:
                n = len(visore.elenco(percorso)["voci"])
            except (OSError, PermissionError) as e:
                return {"ok": False, "messaggio": f"Non posso mostrarla: {e}"}
            self.evento(visore={"cosa": "cartella", "percorso": percorso})
            return {"ok": True, "messaggio": f"Aperta nel visore: {percorso} ({n} elementi)."}
        if cosa == "file":
            percorso = str(d.get("percorso", ""))
            try:
                visore.leggibile(percorso)
            except PermissionError as e:
                return {"ok": False, "messaggio": str(e)}
            self.evento(visore={"cosa": "file", "percorso": percorso, "tipo": visore.tipo_di(percorso)})
            return {"ok": True, "messaggio": f"Mostrato nel visore: {os.path.basename(percorso)}."}
        if cosa == "finestra":
            f = visore.trova_finestra(d.get("titolo", ""))
            if not f:
                elenco = ", ".join(x["titolo"][:40] for x in visore.finestre()[:8])
                return {"ok": False, "messaggio": f"Nessuna finestra così. Aperte: {elenco or 'nessuna'}."}
            self.evento(visore={"cosa": "finestra", "hwnd": f["hwnd"], "titolo": f["titolo"]})
            return {"ok": True, "messaggio": f"Finestra nel visore: {f['titolo']}."}
        if cosa in ("schermo", "finestre", "file_radici", "chiudi"):
            self.evento(visore={"cosa": cosa, "numero": int(d.get("numero") or 1)})
            return {"ok": True, "messaggio": "Fatto nel visore."}
        return {"ok": False, "messaggio": "Cosa mostrare? cartella, file, finestra, schermo, finestre o chiudi."}

    def _schede(self):
        if getattr(self, "schede", None) is None:
            self.schede = schede.Schede()
        return self.schede

    def mostra_scheda(self, d):
        """Dagli strumenti (visore_mcp.mostra_scheda): una scheda di dati sul tablet e nel visore. Ritorna un
        messaggio per il modello: se lo schema non va, gli dice cosa correggere."""
        try:
            scheda = schede.valida(d, leggibile=visore.leggibile)
        except (ValueError, PermissionError) as e:
            return {"ok": False, "messaggio": f"Scheda non valida: {e}"}
        self._schede().aggiungi(scheda)
        self.evento(scheda=scheda)
        dove = []
        if scheda["dove"] in ("auto", "tablet"):
            dove.append("tablet")
        if scheda["dove"] in ("auto", "visore") and getattr(self, "visori", 0):
            dove.append("visore")
        return {"ok": True, "id": scheda["id"],
                "messaggio": f"Scheda mostrata ({' e '.join(dove) or 'tablet'}). Di' solo una frase breve, i "
                             "dettagli sono già sulla scheda."}

    def chiudi_scheda(self, ident=None):
        tolta = self._schede().chiudi(ident)
        self.evento(scheda_chiusa={"id": ident})
        return tolta

    def _fine_conferma(self):
        """Conferma o domanda chiusa (risposta, scadenza, chiusa da fuori): mai restare nello stato "conferma". Prima,
        a domanda scaduta in silenzio, Jarvis ci restava per ore e il tablet mostrava lo schermo rosso (2026-11-25)."""
        if self.stato != "conferma":
            return
        if self.claude.occupato or self.claude.lavora_in_sottofondo():
            self.imposta_stato("lavoro")
        else:
            self.imposta_stato("riposo")

    def chiudi_domanda(self):
        """La domanda in corso non serve più (es. visore consentito dalle impostazioni del PC): si chiude in
        silenzio, senza risposta. True se ce n'era una."""
        c = self.conferma
        if not c or not c.get("domanda"):
            return False
        c["testo"], c["ok"] = "", False
        self._svuota(self.da_dire)
        self.uscita.taci()
        c["esito"].set()
        return True

    def _nota_app(self, testo):
        """«nota per WhatsApp: niente punto finale», «dimentica le note di WhatsApp», «che note hai per WhatsApp»
        (note_app.py). Restano sul PC; il pilota le riceve solo quando quell'app è davanti."""
        orig = re.sub(r"^(?:ehi |hey )?jarvis\W*", "", " ".join(testo.replace("’", "'").split()), flags=re.I)
        orig = orig.strip(" .!?")
        m = note_app.NOTA_VIA.match(orig)
        if m:
            app = m.group("app").strip()
            self.di(f"Ho tolto le note per {app}." if note_app.togli(app) else f"Per {app} non avevo note.")
            self._torna_libero()
            return True
        m = note_app.NOTA_LEGGI.match(orig)
        if m:
            app = m.group("app").strip()
            _k, note = note_app.per_app(app, app)
            self.di(f"Per {app}: " + "; ".join(note) + "." if note else f"Per {app} non ho note.")
            self._torna_libero()
            return True
        m = note_app.NOTA_SI.match(orig)
        if not m:
            return False

        def app_note(nome):
            try:
                from . import schermo_mcp
                return schermo_mcp.trova_app(nome, schermo_mcp._indice_app.get("app") or {}) is not None
            except Exception:
                return False

        app, nota = note_app.dividi_app_e_nota(m.group("resto"), app_note)
        try:
            frase = note_app.aggiungi(app, nota) if app else "Dimmi per quale app e la nota."
        except ValueError as e:
            frase = str(e)[0].upper() + str(e)[1:] + "."
        log("nota per app:", app, "-", nota[:80])
        self.di(frase)
        self._torna_libero()
        return True

    def _istantanei(self):
        if getattr(self, "_comandi_istantanei", None) is None:
            self._comandi_istantanei = istantanei.Istantanei()
        return self._comandi_istantanei

    def _esegui_istantaneo(self, passi):
        """Comando istantaneo (istantanei.py): niente modello, stessa guardia delle conferme del pilota."""
        t0 = time.perf_counter()
        desc = istantanei.descrivi(passi)

        def chiedi(descrizione, impronta_azione="", sempre_ok=False, alto=False):
            return self.chiedi_conferma(descrizione, impronta=impronta_azione, sempre_ok=sempre_ok, alto=alto)

        try:
            esito = self._istantanei().esegui(passi, livello=self.imp.get("conferme") or "irreversibili",
                                               chiedi_fn=chiedi)
            log(f"istantaneo in {(time.perf_counter() - t0) * 1000:.0f} ms: {desc} -> {esito[:120]}")
            self.evento(azione="⚡ " + desc)
        except Exception as e:
            log("istantaneo non riuscito:", desc, repr(e))
            self.di(f"Non ci sono riuscito: {str(e)[:120]}")
        self._torna_libero()

    def _torna_libero(self):
        if not self.claude.occupato and not self.claude.lavora_in_sottofondo():
            self.imposta_stato("seguito" if self.imp.get("seguito") else "riposo")

    def _unisci_seguito(self, testo, attesa=8):
        """Esitazione a metà frase: se finita la trascrizione l'utente sta già parlando di nuovo, si aspetta il
        pezzo che sta dicendo e lo si unisce, così Claude riceve una richiesta sola (non mezza frase)."""
        fine = time.time() + attesa
        # con la trascrizione anticipata il testo è pronto subito: mezzo secondo per vedere se riprendi a parlare
        # (prima la richiesta partiva e il pezzo dopo la pausa arrivava a risposta già cominciata). Non per le
        # domande già complete.
        ripresa = time.time() + (0 if domanda_completa(testo) else 0.5)
        # rimasta a metà ("apri la cartella e", "puoi"): si aspetta di più che riprendi (idea da airglide); se non
        # riprendi, non parte niente: diventa una bozza da finire (_bozza)
        bozza = time.time() + self.imp.get("attesa_bozza", 6) if frase_sospesa(testo) and not self.dettatura else 0
        while time.time() < fine:
            try:
                tipo, dato = self.richieste.get_nowait()
            except queue.Empty:
                if not self.utente_parla and time.time() >= ripresa:
                    if bozza and frase_sospesa(testo):
                        if time.time() < bozza:
                            time.sleep(0.1)
                            continue
                        return self._bozza(testo)
                    return testo
                time.sleep(0.1)
                continue
            if tipo not in ("voce", "voce_seguito"):
                self.richieste.put((tipo, dato))   # non è il seguito: torna in coda
                return testo
            seguito = self._trascrivi_frase(dato)
            log("seguito unito:", seguito)
            testo = (testo.rstrip(" .") + " " + seguito).strip() if seguito else testo
            fine = time.time() + attesa
            if bozza:
                bozza = time.time() + self.imp.get("attesa_bozza", 6) if frase_sospesa(testo) else 0
        return testo

    def _bozza(self, testo):
        """Frase rimasta a metà anche dopo l'attesa: non si esegue (mezza richiesta = azione sbagliata). Va nel campo
        di testo del tablet e del PC, da finire a voce o scrivendo. Restituisce "" (nessuna richiesta)."""
        log("frase rimasta a metà: niente richiesta, bozza nel campo di testo:", testo)
        self.evento(bozza=testo, azione="Frase a metà: finiscila a voce o nel campo di testo")
        self._suona("fine")
        return ""

    def _claude_testo(self, pezzo):
        if self.scarta:
            return
        self.risposta += pezzo
        self.evento(jarvis_pezzo=pezzo)
        for f in self.frasi.aggiungi(pezzo):
            self.da_dire.put(f)

    def _claude_azione(self, descrizione):
        self.azioni = (self.azioni + [(time.time(), descrizione)])[-30:]
        self.ultima_azione = descrizione
        self.evento(azione=descrizione)
        # la frase in corso prima dello strumento si dice subito ("Do un'occhiata.")
        for f in self.frasi.fine():
            self.da_dire.put(f)

    def _claude_fine(self, risultato, errore):
        if self.scarta:                    # turno interrotto dall'utente: niente resto, niente errore
            self.scarta = False
            self.frasi = Frasi()
            self.evento(fine=True)
            return
        for f in self.frasi.fine():
            self.da_dire.put(f)
        if errore and self.emergenza.errore_claude(errore):
            self.evento(fine=True)
            self.da_dire.put(None)
            return
        if errore:
            log("claude:", errore)
            if ACCESSO_CLAUDE.search(errore):
                # la stessa frase a voce, nella chat, sul telefono: prima lì arrivava il testo inglese di Claude Code
                errore = risultato = ("L'accesso di Claude su questo PC manca o è scaduto. Rinnovalo da Symbiodeck, "
                                      "alla pagina Installazione.")
                self._accesso_claude(False)
            self.da_dire.put(errore if len(errore) < 200 else "Claude Code ha dato un errore.")
        elif not getattr(self.claude, "locale", False):
            self._accesso_claude(True)
        # memoria: lo scambio va all'estrattore (in sottofondo). Se l'esecutore sta ancora lavorando si aspetta il
        # turno con l'esito, che contiene le cose vere
        if errore and self.claude_valido:           # un accesso scaduto non è una lezione da imparare
            self.lezioni.segnale(f"errore di Claude: {errore[:120]}")
        if not self.claude.lavora_in_sottofondo():
            self.lezioni.dopo_il_turno(self.richiesta, self.risposta or risultato or errore or "")
        if not errore and not self.claude.lavora_in_sottofondo():
            self.memoria.dopo_il_turno(self.richiesta, self.risposta or risultato or "")
            self.diario.dopo_il_turno(self.richiesta, self.risposta or risultato or "")
        # il testo è già arrivato a pezzi (jarvis_pezzo): si manda solo la fine del turno
        self.evento(fine=True) if self.risposta.strip() else self.evento(jarvis=risultato or "Fatto.", fine=True)
        self.da_dire.put(None)  # segnale di fine turno

    def _accesso_claude(self, valido):
        if valido != self.claude_valido:
            self.claude_valido = valido
            self.evento(claude_accesso=valido)

    # ------------------------------------------------------------ aggiornamenti durante il lavoro
    def ciclo_aggiornamenti(self):
        """Mentre l'esecutore lavora, una frase su cosa sta facendo ADESSO. Prima arrivava dopo 30 s di silenzio e
        Haiku (un processo claude da avviare) la scriveva in qualche secondo: per i lavori normali usciva a lavoro
        finito e parlava di cose già fatte (2026-11-29). Ora: la prima dopo `aggiornamenti_primo` secondi, poi ogni
        `aggiornamenti_ogni` ma solo se c'è un'azione nuova; la frase la fa il worker se è acceso (al massimo 4 s),
        se no si compone subito dall'ultima azione. Zero token Claude. E se quando tocca a lei il lavoro è finito,
        non si dice (Aggiornamento in ciclo_voce)."""
        self._agg_turno, self._agg_ultimo = None, 0.0
        while True:
            time.sleep(0.5)
            lavora = self.claude.occupato or self.claude.lavora_in_sottofondo()
            if not self.imp.get("aggiornamenti") or not lavora or self.stato not in ("lavoro", "riposo", "seguito"):
                continue
            if self.uscita.parla or not self.da_dire.empty() or self.conferma:
                continue
            if self._agg_turno != self.inizio_turno:          # richiesta nuova: si ricomincia
                self._agg_turno, self._agg_ultimo = self.inizio_turno, 0.0
            primo = max(3, int(self.imp.get("aggiornamenti_primo", 8)))
            ogni = max(8, int(self.imp.get("aggiornamenti_ogni", 20)))
            ora = time.time()
            if ora - self.fine_parlato < (ogni if self._agg_ultimo else primo):
                continue
            nuove = self._azioni_lavoro(dopo=self._agg_ultimo or self.inizio_turno - 1)
            if not nuove and ora - max(self._agg_ultimo, self.inizio_turno) < 45:
                continue                                       # niente di nuovo da dire: si aspetta
            frase = self._frase_aggiornamento(nuove)
            # la stessa cosa detta ogni 20 secondi («ancora un attimo: sto guardando lo schermo», sette volte in tre
            # minuti il 2026-12-25) sembra un giro a vuoto: ripetuta al massimo una volta al minuto
            if (frase in self.detti or frase.startswith(ANCORA)) and ora - self.fine_parlato < RIPETI_AGGIORNAMENTO_S:
                self._agg_ultimo = time.time()
                continue
            ancora = self.claude.occupato or self.claude.lavora_in_sottofondo()
            if frase and ancora and self.stato in ("lavoro", "riposo", "seguito") and not self.uscita.parla:
                self.detti.append(frase)
                log("aggiornamento:", frase)
                self.evento(jarvis=frase, sottofondo=self.claude.lavora_in_sottofondo())
                self.da_dire.put(Aggiornamento(frase))
                self.da_dire.put(None)  # fine dell'aggiornamento: lo stato torna libero
            self._agg_ultimo = time.time()
            self.fine_parlato = time.time()

    def _azioni_lavoro(self, dopo):
        """Le azioni dell'esecutore dopo `dopo` (senza il passaggio del compito, che non è lavoro)."""
        return [d for t, d in self.azioni if t > dopo and not d.startswith("Passo all'esecutore")]

    def _frase_aggiornamento(self, nuove=()):
        nuove = list(nuove)
        # Niente più richieste al worker locale (2026-12-12, richiesta dell'utente): con la VRAM piena llama-server
        # finiva in RAM, ogni frase andava oltre i 4 s, Jarvis la annullava e ne accodava un'altra (GPU al 100%).
        worker = False
        # se no Muse Ember (pochi centesimi al mese), se c'è la chiave
        con_gemini = not worker and self.imp.get("modello_voce") == "gemini" and gemini.pronto(self.imp)
        con_muse = not worker and self.imp.get("muse_leggeri", True) and muse.pronto(self.imp)
        if worker or con_muse or con_gemini:
            lavoro = getattr(self.claude, "richiesta_lavoro", "") or self.richiesta
            minuti = (time.time() - self.inizio_turno) / 60
            sotto = self.claude.ultime_azioni_esecutore(self.inizio_turno)[-3:]
            richiesta = (f"Il compito: {lavoro[:300]}\nCi lavori da {minuti:.1f} minuti. Cosa stai facendo adesso: "
                         f"{'; '.join((nuove + sotto)[-3:]) or 'stai ancora ragionando'}.\n"
                         f"Aggiornamenti già detti: {' | '.join(self.detti[-3:]) or 'nessuno'}.")
            sistema = ("Sei Jarvis, l'assistente vocale del PC. Scrivi UNA frase parlata in italiano, al presente e "
                       "in prima persona (\"sto...\"), massimo 14 parole, dando del tu all'utente, tono naturale, su "
                       "cosa stai facendo adesso. Non ripetere gli aggiornamenti già detti, non dire che hai quasi "
                       "finito, niente nomi di comandi o percorsi. Solo la frase.")
            if worker:
                frase = llm_locale.frase(sistema, richiesta, max_token=50, attesa=4)
            elif con_muse:
                frase = muse.frase(sistema, richiesta, self.imp, max_token=50, attesa=5)
            else:
                frase = gemini.frase(sistema, richiesta, self.imp, max_token=50, attesa=5)
            if frase and 3 < len(frase) < 160:
                return frase
        return frase_dall_azione(nuove[-1] if nuove else "", self.detti)

    def _haiku(self, sistema, richiesta, attesa=30):
        """Una risposta da Haiku senza strumenti né contesto di Claude Code (pochi token). None se non va."""
        if not self.online_permesso():
            return None
        try:
            exe = trova_claude(self.imp.get("claude_exe", ""))
            r = subprocess.run([exe, "-p", "--model", "haiku", "--effort", "low", "--tools", "",
                                "--system-prompt", sistema, "--strict-mcp-config", "--disable-slash-commands",
                                "--setting-sources", "", "--no-session-persistence"],
                               input=richiesta, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=attesa, cwd=str(DATI), creationflags=0x08000000)
            return r.stdout if r.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired, TypeError) as e:
            log("haiku non raggiungibile:", repr(e)[:160])
            return None

    def _estrai(self, sistema, testo):
        """Per la memoria: il modello locale in emergenza (se acceso), altrimenti Haiku. Niente durante il gioco."""
        if self.in_gioco:
            return None
        if self.emergenza.attiva and not self.emergenza.muse:
            return llm_locale.frase(sistema, testo, max_token=400, attesa=60, una_riga=False) \
                if llm_locale.attivo() else None
        if self.imp.get("privata"):
            return None
        return self._leggero(sistema, testo, 40)

    def ricorda(self, fatto):
        return self.memoria.aggiungi(fatto, UTENTE)

    def _estrai_lungo(self, sistema, testo):
        """Per l'import della memoria (lo chiede l'utente dal tablet): come _estrai, ma con più spazio per la
        risposta e anche durante il gioco."""
        if self.emergenza.attiva and not self.emergenza.muse:
            return llm_locale.frase(sistema, testo, max_token=1500, attesa=240, una_riga=False) \
                if llm_locale.attivo() else None
        if self.imp.get("privata"):
            return None
        return self._leggero(sistema, testo, 120, max_token=1500)

    def importa_memoria(self, testo):
        """L'import da un'altra AI, in sottofondo: lo stato si legge da /jarvis/memoria (importazione)."""
        if self.importazione.get("stato") == "in corso":
            return False

        def lavora():
            try:
                conti = self.memoria.importa(testo, self._estrai_lungo)
                self.importazione = {"stato": "fatto", **conti}
            except Exception as e:   # noqa: BLE001
                log("import della memoria non riuscito:", repr(e)[:160])
                self.importazione = {"stato": "errore"}
        self.importazione = {"stato": "in corso"}
        threading.Thread(target=lavora, daemon=True, name="importa-memoria").start()
        return True

    def stato_memoria(self):
        """Quello che la scheda Memoria del tablet mostra."""
        return {"attiva": bool(self.imp.get("memoria", True)), "fatti": self.memoria.elenco(),
                "permessi": self.permessi.elenco(), "diario_attivo": bool(self.imp.get("diario", True)),
                "diario": self.diario.elenco(), "importazione": self.importazione,
                "domanda_altra_ai": memoria.DOMANDA_ALTRA_AI}

    def ciclo_emergenza(self):
        self.emergenza.ciclo()

    def ciclo_quota(self):
        self.quota.ciclo()

    def _quota_cambiata(self):
        """Dopo ogni lettura della quota: il tablet la mostra, l'emergenza decide se passare al cervello locale."""
        self.evento(quota=self.quota.stato())
        threading.Thread(target=self.emergenza.valuta, daemon=True).start()

    def ciclo_gpu(self):
        """Ogni 5 secondi: modalità gioco (entra dopo 2 rilevamenti di fila, esce dopo un minuto senza gioco) e
        scheda video: Whisper la lascia al gioco o al modello locale (worker, emergenza)."""
        si, no = 0, 0
        while True:
            time.sleep(5)
            gioco = self.imp.get("modalita_gioco", True) and rileva_gioco()
            si, no = (si + 1, 0) if gioco else (0, no + 1)
            if not self.in_gioco and si >= 2:
                self._cambia_gioco(True)
            elif self.in_gioco and no >= 12:
                self._cambia_gioco(False)
            self.stt.in_gioco = self.in_gioco
            self.stt.libera_gpu_se_serve()

    def _cambia_gioco(self, gioco):
        self.in_gioco = gioco
        log("modalità gioco:", "sì" if gioco else "no")
        self.evento(gioco=gioco)
        if hasattr(self, "overlay"):
            self.overlay.imposta_gioco(gioco)
        if gioco and self.emergenza.attiva and self.emergenza.server_nostro:
            # il modello locale occupa quasi tutta la scheda video: si spegne, la partita viene prima
            self.emergenza.valuta()
            self.emergenza.ferma_server()
        elif not gioco and self.emergenza.rimandata:
            self.emergenza.valuta()   # finita la partita: se serve ancora, ora si accende
        if not self.emergenza.attiva:
            threading.Thread(target=self._worker_per_gioco, args=(gioco,), daemon=True, name="worker-gioco").start()

    def _worker_per_gioco(self, gioco):
        """Modalità gioco anche per il worker dei lavori di codice (start-server.ps1, 2026-12-12): parte un gioco e
        llama-server è acceso -> si spegne; finita la partita si riaccende solo se stava lavorando a una richiesta."""
        with self.blocco_worker:
            if gioco != self.in_gioco:
                return   # nel frattempo la partita è già finita (o ricominciata): ci pensa il thread dopo
            self._worker_per_gioco_ora(gioco)

    def _worker_per_gioco_ora(self, gioco):
        try:
            if gioco and llm_locale.attivo():
                self.worker_da_riaccendere = llm_locale.occupato()
                llm_locale.modello_locale.ferma()
                log("modalità gioco: worker locale spento", "(stava lavorando, lo riaccendo dopo)"
                    if self.worker_da_riaccendere else "(era fermo, resta spento)")
            elif not gioco and self.worker_da_riaccendere:
                self.worker_da_riaccendere = False
                llm_locale.modello_locale.avvia(log=log, guardiano=True)
                log("modalità gioco finita: worker locale riacceso")
        except Exception as e:   # noqa: BLE001
            log("modalità gioco, worker locale:", repr(e)[:160])

    # ------------------------------------------------------------ conversazioni nell'app Claude
    def ciclo_consegna(self):
        """Ogni conversazione di Jarvis compare nell'app Claude sotto il progetto pc-panel, appena c'è stata la
        prima risposta e Jarvis è fermo: da lì la si segue e la si riprende. Mai con un gioco a schermo intero
        davanti (l'app potrebbe venire in primo piano): si aspetta che non ci sia più."""
        falliti = 0
        while True:
            time.sleep(5)
            c = self.claude
            minuti = self.imp.get("rinfresca_voce", 20)
            if minuti and hasattr(c, "rinfresca_voce") and self.stato in ("riposo", "spento") \
                    and self.online_permesso() and not self.uscita.parla:
                c.rinfresca_voce(minuti * 60, self._riassumi_per_voce)
            if not self.imp.get("consegna_app") or not c.sessione or c.nell_app() or falliti >= 2:
                continue
            if c.occupato or c.lavora_in_sottofondo() or self.uscita.parla or not self.da_dire.empty():
                continue
            if self.stato not in ("riposo", "seguito", "spento") or schermo_intero():
                continue
            try:
                sessione = c.mostra_nell_app()
                if sessione:
                    log("conversazione visibile nell'app Claude:", sessione)
                    self.evento(nell_app=sessione)
                    self._preavvia()   # l'esecutore riprende subito la sessione (--resume), senza messaggi
            except Exception as e:
                # Per provarci la voce è stata chiusa: si riavvia subito, se no la prossima domanda parte a freddo.
                # Dopo 2 tentativi andati male non si riprova fino al riavvio di Jarvis: prima la voce veniva chiusa
                # ogni minuto per sempre (visto il 2026-12-16 sul portatile, Claude Code dell'app Claude).
                falliti += 1
                log("conversazione non mostrata nell'app:", repr(e),
                    "(non riprovo fino al riavvio)" if falliti >= 2 else "")
                self._preavvia()
                time.sleep(60)

    def cambia_cervello(self, locale):
        """Claude (voce leggera + esecutore), il cervello locale della modalità emergenza (locale=True) o Muse di
        Meta come riserva (locale="muse")."""
        with self.blocco_cervello:
            vecchio = self.claude
            if vecchio is not None:
                if getattr(vecchio, "locale", False) == locale:
                    return
                vecchio.ferma()
            classe = CervelloMuse if locale == "muse" else CervelloLocale if locale else Cervello
            nuovo = classe(DATI, self.imp, PORTA, self.chiave_interna, CONFIG, log)
            nuovo.ascoltatori(self._claude_testo, self._claude_azione, self._claude_fine)
            nuovo.contesto = self._contesto_richiesta
            if not locale:
                nuovo.su_errore = self.emergenza.errore_claude
                nuovo.di_esito = self._di_esito
                if getattr(nuovo, "pilota", None) is not None and hasattr(nuovo.pilota, "imposta_audio"):
                    nuovo.pilota.imposta_audio(self._audio_pilota, self._interruzione_pilota)
                nuovo.su_stato_schermo = self._stato_schermo
                if hasattr(self, "overlay") and hasattr(nuovo, "imposta_overlay"):
                    nuovo.imposta_overlay(self.overlay.env())
            self.claude = nuovo
        self.evento(cervello="muse" if locale == "muse" else "locale" if locale else "claude")
        self._preavvia()

    def _sincronizza_overlay(self):
        if not hasattr(self, "overlay"):
            return
        if self.imp.get("sovrimpressione", True):
            self.overlay.avvia()
            self.overlay.imposta_gioco(self.in_gioco)
            self.overlay.imposta_sempre(self.imp.get("sfera_sempre", True))
            self.overlay.imposta_pausa(not self.imp.get("attivo", True))
            if self.claude is not None and hasattr(self.claude, "imposta_overlay"):
                self.claude.imposta_overlay(self.overlay.env())
        else:
            self.overlay.ferma()
            if self.claude is not None and hasattr(self.claude, "imposta_overlay"):
                self.claude.imposta_overlay({})

    def _stato_schermo(self, attivo: bool, didascalia: str = "", modalita: str = "pilota"):
        if hasattr(self, "overlay") and self.imp.get("sovrimpressione", True):
            self.overlay.imposta_attivo(attivo, didascalia, modalita)

    def _contesto_richiesta(self):
        """Note brevi aggiunte a ogni richiesta: il visore e le lezioni imparate da quando la voce è partita (quelle
        di prima sono già nel suo prompt)."""
        nota = (" [l'utente indossa il visore Quest: per mostrare cartelle, foto, video e finestre usa gli strumenti "
                "visore_*]") if self.visori else ""
        nuove = self.lezioni.nuove_per_contesto() if self.imp.get("lezioni", True) else ""
        nota += consapevolezza.nota_stato(getattr(self, "richiesta", ""), self.imp)
        return nota + (f" [lezioni appena imparate: {nuove}]" if nuove else "")

    def _per_jarvis(self, testo):
        """Una frase di seguito (senza «Hey Jarvis») era per Jarvis? Modello veloce: Gemini se c'è, se no il leggero."""
        def chiedi(sistema, domanda):
            if not self.online_permesso():
                return None
            if gemini.pronto(self.imp):
                return gemini.frase(sistema, domanda, self.imp, max_token=5, attesa=5)
            return self._leggero(sistema, domanda, attesa=8, max_token=5)
        t0 = time.time()
        scambi = []
        if hasattr(self, "claude") and getattr(self.claude, "_scambi", None):
            scambi = [f"{chi}: {fr[:80]}" for chi, fr in self.claude._scambi[-3:]]
        ctx = {
            "parlante": getattr(self, "ultimo_parlante", "") or "sconosciuto",
            "finestra": chi_parla.finestra_attiva_info(),
            "maverick": ("acceso (turbo)" if self.imp.get("turbo") else "acceso")
                        if self.imp.get("pilota_attivo", True) else "spento",
            "ultimi_scambi": scambi,
        }
        try:
            from . import contesto_attivo as _ctx_att
            righe_ctx = _ctx_att.righe()
            if righe_ctx:
                ctx["contesto_attivo"] = " | ".join(righe_ctx)
        except Exception:
            pass
        esito = chi_parla.per_jarvis(testo, getattr(self, "ultimo_detto", ""), chiedi, contesto=ctx)
        if time.time() - t0 > 0.05:
            log(f"contesto: {'per Jarvis' if esito else 'non per Jarvis'} ({time.time() - t0:.1f}s)")
        return esito

    def _leggero(self, sistema, testo, attesa=40, max_token=400):
        """Un lavoro leggero (fatti, lezioni, riassunti): Muse Ember, oppure Gemini Flash se voce=gemini, se no Haiku."""
        if self.imp.get("muse_leggeri", True) and muse.pronto(self.imp):
            r = muse.frase(sistema, testo, self.imp, max_token=max_token, attesa=attesa)
            if r:
                return r
            log("muse non ha risposto, uso Haiku:", muse.ULTIMO_ERRORE[0][:120])
        if self.imp.get("modello_voce") == "gemini" and gemini.pronto(self.imp):
            r = gemini.frase(sistema, testo, self.imp, max_token=max_token, attesa=attesa)
            if r:
                return r
            log("gemini non ha risposto, uso Haiku:", gemini.ULTIMO_ERRORE[0][:120])
        return self._haiku(sistema, testo, attesa)

    def _preavvia(self, esecutore=True):
        """Voce ed esecutore avviati in sottofondo prima della domanda: nessun messaggio, quindi zero token."""
        c = self.claude
        if c is None or getattr(c, "locale", False) or not hasattr(c, "prepara") \
                or not self.imp.get("preavvio", True) or not self.online_permesso():
            return
        threading.Thread(target=c.prepara, kwargs={"esecutore": esecutore}, daemon=True, name="preavvio").start()

    def _di_esito(self, esito, detto=False):
        """L'esito breve dell'esecutore, detto subito (vedi Cervello._diretto). False: lo racconta la voce.
        detto=True: l'ha già detto Gemini Live con la sua voce, qui si chiude solo il turno (niente sintesi)."""
        if self.scarta or (not detto and not self.imp.get("esito_diretto", True)):
            return False
        frasi = Frasi()
        parti = frasi.aggiungi(esito) + frasi.fine()
        if not parti:
            return False
        # il compito è di questo turno e la conferma della voce ("Ci provo, scrivo il testo") è ancora in coda: con
        # l'esito pronto non serve più (provato il 2026-12-16: conferma detta 1 s DOPO la fine del pilota)
        if getattr(self.claude, "t_compito", 0.0) >= self.inizio_turno:
            self._butta_frasi_in_coda("esito pronto: la conferma ancora non detta si salta")
        self.evento(jarvis=" ".join(parti), fine=True)
        for f in ([] if detto else parti):
            self.da_dire.put(f)
        self.da_dire.put(None)
        if not self.claude.lavora_in_sottofondo():
            self.memoria.dopo_il_turno(self.richiesta, esito)
            self.lezioni.dopo_il_turno(self.richiesta, esito)
            self.diario.dopo_il_turno(self.richiesta, esito)
        return True

    def _audio_pilota(self, pcm):
        """Audio nativo di Gemini Live (PCM 24 kHz, la frequenza delle casse) suonato man mano che arriva, invece di
        aspettare la fine del turno e rifare la voce con la sintesi (2,5-4 s in meno a risposta). Non mentre l'utente
        parla o c'è una domanda aperta. True se accodato."""
        if not self.imp.get("audio_live", True) or self.conferma or self.stato == "ascolto":
            return False
        return bool(self.uscita.accoda(pcm))

    def _interruzione_pilota(self):
        """Gemini Live ha smesso di parlare (interrotto da una correzione): via l'audio già in coda."""
        self.uscita.taci()
        self.uscita.riprendi()

    def _riassumi_per_voce(self, testo):
        """Riassunto della conversazione per la voce che riparte: il modello locale se è già acceso (zero token),
        se no niente (Cervello usa gli ultimi scambi accorciati)."""
        # il worker locale solo in emergenza (2026-12-12): fuori serve ai lavori di codice delegati, non a Jarvis
        if self.in_gioco or not (self.emergenza.attiva and not self.emergenza.muse and llm_locale.attivo()):
            if self.imp.get("muse_leggeri", True) and muse.pronto(self.imp):
                return muse.frase("Riassumi in italiano, in massimo 4 frasi brevi, di cosa parlavano l'utente e "
                                  "Jarvis e cosa è rimasto in sospeso. Solo il riassunto.", testo, self.imp,
                                  max_token=200, attesa=30)
            if self.imp.get("modello_voce") == "gemini" and gemini.pronto(self.imp):
                return gemini.frase("Riassumi in italiano, in massimo 4 frasi brevi, di cosa parlavano l'utente e "
                                    "Jarvis e cosa è rimasto in sospeso. Solo il riassunto.", testo, self.imp,
                                    max_token=200, attesa=30)
            return None
        return llm_locale.frase("Riassumi in italiano, in massimo 4 frasi brevi, di cosa parlavano l'utente e "
                                "Jarvis e cosa è rimasto in sospeso. Solo il riassunto.", testo, max_token=200,
                                attesa=30, una_riga=False)

    def _butta_frasi_in_coda(self, motivo):
        """Butta le frasi non ancora dette (in coda o già sintetizzate), senza fermare quella che sta suonando."""
        with self.da_dire.mutex, self.pronte.mutex:   # solo i segni di fine turno (None): niente da buttare
            vere = any(x is not None for x in list(self.da_dire.queue) + list(self.pronte.queue))
        if not vere:
            return False
        self.gen_voce += 1
        self._svuota(self.da_dire)
        self._svuota(self.pronte)
        log(motivo)
        return True

    def di_subito(self, testo):
        """Una frase di servizio (es. cambio di cervello), detta anche se Jarvis era a riposo."""
        self.uscita.riprendi()
        self.evento(jarvis=testo)
        self.da_dire.put(testo)
        self.da_dire.put(None)

    def di(self, testo):
        self.evento(jarvis=testo)
        self.da_dire.put(testo)
        self.da_dire.put(None)

    def ciclo_voce(self):
        """Dice le frasi in ordine; prepara la sintesi della successiva mentre suona quella corrente."""
        pronte = self.pronte

        def sintetizza():
            while True:
                f = self.da_dire.get()
                gen = self.gen_voce
                if f is None:
                    pronte.put(None)
                    continue
                pcm = self._sintetizza(f)
                if gen == self.gen_voce:  # nel frattempo è stato interrotto: la frase non si dice
                    pronte.put((f, pcm, gen))
        threading.Thread(target=sintetizza, daemon=True, name="sintesi").start()
        while True:
            voce = pronte.get()
            if voce is not None and voce[2] != self.gen_voce:
                continue
            if voce is None:
                if not self.claude.occupato and self.stato in ("parlo", "lavoro", "penso"):
                    self.imposta_stato("seguito" if self.imp["seguito"] else "riposo")
                    self.evento(sottofondo=self.claude.lavora_in_sottofondo())
                continue
            if self.uscita.interrotta.is_set():
                continue  # frase vecchia di prima dell'interruzione
            if isinstance(voce[0], Aggiornamento) and not (self.claude.occupato or self.claude.lavora_in_sottofondo()):
                log("aggiornamento non detto: il lavoro è già finito")
                continue
            if self.solo_remoto:
                log("detto (solo al telefono/orologio):", voce[0])
                continue   # la risposta l'ha già letta il telefono o l'orologio
            # stai ancora parlando (hai ripreso dopo una pausa): la risposta aspetta, così non ti parla sopra e il
            # pezzo nuovo arriva a Claude intero (vedi "continua a parlare" in ciclo_richieste). Al massimo 8 s.
            limite = time.time() + 8
            while getattr(self, "utente_parla", False) and time.time() < limite and voce[2] == self.gen_voce:
                time.sleep(0.05)
            if voce[2] != self.gen_voce:
                continue
            if self.stato in ("lavoro", "penso", "riposo", "seguito"):
                self.imposta_stato("parlo")
            # una domanda in qualunque frase della risposta, non solo nell'ultima ("Come glielo mando? ... Se hai
            # più di una Elena, dimmi anche quale."): si aspetta la tua risposta più a lungo
            if "?" in voce[0]:
                self.domanda = True
            log("detto:", voce[0])
            self.ultimo_detto = voce[0]
            self.uscita.riproduci(voce[1])
            self.fine_parlato = time.time()
            if self.claude.occupato and self.stato == "parlo":
                self.imposta_stato("lavoro")

    def _sintetizza(self, frase):
        """PCM della frase: edge-tts (online) o Piper (sul PC: emergenza, modalità privata, edge-tts giù). Le frasi
        brevi si tengono pronte (idea da DesktopJarvis): "Procedo." parte senza aspettare la sintesi."""
        online = (not self.emergenza.attiva or self.emergenza.muse) and self.online_permesso()
        chiave = (frase, self.imp.get("voce"), self.imp.get("velocita"), self.imp.get("tono"), online)
        if len(frase) <= 60 and chiave in self.voce_pronta:
            return self.voce_pronta[chiave]
        pcm = None
        if online:
            # 2026-12-12: se Diego non risponde si riprova, poi la riserva è maschile (Cosimo di Windows), mai
            # Paola: l'utente non vuole sentire la voce cambiare in una femminile.
            for tentativo, attesa in enumerate((12, 8)):
                try:
                    pcm = self.tts.pcm(frase, attesa=attesa)
                    break
                except Exception as e:
                    log(f"sintesi vocale online non riuscita (tentativo {tentativo + 1}):", repr(e)[:120])
            if pcm is None:
                try:
                    pcm = self.tts_riserva.pcm(frase)
                    chiave = chiave[:4] + ("cosimo",)
                    log("frase detta con la voce di riserva maschile (Cosimo)")
                except Exception as e:
                    log("voce di riserva maschile non riuscita:", repr(e)[:120])
                    return audio.suono("errore")
        if pcm is None:
            try:
                pcm = self.tts_locale.pcm(frase)
            except Exception as e:
                log("sintesi vocale locale non riuscita:", repr(e))
                return audio.suono("errore")
        if len(frase) <= 60 and pcm:
            if len(self.voce_pronta) > 80:
                self.voce_pronta.pop(next(iter(self.voce_pronta)))
            self.voce_pronta[chiave] = pcm
        return pcm

    def prepara_frasi(self):
        for f in FRASI_PRONTE:
            try:
                self._sintetizza(f)
            except Exception as e:
                log("frase pronta non preparata:", repr(e)[:120])
                return

    # ------------------------------------------------------------ avvisi di temperatura
    def ciclo_temperature(self):
        """Ogni 10 s i dati del pannello: se processore o scheda video restano sopra soglia per 30 s, Jarvis lo dice
        (una volta ogni 15 minuti). Idea da jarvis-fr; i sensori sono quelli che il pannello legge già."""
        while True:
            time.sleep(10)
            if not self.imp.get("avvisi_temperatura", True) or self.stato == "spento":
                continue
            d = stato_pannello()
            if d:
                self.controlla_temperature(d)

    def controlla_temperature(self, d, adesso=None):
        adesso = adesso or time.time()
        for parte, soglia in (("cpu", self.imp.get("soglia_cpu", 90)), ("gpu", self.imp.get("soglia_gpu", 85))):
            temp = (d.get(parte) or {}).get("temp")
            self.caldo[parte] = self.caldo[parte] + 1 if temp and temp >= soglia else 0
            if self.caldo[parte] >= 3 and adesso - self.caldo["avvisato"] > 15 * 60:
                self.caldo["avvisato"] = adesso
                nome = "il processore" if parte == "cpu" else "la scheda video"
                log("temperatura alta:", parte, temp)
                self.evento(avviso=f"{nome} a {temp:.0f} °C")
                self.di_subito(f"Occhio: {nome} è a {temp:.0f} gradi da più di mezzo minuto.")

    # ------------------------------------------------------------ conferme (dalla guardia)
    def chiedi_conferma(self, descrizione, attesa=45, impronta="", sempre_ok=False, alto=False):
        # una per volta: due richieste insieme (esecutore e un'altra sessione) si sovrascriverebbero
        if not self.blocco_domande.acquire(timeout=attesa + 30):
            log("conferma scartata: un'altra è in corso da troppo", descrizione)
            return False
        try:
            return self._chiedi_conferma(descrizione, attesa, impronta, sempre_ok, alto)
        finally:
            self.blocco_domande.release()

    def chiedi_risposta(self, domanda, opzioni=(), attesa=120):
        """Per le altre sessioni di Claude Code (jarvis_mcp.py): fa una domanda a voce e restituisce la risposta
        detta (o l'opzione toccata sul tablet o sul Quest). Stringa vuota se non risponde."""
        if not self.blocco_domande.acquire(timeout=attesa):
            return ""
        try:
            opzioni = [str(o)[:60] for o in list(opzioni)[:4]]
            c = {"id": secrets.token_hex(4), "descrizione": domanda[:300], "esito": threading.Event(), "ok": False,
                 "domanda": True, "opzioni": opzioni, "testo": "", "sempre": False, "sempre_ok": False,
                 "alto": False}
            c["pubblico"] = {"id": c["id"], "descrizione": c["descrizione"], "domanda": True, "opzioni": opzioni,
                             "scade": time.time() + attesa}
            self.conferma = c
            self.evento(conferma=c["pubblico"])
            self.uscita.riprendi()
            self.da_dire.put(domanda + (" Puoi dire: " + ", ".join(opzioni) + "." if opzioni else ""))
            threading.Thread(target=self._ascolta_conferma_dopo_domanda, args=(c,), daemon=True).start()
            c["esito"].wait(attesa)
            self.conferma = None
            self.evento(conferma=None)
            self._fine_conferma()
            log("domanda", domanda[:120], "->", c["testo"])
            return c["testo"]
        finally:
            self.blocco_domande.release()

    def _chiedi_conferma(self, descrizione, attesa=45, impronta="", sempre_ok=False, alto=False):
        ricordata = self.permessi.decisione(impronta, sempre_ok)
        if ricordata is not None:
            log("conferma", descrizione, "->", ricordata, "(decisione ricordata)")
            self.evento(azione=("Permesso già dato: " if ricordata else "Vietato per sempre: ") + descrizione[:120])
            if ricordata:
                self.da_dire.put(f"Vado: {descrizione.split(':')[0]} me l'avevi già permesso.")
            return ricordata
        if self.solo_remoto:
            attesa = max(attesa, 90)   # da telefono/orologio si risponde più lentamente (anche il conto alla rovescia)
        c = {"id": secrets.token_hex(4), "descrizione": descrizione, "esito": threading.Event(), "ok": False,
             "sempre": False, "sempre_ok": bool(sempre_ok and impronta),
             "alto": bool(alto and self.imp.get("conferma_alta", "tocco") == "tocco")}
        c["pubblico"] = {"id": c["id"], "descrizione": descrizione, "sempre_ok": c["sempre_ok"], "alto": c["alto"],
                         "scade": time.time() + attesa}
        self.conferma = c
        self.evento(conferma=c["pubblico"])
        if hasattr(self, "overlay") and self.imp.get("sovrimpressione", True):
            self.overlay.imposta_conferma(c["id"], descrizione, alto=c["alto"], attesa=attesa)
        self.uscita.riprendi()
        # a voce solo cosa (senza il comando: illeggibile), il dettaglio è sul pannello. Il "sì, sempre" si
        # suggerisce una volta per avvio di Jarvis, solo dove vale
        suggerimento = ""
        if c["sempre_ok"] and not getattr(self, "_suggerito_sempre", False):
            self._suggerito_sempre = True
            suggerimento = " Se vuoi puoi dire anche sì, sempre."
        if c["alto"]:
            # un "sì" detto da una TV o da un'altra persona non deve bastare (idea da jarvis-desktop, jarvis-fr)
            self.da_dire.put(f"Devo {descrizione.split(':')[0]}. È un'azione delicata: per farla "
                             + ("tocca Sì sul telefono o sull'orologio" if self.solo_remoto else "tocca Sì sul tablet o clicca Conferma sullo schermo")
                             + ". A voce posso solo annullarla.")
        else:
            self.da_dire.put(f"Devo {descrizione.split(':')[0]}. Confermi?{suggerimento}")
        # si ascolta appena finita la domanda
        threading.Thread(target=self._ascolta_conferma_dopo_domanda, args=(c,), daemon=True).start()
        c["esito"].wait(attesa)
        if hasattr(self, "overlay") and self.imp.get("sovrimpressione", True):
            self.overlay.imposta_conferma(None)
        self.conferma = None
        self.evento(conferma=None)
        self._fine_conferma()
        log("conferma", descrizione, "->", c["ok"], "(per sempre)" if c["sempre"] else "")
        if c["sempre"]:
            self.permessi.ricorda(impronta, c["ok"], descrizione, c["sempre_ok"])
        return c["ok"]

    def _ascolta_conferma_dopo_domanda(self, c):
        time.sleep(0.3)
        while self.uscita.parla or not self.da_dire.empty():
            time.sleep(0.1)
        if self.conferma is c:
            self.imposta_stato("conferma")

    def _capisci_conferma(self, pcm):
        testo = self.stt.trascrivi(pcm)
        self.evento(utente=testo)
        ok, sempre = risposta_conferma(testo) if testo else (None, False)
        self._risposta_conferma(ok, testo, sempre)

    def _risposta_conferma(self, ok, testo="", sempre=False):
        c = self.conferma
        if not c:
            return
        if c.get("domanda"):
            if not testo:      # silenzio: si aspetta ancora (scade con l'attesa della domanda)
                threading.Thread(target=self._ascolta_conferma_dopo_domanda, args=(c,), daemon=True).start()
                return
            c["testo"], c["ok"] = testo, True
            self.imposta_stato("lavoro")
            self.da_dire.put("Ricevuto.")
            c["esito"].set()
            return
        if c.get("alto") and ok:
            self.da_dire.put("Per questa serve il tocco sul tablet.")
            threading.Thread(target=self._ascolta_conferma_dopo_domanda, args=(c,), daemon=True).start()
            return
        if ok is None and testo and not c.get("richiesto"):
            c["richiesto"] = True
            self.da_dire.put("Non ho capito: sì o no?")
            threading.Thread(target=self._ascolta_conferma_dopo_domanda, args=(c,), daemon=True).start()
            return
        c["ok"] = bool(ok)
        c["sempre"] = bool(sempre and (c["sempre_ok"] or not ok))   # "no, mai" vale sempre; "sì, sempre" non per tutto
        self.imposta_stato("lavoro")
        if c["sempre"] and ok:
            frase = "Procedo, e d'ora in poi questo lo faccio senza chiedertelo."
        elif c["sempre"]:
            frase = "D'accordo: questo non lo faccio, e non te lo chiederò più."
        elif sempre and ok:
            frase = "Procedo. Per questo però continuerò a chiederti ogni volta."
        else:
            frase = "Procedo." if ok else "D'accordo, lascio stare."
        self.da_dire.put(frase)
        c["esito"].set()

    def risposta_gesto(self, si):
        """Pollice su o giù davanti al tablet (server/gesti.py): "sì"/"no" alla conferma o alla domanda in corso,
        oppure, se Jarvis ha appena fatto una domanda a voce, "ok"/"no" come se l'avessi detto. Le azioni delicate
        (conferma "alta") restano al tocco sul tablet, come a voce."""
        c = self.conferma
        if c:
            if c.get("domanda"):
                self.conferma_dal_pannello(c["id"], si, testo="ok" if si else "no")
                self.da_dire.put("Ricevuto.")
            else:
                self._risposta_conferma(si, "sì (gesto)" if si else "no (gesto)")
            log("gesto: risposta", "sì" if si else "no", "a", c["descrizione"][:80])
            return {"ok": True, "a": "conferma"}
        if self.domanda and time.time() - self.fine_parlato < 120:
            self.domanda = False
            log("gesto: risposta", "ok" if si else "no", "alla domanda di Jarvis")
            self.evento(utente="👍 ok" if si else "👎 no")
            self.scrivi("ok" if si else "no")
            return {"ok": True, "a": "domanda"}
        return {"ok": False, "a": None}

    def conferma_dal_pannello(self, id_, ok, sempre=False, testo=None):
        c = self.conferma
        if c and c["id"] == id_ and c.get("domanda"):
            c["testo"], c["ok"] = str(testo or ("sì" if ok else "no"))[:300], True
            c["esito"].set()
            return
        if c and c["id"] == id_:
            c["ok"] = bool(ok)
            c["sempre"] = bool(sempre and (c["sempre_ok"] or not ok))
            self.imposta_stato("lavoro")
            c["esito"].set()

    # ------------------------------------------------------------ comandi dal pannello
    def scrivi(self, testo):
        self.uscita.riprendi()
        self.richieste.put(("testo", testo))

    def novita(self, dopo):
        """Messaggi di Jarvis e dell'utente dopo l'evento `dopo` (testi completi, non i pezzi)."""
        with self.cond:
            eventi = [(n, e) for n, e in self.eventi if n > dopo]
            ultimo = self.n_evento
        messaggi, pezzi = [], []
        inizio_pezzi = None
        for n, e in eventi:
            if e.get("utente"):
                messaggi.append({"chi": "utente", "testo": e["utente"]})
            if e.get("jarvis_pezzo"):
                if not pezzi:
                    inizio_pezzi = n
                pezzi.append(e["jarvis_pezzo"])
            if e.get("jarvis"):
                messaggi.append({"chi": "jarvis", "testo": e["jarvis"]})
                pezzi, inizio_pezzi = [], None
            elif e.get("fine") and pezzi:
                messaggi.append({"chi": "jarvis", "testo": "".join(pezzi).strip()})
                pezzi, inizio_pezzi = [], None
            if e.get("azione"):
                messaggi.append({"chi": "azione", "testo": e["azione"]})
        if pezzi and inizio_pezzi is not None:
            # una risposta ancora a metà: non si consuma, la prossima richiesta la riceve intera
            ultimo = inizio_pezzi - 1
        return {"ultimo": ultimo, "messaggi": messaggi, "stato": self.stato,
                "lavoro": self.claude.lavora_in_sottofondo(), "emergenza": self.emergenza.attiva,
                "conferma": conferma_remota(self.conferma)}

    def chiedi_e_aspetta(self, testo, attesa=30, parla_a_casa=False):
        """Per Apple Watch, iPhone e Comandi Rapidi: manda la richiesta e aspetta la prima risposta della voce (di
        solito pochi secondi; un lavoro lungo continua e il suo esito si legge poi con /jarvis/eventi).
        - Se c'è una conferma in attesa e il testo è un sì o un no, è la risposta alla conferma.
        - Se durante l'attesa Jarvis chiede una conferma, la domanda torna subito come risposta.
        - Senza parla_a_casa, le risposte non si leggono dal tablet (sei fuori: a casa nessuno ascolta)."""
        self.solo_remoto = not parla_a_casa
        c = self.conferma
        if c and c.get("domanda"):
            # una domanda aperta (jarvis_mcp): qualunque cosa scrivi o detti è la risposta
            self.evento(utente=testo)
            self.conferma_dal_pannello(c["id"], True, testo=testo)
            return {"risposta": "Ricevuto.", "ultimo": self.n_evento,
                    "lavoro": self.claude.lavora_in_sottofondo(), "conferma": None}
        if c:
            ok, sempre = risposta_conferma(testo)
            if ok and c.get("alto"):
                # come a voce: un'azione delicata si conferma solo col tocco su Sì
                return {"risposta": "Per questa serve il tocco su Sì.", "ultimo": self.n_evento,
                        "lavoro": self.claude.lavora_in_sottofondo(), "conferma": conferma_remota(c)}
            if ok is not None:
                self.evento(utente=testo)
                self.conferma_dal_pannello(c["id"], ok, sempre=sempre)
                return {"risposta": "Ok, procedo." if ok else "D'accordo, lascio stare.", "ultimo": self.n_evento,
                        "lavoro": self.claude.lavora_in_sottofondo(), "conferma": None}
        with self.cond:
            inizio = self.n_evento
        self.scrivi(testo)
        limite = time.time() + attesa
        pezzi, risposta = [], ""
        visto = inizio
        while time.time() < limite and not risposta:
            with self.cond:
                self.cond.wait(timeout=1)
                nuovi = [(n, e) for n, e in self.eventi if n > visto]
            for n, e in nuovi:
                visto = n
                if e.get("jarvis_pezzo"):
                    pezzi.append(e["jarvis_pezzo"])
                if e.get("jarvis"):
                    risposta = e["jarvis"]
                elif e.get("fine") and pezzi:
                    risposta = "".join(pezzi).strip()
                if e.get("conferma"):
                    risposta = frase_conferma(e["conferma"])
        return {"risposta": risposta or "".join(pezzi).strip(), "ultimo": visto,
                "lavoro": self.claude.lavora_in_sottofondo(),
                "conferma": conferma_remota(self.conferma)}

    def sistemi(self):
        """Per il pannello "Sistemi" di iPhone e Apple Watch: stato di Jarvis e del PC (gli stessi dati del rapporto
        alla Iron Man) in una sola chiamata, senza far parlare nessuno a casa."""
        pc = stato_pannello()
        return {"stato": self.stato, "lavoro": self.claude.lavora_in_sottofondo(),
                "emergenza": self.emergenza.attiva, "privata": bool(self.imp.get("privata")),
                "quota": self.quota.stato(),
                "gioco": self.in_gioco, "azione": self.ultima_azione,
                "allarme": getattr(self, "allarme", None) or {"attiva": False, "armata": False},
                "ultron": bool(getattr(self, "ultron_attiva", False)),
                "promemoria": self.promemoria.elenco()[:5],
                "pc": pc, "rapporto": frase_rapporto(pc),
                "conferma": conferma_remota(self.conferma)}

    def tocca(self):
        self._attivato()

    def nuova_conversazione(self):
        self.claude.nuova_conversazione()
        self.evento(nuova=True)

    def prova_voce(self):
        self.uscita.riprendi()
        self.di("Eccomi. Tutto acceso e funzionante, dimmi pure.")

    def prova_adesso(self, attesa=2.5):
        """«Prova adesso» della Configurazione guidata, su un PC appena installato: il microfono manda suono, la sfera
        compare in alto sullo schermo principale, una lettura dello schermo innocua (solo le misure, l'immagine non va
        da nessuna parte) e la voce. Restituisce {voce: {ok, testo}} per la pagina."""
        esiti = {}
        livelli = []
        fine = time.monotonic() + attesa
        while time.monotonic() < fine:                  # il microfono: blocchi che arrivano e un livello
            livelli.append(float(getattr(self, "livello", 0.0) or 0.0))
            time.sleep(0.1)
        ultimo = getattr(self, "ultimo_blocco_mic", 0.0)
        arriva = bool(ultimo and time.time() - ultimo < 2)
        esiti["microfono"] = {"ok": arriva, "testo": (
            ("arriva suono" + (" (parla per vedere il livello salire)" if max(livelli or [0]) < 0.05 else ""))
            if arriva else f"nessun suono dal microfono «{self.imp.get('microfono', 'pc')}»: controlla la scelta")}
        sfera = False
        if hasattr(self, "overlay") and self.imp.get("sovrimpressione", True):
            sfera = self.overlay.avvia()
            if sfera:
                self.overlay.imposta_presenza("ascolto")
                threading.Timer(4.0, lambda: self.overlay.imposta_presenza(
                    {"ascolto": "ascolto", "seguito": "seguito"}.get(self.stato, ""))).start()
        esiti["sfera"] = {"ok": sfera, "testo": "in alto al centro dello schermo principale" if sfera else
                          ("spenta nelle impostazioni" if not self.imp.get("sovrimpressione", True)
                           else "non partita (solo Windows)")}
        try:
            import mss
            with mss.mss() as m:
                mon = m.monitors[1]
                m.grab({"left": mon["left"], "top": mon["top"], "width": 64, "height": 64})
            esiti["schermo"] = {"ok": True, "testo": f"schermo principale {mon['width']}x{mon['height']} leggibile"}
        except Exception as e:
            esiti["schermo"] = {"ok": False, "testo": f"lettura dello schermo non riuscita: {e}"[:160]}
        self.prova_voce()
        esiti["voce"] = {"ok": True, "testo": "dovresti sentire «Eccomi»"}
        return esiti

    def avvia(self):
        self._applica()
        threading.Thread(target=self._guardia_audio, daemon=True, name="guardia-audio").start()
        for nome in ("ciclo_ascolto", "ciclo_richieste", "ciclo_voce", "ciclo_aggiornamenti", "ciclo_consegna",
                     "ciclo_gpu", "ciclo_emergenza", "ciclo_quota", "ciclo_temperature", "ciclo_ultron"):
            threading.Thread(target=self._protetto, args=(getattr(self, nome),), daemon=True, name=nome).start()
        threading.Thread(target=self._protetto, args=(self.promemoria.ciclo,), daemon=True, name="promemoria").start()
        threading.Thread(target=self.prepara_frasi, daemon=True, name="frasi-pronte").start()
        threading.Thread(target=self._prepara_stt, daemon=True).start()
        threading.Thread(target=self._chiedi_stato_sentinella, daemon=True, name="stato-sentinella").start()

    def _chiedi_stato_sentinella(self):
        """All'avvio di Jarvis la sentinella (e Ultron) può essere già attiva: lo stato lo sa il pannello."""
        time.sleep(3)
        t = (stato_sentinella() or {}).get("tablet") or {}
        self.stato_sentinella({"attiva": t.get("attiva"), "armata": t.get("armata")})
        u = leggi_pannello("/api/ultron")
        if u:
            self.imposta_ultron(bool(u.get("attiva")))

    def _protetto(self, f):
        while True:
            try:
                f()
            except Exception:
                log("errore in", f.__name__, traceback.format_exc())
                time.sleep(2)


# ---------------------------------------------------------------- server HTTP per il tablet

def conferma_remota(c):
    """La conferma (o domanda) in attesa come la vedono iPhone, Apple Watch e Comandi Rapidi: id e descrizione, più
    quello che serve per i pulsanti (domanda con opzioni, "sì, sempre", azione delicata) e i secondi rimasti."""
    if not c:
        return None
    v = {"id": c["id"], "descrizione": c["descrizione"]}
    pubblico = c.get("pubblico") or {}
    for k in ("domanda", "opzioni", "sempre_ok", "alto"):
        if pubblico.get(k):
            v[k] = pubblico[k]
    if pubblico.get("scade"):
        v["restano"] = max(0, round(pubblico["scade"] - time.time()))
    return v


def frase_conferma(pubblico):
    """La frase che arriva al telefono quando Jarvis chiede una conferma o fa una domanda."""
    if pubblico.get("domanda"):
        opzioni = pubblico.get("opzioni") or []
        return pubblico["descrizione"] + (" Puoi dire: " + ", ".join(opzioni) + "." if opzioni else "")
    cosa = pubblico["descrizione"].split(":")[0]
    if pubblico.get("alto"):
        return f"Devo {cosa}. È un'azione delicata: tocca Sì per farla."
    return f"Devo {cosa}. Confermi?"


def stato_pannello():
    """I dati che il pannello legge ogni secondo (FPS, carico e temperature di CPU e GPU), o None."""
    import urllib.request
    tablet, _pc = token_pannello()
    try:
        r = urllib.request.Request("http://127.0.0.1:47800/api/stato", headers={"X-Token": tablet})
        with urllib.request.urlopen(r, timeout=3) as risposta:
            return json.loads(risposta.read())
    except (OSError, ValueError):
        return None


def frase_rapporto(d):
    """Il rapporto di stato da dire, dai dati di /api/stato del pannello (None se il pannello non risponde)."""
    if not d:
        return "Non ricevo i dati del pannello: il rapporto non posso fartelo."
    cpu, gpu, ram = d.get("cpu") or {}, d.get("gpu") or {}, d.get("ram") or {}
    fps = (d.get("fps") or {}).get("ora")

    def n(v):
        return None if v is None else int(round(float(v)))

    caldi = []
    if (n(cpu.get("temp")) or 0) >= 85:
        caldi.append(("processore", "caldo"))
    if (n(gpu.get("temp")) or 0) >= 83:
        caldi.append(("scheda video", "calda"))
    if len(caldi) == 2:
        pezzi = ["Attenzione: processore e scheda video molto caldi."]
    elif caldi:
        pezzi = [f"Attenzione: {caldi[0][0]} molto {caldi[0][1]}."]
    else:
        pezzi = ["Tutti i sistemi operativi."]
    for nome, x in (("Processore", cpu), ("Scheda video", gpu)):
        carico, temp = n(x.get("carico")), n(x.get("temp"))
        parti = ([f"{carico} per cento"] if carico is not None else []) + ([f"{temp} gradi"] if temp is not None else [])
        if parti:
            pezzi.append(f"{nome}: {', '.join(parti)}.")
    if ram.get("usata") and ram.get("totale"):
        pezzi.append(f"Memoria: {round(ram['usata'] / 1024)} giga su {round(ram['totale'] / 1024)}.")
    if fps:
        pezzi.append(f"Gioco a {n(fps)} fotogrammi al secondo.")
    return " ".join(pezzi)


def api_pannello(percorso, corpo):
    """POST al pannello sul PC (127.0.0.1:47800) con la chiave del tablet. None se non risponde."""
    import urllib.request
    tablet, _pc = token_pannello()
    r = urllib.request.Request("http://127.0.0.1:47800" + percorso, method="POST",
                               data=json.dumps(corpo).encode("utf-8"),
                               headers={"X-Token": tablet, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=5) as risposta:
            return json.loads(risposta.read())
    except (OSError, ValueError):
        return None


def leggi_pannello(percorso):
    """GET al pannello sul PC con la chiave del tablet: il JSON, o None."""
    import urllib.request
    tablet, _pc = token_pannello()
    try:
        r = urllib.request.Request("http://127.0.0.1:47800" + percorso, headers={"X-Token": tablet})
        with urllib.request.urlopen(r, timeout=5) as risposta:
            return json.loads(risposta.read())
    except (OSError, ValueError):
        return None


def fotogramma_ultron():
    """L'ultimo fotogramma della telecamera del tablet (Ultron), dritto e ridotto, o None. Resta sul PC."""
    import io
    import urllib.request
    tablet, _pc = token_pannello()
    try:
        r = urllib.request.Request("http://127.0.0.1:47800/api/ultron/fotogramma", headers={"X-Token": tablet})
        with urllib.request.urlopen(r, timeout=5) as risposta:
            jpeg, giro = risposta.read(), int(risposta.headers.get("X-Rotazione") or 0)
        if giro % 360:
            from PIL import Image
            im = Image.open(io.BytesIO(jpeg)).rotate(-giro, expand=True)
            out = io.BytesIO()
            im.convert("RGB").save(out, "JPEG", quality=85)
            jpeg = out.getvalue()
        return _riduci_foto(jpeg, 768)
    except (OSError, ValueError, ImportError):
        return None


def frase_per_jarvis(testo):
    """Una frase detta guardando il tablet, senza "Hey Jarvis": vale se ha almeno due parole vere (non un "ok",
    non un'invenzione di Whisper sul rumore)."""
    t = " ".join(str(testo or "").lower().split()).strip(" .,!?")
    return bool(t) and not ALLUCINAZIONI.match(t) and len(re.findall(r"\w+", t)) >= 2


def stato_sentinella():
    import urllib.request
    tablet, _pc = token_pannello()
    try:
        r = urllib.request.Request("http://127.0.0.1:47800/api/sentinella?quanti=1", headers={"X-Token": tablet})
        with urllib.request.urlopen(r, timeout=5) as risposta:
            return json.loads(risposta.read())
    except (OSError, ValueError):
        return None


def rileva_gioco():
    """Si sta giocando? Con i dati che il pannello legge ogni secondo: FPS di RivaTuner (un gioco agganciato),
    oppure una finestra a schermo intero con la scheda video carica, oppure la scheda video molto carica."""
    d = stato_pannello()
    if d is None:
        return schermo_intero()
    fps = (d.get("fps") or {}).get("ora")
    carico = (d.get("gpu") or {}).get("carico") or 0
    if fps and fps > 0:
        return True
    from .voce_claude import llm_locale_acceso
    if llm_locale_acceso():
        return False   # la scheda la sta usando il modello locale (worker, emergenza), non un gioco
    return (schermo_intero() and carico > 40) or carico > 70


def schermo_intero():
    """True se in primo piano c'è una finestra a schermo intero (un gioco, un video): non va disturbata."""
    import ctypes
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    if not h:
        return False
    classe = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(h, classe, 64)
    if classe.value in ("Progman", "WorkerW", "Shell_TrayWnd") or u.IsZoomed(h):
        return False  # desktop, barra, finestre solo ingrandite (i loro bordi escono dallo schermo)
    r = wt.RECT()
    u.GetWindowRect(h, ctypes.byref(r))

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
    mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(mi))
    m = mi.rcMonitor
    return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom


ATTESA_DOMANDA = 15   # secondi di ascolto, senza "Hey Jarvis", dopo una risposta che contiene una domanda


_CHIAVI = {"mtime": None, "valori": ("", "")}


def token_pannello():
    """(chiave del tablet, chiave del PC) da config.json del pannello, riletto solo quando cambia (anche dopo "Nuova
    chiave" nelle impostazioni)."""
    try:
        mtime = CONFIG_PANNELLO.stat().st_mtime_ns
        if mtime != _CHIAVI["mtime"]:
            cfg = json.loads(CONFIG_PANNELLO.read_text(encoding="utf-8"))
            _CHIAVI.update(mtime=mtime, valori=(cfg.get("token", ""), cfg.get("token_pc", "")))
        return _CHIAVI["valori"]
    except (OSError, ValueError):
        return "", ""


_SCORCIATOIE = {"mtime": None, "valori": []}


def scorciatoie_pannello():
    """Elenco delle scorciatoie da config.json del pannello, riletto solo quando cambia."""
    try:
        mtime = CONFIG_PANNELLO.stat().st_mtime_ns
        if mtime != _SCORCIATOIE["mtime"]:
            cfg = json.loads(CONFIG_PANNELLO.read_text(encoding="utf-8"))
            _SCORCIATOIE.update(mtime=mtime, valori=list(cfg.get("scorciatoie") or []))
        return _SCORCIATOIE["valori"]
    except (OSError, ValueError):
        return []


class Gestore(BaseHTTPRequestHandler):
    server_version = "Jarvis/1"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    @property
    def j(self) -> Jarvis:
        return self.server.jarvis

    def _cors(self):
        orig = origine_cors(self.headers.get("Origin"))
        if orig:
            self.send_header("Access-Control-Allow-Origin", orig)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "X-Token, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def manda_dati(self, dati, tipo, cache="no-store"):
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", cache)
        self._cors()
        self.end_headers()
        self.wfile.write(dati)

    def manda_file(self, percorso):
        """File così com'è, a pezzi se il browser chiede un intervallo (Range): i video si possono scorrere."""
        p = visore.leggibile(percorso)
        totale = p.stat().st_size
        intervallo = self.headers.get("Range") or ""
        codice, inizio, fine = calcola_range(intervallo, totale, max_blocco=4 * 2**20)
        if codice == 416:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{totale}")
            self.send_header("Content-Length", "0")
            self._cors()
            self.end_headers()
            return
        if visore.tipo_di(p.name) == "testo" and codice == 200 and totale > 0:
            fine = min(fine, 400 * 1024 - 1)   # i testi lunghi si mostrano a metà
        lunghezza = 0 if totale == 0 else (fine - inizio + 1)
        self.send_response(codice)
        self.send_header("Content-Type", visore.tipo_mime(p))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(lunghezza))
        if codice == 206:
            self.send_header("Content-Range", f"bytes {inizio}-{fine}/{totale}")
        self.send_header("Cache-Control", "private, max-age=300")
        self._cors()
        self.end_headers()
        if lunghezza == 0:
            return
        with open(p, "rb") as f:
            f.seek(inizio)
            resto = lunghezza
            while resto > 0:
                pezzo = f.read(min(256 * 1024, resto))
                if not pezzo:
                    break
                self.wfile.write(pezzo)
                resto -= len(pezzo)

    def manda(self, codice, corpo):
        dati = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        self.wfile.write(dati)

    def livello(self, q):
        """'pc' (chiave del PC, solo da loopback), 'tablet' (chiave del tablet) oppure None."""
        token = self.headers.get("X-Token") or (q.get("t") or [""])[0]
        tablet, pc = token_pannello()
        # l'indirizzo vero di chi chiama: dietro il pannello (inoltra_jarvis) client_address è sempre il PC, e la
        # chiave del PC valeva anche dalla rete
        liv = livello_token(token, self.origine(), tablet, pc)
        if liv == "tablet":
            self._chiave_tablet = token
        return liv

    def autorizzato(self, q):
        return bool(self.livello(q))

    def origine(self):
        """L'indirizzo di chi scrive: quello vero anche quando la richiesta passa dal pannello (X-Jarvis-Da, creduto
        solo se arriva dal PC stesso)."""
        ip = self.client_address[0]
        inoltrato = self.headers.get("X-Jarvis-Da")
        if inoltrato and ipaddress.ip_address(ip).is_loopback:
            return inoltrato.strip()
        return ip

    def da_casa(self):
        """True se la richiesta viene dal PC, dal tablet o dal visore (allora la risposta si dice a voce)."""
        ip = self.origine()
        try:
            return ipaddress.ip_address(ip).is_loopback or ip in self.j.di_casa
        except ValueError:
            return False

    _chiave_tablet = None
    _chiave_vista = 0.0

    def chiave_vale(self):
        """Per i collegamenti lunghi (eventi, altoparlante, microfono): False quando la chiave del tablet con cui sono
        stati aperti è stata cambiata ("Nuova chiave"). Controlla al massimo ogni 5 s."""
        if self._chiave_tablet is None:
            return True
        ora = time.monotonic()
        if ora - self._chiave_vista < 5:
            return True
        self._chiave_vista = ora
        tablet, _ = token_pannello()
        return bool(tablet) and secrets.compare_digest(self._chiave_tablet, tablet)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _controlli(self):
        if not rete_locale(self.client_address[0]):
            self.manda(403, {"errore": "solo rete locale"})
            return None
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path.startswith("/jarvis/interno/"):
            if not ipaddress.ip_address(self.client_address[0]).is_loopback or not secrets.compare_digest(
                    self.headers.get("X-Interno", ""), self.j.chiave_interna):
                self.manda(403, {"errore": "riservato alla guardia"})
                return None
            return u, q
        if not self.autorizzato(q):
            self.manda(401, {"errore": "token mancante o sbagliato"})
            return None
        return u, q

    def do_GET(self):
        r = self._controlli()
        if not r:
            return
        u, q = r
        if u.path == "/jarvis/interno/lavoro":
            return self.manda(200, self.j.claude.stato_lavoro())
        if u.path == "/jarvis/stato":
            return self.manda(200, self.j.istantanea())
        if u.path == "/jarvis/schede":
            return self.manda(200, {"schede": self.j._schede().recenti()})
        if u.path == "/jarvis/flusso":
            return self.flusso()
        if u.path == "/jarvis/dispositivi":
            try:
                return self.manda(200, audio.dispositivi())
            except Exception as e:
                return self.manda(200, {"ingressi": [], "uscite": [], "errore": str(e)})
        if u.path == "/jarvis/altoparlante":
            return self.altoparlante()
        if u.path == "/jarvis/altoparlante-visore":
            return self.altoparlante(visore=True)
        if u.path == "/jarvis/eventi":
            dopo = int((q.get("dopo") or ["0"])[0] or 0)
            return self.manda(200, self.j.novita(dopo))
        if u.path == "/jarvis/memoria":
            return self.manda(200, self.j.stato_memoria())
        if u.path == "/jarvis/schermo/diretta":
            return self.diretta(q)
        if u.path.startswith("/jarvis/file/") or u.path.startswith("/jarvis/finestre") or u.path.startswith("/jarvis/schermo/"):
            return self.visore_get(u, q)
        if u.path == "/jarvis/sistemi":
            return self.manda(200, self.j.sistemi())
        if u.path == "/jarvis/ultron":
            return self.manda(200, self.j.ultron_stato())
        if u.path == "/jarvis/conversazioni":
            return self.manda(200, {"attuale": self.j.claude.sessione, "conversazioni": self.j.claude.conversazioni()})
        return self.manda(404, {"errore": "non trovato"})

    def visore_get(self, u, q):
        """File, anteprime, finestre e schermo per il visore (web/xr.js)."""
        a = lambda k, d="": (q.get(k) or [d])[0]  # noqa: E731
        try:
            if u.path == "/jarvis/file/elenco":
                return self.manda(200, visore.elenco(a("percorso")))
            if u.path == "/jarvis/file/anteprima":
                return self.manda_dati(visore.anteprima(a("percorso"), int(a("lato", "320"))), "image/jpeg",
                                       "private, max-age=600")
            if u.path == "/jarvis/file/dati":
                return self.manda_file(a("percorso"))
            if u.path == "/jarvis/finestre":
                return self.manda(200, {"finestre": visore.finestre()})
            if u.path == "/jarvis/finestre/immagine":
                return self.manda_dati(visore.cattura_finestra(int(a("hwnd", "0")), int(a("lato", "1600"))), "image/jpeg")
            if u.path == "/jarvis/schermo/immagine":
                return self.manda_dati(visore.cattura_schermo(int(a("numero", "1")), int(a("lato", "1920"))), "image/jpeg")
        except (PermissionError, LookupError, ValueError, FileNotFoundError) as e:
            return self.manda(404, {"errore": str(e)})
        except (ConnectionError, BrokenPipeError):
            return None
        except Exception as e:
            log("visore:", traceback.format_exc()[-600:])
            return self.manda(500, {"errore": str(e)})
        return self.manda(404, {"errore": "non trovato"})

    def do_POST(self):
        r = self._controlli()
        if not r:
            return
        u, q = r
        if u.path == "/jarvis/microfono":
            return self.microfono()
        if u.path == "/jarvis/voce":
            return self.voce_intera()
        if u.path == "/jarvis/telecamera":
            return self.foto_dal_dispositivo(q)
        if u.path == "/jarvis/bacchetta/ritaglio":
            return self.ritaglio_bacchetta(q)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 64 * 1024:
                raise ValueError("richiesta troppo grande")
            d = json.loads(self.rfile.read(n) or b"{}")
            j = self.j
            if u.path == "/jarvis/interno/ferma-lavoro":
                j.claude.ferma_lavoro()
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/interno/menu":         # menu della sfera e dell'icona vicino all'orologio
                return self.manda(200, {"ok": j.azione_menu(str(d.get("azione", "")),
                                                            str(d.get("testo", "")).strip()[:2000],
                                                            str(d.get("destinazione", "esecutore")).strip()[:20])})
            if u.path == "/jarvis/interno/conferma":
                return self.manda(200, {"ok": j.chiedi_conferma(str(d.get("descrizione", ""))[:300],
                                                                impronta=str(d.get("impronta", ""))[:1000],
                                                                sempre_ok=bool(d.get("sempre_ok")),
                                                                alto=bool(d.get("alto")))})
            if u.path == "/jarvis/interno/conferma-hud":
                if not secrets.compare_digest(self.headers.get("X-Conferma-Hud", ""), j.chiave_hud):
                    return self.manda(403, {"errore": "riservato alla scheda di conferma"})
                j.conferma_dal_pannello(d.get("id"), bool(d.get("ok")), False)
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/interno/promemoria":
                from datetime import datetime
                quando = datetime.strptime(str(d.get("quando", "")).strip()[:16], "%Y-%m-%d %H:%M")
                v = j.promemoria.aggiungi(quando, str(d.get("testo", ""))[:200])
                return self.manda(200, {"ok": True, "id": v["id"]})
            if u.path == "/jarvis/promemoria-esterno":
                from datetime import datetime
                quando = datetime.strptime(str(d.get("quando", "")).strip()[:16], "%Y-%m-%d %H:%M")
                v = j.promemoria.aggiungi(quando, str(d.get("testo", ""))[:200])
                return self.manda(200, {"ok": True, "id": v["id"]})
            if u.path == "/jarvis/promemoria":
                j.promemoria.togli(int(d["togli"]) if "togli" in d else None)
                return self.manda(200, {"promemoria": j.promemoria.elenco()})
            if u.path == "/jarvis/interno/casa":     # strumento casa() della voce
                ok, dettaglio = j.comanda_casa(str(d.get("comando", ""))[:200], dire=False)
                return self.manda(200, {"ok": ok, "dettaglio": dettaglio})
            if u.path == "/jarvis/interno/alexa":    # strumenti alexa_*() della voce
                nome = str(d.get("azione", ""))
                args = {k: v for k, v in (d.get("args") or {}).items() if isinstance(v, (str, int, float))}
                ok, testo = j.alexa_locale(nome, args, dire=False)
                return self.manda(200, {"ok": ok, "testo": testo})
            if u.path == "/jarvis/interno/ricorda":
                fiducia = j.ricorda(str(d.get("fatto", ""))[:400])
                return self.manda(200, {"fiducia": fiducia})
            if u.path == "/jarvis/interno/impara":       # strumento impara() della voce
                return self.manda(200, {"fiducia": j.lezioni.aggiungi(str(d.get("lezione", ""))[:400],
                                                                      str(d.get("tipo", "preferenza")),
                                                                      lezioni.UTENTE)})
            if u.path == "/jarvis/interno/dimentica-lezione":
                return self.manda(200, {"tolta": j.lezioni.togli_id(int(d.get("numero", 0)))})
            if u.path == "/jarvis/interno/muse":         # strumento seconda_opinione() della voce
                return self.manda(200, j.seconda_opinione(str(d.get("domanda", ""))[:2000],
                                                          bool(d.get("schermo"))))
            if u.path == "/jarvis/lezioni":
                if "togli" in d:
                    j.lezioni.togli_id(int(d["togli"]))
                if d.get("azzera"):
                    j.lezioni.azzera()
                return self.manda(200, {"attive": bool(j.imp.get("lezioni", True)), "lezioni": j.lezioni.elenco()})
            if u.path == "/jarvis/muse":                 # dalle impostazioni: chiave e prova
                if "chiave" in d:
                    muse.salva_chiave(str(d.get("chiave") or "")[:300])
                prova = muse.frase("Rispondi solo: ok", "Prova", j.imp, max_token=10, attesa=30) \
                    if d.get("prova") and muse.chiave() else None
                return self.manda(200, {"chiave": bool(muse.chiave()), "pronto": muse.pronto(j.imp),
                                        "prova": prova, "errore": muse.ULTIMO_ERRORE[0] if d.get("prova") else ""})
            if u.path == "/jarvis/gemini":               # dalle impostazioni: chiave API Google Gemini e prova
                if "chiave" in d:
                    gemini.salva_chiave(str(d.get("chiave") or "")[:300])
                prova = gemini.frase("Rispondi solo: ok", "Prova", j.imp, max_token=10, attesa=30) \
                    if d.get("prova") and gemini.chiave() else None
                return self.manda(200, {"chiave": bool(gemini.chiave()), "pronto": gemini.pronto(j.imp),
                                        "prova": prova, "errore": gemini.ULTIMO_ERRORE[0] if d.get("prova") else ""})
            if u.path == "/jarvis/interno/dimentica":
                return self.manda(200, {"tolto": j.memoria.togli_id(int(d.get("numero", 0)))})
            if u.path == "/jarvis/memoria":
                if "aggiungi" in d:
                    j.ricorda(str(d["aggiungi"])[:400])
                if "togli" in d:
                    j.memoria.togli_id(int(d["togli"]))
                if d.get("azzera"):
                    j.memoria.azzera()
                if "togli_permesso" in d:
                    j.permessi.togli(str(d["togli_permesso"]))
                if d.get("azzera_permessi"):
                    j.permessi.azzera()
                if "importa" in d:
                    j.importa_memoria(str(d["importa"])[:memoria.TESTO_IMPORT])
                if "togli_diario" in d:
                    j.diario.togli_voce(int(d["togli_diario"]))
                if d.get("azzera_diario"):
                    j.diario.azzera_diario()
                if d.get("identita_indietro"):
                    j.diario.torna_indietro()
                return self.manda(200, j.stato_memoria())
            if u.path == "/jarvis/impostazioni":
                # eseguibile di Claude e cartella di lavoro: solo dal PC (chiave del PC, loopback)
                if ("claude_exe" in d or "cartella_lavoro" in d) and self.livello(q) != "pc":
                    return self.manda(403, {"errore": "impostazione riservata al PC"})
                j.cambia(d)
                return self.manda(200, j.istantanea())
            if u.path in ("/jarvis/scrivi", "/jarvis/tocca", "/jarvis/prova-voce", "/jarvis/prova-adesso",
                          "/jarvis/risposta", "/jarvis/rapporto"):
                # scritto dal telefono (o da qualunque cosa che non sia il PC, il tablet o il visore): risposta solo
                # scritta, il tablet non parla ("quando scrivo dal telefono il tablet non deve parlare", 2026-12-07)
                j.solo_remoto = not self.da_casa()
                if j.solo_remoto:
                    log("richiesta scritta da", self.origine(), "- il tablet non parla")
            if u.path == "/jarvis/scrivi":
                testo = str(d.get("testo", "")).strip()[:2000]
                if not testo:
                    raise ValueError("testo vuoto")
                dest = str(d.get("destinazione") or "").strip().lower()
                if dest in ("maverick", "esecutore", "auto"):
                    # Holo Desk, i compiti in background…: come il campo della sfera, diretti al pilota o all'esecutore
                    return self.manda(200, {"ok": bool(j.azione_menu("scrivi", testo, destinazione=dest)),
                                            "destinazione": dest})
                j.scrivi(testo)
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/chiedi":
                testo = str(d.get("testo", "")).strip()[:2000]
                if not testo:
                    raise ValueError("testo vuoto")
                attesa = max(3, min(60, int(d.get("attesa", 30))))
                # "Parla anche dal tablet a casa" dell'app per iPhone vale solo con "telefono_parla" in jarvis.json
                parla = bool(d.get("parla_a_casa", False)) and bool(j.imp.get("telefono_parla", False))
                return self.manda(200, j.chiedi_e_aspetta(testo, attesa, parla or self.da_casa()))
            if u.path == "/jarvis/interno/visore":
                return self.manda(200, j.mostra_nel_visore(d))
            if u.path == "/jarvis/interno/scheda":
                return self.manda(200, j.mostra_scheda(d))
            if u.path == "/jarvis/scheda-gioco":
                if self.livello(q) != "pc":
                    return self.manda(403, {"errore": "riservato al PC"})
                return self.manda(200, j.mostra_scheda(sessione_gioco.scheda(d)))
            if u.path == "/jarvis/scheda/chiudi":       # dal tablet o dal visore: la ✕ della scheda
                ident = d.get("id")
                return self.manda(200, {"ok": j.chiudi_scheda(int(ident) if ident is not None else None)})
            if u.path == "/jarvis/interno/guarda":
                return self.manda(200, j.guarda(str(d.get("motivo", "")), str(d.get("dispositivo", "auto"))))
            if u.path == "/jarvis/domanda/chiudi":
                return self.manda(200, {"ok": j.chiudi_domanda()})
            if u.path == "/jarvis/bacchetta/azione":
                return self.manda(200, j.azione_bacchetta(d))
            if u.path == "/jarvis/visore/sessione":
                j.imposta_visore(bool(d.get("immersivo")))
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/sentinella":
                return self.manda(200, j.sentinella_evento(d))
            if u.path == "/jarvis/sentinella/stato":
                return self.manda(200, j.stato_sentinella(d))
            if u.path == "/jarvis/ultron":             # dal pannello di Jarvis sul tablet (impostazioni)
                return self.manda(200, j.ultron_dal_pannello(bool(d.get("attiva"))))
            if u.path == "/jarvis/ultron/stato":       # dal pannello: Ultron accesa o spenta
                return self.manda(200, j.imposta_ultron(bool(d.get("attiva"))))
            if u.path == "/jarvis/ultron/vista":       # dal pannello: quello che vede la telecamera, in breve
                return self.manda(200, j.ultron_vista(d))
            if u.path == "/jarvis/interno/ambiente":   # strumento ambiente() di Claude
                return self.manda(200, {"messaggio": j.ambiente()})
            if u.path == "/jarvis/file/apri":
                try:
                    visore.apri_sul_pc(str(d.get("percorso", "")))
                except (PermissionError, OSError) as e:
                    return self.manda(403, {"errore": str(e)})
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/finestre/azione":
                try:
                    esito = visore.azione(int(d.get("hwnd") or 0), str(d.get("tipo", "")), d.get("x", 0.5), d.get("y", 0.5),
                                          int(d.get("scatti") or 0), str(d.get("testo") or ""), str(d.get("tasti") or ""))
                except LookupError as e:
                    return self.manda(404, {"errore": str(e)})
                return self.manda(200, {"ok": True, "esito": esito})
            if u.path == "/jarvis/annuncia":
                testo = str(d.get("testo", "")).strip()[:300]
                if not testo:
                    raise ValueError("testo vuoto")
                log("annuncio da un'altra sessione:", testo)
                j.di_quando_ci_sei(testo)
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/domanda":
                domanda = str(d.get("domanda", "")).strip()[:300]
                if not domanda:
                    raise ValueError("domanda vuota")
                attesa = max(10, min(600, int(d.get("attesa", 120))))
                return self.manda(200, {"risposta": j.chiedi_risposta(domanda, d.get("opzioni") or [], attesa)})
            if u.path == "/jarvis/tocca":
                j.tocca()
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/risposta":   # pollice su / giù davanti al tablet (gesti del pannello)
                return self.manda(200, j.risposta_gesto(bool(d.get("si"))))
            if u.path == "/jarvis/rapporto":   # gesto 🤟 davanti al tablet
                threading.Thread(target=j.rapporto, daemon=True).start()
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/taci":
                j.uscita.taci()
                j.claude.interrompi()
                j.imposta_stato("riposo")
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/nuova":
                j.nuova_conversazione()
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/conferma":
                j.conferma_dal_pannello(d.get("id"), d.get("ok"), bool(d.get("sempre")), d.get("testo"))
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/apri-app":
                uscita = j.claude.apri_nell_app(d.get("id") or None)
                log("conversazione aperta nell'app Claude:", uscita)
                j.evento(nuova=True)
                return self.manda(200, {"ok": True, "messaggio": uscita})
            if u.path == "/jarvis/riavvia":
                # Jarvis da amministratore non si può fermare da fuori senza privilegi: si chiude da solo con un
                # codice di errore, e l'attività pianificata (o pannello.py) lo fa ripartire con il codice nuovo
                log("riavvio richiesto")
                j.claude.ferma()
                threading.Timer(0.5, lambda: os._exit(3)).start()
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/registra-parola":
                j.registra_parola(str(d.get("etichetta", "")), d.get("secondi", 60))
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/prova-voce":
                j.prova_voce()
                return self.manda(200, {"ok": True})
            if u.path == "/jarvis/prova-adesso":
                return self.manda(200, {"ok": True, "esiti": j.prova_adesso()})
        except ValueError as e:
            return self.manda(400, {"errore": str(e)})
        except Exception as e:
            log("errore richiesta:", traceback.format_exc())
            return self.manda(500, {"errore": str(e)})
        return self.manda(404, {"errore": "non trovato"})

    def flusso(self):
        visore_qui = (parse_qs(urlparse(self.path).query).get("xr") or ["0"])[0] == "1"
        if visore_qui:
            self.j.visori += 1
            self.j.evento(visore_collegato=True)
            log("visore collegato:", self.client_address[0])
        try:
            self._flusso()
        finally:
            if visore_qui:
                self.j.visori -= 1
                log("visore scollegato")
                if not self.j.visori:
                    self.j.imposta_visore(False)

    def _flusso(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        j = self.j
        try:
            self.wfile.write(b"data: " + json.dumps({"tutto": j.istantanea()}, ensure_ascii=False).encode() + b"\n\n")
            self.wfile.flush()
            ultimo = j.n_evento
            while self.chiave_vale():
                with j.cond:
                    j.cond.wait_for(lambda: j.n_evento != ultimo, timeout=15)
                    nuovi = [e for n, e in j.eventi if n > ultimo]
                    ultimo = j.n_evento
                if not nuovi:
                    self.wfile.write(b": ping\n\n")
                for e in nuovi:
                    self.wfile.write(b"data: " + json.dumps(e, ensure_ascii=False).encode("utf-8") + b"\n\n")
                self.wfile.flush()
        except (ConnectionError, OSError):
            pass

    def altoparlante(self, visore=False):
        """Voce di Jarvis in trame (trame.py) per il tablet o, con visore=True, per lo speaker del Quest (Jarvis XR:
        tipo di contenuto proprio, così il pannello lo inoltra man mano e non a blocchi)."""
        self.send_response(200)
        self.send_header("Content-Type", "application/x-jarvis-audio" if visore else "application/octet-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self._cors()
        self.end_headers()
        self.close_connection = True
        chi = "visore" if visore else "tablet"
        log(chi, "collegato (altoparlante):", self.client_address[0])
        self.j.di_casa.add(self.client_address[0])

        def scrivi(dati):
            if not self.chiave_vale():
                raise ConnectionAbortedError("chiave cambiata")
            self.wfile.write(dati)
            self.wfile.flush()
        try:
            (self.j.visore_audio if visore else self.j.tablet).servi_altoparlante(scrivi)
        except (ConnectionError, OSError):
            pass
        log(chi, "scollegato (altoparlante)")

    def diretta(self, q):
        """Schermo o finestra in diretta per il cinema di Jarvis XR: [4 byte di lunghezza][JPEG], uno dopo l'altro,
        finché il visore resta collegato."""
        a = lambda k, d: (q.get(k) or [d])[0]   # noqa: E731
        try:
            fotogrammi = visore.diretta_isolata(int(a("numero", "0")), int(a("hwnd", "0")), max(320, min(1920, int(a("lato", "1280")))),
                                        int(a("fps", "30")))
            primo = next(fotogrammi)
        except (LookupError, ValueError, OSError) as e:
            return self.manda(404, {"errore": str(e)})
        self.send_response(200)
        self.send_header("Content-Type", "application/x-jarvis-fotogrammi")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self._cors()
        self.end_headers()
        self.close_connection = True
        log("diretta per il visore iniziata:", dict((k, v[0]) for k, v in q.items() if k != "t"))
        n = 0
        try:
            for jpeg in itertools.chain([primo], fotogrammi):
                self.wfile.write(len(jpeg).to_bytes(4, "big") + jpeg)
                self.wfile.flush()
                n += 1
        except (ConnectionError, OSError, LookupError):
            pass
        finally:
            fotogrammi.close()
            log("diretta per il visore finita:", n, "fotogrammi")

    def ritaglio_bacchetta(self, q):
        """Un disegno della bacchetta: parametri nell'indirizzo, nel corpo la foto della stanza (o niente)."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 8 * 1024 * 1024:
                return self.manda(400, {"errore": "foto troppo grande"})
            corpo = self.rfile.read(n) if n else b""
            return self.manda(200, self.j.ritaglio_bacchetta(q, corpo))
        except (PermissionError, LookupError, ValueError, FileNotFoundError) as e:
            return self.manda(404, {"errore": str(e)})
        except Exception as e:
            log("bacchetta:", traceback.format_exc()[-600:])
            return self.manda(500, {"errore": str(e)})

    def foto_dal_dispositivo(self, q):
        """La foto chiesta da guarda(): JPEG nel corpo (visore o tablet), ?id=…; ?errore=… se non è riuscita."""
        id_ = (q.get("id") or [""])[0]
        errore = (q.get("errore") or [""])[0][:200]
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 12 * 1024 * 1024:
                return self.manda(400, {"errore": "foto troppo grande"})
            dati = self.rfile.read(n) if n else b""
        except (ValueError, OSError) as e:
            return self.manda(400, {"errore": str(e)})
        if dati and not dati.startswith(b"\xff\xd8"):
            return self.manda(400, {"errore": "non è un JPEG"})
        if not self.j.foto_arrivata(id_, dati, errore):
            return self.manda(404, {"errore": "nessuna foto chiesta con questo id"})
        return self.manda(200, {"ok": True})

    def voce_intera(self):
        """Una frase intera già registrata (PCM 16 kHz, 16 bit, mono): il "tieni premuto e parla" dell'app per Quest
        3. Si trascrive sul PC come quella del tablet; se c'è una conferma o una domanda in corso, è la risposta."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 3200 <= n <= 60 * 32000:
                return self.manda(400, {"errore": "audio vuoto o più lungo di un minuto"})
            pcm = np.frombuffer(self.rfile.read(n), dtype=np.int16).copy()
        except (ValueError, OSError) as e:
            return self.manda(400, {"errore": str(e)})
        j = self.j
        if j.conferma:
            threading.Thread(target=j._capisci_conferma, args=(pcm,), daemon=True).start()
        else:
            j.uscita.riprendi()
            j.conversazione = True
            if j.stato not in ("lavoro",):
                j.imposta_stato("penso")
            j.richieste.put(("voce", pcm))
        return self.manda(200, {"ok": True})

    def microfono(self):
        """Corpo a pezzi (Transfer-Encoding: chunked) con PCM 16 kHz, finché il tablet (o il Quest, ?da=visore) lo
        manda."""
        self.close_connection = True
        q = parse_qs(urlparse(self.path).query)
        visore = (q.get("da") or [""])[0] == "visore"
        dest = self.j.mic_visore if visore else self.j.tablet
        if not visore:
            self.j.tablet.aec = (q.get("aec") or ["0"])[0] == "1"
        chi = "del visore" if visore else "del tablet"
        self.j.di_casa.add(self.client_address[0])
        log(f"microfono {chi} collegato:", self.client_address[0], "- cancellazione eco:",
            "sul Quest" if visore else "sì" if self.j.tablet.aec else "no")
        try:
            if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                while True:
                    riga = self.rfile.readline(64)
                    if not riga:
                        break
                    n = int(riga.split(b";")[0].strip() or b"0", 16)
                    if n == 0:
                        break
                    dati = self.rfile.read(n)
                    self.rfile.readline(4)
                    if not self.chiave_vale():
                        break
                    dest.dal_microfono(dati)
            else:
                while True:
                    dati = self.rfile.read1(4096) if hasattr(self.rfile, "read1") else self.rfile.read(4096)
                    if not dati or not self.chiave_vale():
                        break
                    dest.dal_microfono(dati)
        except (ConnectionError, OSError, ValueError):
            pass
        log(f"microfono {chi} scollegato")
        try:
            self.manda(200, {"ok": True})
        except OSError:
            pass


class ServerUnico(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


PORTA_TLS = PORTA + 1   # 47803: le stesse API in HTTPS, per il tablet in Wi-Fi (microfono e voce non in chiaro)


def avvia_tls(j):
    """Le stesse API anche in HTTPS sulla 47803, col certificato che il pannello ha già fatto per il visore
    (server/xr-certificato, xr_https.py): il tablet in Wi-Fi fissa la sua impronta. Si aspetta che il certificato ci
    sia; la chiave privata non cambia quando il pannello lo rifà, quindi l'impronta resta valida anche dopo."""
    try:
        import xr_https
    except ImportError as e:
        log("HTTPS di Jarvis non disponibile:", e)
        return
    while True:
        try:
            ctx = xr_https.contesto_esistente()
        except (OSError, ValueError) as e:
            log("HTTPS di Jarvis: certificato non leggibile:", e)
            ctx = None
        if ctx is not None:
            break
        time.sleep(30)
    try:
        srv = ServerUnico(("0.0.0.0", PORTA_TLS), Gestore)
    except OSError as e:
        log("HTTPS di Jarvis: porta", PORTA_TLS, "non disponibile:", e)
        return
    srv.jarvis = j
    xr_https.avvolgi(srv, ctx)
    log("jarvis in HTTPS sulla porta", PORTA_TLS)
    srv.serve_forever()


def main():
    import ctypes
    from .esecutore import pulisci_ambiente
    pulisci_ambiente()          # partito da una sessione di Claude: il suo Claude Code usa il proprio accesso
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    main.mutex = k32.CreateMutexW(None, False, "Local\\PannelloPCJarvis")
    if ctypes.get_last_error() in (183, 5):  # già c'è (5: c'è, ma avviato come amministratore)
        log("jarvis già in esecuzione: esco")
        return
    # l'attività pianificata parte a priorità "sotto il normale": con un'installazione pesante a pieno carico
    # (2026-11-24) Jarvis rispondeva in secondi e caricava la voce in minuti. Normale, ereditata da Claude Code
    k32.SetPriorityClass(ctypes.c_void_p(k32.GetCurrentProcess()), 0x20)   # NORMAL_PRIORITY_CLASS
    j = Jarvis()
    srv = ServerUnico(("0.0.0.0", PORTA), Gestore)
    srv.jarvis = j
    j.avvia()
    threading.Thread(target=avvia_tls, args=(j,), daemon=True, name="jarvis-https").start()
    log("jarvis in ascolto sulla porta", PORTA, "- voce", j.imp["modello_voce"], "- compiti", j.imp["modello_compiti"])
    if "--scrivi" in sys.argv:
        testo = sys.argv[sys.argv.index("--scrivi") + 1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        time.sleep(0.5)
        j.scrivi(testo)
        time.sleep(1)
        while j.stato in ("lavoro", "parlo", "penso") or j.claude.occupato or not j.da_dire.empty():
            time.sleep(0.3)
        time.sleep(1)
        return
    srv.serve_forever()
