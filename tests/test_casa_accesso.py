"""Prove dell'accesso ad Amazon in due passi (casa._Alexa.accedi_inizia / accedi_codice, dal 2026-11-30) con pagine
di Amazon finte: nessuna verifica, codice per SMS dopo la scelta, codice sbagliato, verifica in due passaggi via SMS,
captcha. Servono bs4 e yarl (le librerie di Alexa): se questo Python non le ha, si rilancia con il Python 3.12 di
server/casa-librerie; se non c'è nemmeno quello, le prove si saltano. python tests/test_casa_accesso.py"""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parent / "server"))
import casa  # noqa: E402

try:
    from bs4 import BeautifulSoup
    from yarl import URL
except ImportError:
    # questo Python non le ha (il 3.11 del pannello): si rilancia il file con il Python 3.12 di casa-librerie
    if __name__ != "__main__":   # sotto pytest: si salta invece di bloccare tutte le prove
        import pytest
        pytest.skip("servono bs4 e yarl: python tests/test_casa_accesso.py le cerca nel Python 3.12 di casa-librerie",
                    allow_module_level=True)
    esterno = casa.python_esterno()
    if not esterno or os.environ.get("PROVA_CASA_RILANCIATA"):
        print("saltata: servono bs4 e yarl (server/casa-librerie con Python 3.12)")
        sys.exit(0)
    ambiente = dict(casa._ambiente(), PROVA_CASA_RILANCIATA="1", PYTHONPATH=str(casa.LIBRERIE))
    sys.exit(subprocess.run([esterno, __file__], env=ambiente).returncode)

AMAZON = "https://www.amazon.it/ap/"
ENTRATO = AMAZON + "maplanding?openid.oa2.authorization_code=CODICE-OK"


def pagina(html):
    return BeautifulSoup(f"<html><head><title>Amazon</title></head><body>{html}</body></html>", "html.parser")


SCELTA = pagina("""<form name="claimspicker" method="post" action="/ap/cvf/verify">
  <input type="hidden" name="cvf_token" value="t1">
  <input type="radio" name="option" value="email">
  <input type="radio" name="option" value="sms" checked>
  <input type="submit" name="cvf_action" value="Invia codice"></form>""")
CODICE = pagina("""<p>Abbiamo inviato un codice di verifica al numero ***-***-123</p>
  <form method="post" action="verify"><input type="hidden" name="cvf_token" value="t2">
  <input type="text" name="code"><input type="submit" value="Continua"></form>
  <form method="post" action="resend"><input type="hidden" name="altro" value="x"></form>""")
CODICE_SBAGLIATO = pagina("""<div id="cvf-widget-alert">Il codice non è valido. Riprova.</div>
  <form method="post" action="verify"><input type="hidden" name="cvf_token" value="t3">
  <input type="text" name="code"></form>""")
MFA = pagina("""<span>Un SMS con il codice è stato inviato al ***-***-123</span>
  <form name="signIn" method="post" action="/ap/signin"><input type="hidden" name="mfa" value="m1">
  <input type="text" id="auth-mfa-otpcode" name="otpCode"></form>""")
CAPTCHA = pagina('<form id="cvf-aamation-challenge-form" method="post" action="x"></form>')
STRANA = BeautifulSoup("<html><head><title>Pagina strana</title></head><body><p>boh</p></body></html>", "html.parser")


class Risposta:
    def __init__(self, url):
        self.url = URL(url)


