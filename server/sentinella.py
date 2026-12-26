"""Modalità sentinella: il tablet fa da telecamera di sicurezza (telecamera davanti e microfono) e, quando vede un
movimento o sente un rumore, manda qui la foto e la clip video con l'audio. Tutto resta sul PC, nella cartella
Sentinella sul Desktop (Desktop\\Sentinella\\AAAA-MM-GG\\hh.mm.ss tipo (xxxx)\\): niente servizi esterni.

Il tablet decide da solo (Sentinella.java); il PC:
  - conserva gli eventi: una cartella per evento con evento.json, foto.jpg e clip.mp4 (video H.264 con audio AAC,
    da qualche secondo prima a dopo l'evento); se il tablet non riesce a fare il video, clip-NN.jpg e audio.wav;
  - tiene le impostazioni (config.json, chiave "sentinella") e le manda al tablet nel flusso del pannello;
  - passa al tablet i comandi "attiva/disattiva" (dal PC, da Jarvis a voce) nel flusso, con un numero che cresce;
  - sa lo stato che il tablet gli dice (attiva, in armamento, microfono usato o no e perché).
Solo libreria standard: si prova senza Windows (tests/test_sentinella.py).
"""
import json
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

PREDEFINITE = {
    "movimento": True,        # scatta con il movimento davanti alla telecamera
    "sens_movimento": 8,      # 1 (solo movimenti grandi) … 10 (anche piccoli e lontani); 8 = come una Ring
    "rumore": True,           # scatta con un rumore
    "sens_rumore": 5,         # 1 (solo rumori forti) … 10 (anche deboli)
    "armamento": 20,          # secondi tra l'accensione e l'inizio della sorveglianza (per uscire dalla stanza)
    "pausa": 20,              # secondi minimi tra un evento e il successivo
    "schermo": "attenuato",   # sempre "attenuato": la sentinella non spegne mai lo schermo, abbassa solo la luce
    "notte": "auto",          # bianco e nero con più luce: "auto" (quando la stanza è buia), "sempre", "mai"
    "voce": False,            # Jarvis lo dice a voce: solo se lo si accende (muta per scelta dell'utente, 2026-11-25)
    "notifica_pc": True,      # notifica di Windows sul PC (con la foto; senza nessun modello, zero token)
    "conserva_giorni": 30,    # gli eventi più vecchi si cancellano
    # per quali movimenti avvisare (riconosci.py): "tutto", "vivi" (persone e animali), "persone". Gli altri si salvano
    # lo stesso, senza avviso. Senza il riconoscimento installato si avvisa sempre
    "avvisa_per": "tutto",
    # zone disegnate sulla foto della sentinella (dal 2026-12-11, idea dalle zone e maschere di Frigate, MIT):
    # [{"tipo": "ignora"|"allarme", "punti": [[x, y], ...]}] con x, y da 0 a 1 sulla foto dritta. "ignora": lì il
    # movimento non conta (TV, tende, finestra). "allarme": se ce n'è almeno una, scatta solo un movimento che la tocca
    "zone": [],
}
MAX_ZONE = 8
MAX_PUNTI = 20
LIMITI = {"sens_movimento": (1, 10), "sens_rumore": (1, 10), "armamento": (0, 300), "pausa": (5, 600),
          "conserva_giorni": (1, 365)}
AVVISA = {"tutto": None, "vivi": ("persona", "animale"), "persone": ("persona",)}
DIRETTA_S = 5                   # la diretta resta accesa per questi secondi dopo l'ultima richiesta di chi guarda
MAX_DIRETTA = 1024 * 1024
SCELTE = {"schermo": ("attenuato",), "avvisa_per": tuple(AVVISA), "notte": ("auto", "sempre", "mai")}

ID = re.compile(r"^\d{8}-\d{6}-(movimento|rumore|ferma)-[0-9a-f]{4}$")
NOME = re.compile(r"^(foto|clip-\d{2})\.jpg$|^audio\.wav$|^clip\.mp4$")
MAX_FILE = {".jpg": 3 * 2**20, ".wav": 4 * 2**20, ".mp4": 40 * 2**20}
CARTELLA_EVENTO = re.compile(r"^(\d{2})\.(\d{2})\.(\d{2}) (movimento|rumore|ferma) \(([0-9a-f]{4})\)$")
GIORNO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
MAX_FILE_EVENTO = 48            # foto + fotogrammi + audio
COMANDO_VALIDO = 90             # secondi: un comando vecchio non si applica (es. al riavvio del tablet)
STATO_VECCHIO = 120             # secondi senza notizie dal tablet: stato sconosciuto
SILENZIO_FERMA = 180            # sentinella accesa e tablet muto da 3 minuti (manda lo stato ogni 30 s): "ferma"


