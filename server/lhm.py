"""Temperatura, consumo e frequenza della CPU da LibreHardwareMonitor, quando Afterburner non c'è (dal 2026-12-11).

Senza MSI Afterburner il pannello ripiega su psutil e nvidia-smi, che non danno la temperatura della CPU. Se è
aperto LibreHardwareMonitor (MPL-2.0, https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) con il suo
"Remote Web Server" acceso (Options -> Remote Web Server -> Run, porta 8085), il pannello legge da lì
/data.json: solo libreria standard, nessun driver caricato da noi.

Usa una versione recente di LibreHardwareMonitor: dal 2025 legge i sensori con il driver PawnIO al posto del vecchio
WinRing0, che Windows Defender segnala come vulnerabile.
"""
import json
import re
import time
import urllib.request

URL = "http://127.0.0.1:8085/data.json"
_NUMERO = re.compile(r"-?\d[\d.,]*")
# in ordine di preferenza: il primo nome trovato vince
TEMPERATURE = ("core (tctl/tdie)", "cpu package", "package", "tctl", "core average", "core max", "cpu")
POTENZE = ("package", "cpu package", "cpu")


def _valore(testo):
    """ "71,5 °C" -> 71.5; "4.950,0 MHz" e "4,950.0 MHz" -> 4950.0 (l'ultimo separatore è quello dei decimali)."""
    m = _NUMERO.search(str(testo or ""))
    if not m:
        return None
    n = m.group(0).rstrip(".,")
    decimale = max(n.rfind("."), n.rfind(","))
    if decimale >= 0 and ("." in n[:decimale] or "," in n[:decimale] or len(n) - decimale - 1 != 3):
        n = n[:decimale].replace(".", "").replace(",", "") + "." + n[decimale + 1:]
    else:
        n = n.replace(".", "").replace(",", "")
    try:
        return float(n)
    except ValueError:
        return None


def _sensori(nodo, cpu=False):
    """Tutti i sensori sotto le CPU: (tipo, nome, valore)."""
    sid = str(nodo.get("SensorId") or "")
    if sid:
        if cpu or re.match(r"^/(amdcpu|intelcpu|cpu)/", sid):
            parti = sid.split("/")
            tipo = str(nodo.get("Type") or (parti[3] if len(parti) > 3 else "")).lower()
            yield tipo, str(nodo.get("Text") or "").strip().lower(), _valore(nodo.get("Value"))
        return
    immagine = str(nodo.get("ImageURL") or "").lower()
    sotto_cpu = cpu or "cpu" in immagine
    for figlio in nodo.get("Children") or []:
        yield from _sensori(figlio, sotto_cpu)


def interpreta(dati):
    """data.json -> {"temp", "watt", "clock"} della CPU (None dove manca)."""
    sensori = [s for s in _sensori(dati) if s[2] is not None]
    temp = watt = None
    temperature = {n: v for t, n, v in sensori if t == "temperature"}
    for nome in TEMPERATURE:
        if nome in temperature:
            temp = temperature[nome]
            break
    if temp is None and temperature:
        temp = max(temperature.values())
    potenze = {n: v for t, n, v in sensori if t == "power"}
    for nome in POTENZE:
        if nome in potenze:
            watt = potenze[nome]
            break
    frequenze = [v for t, n, v in sensori if t == "clock" and n.startswith("core #") and v > 0]
    clock = sum(frequenze) / len(frequenze) if frequenze else None
    return {"temp": temp, "watt": watt, "clock": clock}


class LibreHardwareMonitor:
    """Lettura con cache di 2 s; se non risponde si riprova dopo 30 s (non rallenta il campionatore)."""

    def __init__(self, url=URL, attesa=0.4, adesso=time.monotonic):
        self.url = url
        self.attesa = attesa
        self.adesso = adesso
        self.ultima = None
        self.quando = -1e9
        self.fallito = -1e9

    def leggi(self):
        ora = self.adesso()
        if self.ultima is not None and ora - self.quando < 2:
            return self.ultima
        if ora - self.fallito < 30:
            return None
        try:
            with urllib.request.urlopen(self.url, timeout=self.attesa) as r:
                self.ultima = interpreta(json.loads(r.read().decode("utf-8", "replace")))
            self.quando = ora
            return self.ultima
        except (OSError, ValueError):
            self.fallito = ora
            self.ultima = None
            return None