class LoginFinto:
    """Le funzioni interne di AmazonLogin che usa casa._Alexa, con pagine finte."""

    def __init__(self, prima, percorso):
        self.prima, self.percorso, self.mandati = prima, list(percorso), []
        self._session_state_data = type("S", (), {"domain": "it", "login_stored_data": None,
                                                  "retail_site_url": URL("https://www.amazon.it/")})()
        self._http_wrapper = self

    def _create_code_verifier(self):
        return b"verificatore"

    async def _oauth_login(self, verificatore):
        return URL(self.prima[0]), self.prima[1]

    async def session_request(self, method, url, input_data=None):
        self.mandati.append((method, str(url), dict(input_data or {})))
        prossima = self.percorso.pop(0)
        return prossima[1], Risposta(prossima[0])

    def _extract_code_from_url(self, url):
        return url.query["openid.oa2.authorization_code"]

    async def _register_device(self, dati):
        assert dati == {"authorization_code": "CODICE-OK", "code_verifier": b"verificatore", "domain": "it"}
        return {"token": "segreto"}

    async def _domain_refresh_auth_cookies(self):
        pass

    async def _register_device_capabilities(self):
        pass

    async def obtain_account_customer_id(self):
        pass


def alexa_con(login):
    a = casa._Alexa(Path("."))

    async def nuova(email, password, login_data):
        a.api = type("Api", (), {"login": login})()
    a._nuova = nuova
    return a


def esegui(coro):
    return asyncio.run(coro)


def test_senza_verifica_entra_subito():
    login = LoginFinto((ENTRATO, pagina("")), [])
    r = esegui(alexa_con(login).accedi_inizia("io@esempio.it", "pw"))
    assert r == {"fatto": {"token": "segreto", "site": "https://www.amazon.it"}}


def test_codice_per_sms_dopo_la_scelta():
    login = LoginFinto((AMAZON + "cvf/request", SCELTA), [(AMAZON + "cvf/verify", CODICE), (ENTRATO, pagina(""))])
    a = alexa_con(login)
    async def tutto():
        r = await a.accedi_inizia("io@esempio.it", "pw")
        assert r["serve_codice"] and "***-***-123" in r["messaggio"], r
        return await a.accedi_codice("123456")
    assert esegui(tutto())["fatto"]["token"] == "segreto"
    scelta, codice = login.mandati
    assert scelta == ("POST", AMAZON + "cvf/verify", {"cvf_token": "t1", "cvf_action": "Invia codice", "option": "sms"})
    assert codice[1] == AMAZON + "cvf/verify" and codice[2] == {"cvf_token": "t2", "code": "123456"}   # il modulo giusto


def test_codice_sbagliato_si_riprova():
    login = LoginFinto((AMAZON + "cvf/verify", CODICE), [(AMAZON + "cvf/verify", CODICE_SBAGLIATO), (ENTRATO, pagina(""))])
    a = alexa_con(login)
    async def tutto():
        await a.accedi_inizia("io@esempio.it", "pw")
        try:
            await a.accedi_codice("000000")
            assert False
        except ValueError as e:
            assert "non è valido" in str(e)
        return await a.accedi_codice("123456")
    assert esegui(tutto())["fatto"]
    assert login.mandati[-1][2] == {"cvf_token": "t3", "code": "123456"}


def test_verifica_in_due_passaggi_via_sms():
    login = LoginFinto((AMAZON + "signin", MFA), [(ENTRATO, pagina(""))])
    a = alexa_con(login)
    async def tutto():
        r = await a.accedi_inizia("io@esempio.it", "pw")
        assert r["serve_codice"] and "SMS" in r["messaggio"]
        return await a.accedi_codice("654321")
    assert esegui(tutto())["fatto"]
    assert login.mandati[0][2] == {"mfa": "m1", "otpCode": "654321", "mfaSubmit": "Submit", "rememberDevice": "false"}


def test_captcha_e_pagine_strane():
    for prima, atteso in ((CAPTCHA, "captcha"), (STRANA, "Pagina strana")):
        try:
            esegui(alexa_con(LoginFinto((AMAZON + "x", prima), [])).accedi_inizia("io@esempio.it", "pw"))
            assert False
        except ValueError as e:
            assert atteso in str(e), e
    try:
        esegui(alexa_con(LoginFinto((ENTRATO, pagina("")), [])).accedi_codice("123456"))
        assert False
    except ValueError as e:
        assert "ricomincia" in str(e)


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
