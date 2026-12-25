"""Precisione e velocità di Maverick (2026-12-25): casi veri presi dal registro del 2026-12-19, senza rete né schermo.

    python -m pytest tests/test_maverick_precisione.py
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))

from jarvis import effetto, pilota_live, siti, trova  # noqa: E402

C = trova.Candidato


@pytest.fixture(autouse=True)
def _ambiente_pulito():
    """Il pilota passa le impostazioni a schermo_mcp con le variabili d'ambiente: non devono restare agli altri test."""
    prima = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(prima)


def _pagina(*candidati):
    """Una finestra di Firefox: barra degli indirizzi e schede fuori dal documento, il resto dentro."""
    barra = C("Cerca con Google o inserisci un indirizzo", "ComboBoxControl", 900, 60, 1200, 40,
              "youtube.com/results?search_query=gabby")
    documento = C("pagina", "DocumentControl", 960, 600, 1900, 900)
    return trova.segna_pagina([barra, documento, *candidati])


# ── trova: gli errori veri ─────────────────────────────────────────────────

def test_l_indirizzo_di_un_collegamento_non_e_il_suo_nome():
    """«il primo risultato video per Gabby» aveva cliccato «AI Mode» perché il suo href conteneva q=gabby."""
    c = _pagina(C("AI Mode", "HyperlinkControl", 200, 200, 80, 20, "https://www.google.com/search?q=gabby&udm=50"),
                C("Immagini", "HyperlinkControl", 300, 200, 80, 20, "https://www.google.com/search?q=gabby&tbm=isch"),
                C("Gabby's Dollhouse - Wikipedia", "HyperlinkControl", 400, 400, 300, 30, "https://en.wikipedia.org/"))
    assert trova.valuta("il primo risultato video per Gabby", c).candidato is None      # decide chi guarda


def test_barra_di_ricerca_del_sito_e_non_del_browser():
    c = _pagina(C("Cerca", "EditControl", 960, 200, 600, 40))
    s = trova.valuta("la barra di ricerca di YouTube", c, "gabby - YouTube — Mozilla Firefox")
    assert s.candidato.y == 200 and s.sicuro
    # la barra degli indirizzi si trova ancora, se la si chiede
    s = trova.valuta("la barra degli indirizzi", c, "gabby - YouTube — Mozilla Firefox")
    assert s.candidato.y == 60 and s.sicuro
    # senza un campo di ricerca nella pagina, in una scheda nuova, «il campo di ricerca» è la barra del browser
    vuota = trova.segna_pagina([C("Cerca con Google o inserisci un indirizzo", "ComboBoxControl", 900, 60, 1200, 40)])
    assert trova.scegli("il campo di ricerca", vuota).y == 60


def test_mezzo_nome_non_basta():
    c = [C("Nuovo gruppo", "ButtonControl", 10, 10, 50, 20), C("Crea nuovo video", "ButtonControl", 10, 50, 50, 20)]
    assert trova.scegli("il pulsante nuovo messaggio", c) is None
    assert trova.scegli("il pulsante crea nuovo canale", c) is None
    assert trova.scegli("nuovo video", c).nome == "Crea nuovo video"


def test_ordine_in_pagina_web_si_guarda_nelle_app_si_conta():
    def link():
        return [C("Vai al contenuto", "HyperlinkControl", 40, 200, 50, 20), C("Uno", "HyperlinkControl", 40, 300, 50, 20)]
    assert trova.scegli("il primo risultato", _pagina(*link())) is None
    assert trova.scegli("il primo link", link()).nome == "Vai al contenuto"


def test_piu_uguali_non_sono_sicuri_e_la_posizione_li_distingue():
    c = [C("Elimina", "ButtonControl", 100, 100, 60, 20), C("Elimina", "ButtonControl", 900, 800, 60, 20)]
    s = trova.valuta("Elimina", c)
    assert not s.sicuro and s.uguali == 1
    s = trova.valuta("il pulsante Elimina in basso a destra", c)
    assert s.sicuro and s.candidato.x == 900
    assert trova.valuta("il secondo pulsante Elimina", c).candidato.x == 900
    # il nome che dice solo quello vince su quello più lungo
    c = [C("Salva con nome", "MenuItemControl", 1, 1, 9, 9), C("Salva", "MenuItemControl", 1, 20, 9, 9)]
    assert trova.valuta("Salva", c).candidato.nome == "Salva" and trova.valuta("Salva", c).sicuro


