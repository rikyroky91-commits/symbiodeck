"""Automazioni «quando succede X, fai Y» (punto 16 del piano di upgrade del 2026-12-23). Girano sul PC, senza Claude.

Quando (`quando.tipo`):
  gioco_inizio / gioco_fine    un gioco parte o finisce (`gioco`: parte del nome o del programma; vuoto = tutti)
  orario                       `ora` "HH:MM", `giorni` da 0 (lunedì) a 6; vuoto = tutti i giorni
  temperatura                  `sensore` "cpu" o "gpu" sopra `soglia` °C per `secondi`
  risveglio                    il PC torna dalla sospensione
  telefono_esce / telefono_arriva   `ip` del telefono sulla rete di casa (non risponde da 10 minuti / torna)
Fai (`azione`): gli stessi passi delle scorciatoie (sequenze.py), es. "alexa:abbassa le luci; attendi 500; apri:Discord".

Una regola non riparte prima di 60 s. Un'automazione non può rispondere «sì» a Jarvis: le conferme le dà l'utente.
"""
import copy
import ipaddress
import re
import threading
import time
from datetime import datetime

MASSIMO = 30
PAUSA = 60                 # secondi minimi fra due esecuzioni della stessa regola
ISTERESI = 5               # gradi sotto la soglia prima che la temperatura possa scattare di nuovo
OGNI_TELEFONO = 60         # un ping al minuto, solo se una regola lo chiede
ASSENZA = 600              # gli iPhone col blocco schermo spengono spesso il Wi-Fi: fuori casa solo dopo 10 minuti
TIPI = ("gioco_inizio", "gioco_fine", "orario", "temperatura", "risveglio", "telefono_esce", "telefono_arriva")


def _intero(v, minimo, massimo, cosa):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ValueError(f"{cosa}: serve un numero") from None
    if not minimo <= n <= massimo:
        raise ValueError(f"{cosa}: da {minimo} a {massimo}")
    return n


def pulisci_quando(q):
    if not isinstance(q, dict) or q.get("tipo") not in TIPI:
        raise ValueError("evento sconosciuto")
    t = q["tipo"]
    if t in ("gioco_inizio", "gioco_fine"):
        return {"tipo": t, "gioco": str(q.get("gioco") or "").strip()[:60]}
    if t == "orario":
        m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(q.get("ora") or "").strip())
        if not m:
            raise ValueError("orario: scrivilo come 21:30")
        giorni = q.get("giorni") or []
        if not isinstance(giorni, list):
            raise ValueError("giorni non validi")
        return {"tipo": t, "ora": f"{int(m[1]):02d}:{m[2]}",
                "giorni": sorted({_intero(g, 0, 6, "giorno") for g in giorni})}
    if t == "temperatura":
        if q.get("sensore") not in ("cpu", "gpu"):
            raise ValueError("temperatura: scegli cpu o gpu")
        return {"tipo": t, "sensore": q["sensore"], "soglia": _intero(q.get("soglia"), 40, 110, "soglia"),
                "secondi": _intero(q.get("secondi", 10), 1, 600, "secondi")}
    if t in ("telefono_esce", "telefono_arriva"):
        try:
            ip = ipaddress.IPv4Address(str(q.get("ip") or "").strip())
        except ValueError:
            raise ValueError("telefono: scrivi il suo indirizzo IP di casa") from None
        if not ip.is_private or ip.is_loopback:
            raise ValueError("telefono: serve un indirizzo della rete di casa")
        return {"tipo": t, "ip": str(ip)}
    return {"tipo": t}


def pulisci(regole, valida_azione):
    """Le regole come si salvano. `valida_azione(testo)` dà i passi letti (ValueError se non vanno)."""
    if not isinstance(regole, list) or len(regole) > MASSIMO:
        raise ValueError(f"al massimo {MASSIMO} automazioni")
    fuori = []
    for i, r in enumerate(regole):
        if not isinstance(r, dict):
            raise ValueError("automazione non valida")
        nome = str(r.get("nome") or f"Automazione {i + 1}").strip()[:40]
        azione = str(r.get("azione") or "").strip()
        try:
            quando = pulisci_quando(r.get("quando"))
            passi = valida_azione(azione)
        except ValueError as e:
            raise ValueError(f"{nome}: {e}") from None
        if ("jarvis", "si") in [tuple(p) if p[0] == "jarvis" else p[0] for p in passi]:
            raise ValueError(f"{nome}: un'automazione non può confermare al posto tuo (jarvis:sì)")
        fuori.append({"id": f"r{i}", "nome": nome, "attiva": bool(r.get("attiva", True)), "quando": quando,
                      "azione": azione})
    return fuori


def gioco_corrisponde(cercato, gioco):
    cercato = str(cercato or "").strip().lower()
    return not cercato or any(cercato in str((gioco or {}).get(k) or "").lower() for k in ("nome", "processo"))


