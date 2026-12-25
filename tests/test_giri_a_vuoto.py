"""«Vai su Reddit a cercare Samsung DeX» (2026-12-25): sentito «Avrei credito a cercare…» e «Averreddit», è diventato tre
minuti di letture a vuoto. Prove: python tests/test_giri_a_vuoto.py."""
import queue
import sys
import threading
import time
import types
from pathlib import Path
from unittest import mock

import pytest

QUI = Path(__file__).resolve().parent
sys.path[:0] = [str(QUI.parent / "server"), str(QUI)]
from jarvis import istantanei as ist, siti  # noqa: E402

DEX = "https://www.reddit.com/search/?q=Samsung+DeX"


@pytest.mark.parametrize("sentito", [
    "Avrei credito a cercare Samsung DeX.", "Vai su Reddit a cercare Samsung DeX.", "Vai su Reddit, cerca Samsung DeX",
    "vai su Reddit e cerca Samsung DeX", "Dai su reddita cercare Samsung DeX.", "Cerca Samsung DeX su redditi.",
    "apri Reddit per cercare Samsung DeX", "Averreddit a cercare Samsung DeX"])
def test_la_ricerca_su_reddit_parte_subito(sentito):
    # anche se nel menu Start c'è un'app dal nome simile, vince la ricerca
    passi = ist.capisci(siti.correggi_ascolto(sentito), app_esiste=lambda n: True)
    assert passi and passi[0][0] == "apri_url" and passi[0][1]["url"] == DEX, passi


@pytest.mark.parametrize("frase", [
    "Il mio reddito è basso quest'anno.", "Avrei bisogno di credito sul telefono.", "Vorrei credito per il telefono",
    "cerca informazioni sul reddito", "dai su, muoviti", "fai su e giù", "Vorrei averlo", "aver edit", "",
    "Dimmi il reddito medio in Italia", "avrei un credito con Marco"])
def test_le_frasi_normali_non_si_toccano(frase):
    assert siti.correggi_ascolto(frase) == frase


def test_se_c_e_altro_da_fare_ci_pensa_il_pilota():
    assert ist.capisci("Vai su Reddit e cerca Samsung DeX e dimmi cosa dicono") is None


def test_ti_ho_detto_reddit_riprende_la_ricerca_di_prima():
    ora = [100.0]
    i = ist.Istantanei(schermo=object(), ora=lambda: ora[0])
    i._app_esiste = lambda n: False
    assert i.capisci("Avrei voglia di cercare Samsung DeX.") is None          # va al modello, ma si ricorda la cosa
    ora[0] += 20
    detta = siti.correggi_ascolto("Ti ho detto Averreddit.")
    assert ist.sito_ribadito(detta) == "reddit"
    assert i.capisci(detta)[0][1]["url"] == DEX
    ora[0] += 200
    assert i.capisci("ti ho detto Reddit") is None                            # troppo tardi: non si indovina
    for f in ("ti ho detto che non va", "ho detto basta", "vai su reddit"):
        assert ist.sito_ribadito(f) is None


def _schermo():
    from test_jarvis_dal_meglio import _Controllo, _schermo_finto
    return _schermo_finto(_Controllo("WindowControl", "Blocco note", [_Controllo("ButtonControl", "Salva")]))


def test_dopo_quattro_sguardi_a_vuoto_lo_si_dice():
    s, ora = _schermo(), [0.0]
    g = s.Sguardi(ora=lambda: ora[0])
    assert [g.nota() for _ in range(6)] == [""] * 6, "nel pilota non conta"
    g.attivo = True
    g.agito()
    assert [bool(g.nota()) for _ in range(5)] == [False, False, False, True, True]
    g.agito()
    assert g.nota() == ""
    for _ in range(5):
        ora[0] += 100
        assert g.nota() == "", "sguardi lontani tra loro: compiti diversi"


