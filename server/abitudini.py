"""Proposte dalle abitudini (dal 2026-12-11): il pannello nota le sequenze che ripeti a mano (stesse app e stessi
comandi della casa, uno dopo l'altro, in giorni diversi) e propone di metterle su un pulsante solo, come
scorciatoia a più passi (sequenze.py). Niente modelli né token: si contano le sequenze, sul PC.

Idea da "Built for you" di DodaiOS (ex Personal Jarvis, Apache 2.0, https://github.com/PersonalJarvis/PersonalJarvis):
lì l'assistente nota le azioni ripetute e propone una routine, visibile e annullabile. Qui riscritta piccola:
  - si registrano solo i tocchi del pannello (app, comandi della casa), già nel formato dei passi
    ("apri:Steam", "alexa:spegni le luci");
  - azioni a meno di CATENA secondi l'una dall'altra fanno una catena; dentro le catene si contano le sequenze
    consecutive di 2-4 passi diversi;
  - una sequenza si propone se è capitata in almeno GIORNI_MINIMI giorni diversi degli ultimi FINESTRA_GIORNI,
    non è già una scorciatoia e non l'hai rifiutata. Una proposta alla volta, la più frequente.
I dati stanno in server/abitudini.json (fuori da git), solo gli ultimi 30 giorni.
"""
import json
import os
import threading
import time
from collections import defaultdict
from pathlib import Path

CATENA = 180            # secondi: due azioni più vicine di così sono "di seguito"
FINESTRA_GIORNI = 14
GIORNI_MINIMI = 3
CONSERVA = 30 * 86400
MAX_AZIONI = 3000
LUNGHEZZE = (2, 3, 4)


def _giorno(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def _norma(testo):
    return "; ".join(p.strip().lower() for p in str(testo or "").split(";") if p.strip())


class Abitudini:
    def __init__(self, file=None, adesso=time.time):
        self.file = Path(file) if file else None
        self.adesso = adesso
        self.blocco = threading.Lock()
        self.azioni = []          # [[t, passo]]
        self.rifiutate = []       # testi normalizzati
        self._carica()

    def _carica(self):
        if not self.file or not self.file.exists():
            return
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            self.azioni = [[float(t), str(p)] for t, p in d.get("azioni", []) if p][-MAX_AZIONI:]
            self.rifiutate = [str(x) for x in d.get("rifiutate", [])][-200:]
        except (OSError, ValueError, TypeError):
            pass

    def _salva(self):
        if not self.file:
            return
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"azioni": self.azioni, "rifiutate": self.rifiutate}, ensure_ascii=False),
                           encoding="utf-8")
            os.replace(tmp, self.file)
        except OSError:
            pass

    def registra(self, passo):
        """Un'azione fatta a mano dal pannello, già come passo di una scorciatoia ("apri:Steam")."""
        passo = " ".join(str(passo or "").split())[:120]
        if not passo or ";" in passo:
            return
        ora = self.adesso()
        with self.blocco:
            if self.azioni and self.azioni[-1][1] == passo and ora - self.azioni[-1][0] < CATENA:
                self.azioni[-1][0] = ora          # lo stesso tocco ripetuto subito: conta una volta
            else:
                self.azioni.append([ora, passo])
            limite = ora - CONSERVA
            self.azioni = [a for a in self.azioni if a[0] >= limite][-MAX_AZIONI:]
            self._salva()

    def _catene(self, dal):
        catene, corrente, prima = [], [], None
        for t, p in self.azioni:
            if t < dal:
                continue
            if prima is not None and t - prima > CATENA:
                catene.append(corrente)
                corrente = []
            corrente.append((t, p))
            prima = t
        if corrente:
            catene.append(corrente)
        return catene

    def proposte(self, scorciatoie=(), quante=1):
        """Le sequenze da proporre: [{"passi": [...], "testo": "apri:Steam; alexa:…", "giorni": n, "volte": n,
        "nome": "Steam + luci"}], la più frequente prima. `scorciatoie`: i testi ("tasti") di quelle che ci sono."""
        esistenti = {_norma(s) for s in scorciatoie}
        with self.blocco:
            catene = self._catene(self.adesso() - FINESTRA_GIORNI * 86400)
            rifiutate = set(self.rifiutate)
        giorni, volte = defaultdict(set), defaultdict(int)
        for catena in catene:
            passi = [p for _t, p in catena]
            for n in LUNGHEZZE:
                for i in range(len(passi) - n + 1):
                    seq = tuple(passi[i:i + n])
                    if len(set(seq)) < n:         # "apri A, apri B, apri A": non è un'abitudine chiara
                        continue
                    giorni[seq].add(_giorno(catena[i][0]))
                    volte[seq] += 1
        candidate = []
        for seq, g in giorni.items():
            testo = "; ".join(seq)
            if len(g) < GIORNI_MINIMI or _norma(testo) in esistenti or _norma(testo) in rifiutate:
                continue
            candidate.append({"passi": list(seq), "testo": testo, "giorni": len(g), "volte": volte[seq],
                              "nome": _nome(seq)})
        # le più frequenti; a parità la più lunga (contiene le più corte)
        candidate.sort(key=lambda c: (-c["giorni"], -len(c["passi"]), -c["volte"]))
        scelte = []
        for c in candidate:
            if any(_contenuta(c["passi"], s["passi"]) for s in scelte):
                continue
            scelte.append(c)
            if len(scelte) >= quante:
                break
        return scelte

    def rifiuta(self, testo):
        """Non riproporla più."""
        with self.blocco:
            n = _norma(testo)
            if n and n not in self.rifiutate:
                self.rifiutate.append(n)
                self._salva()


def _contenuta(piccola, grande):
    n = len(piccola)
    return any(grande[i:i + n] == piccola for i in range(len(grande) - n + 1))


def _nome(seq):
    parti = []
    for p in seq:
        tipo, _, cosa = p.partition(":")
        cosa = cosa.strip()
        if tipo == "alexa":
            cosa = cosa.replace("accendi ", "").replace("spegni ", "").replace("le ", "").replace("la ", "")
        parti.append(cosa[:12] or tipo)
    return " + ".join(parti)[:30]
