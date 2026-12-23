"""Riepilogo automatico della sessione di gioco dai sensori di pannello.py (FEAT-10).

Accumula i campioni (FPS da RTSS/Afterburner, temperature GPU/CPU, watt, processo in primo
piano) mentre un gioco è attivo, tollera brevi pause/alt-tab (`fine_pausa`), e alla chiusura
genera un riepilogo strutturato per una scheda di Jarvis e per il comando vocale a 0 token.
"""
from collections import Counter
import time

PROCESSI_ESCLUSI = frozenset({
    "explorer.exe", "dwm.exe", "shellexperiencehost.exe", "searchhost.exe",
    "startmenuexperiencehost.exe", "applicationframehost.exe", "taskmgr.exe",
    "python.exe", "pythonw.exe", "javaw.exe",
})
CONFERMA = 10           # secondi di FPS prima di dire "è partito un gioco" (automazioni e tablet)
MAX_CAMPIONI_FPS = 14_400  # ~4 ore a 1 campione/s


def _nome_gioco(primo_piano):
    titolo = str((primo_piano or {}).get("titolo") or "").strip()
    proc = str((primo_piano or {}).get("processo") or "").strip()
    if titolo:
        return titolo[:40]
    if proc:
        return proc.removesuffix(".exe")[:40]
    return "Gioco"


def _formatta_durata(secondi: int) -> str:
    minuti = max(1, round(secondi / 60))
    ore, resto = divmod(minuti, 60)
    if ore and resto:
        return f"{ore}h {resto}m"
    if ore:
        return f"{ore}h"
    return f"{minuti} min"


class TracciatoreGioco:
    """Rileva inizio e fine delle sessioni di gioco e ne calcola le statistiche."""

    def __init__(self, min_durata=180, fine_pausa=25):
        self.min_durata = float(min_durata)
        self.fine_pausa = float(fine_pausa)
        self.ultimo = None
        self._attiva = None

    def _gioco_attivo(self, dati):
        fps = (dati.get("fps") or {}).get("ora")
        if fps is None or fps <= 5:
            return False
        primo = dati.get("primo_piano") or {}
        proc = str(primo.get("processo") or "").strip().lower()
        if proc in PROCESSI_ESCLUSI:
            return False
        return True

    def campiona(self, dati: dict, ora=None):
        """Aggiorna lo stato con una lettura di Sensori.lettura(). Ritorna il riepilogo alla chiusura."""
        if not isinstance(dati, dict):
            return None
        adesso = float(ora if ora is not None else dati.get("t") or time.time())
        if self._gioco_attivo(dati):
            fps = float((dati.get("fps") or {})["ora"])
            gpu = dati.get("gpu") or {}
            cpu = dati.get("cpu") or {}
            primo = dati.get("primo_piano") or {}
            s = self._attiva
            if s is None:
                s = self._attiva = {
                    "inizio": adesso,
                    "ultimo_attivo": adesso,
                    "fps": [],
                    "nomi": Counter(),
                    "processi": Counter(),
                    "gpu_temp_max": None,
                    "cpu_temp_max": None,
                    "gpu_watt_max": None,
                    "somme": {},
                }
            s["ultimo_attivo"] = adesso
            if len(s["fps"]) < MAX_CAMPIONI_FPS:
                s["fps"].append(fps)
            nome = _nome_gioco(primo)
            if nome != "Gioco":
                s["nomi"][nome] += 1
            proc = str(primo.get("processo") or "").strip()
            if proc:
                s["processi"][proc] += 1
            for chiave_dst, val in (
                ("gpu_temp_max", gpu.get("temp")),
                ("cpu_temp_max", cpu.get("temp")),
                ("gpu_watt_max", gpu.get("watt")),
            ):
                if val is not None:
                    v = float(val)
                    if s[chiave_dst] is None or v > s[chiave_dst]:
                        s[chiave_dst] = v
            for chiave, val in (("gpu_temp_media", gpu.get("temp")), ("cpu_temp_media", cpu.get("temp")),
                                ("gpu_watt_medi", gpu.get("watt")), ("cpu_watt_medi", cpu.get("watt"))):
                if val is not None:
                    somma, n = s["somme"].get(chiave, (0.0, 0))
                    s["somme"][chiave] = (somma + float(val), n + 1)
            return None

        if self._attiva is not None and adesso - self._attiva["ultimo_attivo"] >= self.fine_pausa:
            return self.chiudi()
        return None

    def in_corso(self):
        """Il gioco di adesso ({"nome", "processo"}) o None. Resta durante un alt-tab breve (`fine_pausa`)."""
        s = self._attiva
        if not s or s["ultimo_attivo"] - s["inizio"] < CONFERMA:
            return None
        return {"nome": s["nomi"].most_common(1)[0][0] if s["nomi"] else "Gioco",
                "processo": s["processi"].most_common(1)[0][0] if s["processi"] else ""}

    def chiudi(self):
        """Chiude la sessione in corso (se valida, ritorna il riepilogo e aggiorna self.ultimo)."""
        s = self._attiva
        self._attiva = None
        if not s:
            return None
        durata = s["ultimo_attivo"] - s["inizio"]
        fps = s["fps"]
        if durata < self.min_durata or len(fps) < 5:
            return None
        ordinati = sorted(fps)
        idx_low1 = max(0, int(len(ordinati) * 0.01))
        riepilogo = {
            "gioco": s["nomi"].most_common(1)[0][0] if s["nomi"] else "Gioco",
            "processo": s["processi"].most_common(1)[0][0] if s["processi"] else "",
            "inizio": round(s["inizio"], 1),
            "fine": round(s["ultimo_attivo"], 1),
            "durata_s": int(round(durata)),
            "fps_medi": round(sum(fps) / len(fps), 1),
            "fps_min": round(ordinati[0], 1),
            "fps_max": round(ordinati[-1], 1),
            "fps_low1": round(ordinati[idx_low1], 1),
            "gpu_temp_max": round(s["gpu_temp_max"], 1) if s["gpu_temp_max"] is not None else None,
            "cpu_temp_max": round(s["cpu_temp_max"], 1) if s["cpu_temp_max"] is not None else None,
            "gpu_watt_max": round(s["gpu_watt_max"], 1) if s["gpu_watt_max"] is not None else None,
        }
        riepilogo.update({k: round(somma / n, 1) for k, (somma, n) in s["somme"].items()})
        self.ultimo = riepilogo
        return riepilogo


