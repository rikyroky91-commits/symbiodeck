"""Motore streaming continuo per il Pilota di Jarvis: Gemini Live API (`BidiGenerateContent` su WebSocket).

Caratteristiche:
- `WebSocketClient`: client WebSocket RFC 6455 in sola libreria standard (`ws://` e `wss://`, handshake con
  `Sec-WebSocket-Accept`, frame mascherati, frammentazione, Ping->Pong automatico). `ricevi_json(timeout)` aspetta
  con `select` e legge un frame solo quando è arrivato intero: un'attesa lunga del modello restituisce `IN_ATTESA`
  e la connessione resta buona (prima il timeout del socket chiudeva la sessione dopo 1 s di silenzio).
- `StreamSchermo`: invia fotogrammi JPEG da 1024 px quando lo schermo cambia, ricorda la geometria dell'ultimo
  fotogramma (le coordinate del modello sono in quei pixel) e ne manda uno nuovo subito dopo ogni azione.
- `PilotaLive`: sessione bidirezionale (`gemini_live_modello`) con video continuo e strumenti bloccanti protetti
  in-process da `guardia.controlla_azione_diretta`. La connessione resta aperta per i comandi successivi.
"""
import base64
import hashlib
import io
import json
import os
import re
import secrets
import select
import socket
import ssl
import struct
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image as PILImage

from . import consapevolezza, effetto, gemini, guardia, orologi, solo_app, trova
from .guardia_piano import GuardiaPiano, nota_ripetizione
from .trame import descrivi_azione

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
ENDPOINT_LIVE = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)

# Pausa tra due catture del flusso e attesa massima perché lo schermo si assesti dopo un'azione
_CADENZA_VELOCITA = {"prudente": 0.70, "normale": 0.45, "razzo": 0.25}
_ASSESTAMENTO_VELOCITA = {"prudente": 0.45, "normale": 0.35, "razzo": 0.16}

ASSESTAMENTO_IN_PIU = 0.6 # una pagina che sta ancora cambiando a tempo scaduto: si aspetta al massimo altri 0,6 s
LATO_FLUSSO = 1024
LATO_TROVA = 1600         # per cercare un bersaglio serve più dettaglio: a 1024 il testo di un 4K non si legge
SCALA_MODELLO = 1000      # coordinate dei modelli Gemini: 0-1000 su entrambi gli assi
CONTROLLO_MAX = 2.0       # quanto la verifica finale può far aspettare dopo l'ultima parola di Maverick
CONTROLLO_MAX_DUBBIO = 5.0  # lo stesso, se l'ultimo clic non ha cambiato niente sullo schermo
ATTESA_SETUP = 15.0       # secondi per il setupComplete del server
RIUSO_MAX = 60.0          # una connessione ferma da più di così si riapre (comandi a raffica = niente handshake)
# Turno chiuso subito dopo un'azione senza una parola: si aspetta che il modello continui. Prima 8 s fissi (5,5 s
# persi a ogni compito finito in silenzio). La scheda v2 proponeva 2,5 s fissi, ma un modello che ci mette 3 s a
# decidere il passo dopo avrebbe chiuso a metà un compito non finito («Fatto.» falso): ora il doppio del tempo di
# reazione più lento visto nel compito, tra 2,5 e 8 s.
ATTESA_DOPO_AZIONE = 8.0
ATTESA_DOPO_AZIONE_MIN = 2.5
SILENZIO_MAX = 60.0       # nessun messaggio dal server per così tanto mentre lavora = bloccato
MAX_AZIONI = 120
MAX_AZIONI_AUTONOMO = 500
MAX_RIPETIZIONI = 4       # stessa azione con gli stessi valori di fila = lo schermo non risponde: ci si ferma
MAX_RIPETIZIONI_AUTONOMO = 12
_RIPETIBILI = {"scorri", "tasti", "attendi", "raffica_clic", "sequenza_tasti"}

# Strumenti che non toccano lo schermo: niente fotogramma nuovo dopo
_SOLO_LETTURA = {"schermi", "finestre", "controlli", "annota", "aggiorna_lista", "pulisci_annotazioni",
                 "aggiorna_annotazione", "sottotitolo"}
# Strumenti che accettano guarda=: in Live l'immagine di ritorno non arriva al modello (vede il flusso)
_CON_GUARDA = {"clic", "trascina", "raffica_clic", "trascina_percorso", "scorri", "scrivi", "tasti",
               "sequenza_tasti", "passi", "usa_controllo", "apri_app", "apri_sito", "cerca_su"}
# Azioni del puntatore: se dopo non cambia niente, quasi sempre sono andate a vuoto (effetto.py)
_PUNTATORE = {"clic", "trova", "usa_controllo", "raffica_clic", "trascina"}


def _e_compito_autonomo(testo: str) -> bool:
    """True se l'utente chiede un gioco/gara/traduzione continua a lungo orizzonte."""
    t = " ".join(str(testo or "").lower().split())
    parole = (
        "gioca tu", "gioca per me", "play it for me", "continua finch", "autonomamente",
        "senza fermarti", "gara wikipedia", "wikipedia race", "click speed", "raffica",
        "traduci dal vivo", "traduzione live", "sottotitoli live", "suona il piano",
    )
    return any(p in t for p in parole)

IN_ATTESA = object()   # ricevi_json: nessun messaggio entro il timeout, la connessione è ancora valida

# Solo i modelli "live" / "native-audio" accettano BidiGenerateContent (elenco di Google del 2026-12-15:
# gemini-3.8-live, gemini-4-live, gemini-3.1-flash-live-preview, gemini-2.5-flash-native-audio-*).
# gemini-3.8-flash, il primo predefinito, non c'è: il setup sarebbe sempre rifiutato. Provati dal vivo con schermo
# finto 4K: gemini-4-live clic al pixel giusto in 0,75-1,2 s; gemini-3.8-live meno preciso e ripete i clic
MODELLO_LIVE = "gemini-4-live"


def modello_live(imp) -> str:
    scelto = str((imp or {}).get("gemini_live_modello") or "").strip()
    if "live" in scelto or "native-audio" in scelto:
        return scelto
    return MODELLO_LIVE


