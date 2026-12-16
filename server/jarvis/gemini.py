"""Modello vocale di Google Gemini (gemini-3.8-flash) e sintesi vocale (gemini-3.8-flash-tts) per Jarvis.

Sostituisce la voce di Claude quando `modello_voce == "gemini"`: stesso flusso in diretta (SSE), stessi strumenti
di voce_mcp e visore_mcp, delega all'esecutore Claude Code (`esegui`) e foto della bacchetta/telecamera native.
Chiave: server/jarvis-dati/gemini.json {"chiave": "..."} (fuori da git) oppure GEMINI_API_KEY / GOOGLE_API_KEY.
"""
import base64
import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

from .memoria import componi

QUI = Path(__file__).resolve().parent
FILE_CHIAVE = QUI.parent / "jarvis-dati" / "gemini.json"
BASE = "https://generativelanguage.googleapis.com/v1beta/models"
MODELLO_VOCE = "gemini-3.8-flash"
MODELLO_TTS = "gemini-3.8-flash-tts"

VOCI_GEMINI = [
    ("gemini:Charon", "Charon — Gemini (uomo)"),
    ("gemini:Puck", "Puck — Gemini (uomo, vivace)"),
    ("gemini:Aoede", "Aoede — Gemini (donna)"),
    ("gemini:Kore", "Kore — Gemini (donna, decisa)"),
]

ULTIMO_ERRORE = [""]

# gemini-3.8-flash: il ragionamento non si spegne e si regola con thinkingLevel (low | medium | high); "minimal"
# e thinkingBudget non sono documentati per questo modello. I token di ragionamento possono contare nel limite di
# uscita: alle chiamate brevi si lascia un margine, se no la risposta può arrivare vuota (MAX_TOKENS).
_LIVELLO_PENSIERO = {"low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}
_MARGINE_PENSIERO = 1024


def _config_breve(max_token):
    return {"maxOutputTokens": max_token + _MARGINE_PENSIERO, "thinkingConfig": {"thinkingLevel": "low"}}


def chiave():
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        if os.environ.get(var, "").strip():
            return os.environ[var].strip()
    try:
        return json.loads(FILE_CHIAVE.read_text(encoding="utf-8")).get("chiave", "").strip()
    except (OSError, ValueError):
        return ""


def salva_chiave(valore):
    valore = (valore or "").strip()
    FILE_CHIAVE.parent.mkdir(parents=True, exist_ok=True)
    if not valore:
        FILE_CHIAVE.unlink(missing_ok=True)
        return
    tmp = FILE_CHIAVE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"chiave": valore}, indent=2), encoding="utf-8")
    os.replace(tmp, FILE_CHIAVE)


def pronto(imp):
    return bool(chiave()) and not imp.get("privata")


def _post_json(modello, metodo, corpo, attesa=30):
    k = chiave()
    if not k:
        ULTIMO_ERRORE[0] = "chiave Gemini mancante"
        return None
    url = f"{BASE}/{modello}:{metodo}"
    req = urllib.request.Request(
        url,
        data=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Goog-Api-Key": k},
    )
    try:
        with urllib.request.urlopen(req, timeout=attesa) as r:
            ULTIMO_ERRORE[0] = ""
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            dettaglio = e.read()[:200].decode("utf-8", "replace")
        except OSError:
            dettaglio = ""
        ULTIMO_ERRORE[0] = f"HTTP {e.code} {dettaglio}".strip()
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        ULTIMO_ERRORE[0] = repr(e)[:200]
        return None


def parti_in_streaming(modello, corpo, attesa=45, ferma=None):
    """Le parti della risposta (testo, pensieri, functionCall) una per una, man mano che arrivano
    (streamGenerateContent con SSE). OSError se la connessione cade o la chiave manca."""
    k = chiave()
    if not k:
        ULTIMO_ERRORE[0] = "chiave Gemini mancante"
        raise OSError("chiave Gemini mancante")
    req = urllib.request.Request(
        f"{BASE}/{modello}:streamGenerateContent?alt=sse",
        data=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Goog-Api-Key": k},
    )
    try:
        with urllib.request.urlopen(req, timeout=attesa) as resp:
            for riga_raw in resp:
                if ferma is not None and ferma.is_set():
                    return
                riga = riga_raw.decode("utf-8", "replace").strip()
                if not riga.startswith("data:"):
                    continue
                payload = riga[5:].strip()
                if not payload or payload == "[DONE]":
                    continue
                try:
                    ev = json.loads(payload)
                except ValueError:
                    continue
                cand = (ev.get("candidates") or [{}])[0]
                for part in (cand.get("content") or {}).get("parts") or []:
                    if isinstance(part, dict):
                        yield part
        ULTIMO_ERRORE[0] = ""
    except urllib.error.HTTPError as e:
        try:
            dettaglio = e.read()[:200].decode("utf-8", "replace")
        except OSError:
            dettaglio = ""
        ULTIMO_ERRORE[0] = f"HTTP {e.code} {dettaglio}".strip()
        raise OSError(ULTIMO_ERRORE[0]) from e