def scheda(riepilogo: dict) -> dict:
    """Compone una scheda compatibile con jarvis/schede.py per tablet e visore."""
    gioco = str(riepilogo.get("gioco") or "Gioco")[:40]
    durata = _formatta_durata(int(riepilogo.get("durata_s") or 0))
    voci = [
        {"nome": "Durata", "valore": durata},
        {"nome": "FPS medi", "valore": f"{round(float(riepilogo.get('fps_medi') or 0))}"},
        {"nome": "1% low", "valore": f"{round(float(riepilogo.get('fps_low1') or 0))}"},
    ]
    if riepilogo.get("gpu_temp_max") is not None:
        voci.append({"nome": "GPU max", "valore": f"{round(float(riepilogo['gpu_temp_max']))} °C"})
    if riepilogo.get("cpu_temp_max") is not None:
        voci.append({"nome": "CPU max", "valore": f"{round(float(riepilogo['cpu_temp_max']))} °C"})
    if riepilogo.get("gpu_watt_max") is not None:
        voci.append({"nome": "GPU picco", "valore": f"{round(float(riepilogo['gpu_watt_max']))} W"})
    return {
        "titolo": f"Sessione conclusa · {gioco}",
        "blocchi": [{"tipo": "valori", "voci": voci[:8]}],
    }


def frase(riepilogo: dict | None) -> str:
    """Frase sintetica per la risposta vocale a zero token."""
    if not riepilogo:
        return "Non ho ancora registrato una sessione di gioco."
    gioco = str(riepilogo.get("gioco") or "gioco")
    durata = _formatta_durata(int(riepilogo.get("durata_s") or 0))
    fps = round(float(riepilogo.get("fps_medi") or 0))
    low1 = round(float(riepilogo.get("fps_low1") or 0))
    parti = [f"Ultima sessione su {gioco}: {durata}, media di {fps} FPS (1% low {low1})"]
    if riepilogo.get("gpu_temp_max") is not None:
        parti.append(f"scheda video al massimo a {round(float(riepilogo['gpu_temp_max']))} gradi")
    return ", ".join(parti) + "."
