"""Limitatore di carica del tablet (dal 2026-11-29): lo SHIELD sta sempre attaccato al cavo USB del PC e una
batteria tenuta al 100% giorno e notte si gonfia e si consuma. Il pannello ferma la carica all'87% e la fa
ripartire all'80%; in mezzo il tablet va con la corrente del cavo e la batteria resta ferma.

Come: il caricatore del tablet (bq2419x, sul bus i2c-1 all'indirizzo 0x6b) ha un file `charging_state` che accetta
"enabled"/"disabled". Scrivibile solo da root, e l'app non lo è: lo fa il PC con adb (LineageOS userdebug: `adb
root`, nessun `su`). Trovato il 2026-11-29 con cerca-carica.sh. Ogni minuto il pannello legge livello e stato e
rimette quello giusto (se il kernel riaccende la carica da solo, al giro dopo si rispegne).

In config.json: "limite_carica": {"massimo": 87, "minimo": 80}, oppure false per spegnerlo (la carica si
riaccende). Senza cavo, senza adb o senza il file (un altro dispositivo, per esempio il Quest) non fa nulla.

La carica ferma non deve mai dipendere solo dal PC: il 2026-12-25 adb via cavo si è bloccato alle 16:41 con la carica
ferma, nessuno l'ha più riaccesa e il tablet si è spento da scarico. Ora chi ferma la carica lascia sul tablet una
guardia (un piccolo script) che al minimo la riaccende da sola, e se il cavo c'è ma adb non risponde lo si riavvia.
"""
import ctypes
import os
import shutil
import subprocess
import threading
import time

NODO = "/sys/devices/platform/7000c400.i2c/i2c-1/1-006b/charging_state"
LIVELLO = "/sys/class/power_supply/battery/capacity"
SENZA_FINESTRA = 0x08000000 if os.name == "nt" else 0
OGNI = 60            # secondi tra un controllo e l'altro
RIPROVA_ROOT = 600   # se "adb root" non va, si riprova dopo 10 minuti
GIRI_BLOCCATO = 3    # cavo collegato ma adb muto per tanti giri di fila: si riavvia il server adb del PC...
RIPROVA_ADB = 900    # ...al massimo ogni quarto d'ora
GUARDIA = "/data/local/tmp/symbiodeck-carica.sh"
GUARDIA_PID = "/data/local/tmp/symbiodeck-carica.pid"