def _estrai_testo(risposta):
    if not isinstance(risposta, dict):
        return None
    parti = (((risposta.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
    testo = "".join(p.get("text", "") for p in parti if isinstance(p, dict) and not p.get("thought"))
    return testo.strip() or None


def frase(sistema, utente, imp, max_token=400, attesa=30):
    """Chiamata leggera a gemini-3.8-flash (ragionamento al minimo consentito: low)."""
    modello = imp.get("gemini_modello") or MODELLO_VOCE
    corpo = {
        "systemInstruction": {"parts": [{"text": sistema}]},
        "contents": [{"role": "user", "parts": [{"text": utente}]}],
        "generationConfig": _config_breve(max_token),
    }
    return _estrai_testo(_post_json(modello, "generateContent", corpo, attesa=attesa))


def guarda(domanda, imp, jpeg=(), sistema="", max_token=500, attesa=60):
    """Domanda multimodale a gemini-3.8-flash con zero o più immagini JPEG."""
    modello = imp.get("gemini_modello") or MODELLO_VOCE
    parti = [{"text": domanda}]
    for j in jpeg or ():
        parti.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(j).decode()}})
    corpo = {
        "contents": [{"role": "user", "parts": parti}],
        "generationConfig": _config_breve(max_token),
    }
    if sistema:
        corpo["systemInstruction"] = {"parts": [{"text": sistema}]}
    return _estrai_testo(_post_json(modello, "generateContent", corpo, attesa=attesa))


