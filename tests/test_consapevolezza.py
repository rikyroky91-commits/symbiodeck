"""Jarvis e Maverick sanno cosa sono (consapevolezza.py) e il catalogo delle funzioni è intero (web/funzioni.json).

    python -m pytest tests/test_consapevolezza.py
"""
import json
import re
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))

from jarvis import consapevolezza as c  # noqa: E402

DATI = json.loads((RADICE / "web" / "funzioni.json").read_text(encoding="utf-8"))


def test_catalogo_completo_e_senza_doppioni():
    gruppi = {g["id"] for g in DATI["gruppi"]}
    nomi = {}
    for f in DATI["funzioni"]:
        assert f["gruppo"] in gruppi, f["id"]
        for campo in ("nome", "breve"):
            assert f[campo].strip() and f["en"][campo].strip(), (f["id"], campo)
        assert f["passi"] and len(f["passi"]) == len(f["en"]["passi"]), f["id"]
        assert len(f["serve"]) == len(f["en"]["serve"]), f["id"]
        assert len(f["breve"]) <= 170, (f["id"], len(f["breve"]))
        if f["foto"]:
            assert (RADICE / "docs" / f["foto"]).is_file(), f["foto"]
        for a in [f["nome"], *f["alias"]]:
            n = c._senza_articolo(c._norm(a))
            assert nomi.setdefault(n, f["id"]) == f["id"], (a, nomi[n], f["id"])
    assert all(any(f["gruppo"] == g for f in DATI["funzioni"]) for g in gruppi)


def test_le_chiavi_di_stato_esistono():
    codice = (RADICE / "server" / "jarvis" / "principale.py").read_text(encoding="utf-8")
    for f in DATI["funzioni"]:
        if f["stato"] and f["stato"]["tipo"] == "jarvis":
            assert re.search(rf'^    "{f["stato"]["chiave"]}": (?:True|False)', codice, re.M), f["id"]


def test_domande_su_di_se():
    r = c.rispondi
    assert "SymbioDeck" in r("Jarvis, chi sei?")
    assert "Maverick" in r("che cosa sai fare?") and "Scopri" in r("cosa puoi fare per me")
    assert "Sentinella" in r("cosa sai fare in casa?") or "sentinella" in r("cosa sai fare in casa?")
    assert r("Come si usa Touch OS?").startswith("Tutto Windows")
    assert "tablet" in r("come funziona la sentinella").lower()
    assert r("a cosa serve il turbo") and r("cos'è Maverick")
    assert "Prova a dirmi" in r("dammi un consiglio")


def test_le_domande_normali_vanno_al_modello():
    for frase in ("cos'è una foto", "cos'è il tempo", "chi sei stato a votare", "come si usa Excel", "cosa sai fare con Excel",
                  "come funziona un motore turbo diesel", "che cosa sai di Napoleone", "spiegami la relatività", "chi è Jarvis",
                  "aiutami a scrivere una mail", "come si fa la carbonara"):
        assert c.rispondi(frase) is None, frase


def test_stato_e_blocchi():
    imp = {"pilota_attivo": True, "modello_pilota": "live", "turbo": True, "modello_voce": "gemini"}
    assert c.rispondi("cosa hai acceso?", imp) == ("Maverick è acceso con Gemini Live, Turbo è acceso, per parlare uso Gemini.")
    assert "privata" in c.stato({"privata": True})
    assert "Turbo è acceso" in c.nota_stato("hai il turbo acceso?", imp) and c.nota_stato("che ore sono", imp) == ""
    # il blocco entra in ogni messaggio della voce: deve restare corto
    assert len(c.identita(imp) + c.elenco()) < 2900
    for f in DATI["funzioni"]:
        assert c._minuscola(f["nome"]) in c.elenco()
    assert "Sei Maverick" in c.per_pilota(imp)


def test_senza_catalogo_non_si_rompe(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "FILE", tmp_path / "manca.json")
    monkeypatch.setitem(c._cache, "mtime", None)
    monkeypatch.setitem(c._cache, "dati", {"versione": "", "gruppi": [], "funzioni": []})
    assert c.rispondi("cosa sai fare") is None and c.elenco() == ""


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
