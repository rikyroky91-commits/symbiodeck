"""Giochi di Playnite nel catalogo del pannello (giochi_playnite, dal 2026-12-11). Su Windows:
python tests/test_playnite.py (pannello.py usa le API di Windows)."""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import pannello  # noqa: E402

TMP = Path(__file__).resolve().parent / "_tmp_playnite"


def test_giochi_playnite():
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    f = TMP / "playnite-giochi.json"
    f.write_text(json.dumps([
        {"id": "0b5d9b52-6a3c-4a1e-9b51-2f4c9c3f1a11", "nome": "Hades", "fonte": "Epic", "icona": "C:\\x.png"},
        {"id": "1b5d9b52-6a3c-4a1e-9b51-2f4c9c3f1a11", "nome": "Portal 2", "fonte": "Steam"},
        {"id": "non-un-guid", "nome": "Strano", "fonte": "GOG"},
        {"id": "2b5d9b52-6a3c-4a1e-9b51-2f4c9c3f1a11", "nome": "", "fonte": "GOG"}]), encoding="utf-8")
    g = pannello.giochi_playnite(f)
    assert [x["nome"] for x in g] == ["Hades"]
    assert g[0]["target"] == "playnite://playnite/start/0b5d9b52-6a3c-4a1e-9b51-2f4c9c3f1a11"
    # un gioco solo: ConvertTo-Json di PowerShell 5 può scrivere un oggetto invece di un elenco
    f.write_text(json.dumps({"id": "0b5d9b52-6a3c-4a1e-9b51-2f4c9c3f1a11", "nome": "Hades", "fonte": "Epic"}),
                 encoding="utf-8-sig")
    assert len(pannello.giochi_playnite(f)) == 1
    assert pannello.giochi_playnite(TMP / "manca.json") == []
    assert pannello.target_valido_pc(g[0]["target"]) == g[0]["target"]
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    test_giochi_playnite()
    print("ok test_giochi_playnite")
