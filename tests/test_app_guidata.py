"""App Symbiodeck per chi la apre la prima volta: tutte le impostazioni di Jarvis hanno un nome e una spiegazione, ogni
funzione del catalogo ha passi, consiglio e un posto dove aprirsi, il tour punta a cose che esistono davvero, e
/foto/ serve solo immagini di docs/. python tests/test_app_guidata.py"""
import json
import re
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
WEB = RADICE / "web"
sys.path.insert(0, str(RADICE / "server"))
from jarvis import principale  # noqa: E402

CATALOGO = json.loads((WEB / "funzioni.json").read_text(encoding="utf-8"))
VOCI = (WEB / "app-impostazioni.js").read_text(encoding="utf-8")
APP = (WEB / "app.js").read_text(encoding="utf-8")
HTML = (WEB / "app.html").read_text(encoding="utf-8")

# Non hanno una riga nella pagina Impostazioni, e perché
ALTROVE = {
    # hanno la loro pagina: Strumenti, Mani, interruttori a sinistra
    "webcam_nome": "Strumenti", "ore_silenzio": "Strumenti", "facelock_attivo": "Strumenti",
    "holodesk_attivo": "si accende aprendo Holo Desk", "ultron_telefoni": "elenco riempito dal telefono",
    # nomi esatti dei modelli e cartelle: si cambiano in config, non da chi comincia
    "gemini_modello": "nome tecnico", "gemini_live_modello": "nome tecnico", "gemini_trova_modello": "nome tecnico",
    "muse_modello": "nome tecnico", "muse_leggero": "nome tecnico", "claude_exe": "percorso", "cartella_lavoro": "percorso",
    "modelli_scelti": "copia di profilo_modelli",
    # tempi e soglie misurati: un valore sbagliato rompe l'ascolto
    "parola_sicura": "soglia", "parola_quasi_sicura": "soglia", "soglia_impronta_voce": "soglia",
    "soglia_fine_turno": "soglia", "pausa_sospesa": "tempo", "pausa_rapida": "tempo", "attesa_bozza": "tempo",
    "aggiornamenti_primo": "tempo", "rinfresca_voce": "tempo", "anticipa_trascrizione": "tempo", "preavvio": "tempo",
    "esito_diretto": "tempo", "telefono_parla": "lo decide il telefono",
}


def voci():
    """[(categoria, chiave, tipo, nome, resto della riga)] di web/app-impostazioni.js."""
    pezzi = re.split(r'\n    (?=\["\w+", "[^"]+", "\w+", ")', VOCI)
    return [re.match(r'\["(\w+)", "([^"]+)", "(\w+)", "([^"]+)"', p).groups() + (p,) for p in pezzi[1:]]


def test_tutte_le_impostazioni_hanno_un_posto():
    chiavi = {v[1] for v in voci() if v[2] != "pagina"}
    senza = set(principale.PREDEFINITE) - chiavi - set(ALTROVE)
    assert not senza, f"impostazioni nuove senza una riga in web/app-impostazioni.js (o un perché in ALTROVE): {senza}"
    assert not chiavi - set(principale.PREDEFINITE), "righe per impostazioni che non esistono più"
    assert not set(ALTROVE) & chiavi, "in ALTROVE ma anche nella pagina"
    assert not set(ALTROVE) - set(principale.PREDEFINITE), "in ALTROVE ma non esiste più"


def test_le_scelte_sono_quelle_vere():
    for _, chiave, tipo, nome, riga in voci():
        if tipo != "scelta" or chiave not in principale.SCELTE:
            continue
        date = re.findall(r'\["([^"]*)", "[^"]*"\]', riga.split("scelte:", 1)[1])
        assert set(date) == set(principale.SCELTE[chiave]), f"{nome}: {date} invece di {principale.SCELTE[chiave]}"


def test_consigliati_validi():
    """«Torna al consigliato» non deve mai mandare un valore che Jarvis rifiuta."""
    for _, chiave, tipo, nome, riga in voci():
        m = re.search(r'consigliato: ("[^"]*"|true|false|[\d.]+)', riga)
        if not m or tipo == "pagina":
            continue
        v, base = json.loads(m.group(1)), principale.PREDEFINITE[chiave]
        assert isinstance(v, bool) == isinstance(base, bool), nome
        assert isinstance(v, str) == isinstance(base, str), nome
        if chiave in principale.SCELTE:
            assert v in principale.SCELTE[chiave], nome


