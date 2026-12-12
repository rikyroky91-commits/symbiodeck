"""Proposte dalle abitudini (server/abitudini.py, dal 2026-12-11): sequenze ripetute in giorni diversi diventano una
proposta di scorciatoia. Senza Windows: python tests/test_abitudini.py"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import abitudini  # noqa: E402

TMP = Path(__file__).resolve().parent / "_tmp_abitudini"
GIORNO = 86400


class Orologio:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def _sera(a, o, giorno, passi, distanza=30):
    o.t = 1_800_000_000.0 + giorno * GIORNO + 20 * 3600
    for p in passi:
        a.registra(p)
        o.t += distanza


def test_tre_sere_diventano_una_proposta():
    o = Orologio()
    a = abitudini.Abitudini(adesso=o)
    for g in range(3):
        _sera(a, o, g, ["apri:Steam", "alexa:spegni le luci", "apri:Discord"])
    p = a.proposte()
    assert len(p) == 1 and p[0]["passi"] == ["apri:Steam", "alexa:spegni le luci", "apri:Discord"]
    assert p[0]["giorni"] == 3 and p[0]["testo"] == "apri:Steam; alexa:spegni le luci; apri:Discord"
    assert "Steam" in p[0]["nome"]


def test_due_giorni_non_bastano_e_neanche_tre_volte_lo_stesso_giorno():
    o = Orologio()
    a = abitudini.Abitudini(adesso=o)
    for g in (0, 0, 0, 1):
        _sera(a, o, g, ["apri:Steam", "apri:Discord"])
    assert a.proposte() == []


def test_azioni_lontane_non_fanno_una_catena():
    o = Orologio()
    a = abitudini.Abitudini(adesso=o)
    for g in range(4):
        _sera(a, o, g, ["apri:Steam", "apri:Discord"], distanza=600)   # 10 minuti tra l'una e l'altra
    assert a.proposte() == []


def test_gia_scorciatoia_o_rifiutata_non_si_ripropone():
    o = Orologio()
    a = abitudini.Abitudini(adesso=o)
    for g in range(3):
        _sera(a, o, g, ["apri:Steam", "apri:Discord"])
    assert a.proposte(["apri:steam;  apri:Discord"]) == []
    a.rifiuta("apri:Steam; apri:Discord")
    assert a.proposte() == []


def test_vecchie_di_due_settimane_non_contano():
    o = Orologio()
    a = abitudini.Abitudini(adesso=o)
    for g in range(3):
        _sera(a, o, g, ["apri:Steam", "apri:Discord"])
    o.t += 20 * GIORNO
    assert a.proposte() == []


def test_tocchi_ripetuti_contano_una_volta():
    o = Orologio()
    a = abitudini.Abitudini(adesso=o)
    for g in range(3):
        _sera(a, o, g, ["apri:Steam", "apri:Steam", "apri:Discord"])
    assert a.proposte()[0]["passi"] == ["apri:Steam", "apri:Discord"]


def test_salvate_e_ricaricate():
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    o = Orologio()
    a = abitudini.Abitudini(TMP / "abitudini.json", adesso=o)
    for g in range(3):
        _sera(a, o, g, ["apri:Steam", "alexa:accendi la tv"])
    a.rifiuta("apri:Steam; apri:Discord")
    b = abitudini.Abitudini(TMP / "abitudini.json", adesso=o)
    assert b.proposte()[0]["passi"] == ["apri:Steam", "alexa:accendi la tv"]
    assert b.rifiutate == ["apri:steam; apri:discord"]
    (TMP / "abitudini.json").write_text("non json", encoding="utf-8")
    assert abitudini.Abitudini(TMP / "abitudini.json", adesso=o).azioni == []    # file rotto: si riparte
    shutil.rmtree(TMP, ignore_errors=True)


def test_passi_strani_ignorati():
    a = abitudini.Abitudini()
    a.registra("")
    a.registra("apri:A; apri:B")         # una sequenza intera non è un tocco
    assert a.azioni == []


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
