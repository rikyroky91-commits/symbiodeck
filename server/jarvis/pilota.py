"""Pilota rapido di Jarvis per l'interfaccia grafica (stile OpenAI Skydive).

Due motori intercambiabili dietro la facciata `Pilota`:
- `PilotaClaude`: processo `claude -p` dedicato e leggero (`--no-session-persistence`, solo MCP `schermo`,
  prompt `pilota.md`, modello `sonnet`/`haiku`, effort `low`, protetto dalla stessa `guardia.py`).
- `PilotaGemini`: loop visione-azione diretto su `gemini-3.8-flash` (`thinkingLevel: low`), senza overhead di
  avvio CLI né consumo della quota Claude, con controllo in-process `guardia.controlla_azione_diretta`.

Include anche `pulisci_immagini_sessione` per rimuovere gli screenshot base64 dai `.jsonl` dell'esecutore.
"""
import base64
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import consapevolezza, gemini, guardia
from .esecutore import QUI, Esecutore
from .guardia_piano import GuardiaPiano, nota_ripetizione
from .trame import descrivi_azione

_IMMAGINE_RIMOSSA = {"type": "text", "text": "[immagine schermo rimossa per privacy]"}
MODELLI_CLAUDE = ("sonnet", "haiku", "opus")


def _sostituisci_immagini(nodo):
    """Rimuove ricorsivamente i blocchi immagine base64 da una struttura JSON. Ritorna (nuovo, conteggio)."""
    if isinstance(nodo, dict):
        if nodo.get("type") == "image":
            src = nodo.get("source")
            if isinstance(src, dict) and src.get("type") == "base64":
                return dict(_IMMAGINE_RIMOSSA), 1
        nuovo = {}
        rimosse = 0
        for k, v in nodo.items():
            nv, c = _sostituisci_immagini(v)
            nuovo[k] = nv
            rimosse += c
        return nuovo, rimosse
    if isinstance(nodo, list):
        nuova = []
        rimosse = 0
        for el in nodo:
            ne, c = _sostituisci_immagini(el)
            nuova.append(ne)
            rimosse += c
        return nuova, rimosse
    return nodo, 0


