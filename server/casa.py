"""Luci e TV di casa dal pannello e da Jarvis, attraverso Alexa (dal 2026-11-29).

Le luci di casa sono già collegate ad Alexa: invece di parlare con ogni marca, il pannello manda ad Alexa un
"comando scritto", come se gliel'avessi detto a voce ("accendi le luci del soggiorno", "spegni la tv"). Alexa lo
esegue sull'Echo scelto e risponde da lì. Funziona con tutto ciò che Alexa sa comandare.

Libreria: aioamazondevices (quella dell'integrazione ufficiale "Alexa Devices" di Home Assistant). Non è un'API
pubblica di Amazon: se Amazon cambia qualcosa può smettere di funzionare finché la libreria non si aggiorna
(python -m pip install --user -U -r requirements-casa.txt). Facoltativa: senza, il resto del pannello va lo stesso.

Accesso: una volta sola dalle impostazioni del PC (email, password e codice della verifica in due passaggi di
Amazon). La password NON si salva: resta solo la chiave d'accesso che Amazon restituisce, in server/casa-login.json
(fuori da git, solo su questo PC). "Esci" la cancella.

Sicurezza: da qui non passano acquisti né serrature/porte/cancelli (VIETATI): quelli restano all'app Alexa.
"""
import asyncio
import inspect
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

QUI = Path(__file__).resolve().parent
SENZA_FINESTRA = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
LIBRERIE = QUI / "casa-librerie"   # aioamazondevices per l'altro Python (fuori da git): vedi python_esterno
INSTALLA = r"py -3.12 -m pip install --upgrade --target server\casa-librerie -r requirements-casa.txt"

VIETATI = re.compile(r"\b(?:compr\w*|acquist\w*|ordin[ai]\w*|riordin\w*|pag[ah]\w*|carrello|abbonament\w*|"
                     r"sblocc\w*|serratur\w*|apri\w*\s+(?:la |il |lo )?(?:porta|portone|cancell\w*|garage|basculante)|"
                     r"chiam\w*|telefon\w*|videochiam\w*|drop in|messaggi\w*)\b", re.I)
PULSANTI_PREDEFINITI = [
    {"nome": "Accendi luci", "icona": "💡", "comando": "accendi tutte le luci"},
    {"nome": "Spegni luci", "icona": "🌑", "comando": "spegni tutte le luci"},
    {"nome": "Spegni TV", "icona": "📺", "comando": "spegni la tv"},
]
MAX_PULSANTI = 12


def pulisci_comando(testo):
    """Il comando come lo scriveresti ad Alexa: senza "Alexa," davanti, spazi in ordine. ValueError se non va."""
    t = " ".join(str(testo or "").replace("’", "'").split()).strip(" .!?,;:")
    t = re.sub(r"^(?:ehi |hey |ok )?alexa\W*", "", t, flags=re.I).strip()
    if len(t) < 3:
        raise ValueError("comando vuoto")
    if len(t) > 200:
        raise ValueError("comando troppo lungo (al massimo 200 caratteri)")
    if VIETATI.search(t):
        raise ValueError("acquisti, chiamate, messaggi e serrature non passano dal pannello: usa l'app Alexa")
    return t


def pulsanti_validi(elenco):
    """I pulsanti della finestra Casa (dalle impostazioni o dal tablet), controllati."""
    nuovi = []
    for i, p in enumerate((elenco or [])[:MAX_PULSANTI]):
        comando = pulisci_comando(p.get("comando", ""))
        nuovi.append({"id": f"c{i}", "nome": str(p.get("nome") or comando)[:30],
                      "icona": str(p.get("icona") or "💡")[:4], "comando": comando})
    return nuovi


def pulsanti(cfg):
    if "casa" not in cfg:
        return [dict(p, id=f"c{i}") for i, p in enumerate(PULSANTI_PREDEFINITI)]
    return cfg["casa"]