def _maschera(dati: bytes, chiave: bytes) -> bytes:
    """XOR con la chiave di 4 byte ripetuta, su interi grandi: veloce anche per fotogrammi da 150 KB."""
    n = len(dati)
    if not n:
        return b""
    ripetuta = (chiave * (n // 4 + 1))[:n]
    return (int.from_bytes(dati, "big") ^ int.from_bytes(ripetuta, "big")).to_bytes(n, "big")


class WebSocketErrore(OSError):
    """Errore di connessione o protocollo WebSocket."""


class WebSocketClient:
    """Client WebSocket RFC 6455 minimale in sola libreria standard."""

    def __init__(self, url: str, headers: dict = None, timeout: float = 15.0):
        self.url = url
        self.headers = dict(headers or {})
        self.timeout = float(timeout)
        self._sock = None
        self._buf = bytearray()
        self._frammenti = []
        self._opcode_msg = None
        self._invio_lock = threading.Lock()
        self._chiuso = False
        self.motivo_chiusura = ""
        self._connetti()

    def _connetti(self):
        u = urllib.parse.urlparse(self.url)
        if u.scheme not in ("ws", "wss"):
            raise ValueError(f"schema non supportato: {u.scheme}")
        host = u.hostname
        port = u.port or (443 if u.scheme == "wss" else 80)
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")

        raw_sock = socket.create_connection((host, port), timeout=self.timeout)
        raw_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        if u.scheme == "wss":
            ctx = ssl.create_default_context()
            self._sock = ctx.wrap_socket(raw_sock, server_hostname=host)
        else:
            self._sock = raw_sock
        # Il timeout del socket resta questo per sempre (vale anche per sendall dal thread del flusso):
        # l'attesa dei messaggi la fa select in ricevi_json, così un timeout non lascia mai un frame a metà
        self._sock.settimeout(self.timeout)

        key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        atteso = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")

        host_hdr = f"{host}:{port}" if u.port else host
        righe = [
            f"GET {path} HTTP/1.1",
            f"Host: {host_hdr}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {key}",
            "Sec-WebSocket-Version: 13",
        ]
        for k, v in self.headers.items():
            righe.append(f"{k}: {v}")
        self._sock.sendall(("\r\n".join(righe) + "\r\n\r\n").encode("utf-8"))

        risposta = bytearray()
        while b"\r\n\r\n" not in risposta:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise WebSocketErrore("handshake interrotto dal server")
            risposta.extend(chunk)
            if len(risposta) > 32768:
                raise WebSocketErrore("intestazioni handshake troppo grandi")
        fine_hdr = risposta.index(b"\r\n\r\n")
        head = risposta[:fine_hdr].decode("latin1", "replace")
        self._buf.extend(risposta[fine_hdr + 4:])

        linee = head.split("\r\n")
        if not linee or "101" not in linee[0]:
            raise WebSocketErrore(f"handshake rifiutato: {linee[0] if linee else 'vuoto'}")
        hdr_map = {}
        for ln in linee[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                hdr_map[k.strip().lower()] = v.strip()
        if hdr_map.get("sec-websocket-accept") != atteso:
            raise WebSocketErrore("Sec-WebSocket-Accept non valido")

    @property
    def aperto(self) -> bool:
        return not self._chiuso and self._sock is not None

    def _invia_frame(self, opcode: int, payload: bytes):
        with self._invio_lock:
            sock = self._sock
            if self._chiuso or sock is None:
                raise WebSocketErrore("socket chiuso")
            b1 = 0x80 | (opcode & 0x0F)
            n = len(payload)
            mask = secrets.token_bytes(4)
            if n < 126:
                header = struct.pack("!BB", b1, 0x80 | n)
            elif n < 65536:
                header = struct.pack("!BBH", b1, 0x80 | 126, n)
            else:
                header = struct.pack("!BBQ", b1, 0x80 | 127, n)
            sock.sendall(header + mask + _maschera(payload, mask))

    def invia_json(self, obj: dict):
        self._invia_frame(0x1, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _frame_dal_buffer(self):
        """(fin, opcode, payload) se nel buffer c'è un frame intero, altrimenti None (il buffer resta com'è)."""
        buf = self._buf
        if len(buf) < 2:
            return None
        b1, b2 = buf[0], buf[1]
        pos = 2
        length = b2 & 0x7F
        if length == 126:
            if len(buf) < 4:
                return None
            (length,) = struct.unpack_from("!H", buf, 2)
            pos = 4
        elif length == 127:
            if len(buf) < 10:
                return None
            (length,) = struct.unpack_from("!Q", buf, 2)
            pos = 10
        mask_key = b""
        if b2 & 0x80:
            if len(buf) < pos + 4:
                return None
            mask_key = bytes(buf[pos:pos + 4])
            pos += 4
        if len(buf) < pos + length:
            return None
        payload = bytes(buf[pos:pos + length])
        del buf[:pos + length]
        if mask_key:
            payload = _maschera(payload, mask_key)
        return bool(b1 & 0x80), b1 & 0x0F, payload

    def _dati_pronti(self, attesa) -> bool:
        sock = self._sock
        if sock is None:
            raise WebSocketErrore("socket chiuso")
        pendenti = getattr(sock, "pending", None)   # TLS: dati già decifrati che select non vede
        if pendenti is not None and pendenti() > 0:
            return True
        try:
            pronti, _, _ = select.select([sock], [], [], attesa)
        except (OSError, ValueError):
            if self._chiuso:
                raise WebSocketErrore("socket chiuso")
            raise
        return bool(pronti)

    def _riempi(self):
        sock = self._sock
        if sock is None:
            raise WebSocketErrore("socket chiuso")
        try:
            chunk = sock.recv(65536)
        except (socket.timeout, ssl.SSLWantReadError):
            return   # record TLS senza dati applicativi o rete lenta: il buffer è intatto, si riprova
        if not chunk:
            self.chiudi()
            raise WebSocketErrore("connessione chiusa")
        self._buf.extend(chunk)

    def ricevi_json(self, timeout: float = None):
        """Il prossimo messaggio JSON; None se la connessione si è chiusa; IN_ATTESA se entro `timeout` secondi
        non è arrivato niente (la connessione resta valida). timeout=None aspetta senza limite."""
        scadenza = None if timeout is None else time.monotonic() + max(0.0, float(timeout))
        while not self._chiuso:
            fr = self._frame_dal_buffer()
            if fr is None:
                attesa = None if scadenza is None else scadenza - time.monotonic()
                if attesa is not None and attesa <= 0:
                    return IN_ATTESA
                if not self._dati_pronti(attesa):
                    return IN_ATTESA
                self._riempi()
                continue
            fin, opcode, payload = fr
            if opcode == 0x8:  # Close: il server spiega il perché (modello sbagliato, chiave non valida…)
                if len(payload) > 2:
                    self.motivo_chiusura = payload[2:].decode("utf-8", "replace")[:300]
                self.chiudi()
                return None
            if opcode == 0x9:  # Ping -> Pong automatico
                try:
                    self._invia_frame(0xA, payload)
                except OSError:
                    pass
                continue
            if opcode == 0xA:  # Pong
                continue
            if opcode != 0x0:
                self._opcode_msg = opcode
                self._frammenti = [payload]
            else:
                self._frammenti.append(payload)
            if fin:
                completo = b"".join(self._frammenti)
                op, self._frammenti, self._opcode_msg = self._opcode_msg, [], None
                if op in (0x1, 0x2):
                    return json.loads(completo.decode("utf-8"))
        return None

    def chiudi(self):
        if self._chiuso:
            return
        self._chiuso = True
        sock, self._sock = self._sock, None
        if sock is None:
            return
        try:
            with self._invio_lock:
                sock.sendall(struct.pack("!BB", 0x88, 0x80) + secrets.token_bytes(4))
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass


class StreamSchermo:
    """Invia fotogrammi JPEG leggeri dello schermo quando cambia (o come battito ogni 2 s) e subito dopo ogni
    azione. `geometria` dice come tradurre i pixel dell'ultimo fotogramma in pixel veri dello schermo."""

    def __init__(self, invia_frame, velocita_fn=lambda: "normale", cattura_fn=None, diff_fn=None):
        self._invia_frame = invia_frame
        self._velocita_fn = velocita_fn
        self._cattura_fn = cattura_fn
        self._diff_fn = diff_fn
        self._stop = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self._prec = None
        self._ultimo_invio = 0.0
        self.geometria = None

    def avvia(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def ferma(self):
        self._stop.set()
        if self._thread and self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.5)

    def _cattura(self):
        """(immagine PIL, zona dello schermo che ritrae), nera fuori dall'app condivisa in modalità una sola app
        (solo_app.py)."""
        img, zona = self._cattura_grezza()
        if img is not None and zona is not None:
            img = solo_app.applica(img, zona)
        return img, zona

    def _cattura_grezza(self):
        """Con la scheda video (dxcam, Desktop Duplication) se c'è ed è lo stesso schermo di mss, se no mss (desktop
        remoto, macchine virtuali, driver che si riavvia)."""
        if self._cattura_fn is not None:
            img = self._cattura_fn()
            zona = {"left": 0, "top": 0, "width": img.width, "height": img.height} if img is not None else None
            return img, zona
        import mss
        with mss.mss() as m:
            mon = m.monitors[1]
            zona = {"left": mon["left"], "top": mon["top"], "width": mon["width"], "height": mon["height"]}
            img = self._cattura_gpu(zona)
            if img is not None:
                return img, zona
            grezza = m.grab(mon)
        return PILImage.frombytes("RGB", grezza.size, grezza.bgra, "raw", "BGRX"), zona

    _gpu = {"camera": None, "provata": False, "ultima": None, "blocco": threading.Lock()}

    def _cattura_gpu(self, zona):
        """Fotogramma da dxcam, solo se ritrae esattamente la zona di mss: dxcam prende lo schermo principale, che
        su Windows sta in (0,0); se monitors[1] di mss è un altro schermo le coordinate dei clic sarebbero sbagliate.
        None = si usa mss."""
        g = StreamSchermo._gpu
        if os.name != "nt" or os.environ.get("JARVIS_NO_DXCAM") == "1":
            return None
        with g["blocco"]:   # il ciclo del flusso e il fotogramma dopo un'azione arrivano da due thread
            return self._cattura_gpu_bloccata(g, zona)

    @staticmethod
    def _cattura_gpu_bloccata(g, zona):
        if not g["provata"]:
            g["provata"] = True
            try:
                import dxcam
                g["camera"] = dxcam.create(output_color="RGB")
            except Exception:
                g["camera"] = None
        cam = g["camera"]
        if cam is None or zona["left"] != 0 or zona["top"] != 0:
            return None
        try:
            fotogramma = cam.grab()
        except Exception:
            g["camera"] = None   # driver riavviato o sessione remota: da qui in poi mss
            return None
        if fotogramma is None:   # dxcam dà None se lo schermo non è cambiato dall'ultima presa
            img = g["ultima"]
        else:
            img = PILImage.fromarray(fotogramma)
            g["ultima"] = img
        if img is None or img.size != (zona["width"], zona["height"]):
            return None
        return img

    def _diff(self, img_a, img_b) -> float:
        if self._diff_fn is not None:
            return float(self._diff_fn(img_a, img_b))
        from .schermo_mcp import differenza_immagini
        return differenza_immagini(img_a, img_b)

    @staticmethod
    def _comprimi(img: PILImage.Image, lato_max=LATO_FLUSSO, qualita=65):
        im = img.copy()
        if max(im.size) > lato_max:
            # BILINEAR (con il filtro proporzionato alla riduzione di PIL): 4K -> 1024 in ~30 ms invece di ~85 ms con
            # LANCZOS, testo dell'interfaccia ancora leggibile
            im.thumbnail((lato_max, lato_max), PILImage.BILINEAR)
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=qualita)
        return buf.getvalue(), im.width, im.height

    def scatta(self):
        """Lo schermo adesso come immagine, senza mandarlo né ricordarlo (per misurare l'effetto di un'azione)."""
        return self._cattura()[0]

    def fotogramma(self, lato=LATO_FLUSSO, qualita=65):
        """JPEG dello schermo adesso (aggiorna la geometria come un fotogramma del flusso), senza mandarlo."""
        img, zona = self._cattura()
        if img is None:
            return b""
        jpeg, w, h = self._comprimi(img, lato, qualita)
        with self._lock:
            self.geometria = {"sinistra": zona["left"], "alto": zona["top"], "scala": w / max(1, zona["width"]),
                              "larghezza": w, "altezza": h,
                              "larghezza_vera": zona["width"], "altezza_vera": zona["height"]}
            self._prec = img
            self._ultimo_invio = time.monotonic()
        return jpeg

    def _invia(self, img, zona):
        jpeg, w, h = self._comprimi(img)
        with self._lock:
            self.geometria = {"sinistra": zona["left"], "alto": zona["top"], "scala": w / max(1, zona["width"]),
                              "larghezza": w, "altezza": h,
                              "larghezza_vera": zona["width"], "altezza_vera": zona["height"]}
            self._prec = img
            self._ultimo_invio = time.monotonic()
        self._invia_frame(jpeg)

    def invia_dopo_azione(self, prima=None):
        """Aspetta che lo schermo si assesti e manda subito il fotogramma: il modello vede l'esito dell'azione prima
        della risposta dello strumento. Con `prima` (lo schermo di prima dell'azione) sa già se è cambiato: due
        fotogrammi uguali di fila bastano (0,1 s invece del tempo intero). Se a tempo scaduto sta ancora cambiando
        (pagina che carica) aspetta ancora un po'. Restituisce l'ultima immagine."""
        vel = str(self._velocita_fn() or "normale").lower()
        limite = _ASSESTAMENTO_VELOCITA.get(vel, 0.35)
        inizio = time.monotonic()
        img, zona = self._cattura()
        if img is None:
            return None
        cambiato = prima is not None and prima.size == img.size and self._diff(prima, img) >= 1.0
        fermi = 0
        while True:
            passato = time.monotonic() - inizio
            if (cambiato and fermi >= 2) or (passato >= limite and (not cambiato or fermi)) or \
                    passato >= limite + ASSESTAMENTO_IN_PIU:
                break
            time.sleep(0.05)
            curr, zona = self._cattura()
            if curr is None:
                break
            if self._diff(img, curr) >= 2.0:
                cambiato, fermi = True, 0
            else:
                fermi += 1
            img = curr
        self._invia(img, zona)
        return img

    def _loop(self):
        while not self._stop.is_set():
            try:
                img, zona = self._cattura()
                if img is not None:
                    ora = time.monotonic()
                    with self._lock:
                        prec, ultimo = self._prec, self._ultimo_invio
                    if prec is None or (ora - ultimo) >= 2.0 or self._diff(prec, img) >= 2.5:
                        self._invia(img, zona)
            except Exception:
                pass
            vel = str(self._velocita_fn() or "normale").lower()
            self._stop.wait(_CADENZA_VELOCITA.get(vel, 0.45))


DECL_TROVA = {
    "name": "trova",
    "description": ("Trova sullo schermo un elemento detto a parole («il campo di ricerca», «il pulsante Invia», "
                    "«il secondo risultato») e, con `azione`, ci agisce subito: clic, doppio_clic, clic_destro o "
                    "scrivi (con `testo`: clic nel campo e poi scrive). Restituisce dove l'ha trovato (scala "
                    "0-1000). Usalo invece di indovinare le coordinate."),
    "parameters": {"type": "OBJECT", "properties": {
        "descrizione": {"type": "STRING"}, "azione": {"type": "STRING"}, "testo": {"type": "STRING"}},
        "required": ["descrizione"]},
}


def _dichiarazioni_live():
    """Gli strumenti dello schermo senza `screenshot` (in Live lo schermo arriva già nel flusso video) e senza
    `NON_BLOCKING`: un'azione sullo schermo dipende dall'esito della precedente, il modello deve aspettarla. Più
    `trova` (dal 2026-12-16, idea da Freefall): il bersaglio si nomina invece di indovinarne i pixel."""
    from .pilota import STRUMENTI_PILOTA_GEMINI
    decls = [dict(d) for d in STRUMENTI_PILOTA_GEMINI[0]["functionDeclarations"] if d.get("name") != "screenshot"]
    return [{"functionDeclarations": decls + [dict(DECL_TROVA)]}]


def riga_registro(nome: str, args: dict, risp: dict, secondi: float) -> str:
    """Una riga leggibile per il log: strumento, argomenti accorciati, esito. Niente immagini né testi lunghi."""
    def corto(v):
        t = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else repr(v)
        return t if len(t) <= 80 else t[:77] + "..."
    a = ", ".join(f"{k}={corto(v)}" for k, v in (args or {}).items() if k != "guarda")
    if "errore" in risp:
        esito = "ERRORE " + str(risp["errore"])[:120]
    else:
        esito = str(risp.get("risultato", ""))[:120]
    return f"{secondi:5.1f}s {nome}({a}) -> {esito}".replace("\n", " ")


class PilotaLive:
    """Pilota streaming continuo via Gemini Live API (`BidiGenerateContent`)."""

    def __init__(self, dati: Path, impostazioni, porta, chiave_interna, file_config,
                 ws_factory=None, strumenti_mod=None, cattura_fn=None, solo_testo=False,
                 candidati_uia=None, trova_gemini=None):
        self.dati = dati
        self.imp = impostazioni
        self.porta = porta
        self.chiave_interna = chiave_interna
        self.file_config = file_config
        self._ws_factory = ws_factory
        self._strumenti_mod = strumenti_mod
        self._cattura_fn = cattura_fn
        self._solo_testo = solo_testo
        self._candidati_uia = candidati_uia     # per i test: () -> [trova.Candidato]; None = UI Automation vera
        self._trova_gemini = trova_gemini       # per i test: (descrizione, jpeg, imp) -> (x, y) | None
        self._riferimenti = []                  # (x, y, descrizione) restituiti da trova nel compito, scala 0-1000
        self._trova_fallito = False
        self.orologi = orologi.Orologi("live", Path(dati) / "orologi")   # dove va il tempo (orologi.py)
        self.ultimi_orologi = None
        self._inviato_al_modello = 0.0          # quando è partita la richiesta o l'ultima risposta di uno strumento
        self._ms_guardia = 0

        self.occupato = False
        self.progressi = []
        self.registro = []      # una riga per ogni strumento usato nell'ultima sessione (va nel log di Jarvis)
        self._overlay_env = {}
        self._ws = None
        self._ws_scaduta = False
        self._ultimo_uso = 0.0
        self._stream = None
        self._blocco = threading.Lock()
        self._ferma_ev = threading.Event()
        self._setup_ev = threading.Event()

        self._su_testo = self._su_azione = self._su_fine = lambda *a: None
        self._su_audio = lambda pcm: False      # True = suonato (lo collega principale.py: Uscita.accoda)
        self._su_interruzione = lambda: None
        self.audio_detto = False                # l'esito finale l'ha già detto a voce Gemini Live
        self._risposta_ts = 0.0                 # quando è partita l'ultima risposta di uno strumento
        self._reazione_max = 0.0                # il tempo di reazione più lungo del modello in questo compito
        self.ultime_metriche = None

        self._t0 = 0.0
        self._azioni = 0
        self._turni = 0
        self._errori_consecutivi = 0
        self._testo_turno = []
        self.riusata = False
        self._lock_ws = threading.Lock()        # connessione: la apre prepara() o il compito, mai tutti e due
        self._richiesta = ""
        self._incerto = ""                      # perché l'esito va ricontrollato prima di dire «fatto»
        self._ricontrollato = False
        self._scritto, self._punto_clic = None, (0.0, 0.0)      # ultimo testo scritto e dove (_gia_scritto)
        self._controllo = None                  # la verifica finale in corso: {"fatto": Event, "esito": (…)}
        self._controlla_esito = None            # per i test: (richiesta, jpeg, imp) -> ("si"|"no"|…, cosa vede)

    def ascoltatori(self, testo, azione, fine, audio=None, interruzione=None):
        self._su_testo, self._su_azione, self._su_fine = testo, azione, fine
        if audio is not None:
            self._su_audio = audio
        if interruzione is not None:
            self._su_interruzione = interruzione

    def imposta_overlay(self, env_dict: dict):
        self._overlay_env = dict(env_dict or {})

    def prepara(self):
        """Apre la connessione in anticipo, quando l'utente comincia a parlare: handshake TLS, WebSocket e conferma
        del setup (0,5-1,5 s) sono già fatti quando arriva il compito. In sottofondo, e se non riesce pazienza."""
        if self.occupato or self._lock_ws.locked() or self._connessione_fresca():
            return
        if self._ws_factory is None and not gemini.pronto(self.imp):
            return
        threading.Thread(target=self._prepara_in_sottofondo, daemon=True, name="live-pronto").start()

    def _prepara_in_sottofondo(self):
        with self._lock_ws:
            if self.occupato or self._connessione_fresca():
                return
            try:
                self._apri_e_conferma()
                self._ultimo_uso = time.monotonic()
            except Exception:
                self._chiudi_ws()

    def _connessione_fresca(self) -> bool:
        ws = self._ws
        return (ws is not None and getattr(ws, "aperto", True) and not self._ws_scaduta
                and time.monotonic() - self._ultimo_uso <= RIUSO_MAX)

    def nuova_conversazione(self):
        self.ferma()

    def interrompi(self):
        self.ferma()

    def _ferma_flusso(self):
        self._setup_ev.clear()
        if self._stream is not None:
            self._stream.ferma()
            self._stream = None

    def _chiudi_ws(self):
        ws, self._ws = self._ws, None
        self._ws_scaduta = False
        if ws is not None:
            ws.chiudi()

    def ferma(self):
        self._ferma_ev.set()
        try:   # azioni lunghe già partite (raffiche, sequenze di tasti, percorsi): si fermano subito
            fn = getattr(self._modulo_schermo(), "frena", None)
            if fn is not None:
                fn()
        except Exception:
            pass
        self._ferma_flusso()
        self._chiudi_ws()
        self.occupato = False

    def _modulo_schermo(self):
        if self._strumenti_mod is not None:
            return self._strumenti_mod
        from . import schermo_mcp   # all'import imposta anche la consapevolezza DPI: pixel veri nelle catture
        return schermo_mcp

    def _chiedi_conferma_jarvis(self, descrizione, impronta_azione="", sempre_ok=False, alto=False):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.porta}/jarvis/interno/conferma",
            data=json.dumps({
                "descrizione": descrizione,
                "impronta": impronta_azione,
                "sempre_ok": sempre_ok,
                "alto": alto,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Interno": self.chiave_interna},
        )
        try:
            with urllib.request.urlopen(req, timeout=110) as r:
                return bool(json.loads(r.read()).get("ok"))
        except (OSError, ValueError):
            return False

    def _messaggio_setup(self) -> dict:
        modello = modello_live(self.imp)
        voce_raw = str(self.imp.get("voce") or "gemini:Charon")
        voce_nome = voce_raw.split(":", 1)[1] if voce_raw.startswith("gemini:") else "Charon"
        try:
            base_sys = (Path(__file__).resolve().parent / "pilota.md").read_text(encoding="utf-8")
        except OSError:
            base_sys = "Sei il pilota GUI di Jarvis."
        extra_live = (
            "\n\n## Modalità Live\n"
            "Vedi lo schermo principale in un flusso video continuo: non esiste lo strumento screenshot. "
            "Le coordinate di clic, trascina, scorri, passi e annota sono nella scala 0-1000 dell'ULTIMO "
            "fotogramma (x=0 bordo sinistro, x=1000 bordo destro, y=0 in alto, y=1000 in basso). Dopo ogni azione ricevi un fotogramma aggiornato prima della risposta "
            "dello strumento: guardalo prima del passo successivo. Puoi disegnare schizzi (`tracciato`), "
            "checklist spuntabili (`lista` + `aggiorna_lista`), fumetti e pillole (`pillola` con `id`, poi "
            "`aggiorna_annotazione` per cambiarne il testo: punteggi, contatori) sullo schermo. "
            "Quando hai finito rispondi con una o due frasi."
        )
        if self._solo_trova():
            extra_live += (
                "\n\n## Niente coordinate a occhio\n"
                "Per cliccare, fare doppio clic o scrivere in un campo usa `trova` con una descrizione breve "
                "(«il campo di ricerca», «il pulsante Invia», «il secondo risultato») e l'`azione`: trova "
                "l'elemento e agisce in una sola chiamata. `clic` con coordinate è accettato solo vicino a un "
                "punto che `trova` ti ha già restituito; se `trova` non trova niente, allora puoi usare le "
                "coordinate che vedi. `trascina` (per disegnare: forme, linee, lancette), "
                "scorrere, tasti, scrivere nel campo già attivo e annotare non hanno limiti."
            )
        # I modelli Live rispondono solo in AUDIO (provato il 2026-12-15: TEXT → «response modalities (TEXT) is
        # not supported»). L'esito testuale per Jarvis arriva dalla trascrizione di quello che dice
        gen_cfg = {"responseModalities": ["TEXT"] if self._solo_testo else ["AUDIO"]}
        setup = {
            "model": f"models/{modello}",
            "generationConfig": gen_cfg,
            "systemInstruction": {"parts": [{"text": base_sys + consapevolezza.per_pilota(self.imp) + extra_live}]},
            "tools": _dichiarazioni_live(),
            # con il video la sessione durerebbe pochi minuti: la finestra scorrevole la tiene viva
            "contextWindowCompression": {"slidingWindow": {}},
        }
        if not self._solo_testo:
            gen_cfg["speechConfig"] = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voce_nome}}}
            setup["outputAudioTranscription"] = {}
        return {"setup": setup}

    def invia_audio_pcm(self, pcm_16k: bytes):
        ws = self._ws
        if ws is None or not pcm_16k or not self._setup_ev.is_set():
            return
        try:
            ws.invia_json({"realtimeInput": {"audio": {
                "mimeType": "audio/pcm;rate=16000", "data": base64.b64encode(pcm_16k).decode("ascii")}}})
        except OSError:
            pass

    def _invia_frame(self, jpeg_bytes: bytes):
        ws = self._ws
        if ws is None or not jpeg_bytes or not self._setup_ev.is_set():
            return
        try:
            ws.invia_json({"realtimeInput": {"video": {
                "mimeType": "image/jpeg", "data": base64.b64encode(jpeg_bytes).decode("ascii")}}})
        except OSError:
            pass

    def chiedi(self, testo: str):
        with self._blocco:
            if self.occupato and self._ws is not None:
                # Correzione in corsa mentre lavora
                try:
                    self._ws.invia_json({"clientContent": {
                        "turns": [{"role": "user", "parts": [{"text": testo}]}], "turnComplete": True}})
                except OSError:
                    pass
                return
            self.occupato = True
            self._ferma_ev.clear()
            self._t0 = time.monotonic()
            self._azioni = 0
            self._turni = 0
            self._errori_consecutivi = 0
            self._testo_turno = []
            self.registro = []
            self.audio_detto = False
            self._risposta_ts = 0.0
            self._reazione_max = 0.0
            self._riferimenti = []
            self._trova_fallito = False
            self._richiesta, self._incerto, self._ricontrollato = testo, "", False
            self._scritto, self._punto_clic = None, (0.0, 0.0)
            self._controllo = None
            self.orologi.inizio(self._t0)
        threading.Thread(target=self._sessione, args=(testo,), daemon=True).start()

    def _apri_ws(self):
        if self._ws_factory is not None:
            return self._ws_factory()
        k = gemini.chiave()
        if not k:
            raise RuntimeError("chiave Gemini mancante")
        return WebSocketClient(ENDPOINT_LIVE, headers={"X-Goog-Api-Key": k}, timeout=20.0)

    def _attendi_setup(self, ws=None, annullabile=True):
        ws = ws or self._ws
        scadenza = time.monotonic() + ATTESA_SETUP
        while not (annullabile and self._ferma_ev.is_set()):
            resto = scadenza - time.monotonic()
            if resto <= 0:
                raise WebSocketErrore("Gemini Live non ha confermato il setup")
            msg = ws.ricevi_json(timeout=min(1.0, resto))
            if msg is IN_ATTESA:
                continue
            if msg is None:
                motivo = getattr(ws, "motivo_chiusura", "") or "modello o chiave non validi?"
                raise WebSocketErrore(f"Gemini Live ha chiuso la connessione durante il setup: {motivo}")
            if "setupComplete" in msg:
                return

    def _apri_e_conferma(self, annullabile=False):
        self._chiudi_ws()
        ws = self._apri_ws()
        self._ws = ws
        ws.invia_json(self._messaggio_setup())
        self._attendi_setup(ws, annullabile)

    def _svuota_ws(self):
        """Prima di riusare la connessione: butta i messaggi rimasti dal compito precedente."""
        for _ in range(200):
            msg = self._ws.ricevi_json(timeout=0)
            if msg is IN_ATTESA:
                return
            if msg is None or "goAway" in msg:
                raise WebSocketErrore("connessione Live non più valida")
        raise WebSocketErrore("troppi messaggi arretrati")

    def _prepara_connessione(self):
        """Riusa la connessione già pronta (del comando precedente o di `prepara`), altrimenti ne apre una nuova."""
        with self._lock_ws:
            if self._connessione_fresca():
                try:
                    self._svuota_ws()
                    self.riusata = True
                    return
                except Exception:
                    pass
            self.riusata = False
            self._apri_e_conferma(annullabile=True)

    def _applica_env_schermo(self):
        os.environ["JARVIS_VELOCITA_PILOTA"] = str(self.imp.get("velocita_pilota") or "normale")
        os.environ["JARVIS_PRESA_MOUSE"] = "1" if self.imp.get("presa_controllo_mouse", True) else "0"
        os.environ["JARVIS_TOLLERANZA_PUNTATORE"] = str(self.imp.get("tolleranza_puntatore") or "normale")
        os.environ["JARVIS_INPUT_PILOTA"] = str(self.imp.get("input_pilota") or "guida")
        os.environ["JARVIS_LATO_SCHERMO"] = str(LATO_FLUSSO)
        os.environ["JARVIS_CONFERME"] = str(self.imp.get("conferme") or "irreversibili")
        for k, v in (self._overlay_env or {}).items():
            os.environ[k] = str(v)

    def _allinea_coordinate(self, mod):
        """I modelli Live danno le posizioni nella scala 0-1000 di Gemini (x da sinistra, y dall'alto), non in
        pixel del fotogramma: provato il 2026-12-15 con gemini-3.8-live e gemini-4-live (pulsante con centro in
        (160,485) su 1024x576 → annota in (156,842), anche con il prompt che chiedeva pixel)."""
        allinea = getattr(mod, "allinea_riferimento", None)
        geo = self._stream.geometria if self._stream is not None else None
        if allinea is not None and geo:
            allinea(geo["sinistra"], geo["alto"], SCALA_MODELLO / max(1, geo["larghezza_vera"]),
                    SCALA_MODELLO, SCALA_MODELLO, 1, scala_y=SCALA_MODELLO / max(1, geo["altezza_vera"]))

    def _solo_trova(self) -> bool:
        """Coordinate libere solo vicino a quello che `trova` ha restituito (impostazione coordinate_live)."""
        return str(self.imp.get("coordinate_live") or "trova") == "trova"

    def _esegui_schermo(self, nome: str, args: dict):
        """Uno strumento di schermo_mcp passato dalla guardia: (risposta, azione_fatta). Le eccezioni (anche
        PRESA_CONTROLLO_UTENTE) salgono a chi chiama."""
        mod = self._modulo_schermo()
        fn = getattr(mod, nome, None) if nome != "screenshot" else None
        if fn is None:
            return {"errore": f"strumento sconosciuto: {nome}"}, False
        livello = self.imp.get("conferme") or "irreversibili"
        t_guardia = time.monotonic()
        ok, motivo = guardia.controlla_azione_diretta(
            f"mcp__schermo__{nome}", args, livello=livello, chiedi_fn=self._chiedi_conferma_jarvis
        )
        self._ms_guardia += round((time.monotonic() - t_guardia) * 1000)
        if not ok:
            return {"errore": motivo}, False
        doppione = self._gia_scritto(nome, args)
        if doppione:
            return {"risultato": doppione}, False
        self._applica_env_schermo()
        if hasattr(mod, "conferma_clic"):   # clic su Invia/Elimina/Paga: conferma a voce
            mod.conferma_clic = lambda descrizione: self._chiedi_conferma_jarvis(descrizione)
        self._allinea_coordinate(mod)
        if nome in _CON_GUARDA:
            args["guarda"] = False   # l'esito lo vede nel fotogramma mandato subito dopo
        out = fn(**args)
        if isinstance(out, list):
            testi = [str(x) for x in out if not (hasattr(x, "data") and getattr(x, "format", "") == "jpeg")]
            return {"risultato": " ".join(testi) or "Fatto."}, nome not in _SOLO_LETTURA
        return {"risultato": str(out)}, nome not in _SOLO_LETTURA

    def _gia_scritto(self, nome: str, args: dict) -> str:
        """Lo stesso testo due volte nello stesso campo viene doppio («sentinellasentinella», visto con Gemini vero il
        2026-12-25). La prima volta che succede non si scrive e lo si dice; se insiste, è voluto. "" = si può fare."""
        if nome == "clic":
            self._punto_clic = (float(args.get("x") or 0), float(args.get("y") or 0))
        elif nome == "tasti" and re.search(r"ctrl\s*\+\s*[ax]|backspace|canc|delete", str(args.get("combinazione")), re.I):
            self._scritto = None                    # il campo è stato svuotato
        elif nome == "scrivi":
            testo, punto = str(args.get("testo") or "").strip(), self._punto_clic
            prima, self._scritto = self._scritto, (testo, punto)
            if testo and prima and prima[0] == testo and trova.vicino_a_riferimento(punto[0], punto[1],
                                                                                   [(*prima[1], "")]):
                self._scritto = None
                return (f"NON scritto: «{testo[:60]}» l'hai già scritto in questo campo e verrebbe doppio. Guarda il "
                        "fotogramma: se il testo c'è vai avanti; se il campo è vuoto riscrivi; se vuoi cambiarlo premi "
                        "prima ctrl+a.")
        return ""

    def _titolo(self) -> str:
        """Titolo della finestra davanti, "" se non si sa."""
        try:
            fn = getattr(self._modulo_schermo(), "_titolo_davanti", None)
            return str(fn() or "") if fn is not None else ""
        except Exception:
            return ""

    def _trova_bersaglio(self, descrizione: str):
        """(x, y, come) nella scala 0-1000 del fotogramma. Prima UI Automation, che è esatta e immediata, ma solo se
        il bersaglio è uno e il nome corrisponde del tutto; altrimenti Gemini guarda lo schermo e il suo punto si
        aggancia al controllo vero che sta lì. None se non c'è."""
        geo = self._stream.geometria if self._stream is not None else None
        try:
            candidati = self._candidati_uia() if self._candidati_uia is not None else trova.da_uia()
        except solo_app.FuoriApp:
            raise
        except Exception:
            candidati = []
        scelta = trova.valuta(descrizione, candidati, self._titolo())

        def dal_nome(nota=""):
            c = scelta.candidato
            punto = trova.in_scala_modello(c, geo) if c is not None else None
            if not punto:
                return None
            return punto[0], punto[1], f"«{c.nome or c.valore}» ({c.tipo.replace('Control', '').lower()}){nota}"

        if scelta.sicuro:
            preciso = dal_nome()
            if preciso:
                return preciso
        if self._stream is None or (self._trova_gemini is None and not gemini.pronto(self.imp)):
            return dal_nome(f", {scelta.perche}" if scelta.perche else "")
        self._notifica_guarda(descrizione)
        try:
            jpeg = self._stream.fotogramma(LATO_TROVA, 75) if isinstance(self._stream, StreamSchermo) \
                else self._stream.fotogramma()
            punto = (self._trova_gemini or trova.da_gemini)(descrizione, jpeg, self.imp) if jpeg else None
        except Exception:
            ripiego = dal_nome(", scelto dal nome")     # rete lenta o quota finita: meglio il nome che niente
            if ripiego is None:
                raise
            return ripiego
        if not punto:
            return None
        self._incerto = self._incerto or "bersaglio trovato guardando lo schermo"
        geo = self._stream.geometria or geo
        if geo:
            vx = geo["sinistra"] + punto[0] * geo["larghezza_vera"] / 1000
            vy = geo["alto"] + punto[1] * geo["altezza_vera"] / 1000
            ax, ay, c = trova.aggancia(vx, vy, candidati)
            agganciato = trova.in_scala_modello(trova.Candidato("", "", round(ax), round(ay)), geo)
            if c is not None and agganciato:
                nome = c.nome or c.valore
                return agganciato[0], agganciato[1], (f"«{nome[:60]}» " if nome else "") + \
                    f"({c.tipo.replace('Control', '').lower()}, visto sullo schermo)"
        return punto[0], punto[1], "dallo schermo"

    def _notifica_guarda(self, descrizione):
        try:
            fn = getattr(self._modulo_schermo(), "_notifica_overlay", None)
            if fn is not None:
                fn({"tipo": "stato", "testo": f"Cerco {descrizione[:28]}", "attivita": "guarda"})
        except Exception:
            pass

    def _trova(self, args: dict):
        descrizione = str(args.get("descrizione") or "").strip()
        azione = str(args.get("azione") or "").strip().lower().replace(" ", "_")
        # il modello a volte coniuga il verbo («cliccato», «click», «doppio clic»): conta l'intenzione
        azione = {"click": "clic", "clicca": "clic", "cliccato": "clic", "cliccare": "clic", "premi": "clic",
                  "doppio_click": "doppio_clic", "doppioclic": "doppio_clic", "scritto": "scrivi",
                  "scrivere": "scrivi", "digita": "scrivi"}.get(azione, azione)
        if not descrizione:
            return {"errore": "manca la descrizione di cosa trovare"}, False
        trovato = self._trova_bersaglio(descrizione)
        if trovato is None:
            self._trova_fallito = True
            return {"risultato": f"Non trovo «{descrizione}». Guarda lo schermo: se lo vedi usa le coordinate."}, False
        x, y, come = trovato
        self._riferimenti.append((x, y, descrizione))
        detto = f"Trovato {come} in x={x}, y={y}."
        if not azione:
            return {"risultato": detto}, False
        if azione in ("clic", "doppio_clic", "clic_destro"):
            risp, fatta = self._esegui_schermo("clic", {"x": x, "y": y, "doppio": azione == "doppio_clic",
                                                        "pulsante": "destro" if azione == "clic_destro" else "sinistro"})
        elif azione == "scrivi":
            risp, fatta = self._esegui_schermo("clic", {"x": x, "y": y})
            if "errore" not in risp:
                risp, fatta = self._esegui_schermo("scrivi", {"testo": str(args.get("testo") or "")})
        else:
            return {"errore": f"azione sconosciuta: {azione} (clic, doppio_clic, clic_destro o scrivi)"}, False
        if "errore" in risp:
            return risp, fatta
        return {"risultato": detto + " " + risp["risultato"]}, fatta

    def _coordinate_rifiutate(self, nome: str, args: dict):
        """Messaggio d'errore se un clic o un trascina usa coordinate lontane da ogni riferimento di trova."""
        if not self._solo_trova() or self._trova_fallito:
            return None
        lontani = [p for p in trova.punti_grezzi(nome, args, trascina=False)
                   if not trova.vicino_a_riferimento(p[0], p[1], self._riferimenti)]
        if not lontani:
            return None
        return (f"coordinate a occhio {tuple(lontani[0])} non accettate: usa trova(descrizione, azione) per "
                "cliccare o scrivere, oppure coordinate vicine a un punto che trova ti ha restituito")

    def _esegui_tool_call(self, call_id: str, nome: str, args: dict, avviso_piano: str = ""):
        """Esegue lo strumento e risponde. False = sessione chiusa (presa di controllo o troppi errori)."""
        args = dict(args or {})
        azione_fatta = False
        t_chiamata = time.monotonic()
        fotogramma_ts = getattr(self._stream, "_ultimo_invio", 0.0) if self._stream is not None else 0.0
        inferenza = round((t_chiamata - self._inviato_al_modello) * 1000) if self._inviato_al_modello else None
        self._ms_guardia = 0
        if nome in ("trova", "clic", "trascina", "passi"):
            self.orologi.segna("puntatore")
        rifiuto = self._coordinate_rifiutate(nome, args) if nome != "trova" else None
        prima, titolo_prima = self._prima_dell_azione(nome, args)
        try:
            if rifiuto:
                risp = {"errore": rifiuto}
            elif nome == "trova":
                risp, azione_fatta = self._trova(args)
            else:
                risp, azione_fatta = self._esegui_schermo(nome, args)
            if "errore" in risp:
                self._errori_consecutivi += 1
            else:
                self._errori_consecutivi = 0
        except Exception as e:
            if "PRESA_CONTROLLO_UTENTE" in str(e):
                self.registro.append(riga_registro(nome, args, {"errore": "mouse spostato dall'utente"},
                                                   time.monotonic() - self._t0 if self._t0 else 0.0))
                self._chiudi_con_esito("Ho lasciato il controllo perché hai spostato il mouse.", None, presa=True)
                return False
            self._errori_consecutivi += 1
            risp = {"errore": str(e)}

        self.registro.append(riga_registro(nome, args, risp, time.monotonic() - self._t0 if self._t0 else 0.0))
        if self._errori_consecutivi >= 3:
            self._chiudi_con_esito("[PASSA_ESECUTORE] Il pilota Live ha incontrato 3 errori consecutivi.", None,
                                   escalation=True)
            return False

        t_eseguito = time.monotonic()
        if azione_fatta:
            self.orologi.segna("azione")
        if azione_fatta and self._stream is not None:
            try:
                dopo = self._stream.invia_dopo_azione(prima) if prima is not None else self._stream.invia_dopo_azione()
                self._racconta_effetto(nome, args, risp, prima, dopo, titolo_prima)
            except Exception:
                pass
        t_assestato = time.monotonic()
        self.orologi.azione(
            nome, osservazione=round((t_chiamata - fotogramma_ts) * 1000) if fotogramma_ts else None,
            inferenza=inferenza, guardia=self._ms_guardia,
            azione=round((t_eseguito - t_chiamata) * 1000) - self._ms_guardia,
            assestamento=round((t_assestato - t_eseguito) * 1000), totale=round((t_assestato - t_chiamata) * 1000))
        if avviso_piano and isinstance(risp, dict) and "risultato" in risp:
            risp["risultato"] = f"{risp['risultato']}\n{avviso_piano}"
        ws = self._ws
        if ws is not None and not self._ferma_ev.is_set():
            try:
                ws.invia_json({"toolResponse": {"functionResponses": [{"id": call_id, "name": nome, "response": risp}]}})
                self._risposta_ts = time.monotonic()
                self._inviato_al_modello = self._risposta_ts
            except OSError:
                pass
        return True

    def _prima_dell_azione(self, nome, args):
        """(schermo, titolo) subito prima di un'azione, per dire dopo che cosa ha cambiato (effetto.py)."""
        if nome in _SOLO_LETTURA or (nome == "trova" and not args.get("azione")):
            return None, ""
        try:
            scatta = getattr(self._stream, "scatta", None)
            return (scatta() if scatta is not None else None), self._titolo()
        except Exception:
            return None, ""

    def _racconta_effetto(self, nome, args, risp, prima, dopo, titolo_prima):
        """Aggiunge alla risposta dello strumento quello che è cambiato davvero sullo schermo."""
        if prima is None or dopo is None or "risultato" not in risp:
            return
        punto = None
        geo = getattr(self._stream, "geometria", None)
        rif = self._riferimenti[-1] if nome == "trova" and self._riferimenti else (args.get("x"), args.get("y"))
        if geo and rif[0] is not None and rif[1] is not None:
            punto = (float(rif[0]) * geo["larghezza_vera"] / 1000, float(rif[1]) * geo["altezza_vera"] / 1000)
        titolo_dopo = self._titolo()
        puntatore = nome in _PUNTATORE
        quanto = effetto.giudica(*effetto.misura(prima, dopo, punto), titolo_prima, titolo_dopo)
        frase = effetto.racconta(quanto, titolo_prima, titolo_dopo, puntatore)
        if frase:
            risp["risultato"] = f"{risp['risultato']} {frase}"
        if puntatore:
            self._incerto = "l'ultimo clic non ha cambiato niente" if quanto == effetto.NIENTE else (
                self._incerto if self._incerto.startswith("bersaglio") else "")

    def _anticipa_controllo(self):
        """Fa partire la verifica finale appena Maverick comincia a dire com'è andata: mentre parla (2-3 s) Gemini
        guarda lo schermo, e alla fine l'esito di solito è già lì. Prima partiva dopo l'ultima parola e «fatto»
        arrivava 5-13 s dopo il clic giusto (cronometrato con Gemini vero il 2026-12-25)."""
        if (self._controllo is not None or self._ricontrollato or not self._incerto or self._stream is None
                or str(self.imp.get("verifica_esito") or "auto") == "mai"):
            return
        controlla = self._controlla_esito or (
            effetto.controlla if self._trova_gemini is None and gemini.pronto(self.imp) else None)
        if controlla is None:
            return
        c = self._controllo = {"fatto": threading.Event(), "esito": None, "nato": time.monotonic()}
        richiesta, stream, imp = self._richiesta, self._stream, self.imp

        def guarda():
            try:
                c["esito"] = controlla(richiesta, stream.fotogramma(), imp)
            except Exception:
                pass
            c["fatto"].set()
        threading.Thread(target=guarda, daemon=True, name="pilota-verifica").start()

    def _aspetta_controllo(self, c, limite) -> bool:
        fine = time.monotonic() + limite
        while not c["fatto"].wait(0.05):
            if self._ferma_ev.is_set():
                return False
            if time.monotonic() > fine:
                self.registro.append(f"verifica finale ({self._incerto}): troppo lenta, saltata")
                return False
        return True

    def _da_ricontrollare(self, testo_finale: str) -> bool:
        """Prima di dire «fatto» quando c'è un dubbio (bersaglio trovato a vista, ultimo clic senza effetto): una
        domanda sola a Gemini sullo schermo di adesso. Se il risultato non c'è, il pilota ha un'altra occasione.
        True = il lavoro continua."""
        if (self._ricontrollato or not self._incerto or self._stream is None or self._ferma_ev.is_set()
                or testo_finale.startswith("[PASSA_ESECUTORE]") or "?" in testo_finale):
            return False
        self._anticipa_controllo()
        c = self._controllo
        if c is None:
            return False
        limite = CONTROLLO_MAX if self._incerto.startswith("bersaglio") else CONTROLLO_MAX_DUBBIO
        pronto = self._aspetta_controllo(c, limite)
        if pronto and c["esito"] and c["esito"][0] == "no" and time.monotonic() - c["nato"] > 1.0:
            # guardava lo schermo di quando ha cominciato a parlare: magari la pagina si stava ancora aprendo
            self._controllo = None
            self._anticipa_controllo()
            c = self._controllo or c
            pronto = self._aspetta_controllo(c, CONTROLLO_MAX_DUBBIO)
        self._ricontrollato = True
        if not pronto or not c["esito"]:
            return False
        esito_visto, vede = c["esito"]
        self.registro.append(f"verifica finale ({self._incerto}): {esito_visto} {vede}".strip()[:200])
        ws = self._ws
        if esito_visto != "no" or ws is None:
            return False
        try:
            ws.invia_json({"clientContent": {"turns": [{"role": "user", "parts": [{"text": (
                "[Controllo automatico, non è l'utente: il risultato chiesto non si vede sullo schermo"
                + (f" (davanti c'è: {vede})" if vede else "") + ". Guarda l'ultimo fotogramma e rimedia. Non ripetere "
                "invii, acquisti o eliminazioni già fatti. Se non ci riesci dillo chiaramente, senza dire che è "
                "fatto.]")}]}], "turnComplete": True}})
        except OSError:
            return False
        self._testo_turno, self.audio_detto = [], False
        self._inviato_al_modello = time.monotonic()
        return True

    def attesa_dopo_azione(self) -> float:
        """Quanto aspettare la continuazione dopo un turno chiuso in silenzio subito dopo un'azione."""
        return min(ATTESA_DOPO_AZIONE, max(ATTESA_DOPO_AZIONE_MIN, 2.0 * self._reazione_max))

    def _notifica_lenta(self, attiva: bool):
        if getattr(self, "_lenta_notificata", False) == bool(attiva):
            return
        self._lenta_notificata = bool(attiva)
        try:
            mod = self._modulo_schermo()
            fn = getattr(mod, "_notifica_overlay", None)
            if fn is not None:
                fn({"tipo": "lenta", "attivo": bool(attiva)})
        except Exception:
            pass

    def _segna_reazione(self, ora):
        """Primo segno di vita del modello dopo la risposta di uno strumento: ne misura il tempo di reazione."""
        self._notifica_lenta(False)
        if self._risposta_ts:
            dt = ora - self._risposta_ts
            self._reazione_max = max(self._reazione_max, dt)
            self._risposta_ts = 0.0
            try:
                fn = getattr(self._modulo_schermo(), "_notifica_overlay", None)
                if fn is not None and dt > 0:
                    fn({"tipo": "stato", "latenza_s": round(dt, 1)})
            except Exception:
                pass

    def _azzera_presa(self):
        """Inizio e fine compito: dimentica posizioni e movimenti del mouse del compito prima."""
        try:
            azzera = getattr(self._modulo_schermo(), "azzera_presa_mouse", None)
            if azzera is not None:
                azzera()
        except Exception:
            pass

    def _chiudi_con_esito(self, risultato: str, errore, escalation=False, presa=False):
        from .pilota import formatta_metriche
        self._notifica_lenta(False)
        self._azzera_presa()
        durata = time.monotonic() - self._t0 if self._t0 else 0.0
        esito_lbl = "errore" if errore else ("presa_controllo" if presa else ("escalation" if escalation else "ok"))
        self.ultime_metriche = formatta_metriche(
            "live",
            str(self.imp.get("velocita_pilota") or "normale"),
            durata,
            self._turni,
            self._azioni,
            esito_lbl,
            escalation=escalation,
            presa_controllo=presa,
        ) + f" connessione={'riusata' if self.riusata else 'nuova'}"
        self.ultimi_orologi = self.orologi.fine(esito_lbl)
        self._ferma_flusso()
        if errore or escalation or presa:
            self._chiudi_ws()   # ripartire puliti la prossima volta
        else:
            self._ultimo_uso = time.monotonic()   # resta aperta per il prossimo comando
        self.occupato = False
        self._su_fine(risultato, errore)

    def _sessione(self, testo_iniziale: str):
        try:
            self._prepara_connessione()
            if self._ferma_ev.is_set():
                return
            self._azzera_presa()
            self._setup_ev.set()
            self._stream = StreamSchermo(
                self._invia_frame,
                velocita_fn=lambda: self.imp.get("velocita_pilota") or "normale",
                cattura_fn=self._cattura_fn,
            )
            # Lo schermo va allegato alla richiesta: un fotogramma mandato nel flusso video subito prima il modello
            # non l'ha ancora "visto" (provato dal vivo il 2026-12-15: primo clic sempre in (500,500), il centro)
            parti = [{"text": testo_iniziale}]
            try:
                jpeg = self._stream.fotogramma()
                if jpeg:
                    parti.append({"inlineData": {"mimeType": "image/jpeg",
                                                 "data": base64.b64encode(jpeg).decode("ascii")}})
            except Exception:
                pass
            self._stream.avvia()
            self._ws.invia_json({"clientContent": {"turns": [{"role": "user", "parts": parti}], "turnComplete": True}})
            self._inviato_al_modello = time.monotonic()
            self._ciclo(autonomo=_e_compito_autonomo(testo_iniziale))
        except Exception as e:
            if not self._ferma_ev.is_set() and self.occupato:
                self._chiudi_con_esito("", f"PilotaLive: {e}")

    def _ciclo(self, autonomo: bool = False):
        ultimo_msg = time.monotonic()
        max_azioni = MAX_AZIONI_AUTONOMO if autonomo else MAX_AZIONI
        max_rip = MAX_RIPETIZIONI_AUTONOMO if autonomo else MAX_RIPETIZIONI
        guardia_piano = GuardiaPiano(max_ripetizioni=max_rip, ripetibili=_RIPETIBILI)
        dopo_azione = False      # risposta di uno strumento mandata, il modello non ha ancora detto niente dopo
        turno_chiuso_ts = 0.0    # turnComplete arrivato mentre dopo_azione: si aspetta la continuazione
        while not self._ferma_ev.is_set() and self.occupato:
            ws = self._ws
            if ws is None:
                break
            msg = ws.ricevi_json(timeout=0.5)
            ora = time.monotonic()
            if msg is IN_ATTESA:
                if self._risposta_ts and (ora - self._risposta_ts) > 3.5:
                    self._notifica_lenta(True)
                if turno_chiuso_ts and ora - turno_chiuso_ts > self.attesa_dopo_azione():
                    testo_fin = "".join(self._testo_turno).strip() or "Fatto."
                    if self._da_ricontrollare(testo_fin):
                        turno_chiuso_ts, dopo_azione, ultimo_msg = 0.0, False, time.monotonic()
                        continue
                    self._chiudi_con_esito(testo_fin, None)
                    return
                if ora - ultimo_msg > SILENZIO_MAX:
                    self._chiudi_con_esito("", f"Gemini Live non risponde da {SILENZIO_MAX:.0f} secondi")
                    return
                continue
            if msg is None:
                if self.occupato and not self._ferma_ev.is_set():
                    self._chiudi_con_esito("", "la connessione con Gemini Live si è chiusa")
                return
            ultimo_msg = ora
            if "goAway" in msg:
                self._ws_scaduta = True   # il server chiuderà presto: non la si riusa
                continue
            if "toolCall" in msg:
                self._segna_reazione(ora)
                self.orologi.segna("feedback")
                turno_chiuso_ts = 0.0
                self._testo_turno = []    # l'esito finale è quello che dice dopo l'ultima azione
                self.audio_detto = False  # conta solo l'audio detto dopo l'ultima azione
                self._controllo = None    # si muove ancora: una verifica già partita guardava uno schermo vecchio
                for fc in (msg["toolCall"] or {}).get("functionCalls") or []:
                    nome = fc.get("name", "")
                    args = fc.get("args") or {}
                    self._azioni += 1
                    if self._azioni > max_azioni:
                        self._chiudi_con_esito(f"[PASSA_ESECUTORE] Il pilota Live ha superato {max_azioni} azioni.",
                                               None, escalation=True)
                        return
                    desc = descrivi_azione(f"mcp__schermo__{nome}", args)
                    esito_gp, n_rip = guardia_piano.registra(nome, args)
                    if esito_gp == "ferma":
                        self._chiudi_con_esito(f"[PASSA_ESECUTORE] Ripeto la stessa azione ({desc or nome}) e lo "
                                               "schermo non cambia.", None, escalation=True)
                        return
                    avviso_piano = nota_ripetizione(desc or nome, n_rip) if esito_gp == "avviso" else ""
                    if desc:
                        self._su_azione(desc)
                    if not self._esegui_tool_call(fc.get("id", nome), nome, args, avviso_piano=avviso_piano):
                        return
                    if self._ferma_ev.is_set():
                        return
                dopo_azione = True
                continue
            if "serverContent" in msg:
                sc = msg["serverContent"] or {}
                if sc.get("interrupted"):
                    self._su_interruzione()
                trascritto = (sc.get("outputTranscription") or {}).get("text")
                if trascritto or sc.get("modelTurn"):
                    self._segna_reazione(ora)
                    self.orologi.segna("feedback")
                    self.orologi.segna("risposta")
                    if self._azioni:
                        self._anticipa_controllo()
                if trascritto:   # quello che il modello dice a voce, come testo: diventa l'esito
                    dopo_azione = False
                    turno_chiuso_ts = 0.0
                    self._testo_turno.append(trascritto)
                    self._su_testo(trascritto)
                for part in (sc.get("modelTurn") or {}).get("parts") or []:
                    if part.get("text") and not part.get("thought"):
                        dopo_azione = False
                        turno_chiuso_ts = 0.0
                        self._testo_turno.append(part["text"])
                        self._su_testo(part["text"])
                    inl = part.get("inlineData") or {}
                    if str(inl.get("mimeType", "")).startswith("audio/") and inl.get("data"):
                        dopo_azione = False
                        try:
                            if self._su_audio(base64.b64decode(inl["data"])) is True:
                                self.audio_detto = True
                        except Exception:
                            pass
                if sc.get("turnComplete"):
                    self._turni += 1
                    if dopo_azione:
                        # turno chiuso senza una parola sull'esito dell'ultima azione: di solito il modello sta
                        # per continuare. Se entro ATTESA_DOPO_AZIONE non arriva niente, il compito è finito
                        turno_chiuso_ts = ora
                        continue
                    testo_fin = "".join(self._testo_turno).strip() or "Fatto."
                    if self._da_ricontrollare(testo_fin):
                        ultimo_msg = time.monotonic()
                        continue
                    self._chiudi_con_esito(testo_fin, None, escalation=testo_fin.startswith("[PASSA_ESECUTORE]"))
                    return