def test_controlli_letti_in_blocco_e_clic_su_quello_giusto():
    from jarvis import controlli_veloci as cv
    s = _schermo()
    voci = [{"nome": n, "tipo": "HyperlinkControl", "valore": v, "x": 1, "y": 1, "larghezza": 9, "altezza": 9,
             "attivo": True, "password": False} for n, v in (("Uno", "/a"), ("Due", "/comments/2"), ("", ""), ("Tre", "/comments/3"))]
    premuti = []
    auto = s._uia()
    auto.Control = types.SimpleNamespace(CreateControlFromElement=lambda e: types.SimpleNamespace(
        Name=e, ControlTypeName="AltroControl", GetInvokePattern=lambda: types.SimpleNamespace(Invoke=lambda: premuti.append(e))))
    vivi = [dict(v, elemento=v["nome"]) for v in voci]
    with mock.patch.object(cv, "leggi", lambda *a, **k: voci), mock.patch.object(cv, "_leggi_ora", lambda *a, **k: vivi), \
            mock.patch.object(s, "_raccogli", side_effect=AssertionError("la visita lenta non serve")):
        testo = s.controlli(cerca="comments")
        assert "1. Hyperlink «Due» = «/comments/2»" in testo and "2. Hyperlink «Tre»" in testo and "Uno" not in testo
        s._usa_controllo_interno(2)
        assert premuti == ["Tre"]
        assert "niente con «boh»" in s.controlli(cerca="boh")


def test_lo_stesso_aggiornamento_non_si_ripete_ogni_venti_secondi():
    from test_jarvis_velocita import _jarvis_aggiornamenti
    from jarvis import principale
    j = _jarvis_aggiornamenti()
    j.claude.occupato, j.stato = True, "lavoro"
    j.detti = ["Sto guardando lo schermo."]
    j.inizio_turno = j.fine_parlato = time.time() - 30                         # l'ultima frase 30 s fa
    j.azioni.append((time.time(), "Uso schermo: controlli"))
    with mock.patch.object(principale.llm_locale, "attivo", lambda attesa=1.5: False):
        threading.Thread(target=j.ciclo_aggiornamenti, daemon=True).start()
        with pytest.raises(queue.Empty):
            j.da_dire.get(timeout=1.3)
        j.azioni.append((time.time() + 1, "Cerco in rete: dex"))               # una cosa nuova invece si dice
        assert j.da_dire.get(timeout=2) == "Sto cercando in rete."


def test_dalla_frase_sentita_alla_pagina_aperta():
    """Il percorso vero: frase dal microfono, correzione, comando istantaneo, guardia, indirizzo aperto. Nessun modello."""
    from jarvis import principale, schermo_mcp
    j = mock.MagicMock()
    j.imp, j.dettatura, j.conversazione = dict(principale.PREDEFINITE), False, False
    j._comandi_istantanei = ist.Istantanei(schermo=schermo_mcp)
    j._comandi_istantanei._app_esiste = lambda n: False
    j._istantanei = lambda: j._comandi_istantanei
    j._trascrivi_frase, j._unisci_seguito = (lambda d: d), (lambda t: t)
    j._nota_app = lambda t: False
    j._comando_locale = lambda t: principale.Jarvis._comando_locale(j, t)
    j._esegui_istantaneo = lambda p: principale.Jarvis._esegui_istantaneo(j, p)
    j.richieste.get.side_effect = [("voce", "Avrei credito a cercare Samsung DeX."), KeyboardInterrupt]
    aperti = []
    with mock.patch.object(schermo_mcp.webbrowser, "open", aperti.append), \
            mock.patch.object(principale.sequenze, "cerca_vocale", lambda *a: None), \
            mock.patch.object(principale, "scorciatoie_pannello", lambda: []), \
            mock.patch.object(principale.os, "name", "nt"):
        with pytest.raises(KeyboardInterrupt):
            principale.Jarvis.ciclo_richieste(j)
        fine = time.time() + 3
        while not aperti and time.time() < fine:
            time.sleep(0.02)
    assert aperti == [DEX]
    j.claude.chiedi.assert_not_called()


if __name__ == "__main__":
    sys.exit(pytest.main(["-q", __file__]))