def impostazioni(cfg):
    """Le impostazioni della sentinella, con i valori predefiniti per quelle mancanti."""
    imp = dict(PREDEFINITE)
    imp.update({k: v for k, v in (cfg.get("sentinella") or {}).items() if k in PREDEFINITE})
    imp["schermo"] = "attenuato"   # "spento" non esiste più (richiesta dell'utente, 2026-11-25)
    return imp


def correggi(nuove, attuali):
    """Valida e unisce le impostazioni nuove a quelle attuali. ValueError se un valore non va."""
    imp = dict(attuali)
    for k, v in (nuove or {}).items():
        if k not in PREDEFINITE:
            continue
        tipo = type(PREDEFINITE[k])
        if k == "zone":
            v = zone_valide(v)
        elif tipo is bool:
            v = bool(v)
        elif tipo is int:
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ValueError(f"valore non valido per {k}: {v!r}")
            lo, hi = LIMITI[k]
            v = max(lo, min(hi, v))
        else:
            v = str(v)
            if k in SCELTE and v not in SCELTE[k]:
                raise ValueError(f"valore non valido per {k}: {v!r}")
        imp[k] = v
    return imp


def zone_valide(zone):
    """Controlla le zone disegnate: al massimo 8, ognuna da 3 a 20 punti dentro la foto. ValueError se non vanno."""
    if not isinstance(zone, list) or len(zone) > MAX_ZONE:
        raise ValueError(f"zone: un elenco di al massimo {MAX_ZONE} zone")
    pronte = []
    for z in zone:
        if not isinstance(z, dict) or z.get("tipo") not in ("ignora", "allarme"):
            raise ValueError("ogni zona ha tipo 'ignora' o 'allarme'")
        punti = z.get("punti")
        if not isinstance(punti, list) or not 3 <= len(punti) <= MAX_PUNTI:
            raise ValueError(f"ogni zona ha da 3 a {MAX_PUNTI} punti")
        try:
            punti = [[round(min(1.0, max(0.0, float(p[0]))), 4), round(min(1.0, max(0.0, float(p[1]))), 4)]
                     for p in punti]
        except (TypeError, ValueError, IndexError):
            raise ValueError("i punti di una zona sono coppie [x, y] tra 0 e 1")
        if _area(punti) < 0.0005:
            raise ValueError("zona troppo piccola")
        pronte.append({"tipo": z["tipo"], "punti": punti})
    return pronte


def _area(punti):
    return abs(sum(punti[i][0] * punti[i - 1][1] - punti[i - 1][0] * punti[i][1] for i in range(len(punti)))) / 2