def pulisci_immagini_sessione(percorso_jsonl: Path) -> int:
    """Rimuove gli screenshot base64 salvati da Claude Code in un file `.jsonl` di sessione.
    Sostituisce il file atomicamente e restituisce il numero di immagini rimosse."""
    p = Path(percorso_jsonl)
    if not p.is_file():
        return 0
    try:
        righe = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return 0
    nuove_righe = []
    totale = 0
    for riga in righe:
        if not riga.strip():
            continue
        try:
            obj = json.loads(riga)
        except ValueError:
            nuove_righe.append(riga)
            continue
        pulito, c = _sostituisci_immagini(obj)
        totale += c
        nuove_righe.append(json.dumps(pulito, ensure_ascii=False))
    if totale == 0:
        return 0
    tmp = p.with_suffix(".jsonl.tmp")
    try:
        tmp.write_text("\n".join(nuove_righe) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return 0
    return totale


def formatta_metriche(motore: str, velocita: str, durata_s: float, turni: int, azioni: int, esito: str,
                      escalation: bool = False, presa_controllo: bool = False) -> str:
    return (f"[PILOTA_METRICHE] motore={motore} velocita={velocita} durata_s={durata_s:.2f} "
            f"turni={turni} azioni={azioni} esito={esito} escalation={int(bool(escalation))} "
            f"presa_controllo={int(bool(presa_controllo))}")


def _env_schermo(imp: dict, overlay_env: dict, inizio_compito="", porta="", chiave_interna="", freno="") -> dict:
    env = {
        "JARVIS_VELOCITA_PILOTA": str(imp.get("velocita_pilota") or "normale"),
        "JARVIS_PRESA_MOUSE": "1" if imp.get("presa_controllo_mouse", True) else "0",
        "JARVIS_TOLLERANZA_PUNTATORE": str(imp.get("tolleranza_puntatore") or "normale"),
        "JARVIS_INPUT_PILOTA": str(imp.get("input_pilota") or "guida"),
        "JARVIS_LATO_SCHERMO": "1024",
        "JARVIS_CONFERME": str(imp.get("conferme") or "irreversibili"),
    }
    if inizio_compito:
        env["JARVIS_INIZIO_COMPITO"] = str(inizio_compito)
    if freno:
        env["JARVIS_FRENO"] = str(freno)
    if porta and chiave_interna:   # server MCP a parte: i clic su Invia/Elimina chiedono conferma a Jarvis
        env["JARVIS_PORTA"] = str(porta)
        env["JARVIS_INTERNO"] = str(chiave_interna)
    if overlay_env:
        env.update({k: str(v) for k, v in overlay_env.items()})
    return env


class PilotaClaude(Esecutore):
    """Processo Claude Code dedicato al solo controllo GUI: zero persistenza, solo MCP schermo."""

    def __init__(self, dati: Path, impostazioni, porta, chiave_interna, file_config):
        dati.mkdir(parents=True, exist_ok=True)
        super().__init__(dati, impostazioni, porta, chiave_interna, file_config)
        self.sessione = None
        self._overlay_env = {}

    def imposta_overlay(self, env_dict: dict):
        self._overlay_env = dict(env_dict or {})

    def _cambia_sessione(self, nuova):
        self.sessione = None

    def _ricorda(self, sessione):
        pass

    def conta_domande(self):
        return 0

    def continuata_nell_app(self):
        return False

    def _file_mcp_pilota(self):
        python = str(Path(sys.executable).with_name("python.exe"))
        mcp = {
            "mcpServers": {
                "schermo": {
                    "command": python,
                    "args": [str(QUI / "schermo_mcp.py")],
                    "env": _env_schermo(self.imp, self._overlay_env, self.file_inizio_compito, self.porta,
                                        self.chiave_interna, freno=self.file_freno),
                }
            }
        }
        f = self.dati / "mcp-pilota.json"
        f.write_text(json.dumps(mcp, indent=2), encoding="utf-8")
        return f

    def _prompt_pilota(self):
        """pilota.md più «chi sei» e lo stato di adesso (consapevolezza.py), in un file per --system-prompt-file."""
        f = self.dati / "pilota-con-stato.md"
        f.write_text((QUI / "pilota.md").read_text(encoding="utf-8") + consapevolezza.per_pilota(self.imp),
                     encoding="utf-8")
        return f

    def _comando(self, exe):
        # "live" e "gemini" sono motori Gemini: qui si arriva quando manca la chiave (o in modalità privata),
        # e Claude Code non li conosce ("--model live" → errore e il pilota non parte mai)
        modello = self.imp.get("modello_pilota") or "sonnet"
        if modello not in MODELLI_CLAUDE:
            modello = "sonnet"
        return [
            exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--include-partial-messages", "--permission-mode", "bypassPermissions",
            "--system-prompt-file", str(self._prompt_pilota()),
            "--tools", "",
            "--settings", str(self._file_impostazioni()),
            "--mcp-config", str(self._file_mcp_pilota()),
            "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
            "--no-session-persistence",
            "--model", modello,
            "--effort", self.imp.get("effort_pilota") or "low",
        ]

    def _firma(self):
        return (
            self.imp.get("modello_pilota"),
            self.imp.get("effort_pilota"),
            self.imp.get("velocita_pilota"),
            self.imp.get("presa_controllo_mouse"),
            tuple(sorted(self._overlay_env.items())),
        )


def _decl_schermo():
    def d(nome, desc, props=None, req=()):
        out = {"name": nome, "description": desc}
        if props:
            out["parameters"] = {"type": "OBJECT", "properties": props, "required": list(req)}
        return out

    # L'API Gemini rifiuta un ARRAY senza "items" (e con lui tutta la richiesta): ogni lista ha il suo schema
    num, txt, intero, vero = {"type": "NUMBER"}, {"type": "STRING"}, {"type": "INTEGER"}, {"type": "BOOLEAN"}
    tasto_seq = {"type": "OBJECT", "properties": {"tasti": txt, "durata_ms": intero, "pausa_ms": intero},
                 "required": ["tasti"]}
    passo = {"type": "OBJECT", "properties": {
        "azione": {"type": "STRING", "description": "clic, doppio_clic, trascina, raffica_clic, trascina_percorso, "
                                                    "scorri, scrivi, tasti, sequenza_tasti, attendi, porta_davanti, "
                                                    "apri_app, apri_sito, cerca_su o usa_controllo"},
        "x": intero, "y": intero, "x0": intero, "y0": intero, "x1": intero, "y1": intero,
        "pulsante": txt, "doppio": vero, "scatti": intero, "testo": txt, "combinazione": txt, "ms": intero,
        "titolo": txt, "numero": intero, "tipo_azione": txt, "nome": txt, "sito": txt, "cosa": txt,
        "durata_ms": intero, "conteggio": intero, "intervallo_ms": intero,
        "punti": {"type": "ARRAY", "items": {"type": "ARRAY", "items": num}},
        "passi": {"type": "ARRAY", "items": tasto_seq},
    }, "required": ["azione"]}
    forma = {"type": "OBJECT", "properties": {
        "tipo": {"type": "STRING", "description": "cerchio, riquadro, freccia, evidenzia, testo, passo, tracciato, "
                                                  "lista, fumetto, pillola (stilizzabile con sfondo/colore_testo/sottotitolo) "
                                                  "o frecce_gruppo (etichetta con più frecce verso bersagli)"},
        "id": {"type": "STRING", "description": "nome per cambiarla dopo con aggiorna_annotazione"},
        "x": num, "y": num, "x0": num, "y0": num, "x1": num, "y1": num, "raggio": intero,
        "testo": txt, "etichetta": txt, "numero": txt, "colore": txt, "sfondo": txt, "colore_testo": txt,
        "sottotitolo": txt, "titolo": txt, "spessore": intero, "dimensione": intero,
        "punti": {"type": "ARRAY", "items": {"type": "ARRAY", "items": num}},
        "bersagli": {"type": "ARRAY", "items": {"type": "ARRAY", "items": num}},
        "voci": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {"testo": txt, "fatto": vero}}},
    }, "required": ["tipo"]}

    return [{
        "functionDeclarations": [
            d("schermi", "Elenca i monitor collegati."),
            d("screenshot", "Cattura lo schermo (o zona x0,y0,x1,y1, o finestra_attiva=True).",
              {"schermo": {"type": "INTEGER"}, "x0": {"type": "INTEGER"}, "y0": {"type": "INTEGER"},
               "x1": {"type": "INTEGER"}, "y1": {"type": "INTEGER"}, "finestra_attiva": {"type": "BOOLEAN"}}),
            d("clic", "Clic alle coordinate (x,y) dell'ultimo screenshot.",
              {"x": {"type": "INTEGER"}, "y": {"type": "INTEGER"}, "pulsante": {"type": "STRING"},
               "doppio": {"type": "BOOLEAN"}, "guarda": {"type": "BOOLEAN"}}, ("x", "y")),
            d("trascina", "Trascina da (x0,y0) a (x1,y1).",
              {"x0": {"type": "INTEGER"}, "y0": {"type": "INTEGER"}, "x1": {"type": "INTEGER"},
               "y1": {"type": "INTEGER"}, "guarda": {"type": "BOOLEAN"}}, ("x0", "y0", "x1", "y1")),
            d("raffica_clic", "Esegue una raffica veloce di `conteggio` clic (1-200) sullo stesso punto (x,y).",
              {"x": {"type": "INTEGER"}, "y": {"type": "INTEGER"}, "conteggio": {"type": "INTEGER"},
               "intervallo_ms": {"type": "INTEGER"}, "pulsante": {"type": "STRING"},
               "guarda": {"type": "BOOLEAN"}}, ("x", "y")),
            d("trascina_percorso", "Trascina il mouse lungo una curva/polilinea di punti [[x,y], ...] (disegno a mano libera, rotte curve).",
              {"punti": {"type": "ARRAY", "items": {"type": "ARRAY", "items": num}},
               "durata_ms": {"type": "INTEGER"}, "pulsante": {"type": "STRING"},
               "guarda": {"type": "BOOLEAN"}}, ("punti",)),
            d("scorri", "Rotellina del mouse sopra (x,y).",
              {"x": {"type": "INTEGER"}, "y": {"type": "INTEGER"}, "scatti": {"type": "INTEGER"},
               "guarda": {"type": "BOOLEAN"}}, ("x", "y")),
            d("scrivi", "Scrive testo nella finestra attiva.",
              {"testo": {"type": "STRING"}, "guarda": {"type": "BOOLEAN"}}, ("testo",)),
            d("tasti", "Preme una combinazione di tasti (es. ctrl+s, enter, d). Con durata_ms > 0 tiene premuto.",
              {"combinazione": {"type": "STRING"}, "durata_ms": {"type": "INTEGER"},
               "guarda": {"type": "BOOLEAN"}}, ("combinazione",)),
            d("sequenza_tasti", "Esegue in ritmo una sequenza di tasti/combo (piano QWERTY, combo giochi, teleop).",
              {"passi": {"type": "ARRAY", "items": tasto_seq},
               "guarda": {"type": "BOOLEAN"}}, ("passi",)),
            d("passi", "Esegue più azioni GUI in una sola chiamata.",
              {"azioni": {"type": "ARRAY", "items": passo}, "guarda": {"type": "BOOLEAN"}}, ("azioni",)),
            d("apri_app", "Apre un'app dal nome come nel menu Start (es. «Blocco note») o una pagina delle "
              "Impostazioni (es. «ms-settings:bluetooth») e aspetta che sia davanti. Molto più veloce che farlo a mano.",
              {"nome": {"type": "STRING"}, "guarda": {"type": "BOOLEAN"}}, ("nome",)),
            d("apri_sito", "Apre un sito nel browser dal nome («YouTube», «Gmail») o dall'indirizzo («github.com»). "
              "Sempre questo, mai cercare il browser e scrivere nella barra degli indirizzi.",
              {"sito": txt, "guarda": vero}, ("sito",)),
            d("cerca_su", "Cerca `cosa` su un sito e apre subito i risultati: google, youtube, amazon, maps, wikipedia, "
              "google immagini, ebay, netflix, twitch, reddit, github… Molto più veloce che scrivere a mano.",
              {"cosa": txt, "sito": txt, "guarda": vero}, ("cosa",)),
            d("controlla_finestra", "Azione su una finestra, con esito verificato: porta_davanti, riduci, massimizza, "
              "ripristina, affianca_sx, affianca_dx, sposta_monitor, chiudi. Meglio dei pulsanti della finestra.",
              {"azione": txt, "app": txt, "monitor": intero}, ("azione",)),
            d("finestre", "Elenca le finestre aperte."),
            d("porta_davanti", "Porta davanti la finestra il cui titolo contiene `titolo`.",
              {"titolo": {"type": "STRING"}}, ("titolo",)),
            d("controlli", "Legge come testo i controlli UI Automation di una finestra.",
              {"finestra": {"type": "STRING"}, "cerca": {"type": "STRING"}, "massimo": {"type": "INTEGER"}}),
            d("usa_controllo", "Agisce su un controllo numerato dall'ultimo `controlli`.",
              {"numero": {"type": "INTEGER"}, "azione": {"type": "STRING"}, "testo": {"type": "STRING"},
               "guarda": {"type": "BOOLEAN"}}, ("numero",)),
            d("annota", "Disegna forme temporanee in sovrimpressione senza cliccare (monitor=2 per secondo schermo).",
              {"forme": {"type": "ARRAY", "items": forma}, "secondi": {"type": "NUMBER"},
               "pulisci": {"type": "BOOLEAN"}, "monitor": {"type": "INTEGER"}}, ("forme",)),
            d("sottotitolo", "Mostra una barra sottotitoli live in basso al centro sullo schermo (traduzione, commenti).",
              {"testo": {"type": "STRING"}, "lingua": {"type": "STRING"},
               "secondi": {"type": "NUMBER"}}, ("testo",)),
            d("aggiorna_lista", "Spunta o deseleziona una voce (indice 0-based) di una checklist `lista`.",
              {"titolo": {"type": "STRING"}, "indice": {"type": "INTEGER"}, "fatto": {"type": "BOOLEAN"}}, ("indice",)),
            d("aggiorna_annotazione", "Cambia testo, colori, sottotitolo o posizione di una forma di `annota` con quell'`id`, "
              "senza ridisegnare le altre (punteggi, contatori, etichette che cambiano).",
              {"id": {"type": "STRING"}, "testo": {"type": "STRING"}, "colore": {"type": "STRING"},
               "sfondo": {"type": "STRING"}, "colore_testo": {"type": "STRING"}, "sottotitolo": {"type": "STRING"},
               "x": {"type": "NUMBER"}, "y": {"type": "NUMBER"}, "secondi": {"type": "NUMBER"}}, ("id",)),
            d("pulisci_annotazioni", "Rimuove le annotazioni dalla sovrimpressione."),
        ]
    }]


