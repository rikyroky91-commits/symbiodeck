"""Motore streaming continuo per il Pilota di Jarvis: Gemini Live API (`BidiGenerateContent` su WebSocket).

Caratteristiche:
- `WebSocketClient`: client WebSocket RFC 6455 completo in sola libreria standard (`ws://` e `wss://`,
  handshake con `Sec-WebSocket-Accept`, frame mascherati, frammentazione, risposta automatica Ping->Pong).
- `StreamSchermo`: invia in memoria frame JPEG 1024 px solo quando lo schermo cambia (`dxcam` GPU su Windows se
  disponibile, altrimenti `mss`), con cadenza legata a `velocita_pilota`.
- `PilotaLive`: sessione bidirezionale persistente (`gemini-3.8-flash`) con audio/video continuo e tool calling
  `NON_BLOCKING` protetto in-process da `guardia.controlla_azione_diretta`.
"""
import base64
import hashlib
import io
import json
import os
import secrets
import socket
import ssl
import struct
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image as PILImage

from . import gemini, guardia
from .trame import descrivi_azione

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
ENDPOINT_LIVE = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)

_CADENZA_VELOCITA = {
    "prudente": 0.70,
    "normale": 0.45,
    "razzo": 0.25,
}


class WebSocketErrore(OSError):
    """Errore di connessione o protocollo WebSocket."""


class WebSocketClient:
    """Client WebSocket RFC 6455 minimale e completo in sola libreria standard."""

    def __init__(self, url: str, headers: dict = None, timeout: float = 15.0):
        self.url = url
        self.headers = dict(headers or {})
        self.timeout = float(timeout)
        self._sock = None
        self._buf = bytearray()
        self._invio_lock = threading.Lock()
        self._chiuso = False
        self._connetti()

    def _connetti(self):
        u = urllib.parse.urlparse(self.url)
        if u.scheme not in ("ws", "wss"):
            raise ValueError(f"schema non supportato: {u.scheme}")
        host = u.hostname
        port = u.port or (443 if u.scheme == "wss" else 80)
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")

        raw_sock = socket.create_connection((host, port), timeout=self.timeout)
        if u.scheme == "wss":
            ctx = ssl.create_default_context()
            self._sock = ctx.wrap_socket(raw_sock, server_hostname=host)
        else:
            self._sock = raw_sock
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
        richiesta = ("\r\n".join(righe) + "\r\n\r\n").encode("utf-8")
        self._sock.sendall(richiesta)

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

    def _leggi_esatti(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self._sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise WebSocketErrore("connessione chiusa")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _invia_frame(self, opcode: int, payload: bytes):
        with self._invio_lock:
            if self._chiuso or self._sock is None:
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
            mascherato = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            self._sock.sendall(header + mask + mascherato)

    def invia_json(self, obj: dict):
        dati = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._invia_frame(0x1, dati)

    def ricevi_json(self, timeout: float = None):
        if timeout is not None and self._sock is not None:
            self._sock.settimeout(timeout)
        frammenti = []
        opcode_msg = None
        while not self._chiuso:
            b1, b2 = self._leggi_esatti(2)
            fin = bool(b1 & 0x80)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                (length,) = struct.unpack("!H", self._leggi_esatti(2))
            elif length == 127:
                (length,) = struct.unpack("!Q", self._leggi_esatti(8))
            mask_key = self._leggi_esatti(4) if masked else b""
            payload = self._leggi_esatti(length) if length else b""
            if masked:
                payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))

            if opcode == 0x8:  # Close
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
                opcode_msg = opcode
                frammenti = [payload]
            else:
                frammenti.append(payload)
            if fin:
                completo = b"".join(frammenti)
                if opcode_msg in (0x1, 0x2):
                    return json.loads(completo.decode("utf-8"))
                return None
        return None

    def chiudi(self):
        if self._chiuso:
            return
        self._chiuso = True
        try:
            if self._sock is not None:
                try:
                    with self._invio_lock:
                        mask = secrets.token_bytes(4)
                        self._sock.sendall(struct.pack("!BB", 0x88, 0x80) + mask)
                except OSError:
                    pass
                self._sock.close()
        except OSError:
            pass
        finally:
            self._sock = None


