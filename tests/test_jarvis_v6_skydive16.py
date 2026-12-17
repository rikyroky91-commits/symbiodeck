"""Test per le capacità Maverick v6 (raffica clic, percorsi curvi, tasti tenuti/sequenze, sottotitoli live, modalità autonoma).

Eseguibile direttamente senza pytest:
    PYTHONPATH=server python tests/test_jarvis_v6_skydive16.py
"""
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "server"
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))


def test_raffica_clic_veloce_e_presa_controllo():
    from jarvis import schermo_mcp

    eventi = []
    fake_u32 = SimpleNamespace(mouse_event=lambda fl, *a: eventi.append(fl))
    with patch.object(schermo_mcp, "user32", fake_u32), \
         patch.object(schermo_mcp, "_controlla_presa_mouse"), \
         patch.object(schermo_mcp, "_sposta"), \
         patch.object(schermo_mcp, "_notifica_overlay"), \
         patch.object(schermo_mcp, "impronta_punto", return_value=("", "", 0)), \
         patch.object(schermo_mcp.solo_app, "controlla_punto"):
        esito = schermo_mcp._raffica_clic_interno(500, 500, conteggio=10, intervallo_ms=15)
    assert "raffica di 10 clic" in esito and "clic/s" in esito
    assert len(eventi) == 20  # 10 down + 10 up


def test_trascina_percorso_curvo_rilascia_sempre_il_tasto():
    from jarvis import schermo_mcp

    eventi = []
    spostati = []
    fake_u32 = SimpleNamespace(mouse_event=lambda fl, *a: eventi.append(fl))
    chiamate = {"n": 0}

    def finta_presa():
        chiamate["n"] += 1
        if chiamate["n"] >= 4:
            raise schermo_mcp.PresaControlloUtente("PRESA_CONTROLLO_UTENTE")

    with patch.object(schermo_mcp, "user32", fake_u32), \
         patch.object(schermo_mcp, "_controlla_presa_mouse", side_effect=finta_presa), \
         patch.object(schermo_mcp, "_sposta", side_effect=lambda x, y, attesa=0: spostati.append((x, y))), \
         patch.object(schermo_mcp, "_notifica_overlay"), \
         patch.object(schermo_mcp.solo_app, "controlla_punto"):
        try:
            schermo_mcp._trascina_percorso_interno([[100, 100], [200, 150], [300, 100]], durata_ms=60)
            raise AssertionError("doveva fermarsi su presa controllo")
        except schermo_mcp.PresaControlloUtente:
            pass
    # Anche in caso di eccezione, il tasto sinistro (0x0002 -> 0x0004) deve essere rilasciato
    assert eventi[0] == 0x0002 and eventi[-1] == 0x0004


def test_sequenza_tasti_e_blocco_sicurezza():
    from jarvis import guardia, schermo_mcp

    # Combinazione vietata dentro una sequenza viene bloccata prima di iniziare
    try:
        schermo_mcp._sequenza_tasti_interno(["q", "win+l", "e"])
        raise AssertionError("doveva bloccare win+l")
    except ValueError as e:
        assert "sicurezza" in str(e)

    # Guardia blocca anche alt+f4 dentro sequenza_tasti
    assert guardia.valuta("mcp__schermo__sequenza_tasti", {"passi": ["q", "alt+f4"]}) is not None
    assert guardia.valuta("mcp__schermo__sequenza_tasti", {"passi": ["q", "w", "e"]}) is None

    # Esecuzione pulita di sequenza piano QWERTY
    premuti = []
    with patch.object(schermo_mcp, "_tasti_interno", side_effect=lambda c, durata_ms=0: premuti.append((c, durata_ms)) or "ok"):
        out = schermo_mcp._sequenza_tasti_interno([
            "q",
            {"tasti": "e", "durata_ms": 50, "pausa_ms": 0},
            ["t", 0, 30],
        ])
    assert "3 tasti" in out
    assert premuti == [("q", 0), ("e", 50), ("t", 30)]


def test_sottotitoli_live_e_badge_latenza_hud():
    from jarvis import guardia, sovrimpressione as s

    assert guardia.valuta("mcp__schermo__sottotitolo", {"testo": "Ciao!", "lingua": "IT"}) is None

    st = s.StatoSovrimpressione()
    assert s.modalita_compatta(st) is True
    st.applica({"tipo": "sottotitolo", "testo": "Benvenuto in diretta!", "lingua": "ZH -> IT", "secondi": 5.0}, ora=10.0)
    assert st.sottotitolo is not None and st.sottotitolo["lingua"] == "ZH -> IT"
    assert st.solo_riposo is False and st.visibile is True
    assert s.modalita_compatta(st) is False

    st.applica({"tipo": "stato", "attivo": True, "latenza_s": 1.3}, ora=11.0)
    assert st.latenza_s == 1.3

    st.pota(ora=16.0)
    assert st.sottotitolo is None


def test_modalita_autonoma_e_descrizioni_trame():
    from jarvis import pilota_live, trame

    assert pilota_live._e_compito_autonomo("gioca tu a 2048 per me") is True
    assert pilota_live._e_compito_autonomo("fai la gara wikipedia fino a OpenAI") is True
    assert pilota_live._e_compito_autonomo("traduci dal vivo quello che dicono") is True
    assert pilota_live._e_compito_autonomo("apri il blocco note") is False

    assert "Raffica" in trame.descrivi_azione("mcp__schermo__raffica_clic", {"x": 10, "y": 20, "conteggio": 50})
    assert "percorso" in trame.descrivi_azione("mcp__schermo__trascina_percorso", {"punti": [[1, 1], [2, 2]]})
    assert "sequenza" in trame.descrivi_azione("mcp__schermo__sequenza_tasti", {"passi": ["q", "e"]})
    assert "Sottotitolo" in trame.descrivi_azione("mcp__schermo__sottotitolo", {"testo": "Hello"})


if __name__ == "__main__":
    test_fatti = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in test_fatti:
        fn()
        print(f"OK {fn.__name__}")
    print(f"TUTTI I {len(test_fatti)} TEST V6 SUPERATI")