STRUMENTI_PILOTA_GEMINI = _decl_schermo()
_SOLO_LETTURA_GEMINI = {"schermi", "screenshot", "finestre", "controlli", "annota", "aggiorna_lista",
                        "aggiorna_annotazione", "pulisci_annotazioni", "sottotitolo"}


class GuardiaFlusso:
    """Ogni chiamata di strumento arrivata in streaming si esegue una volta sola (dal 2026-12-16).

    Idea da Freefall (https://github.com/walidboulanouar/freefall, MIT, `src/freefall/brain/stream_guard.py`). Il
    pilota Gemini esegue ogni chiamata appena arriva, mentre il modello scrive ancora le successive. Se la
    connessione cade a metà e si richiede il turno, il secondo tentativo ricomincia da capo: le chiamate già eseguite
    (stessa posizione, stessi argomenti) si saltano invece di rifarle (niente doppio clic); se il secondo tentativo
    dice altro è un piano diverso: il turno si ferma lì e il modello riguarda lo schermo, invece di eseguire metà di
    due piani. Due chiamate uguali di fila nello stesso tentativo (scorri, scorri) sono volute e passano."""

    def __init__(self):
        self.eseguite = []        # (firma, parte) in ordine
        self._indice = 0
        self.diverso = False
        self.saltate = 0

    def nuovo_tentativo(self):
        self._indice = 0

    def nuova(self, parte) -> str:
        """"esegui", "salta" (già eseguita in un tentativo prima) o "diverso" (il piano è cambiato)."""
        firma = json.dumps(parte.get("functionCall") or {}, sort_keys=True, ensure_ascii=False)
        if self._indice < len(self.eseguite):
            if self.eseguite[self._indice][0] == firma:
                self._indice += 1
                self.saltate += 1
                return "salta"
            self.diverso = True
            return "diverso"
        self.eseguite.append((firma, parte))
        self._indice += 1
        return "esegui"