def trova_adb():
    return shutil.which("adb") or next((p for p in (r"C:\platform-tools\adb.exe",
                                                    os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"))
                                        if os.path.exists(p)), None)


def soglie(cfg):
    """(massimo, minimo) dal config, o None se il limitatore è spento. Valori assurdi -> quelli predefiniti."""
    voce = cfg.get("limite_carica", {})
    if voce is False:
        return None
    voce = voce if isinstance(voce, dict) else {}
    try:
        massimo, minimo = int(voce.get("massimo", 87)), int(voce.get("minimo", 80))
    except (TypeError, ValueError):
        return 87, 80
    if not (50 <= massimo <= 100 and 20 <= minimo <= massimo - 3):
        return 87, 80
    return massimo, minimo


def comando_guardia(minimo):
    """Avvia sul tablet (da root) la guardia che riaccende la carica al minimo anche se il PC non c'è più. Se gira già
    non fa nulla. Esce dal gruppo di adbd (/acct), se no Android la chiude ogni volta che il debug USB si riavvia."""
    righe = ["echo $$ > /acct/cgroup.procs", f"echo $$ > {GUARDIA_PID}",
             f'while [ "$(cat {LIVELLO})" -gt {int(minimo)} ] && [ "$(cat {NODO})" = disabled ]; do sleep 60; done',
             f"echo enabled > {NODO}", f"rm -f {GUARDIA_PID}"]
    script = " ".join(f"'{r}'" for r in righe)
    return (f"P=$(cat {GUARDIA_PID} 2>/dev/null); if [ -n \"$P\" ] && grep -q symbiodeck-carica /proc/$P/cmdline "
            f"2>/dev/null; then echo viva; else printf '%s\\n' {script} > {GUARDIA}; "
            f"setsid nohup sh {GUARDIA} >/dev/null 2>&1 & sleep 1; echo avviata; fi")


def adb_sul_cavo():
    """Windows vede un dispositivo con il debug USB collegato? (l'interfaccia che usa anche adb.exe)."""
    if os.name != "nt":
        return False
    try:
        guid = (ctypes.c_ubyte * 16)(0xD4, 0xE0, 0x2F, 0xF7, 0xCB, 0xCB, 0x7D, 0x40, 0x88, 0x14, 0x9E, 0xD6, 0x73, 0xD0,
                                     0xDD, 0x6B)
        n = ctypes.c_ulong(0)
        esito = ctypes.windll.cfgmgr32.CM_Get_Device_Interface_List_SizeW(ctypes.byref(n), guid, None, 0)
        return esito == 0 and n.value > 1        # 1 = elenco vuoto (solo lo zero finale)
    except (AttributeError, OSError):
        return False


def decidi(livello, massimo, minimo):
    """True = carica accesa, False = ferma, None = lasciala com'è (si è tra le due soglie)."""
    if livello >= massimo:
        return False
    if livello <= minimo:
        return True
    return None


class Limitatore(threading.Thread):
    def __init__(self, cfg, log, esegui=None, adb=None, sul_cavo=None):
        super().__init__(daemon=True, name="limite-carica")
        self.cfg, self.log = cfg, log
        self._esegui = esegui or self._esegui_vero
        self.adb = adb
        self._root_alle = {}      # seriale -> ultimo "adb root" provato
        self.stato = {}           # seriale -> {"livello", "carica", "alle"}: per i registri e le prove
        self._annunciato = set()
        self._sul_cavo = sul_cavo or adb_sul_cavo
        self._bloccato, self._riavvio_adb = 0, None
        self._guardia_ko = set()

    # ------------------------------------------------------------ adb
    def _esegui_vero(self, argomenti, attesa=15):
        """(codice, uscita) di adb con questi argomenti; (-1, motivo) se adb non parte."""
        adb = self.adb or trova_adb()
        if not adb:
            return -1, "adb non trovato"
        try:
            r = subprocess.run([adb] + argomenti, capture_output=True, text=True, timeout=attesa,
                               creationflags=SENZA_FINESTRA)
            return r.returncode, (r.stdout or "") + (r.stderr or "")
        except (OSError, subprocess.TimeoutExpired) as e:
            return -1, repr(e)

    def _sblocca(self, uscita, pronti):
        """Il cavo c'è ma adb non parla col tablet («write terminated» ogni 10 s): si riavvia il server adb del PC."""
        if pronti or "unauthorized" in uscita or not self._sul_cavo():
            self._bloccato = 0
            return
        self._bloccato += 1
        ora = time.monotonic()
        if self._bloccato < GIRI_BLOCCATO or (self._riavvio_adb is not None and ora - self._riavvio_adb < RIPROVA_ADB):
            return
        self._riavvio_adb, self._bloccato = ora, 0
        self.log("limite carica: il tablet è sul cavo ma adb non risponde: riavvio adb sul PC")
        self._esegui(["kill-server"], 10)

    def _lascia_guardia(self, seriale, minimo):
        codice, uscita = self._esegui(["-s", seriale, "shell", comando_guardia(minimo)])
        esito = uscita.strip().splitlines()[-1:] if codice == 0 else []
        if esito == ["avviata"]:
            self.log(f"limite carica: guardia sul tablet, riaccende la carica al {minimo}% anche senza il PC")
        elif esito != ["viva"] and seriale not in self._guardia_ko:
            self._guardia_ko.add(seriale)
            self.log("limite carica: la guardia sul tablet non parte:", uscita.strip()[-120:])
        return esito in (["avviata"], ["viva"])

    def dispositivi(self):
        codice, uscita = self._esegui(["devices"])
        if codice != 0:
            return []
        pronti = [r.split()[0] for r in uscita.splitlines()[1:] if r.strip().endswith("\tdevice") or
                  (len(r.split()) == 2 and r.split()[1] == "device")]
        self._sblocca(uscita, [s for s in pronti if not s.startswith("emulator-")])
        return pronti

    def leggi(self, seriale):
        """(uid, livello, carica accesa) o None se questo dispositivo non ha il caricatore del tablet."""
        codice, uscita = self._esegui(["-s", seriale, "shell", f"id -u; cat {LIVELLO}; cat {NODO}"])
        righe = [r.strip() for r in uscita.splitlines() if r.strip()]
        if codice != 0 or len(righe) != 3 or righe[2] not in ("enabled", "disabled"):
            return None
        try:
            return int(righe[0]), int(righe[1]), righe[2] == "enabled"
        except ValueError:
            return None

    def _scrivi(self, seriale, accesa):
        valore = "enabled" if accesa else "disabled"
        codice, uscita = self._esegui(["-s", seriale, "shell", f"echo {valore} > {NODO} && cat {NODO}"])
        return codice == 0 and uscita.strip().endswith(valore)

    # ------------------------------------------------------------ un giro
    def giro(self):
        limiti = soglie(self.cfg)
        for seriale in self.dispositivi():
            letto = self.leggi(seriale)
            if letto is None:
                continue
            uid, livello, accesa = letto
            voluto = True if limiti is None else decidi(livello, *limiti)
            self.stato[seriale] = {"livello": livello, "carica": accesa, "alle": time.time()}
            if seriale not in self._annunciato:
                self._annunciato.add(seriale)
                self.log(f"limite carica: tablet {seriale} al {livello}%, carica "
                         f"{'accesa' if accesa else 'ferma'}" +
                         (f" (si ferma da {limiti[0]}%, riparte da {limiti[1]}%)" if limiti else " (limitatore spento)"))
            if voluto is None or voluto == accesa:
                if not accesa and uid == 0 and limiti:
                    self._lascia_guardia(seriale, limiti[1])       # se gira già non fa nulla
                continue
            if uid != 0:
                if time.time() - self._root_alle.get(seriale, 0) < RIPROVA_ROOT:
                    continue
                self._root_alle[seriale] = time.time()
                self.log("limite carica: adb come root sul tablet per", "riaccendere" if voluto else "fermare",
                         "la carica")
                self._esegui(["-s", seriale, "root"], 20)
                self._esegui(["-s", seriale, "wait-for-device"], 30)
                letto = self.leggi(seriale)
                if letto is None or letto[0] != 0:
                    self.log("limite carica: adb root non riuscito, riprovo tra 10 minuti")
                    continue
            if self._scrivi(seriale, voluto):
                self.stato[seriale]["carica"] = voluto
                self.log(f"limite carica: tablet al {livello}%, carica {'riaccesa' if voluto else 'fermata'}")
                if not voluto:
                    self._lascia_guardia(seriale, limiti[1])
            else:
                self.log("limite carica: non riesco a scrivere", NODO)

    def run(self):
        while True:
            try:
                self.giro()
            except Exception as e:   # un errore qui non deve mai fermare il pannello
                self.log("limite carica:", repr(e))
            if soglie(self.cfg) is None and all(s.get("carica") for s in self.stato.values()):
                time.sleep(OGNI * 10)   # spento e carica già riaccesa: basta un controllo ogni tanto
            else:
                time.sleep(OGNI)