def dentro(punto, poligono):
    """Il punto (x, y) è dentro il poligono? (pari-dispari; le stesse regole di Sentinella.java)"""
    x, y = punto
    d = False
    j = len(poligono) - 1
    for i in range(len(poligono)):
        xi, yi = poligono[i]
        xj, yj = poligono[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            d = not d
        j = i
    return d


def griglia_zone(zone, rotazione, gw=64, gh=48):
    """Le due maschere della griglia del sensore come le calcola il tablet (Sentinella.java, per le prove):
    (ignora, allarme), liste di gw*gh booleani; allarme None se non ci sono zone d'allarme. La rotazione è quella
    dell'EXIF della foto: i gradi in senso orario che la raddrizzano."""
    ignora = [False] * (gw * gh)
    allarme = [False] * (gw * gh) if any(z["tipo"] == "allarme" for z in zone) else None
    for gy in range(gh):
        for gx in range(gw):
            u, v = sul_foto((gx + 0.5) / gw, (gy + 0.5) / gh, rotazione)
            for z in zone:
                if dentro((u, v), z["punti"]):
                    if z["tipo"] == "ignora":
                        ignora[gy * gw + gx] = True
                    else:
                        allarme[gy * gw + gx] = True
    return ignora, allarme


def sul_foto(x, y, rotazione):
    """Da un punto del sensore (0..1) al punto della foto raddrizzata (ruotata di `rotazione` gradi in senso orario)."""
    r = rotazione % 360
    if r == 90:
        return 1 - y, x
    if r == 180:
        return 1 - x, 1 - y
    if r == 270:
        return y, 1 - x
    return x, y


def _jpeg(dati):
    return len(dati) > 4 and dati[:3] == b"\xff\xd8\xff"


def _wav(dati):
    return len(dati) >= 44 and dati[:4] == b"RIFF" and dati[8:12] == b"WAVE"


def _mp4(dati):
    return len(dati) > 12 and dati[4:8] == b"ftyp"


def cartella_desktop():
    """La cartella Sentinella sul Desktop dell'utente (anche se il Desktop è in OneDrive)."""
    try:
        import ctypes
        import uuid
        from ctypes import wintypes
        guid = uuid.UUID("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")   # FOLDERID_Desktop
        buf = ctypes.create_string_buffer(guid.bytes_le)
        percorso = wintypes.LPWSTR()
        if ctypes.windll.shell32.SHGetKnownFolderPath(buf, 0, None, ctypes.byref(percorso)) == 0:
            desktop = Path(percorso.value)
            ctypes.windll.ole32.CoTaskMemFree(percorso)
            return desktop / "Sentinella"
    except (AttributeError, OSError, ValueError):
        pass
    return Path.home() / "Desktop" / "Sentinella"


def sottocartella(id_):
    """20261125-082115-rumore-73b9 -> 2026-11-25/08.21.15 rumore (73b9)"""
    g, o, tipo, coda = id_.split("-")
    return Path(f"{g[:4]}-{g[4:6]}-{g[6:]}") / f"{o[:2]}.{o[2:4]}.{o[4:]} {tipo} ({coda})"


def id_da(giorno, nome):
    a, m = GIORNO.match(giorno), CARTELLA_EVENTO.match(nome)
    if not a or not m:
        return None
    return f"{a[1]}{a[2]}{a[3]}-{m[1]}{m[2]}{m[3]}-{m[4]}-{m[5]}"


class Sentinella:
    def __init__(self, cartella, cfg, salva_config=None, log=print, avvisa=None):
        """cartella: dove stanno gli eventi. cfg: la config del pannello (si legge e si scrive "sentinella").
        avvisa(evento): chiamata una volta per ogni evento nuovo (notifiche, Jarvis), in un thread a parte."""
        self.cartella = Path(cartella)
        self.cfg = cfg
        self.salva_config = salva_config or (lambda c: None)
        self.log = log
        self.avvisa = avvisa
        self.blocco = threading.Lock()
        self.avvio = secrets.token_hex(3)   # i numeri dei comandi ripartono a ogni avvio del server
        self.n_comando = 0
        self.comando = None                 # {"id", "attiva", "t", "da"}
        self.tablet = None                  # ultimo stato detto dal tablet, con "ricevuto"
        self.ultimo_evento = None
        self.non_visti = 0
        self.cambiato = None                # chiamata quando cambia qualcosa che il flusso deve mandare subito
        self.su_stato = None                # chiamata (stato) quando il tablet accende/spegne o arma la sentinella
        self.guarda = None                  # riconosci.Riconoscitore.guarda: file -> {"cosa", "fiducia"} o None
        self.diretta_fino = 0.0             # qualcuno sta guardando la diretta fino a qui
        self.quadro = None                  # (jpeg, quando): solo l'ultimo, in memoria, mai su disco
        self._conta_non_visti()

    # ------------------------------------------------------------ vista in diretta (2026-12-23)
    def diretta(self, chi=""):
        """L'ultimo fotogramma della diretta, chiedendo al tablet di continuare. (jpeg, None) o (None, perché no)."""
        adesso, t = time.time(), self.stato_tablet()
        if not t or not t.get("attiva"):
            self.quadro = None
            return None, "la sentinella è spenta" if t else "il tablet non si fa sentire"
        nuova = adesso >= self.diretta_fino
        self.diretta_fino = adesso + DIRETTA_S
        if nuova:
            self.quadro = None
            self.log("sentinella: diretta aperta da", chi or "?")
            self._cambiato()                # al tablet subito
        q = self.quadro
        return (q[0], None) if q and adesso - q[1] < 4 else (None, "in attesa del tablet")

    def ricevi_diretta(self, dati):
        """Un fotogramma dal tablet. Se nessuno guarda si butta e gli si dice di smettere."""
        if len(dati) > MAX_DIRETTA or not _jpeg(dati):
            raise ValueError("fotogramma non valido")
        adesso = time.time()
        guardata = adesso < self.diretta_fino
        self.quadro = (dati, adesso) if guardata else None
        return {"attivi": guardata}

    # ------------------------------------------------------------ impostazioni e comandi
    def impostazioni(self):
        return impostazioni(self.cfg)

    def cambia_impostazioni(self, nuove):
        imp = correggi(nuove, self.impostazioni())
        self.cfg["sentinella"] = imp
        self.salva_config(self.cfg)
        self.log("sentinella: impostazioni", json.dumps(imp, ensure_ascii=False))
        self._cambiato()
        return imp

    def comanda(self, attiva, da="pc"):
        """Chiede al tablet di accendere o spegnere la sentinella (arriva nel flusso del pannello)."""
        with self.blocco:
            self.n_comando += 1
            self.comando = {"id": f"{self.avvio}-{self.n_comando}", "attiva": bool(attiva), "t": time.time(), "da": da}
        self.log("sentinella:", "attivazione" if attiva else "disattivazione", "chiesta da", da)
        self._cambiato()
        return dict(self.comando)

    def stato_dal_tablet(self, d, ip=""):
        prima = self.tablet or {}
        s = {k: d.get(k) for k in ("attiva", "armata", "armamento", "rumore", "perche_rumore", "telecamera",
                                    "in_coda", "visore", "livelli", "notte", "video", "da", "riaperture") if k in d}
        s["attiva"] = bool(s.get("attiva"))
        s["ricevuto"] = time.time()
        if getattr(self, "ferma", None):
            self.log("sentinella: il tablet si fa sentire di nuovo dopo", round(s["ricevuto"] - self.ferma["da"]), "s",
                     "(sorveglia)" if s["attiva"] else "(spenta)")
            self.ferma = None
        s["ip"] = ip
        self.tablet = s
        if prima.get("attiva") != s["attiva"] or prima.get("armata") != s.get("armata") \
                or prima.get("rumore") != s.get("rumore"):
            self.log("sentinella: tablet", "attiva" if s["attiva"] else "spenta",
                     "(sorveglia)" if s.get("armata") else "(in armamento)" if s["attiva"] else "",
                     "microfono: " + ("sì" if s.get("rumore") else f"no ({s.get('perche_rumore') or '-'})")
                     if s["attiva"] else "")
            self._cambiato()
            if self.su_stato:
                threading.Thread(target=self._su_stato, args=(dict(s),), daemon=True).start()
        return {"ok": True}

    def _su_stato(self, s):
        try:
            self.su_stato(s)
        except Exception as e:
            self.log("sentinella: stato non passato:", repr(e))

    def stato_tablet(self):
        t = self.tablet
        if not t or time.time() - t["ricevuto"] > STATO_VECCHIO:
            return None
        return dict(t, secondi_fa=round(time.time() - t["ricevuto"]))

    def controlla_silenzio(self, adesso=None):
        """Ogni 30 s dal pannello: se la sentinella era accesa e il tablet non manda lo stato da SILENZIO_FERMA secondi
        (app chiusa, tablet spento o bloccato, rete persa) si registra un evento "ferma" nella cartella degli eventi e si
        avvisa. Una volta sola finché il tablet non si fa risentire. Spenta di proposito (stato attiva=false) non conta."""
        adesso = adesso or time.time()
        t = self.tablet
        if not t or not t.get("attiva") or getattr(self, "ferma", None) or adesso - t["ricevuto"] < SILENZIO_FERMA:
            return None
        self.ferma = {"da": t["ricevuto"]}
        id_ = time.strftime("%Y%m%d-%H%M%S", time.localtime(adesso)) + "-ferma-" + secrets.token_hex(2)
        ultimo = time.strftime("%H:%M:%S", time.localtime(t["ricevuto"]))
        self.ricevi_file(id_, "evento", b"", valore=round(adesso - t["ricevuto"]), ora=adesso * 1000,
                         nota=f"La sentinella era accesa ma il tablet non manda più lo stato dalle {ultimo}: "
                              "app chiusa, tablet spento o bloccato, oppure rete persa.")
        self.log("sentinella: FERMA, tablet muto dalle", ultimo)
        return id_

    def per_flusso(self):
        """La parte del flusso del pannello (ogni secondo) che riguarda la sentinella: impostazioni per il tablet,
        comando in corso, stato del tablet e ultimo evento (per l'avviso sulla pagina)."""
        d = {"imp": self.impostazioni(), "non_visti": self.non_visti}
        if time.time() < self.diretta_fino:
            d["diretta"] = True
        elif self.quadro:
            self.quadro = None              # nessuno guarda più: via dalla memoria
        c = self.comando
        if c and time.time() - c["t"] < COMANDO_VALIDO:
            d["comando"] = {"id": c["id"], "attiva": c["attiva"]}
        t = self.stato_tablet()
        if t:
            d["tablet"] = {k: t.get(k) for k in ("attiva", "armata", "armamento", "rumore", "perche_rumore",
                                                  "telecamera", "in_coda", "notte")}
        if self.ultimo_evento:
            d["ultimo"] = {k: self.ultimo_evento.get(k) for k in ("id", "tipo", "ora")}
        return d

    def _cambiato(self):
        if self.cambiato:
            try:
                self.cambiato()
            except Exception as e:   # il flusso non deve far cadere la richiesta
                self.log("sentinella: aggiornamento del flusso:", repr(e))

    # ------------------------------------------------------------ eventi
    def ricevi_file(self, id_, nome, dati, tipo="", valore=None, ora=None, nota=None):
        """Un file di un evento dal tablet. Il primo file di un id crea l'evento (e lo annuncia); gli altri si
        aggiungono. Lo stesso file mandato due volte (il tablet riprova se la risposta si perde) si riscrive.
        Restituisce {"ok", "nuovo"}. ValueError per dati non validi."""
        if not ID.match(id_ or ""):
            raise ValueError("id dell'evento non valido")
        tipo_id = id_.split("-")[2]
        if nome != "evento" and not NOME.match(nome or ""):
            raise ValueError("nome del file non valido")
        if nome != "evento":
            est = Path(nome).suffix
            if len(dati) > MAX_FILE[est]:
                raise ValueError("file troppo grande")
            if est == ".jpg" and not _jpeg(dati):
                raise ValueError("non è un JPEG")
            if est == ".wav" and not _wav(dati):
                raise ValueError("non è un WAV")
            if est == ".mp4" and not _mp4(dati):
                raise ValueError("non è un MP4")
        cartella = self.cartella / sottocartella(id_)
        nuovo = False
        with self.blocco:
            if not cartella.exists():
                cartella.mkdir(parents=True)
                nuovo = True
                adesso = time.time()
                try:
                    ora = float(ora) / 1000 if ora is not None else adesso
                except (TypeError, ValueError):
                    ora = adesso
                if abs(ora - adesso) > 7 * 86400:   # orologio del tablet sbagliato: vale l'ora del PC
                    ora = adesso
                ev = {"id": id_, "tipo": tipo_id, "ora": ora, "ricevuto": adesso, "valore": valore,
                      "ritardo": round(adesso - ora)}
                if nota:
                    ev["nota"] = nota
                (cartella / "evento.json").write_text(json.dumps(ev, ensure_ascii=False), encoding="utf-8")
            elif len(list(cartella.iterdir())) > MAX_FILE_EVENTO:
                raise ValueError("troppi file per questo evento")
            if nome != "evento":
                tmp = cartella / (nome + ".tmp")
                tmp.write_bytes(dati)
                tmp.replace(cartella / nome)
        if nuovo:
            self.non_visti += 1
            self.ultimo_evento = ev
            self.log("sentinella: evento", id_, f"valore {valore}", f"(arrivato {ev['ritardo']} s dopo)"
                     if ev["ritardo"] > 5 else "")
            self._cambiato()
            threading.Thread(target=self._avvisa, args=(dict(ev),), daemon=True, name="sentinella-avviso").start()
        elif nome == "clip.mp4" and tipo_id == "movimento" and self.guarda:
            threading.Thread(target=self._riguarda, args=(id_,), daemon=True, name="sentinella-clip").start()
        return {"ok": True, "nuovo": nuovo}

    def _riconosci(self, id_, nome):
        """Guarda un file dell'evento e scrive "cosa" in evento.json. None se non si può dire."""
        f = self.file(id_, nome)
        visto = self.guarda(f) if f and self.guarda else None
        if visto:
            self._scrivi_evento(id_, visto)
            self.log("sentinella:", id_, "->", visto["cosa"], visto.get("fiducia") or "")
        return visto

    def _scrivi_evento(self, id_, nuovi):
        with self.blocco:
            f = self.cartella / sottocartella(id_) / "evento.json"
            try:
                ev = dict(json.loads(f.read_text(encoding="utf-8")), **nuovi)
                tmp = f.with_suffix(".tmp")
                tmp.write_text(json.dumps(ev, ensure_ascii=False), encoding="utf-8")
                for prova in range(20):
                    try:
                        tmp.replace(f)
                        break
                    except PermissionError:         # Windows: una pagina lo sta leggendo proprio adesso
                        if prova == 19:
                            raise
                        time.sleep(0.05)
            except (OSError, ValueError) as e:      # evento cancellato nel frattempo
                self.log("sentinella: evento non aggiornato:", repr(e))
                return
        if self.ultimo_evento and self.ultimo_evento.get("id") == id_:
            self.ultimo_evento = ev
            self._cambiato()

    def _da_avvisare(self, ev):
        """Movimenti di cose che non interessano: si salvano senza avviso. Nel dubbio si avvisa."""
        volute = AVVISA[self.impostazioni()["avvisa_per"]]
        return ev.get("tipo") != "movimento" or volute is None or not ev.get("cosa") or ev["cosa"] in volute

    def _riguarda(self, id_):
        """La clip è arrivata: se nella foto non c'era nessuno si cerca anche lì, e se serve si avvisa adesso."""
        try:
            prima = self.evento(id_) or {}
            if prima.get("cosa") == "persona":
                return
            visto = self.guarda(self.file(id_, "clip.mp4"))
            if not visto or visto["cosa"] in ("altro", prima.get("cosa")):
                return
            self._scrivi_evento(id_, visto)
            ev = dict(prima, **visto)
            if self.avvisa and not self._da_avvisare(prima) and self._da_avvisare(ev):
                self.avvisa(ev)
        except Exception as e:
            self.log("sentinella: clip non guardata:", repr(e))

    def _avvisa(self, ev):
        try:
            if ev["tipo"] == "movimento":
                ev.update(self._riconosci(ev["id"], "foto.jpg") or {})
            if not self._da_avvisare(ev):
                self.log("sentinella: niente avviso,", ev.get("cosa"))
                return
            if self.avvisa:
                self.avvisa(ev)
        except Exception as e:
            self.log("sentinella: avviso non riuscito:", repr(e))

    def evento(self, id_):
        if not ID.match(id_ or ""):
            return None
        c = self.cartella / sottocartella(id_)
        for prova in range(10):
            try:
                ev = json.loads((c / "evento.json").read_text(encoding="utf-8"))
                break
            except PermissionError:         # Windows: _scrivi_evento lo sta sostituendo proprio adesso
                if prova == 9:
                    return None
                time.sleep(0.02)
            except (OSError, ValueError):
                return None
        file = sorted(p.name for p in c.iterdir() if NOME.match(p.name))
        ev["foto"] = "foto.jpg" in file
        ev["video"] = "clip.mp4" in file
        ev["clip"] = [f for f in file if f.startswith("clip-")]
        ev["audio"] = "audio.wav" in file
        ev["cartella"] = str(c)
        return ev

    def _ids(self):
        """Gli id di tutti gli eventi, dal più recente."""
        if not self.cartella.exists():
            return []
        ids = []
        for g in self.cartella.iterdir():
            if g.is_dir() and GIORNO.match(g.name):
                ids += [i for i in (id_da(g.name, e.name) for e in g.iterdir() if e.is_dir()) if i]
        return sorted(ids, reverse=True)

    def elenco(self, quanti=60):
        return [e for e in (self.evento(i) for i in self._ids()[:quanti]) if e]

    def file(self, id_, nome):
        """Il percorso di un file di un evento, o None (niente percorsi fuori dalla cartella)."""
        if not ID.match(id_ or "") or not NOME.match(nome or ""):
            return None
        p = self.cartella / sottocartella(id_) / nome
        return p if p.is_file() else None

    def migra(self, vecchia):
        """Gli eventi della prima versione (server/sentinella-dati/<id>/) passano nella cartella nuova."""
        vecchia = Path(vecchia)
        if not vecchia.is_dir() or vecchia.resolve() == self.cartella.resolve():
            return 0
        spostati = 0
        for p in vecchia.iterdir():
            if p.is_dir() and ID.match(p.name):
                dove = self.cartella / sottocartella(p.name)
                if not dove.exists():
                    dove.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(p), str(dove))
                    spostati += 1
        if (vecchia / "visti.json").exists() and not (self.cartella / "visti.json").exists():
            self.cartella.mkdir(parents=True, exist_ok=True)
            shutil.move(str(vecchia / "visti.json"), str(self.cartella / "visti.json"))
        if spostati:
            self.log("sentinella:", spostati, "eventi spostati in", self.cartella)
            self._conta_non_visti()
        try:
            vecchia.rmdir()
        except OSError:
            pass
        return spostati

    def segna_visti(self):
        self.non_visti = 0
        try:
            self.cartella.mkdir(parents=True, exist_ok=True)
            (self.cartella / "visti.json").write_text(json.dumps({"fino": time.time()}), encoding="utf-8")
        except OSError as e:
            self.log("sentinella: visti non salvati:", repr(e))
        self._cambiato()

    def cancella(self, id_):
        if not ID.match(id_ or ""):
            raise ValueError("id dell'evento non valido")
        c = self.cartella / sottocartella(id_)
        if c.is_dir():
            shutil.rmtree(c, ignore_errors=True)
            try:
                c.parent.rmdir()   # il giorno è rimasto vuoto
            except OSError:
                pass
            self.log("sentinella: evento cancellato", id_)
            if self.ultimo_evento and self.ultimo_evento.get("id") == id_:
                self.ultimo_evento = None
            return True
        return False

    def pulisci(self, adesso=None):
        """Cancella gli eventi più vecchi di "conserva_giorni"."""
        if not self.cartella.exists():
            return 0
        limite = (adesso or time.time()) - self.impostazioni()["conserva_giorni"] * 86400
        tolti = 0
        for i in self._ids():
            ev = self.evento(i)
            if ev and ev.get("ora", 0) < limite:
                self.cancella(i)
                tolti += 1
        if tolti:
            self.log("sentinella: cancellati", tolti, "eventi vecchi")
        return tolti

    def _conta_non_visti(self):
        """All'avvio del server: gli eventi arrivati dopo l'ultima volta che l'utente li ha guardati."""
        try:
            fino = json.loads((self.cartella / "visti.json").read_text(encoding="utf-8"))["fino"]
        except (OSError, ValueError, KeyError, TypeError):
            fino = 0
        self.non_visti = sum(1 for e in self.elenco(200) if e.get("ricevuto", 0) > fino)

    def riassunto(self):
        """Per Jarvis ("com'è la sentinella?"): stato del tablet ed eventi di oggi."""
        t = self.stato_tablet()
        oggi = time.strftime("%Y%m%d")
        eventi = [e for e in self.elenco(200) if e["id"].startswith(oggi)]
        return {"tablet": t, "oggi": len(eventi), "ultimo": eventi[0] if eventi else None,
                "non_visti": self.non_visti}


def descrivi(ev):
    """La frase dell'avviso: "movimento davanti al tablet alle 14:32"."""
    if ev.get("tipo") == "ferma":
        return ("che la sentinella del tablet si è fermata: era accesa ma il tablet non si fa sentire "
                f"dalle {time.strftime('%H:%M', time.localtime((ev.get('ora') or time.time()) - (ev.get('valore') or 0)))}")
    vista = {"persona": "una persona davanti al tablet", "animale": "un animale davanti al tablet"}.get(ev.get("cosa"))
    cosa = vista or "un movimento davanti al tablet" if ev.get("tipo") == "movimento" else "un rumore vicino al tablet"
    return f"{cosa} alle {time.strftime('%H:%M', time.localtime(ev.get('ora') or time.time()))}"