class _Alexa:
    """Il poco di aioamazondevices che serve, isolato qui: la libreria cambia spesso e le prove usano un finto."""

    def __init__(self, cartella):
        self.cartella = cartella
        self.sessione = None
        self.api = None

    async def _nuova(self, email, password, login_data):
        from aiohttp import ClientSession
        from aioamazondevices.api import AmazonEchoApi
        if self.sessione is None or self.sessione.closed:
            self.sessione = ClientSession()
        argomenti = {"login_data": login_data}
        parametri = inspect.signature(AmazonEchoApi.__init__).parameters
        if "save_data" in parametri:
            from aioamazondevices.structures import AmazonSaveDataConfig
            argomenti["save_data"] = AmazonSaveDataConfig(path=str(self.cartella / "casa-debug"))
        self.api = AmazonEchoApi(self.sessione, email, password, **argomenti)
        return self.api

    def _accesso(self):
        return getattr(self.api, "login", self.api)   # dalla 13: api.login.login_mode_*; prima: api.login_mode_*

    async def accedi(self, email, password, otp):
        await self._nuova(email, password, None)
        return await self._accesso().login_mode_interactive(otp)

    async def ripristina(self, email, login_data):
        await self._nuova(email, "", login_data)
        await self._accesso().login_mode_stored_data()

    async def dispositivi(self):
        """[(seriale, nome, oggetto)] degli Echo accesi che capiscono la voce (i comandi passano da uno di loro)."""
        trovati = []
        for seriale, d in (await self.api.get_devices_data()).items():
            voce = getattr(d, "voice_control_supported", None)
            famiglia = str(getattr(d, "device_family", "")).upper()
            if voce is False or (voce is None and famiglia not in ("ECHO", "KNIGHT", "ROOK")):
                continue
            if getattr(d, "online", True) is False:
                continue
            trovati.append((seriale, str(getattr(d, "account_name", seriale)), d))
        return trovati

    async def testo(self, dispositivo, comando):
        await self.api.call_alexa_text_command(dispositivo, comando)

    async def chiudi(self):
        if self.sessione is not None and not self.sessione.closed:
            await self.sessione.close()
        self.api = None


def _libreria_qui():
    try:
        import aioamazondevices  # noqa: F401
        import aiohttp  # noqa: F401
        return True
    except ImportError:
        return False


_esterno = {"exe": None, "alle": 0.0}


def _ambiente():
    """L'ambiente per l'altro Python: senza le variabili del Python del pannello. Quello dello Store imposta
    PYTHONUSERBASE sulla sua cartella, e il 3.12 non troverebbe più le sue librerie installate con --user."""
    return {k: v for k, v in os.environ.items() if k not in ("PYTHONUSERBASE", "PYTHONHOME", "PYTHONPATH")}


def python_esterno():
    """Un Python ≥3.12 con aioamazondevices, se quello del pannello è più vecchio (la libreria dalla 0.8 vuole il
    3.12). Il percorso dell'eseguibile, o None. Trovato una volta; se non c'è si riprova ogni 10 minuti."""
    if _esterno["exe"] and os.path.exists(_esterno["exe"]):
        return _esterno["exe"]
    if time.time() - _esterno["alle"] < 600:
        return None
    _esterno["alle"] = time.time()
    # le librerie in server/casa-librerie e non con --user: il Python dello Store virtualizza AppData\Roaming per
    # i processi che avvia, e il 3.12 non vedrebbe le sue librerie "--user" (provato il 2026-11-29)
    prova = f"import sys; sys.path.insert(0, {str(LIBRERIE)!r}); import aioamazondevices, aiohttp; print(sys.executable)"
    candidati = []
    if shutil.which("py"):
        candidati += [["py", f"-3.{m}"] for m in range(16, 11, -1)]
    candidati += [[n] for n in (f"python3.{m}" for m in range(16, 11, -1)) if shutil.which(n)]
    for c in candidati:
        try:
            r = subprocess.run(c + ["-c", prova], capture_output=True, text=True, timeout=30, env=_ambiente(),
                               creationflags=SENZA_FINESTRA)
        except (OSError, subprocess.TimeoutExpired):
            continue
        exe = r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else ""
        if exe and os.path.exists(exe):
            _esterno["exe"] = exe
            return exe
    return None


