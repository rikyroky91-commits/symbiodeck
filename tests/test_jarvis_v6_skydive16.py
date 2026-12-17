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


# ---------------------------------------------------------------- revisione della v6 (2026-12-17)
def test_freno_ferma_la_sequenza_di_tasti_a_meta():
    from jarvis import schermo_mcp

    premuti = []

    def finto_tasto(c, durata_ms=0):
        premuti.append(c)
        if len(premuti) == 2:
            schermo_mcp.frena()   # doppio Esc / STOP mentre la sequenza suona
        return "ok"

    with patch.object(schermo_mcp, "_tasti_interno", side_effect=finto_tasto):
        try:
            schermo_mcp._sequenza_tasti_interno(["q", "w", "e", "r", "t"])
            raise AssertionError("doveva fermarsi col freno")
        except schermo_mcp.FrenoUtente as e:
            assert "PRESA_CONTROLLO_UTENTE" in str(e)   # chi chiama lo tratta come una presa di controllo
    assert premuti == ["q", "w"]


def test_freno_da_file_ferma_la_raffica_e_rilascia_il_tasto():
    import os
    import tempfile
    from jarvis import schermo_mcp

    eventi = []
    with tempfile.TemporaryDirectory() as cartella:
        freno = Path(cartella) / "freno-schermo"
        freno.write_text("", encoding="utf-8")
        os.utime(freno, (0, 0))   # freno vecchio: non deve fermare niente

        def evento(fl, *a):
            eventi.append(fl)
            if len(eventi) == 6:   # Jarvis (altro processo) tocca il file quando ferma il lavoro
                os.utime(freno, None)

        fake_u32 = SimpleNamespace(mouse_event=evento)
        with patch.dict(os.environ, {"JARVIS_FRENO": str(freno)}), \
             patch.object(schermo_mcp, "user32", fake_u32), \
             patch.object(schermo_mcp, "_controlla_presa_mouse"), \
             patch.object(schermo_mcp, "_sposta"), \
             patch.object(schermo_mcp, "_notifica_overlay"), \
             patch.object(schermo_mcp, "impronta_punto", return_value=("", "", 0)), \
             patch.object(schermo_mcp.solo_app, "controlla_punto"):
            try:
                schermo_mcp._raffica_clic_interno(500, 500, conteggio=200, intervallo_ms=15)
                raise AssertionError("doveva fermarsi col freno")
            except schermo_mcp.FrenoUtente:
                pass
    assert 6 <= len(eventi) < 400
    assert eventi.count(0x0002) == eventi.count(0x0004)   # nessun clic lasciato a metà


def test_tasto_tenuto_si_molla_subito_col_freno():
    import threading
    import time
    from jarvis import schermo_mcp

    inviati = []
    fake_u32 = SimpleNamespace(MapVirtualKeyW=lambda vk, t: 0)
    with patch.object(schermo_mcp, "user32", fake_u32), \
         patch.object(schermo_mcp, "_invia", side_effect=lambda vk, sc, fl: inviati.append((vk, fl))), \
         patch.object(schermo_mcp, "_controlla_presa_mouse"):
        threading.Timer(0.15, schermo_mcp.frena).start()
        t0 = time.monotonic()
        try:
            schermo_mcp._premi([0x44], durata_ms=3000)
            raise AssertionError("doveva fermarsi col freno")
        except schermo_mcp.FrenoUtente:
            pass
        assert time.monotonic() - t0 < 1.0
    assert inviati == [(0x44, 0), (0x44, 0x0002)]   # premuto e poi rilasciato


def test_pulsante_sconosciuto_non_diventa_un_clic_sinistro_senza_controlli():
    from jarvis import schermo_mcp

    eventi = []
    fake_u32 = SimpleNamespace(mouse_event=lambda fl, *a: eventi.append(fl))
    with patch.object(schermo_mcp, "user32", fake_u32), \
         patch.object(schermo_mcp, "_controlla_presa_mouse"), \
         patch.object(schermo_mcp, "_sposta"), \
         patch.object(schermo_mcp, "_notifica_overlay"), \
         patch.object(schermo_mcp.solo_app, "controlla_punto"):
        for chiama in (lambda: schermo_mcp._raffica_clic_interno(10, 10, conteggio=3, pulsante="left"),
                       lambda: schermo_mcp._clic_interno(10, 10, pulsante="Left"),
                       lambda: schermo_mcp._trascina_percorso_interno([[1, 1], [2, 2]], pulsante="boh")):
            try:
                chiama()
                raise AssertionError("doveva rifiutare il pulsante")
            except ValueError as e:
                assert "pulsante sconosciuto" in str(e)
    assert eventi == []


