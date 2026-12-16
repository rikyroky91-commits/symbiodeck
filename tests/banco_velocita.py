"""Banco di velocità del pilota, senza rete né modello (dal 2026-12-16).

Idea da Freefall (https://github.com/walidboulanouar/freefall, MIT, `scripts/bench_speed.py` e `BENCHMARKS.md`):
la catena vera (PilotaLive, guardia, trova, flusso dello schermo, orologi) con un modello finto che risponde dopo
un tempo fisso ± variazione, uno schermo finto che esegue in 20 ms e UI Automation finta. Misura quanto aggiunge
la nostra parte al tempo del modello, per scenario, con mediana e 95° percentile dagli orologi (orologi.py).

    python tests/banco_velocita.py [--giri 30] [--modello-ms 900] [--seme 1] [--salva]

Scenari: clic_trova (trova con azione: UIA → clic), clic_libero (coordinate del modello), risposta (solo testo),
istantaneo («scorri giù», nessun modello). Con --salva il risultato va in docs/banco-velocita/AAAA-MM-GG.json.
"""
import argparse
import json
import queue
import random
import sys
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image as PILImage

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from jarvis import istantanei, orologi, pilota_live, trova  # noqa: E402

RADICE = Path(__file__).resolve().parent.parent


class ModelloFinto:
    """WebSocket finto: setup subito; alla richiesta e a ogni risposta di strumento il «modello» risponde dopo
    modello_ms (± variazione) con il passo successivo del copione."""

    def __init__(self, copione, modello_ms, variazione, rnd):
        self._copione = list(copione)
        self._coda = queue.Queue()
        self._ms = modello_ms
        self._var = variazione
        self._rnd = rnd
        self.aperto = True

    def _dopo(self, msg):
        ritardo = self._ms * (1 + self._rnd.uniform(-self._var, self._var)) / 1000
        threading.Timer(ritardo, self._coda.put, args=(msg,)).start()

    def invia_json(self, obj):
        if "setup" in obj:
            self._coda.put({"setupComplete": {}})
        elif ("clientContent" in obj or "toolResponse" in obj) and self._copione:
            self._dopo(self._copione.pop(0))

    def ricevi_json(self, timeout=1.0):
        try:
            return self._coda.get(timeout=timeout)
        except queue.Empty:
            return pilota_live.IN_ATTESA

    def chiudi(self):
        self.aperto = False


class SchermoFinto:
    def clic(self, x, y, pulsante="sinistro", doppio=False, guarda=True):
        time.sleep(0.02)
        return "clic ok"

    def scorri_qui(self, scatti):
        time.sleep(0.02)
        return "scorso"


def _fine(testo):
    return {"serverContent": {"modelTurn": {"parts": [{"text": testo}]}, "turnComplete": True}}


COPIONI = {
    "clic_trova": [{"toolCall": {"functionCalls": [{"id": "1", "name": "trova",
                                                    "args": {"descrizione": "il pulsante Invia", "azione": "clic"}}]}},
                   _fine("Fatto.")],
    "clic_libero": [{"toolCall": {"functionCalls": [{"id": "1", "name": "clic", "args": {"x": 500, "y": 500}}]}},
                    _fine("Fatto.")],
    "risposta": [_fine("Sullo schermo c'è il Blocco note aperto.")],
}


def giro_live(scenario, modello_ms, variazione, rnd):
    fatto = threading.Event()
    with tempfile.TemporaryDirectory() as tmp:
        pl = pilota_live.PilotaLive(
            Path(tmp), {"conferme": "irreversibili", "velocita_pilota": "normale",
                        "coordinate_live": "libere" if scenario == "clic_libero" else "trova"},
            1, "k", Path(tmp) / "c.json",
            ws_factory=lambda: ModelloFinto(COPIONI[scenario], modello_ms, variazione, rnd),
            strumenti_mod=SchermoFinto(), solo_testo=True,
            cattura_fn=lambda: PILImage.new("RGB", (1920, 1080), (30, 30, 30)),
            candidati_uia=lambda: [trova.Candidato("Invia", "ButtonControl", 1700, 1000, 80, 30)])
        pl._chiedi_conferma_jarvis = lambda *a, **k: True
        pl.ascoltatori(lambda t: None, lambda a: None, lambda r, e: fatto.set())
        pl.chiedi("prova")
        if not fatto.wait(30):
            raise RuntimeError(f"{scenario}: nessuna fine in 30 s")
        pl.ferma()
        return pl.ultimi_orologi


def giro_istantaneo():
    ist = istantanei.Istantanei(schermo=SchermoFinto(), processo_davanti=lambda: "notepad.exe")
    oro = orologi.Orologi("istantaneo", ".", scrivi=False).inizio()
    passi = ist.capisci("scorri giù")
    oro.segna("feedback")
    ist.esegui(passi)
    oro.segna("azione")
    return oro.fine("ok")


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--giri", type=int, default=30)
    a.add_argument("--modello-ms", type=int, default=900)
    a.add_argument("--variazione", type=float, default=0.15)
    a.add_argument("--seme", type=int, default=1)
    a.add_argument("--salva", action="store_true")
    a.add_argument("--scenari", default="clic_trova,clic_libero,risposta,istantaneo")
    o = a.parse_args(argv)
    rnd = random.Random(o.seme)
    risultati = {}
    for scenario in o.scenari.split(","):
        righe = []
        for _ in range(o.giri):
            righe.append(giro_istantaneo() if scenario == "istantaneo"
                         else giro_live(scenario, o.modello_ms, o.variazione, rnd))
        for r in righe:
            r["motore"] = scenario
        risultati[scenario] = righe
    tutte = [r for rr in risultati.values() for r in rr]
    intestazione = (f"Banco di velocità: {o.giri} giri per scenario, modello finto {o.modello_ms} ms "
                    f"±{o.variazione:.0%}, seme {o.seme}, {time.strftime('%Y-%m-%d')}, Python {sys.version.split()[0]}")
    print(intestazione)
    print(orologi.tabella(tutte))
    if o.salva:
        cartella = RADICE / "docs" / "banco-velocita"
        cartella.mkdir(parents=True, exist_ok=True)
        f = cartella / f"{time.strftime('%Y-%m-%d')}.json"
        f.write_text(json.dumps({"parametri": vars(o), "intestazione": intestazione, "giri": risultati},
                                ensure_ascii=False, indent=1), encoding="utf-8")
        print("salvato in", f)
    return risultati


if __name__ == "__main__":
    main()