class _AlexaEsterna:
    """Come _Alexa, ma la libreria gira in server/casa_processo.py sotto un altro Python (vedi python_esterno).
    Gli Echo restano oggetti di là: qui un Echo è il suo seriale. Se il processo cade si riavvia alla richiesta
    dopo; Casa intanto riprova da capo (ripristino della chiave e rilettura degli Echo) come con una chiave scaduta."""

    def __init__(self, cartella, eseguibile):
        self.cartella, self.eseguibile = Path(cartella), eseguibile
        self._proc = None
        self._risposte = None
        self._n = 0
        self._blocco = threading.Lock()

    def _avvia(self):
        if self._proc is not None and self._proc.poll() is None:
            return
        errori = open(self.cartella / "casa-processo.log", "ab")
        self._proc = subprocess.Popen([self.eseguibile, str(QUI / "casa_processo.py"), str(self.cartella)],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errori,
                                      env=_ambiente(), creationflags=SENZA_FINESTRA)
        errori.close()
        risposte = self._risposte = queue.Queue()
        uscita = self._proc.stdout

        def leggi():
            for riga in uscita:
                try:
                    risposte.put(json.loads(riga))
                except ValueError:
                    pass
            risposte.put(None)
        threading.Thread(target=leggi, name="casa-processo", daemon=True).start()

    def _chiama(self, op, args=None, attesa=45):
        with self._blocco:
            self._avvia()
            self._n += 1
            n = self._n
            try:
                self._proc.stdin.write((json.dumps({"id": n, "op": op, "args": args or {}}) + "\n").encode())
                self._proc.stdin.flush()
            except OSError:
                self._ferma()
                raise ConnectionError("il processo di Alexa si è chiuso") from None
            fine = time.time() + attesa
            while True:
                try:
                    r = self._risposte.get(timeout=max(0.1, fine - time.time()))
                except queue.Empty:
                    self._ferma()
                    raise TimeoutError(f"Alexa non ha risposto in {attesa} s") from None
                if r is None:
                    self._ferma()
                    raise ConnectionError("il processo di Alexa si è chiuso")
                if r.get("id") == n:
                    break
            if not r.get("ok"):
                raise RuntimeError(r.get("errore") or "errore sconosciuto")
            return r.get("risultato")

    def _ferma(self):
        if self._proc is not None:
            try:
                self._proc.kill()
            except OSError:
                pass
        self._proc = None

    async def accedi(self, email, password, otp):
        return await asyncio.to_thread(self._chiama, "accedi",
                                       {"email": email, "password": password, "otp": otp}, 85)

    async def ripristina(self, email, login_data):
        await asyncio.to_thread(self._chiama, "ripristina", {"email": email, "login_data": login_data})

    async def dispositivi(self):
        return [(s, nome, s) for s, nome in await asyncio.to_thread(self._chiama, "dispositivi")]

    async def testo(self, seriale, comando):
        await asyncio.to_thread(self._chiama, "testo", {"seriale": seriale, "comando": comando})

    async def chiudi(self):
        if self._proc is not None and self._proc.poll() is None:
            try:
                await asyncio.to_thread(self._chiama, "chiudi", None, 10)
            except Exception:
                pass
        with self._blocco:
            self._ferma()