def test_una_cifra_puo_far_parte_del_nome():
    c = [C(f"Azione {i}", "ButtonControl", 10, 20 * i, 9, 9) for i in range(5)]
    assert trova.scegli("il pulsante Azione 3", c).nome == "Azione 3"
    assert trova.scegli("il terzo pulsante Azione", c).nome == "Azione 2"
    c = [C("Rispondi", "ButtonControl", 10, 20 * i, 9, 9) for i in range(5)]
    assert trova.scegli("il pulsante rispondi 3", c).y == 40


def test_ruolo_dentro_le_virgolette_non_conta():
    c = [C("Menu", "ButtonControl", 5, 5, 9, 9), C("Barra", "EditControl", 5, 50, 9, 9)]
    assert trova.scegli("il pulsante «Menu»", c).nome == "Menu"


def test_aggancia_il_punto_visto_al_controllo_vero():
    piccolo, grande = C("Play", "ButtonControl", 100, 100, 30, 30), C("Video", "ListItemControl", 600, 600, 800, 400)
    assert trova.aggancia(108, 92, [piccolo, grande])[:2] == (100, 100)        # dentro un'icona: il centro
    assert trova.aggancia(121, 100, [piccolo])[:2] == (100, 100)               # appena fuori: il centro
    assert trova.aggancia(500, 500, [grande])[:2] == (500, 500)                # controllo grande: il punto com'è
    assert trova.aggancia(300, 100, [piccolo]) == (300, 100, None)             # lontano: niente
    dentro = C("Altro", "ButtonControl", 600, 600, 40, 40)
    assert trova.aggancia(605, 605, [grande, dentro])[2] is dentro             # vince il più piccolo


# ── il pilota: chi decide e cosa risponde ──────────────────────────────────

class _Schermo:
    def __init__(self, titolo="gabby - Cerca con Google"):
        self.fatti, self.titolo, self.dopo = [], titolo, {}

    def clic(self, x, y, pulsante="sinistro", doppio=False, guarda=True):
        self.fatti.append((x, y))
        self.titolo = self.dopo.get("titolo", self.titolo)
        return "clic ok"

    def _titolo_davanti(self):
        return self.titolo


class _Stream:
    geometria = {"sinistra": 0, "alto": 0, "scala": 1.0, "larghezza": 1000, "altezza": 1000,
                 "larghezza_vera": 1000, "altezza_vera": 1000}

    def __init__(self, prima=None, dopo=None):
        self.prima = prima or Image.new("RGB", (1000, 1000), "white")
        self.dopo = dopo or self.prima

    def fotogramma(self):
        return b"jpeg"

    def scatta(self):
        return self.prima

    def invia_dopo_azione(self, prima=None):
        return self.dopo


class _Ws:
    aperto, motivo_chiusura = True, ""

    def __init__(self, coda=()):
        self.inviati, self.coda = [], list(coda)

    def invia_json(self, o):
        self.inviati.append(o)

    def ricevi_json(self, timeout=None):
        if self.coda:
            return self.coda.pop(0)
        time.sleep(min(timeout or 0, 0.02))
        return pilota_live.IN_ATTESA

    def chiudi(self):
        self.aperto = False


def _live(candidati=(), visto=None, stream=None, schermo=None, **imp):
    schermo = schermo or _Schermo()
    pl = pilota_live.PilotaLive(Path(tempfile.mkdtemp()), {"conferme": "mai", **imp}, 1, "k", "c",
                                strumenti_mod=schermo, candidati_uia=lambda: list(candidati),
                                trova_gemini=lambda d, j, i: visto)
    pl._stream, pl._ws, pl._t0 = stream or _Stream(), _Ws(), 1.0
    return pl, schermo


def _risposta(pl):
    return pl._ws.inviati[-1]["toolResponse"]["functionResponses"][0]["response"]


