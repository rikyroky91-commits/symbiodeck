"""Zone e maschere della sentinella (dal 2026-12-11, idea da Frigate): validazione e riporto sulla griglia del
sensore come fa il tablet (Sentinella.java preparaZone, stessi conti). Senza Windows: python tests/test_sentinella_zone.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import sentinella  # noqa: E402

QUADRATO = [[0.0, 0.0], [0.5, 0.0], [0.5, 0.5], [0.0, 0.5]]   # quarto in alto a sinistra della foto dritta


def test_zone_valide_e_tagliate():
    z = sentinella.zone_valide([{"tipo": "ignora", "punti": [[-1, 0], [0.5, 0], [0.5, 2], [0, 0.5]]}])
    assert z[0]["punti"][0] == [0.0, 0.0] and z[0]["punti"][2] == [0.5, 1.0]


def test_zone_sbagliate():
    for zone in ([{"tipo": "boh", "punti": QUADRATO}], [{"tipo": "ignora", "punti": QUADRATO[:2]}],
                 [{"tipo": "ignora", "punti": [["a", 1]] * 3}], [{"tipo": "allarme", "punti": QUADRATO}] * 9,
                 [{"tipo": "ignora", "punti": [[0, 0], [0.01, 0], [0, 0.01]]}], "zone"):
        try:
            sentinella.zone_valide(zone)
            assert False, zone
        except ValueError:
            pass


def test_correggi_accetta_le_zone():
    imp = sentinella.correggi({"zone": [{"tipo": "allarme", "punti": QUADRATO}]}, dict(sentinella.PREDEFINITE))
    assert imp["zone"][0]["tipo"] == "allarme"
    assert sentinella.impostazioni({"sentinella": imp})["zone"] == imp["zone"]
    assert sentinella.impostazioni({})["zone"] == []


def test_dentro():
    assert sentinella.dentro((0.25, 0.25), QUADRATO) and not sentinella.dentro((0.75, 0.25), QUADRATO)


def test_griglia_con_la_rotazione_della_foto():
    zone = sentinella.zone_valide([{"tipo": "ignora", "punti": QUADRATO}])
    # senza rotazione: il quarto in alto a sinistra del sensore
    ig, al = sentinella.griglia_zone(zone, 0)
    assert al is None and ig[0] and not ig[63] and sum(ig) == 32 * 24
    # foto ruotata di 90° in senso orario: l'alto a sinistra della foto è il basso a sinistra del sensore
    ig, _ = sentinella.griglia_zone(zone, 90)
    assert ig[47 * 64] and not ig[0] and sum(ig) == 32 * 24
    ig, _ = sentinella.griglia_zone(zone, 180)
    assert ig[47 * 64 + 63] and not ig[0]
    ig, _ = sentinella.griglia_zone(zone, 270)
    assert ig[63] and not ig[0]


def test_zone_allarme():
    zone = sentinella.zone_valide([{"tipo": "allarme", "punti": QUADRATO},
                                   {"tipo": "ignora", "punti": [[0.6, 0.6], [1, 0.6], [1, 1], [0.6, 1]]}])
    ig, al = sentinella.griglia_zone(zone, 0)
    assert al is not None and al[0] and not al[-1] and ig[-1]


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