def test_passi_conosce_le_azioni_nuove_e_il_freno():
    from jarvis import pilota, schermo_mcp

    fatti = []
    with patch.object(schermo_mcp, "_controlla_presa_mouse"), \
         patch.object(schermo_mcp, "_notifica_overlay"), \
         patch.object(schermo_mcp, "_risposta_con_guarda", side_effect=lambda e, g: e), \
         patch.object(schermo_mcp, "_raffica_clic_interno",
                      side_effect=lambda *a: fatti.append(("raffica", a)) or "raffica"), \
         patch.object(schermo_mcp, "_trascina_percorso_interno",
                      side_effect=lambda *a: fatti.append(("percorso", a)) or "percorso"), \
         patch.object(schermo_mcp, "_sequenza_tasti_interno",
                      side_effect=lambda *a: fatti.append(("sequenza", a)) or "sequenza"), \
         patch.object(schermo_mcp, "_tasti_interno",
                      side_effect=lambda c, durata_ms=0: fatti.append(("tasti", c, durata_ms)) or "tasti"):
        out = schermo_mcp.passi([
            {"azione": "raffica_clic", "x": 5, "y": 6, "conteggio": 7},
            {"azione": "trascina_percorso", "punti": [[1, 2], [3, 4]]},
            {"azione": "sequenza_tasti", "passi": ["q", "w"]},
            {"azione": "tasti", "combinazione": "d", "durata_ms": 400},
        ], guarda=False)
        assert out.startswith("Eseguiti 4/4"), out
        assert ("tasti", "d", 400) in fatti
        assert fatti[0] == ("raffica", (5, 6, 7, 30, "sinistro"))

        # attesa lunga dentro passi: il freno la interrompe e passi risponde come a una presa di controllo
        import threading
        threading.Timer(0.1, schermo_mcp.frena).start()
        try:
            schermo_mcp.passi([{"azione": "attendi", "ms": 5000}, {"azione": "tasti", "combinazione": "x"}],
                              guarda=False)
            raise AssertionError("doveva fermarsi col freno")
        except schermo_mcp.PresaControlloUtente as e:
            assert "Eseguiti 0/2" in str(e)

    # lo schema per Gemini descrive le azioni nuove dentro passi
    decl = {f["name"]: f for f in pilota.STRUMENTI_PILOTA_GEMINI[0]["functionDeclarations"]}
    passo = decl["passi"]["parameters"]["properties"]["azioni"]["items"]["properties"]
    assert "raffica_clic" in passo["azione"]["description"] and "sequenza_tasti" in passo["azione"]["description"]
    assert {"punti", "passi", "durata_ms", "conteggio"} <= set(passo)


def test_stop_di_jarvis_tira_il_freno_delle_azioni_lunghe():
    import tempfile
    import threading
    import time
    from jarvis import pilota, pilota_live
    from jarvis.esecutore import Esecutore

    # Claude Code (server MCP in un altro processo): interrompi() tocca il file passato in JARVIS_FRENO
    with tempfile.TemporaryDirectory() as cartella:
        e = Esecutore.__new__(Esecutore)
        e.dati, e._blocco, e.proc, e.occupato = Path(cartella), threading.Lock(), None, False
        prima = time.time() - 1
        e.interrompi()
        assert e.file_freno.exists() and e.file_freno.stat().st_mtime >= prima
        env = pilota._env_schermo({}, {}, freno=e.file_freno)
        assert env["JARVIS_FRENO"] == str(e.file_freno)

    # piloti nello stesso processo: frena() del modulo schermo
    frenate = []
    finto = SimpleNamespace(frena=lambda: frenate.append(1))
    live = pilota_live.PilotaLive.__new__(pilota_live.PilotaLive)
    live._ferma_ev, live._setup_ev = threading.Event(), threading.Event()
    live._stream, live._ws, live._ws_scaduta, live.occupato = None, None, False, True
    live._strumenti_mod = finto
    live.ferma()
    gem = pilota.PilotaGemini.__new__(pilota.PilotaGemini)
    gem._ferma_ev, gem._strumenti_mod, gem.occupato = threading.Event(), finto, True
    gem.interrompi()
    assert frenate == [1, 1]


if __name__ == "__main__":
    test_fatti = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in test_fatti:
        fn()
        print(f"OK {fn.__name__}")
    print(f"TUTTI I {len(test_fatti)} TEST V6 SUPERATI")