def test_il_dubbio_lo_scioglie_lo_sguardo_e_si_aggancia_al_controllo():
    video = C("Gabby canta la sigla", "HyperlinkControl", 400, 500, 200, 40, "https://youtube.com/watch?v=1")
    c = _pagina(C("AI Mode", "HyperlinkControl", 200, 200, 80, 20, "https://google.com/search?q=gabby"), video)
    pl, schermo = _live(c, visto=(380, 510))
    assert pl._esegui_tool_call("1", "trova", {"descrizione": "il primo risultato video per Gabby", "azione": "clic"})
    assert schermo.fatti == [(400, 500)]
    assert "Gabby canta la sigla" in _risposta(pl)["risultato"] and pl._incerto


def test_quando_lo_sguardo_non_vede_il_bersaglio_non_si_clicca():
    pl, schermo = _live([C("AI Mode", "HyperlinkControl", 200, 200, 80, 20, "https://g.it/?q=gabby")], visto=None)
    pl._esegui_tool_call("1", "trova", {"descrizione": "il primo risultato per Gabby", "azione": "clic"})
    assert schermo.fatti == [] and "Non trovo" in _risposta(pl)["risultato"]


def test_ogni_clic_dice_che_effetto_ha_avuto():
    bottone = C("Avanti", "ButtonControl", 500, 500, 80, 30)
    pl, _s = _live([bottone])
    pl._esegui_tool_call("1", "trova", {"descrizione": "il pulsante Avanti", "azione": "clic"})
    assert "ATTENZIONE" in _risposta(pl)["risultato"] and pl._incerto
    # la finestra è cambiata: lo dice, e il dubbio sparisce
    schermo = _Schermo("Passo 1")
    schermo.dopo = {"titolo": "Passo 2"}
    pl, _s = _live([bottone], schermo=schermo)
    pl._esegui_tool_call("1", "trova", {"descrizione": "il pulsante Avanti", "azione": "clic"})
    assert "Ora davanti: «Passo 2»" in _risposta(pl)["risultato"] and not pl._incerto


def test_effetto_misura():
    prima = Image.new("RGB", (1920, 1080), "white")
    casella = prima.copy()
    ImageDraw.Draw(casella).rectangle((500, 500, 520, 520), fill="black")
    pagina = Image.new("RGB", (1920, 1080), "navy")
    assert effetto.giudica(*effetto.misura(prima, prima.copy(), (510, 510))) == effetto.NIENTE
    assert effetto.giudica(*effetto.misura(prima, casella, (510, 510))) == effetto.POCO
    assert effetto.giudica(*effetto.misura(prima, pagina, (510, 510))) == effetto.MOLTO
    assert effetto.giudica(0, 0, "a", "b") == effetto.MOLTO
    assert "ha funzionato" in effetto.racconta(effetto.MOLTO, puntatore=True)
    assert effetto.racconta(effetto.MOLTO, puntatore=False) == ""
    assert effetto.racconta(effetto.NIENTE, puntatore=False) == ""      # ctrl+C non cambia niente: normale
    assert effetto.leggi_controllo('```json\n{"fatto": "no", "vedo": "una pagina di Google"}\n```') == \
        ("no", "una pagina di Google")
    assert effetto.leggi_controllo("boh")[0] == "non_si_vede"


def _ciclo(coda, esito_visto, incerto="bersaglio trovato guardando lo schermo"):
    pl, _s = _live()
    fine = []
    pl.ascoltatori(lambda t: None, lambda a: None, lambda r, e: fine.append((r, e)))
    pl._ws, pl.occupato, pl._incerto, pl._richiesta = _Ws(coda), True, incerto, "apri il primo video"
    ws, chieste = pl._ws, []
    pl._controlla_esito = lambda r, j, i: chieste.append(r) or esito_visto
    pl._stream.ferma = lambda: None
    t = threading.Thread(target=pl._ciclo, daemon=True)
    t.start()
    t.join(5)
    assert not t.is_alive()
    return fine, chieste, ws


def _dice(testo):
    return {"serverContent": {"outputTranscription": {"text": testo}, "turnComplete": True}}


def test_non_dice_fatto_se_il_risultato_non_si_vede():
    fine, chieste, ws = _ciclo([_dice("Ecco il video."), _dice("Non riesco ad aprirlo.")], ("no", "Google AI Mode"))
    assert fine == [("Non riesco ad aprirlo.", None)] and len(chieste) == 1      # una seconda occasione, una sola
    assert "Google AI Mode" in json.dumps(ws.inviati, ensure_ascii=False)