class Casa:
    """Stato e comandi di Alexa per il pannello (server/pannello.py) e per Jarvis (via /api/casa)."""

    def __init__(self, cartella, log=print, alexa=None):
        self.cartella = Path(cartella)
        self.file = self.cartella / "casa-login.json"
        self.log = log
        self._dato = alexa           # le prove passano un finto; altrimenti si sceglie al primo uso (_alexa)
        self._scelta = None
        self._loop = None
        self._blocco = threading.Lock()
        self._pronta = False         # login ripristinato in questa sessione del server
        self._dispositivi = []       # [(seriale, nome, oggetto)]
        self._letti_alle = 0.0
        self.errore = None
        self.ultimo = None           # {"comando", "ora", "ok"}

    # ------------------------------------------------------------ libreria e ciclo asyncio
    def installata(self):
        """La libreria c'è: in questo Python o in un Python ≥3.12 a parte (python_esterno)."""
        return self._dato is not None or _libreria_qui() or bool(python_esterno())

    @property
    def _alexa(self):
        if self._dato is not None:
            return self._dato
        if self._scelta is None:
            if _libreria_qui():
                self._scelta = _Alexa(self.cartella)
            elif python_esterno():
                self.log("casa: Alexa con", python_esterno(), "(la libreria vuole Python 3.12 o più nuovo)")
                self._scelta = _AlexaEsterna(self.cartella, python_esterno())
            else:
                return _Alexa(self.cartella)   # non installata: installata() lo dice prima di arrivare qui
        return self._scelta

    def _esegui(self, coro, attesa=45):
        if self._loop is None:
            self._loop = asyncio.new_event_loop()
            threading.Thread(target=self._loop.run_forever, name="casa-alexa", daemon=True).start()
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(attesa)

    # ------------------------------------------------------------ dati salvati
    def _leggi(self):
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _scrivi(self, dati):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(dati, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.file)

    def collegata(self):
        return bool(self._leggi().get("login_data"))

    # ------------------------------------------------------------ accesso
    def accedi(self, email, password, otp):
        email, otp = str(email or "").strip(), re.sub(r"\s", "", str(otp or ""))
        if "@" not in email or not password:
            raise ValueError("servono email e password dell'account Amazon")
        if not re.fullmatch(r"\d{6}", otp):
            raise ValueError("serve il codice di 6 cifre della verifica in due passaggi di Amazon")
        if not self.installata():
            raise ValueError(f"manca la libreria: {INSTALLA}")
        with self._blocco:
            try:
                login_data = self._esegui(self._alexa.accedi(email, str(password), otp), 90)
            except Exception as e:
                self.errore = f"accesso non riuscito: {_breve(e)}"
                self.log("casa:", self.errore)
                raise ValueError(self.errore) from None
            if not login_data:
                raise ValueError("Amazon non ha dato la chiave d'accesso: riprova con un codice nuovo")
            vecchi = self._leggi()
            self._scrivi({"email": email, "login_data": login_data, "dispositivo": vecchi.get("dispositivo", ""),
                          "dal": time.strftime("%Y-%m-%d %H:%M")})
            self._pronta, self.errore, self._letti_alle = True, None, 0.0
        self.log("casa: collegata ad Alexa con", email)
        return self.stato(aggiorna=True)

    def esci(self):
        with self._blocco:
            try:
                self.file.unlink()
            except OSError:
                pass
            self._pronta, self._dispositivi, self.errore = False, [], None
            try:
                if self._loop is not None:
                    self._esegui(self._alexa.chiudi(), 10)
            except Exception:
                pass
        self.log("casa: scollegata da Alexa")
        return self.stato()

    def _assicura(self):
        """Login ripristinato e Echo letti (ogni 10 minuti al massimo). ValueError con il motivo se non si può."""
        if not self.installata():
            raise ValueError(f"Casa non installata: sul PC {INSTALLA}")
        dati = self._leggi()
        if not dati.get("login_data"):
            raise ValueError("Alexa non è collegata: impostazioni del pannello sul PC, sezione Casa")
        if not self._pronta:
            try:
                self._esegui(self._alexa.ripristina(dati.get("email", ""), dati["login_data"]))
            except Exception as e:
                self.errore = f"accesso ad Alexa scaduto o rifiutato: {_breve(e)}. Ricollegala dalle impostazioni"
                raise ValueError(self.errore) from None
            self._pronta = True
        if not self._dispositivi or time.time() - self._letti_alle > 600:
            try:
                self._dispositivi = self._esegui(self._alexa.dispositivi())
                self._letti_alle = time.time()
            except Exception as e:
                self._pronta = False
                self.errore = f"Alexa non risponde: {_breve(e)}"
                raise ValueError(self.errore) from None
        if not self._dispositivi:
            raise ValueError("nessun Echo acceso trovato sull'account Amazon")
        return dati

    def _echo(self, dati):
        voluto = str(dati.get("dispositivo") or "").lower()
        for d in self._dispositivi:
            if voluto and d[1].lower() == voluto:
                return d
        return self._dispositivi[0]

    def scegli_dispositivo(self, nome):
        dati = self._leggi()
        if not dati.get("login_data"):
            raise ValueError("prima collega Alexa")
        dati["dispositivo"] = str(nome or "")[:80]
        self._scrivi(dati)
        return self.stato()

    # ------------------------------------------------------------ comandi
    def esegui(self, comando, da="pannello"):
        comando = pulisci_comando(comando)
        with self._blocco:
            try:
                dati = self._assicura()
                echo = self._echo(dati)
                try:
                    self._esegui(self._alexa.testo(echo[2], comando))
                except Exception as e:
                    # chiave scaduta durante la sessione: si riprova una volta dopo un nuovo ripristino
                    self._pronta, self._dispositivi = False, []
                    self.log("casa: primo tentativo fallito, riprovo:", _breve(e))
                    dati = self._assicura()
                    echo = self._echo(dati)
                    self._esegui(self._alexa.testo(echo[2], comando))
            except ValueError as e:
                self.ultimo = {"comando": comando, "ora": time.time(), "ok": False}
                raise ValueError(str(e)) from None
            except Exception as e:
                self.ultimo = {"comando": comando, "ora": time.time(), "ok": False}
                self.errore = f"Alexa non ha eseguito: {_breve(e)}"
                raise ValueError(self.errore) from None
            self.errore = None
            self.ultimo = {"comando": comando, "ora": time.time(), "ok": True}
        self.log(f"casa ({da}): '{comando}' su {echo[1]}")
        return {"ok": True, "comando": comando, "echo": echo[1]}

    # ------------------------------------------------------------ stato
    def stato(self, aggiorna=False):
        dati = self._leggi()
        s = {"installata": self.installata(), "collegata": bool(dati.get("login_data")),
             "account": dati.get("email", ""), "dispositivo": dati.get("dispositivo", ""),
             "errore": self.errore, "ultimo": self.ultimo,
             "dispositivi": [d[1] for d in self._dispositivi]}
        if aggiorna and s["installata"] and s["collegata"]:
            try:
                with self._blocco:
                    self._letti_alle = 0.0
                    self._assicura()
                s["dispositivi"] = [d[1] for d in self._dispositivi]
                s["errore"] = None
            except ValueError as e:
                s["errore"] = str(e)
        return s

    def per_pannello(self, cfg):
        """Quello che serve alla finestra Casa del tablet."""
        return {"pronta": self.installata() and self.collegata(), "pulsanti": pulsanti(cfg)}


def _breve(e):
    testo = str(e) or type(e).__name__
    return f"{type(e).__name__}: {testo}"[:160] if testo != type(e).__name__ else testo[:160]
