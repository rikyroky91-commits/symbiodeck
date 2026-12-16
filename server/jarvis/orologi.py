"""Orologi del pilota: dove va il tempo di ogni azione e di ogni compito (dal 2026-12-16).

Idea da Freefall (https://github.com/walidboulanouar/freefall, MIT, «six clocks», `telemetry.py`, `freefall replay`
e `BENCHMARKS.md`), riscritta. Per ogni azione del pilota si segnano, in millisecondi:
- osservazione: età del fotogramma più recente che il modello aveva quando ha deciso;
- inferenza: dalla risposta precedente (o dalla richiesta) alla chiamata dello strumento: il tempo del modello;
- guardia: controllo delle conferme (senza l'attesa di un «sì» detto a voce, che conta a parte);
- azione: l'esecuzione sullo schermo (clic, tasti, UIA);
- assestamento: attesa che lo schermo cambi e fotogramma nuovo mandato;
- totale.
Per ogni compito: richiesta → primo segno (feedback), → primo puntamento (trova o clic), → prima azione, → prima
risposta scritta o detta, → fine. Tutto resta sul PC, nella cartella `orologi` dei dati di ogni motore
(jarvis-dati/.../pilota/live/orologi/AAAA-MM-GG.jsonl): niente telemetria.

`python -m jarvis.orologi [giorni]` (dalla cartella server) stampa la tabella con mediane e 95° percentile.
"""
import json
import sys
import threading
import time
from pathlib import Path

DATI = Path(__file__).resolve().parent.parent / "jarvis-dati"
TAPPE = ("feedback", "puntatore", "azione", "risposta")
VOCI_AZIONE = ("osservazione", "inferenza", "guardia", "azione", "assestamento", "totale")
_blocco = threading.Lock()


class Orologi:
    def __init__(self, motore, cartella, ora=time.monotonic, scrivi=True):
        self.motore = motore
        self.cartella = Path(cartella)
        self._ora = ora
        self._scrivi = scrivi
        self.t0 = None
        self.tappe = {}
        self.azioni = []

    def inizio(self, t0=None):
        self.t0 = self._ora() if t0 is None else t0
        self.tappe = {}
        self.azioni = []
        return self

    def ms(self, da, a=None):
        return round(((self._ora() if a is None else a) - da) * 1000)

    def segna(self, tappa):
        """Prima volta che succede una tappa del compito (le volte dopo non contano)."""
        if self.t0 is not None and tappa not in self.tappe:
            self.tappe[tappa] = self.ms(self.t0)

    def azione(self, strumento, **misure):
        riga = {"strumento": strumento}
        riga.update({k: int(v) for k, v in misure.items() if v is not None})
        self.azioni.append(riga)
        return riga

    def fine(self, esito):
        """Riepilogo del compito; lo aggiunge al registro del giorno. None se non era iniziato."""
        if self.t0 is None:
            return None
        riepilogo = {"quando": time.strftime("%Y-%m-%d %H:%M:%S"), "motore": self.motore, "esito": esito,
                     "fine": self.ms(self.t0), **self.tappe, "n_azioni": len(self.azioni), "azioni": self.azioni}
        self.t0 = None
        if self._scrivi:
            try:
                self.cartella.mkdir(parents=True, exist_ok=True)
                with _blocco, open(self.cartella / f"{time.strftime('%Y-%m-%d')}.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps(riepilogo, ensure_ascii=False) + "\n")
            except OSError:
                pass
        return riepilogo


def riga_log(r) -> str:
    """Una riga per il log di Jarvis."""
    tappe = " ".join(f"{k}={r[k]}ms" for k in TAPPE if k in r)
    return f"[OROLOGI] motore={r['motore']} esito={r['esito']} {tappe} fine={r['fine']}ms azioni={r['n_azioni']}"


def percentile(valori, p):
    v = sorted(valori)
    if not v:
        return None
    k = (len(v) - 1) * p / 100
    i = int(k)
    return round(v[i] + (v[min(i + 1, len(v) - 1)] - v[i]) * (k - i))


def leggi(radice=None, giorni=1):
    """I compiti degli ultimi `giorni` giorni da tutte le cartelle `orologi` sotto `radice` (jarvis-dati)."""
    radice = Path(radice) if radice else DATI
    file = [f for f in radice.rglob("*.jsonl") if f.parent.name == "orologi"]
    giorni_visti = sorted({f.stem for f in file})[-max(1, int(giorni)):]
    righe = []
    for f in sorted(f for f in file if f.stem in giorni_visti):
        for linea in f.read_text(encoding="utf-8").splitlines():
            try:
                righe.append(json.loads(linea))
            except ValueError:
                continue
    return righe


def tabella(righe) -> str:
    """Mediana / 95° percentile per motore delle tappe dei compiti e delle voci delle azioni."""
    if not righe:
        return "Nessun compito registrato."
    out = []
    for motore in sorted({r.get("motore", "?") for r in righe}):
        rr = [r for r in righe if r.get("motore") == motore]
        out.append(f"## {motore}: {len(rr)} compiti, ok {sum(r.get('esito') == 'ok' for r in rr)}")
        out.append("| tappa (ms dalla richiesta) | p50 | p95 |")
        out.append("|---|---:|---:|")
        for k in TAPPE + ("fine",):
            v = [r[k] for r in rr if isinstance(r.get(k), (int, float))]
            if v:
                out.append(f"| {k} | {percentile(v, 50)} | {percentile(v, 95)} |")
        azioni = [a for r in rr for a in r.get("azioni") or []]
        if azioni:
            out.append("| voce di ogni azione (ms) | p50 | p95 |")
            out.append("|---|---:|---:|")
            for k in VOCI_AZIONE:
                v = [a[k] for a in azioni if isinstance(a.get(k), (int, float))]
                if v:
                    out.append(f"| {k} | {percentile(v, 50)} | {percentile(v, 95)} |")
        out.append("")
    return "\n".join(out).rstrip()


if __name__ == "__main__":
    print(tabella(leggi(giorni=int(sys.argv[1]) if len(sys.argv) > 1 else 1)))