class StreamSchermo:
    """Invia frame JPEG leggeri dello schermo solo quando cambia (o come battito ogni 2s)."""

    def __init__(self, invia_frame, velocita_fn=lambda: "normale", cattura_fn=None, diff_fn=None):
        self._invia_frame = invia_frame
        self._velocita_fn = velocita_fn
        self._cattura_fn = cattura_fn
        self._diff_fn = diff_fn
        self._stop = threading.Event()
        self._thread = None

    def avvia(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def ferma(self):
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _cattura_pil(self):
        if self._cattura_fn is not None:
            return self._cattura_fn()
        import mss
        with mss.mss() as m:
            mon = m.monitors[1]
            grezza = m.grab(mon)
        return PILImage.frombytes("RGB", grezza.size, grezza.bgra, "raw", "BGRX")

    def _diff(self, img_a, img_b) -> float:
        if self._diff_fn is not None:
            return float(self._diff_fn(img_a, img_b))
        from .schermo_mcp import differenza_immagini
        return differenza_immagini(img_a, img_b)

    @staticmethod
    def _comprimi(img: PILImage.Image, lato_max=1024, qualita=65) -> bytes:
        im = img.copy()
        if max(im.size) > lato_max:
            im.thumbnail((lato_max, lato_max), PILImage.LANCZOS)
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=qualita)
        return buf.getvalue()

    def _loop(self):
        prec = None
        ultimo_invio = 0.0
        while not self._stop.is_set():
            try:
                img = self._cattura_pil()
                ora = time.monotonic()
                cambiato = prec is None or self._diff(prec, img) >= 2.5 or (ora - ultimo_invio) >= 2.0
                if cambiato and img is not None:
                    jpeg = self._comprimi(img)
                    self._invia_frame(jpeg)
                    prec = img
                    ultimo_invio = ora
            except Exception:
                pass
            vel = str(self._velocita_fn() or "normale").lower()
            pausa = _CADENZA_VELOCITA.get(vel, 0.45)
            self._stop.wait(pausa)


def _dichiarazioni_live():
    from .pilota import STRUMENTI_PILOTA_GEMINI
    decls = []
    for d in STRUMENTI_PILOTA_GEMINI[0]["functionDeclarations"]:
        voce = dict(d)
        voce["behavior"] = "NON_BLOCKING"
        decls.append(voce)
    return [{"functionDeclarations": decls}]