class PilotaGemini:
    """Loop visione-azione diretto via gemini-3.8-flash: bassa latenza, nessuna sessione salvata."""

    MAX_TURNI = 20

    def __init__(self, dati: Path, impostazioni, porta, chiave_interna, file_config,
                 strumenti_mod=None, chiama_api=None, chiama_flusso=None):
        self.dati = dati
        self.imp = impostazioni
        self.porta = porta
        self.chiave_interna = chiave_interna
        self.file_config = file_config
        self.occupato = False
        self.sottofondo = {}
        self.progressi = []
        self._overlay_env = {}
        self._blocco = threading.Lock()
        self._coda = []
        self._ferma_ev = threading.Event()
        self._su_testo = self._su_azione = self._su_fine = lambda *a: None
        self._strumenti_mod = strumenti_mod
        self._chiama_api = chiama_api
        self._chiama_flusso = chiama_flusso    # per i test: corpo -> parti (o eccezione a metà)
        self.ultime_metriche = None
        self.ultimi_orologi = None

    def ascoltatori(self, testo, azione, fine):
        self._su_testo, self._su_azione, self._su_fine = testo, azione, fine

    def imposta_overlay(self, env_dict: dict):
        self._overlay_env = dict(env_dict or {})

    def prepara(self):
        pass

    def nuova_conversazione(self):
        with self._blocco:
            self._coda.clear()

    def _frena_schermo(self):
        """Azioni lunghe già partite (raffiche, sequenze di tasti, percorsi): si fermano subito, non a fine azione."""
        try:
            fn = getattr(self._modulo_schermo(), "frena", None)
            if fn is not None:
                fn()
        except Exception:
            pass

    def interrompi(self):
        self._ferma_ev.set()
        self._frena_schermo()

    def ferma(self):
        self._ferma_ev.set()
        self.occupato = False
        self._frena_schermo()

    def accoda(self, testo: str):
        with self._blocco:
            self._coda.append(testo)

    def chiedi(self, testo: str, immagine=None):
        with self._blocco:
            if self.occupato:
                self._coda.append(testo)
                return
            self.occupato = True
            self._ferma_ev.clear()
            self._coda.clear()
        threading.Thread(target=self._esegui_loop, args=(testo,), daemon=True).start()

    def _modulo_schermo(self):
        if self._strumenti_mod is not None:
            return self._strumenti_mod
        from . import schermo_mcp
        return schermo_mcp

    def _chiedi_conferma_jarvis(self, descrizione, impronta_azione="", sempre_ok=False, alto=False):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.porta}/jarvis/interno/conferma",
            data=json.dumps({
                "descrizione": descrizione,
                "impronta": impronta_azione,
                "sempre_ok": sempre_ok,
                "alto": alto,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Interno": self.chiave_interna},
        )
        try:
            with urllib.request.urlopen(req, timeout=110) as r:
                return bool(json.loads(r.read()).get("ok"))
        except (OSError, ValueError):
            return False

    def _invoca_modello(self, corpo):
        if self._chiama_api is not None:
            return self._chiama_api(corpo)
        modello = self.imp.get("gemini_modello") or gemini.MODELLO_VOCE
        return gemini._post_json(modello, "generateContent", corpo, attesa=45)

    def _streaming(self) -> bool:
        if self._chiama_flusso is not None:
            return True
        return self._chiama_api is None and bool(self.imp.get("pilota_streaming", True))

    def _flusso(self, corpo):
        if self._chiama_flusso is not None:
            return self._chiama_flusso(corpo)
        modello = self.imp.get("gemini_modello") or gemini.MODELLO_VOCE
        return gemini.parti_in_streaming(modello, corpo, attesa=45, ferma=self._ferma_ev)

    def _parti_turno(self, corpo, su_chiamata):
        """(parti del modello per la storia, errore). Ogni functionCall va a su_chiamata(parte) -> False = basta.
        In streaming la chiamata parte appena arriva; se la connessione cade si riprova una volta, con GuardiaFlusso
        che salta quello già eseguito."""
        if not self._streaming():
            risp = self._invoca_modello(corpo)
            if not risp:
                return None, gemini.ULTIMO_ERRORE[0] or "risposta vuota da Gemini"
            parti = (((risp.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
            for parte in parti:
                if isinstance(parte, dict) and "functionCall" in parte and not su_chiamata(parte):
                    break
            return parti, None
        guardia_flusso = GuardiaFlusso()
        errore = None
        for tentativo in range(2):
            guardia_flusso.nuovo_tentativo()
            parti = []
            try:
                for parte in self._flusso(corpo):
                    if self._ferma_ev.is_set():
                        return parti, None
                    if "functionCall" not in parte:
                        parti.append(parte)
                        continue
                    decisione = guardia_flusso.nuova(parte)
                    if decisione == "diverso":
                        # piano cambiato: nella storia solo le chiamate davvero eseguite, poi si riguarda lo schermo
                        return [p for p in parti if "functionCall" not in p] + \
                            [pp for _f, pp in guardia_flusso.eseguite], None
                    if decisione == "salta":
                        parti.append(dict(guardia_flusso.eseguite[guardia_flusso._indice - 1][1]))
                        continue
                    parti.append(parte)
                    if not su_chiamata(parte):
                        return parti, None
                return parti, None
            except OSError as e:
                errore = str(e) or repr(e)
                if tentativo == 0 and not self._ferma_ev.is_set():
                    continue
        if guardia_flusso.eseguite:   # qualcosa è stato fatto: la storia lo deve sapere
            return [pp for _f, pp in guardia_flusso.eseguite], None
        return None, errore or "risposta vuota da Gemini"

    def _applica_env_schermo(self):
        for k, v in _env_schermo(self.imp, self._overlay_env).items():
            os.environ[k] = v
        mod = self._modulo_schermo()
        if hasattr(mod, "conferma_clic"):   # clic su Invia/Elimina/Paga: conferma a voce (stesso processo)
            mod.conferma_clic = lambda descrizione: self._chiedi_conferma_jarvis(descrizione)

    def _esegui_tool(self, nome: str, args: dict):
        mod = self._modulo_schermo()
        fn = getattr(mod, nome, None)
        if fn is None:
            return {"errore": f"strumento sconosciuto: {nome}"}, None
        livello = self.imp.get("conferme") or "irreversibili"
        ok, motivo = guardia.controlla_azione_diretta(
            f"mcp__schermo__{nome}", args or {}, livello=livello, chiedi_fn=self._chiedi_conferma_jarvis
        )
        if not ok:
            return {"errore": motivo}, None
        self._applica_env_schermo()
        scala = getattr(mod, "usa_scala_modello", None)
        zoom = nome == "screenshot" and all(int((args or {}).get(k, -1)) >= 0 for k in ("x0", "y0", "x1", "y1"))
        if scala is not None and (nome != "screenshot" or zoom):
            scala()   # Gemini dà le posizioni nella scala 0-1000 dell'ultima immagine, non in pixel
        ris = fn(**(args or {}))
        if isinstance(ris, list):
            testi = []
            jpeg_b64 = None
            for item in ris:
                if hasattr(item, "data") and getattr(item, "format", "") == "jpeg":
                    jpeg_b64 = base64.b64encode(item.data).decode("ascii")
                else:
                    testi.append(str(item))
            return {"risultato": " ".join(testi) or "Fatto."}, jpeg_b64
        return {"risultato": str(ris)}, None

    def _schermo_iniziale(self):
        """Screenshot allegato alla richiesta: il modello agisce al primo turno invece di sprecarne uno (~3,5 s)
        per chiedere lo schermo, e la scala delle coordinate è già nota."""
        fn = getattr(self._modulo_schermo(), "screenshot", None)
        if fn is None:
            return []
        try:
            self._applica_env_schermo()
            ris = fn()
        except Exception:
            return []
        for item in ris if isinstance(ris, list) else []:
            if hasattr(item, "data") and getattr(item, "format", "") == "jpeg":
                return [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(item.data).decode("ascii")}}]
        return []

    def _esegui_loop(self, testo_iniziale: str):
        t0 = time.monotonic()
        turni = 0
        azioni = 0
        errori_consecutivi = 0
        escalation = False
        presa = False
        esito_finale = "ok"
        risultato_testo = ""
        errore_finale = None

        try:
            sistema = (QUI / "pilota.md").read_text(encoding="utf-8") + consapevolezza.per_pilota(self.imp)
        except OSError:
            sistema = "Sei il pilota GUI di Jarvis. Rispondi in italiano in breve."
        sistema += ("\n\n## Coordinate\nDai le posizioni (clic, trascina, scorri, passi, annota, zona di screenshot) "
                    "nella scala 0-1000 dell'ultima immagine: x=0 bordo sinistro, x=1000 destro, y=0 in alto, "
                    "y=1000 in basso. Con la richiesta ricevi già lo schermo com'è adesso.")

        storia = [{"role": "user", "parts": [{"text": testo_iniziale}] + self._schermo_iniziale()}]
        guardia_piano = GuardiaPiano()
        from .orologi import Orologi
        oro = Orologi("gemini", Path(self.dati) / "orologi").inizio(t0)
        try:
            for _ in range(self.MAX_TURNI):
                if self._ferma_ev.is_set():
                    esito_finale = "fermato"
                    risultato_testo = "Operazione fermata."
                    break
                with self._blocco:
                    extra = list(self._coda)
                    self._coda.clear()
                if extra:
                    storia.append({"role": "user", "parts": [{"text": "Aggiornamento utente: " + " / ".join(extra)}]})

                turni += 1
                t_richiesta = time.monotonic()
                corpo = {
                    "systemInstruction": {"parts": [{"text": sistema}]},
                    "contents": list(storia),
                    "tools": STRUMENTI_PILOTA_GEMINI,
                    "generationConfig": {"thinkingConfig": {"thinkingLevel": "low"}},
                }
                risposte_tool = []
                immagini_extra = []
                st = {"errori": errori_consecutivi, "presa": False, "azioni": 0, "inferenza": True, "ripetizione": ""}

                def esegui_chiamata(p):
                    """Una chiamata di strumento (anche mentre il modello scrive ancora). False = fermarsi."""
                    if self._ferma_ev.is_set():
                        return False
                    oro.segna("feedback")
                    fc = p["functionCall"]
                    nome = fc.get("name", "")
                    args = fc.get("args") or {}
                    st["azioni"] += 1
                    desc = descrivi_azione(f"mcp__schermo__{nome}", args)
                    esito_gp, n_rip = guardia_piano.registra(nome, args)
                    if esito_gp == "ferma":
                        st["ripetizione"] = desc or nome
                        return False
                    if desc:
                        self._su_azione(desc)
                    if nome in ("clic", "trascina", "passi", "usa_controllo"):
                        oro.segna("puntatore")
                    t_strumento = time.monotonic()
                    inferenza = round((t_strumento - t_richiesta) * 1000) if st["inferenza"] else None
                    st["inferenza"] = False      # le chiamate dopo la prima nello stesso turno non hanno un'inferenza
                    try:
                        out, jpeg_b64 = self._esegui_tool(nome, args)
                        if nome not in _SOLO_LETTURA_GEMINI and "errore" not in out:
                            oro.segna("azione")
                        st["errori"] = st["errori"] + 1 if "errore" in out else 0
                    except Exception as e:
                        if "PRESA_CONTROLLO_UTENTE" in str(e):
                            st["presa"] = True
                            return False
                        st["errori"] += 1
                        out, jpeg_b64 = {"errore": str(e)}, None
                    if esito_gp == "avviso" and isinstance(out, dict) and "risultato" in out:
                        out["risultato"] = f"{out['risultato']}\n{nota_ripetizione(desc or nome, n_rip)}"
                    oro.azione(nome, inferenza=inferenza, totale=round((time.monotonic() - t_strumento) * 1000))
                    risposte_tool.append({"functionResponse": {"name": nome, "response": out}})
                    if jpeg_b64:
                        immagini_extra.append({"inlineData": {"mimeType": "image/jpeg", "data": jpeg_b64}})
                    return st["errori"] < 3

                parti, errore_turno = self._parti_turno(corpo, esegui_chiamata)
                errori_consecutivi = st["errori"]
                azioni += st["azioni"]
                oro.segna("feedback")
                if st["ripetizione"]:
                    escalation = True
                    esito_finale = "escalation"
                    risultato_testo = f"[PASSA_ESECUTORE] Ripeto la stessa azione ({st['ripetizione']}) e lo schermo non cambia."
                    break
                if st["presa"]:
                    presa = True
                    esito_finale = "presa_controllo"
                    risultato_testo = "Ho lasciato il controllo perché hai spostato il mouse."
                    break
                if parti is None:
                    esito_finale = "errore_modello"
                    errore_finale = errore_turno
                    break
                if parti:
                    storia.append({"role": "model", "parts": parti})
                chiamate = [p for p in parti if isinstance(p, dict) and "functionCall" in p]
                testi = [p.get("text", "") for p in parti if isinstance(p, dict) and p.get("text") and not p.get("thought")]
                if not chiamate:
                    oro.segna("risposta")
                    risultato_testo = "".join(testi).strip() or "Fatto."
                    escalation = risultato_testo.startswith("[PASSA_ESECUTORE]")
                    break
                # ogni chiamata nella storia deve avere la sua risposta: quelle non eseguite (stop) restano senza
                if len(risposte_tool) < len(chiamate):
                    for p in chiamate[len(risposte_tool):]:
                        risposte_tool.append({"functionResponse": {"name": p["functionCall"].get("name", ""),
                                                                   "response": {"errore": "non eseguita"}}})

                if presa or self._ferma_ev.is_set():
                    break
                if errori_consecutivi >= 3:
                    escalation = True
                    esito_finale = "escalation"
                    risultato_testo = "[PASSA_ESECUTORE] Il pilota ha incontrato 3 errori consecutivi."
                    break
                if risposte_tool:
                    storia.append({"role": "user", "parts": risposte_tool + immagini_extra})
            else:
                escalation = True
                esito_finale = "limite_turni"
                risultato_testo = "[PASSA_ESECUTORE] Raggiunto il limite di turni del pilota."
        except Exception as e:
            esito_finale = "errore"
            errore_finale = str(e)
        finally:
            self.occupato = False
            self.ultimi_orologi = oro.fine(esito_finale)
            self.ultime_metriche = formatta_metriche(
                "gemini",
                str(self.imp.get("velocita_pilota") or "normale"),
                time.monotonic() - t0,
                turni,
                azioni,
                esito_finale,
                escalation=escalation,
                presa_controllo=presa,
            )
            self._su_fine(risultato_testo, errore_finale)


class Pilota:
    """Facciata unificata: seleziona PilotaLive ('live'), PilotaGemini ('gemini') o PilotaClaude ('sonnet'/'haiku')."""

    def __init__(self, dati: Path, impostazioni, porta, chiave_interna, file_config, log=print):
        from .pilota_live import PilotaLive

        self.dati = dati
        self.imp = impostazioni
        self.log = log
        self.claude = PilotaClaude(dati / "claude", impostazioni, porta, chiave_interna, file_config)
        self.gemini = PilotaGemini(dati / "gemini", impostazioni, porta, chiave_interna, file_config)
        # i modelli Live accettano solo AUDIO: l'esito arriva dalla trascrizione (outputAudioTranscription)
        self.live = PilotaLive(dati / "live", impostazioni, porta, chiave_interna, file_config, solo_testo=False)
        self._su_testo = self._su_azione = self._su_fine = lambda *a: None
        self._t0 = 0.0
        self._azioni = 0
        self.esito_detto = False   # l'esito dell'ultimo compito l'ha già detto a voce Gemini Live

    def imposta_audio(self, audio, interruzione):
        """Audio nativo di Gemini Live (PCM 24 kHz) sulle casse di Jarvis: audio(pcm) -> True se suonato."""
        self.live.ascoltatori(self._su_testo, self._on_azione, self._on_fine_live, audio=audio,
                              interruzione=interruzione)

    def _usa_gemini(self):
        return self.imp.get("modello_pilota") == "gemini" and gemini.pronto(self.imp)

    def _usa_live(self):
        return self.imp.get("modello_pilota") == "live" and gemini.pronto(self.imp)

    def _attivo(self):
        if self._usa_live():
            return self.live
        if self._usa_gemini():
            return self.gemini
        return self.claude

    @property
    def motore(self):
        if self._usa_live():
            return "live"
        return "gemini" if self._usa_gemini() else "claude"

    @property
    def occupato(self):
        return self.live.occupato or self.claude.occupato or self.gemini.occupato

    @property
    def progressi(self):
        return self._attivo().progressi

    def imposta_overlay(self, env_dict: dict):
        self.live.imposta_overlay(env_dict)
        self.claude.imposta_overlay(env_dict)
        self.gemini.imposta_overlay(env_dict)

    def invia_audio_pcm(self, pcm_16k: bytes):
        if self._usa_live():
            self.live.invia_audio_pcm(pcm_16k)

    def ascoltatori(self, testo, azione, fine):
        self._su_testo, self._su_azione, self._su_fine = testo, azione, fine
        self.live.ascoltatori(testo, self._on_azione, self._on_fine_live)
        self.gemini.ascoltatori(testo, self._on_azione, self._on_fine_gemini)
        self.claude.ascoltatori(testo, self._on_azione, self._on_fine_claude)

    def _on_azione(self, desc):
        self._azioni += 1
        self._su_azione(desc)

    def _on_fine_live(self, risultato, errore):
        self._fine_condivisione()
        for riga in getattr(self.live, "registro", None) or []:
            self.log("pilota azione:", riga)
        if self.live.ultime_metriche:
            self.log(self.live.ultime_metriche)
        if getattr(self.live, "ultimi_orologi", None):
            from .orologi import riga_log
            self.log(riga_log(self.live.ultimi_orologi))
        self.esito_detto = bool(getattr(self.live, "audio_detto", False)) and not errore
        self._su_fine(risultato, errore)

    def _on_fine_gemini(self, risultato, errore):
        self._fine_condivisione()
        if self.gemini.ultime_metriche:
            self.log(self.gemini.ultime_metriche)
        if self.gemini.ultimi_orologi:
            from .orologi import riga_log
            self.log(riga_log(self.gemini.ultimi_orologi))
        self._su_fine(risultato, errore)

    def _on_fine_claude(self, risultato, errore):
        self._fine_condivisione()
        durata = time.monotonic() - self._t0 if self._t0 else 0.0
        esc = str(risultato or "").strip().startswith("[PASSA_ESECUTORE]")
        presa = "PRESA_CONTROLLO_UTENTE" in str(risultato or "")
        self.log(formatta_metriche(
            "claude",
            str(self.imp.get("velocita_pilota") or "normale"),
            durata,
            0,
            self._azioni,
            "errore" if errore else "ok",
            escalation=esc,
            presa_controllo=presa,
        ))
        self._su_fine(risultato, errore)

    def _condividi(self):
        """Modalità una sola app (impostazione schermo_condiviso = "app"): il compito vede e tocca solo l'app che
        era davanti quando l'hai chiesto (solo_app.py). Altrimenti tutto lo schermo."""
        from . import solo_app
        pid = solo_app.pid_davanti() if self.imp.get("schermo_condiviso") == "app" and os.name == "nt" else 0
        solo_app.imposta(pid)
        return pid

    def _fine_condivisione(self):
        from . import solo_app
        solo_app.imposta(0)

    def chiedi(self, testo: str):
        self._t0 = time.monotonic()
        self._azioni = 0
        self.esito_detto = False
        if self._condividi():
            testo += ("\n\n[Modalità una sola app: vedi e puoi toccare solo l'app che era davanti; il resto dello "
                      "schermo è nero e i clic fuori sono rifiutati. Non aprire altre app.]")
        if self.imp.get("input_pilota") == "sottofondo":
            testo += ("\n\n[In sottofondo: il mouse e la tastiera restano all'utente. Niente scorciatoie con Ctrl, Alt o "
                      "Win e niente trascinamenti (non funzionano); usa i menu, i pulsanti e i tasti singoli.]")
        self._attivo().chiedi(testo)

    def prepara(self):
        if self._usa_live():
            self.live.prepara()
        elif not self._usa_gemini():
            self.claude.prepara()

    def interrompi(self):
        self.live.interrompi()
        self.claude.interrompi()
        self.gemini.interrompi()

    def ferma(self):
        self.live.ferma()
        self.claude.ferma()
        self.gemini.ferma()

    def nuova_conversazione(self):
        self.live.nuova_conversazione()
        self.claude.nuova_conversazione()
        self.gemini.nuova_conversazione()
