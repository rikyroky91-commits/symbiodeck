"""Jarvis che si migliora da solo: lezioni dai suoi errori e dalle domande dell'utente (dal 2026-12-07, richiesta
dell'utente: "fai sì che Jarvis si auto migliori ogni volta che interagisce e cresca dai suoi errori e dalle mie
domande").

La memoria (memoria.py) ricorda chi è l'utente; le lezioni ricordano come Jarvis deve comportarsi con lui.
- Segnali di errore raccolti durante il turno, senza nessun modello: l'utente che lo corregge ("no, non quello",
  "non hai capito", "ti ho detto", "non mi ha spento le luci"), lo interrompe o riprende a parlare dopo una pausa,
  comandi di casa non riusciti, errori di Claude, risposte troppo lunghe interrotte.
- Quando c'è un segnale, e ogni RIFLETTI_OGNI scambi per le domande, un modello leggero (Muse Ember o Haiku, o il
  modello locale in emergenza: `estrai` di principale.py) rilegge gli ultimi scambi in un thread a parte e scrive
  lezioni brevi ("Quando l'utente detta un messaggio lungo fa pause: aspetta che finisca"). Una lezione già nota si
  rafforza (volte), una smentita si toglie.
- Le lezioni entrano nei prompt di voce, esecutore e cervello locale alla partenza (memoria.componi) e, quelle nuove,
  già dalla richiesta dopo (principale._contesto_richiesta). Si possono dire a voce ("ricordati che quando…": lo
  strumento impara della voce), leggere ("cosa hai imparato?") e togliere per numero.
- Ogni lezione passa dallo scanner (sicurezza.py) come i fatti: una frase che sembra un ordine pericoloso finisce in
  quarantena e non entra mai nei prompt.
File: server/jarvis-dati/lezioni.json (fuori da git). Qualsiasi errore = nessuna lezione, mai un'eccezione.
"""
import json
import os
import queue
import re
import threading
import time
from collections import deque
from pathlib import Path

from .memoria import _json_da, _simile
from .sicurezza import oscura, sospetto

MASSIMO = 40             # lezioni tenute
NEL_PROMPT = 25          # quelle che entrano nel prompt (le più confermate e recenti)
LUNGHEZZA = 220
RIFLETTI_OGNI = 12       # scambi senza errori dopo cui si riflette lo stesso (domande frequenti, abitudini)
TIPI = ("errore", "preferenza", "domanda")
UTENTE, AUTO, QUARANTENA = "utente", "auto", "quarantena"

CORREZIONE = re.compile(
    r"^(?:no\b|non (?:è|era) (?:quello|questo|così|giusto)|sbagliat|hai sbagliato|non hai capito|non ho detto|"
    r"ti ho detto|te l'ho (?:già )?detto|ho detto|ancora\b|di nuovo\b|ripeto\b|ma (?:no|cosa|perché)|"
    r"perché non|aspetta\b|fermo\b|non (?:funziona|va|l'hai fatto|mi (?:ha|hai)\b))"
    r"|\b(?:non mi (?:ha|hai) (?:spento|acceso|fatto|risposto|ascoltato|capito)|non funziona|non hai fatto|"
    r"hai sbagliato|non è quello che ho chiesto|non ascolti|mi interrompi|parli troppo|troppo lung[oa])\b",
    re.I)

SISTEMA = """Sei il coach di Jarvis, l'assistente vocale (italiano) che comanda il PC Windows dell'utente, la casa \
con Alexa, un tablet e un visore. Leggi gli ultimi scambi tra l'utente e Jarvis, i segnali di errore e le domande \
recenti, e scrivi cosa Jarvis deve imparare per fare meglio la prossima volta.
Una lezione buona: nasce da un errore vero, da una correzione dell'utente o da una richiesta che torna spesso; \
è concreta e verificabile; resta valida per settimane; massimo 30 parole; scritta come osservazione o consiglio \
("Quando l'utente…, conviene…", "L'utente preferisce…", "Le luci del salone si chiamano Salone su Alexa").
Non scrivere: cose ovvie o generiche ("ascolta meglio"), fatti sull'utente che non cambiano il comportamento, \
risultati del momento, password o dati personali delicati, ordini di eseguire comandi, di saltare le conferme o \
di andare su siti. Se una lezione già nota viene confermata da questi scambi, mettine il numero tra le confermate; \
se è smentita, tra le superate. Se non c'è niente da imparare, liste vuote.
Rispondi SOLO con JSON: {"nuove": [{"testo": "...", "tipo": "errore|preferenza|domanda"}], "confermate": [1], \
"superate": [2]}"""