def test_senza_dubbi_o_con_risultato_visto_finisce_subito():
    fine, chieste, _ws = _ciclo([_dice("Fatto.")], ("no", ""), incerto="")
    assert fine == [("Fatto.", None)] and not chieste
    fine, chieste, _ws = _ciclo([_dice("Fatto.")], ("si", "il video"))
    assert fine == [("Fatto.", None)] and len(chieste) == 1


def test_lo_stesso_testo_non_si_scrive_due_volte_nello_stesso_campo():
    pl, _s = _live()
    scritti = []

    class Schermo:
        def clic(self, x, y, **_k): return "ok"
        def tasti(self, combinazione, **_k): return "ok"
        def scrivi(self, testo, **_k): scritti.append(testo); return "scritto"
    pl._strumenti_mod = Schermo()

    def fa(nome, **a): return pl._esegui_schermo(nome, a)[0]["risultato"]
    fa("clic", x=500, y=130), fa("scrivi", testo="sentinella"), fa("tasti", combinazione="enter"), fa("clic", x=505, y=131)
    assert "NON scritto" in fa("scrivi", testo="sentinella") and scritti == ["sentinella"]
    fa("scrivi", testo="sentinella")                                    # insiste: il campo era vuoto davvero
    assert len(scritti) == 2
    fa("tasti", combinazione="ctrl+a"), fa("scrivi", testo="sentinella")
    fa("clic", x=500, y=400), fa("scrivi", testo="sentinella")          # un altro campo (conferma dell'email)
    assert len(scritti) == 4


def _parla(testo):
    return {"serverContent": {"outputTranscription": {"text": testo}}}


class _WsLento(_Ws):
    """Come dal vero: tra l'inizio e la fine della frase passano dei secondi."""
    pausa = 1.2

    def ricevi_json(self, timeout=1.0):
        m = super().ricevi_json(timeout)
        if isinstance(m, dict) and (m.get("serverContent") or {}).get("turnComplete"):
            time.sleep(self.pausa)
        return m


def _ciclo_lento(monkeypatch, coda, controlla, limite=0.3):
    monkeypatch.setattr(pilota_live, "CONTROLLO_MAX", limite)
    pl, _s = _live()
    fine = []
    pl.ascoltatori(lambda t: None, lambda a: None, lambda r, e: fine.append((r, e)))
    pl._ws, pl.occupato, pl._richiesta, pl._azioni = _WsLento(coda), True, "apri il video", 1
    pl._incerto = "bersaglio trovato guardando lo schermo"
    pl._controlla_esito, pl._stream.ferma = controlla, lambda: None
    t0 = time.monotonic()
    pl._ciclo()
    return fine, time.monotonic() - t0, pl


def test_la_verifica_si_fa_mentre_parla(monkeypatch):
    def controlla(_r, _j, _i):
        time.sleep(1.0)
        return "si", "il video"
    fine, durata, pl = _ciclo_lento(monkeypatch, [_parla("Ecco "), _dice("il video.")], controlla)
    assert fine == [("Ecco il video.", None)] and durata < 1.9          # in fila sarebbero 2,2 s
    assert any("il video" in str(r) for r in pl.registro)


def test_una_verifica_lenta_non_tiene_fermo_nessuno(monkeypatch):
    fine, durata, _pl = _ciclo_lento(monkeypatch, [_parla("Ecco "), _dice("il video.")],
                                     lambda *_a: time.sleep(6) or ("no", ""))
    assert fine == [("Ecco il video.", None)] and durata < 2.5


def test_un_no_visto_troppo_presto_si_riguarda(monkeypatch):
    esiti = [("no", "pagina che si apre"), ("si", "il video")]
    fine, _durata, pl = _ciclo_lento(monkeypatch, [_parla("Ecco "), _dice("il video.")], lambda *_a: esiti.pop(0))
    assert fine == [("Ecco il video.", None)] and not esiti
    assert not any("Controllo automatico" in json.dumps(m) for m in pl._ws.inviati) if pl._ws else True