def id_di(pagina):
    return set(re.findall(r'\bid="([\w-]+)"', (WEB / pagina).read_text(encoding="utf-8")))


def collegamento_valido(dove):
    pagina, _, punto = dove.partition(":")
    if pagina == "tour":
        return True
    if pagina == "regola" and punto:
        return punto in {v[1] for v in voci()}
    if pagina == "impostazioni":
        sezioni = dict(re.findall(r'(\w+): "([\w-]+)"', re.search(r"var SEZIONI = \{(.*?)\}", APP, re.S).group(1)))
        return not punto or sezioni.get(punto, punto) in id_di("impostazioni.html")
    if pagina == "configura":
        return not punto or "s-" + punto in id_di("configura.html")
    if pagina == "moduli":
        return not punto or punto in id_di("moduli.html")
    if pagina == "automazioni":
        return not punto or punto in id_di("automazioni.html")
    if pagina == "jarvis" and punto:
        return re.search(r'\bid ?= ?"' + re.escape(punto) + '"', (WEB / "jarvis.js").read_text(encoding="utf-8")) is not None
    return 'id="p-' + pagina + '"' in HTML or pagina == "holodesk"


def test_ogni_collegamento_porta_da_qualche_parte():
    dove = {v[1] for v in voci() if v[2] == "pagina"}
    dove |= {f["apri"] for f in CATALOGO["funzioni"] if f.get("apri")}
    dove |= set(re.findall(r'\bapri\("([\w:-]+)"\)', APP))
    assert len(dove) > 25
    rotti = sorted(d for d in dove if not collegamento_valido(d))
    assert not rotti, f"portano nel vuoto: {rotti}"


def test_ogni_funzione_si_spiega_da_sola():
    for f in CATALOGO["funzioni"]:
        for campo in ("nome", "breve", "passi", "trucco"):
            assert f.get(campo) and f["en"].get(campo), (f["id"], campo)
        assert 2 <= len(f["passi"]) <= 6, f["id"]


def test_tour_punta_a_cose_vere():
    tour = re.search(r"var TOUR = \[(.*?)\n  \];", APP, re.S).group(1)
    tappe = re.findall(r'pagina: "(\w+)"(?:, su: "([^"]+)")?', tour)
    assert len(tappe) >= 8
    jarvis = (WEB / "jarvis.js").read_text(encoding="utf-8")
    for pagina, su in tappe:
        assert f'id="p-{pagina}"' in HTML, pagina
        for pezzo in su.split():
            nome = pezzo[1:]
            assert nome in HTML or nome in jarvis or nome in APP, f"il tour punta a {pezzo}, che non c'è"


def test_foto_solo_immagini_di_docs():
    import pannello
    mandati = []
    finto = type("G", (), {"server": None, "manda": lambda self, codice, corpo=b"", tipo="", *a, **k: mandati.append((codice, tipo))})()
    def chiedi(nome):
        mandati.clear()
        pannello.Gestore.statico(finto, nome)
        return mandati[0]
    foto = next(f["foto"] for f in CATALOGO["funzioni"] if f.get("foto") and (RADICE / "docs" / f["foto"]).is_file())
    assert chiedi("/foto/" + foto)[0] == 200
    for vietato in ("/foto/GUIDA-FACILE.md", "/foto/../server/pannello.py", "/foto/../server/config.json",
                    "/foto/../web/icone/jarvis-xr-192.png", "/foto/"):
        assert chiedi(vietato)[0] == 404, vietato


def test_pagina_della_repo_allineata():
    """I due README hanno tutte le funzioni del catalogo, e ogni foto o clip che mostrano esiste."""
    sys.path.insert(0, str(RADICE / "docs" / "clip"))
    import elenco_funzioni
    assert elenco_funzioni.aggiorna(scrivi=False) == [], "rilancia python docs/clip/elenco_funzioni.py"
    for nome in ("README.it.md", "README.md"):
        testo = (RADICE / nome).read_text(encoding="utf-8")
        for file in re.findall(r"\]\((?!https?:|#)([^)#]+)", testo):
            assert (RADICE / file).exists(), f"{nome}: manca {file}"
        assert testo.count("<details>") == testo.count("</details>")


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