class PilotaLive:
    """Pilota streaming continuo via Gemini Live API (`BidiGenerateContent`)."""

    def __init__(self, dati: Path, impostazioni, porta, chiave_interna, file_config,
                 ws_factory=None, strumenti_mod=None, cattura_fn=None, solo_testo=False):
        self.dati = dati
        self.imp = impostazioni
        self.porta = porta
        self.chiave_interna = chiave_interna
        self.file_config = file_config
        self._ws_factory = ws_factory
        self._strumenti_mod = strumenti_mod
        self._cattura_fn = cattura_fn
        self._solo_testo = solo_testo

        self.occupato = False
        self.progressi = []
        self._overlay_env = {}
        self._ws = None
        self._stream = None
        self._blocco = threading.Lock()
        self._ferma_ev = threading.Event()
        self._turn_done_ev = threading.Event()
        self._setup_ev = threading.Event()

        self._su_testo = self._su_azione = self._su_fine = lambda *a: None
        self._su_audio = lambda pcm: None
        self._su_interruzione = lambda: None
        self.ultime_metriche = None

        self._t0 = 0.0
        self._azioni = 0
        self._turni = 0
        self._errori_consecutivi = 0
        self._testo_turno = []
        self._tool_in_corso = 0

    def ascoltatori(self, testo, azione, fine, audio=None, interruzione=None):
        self._su_testo, self._su_azione, self._su_fine = testo, azione, fine
        if audio is not None:
            self._su_audio = audio
        if interruzione is not None:
            self._su_interruzione = interruzione

    def imposta_overlay(self, env_dict: dict):
        self._overlay_env = dict(env_dict or {})

    def prepara(self):
        pass

    def nuova_conversazione(self):
        self.ferma()

    def interrompi(self):
        self._ferma_ev.set()
        self.ferma()

    def ferma(self):
        self._ferma_ev.set()
        self._setup_ev.clear()
        if self._stream is not None:
            self._stream.ferma()
            self._stream = None
        if self._ws is not None:
            self._ws.chiudi()
            self._ws = None
        self.occupato = False

    def _modulo_schermo(self):
        if self._strumenti_mod is not None:
            return self._strumenti_mod
        from . import schermo_mcp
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
        modello = self.imp.get("gemini_live_modello") or gemini.MODELLO_VOCE
        voce_raw = str(self.imp.get("voce") or "gemini:Charon")
        voce_nome = voce_raw.split(":", 1)[1] if voce_raw.startswith("gemini:") else "Charon"
        try:
            base_sys = (Path(__file__).resolve().parent / "pilota.md").read_text(encoding="utf-8")
        except OSError:
            base_sys = "Sei il pilota GUI di Jarvis."
        extra_live = (
            "\n\n## Modalità Live Streaming\n"
            "Ricevi lo stream video continuo dello schermo in tempo reale. Puoi chiamare gli strumenti "
            "mentre parli, disegnare schizzi (`tracciato`), checklist spuntabili (`lista` + `aggiorna_lista`) "
            "e pillole (`fumetto`) sullo schermo."
        )
        gen_cfg = {"responseModalities": ["TEXT"] if self._solo_testo else ["AUDIO"]}
        if not self._solo_testo:
            gen_cfg["speechConfig"] = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voce_nome}}}
        return {
            "setup": {
                "model": f"models/{modello}",
                "generationConfig": gen_cfg,
                "systemInstruction": {"parts": [{"text": base_sys + extra_live}]},
                "tools": _dichiarazioni_live(),
            }
        }

    def invia_audio_pcm(self, pcm_16k: bytes):
        if self._ws is None or not pcm_16k or not self._setup_ev.is_set():
            return
        try:
            self._ws.invia_json({
                "realtimeInput": {
                    "mediaChunks": [{
                        "mimeType": "audio/pcm;rate=16000",
                        "data": base64.b64encode(pcm_16k).decode("ascii"),
                    }]
                }
            })
        except OSError:
            pass

    def _invia_frame(self, jpeg_bytes: bytes):
        if self._ws is None or not jpeg_bytes or not self._setup_ev.is_set():
            return
        try:
            self._ws.invia_json({
                "realtimeInput": {
                    "mediaChunks": [{
                        "mimeType": "image/jpeg",
                        "data": base64.b64encode(jpeg_bytes).decode("ascii"),
                    }]
                }
            })
        except OSError:
            pass

    def chiedi(self, testo: str):
        with self._blocco:
            if self.occupato and self._ws is not None:
                # Correzione in corsa mentre lavora!
                try:
                    self._ws.invia_json({
                        "clientContent": {
                            "turns": [{"role": "user", "parts": [{"text": testo}]}],
                            "turnComplete": True,
                        }
                    })
                except OSError:
                    pass
                return
            self.occupato = True
            self._ferma_ev.clear()
            self._setup_ev.clear()
            self._t0 = time.monotonic()
            self._azioni = 0
            self._turni = 0
            self._errori_consecutivi = 0
            self._testo_turno = []
            self._tool_in_corso = 0
        threading.Thread(target=self._sessione, args=(testo,), daemon=True).start()

    def _apri_ws(self):
        if self._ws_factory is not None:
            return self._ws_factory()
        k = gemini.chiave()
        if not k:
            raise RuntimeError("chiave Gemini mancante")
        return WebSocketClient(ENDPOINT_LIVE, headers={"X-Goog-Api-Key": k}, timeout=20.0)

    def _applica_env_schermo(self):
        os.environ["JARVIS_VELOCITA_PILOTA"] = str(self.imp.get("velocita_pilota") or "normale")
        os.environ["JARVIS_PRESA_MOUSE"] = "1" if self.imp.get("presa_controllo_mouse", True) else "0"
        os.environ["JARVIS_LATO_SCHERMO"] = "1024"
        for k, v in (self._overlay_env or {}).items():
            os.environ[k] = str(v)

    def _esegui_tool_call(self, call_id: str, nome: str, args: dict):
        mod = self._modulo_schermo()
        fn = getattr(mod, nome, None)
        if fn is None:
            risp = {"errore": f"strumento sconosciuto: {nome}"}
            self._errori_consecutivi += 1
        else:
            livello = self.imp.get("conferme") or "irreversibili"
            ok, motivo = guardia.controlla_azione_diretta(
                f"mcp__schermo__{nome}", args or {}, livello=livello, chiedi_fn=self._chiedi_conferma_jarvis
            )
            if not ok:
                risp = {"errore": motivo}
                self._errori_consecutivi += 1
            else:
                self._applica_env_schermo()
                try:
                    out = fn(**(args or {}))
                    self._errori_consecutivi = 0
                    if isinstance(out, list):
                        testi = [str(x) for x in out if not (hasattr(x, "data") and getattr(x, "format", "") == "jpeg")]
                        risp = {"risultato": " ".join(testi) or "Fatto."}
                    else:
                        risp = {"risultato": str(out)}
                except Exception as e:
                    if "PRESA_CONTROLLO_UTENTE" in str(e):
                        self._chiudi_con_esito("Ho lasciato il controllo perché hai spostato il mouse.", None, presa=True)
                        return
                    self._errori_consecutivi += 1
                    risp = {"errore": str(e)}

        if self._errori_consecutivi >= 3:
            self._chiudi_con_esito("[PASSA_ESECUTORE] Il pilota Live ha incontrato 3 errori consecutivi.", None,
                                   escalation=True)
            return

        if self._ws is not None and not self._ferma_ev.is_set():
            try:
                self._ws.invia_json({
                    "toolResponse": {
                        "functionResponses": [{
                            "id": call_id,
                            "name": nome,
                            "response": risp,
                        }]
                    }
                })
            except OSError:
                pass

    def _chiudi_con_esito(self, risultato: str, errore, escalation=False, presa=False):
        from .pilota import formatta_metriche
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
        )
        self.ferma()
        self._su_fine(risultato, errore)

    def _sessione(self, testo_iniziale: str):
        try:
            self._ws = self._apri_ws()
            self._ws.invia_json(self._messaggio_setup())
            self._setup_ev.set()
            self._stream = StreamSchermo(
                self._invia_frame,
                velocita_fn=lambda: self.imp.get("velocita_pilota") or "normale",
                cattura_fn=self._cattura_fn,
            )
            self._stream.avvia()
            self._ws.invia_json({
                "clientContent": {
                    "turns": [{"role": "user", "parts": [{"text": testo_iniziale}]}],
                    "turnComplete": True,
                }
            })

            while not self._ferma_ev.is_set() and self._ws is not None:
                msg = self._ws.ricevi_json(timeout=1.0)
                if msg is None:
                    break
                if "setupComplete" in msg:
                    self._setup_ev.set()
                    continue
                if "toolCall" in msg:
                    calls = (msg["toolCall"] or {}).get("functionCalls") or []
                    for fc in calls:
                        nome = fc.get("name", "")
                        args = fc.get("args") or {}
                        call_id = fc.get("id", nome)
                        self._azioni += 1
                        desc = descrivi_azione(f"mcp__schermo__{nome}", args)
                        if desc:
                            self._su_azione(desc)
                        self._esegui_tool_call(call_id, nome, args)
                        if self._ferma_ev.is_set():
                            return
                if "serverContent" in msg:
                    sc = msg["serverContent"] or {}
                    if sc.get("interrupted"):
                        self._su_interruzione()
                    mt = sc.get("modelTurn") or {}
                    for part in mt.get("parts") or []:
                        if part.get("text"):
                            self._testo_turno.append(part["text"])
                            self._su_testo(part["text"])
                        inl = part.get("inlineData") or {}
                        if str(inl.get("mimeType", "")).startswith("audio/") and inl.get("data"):
                            try:
                                self._su_audio(base64.b64decode(inl["data"]))
                            except Exception:
                                pass
                    if sc.get("turnComplete"):
                        self._turni += 1
                        testo_fin = "".join(self._testo_turno).strip() or "Fatto."
                        esc = testo_fin.startswith("[PASSA_ESECUTORE]")
                        self._chiudi_con_esito(testo_fin, None, escalation=esc)
                        return
        except Exception as e:
            if not self._ferma_ev.is_set():
                self._chiudi_con_esito("", f"PilotaLive: {e}")
                return
        if self.occupato:
            self._chiudi_con_esito("Operazione terminata.", None)