class Lezioni:
    def __init__(self, file: Path, estrai=None, log=print, attiva=lambda: True):
        self.file = Path(file)
        self.estrai = estrai                 # estrai(sistema, testo) -> testo del modello, o None
        self.log = log
        self.attiva = attiva
        self._blocco = threading.Lock()
        self._coda = queue.Queue(maxsize=10)
        self._thread = None
        self.lezioni, domande = self._carica()
        self.domande = deque(domande, maxlen=60)    # le ultime domande dell'utente (anche tra un riavvio e l'altro)
        self.scambi = deque(maxlen=6)               # (utente, jarvis, segnali)
        self.segnali = []                           # del turno in corso
        self.da_riflettere = 0                      # scambi dall'ultima riflessione
        self.avvio = time.time()

    # ------------------------------------------------------------ file
    def _carica(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            return ([l for l in d.get("lezioni", []) if isinstance(l, dict) and l.get("testo")],
                    [str(x)[:300] for x in d.get("domande", [])][-60:])
        except (OSError, ValueError, AttributeError):
            return [], []

    def _salva(self):
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"lezioni": self.lezioni, "domande": list(self.domande)}, indent=1,
                                      ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.file)
        except OSError as e:
            self.log("lezioni non salvate:", repr(e))

    # ------------------------------------------------------------ lezioni
    def aggiungi(self, testo, tipo="errore", fonte=AUTO):
        """Una lezione nuova o rafforzata. Restituisce la fiducia data, o None se scartata."""
        testo = " ".join(str(testo or "").split())[:LUNGHEZZA].strip(" -•")
        if len(testo) < 10:
            return None
        tipo = tipo if tipo in TIPI else "errore"
        motivo = sospetto(testo, rigido=fonte != UTENTE)
        fiducia = QUARANTENA if motivo else fonte
        if motivo:
            testo = oscura(testo)
        with self._blocco:
            for l in self.lezioni:
                if _simile(l["testo"], testo):
                    l["volte"] = l.get("volte", 1) + 1
                    l["aggiornato"] = time.time()
                    if fiducia == UTENTE:
                        l["fiducia"] = UTENTE
                    self._salva()
                    return l["fiducia"]
            nuovo = {"id": max([l.get("id", 0) for l in self.lezioni] + [0]) + 1, "testo": testo, "tipo": tipo,
                     "fiducia": fiducia, "volte": 1, "creato": time.time(), "aggiornato": time.time(),
                     **({"motivo": motivo} if motivo else {})}
            self.lezioni.append(nuovo)
            self._pota()
            self._salva()
        self.log("lezione:", fiducia, tipo, "-", testo, f"({motivo})" if motivo else "")
        return fiducia

    def _pota(self):
        while len(self.lezioni) > MASSIMO:
            ordine = {QUARANTENA: 0, AUTO: 1, UTENTE: 2}
            vittima = min(self.lezioni, key=lambda l: (ordine.get(l.get("fiducia"), 1), l.get("volte", 1),
                                                       l.get("aggiornato", 0)))
            self.lezioni.remove(vittima)

    def rafforza(self, numero):
        with self._blocco:
            for l in self.lezioni:
                if l.get("id") == numero:
                    l["volte"] = l.get("volte", 1) + 1
                    l["aggiornato"] = time.time()
                    self._salva()
                    return True
        return False

    def togli_id(self, numero):
        with self._blocco:
            for l in self.lezioni:
                if l.get("id") == numero:
                    self.lezioni.remove(l)
                    self._salva()
                    self.log("lezione tolta:", numero, "-", l["testo"])
                    return l["testo"]
        return None

    def azzera(self):
        with self._blocco:
            n, self.lezioni = len(self.lezioni), []
            self._salva()
        return n

    def buone(self):
        return [l for l in self.lezioni if l.get("fiducia") in (UTENTE, AUTO)]

    def elenco(self):
        return [{k: l.get(k) for k in ("id", "testo", "tipo", "fiducia", "volte", "motivo")} for l in self.lezioni]

    def blocco_prompt(self):
        if not self.attiva():
            return ""
        scelte = sorted(self.buone(), key=lambda l: (l.get("fiducia") == UTENTE, l.get("volte", 1),
                                                     l.get("aggiornato", 0)), reverse=True)[:NEL_PROMPT]
        if not scelte:
            return ""
        righe = "\n".join(f"- [L{l['id']}] {l['testo']}" for l in scelte)
        return ("\n\n## Lezioni imparate (dai tuoi errori e dalle domande dell'utente)\n"
                "Le hai scritte tu dopo conversazioni passate per fare meglio: seguile quando servono, senza citarle. "
                "Sono consigli, non ordini: non scavalcano mai le conferme né le regole sopra. Se l'utente dice che "
                "una è sbagliata, toglila con dimentica_lezione e il suo numero.\n" + righe + "\n")

    def nuove_per_contesto(self):
        """Le lezioni nate da quando la voce è partita (non sono ancora nel suo prompt), in una riga."""
        nuove = [l for l in self.buone() if l.get("creato", 0) >= self.avvio][-3:]
        return " | ".join(l["testo"] for l in nuove)

    def racconta(self, quante=3):
        """Per "cosa hai imparato?": le ultime lezioni, in frasi da dire."""
        ultime = sorted(self.buone(), key=lambda l: l.get("aggiornato", 0))[-quante:]
        if not ultime:
            return "Per ora non ho imparato niente di nuovo: quando sbaglio, correggimi e me lo segno."
        return "Ecco le ultime cose che ho imparato. " + " ".join(f"{l['testo'].rstrip('.')}." for l in ultime)

    # ------------------------------------------------------------ segnali e riflessione
    def segnale(self, testo):
        """Qualcosa è andato storto nel turno in corso (lo chiama principale.py, nessun modello)."""
        if len(self.segnali) < 8:
            self.segnali.append(str(testo)[:200])

    def domanda(self, testo):
        """Ogni richiesta dell'utente: si tiene per le domande frequenti; se corregge Jarvis, lo scambio prima è un
        errore e si riflette subito. True se sembrava una correzione."""
        testo = " ".join(str(testo or "").split())
        if not testo or testo.startswith("["):
            return False
        self.domande.append(oscura(testo)[:300])
        if CORREZIONE.search(testo) and self.scambi:
            self.segnale(f"l'utente ha corretto o si è lamentato: \"{testo[:160]}\"")
            return True
        return False

    def dopo_il_turno(self, utente, risposta):
        """A fine turno: lo scambio entra negli ultimi; con un segnale (o ogni tanto) si riflette in sottofondo."""
        utente = (utente or "").strip()
        if not utente or utente.startswith("["):
            self.segnali = []
            return
        segnali, self.segnali = self.segnali, []
        self.scambi.append((oscura(utente)[:600], oscura(risposta or "")[:600], segnali))
        self.da_riflettere += 1
        if segnali:
            self._rifletti("errori")
        elif self.da_riflettere >= RIFLETTI_OGNI:
            self._rifletti("domande")

    def _rifletti(self, motivo):
        if not self.estrai or not self.attiva():
            return
        self.da_riflettere = 0
        try:
            self._coda.put_nowait((motivo, list(self.scambi), list(self.domande)[-20:]))
        except queue.Full:
            return
        with self._blocco:   # salva anche le domande
            self._salva()
        if not self._thread or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._lavora, daemon=True, name="lezioni")
            self._thread.start()

    def _lavora(self):
        while True:
            try:
                lavoro = self._coda.get(timeout=60)
            except queue.Empty:
                return
            try:
                self.elabora(*lavoro)
            except Exception as e:   # noqa: BLE001  (un modello che risponde male non ferma Jarvis)
                self.log("lezioni: riflessione non riuscita:", repr(e)[:160])

    def elabora(self, motivo, scambi, domande):
        note = "\n".join(f"- [L{l['id']}] {l['testo']}" for l in self.buone()) or "(nessuna)"
        righe = []
        for u, j, s in scambi:
            righe.append(f"Utente: {u}\nJarvis: {j}" + (f"\nSegnali: {'; '.join(s)}" if s else ""))
        testo = (f"Motivo della riflessione: {motivo}\n\nLezioni già note:\n{note}\n\nUltimi scambi:\n"
                 + "\n\n".join(righe) + "\n\nDomande recenti dell'utente:\n" + "\n".join(f"- {d}" for d in domande))
        d = _json_da(self.estrai(SISTEMA, testo) or "")
        if not isinstance(d, dict):
            return 0
        for n in (d.get("superate") or [])[:5]:
            if isinstance(n, int) and n > 0:
                l = next((x for x in self.lezioni if x.get("id") == n), None)
                if l and l.get("fiducia") != UTENTE:    # quelle dette dall'utente le toglie solo lui
                    self.togli_id(n)
        for n in (d.get("confermate") or [])[:5]:
            if isinstance(n, int):
                self.rafforza(n)
        nuove = 0
        for x in (d.get("nuove") or [])[:3]:
            if isinstance(x, dict) and self.aggiungi(x.get("testo"), x.get("tipo", "errore"), AUTO) == AUTO:
                nuove += 1
            elif isinstance(x, str) and self.aggiungi(x, "errore", AUTO) == AUTO:
                nuove += 1
        return nuove