def sintetizza_pcm(testo, voce="Charon", attesa=15):
    """Sintesi vocale neurale con gemini-3.8-flash-tts -> PCM 24 kHz 16-bit mono."""
    nome = voce.split(":", 1)[-1] or "Charon"
    corpo = {
        "contents": [{"role": "user", "parts": [{"text": testo}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": nome}}},
        },
    }
    r = _post_json(MODELLO_TTS, "generateContent", corpo, attesa=attesa)
    if not r:
        raise RuntimeError(ULTIMO_ERRORE[0] or "sintesi Gemini non riuscita")
    parti = (((r.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
    for p in parti:
        dati = ((p.get("inlineData") or {}).get("data")) if isinstance(p, dict) else None
        if dati:
            raw = base64.b64decode(dati)
            if raw[:4] == b"RIFF" and len(raw) > 44:
                return raw[44:]
            return raw
    raise RuntimeError("nessun audio restituito da Gemini TTS")


def _decl(nome, descrizione, props=None, req=()):
    d = {"name": nome, "description": descrizione}
    if props:
        d["parameters"] = {"type": "OBJECT", "properties": props, "required": list(req)}
    return d


STRUMENTI_GEMINI = [{
    "functionDeclarations": [
        _decl("esegui", "Affida all'esecutore (Claude Code sul PC) qualsiasi compito su PC o rete. Torna subito.",
              {"richiesta": {"type": "STRING"}}, ("richiesta",)),
        _decl("pilota", "Affida al pilota rapido dello schermo un compito di sola interfaccia grafica o annotazione.",
              {"richiesta": {"type": "STRING"}}, ("richiesta",)),
        _decl("stato_lavoro", "A che punto è il lavoro dell'esecutore in sottofondo."),
        _decl("ferma_lavoro", "Ferma subito il lavoro in corso dell'esecutore."),
        _decl("casa", "Comanda luci, TV e prese collegate ad Alexa.",
              {"comando": {"type": "STRING"}}, ("comando",)),
        _decl("chiedi_ad_alexa", "Passa una domanda ad Alexa (meteo, notizie, musica, sveglie).",
              {"domanda": {"type": "STRING"}}, ("domanda",)),
        _decl("alexa_lista", "Gestisce le liste di Alexa (leggi, aggiungi, spunta, elenco).",
              {"azione": {"type": "STRING"}, "cosa": {"type": "STRING"}, "lista": {"type": "STRING"}}, ("azione",)),
        _decl("alexa_info", "Dati di casa da Alexa (sveglie, temperatura, storico, routine).",
              {"cosa": {"type": "STRING"}}, ("cosa",)),
        _decl("alexa_annuncio", "Annuncio vocale sugli Echo di casa.",
              {"testo": {"type": "STRING"}, "echo": {"type": "STRING"}}, ("testo",)),
        _decl("alexa_routine", "Avvia una routine Alexa per nome.",
              {"nome": {"type": "STRING"}}, ("nome",)),
        _decl("alexa_musica", "Controlla musica sugli Echo (pausa, riprendi, avanti, indietro, stop).",
              {"comando": {"type": "STRING"}, "echo": {"type": "STRING"}}, ("comando",)),
        _decl("ricorda", "Salva un fatto stabile nella memoria a lungo termine.",
              {"fatto": {"type": "STRING"}}, ("fatto",)),
        _decl("dimentica", "Toglie dalla memoria il fatto con quel numero.",
              {"numero": {"type": "INTEGER"}}, ("numero",)),
        _decl("impara", "Segna una lezione dai propri errori o correzioni dell'utente.",
              {"lezione": {"type": "STRING"}, "tipo": {"type": "STRING"}}, ("lezione",)),
        _decl("dimentica_lezione", "Toglie la lezione con quel numero.",
              {"numero": {"type": "INTEGER"}}, ("numero",)),
        _decl("seconda_opinione", "Chiede una seconda opinione a Muse Spark.",
              {"domanda": {"type": "STRING"}, "guarda_schermo": {"type": "BOOLEAN"}}, ("domanda",)),
        _decl("promemoria", "Salva un promemoria a data/ora precisa AAAA-MM-GG HH:MM.",
              {"quando": {"type": "STRING"}, "testo": {"type": "STRING"}}, ("quando", "testo")),
        _decl("tempo_al_pc", "Tempo al PC da ActivityWatch (oggi, ieri, settimana).",
              {"periodo": {"type": "STRING"}}),
        _decl("mostra_scheda", "Mostra una scheda di dati su tablet/visore invece di leggerli a voce.",
              {"titolo": {"type": "STRING"}, "blocchi": {"type": "ARRAY"}, "dove": {"type": "STRING"}},
              ("titolo", "blocchi")),
        _decl("visore_cartella", "Apre nel visore una cartella del PC.",
              {"nome": {"type": "STRING"}, "dove": {"type": "STRING"}}, ("nome",)),
        _decl("visore_file", "Mostra nel visore un file del PC.",
              {"percorso": {"type": "STRING"}}, ("percorso",)),
        _decl("visore_finestra", "Porta nel visore una finestra aperta del PC.",
              {"titolo": {"type": "STRING"}}, ("titolo",)),
        _decl("visore_schermo", "Mostra nel visore lo schermo intero del PC.",
              {"numero": {"type": "INTEGER"}}),
        _decl("visore_elenco_finestre", "Apre nel visore l'elenco delle finestre aperte."),
        _decl("visore_chiudi", "Chiude nel visore cartelle, foto e finestre aperte."),
        _decl("guarda_con_telecamera", "Scatta una foto con la telecamera del Quest o del tablet (chiede permesso).",
              {"motivo": {"type": "STRING"}, "dispositivo": {"type": "STRING"}}, ("motivo",)),
        _decl("ambiente", "Stato Ultron intorno all'utente adesso."),
    ]
}]


class VoceGemini:
    """Voce di Jarvis su Google Gemini (`gemini-3.8-flash` in streaming SSE + function calling)."""

    def __init__(self, dati: Path, impostazioni, porta, chiave_interna, file_config):
        self.dati = dati
        self.imp = impostazioni
        self.porta = porta
        self.chiave_interna = chiave_interna
        self.file_config = file_config
        self.occupato = False
        self.sessione = None
        self.sottofondo = {}
        self.progressi = []
        self._blocco = threading.Lock()
        self._storia = []
        self._ferma_ev = threading.Event()
        self._resp = None
        self._su_testo = self._su_azione = self._su_fine = self._su_strumento = lambda *a: None

    def ascoltatori(self, testo, azione, fine):
        self._su_testo, self._su_azione, self._su_fine = testo, azione, fine

    def _interno(self, percorso, corpo=None, attesa=20):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.porta}/jarvis/interno/{percorso}",
            data=None if corpo is None else json.dumps(corpo).encode("utf-8"),
            headers={"X-Interno": self.chiave_interna, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=attesa) as r:
            return json.loads(r.read())

    def _esegui_tool(self, nome, args):
        a = args or {}
        if nome == "esegui":
            self._su_strumento("mcp__jarvis__esegui", {"richiesta": str(a.get("richiesta", ""))})
            return {"risultato": "Affidato all'esecutore: ci sta lavorando. Rispondi all'utente in una frase breve."}, None
        if nome == "pilota":
            self._su_strumento("mcp__jarvis__pilota", {"richiesta": str(a.get("richiesta", ""))})
            return {"risultato": "Affidato al pilota rapido: ci sta lavorando. Rispondi all'utente in una frase breve."}, None
        try:
            if nome == "stato_lavoro":
                d = self._interno("lavoro")
                if not d.get("occupato"):
                    return {"risultato": "L'esecutore è libero."}, None
                return {"risultato": f"Sta lavorando da {d.get('minuti', 0)} minuti su: {d.get('richiesta', '')}."}, None
            if nome == "ferma_lavoro":
                self._interno("ferma-lavoro", {})
                return {"risultato": "Lavoro fermato."}, None
            if nome == "casa":
                d = self._interno("casa", {"comando": str(a.get("comando", ""))[:200]}, attesa=60)
                return {"risultato": d.get("dettaglio") or ("Fatto." if d.get("ok") else "Non fatto.")}, None
            if nome in ("chiedi_ad_alexa", "alexa_lista", "alexa_info", "alexa_annuncio", "alexa_routine", "alexa_musica"):
                mappa = {"chiedi_ad_alexa": "chiedi", "alexa_annuncio": "annuncio",
                         "alexa_routine": "routine", "alexa_musica": "musica"}
                if nome == "alexa_lista":
                    az = {"leggi": "lista", "aggiungi": "aggiungi", "spunta": "spunta", "togli": "spunta",
                          "elenco": "liste"}.get(str(a.get("azione", "")), "lista")
                elif nome == "alexa_info":
                    az = {"sveglie": "sveglie", "temperatura": "sensori", "sensori": "sensori",
                          "storico": "storico", "routine": "routine_elenco"}.get(str(a.get("cosa", "")), "sveglie")
                else:
                    az = mappa[nome]
                d = self._interno("alexa", {"azione": az, "args": a}, attesa=70)
                return {"risultato": d.get("testo") or ("Fatto." if d.get("ok") else "Non fatto.")}, None
            if nome == "ricorda":
                f = self._interno("ricorda", {"fatto": str(a.get("fatto", ""))})
                return {"risultato": f"fiducia={f.get('fiducia')}"}, None
            if nome == "dimentica":
                d = self._interno("dimentica", {"numero": int(a.get("numero", 0))})
                return {"risultato": f"tolto={d.get('tolto')}"}, None
            if nome == "impara":
                d = self._interno("impara", {"lezione": str(a.get("lezione", "")), "tipo": str(a.get("tipo", "errore"))})
                return {"risultato": f"fiducia={d.get('fiducia')}"}, None
            if nome == "dimentica_lezione":
                d = self._interno("dimentica-lezione", {"numero": int(a.get("numero", 0))})
                return {"risultato": f"tolta={d.get('tolta')}"}, None
            if nome == "seconda_opinione":
                d = self._interno("muse", {"domanda": str(a.get("domanda", "")),
                                           "schermo": bool(a.get("guarda_schermo"))}, attesa=90)
                return {"risultato": d.get("risposta") or "Nessuna risposta."}, None
            if nome == "promemoria":
                self._interno("promemoria", {"quando": str(a.get("quando", "")), "testo": str(a.get("testo", ""))})
                return {"risultato": f"Promemoria salvato per {a.get('quando', '')}."}, None
            if nome == "tempo_al_pc":
                from .attivita import riassunto
                return {"risultato": riassunto(str(a.get("periodo") or "oggi"))}, None
            if nome == "mostra_scheda":
                d = self._interno("scheda", a)
                return {"risultato": d.get("messaggio", "fatto")}, None
            if nome.startswith("visore_"):
                cosa = {"visore_cartella": "cartella", "visore_file": "file", "visore_finestra": "finestra",
                        "visore_schermo": "schermo", "visore_elenco_finestre": "finestre",
                        "visore_chiudi": "chiudi"}[nome]
                d = self._interno("visore", dict(a, cosa=cosa))
                return {"risultato": d.get("messaggio", "fatto")}, None
            if nome == "guarda_con_telecamera":
                d = self._interno("guarda", {"motivo": str(a.get("motivo", "")),
                                             "dispositivo": str(a.get("dispositivo", "auto"))}, attesa=180)
                if not d.get("ok"):
                    return {"risultato": d.get("messaggio") or "Foto non disponibile."}, None
                return {"risultato": d.get("messaggio", "Foto scattata.")}, d.get("jpeg")
            if nome == "ambiente":
                d = self._interno("ambiente", {})
                return {"risultato": d.get("messaggio", "")}, None
        except OSError as e:
            return {"errore": f"Jarvis non raggiungibile: {e}"}, None
        return {"errore": f"strumento sconosciuto: {nome}"}, None

    def prepara(self):
        return bool(chiave())

    def ferma(self):
        self.interrompi()

    def nuova_conversazione(self):
        self.interrompi()
        with self._blocco:
            self._storia = []

    def interrompi(self):
        self._ferma_ev.set()
        r, self._resp = self._resp, None
        if r is not None:
            try:
                r.close()
            except Exception:
                pass

    def chiedi(self, testo, immagine=None):
        if self.imp.get("privata"):
            self._su_fine("", "Modalità privata attiva: Gemini non si usa.")
            return
        if not chiave():
            self._su_fine("", "Chiave API di Gemini mancante nelle impostazioni.")
            return
        with self._blocco:
            self.occupato = True
            self._ferma_ev.clear()
            parti = [{"text": testo}]
            if immagine:
                parti.append({"inlineData": {"mimeType": "image/jpeg",
                                             "data": base64.b64encode(immagine).decode()}})
            self._storia.append({"role": "user", "parts": parti})
            self._storia = self._storia[-24:]
        threading.Thread(target=self._turno, daemon=True).start()

    def _stream(self, corpo):
        k = chiave()
        modello = self.imp.get("gemini_modello") or MODELLO_VOCE
        url = f"{BASE}/{modello}:streamGenerateContent?alt=sse"
        req = urllib.request.Request(
            url,
            data=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Goog-Api-Key": k},
        )
        parti_modello = []
        testo_completo = []
        with urllib.request.urlopen(req, timeout=60) as resp:
            self._resp = resp
            for riga_raw in resp:
                if self._ferma_ev.is_set():
                    break
                riga = riga_raw.decode("utf-8", "replace").strip()
                if not riga.startswith("data:"):
                    continue
                payload = riga[5:].strip()
                if not payload or payload == "[DONE]":
                    continue
                try:
                    ev = json.loads(payload)
                except ValueError:
                    continue
                cand = (ev.get("candidates") or [{}])[0]
                for part in (cand.get("content") or {}).get("parts") or []:
                    if not isinstance(part, dict):
                        continue
                    # conserva ogni parte esatta (inclusi thought e thoughtSignature) per il turno successivo
                    parti_modello.append(part)
                    if part.get("text") and not part.get("thought"):
                        testo_completo.append(part["text"])
                        self._su_testo(part["text"])
        self._resp = None
        return "".join(testo_completo), parti_modello

    def _turno(self):
        sistema = componi(QUI / "persona.md", self.dati / "persona-con-memoria.md").read_text(encoding="utf-8")
        effort = self.imp.get("effort_voce") or "low"
        tcfg = {"thinkingLevel": _LIVELLO_PENSIERO.get(effort, "low")}
        totale_testo = []
        try:
            for _ in range(8):
                if self._ferma_ev.is_set():
                    break
                corpo = {
                    "systemInstruction": {"parts": [{"text": sistema}]},
                    "contents": list(self._storia),
                    "tools": STRUMENTI_GEMINI,
                    "generationConfig": {"thinkingConfig": tcfg},
                }
                testo, parti = self._stream(corpo)
                if testo:
                    totale_testo.append(testo)
                if parti:
                    self._storia.append({"role": "model", "parts": parti})
                chiamate = [p for p in parti if isinstance(p, dict) and "functionCall" in p]
                if not chiamate or self._ferma_ev.is_set():
                    break
                risposte_tool = []
                immagini_extra = []
                for p in chiamate:
                    fc = p["functionCall"]
                    esito, jpeg_b64 = self._esegui_tool(fc.get("name", ""), fc.get("args") or {})
                    risposte_tool.append({"functionResponse": {"name": fc.get("name", ""), "response": esito}})
                    if jpeg_b64:
                        immagini_extra.append({"inlineData": {"mimeType": "image/jpeg", "data": jpeg_b64}})
                self._storia.append({"role": "user", "parts": risposte_tool + immagini_extra})
            self.occupato = False
            self._su_fine("".join(totale_testo), None)
        except urllib.error.HTTPError as e:
            self.occupato = False
            try:
                dettaglio = e.read()[:200].decode("utf-8", "replace")
            except OSError:
                dettaglio = ""
            self._su_fine("", f"Gemini HTTP {e.code}: {dettaglio}"[:220])
        except Exception as e:
            self.occupato = False
            if self._ferma_ev.is_set():
                self._su_fine("".join(totale_testo), None)
            else:
                self._su_fine("", f"Gemini: {e}"[:220])
