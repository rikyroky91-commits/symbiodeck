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
import logging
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
# comandi della musica degli Echo (Casa.musica) -> nomi di AmazonMediaControls
MEDIA = {"pausa": "Pause", "metti in pausa": "Pause", "riprendi": "Play", "play": "Play", "continua": "Play",
         "avanti": "Next", "prossima": "Next", "successiva": "Next", "indietro": "Previous", "precedente": "Previous",
         "stop": "Stop", "ferma": "Stop"}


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


VERIFICA_S = 2.0        # dopo un comando diretto, quanto si aspetta prima di rileggere lo stato
# apparecchi che si comandano per nome; lavatrici, aspirapolvere e simili restano all'app Alexa
TIPI_DIRETTI = {"LIGHT", "SWITCH", "SMARTPLUG", "FAN", "TV"}
_LUCE = re.compile(r"\b(?:luc[ei]|lampad\w*|lamp|led|faretti|abat-?jour|lumin\w*)\b")
_TUTTE = re.compile(r"\b(?:tutt[ei]|ovunque|in tutta (?:la )?casa|dappertutto)\b")
_ALTRE_STANZE = {"soggiorno": "salone", "sala": "salone", "salotto": "salone", "entrata": "ingresso"}


def _semplice(testo):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(testo or "").lower().replace("’", "'"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w%' ]+", " ", t).split())


def _stanza(nome):
    """Il nome di una stanza come lo cerca piano_diretto (soggiorno = salone)."""
    n = _semplice(nome)
    return _ALTRE_STANZE.get(n, n)


def _e_luce(a):
    return a["tipo"] in ("LIGHT", "SWITCH") or (a["tipo"] == "SMARTPLUG" and _LUCE.search(_semplice(a["nome"])))


def piano_diretto(comando, apparecchi):
    """(operazione, [apparecchi], valore) per un comando da fare direttamente, o None (allora va ad Alexa come
    testo). operazione: accendi | spegni | luminosita. Esempi: "spegni tutte le luci" -> tutte le luci e gli
    interruttori raggiungibili; "spegni le luci del salone e della cucina" -> Salone e Cucina; "luci led al 30%"."""
    t = _semplice(comando)
    verbo = re.match(r"^(accendi|accendere|riaccendi|spegni|spengi|spegnere|spegnimi|imposta|metti|regola|porta)\b", t)
    op = None if not verbo else "accendi" if verbo[1].startswith(("acc", "riacc")) else \
        "spegni" if verbo[1].startswith("spe") else None
    percento = re.search(r"\b(?:al|a) (\d{1,3})\s*(?:%|per ?cento)", t)
    if percento and (op is None or op == "accendi"):
        op, valore = "luminosita", int(percento[1])
    else:
        valore = None
    if op is None:
        return None
    resto = t[verbo.end():].strip() if verbo else t
    for parola, stanza in _ALTRE_STANZE.items():
        resto = re.sub(rf"\b{parola}\b", stanza, resto)
    candidati = [a for a in apparecchi if a.get("tipo") in TIPI_DIRETTI and a.get("nome")
                 and (op != "luminosita" or "setBrightness" in a.get("operazioni", ()))]
    # per nome: "salone", "luci led", "luce di natale" (= 1 e 2); i nomi uguali (cinque "TV") restano ad Alexa
    esatti, simili = [], []
    for a in candidati:
        nome = _semplice(a["nome"])
        radice = re.sub(r"\s+\d+$", "", nome)
        if re.search(rf"\b{re.escape(nome)}\b", resto):
            esatti.append(a)
        elif radice != nome and re.search(rf"\b{re.escape(radice)}\b", resto):
            simili.append(a)
    # le stanze scelte dall'utente (impostazioni sul PC): "luci della camera" = le luci messe in Camera, a meno che la
    # frase non ne nomini una precisa ("la luce della scrivania in camera")
    in_stanza = [a for a in candidati if a.get("stanza") and _e_luce(a) and a.get("raggiungibile") is not False
                 and re.search(rf"\b{re.escape(_stanza(a['stanza']))}\b", resto)]
    if in_stanza:
        nomi_stanze = {_stanza(a["stanza"]) for a in in_stanza}
        precisi = [a for a in esatti + simili if _semplice(a["nome"]) not in nomi_stanze]
        if not precisi and (_LUCE.search(resto) or resto in nomi_stanze):
            return op, in_stanza, valore
    # "luce di natale 2" è solo quella; "luce di natale" sono la 1 e la 2
    gia = {re.sub(r"\s+\d+$", "", _semplice(a["nome"])) for a in esatti}
    per_nome = esatti + [a for a in simili if re.sub(r"\s+\d+$", "", _semplice(a["nome"])) not in gia]
    if per_nome:
        conta = {}
        for a in candidati:
            conta[_semplice(a["nome"])] = conta.get(_semplice(a["nome"]), 0) + 1
        if any(conta[_semplice(a["nome"])] > 1 and not re.search(r"\d$", _semplice(a["nome"])) for a in per_nome):
            return None
        return op, per_nome, valore
    # "spegni tutte le luci", "spegni le luci": tutte le luci raggiungibili (anche gli interruttori a muro)
    if _LUCE.search(resto) and (_TUTTE.search(resto) or re.fullmatch(r"(?:le |la )?luc[ei]", resto)):
        luci = [a for a in candidati if _e_luce(a) and a.get("raggiungibile") is not False]
        return (op, luci, valore) if luci else None
    return None


MAX_SCENE = 12


def stanze_valide(d):
    """{id apparecchio: stanza} dalle impostazioni; vuota = nessuna stanza."""
    if not isinstance(d, dict) or len(d) > 200:
        raise ValueError("stanze non valide")
    pulite = {str(k)[:300]: " ".join(str(v or "").split())[:30] for k, v in d.items()}
    return {k: v for k, v in pulite.items() if v}


def richieste_valide(elenco, noti):
    """[{"id", "op", "valore"}] per gli apparecchi che si possono comandare da qui. noti: {id: apparecchio}."""
    if not isinstance(elenco, list) or not 1 <= len(elenco) <= 100:
        raise ValueError("nessuna luce da cambiare")
    pronte = []
    for r in elenco:
        r = r if isinstance(r, dict) else {}
        a, op = noti.get(r.get("id")), r.get("op")
        if not a or a.get("tipo") not in TIPI_DIRETTI:
            raise ValueError("questa luce non c'è più in Alexa")
        if op not in ("accendi", "spegni", "luminosita"):
            raise ValueError("comando sconosciuto")
        if op == "luminosita" and "setBrightness" not in a.get("operazioni", ()):
            raise ValueError(f"{a['nome']} non regola la luminosità")
        try:
            valore = max(1, min(100, int(r.get("valore")))) if op == "luminosita" else None
        except (TypeError, ValueError):
            raise ValueError("la luminosità va da 1 a 100") from None
        pronte.append({"id": a["id"], "op": op, "valore": valore})
    return pronte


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


class _ErroriInvio(logging.Handler):
    """La libreria manda i comandi (testo, annunci, routine) in sottofondo e un errore lo scrive solo nel registro
    ("Failed to send batch"): qui lo si raccoglie per dire davvero se Amazon ha rifiutato (dal 2026-11-30: con la
    sessione nata dal login i comandi tornavano "Unauthorized" e il pannello diceva "fatto")."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.errori = []

    def emit(self, record):
        if "Failed to send" in record.getMessage():
            e = record.exc_info[1] if record.exc_info else None
            self.errori.append(f"{type(e).__name__}: {e}" if e else record.getMessage())


class _Alexa:
    """Il poco di aioamazondevices che serve, isolato qui: la libreria cambia spesso e le prove usano un finto."""

    def __init__(self, cartella):
        self.cartella = cartella
        self._errori = _ErroriInvio()
        logging.getLogger("aioamazondevices").addHandler(self._errori)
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
        self._comunicazioni_facoltative()
        return self.api

    def _comunicazioni_facoltative(self):
        """Le preferenze di chiamate e Drop In (alexa-comms-mobile-service.amazon.com) non servono al pannello, ma
        la libreria le legge a ogni get_devices_data e, se Amazon risponde "Too Many Requests" (2026-11-30: sempre,
        su quell'indirizzo), fa fallire tutta la lettura degli Echo. Qui un errore lì diventa "nessuna preferenza"."""
        gestore = getattr(self.api, "_communication_handler", None)
        originale = getattr(gestore, "get_communication_preferences", None)
        if originale is None:
            return

        async def facoltative():
            try:
                return await originale()
            except Exception as e:   # noqa: BLE001
                logging.getLogger(__name__).warning("preferenze di chiamata non lette: %s", e)
                return {}
        gestore.get_communication_preferences = facoltative

    def _accesso(self):
        return getattr(self.api, "login", self.api)   # dalla 13: api.login.login_mode_*; prima: api.login_mode_*

    async def accedi(self, email, password, otp):
        await self._nuova(email, password, None)
        return await self._accesso().login_mode_interactive(otp)

    # ------------------------------------------------------------ accesso in due passi (dal 2026-11-30)
    # La libreria vuole il codice insieme alla password (login_mode_interactive): va solo con un'app di
    # autenticazione. Senza verifica in due passaggi, o con l'SMS, il codice Amazon lo manda DOPO la password:
    # qui il primo passo si ferma sulla pagina che chiede il codice e il secondo lo manda. Usa funzioni interne
    # della libreria (AmazonLogin._oauth_login e seguenti, versione 17.x): se cambiano, rompe solo questo.
    async def accedi_inizia(self, email, password):
        await self._nuova(email, password, None)
        login = self._accesso()
        verificatore = login._create_code_verifier()
        url, pagina = await login._oauth_login(verificatore)
        self._in_attesa = None
        return await self._dopo_pagina(login, verificatore, url, pagina)

    async def accedi_codice(self, codice):
        if not getattr(self, "_in_attesa", None):
            raise ValueError("nessun accesso in attesa del codice: ricomincia da email e password")
        tipo, login, verificatore, url, pagina = self._in_attesa
        if tipo == "mfa":
            campo = pagina.find("input", id="auth-mfa-otpcode")
            extra = {"otpCode": codice, "mfaSubmit": "Submit", "rememberDevice": "false"}
        else:
            campo = pagina.find("input", {"name": "code"}) or pagina.find("input", id="cvf-input-code")
            extra = {campo.get("name") or "code": codice}
        url, pagina = await self._manda_modulo(login, pagina, url, extra, campo)
        return await self._dopo_pagina(login, verificatore, url, pagina)

    async def _manda_modulo(self, login, pagina, url, extra, dentro=None):
        """Manda il modulo della pagina (quello che contiene `dentro`): campi nascosti, primo pulsante con nome, extra."""
        from yarl import URL
        modulo = (dentro.find_parent("form") if dentro is not None else None) or \
            pagina.find("form", {"name": "signIn"}) or pagina.find("form")
        if modulo is None:
            raise ValueError("la pagina di Amazon non ha un modulo da mandare")
        dati = {}
        for campo in modulo.find_all("input"):
            nome, tipo = campo.get("name"), (campo.get("type") or "").lower()
            if nome and tipo == "hidden":
                dati[nome] = campo.get("value", "")
        pulsante = next((p for p in modulo.find_all(["input", "button"])
                         if p.get("name") and (p.get("type") or "submit").lower() == "submit"), None)
        if pulsante is not None:
            dati[pulsante.get("name")] = pulsante.get("value", "")
        dati.update(extra)
        destinazione = URL(str(url)).join(URL(modulo.get("action") or str(url)))
        pagina, risposta = await login._http_wrapper.session_request(
            method=(modulo.get("method") or "post").upper(), url=destinazione, input_data=dati)
        return risposta.url, pagina

    @staticmethod
    def _messaggio(pagina):
        for t in pagina.find_all(["span", "p", "div", "h1", "h2", "label"]):
            testo = " ".join(t.get_text(" ").split())
            if 15 < len(testo) < 220 and re.search(r"inviat|sent|\*\*\*|SMS|cellulare|phone|e-?mail", testo, re.I):
                return testo
        return "Amazon ha mandato un codice di verifica (per SMS o per email)"

    async def _dopo_pagina(self, login, verificatore, url, pagina):
        """Dopo la password o il codice: entrato ({"fatto": login_data}), un codice da chiedere ({"serve_codice"}),
        oppure ValueError con il motivo di Amazon."""
        for _ in range(4):
            if "openid.oa2.authorization_code" in getattr(url, "query", {}):
                self._in_attesa = None
                return {"fatto": await self._concludi(login, verificatore, login._extract_code_from_url(url))}
            titolo = pagina.title.get_text(strip=True) if pagina.title else ""
            errore = next((" ".join(b.get_text().split()) for b in (
                pagina.find(id=i) for i in ("auth-error-message-box", "auth-warning-message-box",
                                            "cvf-widget-alert", "invalid-otp-code-message")) if b is not None), "")
            if pagina.find("form", id="cvf-aamation-challenge-form") or pagina.find("input", id="auth-captcha-guess") \
                    or pagina.find("input", {"name": "cvf_captcha_input"}):
                raise ValueError("Amazon chiede di riconoscere un'immagine (captcha): riprova tra qualche minuto")
            if pagina.find("input", id="auth-mfa-otpcode"):
                self._in_attesa = ("mfa", login, verificatore, url, pagina)
                if errore:
                    raise ValueError(f"Amazon: {errore}")
                return {"serve_codice": True, "messaggio": self._messaggio(pagina)}
            campo = pagina.find("input", {"name": "code"}) or pagina.find("input", id="cvf-input-code")
            if campo is not None:
                self._in_attesa = ("cvf", login, verificatore, url, pagina)
                if errore:
                    raise ValueError(f"Amazon: {errore}")
                return {"serve_codice": True, "messaggio": self._messaggio(pagina)}
            if errore:
                raise ValueError(f"Amazon: {errore}")
            # pagina "come vuoi ricevere il codice?": si sceglie l'SMS (o il telefono), se c'è
            scelte = [r for r in pagina.find_all("input", {"type": "radio"}) if r.get("name")]
            if scelte:
                scelta = next((r for r in scelte if re.search(r"sms|phone|mobile", str(r.get("value", "")), re.I)),
                              None) or next((r for r in scelte if r.has_attr("checked")), scelte[0])
                url, pagina = await self._manda_modulo(login, pagina, url, {scelta["name"]: scelta.get("value", "")},
                                                       scelta)
                continue
            raise ValueError(f"pagina di Amazon inattesa: \"{titolo or 'senza titolo'}\"")
        raise ValueError("Amazon continua a chiedere passaggi: riprova dall'app Alexa e poi qui")

    async def _concludi(self, login, verificatore, codice_autorizzazione):
        """Quello che fa login_mode_interactive dopo il codice: registra il "dispositivo" e salva la chiave."""
        dati = await login._register_device({"authorization_code": codice_autorizzazione,
                                             "code_verifier": verificatore,
                                             "domain": login._session_state_data.domain})
        login._session_state_data.login_stored_data = dati
        await login._domain_refresh_auth_cookies()
        await login._register_device_capabilities()
        await login.obtain_account_customer_id()
        login._session_state_data.login_stored_data.update(
            {"site": login._session_state_data.retail_site_url.human_repr().rstrip("/")})
        return login._session_state_data.login_stored_data

    async def ripristina(self, email, login_data):
        await self._nuova(email, "", login_data)
        await self._accesso().login_mode_stored_data()

    async def dispositivi(self):
        """[(seriale, nome, oggetto)] degli Echo accesi che capiscono la voce (i comandi passano da uno di loro)."""
        trovati = []
        tutti = await self.api.get_devices_data()
        self._tutti = tutti
        for seriale, d in tutti.items():
            voce = getattr(d, "voice_control_supported", None)
            famiglia = str(getattr(d, "device_family", "")).upper()
            if voce is False or (voce is None and famiglia not in ("ECHO", "KNIGHT", "ROOK")):
                continue
            if getattr(d, "online", True) is False:
                continue
            trovati.append((seriale, str(getattr(d, "account_name", seriale)), d))
        return trovati

    async def _invia(self, chiamata):
        """Una chiamata che passa dalla coda dei comandi della libreria: aspetta che parta davvero e, se Amazon la
        rifiuta, alza l'errore invece di far finta di niente."""
        prima = len(self._errori.errori)
        await chiamata
        coda = getattr(getattr(self.api, "_sequence_handler", None), "_tasks", None) or ()
        if coda:
            await asyncio.wait_for(asyncio.gather(*list(coda), return_exceptions=True), 30)
        nuovi = self._errori.errori[prima:]
        if nuovi:
            raise RuntimeError(f"Amazon ha rifiutato il comando ({nuovi[-1]})")

    async def testo(self, dispositivo, comando):
        await self._invia(self.api.call_alexa_text_command(dispositivo, comando))

    # ------------------------------------------------------------ il resto (dal 2026-11-29, per Jarvis)
    # Ognuna riceve l'Echo scelto da Casa (o None) e argomenti JSON, e restituisce dati JSON: così le stesse
    # funzioni girano qui o in casa_processo.py, sotto un altro Python (vedi Casa.azione e METODI).
    def _nome(self, seriale):
        d = (getattr(self, "_tutti", None) or {}).get(seriale)
        return str(getattr(d, "account_name", "") or seriale)

    async def m_liste(self, _echo):
        return [{"id": l.id, "tipo": str(getattr(l.list_type, "value", l.list_type)), "nome": l.name or ""}
                for l in self.api.todo_lists]

    async def m_elementi(self, _echo, lista):
        voci = (await self.api.get_todo_list_items(lista)).values()
        return [{"id": v.id, "nome": v.name, "fatto": str(getattr(v.status, "value", v.status)) == "COMPLETE",
                 "versione": v.version} for v in voci]

    async def m_aggiungi(self, _echo, lista, cosa):
        await self.api.add_todo_list_item(lista, cosa)

    async def m_spunta(self, _echo, lista, id, versione):
        await self.api.set_todo_list_item_checked_status(lista, id, True, versione)

    async def m_programmi(self, _echo):
        """Sveglie, timer e promemoria di tutti gli Echo (letti con i dispositivi)."""
        fuori = []
        for seriale, d in (getattr(self, "_tutti", None) or {}).items():
            for p in (getattr(d, "notifications", None) or {}).values():
                quando = getattr(p, "next_occurrence", None)
                fuori.append({"echo": self._nome(seriale), "tipo": str(p.type), "stato": str(p.status),
                              "etichetta": str(p.label or ""), "quando": quando.isoformat() if quando else ""})
        return fuori

    async def m_sensori(self, _echo):
        fuori = []
        for seriale, sensori in (self.api.sensors or {}).items():
            for s in sensori.values():
                if s.error or s.value is None:
                    continue
                fuori.append({"echo": self._nome(seriale), "nome": str(s.name), "valore": s.value,
                              "unita": str(s.scale or "")})
        return fuori

    async def m_storico(self, _echo):
        """L'ultima cosa detta a ogni Echo: dove sei stato l'ultima volta e chi ha parlato (profili vocali)."""
        fuori = []
        for seriale, r in (await self.api.sync_history_state()).items():
            fuori.append({"echo": self._nome(seriale), "quando": int(r.timestamp), "detto": str(r.title or ""),
                          "risposta": str(r.sub_title or ""), "chi": r.person_first_name or ""})
        return sorted(fuori, key=lambda r: -r["quando"])

    async def m_annuncio(self, echo, testo):
        await self._invia(self.api.call_alexa_announcement(echo, testo))

    async def m_routine_elenco(self, _echo):
        return list(self.api.routines or [])

    async def m_routine(self, _echo, nome):
        await self._invia(self.api.call_routine(nome))

    async def m_musica_stato(self, _echo):
        """{seriale: "PLAYING"|"PAUSED"|...} degli Echo che stanno suonando qualcosa."""
        await self.api.sync_media_state()
        stati = await self.api._media_handler.media_states   # la libreria non lo espone in pubblico
        return {s: str(m.player_state or "") for s, m in (stati or {}).items()}

    async def m_media(self, echo, comando):
        from aioamazondevices.structures import AmazonMediaControls
        await self._invia(self.api.send_media_command(echo, AmazonMediaControls[comando]))

    # luci, interruttori e prese comandati direttamente (dal 2026-12-07): il comando scritto all'Echo arrivava ma le
    # luci restavano accese ("spegni tutte le luci" -> "Fatto." e niente). Qui si parla con gli apparecchi come
    # l'app Alexa (GraphQL di alexa.amazon.it: listEndpoints e setEndpointFeatures, le stesse della libreria).
    async def _graphql(self, corpo):
        from http import HTTPMethod
        from yarl import URL
        from aioamazondevices.const.http import REQUEST_AGENT
        api = self.api
        _, risposta = await api._http_wrapper.session_request(
            method=HTTPMethod.POST, url=URL.joinpath(api._session_state_data.alexa_website_url, "nexus/v1/graphql"),
            input_data=corpo, json_data=True, extended_headers={"User-Agent": REQUEST_AGENT["Amazon"]})
        d = await risposta.json(content_type=None)
        if isinstance(d, dict) and d.get("generatedArrayWrapper"):
            d = d["generatedArrayWrapper"][0]
        if d.get("errors") and not d.get("data"):
            raise RuntimeError(f"Amazon: {d['errors'][0].get('message', 'errore')}"[:160])
        return d.get("data") or {}

    async def m_apparecchi(self, _echo):
        """Gli apparecchi di casa che si accendono e spengono: [{id, nome, tipo, acceso, raggiungibile, luminosita,
        operazioni}] (acceso/raggiungibile None = Amazon non lo sa)."""
        dati = await self._graphql({"operationName": "apparecchi", "query": QUERY_APPARECCHI})
        fuori = []
        for e in ((dati.get("listEndpoints") or {}).get("endpoints") or []):
            caratteristiche = {f.get("name"): f for f in (e.get("features") or [])}
            if "power" not in caratteristiche:
                continue
            valori = {p.get("__typename"): p for f in caratteristiche.values() for p in (f.get("properties") or [])}
            acceso = (valori.get("Power") or {}).get("powerStateValue")
            raggiungibile = (valori.get("Reachability") or {}).get("reachabilityStatusValue")
            fuori.append({
                "id": e.get("id"),
                "nome": str((((e.get("friendlyNameObject") or {}).get("value") or {}).get("text")) or "").strip(),
                "tipo": str((((e.get("displayCategories") or {}).get("primary") or {}).get("value")) or ""),
                "acceso": None if acceso is None else acceso == "ON",
                "raggiungibile": None if raggiungibile is None else raggiungibile == "OK",
                "luminosita": (valori.get("Brightness") or {}).get("brightnessStateValue"),
                "operazioni": sorted({o.get("name") for f in caratteristiche.values()
                                      for o in (f.get("operations") or []) if o.get("name")}),
            })
        return fuori

    async def m_imposta(self, _echo, richieste):
        """richieste: [{"id", "op": "accendi"|"spegni"|"luminosita", "valore"}] in una richiesta sola ad Amazon.
        {"fatti": [id], "errori": {id: motivo}}."""
        controlli = []
        for r in richieste:
            if r["op"] == "luminosita":
                controlli.append({"endpointId": r["id"], "featureName": "brightness",
                                  "featureOperationName": "setBrightness",
                                  "payload": {"brightness": max(0, min(100, int(r["valore"])))}})
            else:
                controlli.append({"endpointId": r["id"], "featureName": "power",
                                  "featureOperationName": "turnOn" if r["op"] == "accendi" else "turnOff"})
        from aioamazondevices.const.queries import MUTATION_SET_ENDPOINT_FEATURES
        dati = await self._graphql({"operationName": "setEndpointFeatures", "query": MUTATION_SET_ENDPOINT_FEATURES,
                                    "variables": {"setEndpointFeaturesInput": {"featureControlRequests": controlli}}})
        esito = dati.get("setEndpointFeatures") or {}
        errori = {x.get("endpointId"): f"{x.get('code', '')} {x.get('message') or ''}".strip()
                  for x in (esito.get("errors") or [])}
        fatti = [x.get("endpointId") for x in (esito.get("featureControlResponses") or [])
                 if x.get("endpointId") not in errori]
        return {"fatti": fatti, "errori": errori}

    async def chiama(self, metodo, echo, args):
        if metodo not in METODI:
            raise ValueError(f"azione di Alexa sconosciuta: {metodo}")
        return await getattr(self, "m_" + metodo)(echo, **(args or {}))

    async def chiudi(self):
        if self.sessione is not None and not self.sessione.closed:
            await self.sessione.close()
        self.api = None


METODI = {"liste", "elementi", "aggiungi", "spunta", "programmi", "sensori", "storico", "annuncio",
          "routine_elenco", "routine", "musica_stato", "media", "apparecchi", "imposta"}
QUERY_APPARECCHI = """query apparecchi { listEndpoints(listEndpointsInput: {includeHouseholdDevices: true}) {
  endpoints { id friendlyNameObject { value { text } } displayCategories { primary { value } }
    features { name operations { name } properties { __typename
      ... on Power { powerStateValue } ... on Brightness { brightnessStateValue }
      ... on Reachability { reachabilityStatusValue } } } } } }"""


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

    async def accedi_inizia(self, email, password):
        return await asyncio.to_thread(self._chiama, "accedi_inizia", {"email": email, "password": password}, 85)

    async def accedi_codice(self, codice):
        return await asyncio.to_thread(self._chiama, "accedi_codice", {"codice": codice}, 85)

    async def ripristina(self, email, login_data):
        await asyncio.to_thread(self._chiama, "ripristina", {"email": email, "login_data": login_data})

    async def dispositivi(self):
        return [(s, nome, s) for s, nome in await asyncio.to_thread(self._chiama, "dispositivi")]

    async def testo(self, seriale, comando):
        await asyncio.to_thread(self._chiama, "testo", {"seriale": seriale, "comando": comando})

    async def chiama(self, metodo, seriale, args):
        return await asyncio.to_thread(self._chiama, "chiama", {"metodo": metodo, "seriale": seriale,
                                                                "args": args or {}})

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
        self.stanze = dict           # chiamate dal pannello: {id: stanza} e [scene] della configurazione
        self.scene = list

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
    def accedi(self, email, password, otp=""):
        """Con il codice dell'app di autenticazione: tutto in un passo. Senza codice (nessuna verifica in due
        passaggi, o con l'SMS): primo passo, e se Amazon manda un codice risponde {"serve_codice": True, ...} e si
        finisce con accedi_codice (dal 2026-11-30)."""
        email, otp = str(email or "").strip(), re.sub(r"\s", "", str(otp or ""))
        if "@" not in email or not password:
            raise ValueError("servono email e password dell'account Amazon")
        if otp and not re.fullmatch(r"\d{6}", otp):
            raise ValueError("il codice dell'app di autenticazione è di 6 cifre (oppure lascialo vuoto)")
        if not self.installata():
            raise ValueError(f"manca la libreria: {INSTALLA}")
        with self._blocco:
            try:
                if otp:
                    esito = {"fatto": self._esegui(self._alexa.accedi(email, str(password), otp), 90)}
                else:
                    esito = self._esegui(self._alexa.accedi_inizia(email, str(password)), 90)
            except Exception as e:
                self.errore = f"accesso non riuscito: {_pulito(e)}"
                self.log("casa:", self.errore)
                raise ValueError(self.errore) from None
            if esito.get("serve_codice"):
                self._in_attesa = {"email": email, "alle": time.time()}
            else:
                self._collegata(email, esito.get("fatto"))
        return self._dopo_accesso(esito)

    def accedi_codice(self, codice):
        """Secondo passo: il codice che Amazon ha mandato per SMS o per email."""
        codice = re.sub(r"\s", "", str(codice or ""))
        if not re.fullmatch(r"\d{4,8}", codice):
            raise ValueError("scrivi il codice che ti ha mandato Amazon (solo cifre)")
        attesa = getattr(self, "_in_attesa", None)
        if not attesa or time.time() - attesa["alle"] > 600:
            raise ValueError("il codice è scaduto o non è stato chiesto: ricomincia da email e password")
        with self._blocco:
            try:
                esito = self._esegui(self._alexa.accedi_codice(codice), 90)
            except Exception as e:
                self.errore = f"accesso non riuscito: {_pulito(e)}"
                self.log("casa:", self.errore)
                raise ValueError(self.errore) from None
            if esito.get("serve_codice"):     # un altro codice (per esempio prima SMS e poi email)
                attesa["alle"] = time.time()
            else:
                self._in_attesa = None
                self._collegata(attesa["email"], esito.get("fatto"))
        return self._dopo_accesso(esito)

    def _dopo_accesso(self, esito):
        if esito.get("serve_codice"):
            self.log("casa: Amazon ha mandato un codice di verifica")
            return dict(self.stato(), serve_codice=True, messaggio=str(esito.get("messaggio") or "")[:220])
        return self.stato(aggiorna=True)

    def _collegata(self, email, login_data):
        """Salva la chiave d'accesso (chiamata con il blocco preso)."""
        if not login_data:
            raise ValueError("Amazon non ha dato la chiave d'accesso: riprova")
        vecchi = self._leggi()
        self._scrivi({"email": email, "login_data": login_data, "dispositivo": vecchi.get("dispositivo", ""),
                      "dal": time.strftime("%Y-%m-%d %H:%M")})
        # la sessione nata dal login non va bene per i comandi (Amazon: "Unauthorized", provato il 2026-11-30);
        # quella ripresa dai dati salvati sì, come fa Home Assistant: si chiude e _assicura la riprende
        try:
            self._esegui(self._alexa.chiudi(), 20)
        except Exception as e:
            self.log("casa: chiusura dopo l'accesso:", _breve(e))
        self._pronta, self._dispositivi, self.errore, self._letti_alle = False, [], None, 0.0
        self.log("casa: collegata ad Alexa con", email)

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
        self._calma_se_serve()
        if not self._pronta:
            try:
                self._esegui(self._alexa.ripristina(dati.get("email", ""), dati["login_data"]))
            except Exception as e:
                self._rallenta_se_troppe(e)
                self.errore = f"accesso ad Alexa scaduto o rifiutato: {_breve(e)}. Ricollegala dalle impostazioni"
                raise ValueError(self.errore) from None
            self._pronta = True
        if not self._dispositivi or time.time() - self._letti_alle > 600:
            try:
                self._dispositivi = self._esegui(self._alexa.dispositivi())
                self._letti_alle = time.time()
            except Exception as e:
                self._rallenta_se_troppe(e)
                self._pronta = False
                self.errore = f"Alexa non risponde: {_breve(e)}"
                raise ValueError(self.errore) from None
        if not self._dispositivi:
            raise ValueError("nessun Echo acceso trovato sull'account Amazon")
        return dati

    # Amazon "Too Many Requests" (2026-11-30): ogni tentativo fallito rifaceva accesso e lettura degli Echo (una
    # decina di richieste) e teneva vivo il blocco. Ora per 2 minuti non si chiede niente ad Amazon.
    CALMA = 120

    def _calma_se_serve(self):
        resta = getattr(self, "_calma_fino", 0) - time.time()
        if resta > 0:
            raise ValueError(f"Amazon ha chiesto di rallentare (troppe richieste): riprova tra {int(resta) + 1} secondi")

    def _rallenta_se_troppe(self, e):
        if re.search(r"too many requests|\b429\b", str(e), re.I):
            self._calma_fino = time.time() + self.CALMA
            self.errore = "Amazon ha chiesto di rallentare (troppe richieste): riprovo tra 2 minuti"
            self.log("casa:", self.errore)
            raise ValueError(self.errore) from None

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
        if comando.lower().startswith("routine:"):   # pulsante o passo "routine:Buonanotte": una routine di Alexa
            return dict(self.routine(comando[8:], da=da), comando=comando)
        if comando.lower().startswith("scena:"):     # pulsante o passo "scena:Film": una scena salvata dal tablet
            return dict(self.esegui_scena(comando[6:], da=da), comando=comando)
        routine = self._routine_uguale(comando)
        if routine:
            return dict(self.routine(routine, da=da), comando=comando)
        diretto = self._diretto(comando, da)
        if diretto is not None:
            return diretto
        with self._blocco:
            try:
                dati = self._assicura()
                echo = self._echo(dati)
                try:
                    self._esegui(self._alexa.testo(echo[2], comando))
                except Exception as e:
                    self._rallenta_se_troppe(e)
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

    # ------------------------------------------------------------ apparecchi comandati direttamente (2026-12-07)
    def apparecchi(self, aggiorna=False):
        """Luci, interruttori e prese dell'account (riletti al massimo ogni 5 minuti, o con aggiorna)."""
        cache = getattr(self, "_apparecchi", None)
        if cache and not aggiorna and time.time() - cache[0] < 300:
            return cache[1]
        elenco = self._chiama("apparecchi") or []
        self._apparecchi = (time.time(), elenco)
        return elenco

    # ------------------------------------------------------------ luci dal tablet, stanze e scene (2026-12-23)
    def _con_stanze(self, elenco):
        stanze = self.stanze() or {}
        return [dict(a, stanza=stanze.get(a["id"], "")) for a in elenco]

    def luci(self, aggiorna=False):
        """Quello che si vede nella finestra Casa: stato vero, luminosità e stanza. Rilegge al massimo ogni 8 s, così
        una finestra lasciata aperta non riempie Amazon di richieste."""
        cache = getattr(self, "_apparecchi", None)
        elenco = self.apparecchi(aggiorna=bool(aggiorna and (not cache or time.time() - cache[0] >= 8)))
        luci = [{"id": a["id"], "nome": a["nome"], "acceso": a.get("acceso"), "stanza": a["stanza"], "luce": bool(_e_luce(a)),
                 "raggiungibile": a.get("raggiungibile") is not False, "luminosita": a.get("luminosita"),
                 "regola": "setBrightness" in a.get("operazioni", ())}
                for a in self._con_stanze(elenco) if a.get("tipo") in TIPI_DIRETTI and a.get("nome")]
        luci.sort(key=lambda a: (not a["stanza"], a["stanza"].lower(), not a["luce"], a["nome"].lower()))
        return {"luci": luci, "scene": [{"id": s["id"], "nome": s["nome"]} for s in self.scene() or []],
                "letto": self._apparecchi[0]}

    def cambia_luci(self, richieste, da="tablet"):
        """Accende, spegne o regola gli apparecchi scelti. Lo stato vero lo rilegge chi chiama dopo un paio di secondi."""
        noti = {a["id"]: a for a in self.apparecchi()}
        pronte = richieste_valide(richieste, noti)
        esito = self._chiama("imposta", richieste=pronte)
        fatti, errori = set(esito.get("fatti") or []), esito.get("errori") or {}
        for r in pronte:
            if r["id"] in fatti:                     # intanto si mostra quello chiesto
                a = noti[r["id"]]
                a["acceso"] = r["op"] != "spegni"
                if r["op"] == "luminosita":
                    a["luminosita"] = r["valore"]
        self.ultimo = {"comando": f"{len(pronte)} luci dal tablet", "ora": time.time(), "ok": bool(fatti)}
        self.log(f"casa ({da}): " + ", ".join(f"{noti[r['id']]['nome']} {r['op']} {r['valore'] or ''}".strip() for r in pronte)
                 + (f"; errori: {errori}" if errori else ""))
        # la prossima lettura dev'essere vera, non quella di prima del comando
        self._apparecchi = (time.time() - 8, self._apparecchi[1])
        if not fatti:
            raise ValueError("Alexa non ha cambiato niente: "
                             + ("; ".join(f"{noti[i]['nome'] if i in noti else i}: {m}" for i, m in errori.items()) or "nessuna risposta"))
        return {"ok": True, "fatti": [noti[i]["nome"] for i in fatti if i in noti],
                "non_cambiati": [noti[r["id"]]["nome"] for r in pronte if r["id"] not in fatti]}

    def nuova_scena(self, nome, scene):
        """Le luci come sono adesso, con un nome. Restituisce l'elenco nuovo (chi chiama lo salva)."""
        nome = " ".join(str(nome or "").split())[:30]
        if len(nome) < 2:
            raise ValueError("dai un nome alla scena")
        stati = []
        for a in self.apparecchi(aggiorna=True):
            if a.get("tipo") not in TIPI_DIRETTI or not _e_luce(a) or a.get("acceso") is None or a.get("raggiungibile") is False:
                continue
            if a["acceso"] and "setBrightness" in a.get("operazioni", ()) and a.get("luminosita"):
                stati.append({"id": a["id"], "op": "luminosita", "valore": a["luminosita"]})
            else:
                stati.append({"id": a["id"], "op": "accendi" if a["acceso"] else "spegni", "valore": None})
        if not stati:
            raise ValueError("Alexa non dice lo stato di nessuna luce")
        altre = [s for s in scene or [] if _semplice(s["nome"]) != _semplice(nome)]
        if len(altre) >= MAX_SCENE:
            raise ValueError(f"al massimo {MAX_SCENE} scene")
        return altre + [{"id": f"s{int(time.time() * 1000)}", "nome": nome, "stati": stati}]

    def esegui_scena(self, nome, da="pannello"):
        """Una scena per id o per nome. Le luci tolte da Alexa nel frattempo si saltano."""
        voluta = _semplice(nome)
        s = next((x for x in self.scene() or [] if x["id"] == str(nome).strip() or _semplice(x["nome"]) == voluta), None)
        if not s:
            raise ValueError(f"nessuna scena si chiama \"{str(nome).strip()[:40]}\"")
        noti = {a["id"]: a for a in self.apparecchi()}
        stati = [r for r in s["stati"] if r["id"] in noti]
        # chi va regolato si accende anche: la luminosità da sola non accende tutte le lampadine
        accese = [{"id": r["id"], "op": "accendi"} for r in stati if r["op"] == "luminosita"]
        if accese:
            self.cambia_luci(accese, da)
        return dict(self.cambia_luci(stati, da), scena=s["nome"])

    def _diretto(self, comando, da):
        """"spegni tutte le luci", "accendi salone e cucina", "luce del salone al 30%": gli apparecchi giusti si
        comandano direttamente e poi si rilegge lo stato. None se la frase non è per loro (va ad Alexa come testo)."""
        try:
            elenco = self._con_stanze(self.apparecchi())
        except ValueError as e:
            self.log("casa: apparecchi non letti, mando il testo:", e)
            return None
        piano = piano_diretto(comando, elenco)
        if piano is None:
            return None
        op, scelti, valore = piano
        nomi = {a["id"]: a["nome"] for a in scelti}
        esito = self._chiama("imposta", richieste=[{"id": a["id"], "op": op, "valore": valore} for a in scelti])
        fatti = [i for i in esito.get("fatti") or [] if i in nomi]
        errori = {nomi.get(i, i): m for i, m in (esito.get("errori") or {}).items()}
        # lo stato vero dopo il comando: gli interruttori rispondono in 1-2 s
        rimasti, ignoti = [], []
        if op != "luminosita" and fatti:
            time.sleep(VERIFICA_S)
            try:
                dopo = {a["id"]: a for a in self.apparecchi(aggiorna=True)}
                voluto = op == "accendi"
                for i in fatti:
                    stato = (dopo.get(i) or {}).get("acceso")
                    if stato is None:
                        ignoti.append(nomi[i])
                    elif stato != voluto:
                        rimasti.append(nomi[i])
            except ValueError as e:
                self.log("casa: stato dopo il comando non letto:", e)
                ignoti = [nomi[i] for i in fatti]
        riusciti = [nomi[i] for i in fatti if nomi[i] not in rimasti]
        self.ultimo = {"comando": comando, "ora": time.time(), "ok": bool(riusciti)}
        self.log(f"casa ({da}): '{comando}' diretto -> {op} {', '.join(riusciti) or 'nessuno'}"
                 + (f"; non cambiati: {', '.join(rimasti)}" if rimasti else "")
                 + (f"; errori: {errori}" if errori else ""))
        if not riusciti:
            motivo = ", ".join(rimasti) or "; ".join(f"{n}: {m}" for n, m in errori.items()) or "nessuna risposta"
            raise ValueError(f"Alexa non ha cambiato {motivo}")
        return {"ok": True, "comando": comando, "diretto": True, "operazione": op, "fatti": riusciti,
                "non_cambiati": rimasti + list(errori), "non_verificati": ignoti}

    # ------------------------------------------------------------ il resto di Alexa (dal 2026-11-29, per Jarvis)
    def _scegli_echo(self, nome, dati):
        if not nome:
            return self._echo(dati)
        voluto = str(nome).lower().strip()
        for d in self._dispositivi:
            if d[1].lower() == voluto:
                return d
        simili = [d for d in self._dispositivi if voluto in d[1].lower()]
        if len(simili) == 1:
            return simili[0]
        raise ValueError(f"nessun Echo si chiama \"{nome}\": ci sono {', '.join(d[1] for d in self._dispositivi)}")

    def _chiama(self, metodo, echo=None, attesa=45, **args):
        """Una funzione di _Alexa.m_* con l'accesso e gli Echo pronti. echo: None (nessuno), "" (quello scelto
        nelle impostazioni), un nome, o una tupla già scelta. Una chiave scaduta si riprova una volta, come esegui."""
        def una():
            dati = self._assicura()
            scelto = None if echo is None else echo if isinstance(echo, tuple) else self._scegli_echo(echo, dati)
            return self._esegui(self._alexa.chiama(metodo, scelto and scelto[2], args), attesa)
        with self._blocco:
            try:
                try:
                    return una()
                except ValueError:
                    raise
                except Exception as e:
                    self._rallenta_se_troppe(e)
                    self._pronta, self._dispositivi = False, []
                    self.log(f"casa: {metodo} non riuscito, riprovo:", _breve(e))
                    return una()
            except ValueError:
                raise
            except Exception as e:
                self.errore = f"Alexa non ha risposto: {_breve(e)}"
                raise ValueError(self.errore) from None

    def _lista(self, quale):
        """La lista di Alexa per nome ("spesa", "cose da fare", o il nome di una lista creata nell'app)."""
        quale = str(quale or "spesa").lower().strip()
        tipo = "SHOP" if "spesa" in quale else "TODO" if "fare" in quale or quale in ("todo", "compiti") else None
        liste = self._chiama("liste")
        for l in liste:
            if (tipo and l["tipo"] == tipo) or (l["nome"] and l["nome"].lower() == quale):
                return l
        simili = [l for l in liste if l["nome"] and quale in l["nome"].lower()]
        if simili:
            return simili[0]
        nomi = ", ".join(l["nome"] or {"SHOP": "spesa", "TODO": "cose da fare"}.get(l["tipo"], l["tipo"])
                         for l in liste)
        raise ValueError(f"nessuna lista \"{quale}\" su Alexa: ci sono {nomi or 'nessuna lista'}")

    @staticmethod
    def _nome_lista(l):
        return l["nome"] or {"SHOP": "lista della spesa", "TODO": "lista delle cose da fare"}.get(l["tipo"], "lista")

    def lista(self, quale="spesa"):
        l = self._lista(quale)
        voci = [v["nome"] for v in self._chiama("elementi", lista=l["id"]) if not v["fatto"]]
        return {"lista": self._nome_lista(l), "elementi": voci}

    def aggiungi_a_lista(self, cosa, quale="spesa"):
        cosa = " ".join(str(cosa or "").split()).strip(" .,;")[:100]
        if len(cosa) < 2:
            raise ValueError("cosa devo aggiungere?")
        l = self._lista(quale)
        self._chiama("aggiungi", lista=l["id"], cosa=cosa)
        self.log(f"casa: '{cosa}' aggiunto a {self._nome_lista(l)}")
        return {"ok": True, "lista": self._nome_lista(l), "aggiunto": cosa}

    def spunta(self, cosa, quale="spesa"):
        l = self._lista(quale)
        voluto = str(cosa or "").lower().strip()
        voci = [v for v in self._chiama("elementi", lista=l["id"]) if not v["fatto"]]
        trovata = next((v for v in voci if v["nome"].lower() == voluto), None) or next(
            (v for v in voci if voluto and voluto in v["nome"].lower()), None)
        if not trovata:
            raise ValueError(f"\"{cosa}\" non è nella {self._nome_lista(l)}")
        self._chiama("spunta", lista=l["id"], id=trovata["id"], versione=trovata["versione"])
        return {"ok": True, "lista": self._nome_lista(l), "spuntato": trovata["nome"]}

    def sveglie(self):
        """Sveglie, timer e promemoria attivi degli Echo, dal più vicino."""
        tutti = self._chiama("programmi")
        attivi = [p for p in tutti if p["stato"].upper() in ("ON", "ACTIVE", "") and p["quando"]]
        return sorted(attivi, key=lambda p: p["quando"])

    def sensori(self):
        return self._chiama("sensori")

    def storico(self):
        return self._chiama("storico")

    def annuncia(self, testo, echo=""):
        """Jarvis parla dagli Echo: testo detto con la voce di Alexa su un Echo, o su tutti con echo="tutti"."""
        testo = " ".join(str(testo or "").split())[:250]
        if len(testo) < 2:
            raise ValueError("cosa devo annunciare?")
        if str(echo).lower() in ("tutti", "tutta la casa", "casa", "ovunque"):
            self._assicura_fuori_blocco()
            for d in list(self._dispositivi):
                self._chiama("annuncio", echo=d, testo=testo)
            dove = "tutti gli Echo"
        else:
            self._assicura_fuori_blocco()
            with self._blocco:
                d = self._scegli_echo(echo, self._leggi())
            self._chiama("annuncio", echo=d, testo=testo)
            dove = d[1]
        self.log(f"casa: annuncio su {dove}")
        return {"ok": True, "dove": dove}

    def _assicura_fuori_blocco(self):
        with self._blocco:
            try:
                self._assicura()
            except ValueError:
                raise
            except Exception as e:
                raise ValueError(f"Alexa non risponde: {_breve(e)}") from None

    def routine_elenco(self):
        return self._chiama("routine_elenco")

    @staticmethod
    def _frase(testo):
        """"Alexa, accendi tutte le luci!" -> "accendi tutte le luci": per confrontare un comando con le routine."""
        t = re.sub(r"[^\w' ]+", " ", str(testo or "").lower())
        t = " ".join(t.split())
        return re.sub(r"^alexa\s+", "", t)

    def _routine_uguale(self, comando):
        """La routine dell'app Alexa che si chiama come il comando, o None (dal 2026-11-30). Le frasi delle routine
        ("Alexa, accendi tutte le luci") Alexa le esegue solo se le senti a voce: mandate come testo all'Echo
        arrivano ma non fanno niente (provato con i gesti). Quindi un comando uguale a una routine fa partire
        direttamente quella. Se le routine non si leggono, si va avanti col testo come prima."""
        voluto = self._frase(comando)
        if not voluto:
            return None
        try:
            nomi = self.routine_elenco()
        except Exception as e:
            self.log("casa: routine non lette, mando il testo:", _breve(e))
            return None
        return next((n for n in nomi if self._frase(n) == voluto and not VIETATI.search(n)), None)

    def routine(self, nome, da="pannello"):
        """Avvia una routine dell'app Alexa per nome (anche solo una parte del nome, se è una sola)."""
        voluto = " ".join(str(nome or "").split()).strip(" .!?").lower()
        if VIETATI.search(voluto):
            raise ValueError("routine con acquisti, chiamate, messaggi o serrature: falla partire dall'app Alexa")
        nomi = self.routine_elenco()
        scelta = next((n for n in nomi if n.lower() == voluto), None)
        if scelta is None:
            simili = [n for n in nomi if voluto and voluto in n.lower()]
            if len(simili) != 1:
                raise ValueError(f"nessuna routine \"{nome}\" su Alexa: ci sono {', '.join(nomi) or 'nessuna routine'}")
            scelta = simili[0]
        if VIETATI.search(scelta):
            raise ValueError("routine con acquisti, chiamate, messaggi o serrature: falla partire dall'app Alexa")
        self._chiama("routine", nome=scelta)
        self.log(f"casa ({da}): routine '{scelta}'")
        return {"ok": True, "routine": scelta}

    def musica(self, comando, echo=""):
        """pausa | riprendi | avanti | indietro | stop su un Echo (vuoto: quello scelto nelle impostazioni)."""
        tasto = MEDIA.get(str(comando or "").lower().strip())
        if not tasto:
            raise ValueError("si può: pausa, riprendi, avanti, indietro, stop")
        self._chiama("media", echo=echo, comando=tasto)
        return {"ok": True}

    def pausa_musica(self):
        """Mette in pausa gli Echo che stanno suonando (mentre parli a Jarvis). I seriali, per riprendi_musica."""
        stati = self._chiama("musica_stato")
        fermati = []
        with self._blocco:
            echo = {d[0]: d for d in self._dispositivi}
        for seriale, stato in stati.items():
            if stato.upper() == "PLAYING" and seriale in echo:
                try:
                    self._chiama("media", echo=echo[seriale], comando="Pause")
                    fermati.append(seriale)
                except ValueError as e:
                    self.log("casa: pausa non riuscita su", echo[seriale][1], e)
        return {"ok": True, "fermati": fermati}

    def riprendi_musica(self, seriali):
        with self._blocco:
            echo = {d[0]: d for d in self._dispositivi}
        for seriale in seriali or []:
            if seriale in echo:
                self._chiama("media", echo=echo[seriale], comando="Play")
        return {"ok": True}

    def azione(self, d):
        """POST /api/casa/azione dal tablet, da Jarvis o dalle impostazioni: {"azione": ..., argomenti}."""
        a = str(d.get("azione") or "")
        if a == "lista":
            return self.lista(d.get("lista") or "spesa")
        if a == "aggiungi":
            return self.aggiungi_a_lista(d.get("cosa"), d.get("lista") or "spesa")
        if a == "spunta":
            return self.spunta(d.get("cosa"), d.get("lista") or "spesa")
        if a == "liste":
            return {"liste": [self._nome_lista(l) for l in self._chiama("liste")]}
        if a == "sveglie":
            return {"sveglie": self.sveglie()}
        if a == "sensori":
            return {"sensori": self.sensori()}
        if a == "storico":
            return {"storico": self.storico()}
        if a == "annuncio":
            return self.annuncia(d.get("testo"), d.get("echo") or "")
        if a == "routine":
            return self.routine(d.get("nome"), da=str(d.get("da") or "pannello")[:20])
        if a == "routine_elenco":
            return {"routine": self.routine_elenco()}
        if a == "musica":
            return self.musica(d.get("comando"), d.get("echo") or "")
        if a == "pausa_musica":
            return self.pausa_musica()
        if a == "riprendi_musica":
            return self.riprendi_musica([str(s) for s in (d.get("seriali") or [])][:20])
        raise ValueError(f"azione della casa sconosciuta: {a}")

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


def _pulito(e):
    """Il motivo senza i nomi delle eccezioni accumulati passando dal processo a parte ("RuntimeError: ValueError:
    Amazon: password sbagliata" -> "Amazon: password sbagliata")."""
    testo = str(e) or type(e).__name__
    while True:
        nuovo = re.sub(r"^(?:[A-Z]\w*(?:Error|Exception|Authenticate|Connect)|CannotAuthenticate):\s*", "", testo)
        if nuovo == testo:
            return testo[:200]
        testo = nuovo


def _breve(e):
    testo = str(e) or type(e).__name__
    return f"{type(e).__name__}: {testo}"[:160] if testo != type(e).__name__ else testo[:160]
