"""Ascolto di seguito: voce vicina e contesto (jarvis/chi_parla.py, 2026-12-16). python tests/test_chi_parla.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from jarvis import chi_parla  # noqa: E402


def test_voce_vicina_e_lontana():
    f = Path(tempfile.mkdtemp()) / "voce-utente.json"
    v = chi_parla.VoceUtente(f, margine_db=12)
    assert not v.lontana(-60)                       # senza riferimento non si scarta niente
    v.aggiorna(-22)
    v.aggiorna(-24)
    assert -24 <= v.livello <= -22
    assert not v.lontana(-28)                       # un po' più piano: sei sempre tu
    assert v.lontana(-40)                           # 17 dB sotto: voce lontana della stanza
    # il riferimento si ricorda dopo un riavvio
    assert abs(chi_parla.VoceUtente(f).livello - v.livello) < 0.1
    assert chi_parla.livello_frase([]) is None
    assert chi_parla.livello_frase([-50, -30, -20, -21, -22]) == -21
    assert round(chi_parla.livello_db(0.1)) == -20


def test_contesto():
    chiesti = []

    def modello(risposta):
        def chiedi(sistema, testo):
            chiesti.append(testo)
            return risposta
        return chiedi
    # «Jarvis» nella frase: sì, senza chiedere
    assert chi_parla.per_jarvis("Jarvis salvalo", "Vuoi che lo salvi?", modello("NO"))
    assert chiesti == []
    # la frase della stanza del 2026-12-16
    assert not chi_parla.per_jarvis("Well you got it.", "Vuoi che lo salvi o che aggiunga i numeri?", modello("NO"))
    assert "Vuoi che lo salvi" in chiesti[-1] and "Well you got it." in chiesti[-1]
    assert chi_parla.per_jarvis("sì salvalo sul desktop", "Vuoi che lo salvi?", modello("SÌ"))
    # modello che non risponde o risponde strano: nel dubbio si tiene
    assert chi_parla.per_jarvis("aggiungi i numeri", "", modello(None))
    assert chi_parla.per_jarvis("aggiungi i numeri", "", modello("boh"))
    assert not chi_parla.per_jarvis("", "", modello("SI"))
    assert chi_parla.leggi_si_no("**No.**") is False and chi_parla.leggi_si_no("Si") is True
    # contesto ricco (parlante, finestra attiva, Maverick, ultimi scambi)
    chiesti.clear()
    ctx = {"parlante": "proprietario", "punteggio_voce": 0.88, "finestra": "chrome.exe — Gmail",
           "maverick": "acceso", "ultimi_scambi": ["utente: apri Gmail", "jarvis: Fatto."]}
    assert chi_parla.per_jarvis("inviala pure", "Vuoi che la mandi?", modello("SI"), contesto=ctx)
    assert "chrome.exe — Gmail" in chiesti[-1] and "proprietario (0.88)" in chiesti[-1]


def test_impronta_voce_distingue_voci():
    import numpy as np
    sr = 16000
    t = np.arange(int(sr * 1.2), dtype=np.float32) / sr
    # Voce 1: 120 Hz con armoniche basse enfatizzate
    v1 = (0.5 * np.sin(2 * np.pi * 120 * t) + 0.35 * np.sin(2 * np.pi * 240 * t)
          + 0.15 * np.sin(2 * np.pi * 360 * t)) * 0.4
    # Voce 2: 265 Hz con armoniche alte enfatizzate (timbro e pitch diversi)
    v2 = (0.2 * np.sin(2 * np.pi * 265 * t) + 0.4 * np.sin(2 * np.pi * 1060 * t)
          + 0.4 * np.sin(2 * np.pi * 2120 * t)) * 0.4
    f = Path(tempfile.mkdtemp()) / "impronta-voce.json"
    imp = chi_parla.ImprontaVoce(f)
    # senza profili salvati non blocca mai
    ok0, _, _ = imp.stessa_voce((v2 * 32767).astype(np.int16))
    assert ok0 is True
    assert imp.aggiorna((v1 * 32767).astype(np.int16), "proprietario") is True
    ok1, chi1, s1 = imp.stessa_voce((v1 * 32767).astype(np.int16), soglia=0.58)
    ok2, _chi2, s2 = imp.stessa_voce((v2 * 32767).astype(np.int16), soglia=0.58)
    assert ok1 is True and chi1 == "proprietario" and s1 > 0.85
    assert ok2 is False and s2 < 0.58
    # persistenza su disco
    imp2 = chi_parla.ImprontaVoce(f)
    ok1b, _, _ = imp2.stessa_voce((v1 * 32767).astype(np.int16), soglia=0.58)
    assert ok1b is True


def test_esecutore_sa_cose_maverick_e_canali():
    from jarvis import cervello
    md = (Path(__file__).resolve().parent.parent / "server" / "jarvis" / "esecutore.md").read_text(encoding="utf-8")
    assert "Cos'è Maverick" in md and "escalation_maverick" in md
    c = cervello.Cervello.__new__(cervello.Cervello)
    c.imp = {"pilota_attivo": True, "turbo": True}
    c._ultima_frase, c._immagine, c._scritto = "apri file", "", False
    c.contesto = lambda: ""
    c.pilota = object()
    chiamate = []
    c._affida_pilota = lambda t: chiamate.append(("pilota", t))
    c._affida = lambda t, **k: chiamate.append(("esec", t))
    out = c._testo_compito("apri file", canale="escalation_maverick", azioni_maverick=["clic 100,200"])
    assert "Canale=escalation_maverick" in out and "Maverick=acceso" in out and "Turbo=acceso" in out
    assert "[Azioni già eseguite da Maverick: clic 100,200]" in out
    c.affida_scritto("apri Blocco note", destinazione="maverick")
    assert chiamate == [("pilota", "apri Blocco note")]


def test_campo_scrivi_cronologia():
    from jarvis import campo_scrivi
    f = Path(tempfile.mkdtemp()) / "cronologia.json"
    for i in range(12):
        campo_scrivi._salva_cronologia(f"cmd {i}", f)
    campo_scrivi._salva_cronologia("cmd 5", f)   # deduplica
    voci = campo_scrivi._leggi_cronologia(f)
    assert len(voci) == 10 and voci[-1] == "cmd 5" and voci.count("cmd 5") == 1


def test_lavagna_v4_e_connessione_lenta():
    from jarvis import schermo_mcp, sovrimpressione
    forme = schermo_mcp.normalizza_forme([
        {"tipo": "pillola", "id": "p1", "x": 200, "y": 300, "testo": "3. Cc3",
         "sottotitolo": "Difende e4", "sfondo": "#000000", "colore_testo": "#00FF41", "dimensione": 18},
        {"tipo": "frecce_gruppo", "x": 500, "y": 200, "testo": "Pedoni", "colore": "#35C8FF",
         "bersagli": [[100, 400], [200, 400]]},
    ], converti_xy=lambda x, y: (int(x), int(y)))
    assert forme[0]["sfondo"] == "#000000" and forme[0]["colore_testo"] == "#00FF41"
    assert forme[0]["sottotitolo"] == "Difende e4" and forme[0]["dimensione"] == 18
    assert forme[1]["tipo"] == "frecce_gruppo" and len(forme[1]["bersagli"]) == 2
    st = sovrimpressione.StatoSovrimpressione()
    st.applica({"tipo": "stato", "attivo": True})
    st.applica({"tipo": "lenta", "attivo": True})
    assert st.lenta is True
    st.applica({"tipo": "annota", "forme": forme, "pulisci": True})
    st.applica({"tipo": "aggiorna_annotazione", "id": "p1", "sfondo": "#E53935", "colore_testo": "#FFFFFF"})
    assert st.annotazioni[0]["sfondo"] == "#E53935" and st.annotazioni[0]["colore_testo"] == "#FFFFFF"
    st.applica({"tipo": "stato", "attivo": False})
    assert st.lenta is False


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
