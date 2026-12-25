"""Traduzioni (web/lingue/*.json): ogni frase tradotta in una lingua c'è in tutte, con le stesse parti che cambiano
({0}, {1}…); le frasi su più righe nell'HTML si trovano lo stesso (web/lingue.js unisce gli spazi).
Idea dai controlli delle traduzioni di Homedroid, riscritta. python tests/test_lingue.py"""
import json
import re
from html.parser import HTMLParser
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
CARTELLA = RADICE / "web" / "lingue"
SEGNAPOSTO = re.compile(r"\{\d\}")


def _lingue():
    return {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted(CARTELLA.glob("*.json"))}


def test_tutte_le_lingue_ci_sono():
    import sys
    sys.path.insert(0, str(RADICE / "server"))
    import lingue
    attese = set(lingue.LINGUE) - {"it"}
    assert set(_lingue()) == attese, (sorted(_lingue()), sorted(attese))
    for codice, d in _lingue().items():
        assert d.get("_lingua") == codice, codice


def test_stesse_frasi_ovunque():
    """Una frase può mancare solo se dove c'è cambia appena la punteggiatura (sigle e nomi: "VRAM /", "Alexa: {0}",
    che in cinese diventa "Alexa：{0}"): lì l'originale italiano va bene così com'è."""
    L = _lingue()
    tutte = set().union(*L.values())
    solo_lettere = lambda t: re.sub(r"[\W_]+", "", t).lower()   # noqa: E731
    mancano = {}
    for frase in tutte:
        if frase.startswith("_"):
            continue
        tradotta = any(frase in d and solo_lettere(d[frase]) != solo_lettere(frase) for d in L.values())
        if not tradotta:
            continue
        for codice, d in L.items():
            if frase not in d:
                mancano.setdefault(codice, []).append(frase)
    assert not mancano, {c: sorted(f)[:10] for c, f in mancano.items()}


def test_segnaposto_uguali():
    sbagliate = []
    for codice, d in _lingue().items():
        for frase, trad in d.items():
            if frase.startswith("_"):
                continue
            assert isinstance(trad, str) and trad.strip(), (codice, frase)
            if sorted(SEGNAPOSTO.findall(frase)) != sorted(SEGNAPOSTO.findall(trad)):
                sbagliate.append((codice, frase))
    assert not sbagliate, sbagliate[:10]


NON_TRADOTTI = ("script", "style", "code", "kbd", "pre", "textarea")   # come NO in web/lingue.js
ATTRIBUTI = ("placeholder", "title", "aria-label", "alt")


class _Testi(HTMLParser):
    """Testi e attributi visibili di una pagina, con gli spazi uniti come fa web/lingue.js."""
    def __init__(self):
        super().__init__()
        self.testi, self.su_piu_righe, self._salta = [], [], 0

    def handle_starttag(self, tag, attrs):
        self._salta += tag in NON_TRADOTTI
        self.testi += [v for k, v in attrs if k in ATTRIBUTI and v]

    def handle_endtag(self, tag):
        self._salta -= tag in NON_TRADOTTI

    def handle_data(self, d):
        if not self._salta and d.strip():
            self.testi.append(d)
            if "\n" in d.strip():
                self.su_piu_righe.append(d.strip())


PAGINE = ("index.html", "impostazioni.html", "configura.html", "xr.html", "app.html", "moduli.html", "holodesk.html", "automazioni.html")
# nomi, sigle e comandi che restano uguali in ogni lingua
UGUALI = {"1% low", "Symbiodeck", "Clip", "Portal Boost", "65 Mbps", "100 Mbps", "password", "Jarvis", "Jarvis XR", "Opus", "Sonnet",
          "Haiku", "max", "Extra", "PannelloPC.apk", "start-server.ps1 / stop-server.ps1", "1 · llama.cpp",
          "AMD / Intel (Vulkan)", "http://127.0.0.1:11434", "C:\\Users\\…\\llm"}
DAVANTI = re.compile(r'^([^\w"\'«“(¿¡]+)(.*)$', re.S)   # emoji e simboli davanti, come DAVANTI in lingue.js


def _pagina(nome):
    p = _Testi()
    p.feed((RADICE / "web" / nome).read_text(encoding="utf-8"))
    return p


def test_testi_delle_pagine_tradotti():
    """Ogni testo fisso delle pagine (con almeno una parola) ha la sua traduzione: una frase nuova scritta in
    italiano nell'HTML va aggiunta subito in web/lingue/*.json (test_stesse_frasi_ovunque controlla le altre lingue)."""
    en = _lingue()["en"]
    mancano = []
    for nome in PAGINE:
        for t in _pagina(nome).testi:
            t = re.sub(r"\s+", " ", t.strip())
            m = DAVANTI.match(t)
            nucleo = re.sub(r"[\s:]+$", "", m.group(2)) if m else t
            if t in en or nucleo in en or nucleo in UGUALI or not re.search(r"[a-zà-ÿ]{3,}", t):
                continue
            mancano.append(f"{nome}: {nucleo}")
    assert not mancano, mancano[:15]


def test_frasi_su_piu_righe():
    """Senza unire gli spazi, i paragrafi che nell'HTML vanno a capo restavano in italiano. Quelli tradotti devono
    combaciare con la chiave (spazi uniti) e lingue.js deve unirli."""
    js = (RADICE / "web" / "lingue.js").read_text(encoding="utf-8")
    assert 'replace(/\\s+/g, " ")' in js, "lingue.js non unisce più gli spazi"
    en = _lingue()["en"]
    trovate = sum(re.sub(r"\s+", " ", t) in en for nome in PAGINE for t in _pagina(nome).su_piu_righe)
    assert trovate >= 10, trovate


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
