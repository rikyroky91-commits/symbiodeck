"""Storico delle partite (punto 18 del piano di upgrade del 2026-12-23): i riepiloghi di sessione_gioco.py restano su
disco, e un «segno» (es. "montato il 5800X3D") divide le partite in prima e dopo per confrontarle, gioco per gioco."""
import json
import os
import threading
import time
from pathlib import Path

MASSIMO = 1000
MASSIMO_SEGNI = 30
MISURE = ("fps_medi", "fps_low1", "gpu_temp_media", "cpu_temp_media", "gpu_watt_medi", "cpu_watt_medi",
          "gpu_temp_max", "cpu_temp_max", "gpu_watt_max")


class Storico:
    def __init__(self, file, orologio=time.time):
        self.file, self.orologio = Path(file), orologio
        self._blocco = threading.RLock()
        self.partite, self.segni = [], []
        self._carica()

    def _carica(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            self.partite = [p for p in d.get("partite", []) if isinstance(p, dict) and "inizio" in p][-MASSIMO:]
            self.segni = [s for s in d.get("segni", []) if isinstance(s, dict) and "t" in s][-MASSIMO_SEGNI:]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError):
            try:                                  # rovinato: si tiene da parte invece di scriverci sopra
                os.replace(self.file, self.file.with_suffix(".rovinato"))
            except OSError:
                pass

    def _salva(self):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"partite": self.partite, "segni": self.segni}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.file)

    @property
    def ultima(self):
        return self.partite[-1] if self.partite else None

    def aggiungi(self, riepilogo):
        with self._blocco:
            self.partite = (self.partite + [dict(riepilogo)])[-MASSIMO:]
            self._salva()

    def segna(self, testo):
        testo = " ".join(str(testo or "").split())[:60]
        if not testo:
            raise ValueError("scrivi cosa hai cambiato")
        with self._blocco:
            s = {"t": round(self.orologio(), 1), "testo": testo}
            self.segni = (self.segni + [s])[-MASSIMO_SEGNI:]
            self._salva()
            return s

    def togli_segno(self, t):
        with self._blocco:
            prima = len(self.segni)
            self.segni = [s for s in self.segni if s["t"] != t]
            if len(self.segni) == prima:
                raise ValueError("segno non trovato")
            self._salva()

    def confronto(self, t):
        """Gioco per gioco, le medie prima e dopo il segno `t` (pesate sulla durata), fra i segni vicini: così una
        modifica non si prende i meriti di un'altra. Solo i giochi con partite da tutte e due le parti."""
        with self._blocco:
            tempi = sorted(s["t"] for s in self.segni)
            if t not in tempi:
                raise ValueError("segno non trovato")
            i = tempi.index(t)
            da, a = tempi[i - 1] if i else 0, tempi[i + 1] if i + 1 < len(tempi) else float("inf")
            gruppi = {}
            for p in self.partite:
                if da <= p["inizio"] < a:
                    chiave = str(p.get("processo") or p.get("gioco")).lower()
                    g = gruppi.setdefault(chiave, {"gioco": p.get("gioco"), "prima": [], "dopo": []})
                    g["gioco"] = p.get("gioco") or g["gioco"]
                    g["prima" if p["inizio"] < t else "dopo"].append(p)
        return [{"gioco": g["gioco"], "prima": _medie(g["prima"]), "dopo": _medie(g["dopo"])}
                for g in gruppi.values() if g["prima"] and g["dopo"]]

    def per_pagina(self, quante=100):
        with self._blocco:
            return {"partite": self.partite[-quante:][::-1], "segni": self.segni[::-1], "totale": len(self.partite)}


def _medie(partite):
    fuori = {"partite": len(partite), "durata_s": sum(p.get("durata_s") or 0 for p in partite)}
    for m in MISURE:
        v = [(p[m], max(1, p.get("durata_s") or 1)) for p in partite if p.get(m) is not None]
        fuori[m] = round(sum(x * d for x, d in v) / sum(d for _, d in v), 1) if v else None
    return fuori