def test_connessione_pronta_prima_del_compito():
    aperte = []

    def fabbrica():
        aperte.append(_Ws([{"setupComplete": {}}]))
        return aperte[-1]
    pl = pilota_live.PilotaLive(Path(tempfile.mkdtemp()), {"conferme": "mai"}, 1, "k", "c", ws_factory=fabbrica,
                                strumenti_mod=_Schermo())
    pl._ferma_ev.set()            # uno «stop» di prima non deve impedire di prepararsi
    pl.prepara()
    fine = time.time() + 3
    while time.time() < fine and not pl._connessione_fresca():
        time.sleep(0.01)
    assert pl._connessione_fresca() and len(aperte) == 1
    pl.prepara()                  # già pronta: non se ne apre un'altra
    pl._ferma_ev.clear()
    pl._prepara_connessione()
    assert pl.riusata and len(aperte) == 1


# ── siti: aprire e cercare senza modello ───────────────────────────────────

def test_siti_e_ricerche():
    assert siti.pagina("You Tube") == "https://www.youtube.com/"
    assert siti.pagina("il sito di Amazon") == "https://www.amazon.it/"
    assert siti.pagina("panificio Rossi") is None
    assert siti.ricerca("caffè & tè", "google") == "https://www.google.com/search?q=caff%C3%A8+%26+t%C3%A8"
    assert siti.ricerca("via Roma 1/a", "maps").endswith("/via%20Roma%201%2Fa")
    assert siti.ricerca("x", "whatsapp web") is None
    for nome, (casa, cerca, _altri) in siti.SITI.items():
        assert casa.startswith("https://") and (not cerca or "{q}" in cerca), nome
    r = siti.capisci_ricerca
    assert r("Jarvis, cerca le ricette della Carbonara su YouTube") == ("le ricette della Carbonara", "youtube")
    assert r("apri Amazon e cerca un cavo USB") == ("un cavo USB", "amazon")
    assert r("cerca piazza del Duomo su maps") == ("piazza del Duomo", "google maps")
    assert r("cerca il contratto") is None                       # sul PC o sul web? non si indovina
    assert r("cerca il contratto nei documenti") is None
    assert r("cerca la foto su Google") is None
    assert r("cerca Gabby su YouTube e metti il primo video") is None   # c'è altro da fare: al pilota


def test_istantanei_con_i_siti():
    from jarvis import istantanei as ist
    assert ist.capisci("apri YouTube", app_esiste=lambda n: n == "youtube") == [("apri_app", {"nome": "youtube"})]
    passi = ist.capisci("cerca Gabby su YouTube")
    assert passi[0][0] == "apri_url" and passi[0][1]["url"].endswith("search_query=Gabby")
    assert ist.descrivi(passi) == "cerco Gabby su youtube"


def test_strumenti_dichiarati_esistono_davvero():
    """Ogni strumento detto al modello c'è in schermo_mcp (apri_url mancava, controlla_finestra pure)."""
    if os.name != "nt":
        return
    from jarvis import schermo_mcp
    nomi = [d["name"] for d in pilota_live._dichiarazioni_live()[0]["functionDeclarations"]]
    assert {"apri_sito", "cerca_su", "controlla_finestra", "trova"} <= set(nomi)
    assert [n for n in nomi if n != "trova" and not callable(getattr(schermo_mcp, n, None))] == []


def test_schermo_avviato_come_script_trova_i_suoi_moduli():
    """Claude Code avvia `python schermo_mcp.py`: annulla_azione e controlla_finestra davano ImportError."""
    if os.name != "nt":
        return
    codice = ("import runpy; g = runpy.run_path(r'%s', run_name='prova'); "
              "print(g['annulla_azione']()); print(g['controlla_finestra']('boh'))"
              % (RADICE / "server" / "jarvis" / "schermo_mcp.py"))
    r = subprocess.run([sys.executable, "-c", codice], capture_output=True, text=True, timeout=60,
                       cwd=tempfile.gettempdir(), env={**os.environ, "PYTHONIOENCODING": "utf-8"}, encoding="utf-8")
    assert r.returncode == 0, r.stderr[-600:]
    assert r.stdout.count("stato=") == 2


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