class Motore:
    """`regole()` dà le regole di adesso, `esegui(regola)` le fa partire, `presente(ip)` dice se il telefono risponde."""

    def __init__(self, regole, esegui, log=lambda *a: None, presente=None, orologio=time.time, avvia=None):
        self.regole, self.esegui, self.log = regole, esegui, log
        self.presente, self.orologio = presente, orologio
        self._avvia = avvia or (lambda f: threading.Thread(target=f, daemon=True, name="automazione").start())
        self._ultima = {}          # chiave della regola -> quando è partita
        self._gioco = None
        self._minuto = None
        self._caldo = {}           # chiave -> da quando è sopra la soglia; "scattata" finché non si raffredda
        self._telefoni = {}        # ip -> {"in_casa", "visto"}
        self._prossimo_ping = 0
        self._ping_in_corso = False
        self.registro = []         # le ultime esecuzioni, per la pagina

    @staticmethod
    def _chiave(r):
        return repr((r["nome"], sorted(r["quando"].items(), key=str), r["azione"]))

    def _attive(self, *tipi):
        return [r for r in self.regole() if r.get("attiva") and r["quando"]["tipo"] in tipi]

    def _scatta(self, r, ora):
        k = self._chiave(r)
        if ora - self._ultima.get(k, -1e12) < PAUSA:
            return
        self._ultima[k] = ora
        r = copy.deepcopy(r)

        def fai():
            voce = {"nome": r["nome"], "t": ora, "ok": True, "errore": ""}
            try:
                self.esegui(r)
            except Exception as e:  # noqa: BLE001 - una regola sbagliata non deve fermare il pannello
                voce.update(ok=False, errore=str(e)[:200])
            self.log("automazione", r["nome"] + ":", "fatta" if voce["ok"] else voce["errore"])
            self.registro = (self.registro + [voce])[-30:]
        self._avvia(fai)

    def evento(self, tipo, gioco=None):
        """Un evento secco: gioco_inizio, gioco_fine, risveglio, telefono_*."""
        ora = self.orologio()
        for r in self._attive(tipo):
            if tipo.startswith("gioco") and not gioco_corrisponde(r["quando"]["gioco"], gioco):
                continue
            self._scatta(r, ora)

    def passo(self, dati, gioco):
        """Una volta al secondo: `dati` dei sensori e `gioco` in corso ({"nome", "processo"}) o None."""
        ora = self.orologio()
        if (gioco or {}).get("processo") != (self._gioco or {}).get("processo"):
            if self._gioco:
                self.evento("gioco_fine", self._gioco)
            if gioco:
                self.evento("gioco_inizio", gioco)
        self._gioco = dict(gioco) if gioco else None
        self._orari(ora)
        self._temperature(dati or {}, ora)
        self._telefoni_passo(ora)

    def _orari(self, ora):
        d = datetime.fromtimestamp(ora)
        minuto = d.strftime("%Y-%m-%d %H:%M")
        if minuto == self._minuto:
            return
        self._minuto = minuto
        for r in self._attive("orario"):
            q = r["quando"]
            if q["ora"] == minuto[-5:] and (not q["giorni"] or d.weekday() in q["giorni"]):
                self._scatta(r, ora)

    def _temperature(self, dati, ora):
        for r in self._attive("temperatura"):
            q, k = r["quando"], self._chiave(r)
            t = (dati.get(q["sensore"]) or {}).get("temp")
            if t is None:
                continue
            if t < q["soglia"]:
                # scattata: si riarma solo quando scende davvero; non ancora scattata: il conto riparte
                if self._caldo.get(k) != "scattata" or t <= q["soglia"] - ISTERESI:
                    self._caldo.pop(k, None)
                continue
            da = self._caldo.setdefault(k, ora)
            if da != "scattata" and ora - da >= q["secondi"]:
                self._caldo[k] = "scattata"
                self._scatta(r, ora)

    def _telefoni_passo(self, ora):
        if not self.presente or self._ping_in_corso or ora < self._prossimo_ping:
            return
        ip = {r["quando"]["ip"] for r in self._attive("telefono_esce", "telefono_arriva")}
        if not ip:
            return
        self._prossimo_ping = ora + OGNI_TELEFONO
        self._ping_in_corso = True

        def guarda():
            try:
                for i in ip:
                    self.telefono(i, bool(self.presente(i)))
            finally:
                self._ping_in_corso = False
        self._avvia(guarda)

    def telefono(self, ip, risponde):
        """Il primo giro impara soltanto dove sta il telefono: all'accensione del PC non parte niente."""
        ora = self.orologio()
        t = self._telefoni.get(ip)
        if t is None:
            self._telefoni[ip] = {"in_casa": risponde, "visto": ora}
            return
        if risponde:
            t["visto"] = ora
            if not t["in_casa"]:
                t["in_casa"] = True
                self._telefono_evento("telefono_arriva", ip, ora)
        elif t["in_casa"] and ora - t["visto"] >= ASSENZA:
            t["in_casa"] = False
            self._telefono_evento("telefono_esce", ip, ora)

    def _telefono_evento(self, tipo, ip, ora):
        for r in self._attive(tipo):
            if r["quando"]["ip"] == ip:
                self._scatta(r, ora)

    def dopo_sospensione(self):
        """Mentre il PC dormiva nessuno ha guardato i telefoni: si ricomincia, senza finte uscite di casa."""
        self._telefoni.clear()
        self._caldo.clear()
        self.evento("risveglio")
