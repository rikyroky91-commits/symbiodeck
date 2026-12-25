"""Prove per Jarvis "Skydive+": schermo_mcp (passi, annota, presa mouse), guardia, sovrimpressione,
pilota (Claude/Gemini, privacy .jsonl), cervello e principale. python tests/test_jarvis_skydive.py."""
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from PIL import Image as PILImage

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from jarvis import guardia, pilota_live, principale, schermo_mcp, sovrimpressione  # noqa: E402
from jarvis.cervello import Cervello  # noqa: E402
from jarvis.pilota import (  # noqa: E402
    Pilota,
    PilotaClaude,
    PilotaGemini,
    formatta_metriche,
    pulisci_immagini_sessione,
)


# ── schermo_mcp ─────────────────────────────────────────────────────────────

def test_passi_esecuzione_e_stop_al_primo_errore():
    eseguiti_log = []
    esecutori = {
        "clic": lambda p: (eseguiti_log.append(("clic", p["x"], p["y"])), "ok")[1],
        "scrivi": lambda p: (eseguiti_log.append(("scrivi", p["testo"])), "ok")[1],
        "tasti": lambda p: (_ for _ in ()).throw(ValueError("tasto finto rotto")),
    }
    eseguiti, tot, err, presa = schermo_mcp._esegui_passi(
        [
            {"azione": "clic", "x": 10, "y": 20},
            {"azione": "attendi", "ms": 5},
            {"azione": "scrivi", "testo": "ciao"},
        ],
        esecutori,
    )
    assert tot == 3 and len(eseguiti) == 3 and not err and not presa
    assert eseguiti_log == [("clic", 10, 20), ("scrivi", "ciao")]

    eseguiti2, tot2, err2, presa2 = schermo_mcp._esegui_passi(
        [
            {"azione": "clic", "x": 1, "y": 2},
            {"azione": "tasti", "combinazione": "x"},
            {"azione": "scrivi", "testo": "mai eseguito"},
        ],
        esecutori,
    )
    assert tot2 == 3 and len(eseguiti2) == 1 and "passo 2/3" in err2 and not presa2


def test_passi_limiti_e_presa_controllo():
    for bad in ([], "non lista", [{"azione": "clic"}] * (schermo_mcp.MAX_PASSI + 1)):
        try:
            schermo_mcp._esegui_passi(bad, {"clic": lambda p: "ok"})
            raise AssertionError("doveva fallire")
        except ValueError:
            pass

    def _presa():
        raise schermo_mcp.PresaControlloUtente("PRESA_CONTROLLO_UTENTE: mouse spostato")

    eseguiti, tot, err, presa = schermo_mcp._esegui_passi(
        [{"azione": "clic", "x": 1, "y": 1}],
        {"clic": lambda p: "ok"},
        controlla_presa=_presa,
    )
    assert presa is True and len(eseguiti) == 0 and "PRESA_CONTROLLO_UTENTE" in err


def test_presa_mouse_fisico_soglia_finestra_e_azzeramento():
    """Raw Input: contano solo movimenti veri dopo l'inizio del compito, non tremolii né il compito prima."""
    t = [100.0]
    r = schermo_mcp.RilevatorePresa(soglia=35, finestra=0.3, min_eventi=3, orologio=lambda: t[0])
    r.azzera()
    for _ in range(10):                      # sensore che trema: 1 conteggio ogni tanto
        t[0] += 0.5
        r.movimento(1, 0)
    assert not r.presa(), "tremolio isolato: niente stop"
    t[0] += 1
    r.movimento(30, 0)                       # un solo evento grande (salto): servono più eventi
    assert not r.presa()
    for _ in range(4):                       # movimento vero: 4 eventi da 12 in 120 ms
        t[0] += 0.03
        r.movimento(10, 6)
    assert r.presa(), "spostamento vero: stop"
    t[0] += 5
    r.azzera()                               # compito nuovo: il movimento di prima non conta (caso Firefox)
    assert not r.presa()
    t[0] += 1
    r.movimento(0, 0, clic=True)
    assert r.presa(), "un clic del mouse fisico è una presa di controllo"
    r.riferimento_almeno(t[0] + 1)           # compito iniziato dopo il clic (file di Claude Code)
    assert not r.presa()


def test_presa_mouse_senza_azioni_recenti_non_ferma():
    """Jarvis non muove il mouse da più di 12 s (o mai): si riparte da zero, niente stop. Con movimento fisico dopo
    un'azione recente: stop e stato dimenticato."""
    sm = schermo_mcp
    vecchi = (sm.user32, dict(sm._ultima_pos_jarvis), sm._presa, dict(sm._presa_avviata))
    try:
        sm.user32 = object()                 # basta che non sia None: il thread Raw Input non parte
        sm._presa_avviata["fatto"] = True
        sm._presa = sm.RilevatorePresa()
        sm._presa.attivo = True
        sm._ultima_pos_jarvis.update(xy=(10, 10), ts=time.monotonic() - 30)
        for _ in range(5):
            sm._presa.movimento(20, 20)
        sm._controlla_presa_mouse()          # azione vecchia: nessuno stop
        sm._ultima_pos_jarvis.update(xy=(10, 10), ts=time.monotonic())
        sm._controlla_presa_mouse()          # i movimenti di prima dell'azzeramento non contano
        time.sleep(0.05)     # Windows con Python < 3.13: time.monotonic avanza a scatti di ~15 ms
        for _ in range(5):
            sm._presa.movimento(20, 20)
        try:
            sm._controlla_presa_mouse()
            assert False, "doveva fermarsi"
        except sm.PresaControlloUtente:
            pass
        assert sm._ultima_pos_jarvis["xy"] is None
        sm.azzera_presa_mouse()
        assert sm._ultima_pos_jarvis["ts"] == 0.0 and not sm._presa.presa()
    finally:
        sm.user32 = vecchi[0]
        sm._ultima_pos_jarvis.clear(); sm._ultima_pos_jarvis.update(vecchi[1])
        sm._presa = vecchi[2]
        sm._presa_avviata.clear(); sm._presa_avviata.update(vecchi[3])


def test_presa_mouse_attiva_solo_se_raw_input_parte():
    """Se la finestra di Raw Input non si registra, la presa resta sul confronto della posizione del cursore: prima
    diventava attiva comunque e lo stop col mouse spariva senza dirlo."""
    if sys.platform != "win32":      # usa le API di Windows già all'import: qui basta un modulo con `avvia`
        import types
        sys.modules.setdefault("mouse_vero", types.SimpleNamespace(avvia=None))
    import mouse_vero
    sm = schermo_mcp
    vecchi = (sm.user32, sm._presa, dict(sm._presa_avviata), mouse_vero.avvia)
    chiamate = []
    try:
        sm.user32 = object()
        mouse_vero.avvia = lambda *a, **k: chiamate.append(k)   # registrazione mai riuscita: pronto non arriva
        sm._presa = sm.RilevatorePresa()
        sm._presa_avviata["fatto"] = False
        sm._avvia_mouse_fisico()
        assert len(chiamate) == 1 and not sm._presa.attivo, "senza pronto resta il controllo del cursore"
        chiamate[0]["pronto"]()
        assert sm._presa.attivo, "registrazione riuscita: si usa il mouse fisico"
    finally:
        sm.user32, sm._presa = vecchi[0], vecchi[1]
        sm._presa_avviata.clear(); sm._presa_avviata.update(vecchi[2])
        mouse_vero.avvia = vecchi[3]


def test_firme_gdiplus_coprono_ogni_chiamata():
    """Ogni gdiplus.Gdip* della sovrimpressione ha argtypes/restype, con lo stesso numero di argomenti delle chiamate;
    i tipi accettano quello che il codice passa (c_void_p, byref, c_float, DWORD, stringhe, array di punti)."""
    import ast
    import ctypes
    import ctypes.wintypes as wt
    sorgente = Path(sovrimpressione.__file__).read_text(encoding="utf-8")
    chiamate = []
    for nodo in ast.walk(ast.parse(sorgente)):
        if (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute)
                and isinstance(nodo.func.value, ast.Name) and nodo.func.value.id == "gdiplus"):
            chiamate.append((nodo.func.attr, len(nodo.args), nodo.lineno))
    assert len(chiamate) > 40
    for nome, n, riga in chiamate:
        assert nome in sovrimpressione.FIRME_GDIPLUS, f"{nome} (riga {riga}) senza firma"
        attesi = len(sovrimpressione.FIRME_GDIPLUS[nome][0])
        assert n == attesi, f"{nome} riga {riga}: {n} argomenti, la firma ne vuole {attesi}"

    class PF(ctypes.Structure):
        _fields_ = [("X", ctypes.c_float), ("Y", ctypes.c_float)]
    h = ctypes.c_void_p(0x7FF000001234)      # handle a 64 bit
    out = ctypes.c_void_p()
    esempi = {ctypes.c_void_p: [h, ctypes.byref(out), (PF * 4)(), None], ctypes.c_float: [ctypes.c_float(1.5), 2.0],
              ctypes.c_int: [4, -1], wt.DWORD: [wt.DWORD(0xFF39D5FF), 0xFF39D5FF], wt.HDC: [0x7FF000005678],
              ctypes.c_wchar_p: ["Segoe UI ▍"], wt.WORD: [0]}
    for nome, (argomenti, risultato) in sovrimpressione.FIRME_GDIPLUS.items():
        fn = ctypes.CFUNCTYPE(risultato, *argomenti)(lambda *a, r=risultato: 0 if r else None)
        for k in range(2):
            fn(*[esempi[t][min(k, len(esempi[t]) - 1)] for t in argomenti])


def test_clic_su_pulsanti_irreversibili_chiede_conferma():
    """Demo Gmail di Skydive: prima di cliccare «Invia» Jarvis chiede. Pulsanti normali e testi lunghi passano."""
    sm = schermo_mcp
    for e in ("Invia", "Send \u202a(Ctrl-Enter)\u202c", "Elimina", "Delete", "Svuota cestino", "Paga ora", "Acquista",
              "Conferma l'ordine", "Disinstalla", "Formatta…"):
        assert sm.rischio_etichetta(e), e
    for e in ("Annulla", "Salva", "Inviato", "Sender", "Invia a", "Send to", "PayPal", "Format", "",
              "Ti mando il file: please send me the report by Friday, thanks a lot for everything!"):
        assert not sm.rischio_etichetta(e), e
    domande = []
    sm.controlla_clic_rischioso("Salva", chiedi=lambda d: domande.append(d) or False)
    assert not domande, "pulsante normale: nessuna domanda"
    sm.controlla_clic_rischioso("Invia", chiedi=lambda d: domande.append(d) or True)
    assert domande and "Invia" in domande[0]
    try:
        sm.controlla_clic_rischioso("Elimina", chiedi=lambda d: False)
        assert False, "senza conferma il clic non parte"
    except ValueError as e:
        assert "non eseguito" in str(e)
    vecchio = os.environ.get("JARVIS_CONFERME")
    os.environ["JARVIS_CONFERME"] = "mai"
    try:
        sm.controlla_clic_rischioso("Elimina", chiedi=lambda d: False)   # conferme spente: passa
    finally:
        if vecchio is None:
            os.environ.pop("JARVIS_CONFERME", None)
        else:
            os.environ["JARVIS_CONFERME"] = vecchio


def test_nome_al_punto_risale_al_pulsante():
    class C:
        def __init__(self, tipo, nome, padre=None):
            self.ControlTypeName, self.Name, self._p = tipo, nome, padre

        def GetParentControl(self):
            return self._p
    bottone = C("ButtonControl", "Invia", C("PaneControl", "Gmail"))
    testo = C("TextControl", "Invia", bottone)
    auto = SimpleNamespace(ControlFromPoint=lambda x, y: testo)
    assert schermo_mcp._nome_al_punto(auto, 1, 2) == "Invia"
    paragrafo = C("TextControl", "Elimina tutto", C("DocumentControl", "Pagina", C("PaneControl", "x")))
    auto = SimpleNamespace(ControlFromPoint=lambda x, y: paragrafo)
    assert schermo_mcp._nome_al_punto(auto, 1, 2) == "", "testo di una pagina, non un pulsante"


def test_sfera_riceve_il_livello_della_voce_limitato():
    g = sovrimpressione.GestoreSovrimpressione(1, "x")
    mandati = []
    g.invia = mandati.append
    assert g.imposta_livello(0.5, 10.0)
    assert not g.imposta_livello(0.9, 10.02), "al massimo 20 al secondo"
    assert not g.imposta_livello(0.52, 10.2), "cambiamenti sotto 0,05 non si mandano"
    assert g.imposta_livello(0.0, 10.3), "il ritorno a zero sì"
    assert mandati == [{"tipo": "livello", "valore": 0.5}, {"tipo": "livello", "valore": 0.0}]
    st = sovrimpressione.StatoSovrimpressione()
    st.applica({"tipo": "presenza", "attivita": "ascolto"})
    st.applica({"tipo": "livello", "valore": 3})
    assert st.livello == 1.0 and st.presenza == "ascolto", "il livello non cambia lo stato"


def test_live_attesa_dopo_azione_si_adatta_al_modello():
    p = pilota_live.PilotaLive(Path(tempfile.mkdtemp()), {}, 1, "k", "c")
    assert p.attesa_dopo_azione() == pilota_live.ATTESA_DOPO_AZIONE_MIN, "modello rapido: 2,5 s"
    p._risposta_ts = 100.0
    p._segna_reazione(103.2)                  # ci ha messo 3,2 s a decidere il passo dopo
    assert abs(p.attesa_dopo_azione() - 6.4) < 1e-6, "il doppio della reazione più lenta"
    p._segna_reazione(110.0)                  # senza una risposta nuova non si misura
    assert abs(p.attesa_dopo_azione() - 6.4) < 1e-6
    p._risposta_ts, p._reazione_max = 100.0, 0.0
    p._segna_reazione(130.0)
    assert p.attesa_dopo_azione() == pilota_live.ATTESA_DOPO_AZIONE, "al massimo 8 s"


def test_esito_gia_detto_da_live_non_si_ripete():
    """Gemini Live ha detto l'esito con la sua voce: Jarvis chiude il turno senza risintetizzarlo; la voce lo sa."""
    import queue
    import types as _types
    c = Cervello.__new__(Cervello)
    c.log = lambda *a: None
    c.su_errore = lambda e: False
    chiamate = []
    c.di_esito = lambda esito, detto=False: chiamate.append((esito, detto)) or True
    c.voce = SimpleNamespace(chiedi=lambda t: chiamate.append(("voce", t)), occupato=False)
    c._scambi, c._nota_per_voce = [], ""
    c._consegna_esito("pilota", "scrivi ciao", "Ho scritto ciao.", None, gia_detto=True)
    assert chiamate == [("Ho scritto ciao.", True)] and "già sentito" in c._nota_per_voce
    chiamate.clear()
    c._consegna_esito("pilota", "x", "", "rete caduta", gia_detto=True)
    assert chiamate and chiamate[0][0] == "voce", "gli errori li racconta sempre la voce"

    from jarvis.principale import Jarvis
    j = _types.SimpleNamespace(da_dire=queue.Queue(), scarta=False, imp={"esito_diretto": False}, inizio_turno=0,
                               richiesta="", eventi=[])
    j.claude = _types.SimpleNamespace(t_compito=-1.0, lavora_in_sottofondo=lambda: True)
    j.evento = lambda **d: j.eventi.append(d)
    assert Jarvis._di_esito(j, "Fatto, ho scritto ciao.", detto=True)
    assert [j.da_dire.get_nowait() for _ in range(j.da_dire.qsize())] == [None], "solo la fine del turno, niente voce"
    assert not Jarvis._di_esito(j, "Fatto.") , "senza detto vale ancora esito_diretto"


def test_incolla_testi_lunghi_e_rimette_gli_appunti():
    sm = schermo_mcp

    class Appunti:
        def __init__(self, ok, testo):
            self.ok, self.testo, self.scritti = ok, testo, []

        def leggi(self):
            return self.ok, self.testo

        def scrivi(self, testo, escludi=True):
            self.scritti.append((testo, escludi))
            return True
    campo = {"t": "Caro Mario, "}
    a = Appunti(True, "copiato dall'utente")

    def premi():
        campo["t"] += a.scritti[-1][0]
    testo = "ti scrivo per confermare l'appuntamento di domani alle dieci in ufficio."
    esito = sm._incolla_interno(testo, appunti=a, leggi_campo=lambda: campo["t"], premi=premi, attesa=0)
    assert esito and campo["t"].endswith("ufficio.")
    assert a.scritti == [(testo, True), ("copiato dall'utente", False)], "appunti rimessi com'erano"
    img = Appunti(False, None)                  # negli appunti un'immagine: non si toccano
    assert sm._incolla_interno(testo, appunti=img, leggi_campo=lambda: "", premi=lambda: None, attesa=0) is None
    assert img.scritti == []
    fermo = Appunti(True, None)                 # app che rifiuta l'incolla: il campo non cambia
    assert sm._incolla_interno(testo, appunti=fermo, leggi_campo=lambda: "x", premi=lambda: None, attesa=0) is None
    assert fermo.scritti[-1] == (None, False), "appunti vuoti rimessi vuoti"


def test_indice_app_del_menu_start():
    sm = schermo_mcp
    cartella = Path(tempfile.mkdtemp())
    (cartella / "Mozilla Firefox.lnk").write_text("x")
    (cartella / "Google Chrome.lnk").write_text("x")
    (cartella / "Visual Studio Code").mkdir()
    (cartella / "Visual Studio Code" / "Visual Studio Code.lnk").write_text("x")
    (cartella / "Visual Studio Code" / "Uninstall Visual Studio Code.lnk").write_text("x")
    (cartella / "Visual Studio 2022.lnk").write_text("x")
    (cartella / "Spotify.lnk").write_text("x")
    (cartella / "leggimi.txt").write_text("x")
    indice = sm.costruisci_indice_app([str(cartella)])
    assert "mozilla firefox" in indice and not any("uninstall" in k for k in indice) and len(indice) == 5
    assert sm.trova_app("Blocco note", indice) == "notepad.exe", "alias"
    assert sm.trova_app("Spotify", indice).endswith("Spotify.lnk"), "nome esatto"
    assert sm.trova_app("firefox", indice).endswith("Mozilla Firefox.lnk"), "parola intera, una sola app"
    assert sm.trova_app("Spotfy", indice).endswith("Spotify.lnk"), "errore di trascrizione"
    assert sm.trova_app("visual studio", indice) is None, "due app possibili: si cerca con Win"
    assert sm.trova_app("WhatsApp", indice) is None, "app dello Store: si cerca con Win"


def test_sovrimpressione_compatta_con_la_sola_sfera():
    st = sovrimpressione.StatoSovrimpressione()
    assert sovrimpressione.modalita_compatta(st), "a riposo: niente schermo intero"
    st.applica({"tipo": "presenza", "attivita": "parlo"}, ora=1.0)
    assert st.visibile and sovrimpressione.modalita_compatta(st), "solo la sfera: riquadro 460x130"
    st.applica({"tipo": "cursore", "x": 900, "y": 700}, ora=1.0)
    assert not sovrimpressione.modalita_compatta(st), "cursore di Jarvis: schermo intero"
    st.applica({"tipo": "pulisci"}, ora=1.1)
    st.applica({"tipo": "stato", "attivo": True}, ora=1.1)
    assert not sovrimpressione.modalita_compatta(st), "alone del lavoro: schermo intero"
    # la pillola e lo STOP stanno dentro il riquadro sul monitor principale
    x0, y0, x1, y1 = sovrimpressione.rettangolo_tasto_stop(3840)
    hx = (3840 - sovrimpressione.HUD_LARGHEZZA) // 2
    assert hx <= x0 and x1 <= hx + sovrimpressione.HUD_LARGHEZZA and y1 <= sovrimpressione.HUD_ALTEZZA


def test_prova_adesso_dice_cosa_va_e_cosa_no():
    from jarvis.principale import Jarvis
    dette = []
    j = SimpleNamespace(livello=0.0, ultimo_blocco_mic=0.0, imp={"microfono": "pc", "sovrimpressione": False},
                        stato="riposo", prova_voce=lambda: dette.append("voce"))
    esiti = Jarvis.prova_adesso(j, attesa=0)
    assert not esiti["microfono"]["ok"] and "microfono" in esiti["microfono"]["testo"]
    assert not esiti["sfera"]["ok"] and "impostazioni" in esiti["sfera"]["testo"]
    assert "schermo" in esiti and esiti["voce"]["ok"] and dette == ["voce"]
    j.ultimo_blocco_mic = time.time()
    assert Jarvis.prova_adesso(j, attesa=0)["microfono"]["ok"]


def test_rileva_presa_controllo_e_differenza_immagini():
    assert schermo_mcp.rileva_presa_controllo((100, 100), (120, 110)) is False
    assert schermo_mcp.rileva_presa_controllo((100, 100), (220, 100)) is True
    assert schermo_mcp.rileva_presa_controllo(None, (220, 100)) is False

    a = PILImage.new("RGB", (64, 36), (10, 20, 30))
    b = PILImage.new("RGB", (64, 36), (10, 20, 30))
    c = PILImage.new("RGB", (64, 36), (250, 250, 250))
    assert schermo_mcp.differenza_immagini(a, b) == 0.0
    assert schermo_mcp.differenza_immagini(a, c) > 10.0


def test_normalizza_forme_tutti_i_tipi():
    forme = [
        {"tipo": "cerchio", "x": 100, "y": 50, "raggio": 24, "etichetta": "Qui"},
        {"tipo": "riquadro", "x0": 10, "y0": 20, "x1": 60, "y1": 80, "colore": "#FF0000"},
        {"tipo": "freccia", "x0": 10, "y0": 10, "x1": 90, "y1": 90},
        {"tipo": "evidenzia", "x0": 5, "y0": 5, "x1": 50, "y1": 30},
        {"tipo": "testo", "x": 40, "y": 60, "testo": "Nota"},
        {"tipo": "passo", "x": 70, "y": 80, "numero": "2", "etichetta": "Salva"},
    ]
    norm = schermo_mcp.normalizza_forme(forme, lambda x, y: (int(x * 2), int(y * 2)))
    assert len(norm) == 6
    assert norm[0]["x"] == 200 and norm[0]["y"] == 100 and norm[0]["raggio"] == 24
    assert norm[1]["x1"] == 120 and norm[1]["y1"] == 160
    assert norm[5]["tipo"] == "passo" and norm[5]["numero"] == "2"

    try:
        schermo_mcp.normalizza_forme([{"tipo": "esagono", "x": 1, "y": 1}])
        raise AssertionError("doveva rifiutare tipo sconosciuto")
    except ValueError:
        pass


def test_notifica_overlay_udp_loopback():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    sock.settimeout(1.5)
    porta = sock.getsockname()[1]
    vecchia_porta = os.environ.get("JARVIS_OVERLAY_PORTA")
    vecchio_tok = os.environ.get("JARVIS_OVERLAY_TOKEN")
    try:
        os.environ["JARVIS_OVERLAY_PORTA"] = str(porta)
        os.environ["JARVIS_OVERLAY_TOKEN"] = "tok-prova-123"
        schermo_mcp._notifica_overlay({"tipo": "stato", "testo": "Test UDP"})
        raw, _ = sock.recvfrom(4096)
        dec = sovrimpressione.verifica_pacchetto(raw, "tok-prova-123")
        assert dec is not None and dec["testo"] == "Test UDP"
    finally:
        sock.close()
        if vecchia_porta is None:
            os.environ.pop("JARVIS_OVERLAY_PORTA", None)
        else:
            os.environ["JARVIS_OVERLAY_PORTA"] = vecchia_porta
        if vecchio_tok is None:
            os.environ.pop("JARVIS_OVERLAY_TOKEN", None)
        else:
            os.environ["JARVIS_OVERLAY_TOKEN"] = vecchio_tok


# ── guardia ─────────────────────────────────────────────────────────────────

def test_guardia_schermo_passi_tasti_e_lettura():
    # Sequenza sicura consentita in irreversibili, bloccata in sempre
    safe = {"azioni": [{"azione": "clic", "x": 10, "y": 20}, {"azione": "scrivi", "testo": "ciao"}]}
    assert guardia.valuta("mcp__schermo__passi", safe, livello="irreversibili") is None
    assert guardia.valuta("mcp__schermo__passi", safe, livello="sempre") is not None

    # Passi con alt+f4 o comando distruttivo o lista vuota
    bad_key = {"azioni": [{"azione": "clic", "x": 1, "y": 1}, {"azione": "tasti", "combinazione": "Alt + F4"}]}
    assert "passo 2" in (guardia.valuta("mcp__schermo__passi", bad_key, livello="irreversibili") or "")

    bad_cmd = {"azioni": [{"azione": "scrivi", "testo": "Remove-Item -Recurse C:\\test"}]}
    assert "passo 1" in (guardia.valuta("mcp__schermo__passi", bad_cmd, livello="irreversibili") or "")

    assert guardia.valuta("mcp__schermo__passi", {"azioni": []}, livello="irreversibili") is not None
    assert guardia.valuta("mcp__schermo__passi", {"azioni": [{"azione": "clic"}] * 26}, livello="irreversibili") is not None

    # Tasti pericolosi vs sicuri
    assert guardia.valuta("mcp__schermo__tasti", {"combinazione": "Alt + F4"}, livello="irreversibili") is not None
    assert guardia.valuta("mcp__schermo__tasti", {"combinazione": "win+r"}, livello="irreversibili") is not None
    assert guardia.valuta("mcp__schermo__tasti", {"combinazione": "shift+delete"}, livello="irreversibili") is not None
    assert guardia.valuta("mcp__schermo__tasti", {"combinazione": "ctrl+s"}, livello="irreversibili") is None

    # Sola lettura esente anche con livello="sempre"
    for tool in ("annota", "pulisci_annotazioni", "screenshot", "controlli", "finestre", "schermi"):
        assert guardia.valuta(f"mcp__schermo__{tool}", {}, livello="sempre") is None


def test_guardia_controlla_azione_diretta_fail_closed():
    ok, err = guardia.controlla_azione_diretta("mcp__schermo__tasti", {"combinazione": "alt+f4"},
                                               livello="irreversibili", chiedi_fn=None)
    assert ok is False and "Conferma richiesta" in err

    ok2, err2 = guardia.controlla_azione_diretta("mcp__schermo__tasti", {"combinazione": "alt+f4"},
                                                 livello="irreversibili", chiedi_fn=lambda *a, **k: False)
    assert ok2 is False and "rifiutata" in err2

    ok3, err3 = guardia.controlla_azione_diretta("mcp__schermo__tasti", {"combinazione": "alt+f4"},
                                                 livello="irreversibili", chiedi_fn=lambda *a, **k: True)
    assert ok3 is True and err3 == ""


# ── sovrimpressione ─────────────────────────────────────────────────────────

def test_sovrimpressione_pacchetti_freno_e_stato():
    raw = json.dumps({"token": "segreto", "tipo": "stato"}).encode("utf-8")
    assert sovrimpressione.verifica_pacchetto(raw, "segreto")["tipo"] == "stato"
    assert sovrimpressione.verifica_pacchetto(raw, "sbagliato") is None
    assert sovrimpressione.verifica_pacchetto(b"{rotto", "segreto") is None
    assert sovrimpressione.verifica_pacchetto(b"x" * (sovrimpressione.MAX_PACCHETTO + 1), "segreto") is None

    freno = sovrimpressione.RilevatoreFreno(finestra_doppio=0.6, durata_tenuto=1.0)
    assert freno.evento(True, 1.0) is None
    assert freno.evento(False, 1.1) is None
    assert freno.evento(True, 2.0) is None   # distante (>0.6s)
    assert freno.evento(False, 2.1) is None
    assert freno.evento(True, 2.4) == "doppio_esc"

    freno2 = sovrimpressione.RilevatoreFreno(finestra_doppio=0.6, durata_tenuto=1.0)
    assert freno2.evento(True, 10.0) is None
    assert freno2.evento(True, 10.5) is None
    assert freno2.evento(True, 11.1) == "esc_tenuto"

    st = sovrimpressione.StatoSovrimpressione()
    assert st.visibile is True and st.solo_riposo   # a riposo la sfera piccola resta (dal 2026-12-16)
    st.applica({"tipo": "sempre", "valore": False})
    assert st.visibile is False
    st.applica({"tipo": "stato", "attivo": True, "testo": "Apro Chrome", "modalita": "pilota"}, ora=1.0)
    st.applica({"tipo": "cursore", "x": 100, "y": 200, "durata": 0.5}, ora=1.0)
    st.applica({"tipo": "annota", "forme": [{"tipo": "cerchio", "x": 10, "y": 10}], "secondi": 2.0}, ora=1.0)
    assert st.visibile is True
    st.applica({"tipo": "gioco", "attivo": True}, ora=1.2)
    assert st.visibile is False
    st.applica({"tipo": "gioco", "attivo": False}, ora=1.3)
    st.pota(ora=3.5)
    assert st.cursore is None and st.annotazioni == []
    st.applica({"tipo": "presa_controllo"}, ora=4.0)
    assert st.attivo is False and st.avviso is not None


# ── pilota ──────────────────────────────────────────────────────────────────

def test_pilota_claude_comando_e_mcp():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        imp = {"modello_pilota": "haiku", "effort_pilota": "low", "velocita_pilota": "razzo",
               "presa_controllo_mouse": True}
        pc = PilotaClaude(d, imp, 47802, "chiave", d / "jarvis.json")
        pc.imposta_overlay({"JARVIS_OVERLAY_PORTA": "55555", "JARVIS_OVERLAY_TOKEN": "tok"})
        cmd = pc._comando("claude.exe")
        assert "--no-session-persistence" in cmd
        assert "--strict-mcp-config" in cmd
        assert "--tools" in cmd and "" in cmd
        prompt = Path(cmd[cmd.index("--system-prompt-file") + 1]).read_text(encoding="utf-8")
        assert "Sei il pilota di Jarvis" in prompt and "Sei Maverick" in prompt      # pilota.md + consapevolezza.py
        idx_m = cmd.index("--model")
        assert cmd[idx_m + 1] == "haiku"
        mcp = json.loads((d / "mcp-pilota.json").read_text(encoding="utf-8"))
        assert list(mcp["mcpServers"].keys()) == ["schermo"]
        assert mcp["mcpServers"]["schermo"]["env"]["JARVIS_VELOCITA_PILOTA"] == "razzo"
        assert mcp["mcpServers"]["schermo"]["env"]["JARVIS_OVERLAY_PORTA"] == "55555"


def test_pilota_gemini_flusso_guardia_presa_ed_escalation():
    # 1. Flusso multi-step con immagine inline
    img_buf = io.BytesIO()
    PILImage.new("RGB", (20, 20), (0, 128, 255)).save(img_buf, "JPEG")
    finto_jpeg = img_buf.getvalue()

    class _Img:
        def __init__(self, data):
            self.data = data
            self.format = "jpeg"

    class _SchermoFinto:
        def __init__(self):
            self.chiamate = []

        def clic(self, x, y, guarda=True):
            self.chiamate.append(("clic", x, y))
            return [_Img(finto_jpeg), "clic ok"]

        def tasti(self, combinazione, guarda=True):
            self.chiamate.append(("tasti", combinazione))
            return "premuto"

        def screenshot(self, **kw):
            raise schermo_mcp.PresaControlloUtente("PRESA_CONTROLLO_UTENTE: mouse spostato")

    schermo_finto = _SchermoFinto()
    turni_api = [
        {"candidates": [{"content": {"parts": [{"functionCall": {"name": "clic", "args": {"x": 50, "y": 60}}}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "Ho cliccato sul pulsante."}]}}]},
    ]
    corpi_inviati = []

    def finta_api(corpo):
        corpi_inviati.append(json.loads(json.dumps(corpo)))
        return turni_api.pop(0)

    fine_ev = threading.Event()
    risultati = []
    with tempfile.TemporaryDirectory() as tmp:
        pg = PilotaGemini(Path(tmp), {"conferme": "irreversibili"}, 47802, "k", Path(tmp) / "cfg.json",
                          strumenti_mod=schermo_finto, chiama_api=finta_api)
        pg.ascoltatori(lambda t: None, lambda a: None, lambda r, e: (risultati.append((r, e)), fine_ev.set()))
        pg.chiedi("Clicca sul pulsante")
        assert fine_ev.wait(5)
    assert risultati == [("Ho cliccato sul pulsante.", None)]
    assert schermo_finto.chiamate == [("clic", 50, 60)]
    # Nel secondo turno deve esserci l'inlineData dell'immagine restituita dal tool
    parti_u2 = corpi_inviati[1]["contents"][-1]["parts"]
    assert any("inlineData" in p for p in parti_u2)

    # 2. Blocco guardia su alt+f4 + escalation automatica dopo 3 errori consecutivi
    turni_err = [
        {"candidates": [{"content": {"parts": [{"functionCall": {"name": "tasti", "args": {"combinazione": "alt+f4"}}}]}}]},
        {"candidates": [{"content": {"parts": [{"functionCall": {"name": "tasti", "args": {"combinazione": "alt+f4"}}}]}}]},
        {"candidates": [{"content": {"parts": [{"functionCall": {"name": "tasti", "args": {"combinazione": "alt+f4"}}}]}}]},
    ]
    fine_ev2 = threading.Event()
    risultati2 = []
    with tempfile.TemporaryDirectory() as tmp:
        pg2 = PilotaGemini(Path(tmp), {"conferme": "irreversibili"}, 47802, "k", Path(tmp) / "cfg.json",
                           strumenti_mod=schermo_finto, chiama_api=lambda c: turni_err.pop(0))
        pg2._chiedi_conferma_jarvis = lambda *a, **k: False
        pg2.ascoltatori(lambda t: None, lambda a: None, lambda r, e: (risultati2.append((r, e)), fine_ev2.set()))
        pg2.chiedi("Chiudi")
        assert fine_ev2.wait(5)
    assert risultati2[0][0].startswith("[PASSA_ESECUTORE]")
    assert ("tasti", "alt+f4") not in schermo_finto.chiamate

    # 3. Presa controllo utente
    fine_ev3 = threading.Event()
    risultati3 = []
    with tempfile.TemporaryDirectory() as tmp:
        pg3 = PilotaGemini(Path(tmp), {"conferme": "irreversibili"}, 47802, "k", Path(tmp) / "cfg.json",
                           strumenti_mod=schermo_finto,
                           chiama_api=lambda c: {"candidates": [{"content": {"parts": [{"functionCall": {"name": "screenshot", "args": {}}}]}}]})
        pg3.ascoltatori(lambda t: None, lambda a: None, lambda r, e: (risultati3.append((r, e)), fine_ev3.set()))
        pg3.chiedi("Guarda")
        assert fine_ev3.wait(5)
    assert "spostato il mouse" in risultati3[0][0]
    assert "motore=gemini" in pg3.ultime_metriche


def test_pulisci_immagini_sessione_jsonl():
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "sess.jsonl"
        righe = [
            json.dumps({"type": "user", "message": {"content": "ciao"}}),
            json.dumps({
                "type": "user",
                "message": {
                    "content": [
                        {"type": "tool_result", "content": [
                            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "AAAA"}},
                            {"type": "text", "text": "Immagine 1024x576"},
                        ]}
                    ]
                },
            }),
        ]
        p.write_text("\n".join(righe) + "\n", encoding="utf-8")
        tolte = pulisci_immagini_sessione(p)
        assert tolte == 1
        nuovo = p.read_text(encoding="utf-8")
        assert "AAAA" not in nuovo
        assert "[immagine schermo rimossa per privacy]" in nuovo
        assert "Immagine 1024x576" in nuovo
        assert pulisci_immagini_sessione(p) == 0


def test_formatta_metriche():
    m = formatta_metriche("gemini", "razzo", 1.25, 3, 4, "ok")
    assert "[PILOTA_METRICHE]" in m and "motore=gemini" in m and "durata_s=1.25" in m


# ── cervello e principale ───────────────────────────────────────────────────

def test_cervello_instradamento_pilota_escalation_e_stop():
    class _FintoP:
        def __init__(self):
            self.occupato = False
            self.ricevuti = []
            self.interrotto = False

        def chiedi(self, t):
            self.ricevuti.append(t)

        def interrompi(self):
            self.interrotto = True

        def ferma(self):
            pass

    class _FintoE:
        def __init__(self):
            self.occupato = False
            self.ricevuti = []
            self.interrotto = False

        def chiedi(self, t):
            self.ricevuti.append(t)

        def lavora_in_sottofondo(self):
            return False

        def interrompi(self):
            self.interrotto = True

    class _FintoV:
        def __init__(self):
            self.occupato = False
            self.ricevuti = []

        def chiedi(self, t):
            self.ricevuti.append(t)

    c = Cervello.__new__(Cervello)
    c.log = lambda *a: None
    c.imp = {"pilota_attivo": True}
    c.voce = _FintoV()
    c.esec = _FintoE()
    c.pilota = _FintoP()
    c._azione = lambda *a: None
    c.contesto = lambda: ""
    c._ultima_frase = "apri il blocco note"
    c._immagine = ""
    c.azioni = []
    c._azioni_pilota = []
    c.richiesta_lavoro = ""
    c._richiesta_pilota = ""
    c.inizio_lavoro = 0.0
    c._inizio_pilota = 0.0
    c._affidato_nel_turno = False
    c.su_errore = lambda t: False
    c.di_esito = None
    c.su_stato_schermo = None

    c._v_strumento("mcp__jarvis__pilota", {"richiesta": "apri blocco note"})
    assert c._affidato_nel_turno is True
    time.sleep(0.05)
    assert len(c.pilota.ricevuti) == 1

    # Fallback su esec con pilota_attivo=False
    c.imp["pilota_attivo"] = False
    c._v_strumento("mcp__jarvis__pilota", {"richiesta": "fallo comunque"})
    time.sleep(0.05)
    assert len(c.esec.ricevuti) == 1

    # Escalation automatica
    c._p_fine("[PASSA_ESECUTORE] serve PowerShell", None)
    time.sleep(0.05)
    assert len(c.esec.ricevuti) == 2 and "serve PowerShell" in c.esec.ricevuti[1]

    # ferma_lavoro ferma entrambi e lavora_in_sottofondo riflette pilota.occupato
    c.pilota.occupato = True
    assert c.lavora_in_sottofondo() is True
    c.ferma_lavoro()
    assert c.pilota.interrotto is True


def test_principale_chiavi_e_comandi_velocita():
    for k in ("pilota_attivo", "modello_pilota", "gemini_live_modello", "effort_pilota", "velocita_pilota",
              "sovrimpressione", "presa_controllo_mouse", "salva_schermo"):
        assert k in principale.PREDEFINITE, k
    for k in ("modello_pilota", "effort_pilota", "velocita_pilota"):
        assert k in principale.SCELTE, k
    assert "live" in principale.SCELTE["modello_pilota"]
    assert "gemini" in principale.SCELTE["modello_pilota"]
    assert principale._VELOCITA_RAZZO.match("modalità razzo")
    assert principale._VELOCITA_PRUDENTE.match("vai più piano")
    assert principale._VELOCITA_NORMALE.match("velocità normale")


def test_nuove_forme_e_sovrimpressione_v2():
    forme = [
        {"tipo": "tracciato", "punti": [[10, 10], [30, 40], [60, 20]], "spessore": 4, "etichetta": "Forbici"},
        {"tipo": "lista", "x": 50, "y": 60, "titolo": "Orologio", "voci": ["Cerchio", {"testo": "Lancette", "fatto": True}]},
        {"tipo": "fumetto", "x": 20, "y": 30, "testo": "Luke 1", "dimensione": 22},
    ]
    norm = schermo_mcp.normalizza_forme(forme, lambda x, y: (int(x * 2), int(y * 2)))
    assert len(norm) == 3
    assert norm[0]["punti"] == [[20, 20], [60, 80], [120, 40]]
    assert norm[1]["voci"][0] == {"testo": "Cerchio", "fatto": False}
    assert norm[1]["voci"][1] == {"testo": "Lancette", "fatto": True}
    assert norm[2]["dimensione"] == 22

    # Esenzione aggiorna_lista in guardia
    assert guardia.valuta("mcp__schermo__aggiorna_lista", {"indice": 0}, livello="sempre") is None

    # Funzioni pure HUD v2
    r = sovrimpressione.rettangolo_tasto_stop(1920, 0, 0)
    cx, cy = (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
    assert sovrimpressione.punto_in_rettangolo(cx, cy, r) is True
    assert sovrimpressione.punto_in_rettangolo(10, 10, r) is False
    ix, iy = sovrimpressione.interpola_cursore((0, 0), (100, 200), 1.0)
    assert abs(ix - 100.0) < 0.01 and abs(iy - 200.0) < 0.01

    st = sovrimpressione.StatoSovrimpressione()
    st.applica({"tipo": "stato", "attivo": True, "modalita": "live", "stato_jarvis": "parlo", "livello": 0.75}, ora=1.0)
    assert st.colore_corrente() == sovrimpressione.COLORI_STATO["parlo"]
    st.applica({"tipo": "cursore", "x": 100, "y": 100}, ora=1.1)
    st.applica({"tipo": "cursore", "x": 300, "y": 300}, ora=1.2)
    assert st.cursore_prec == (100, 100)
    st.applica({"tipo": "annota", "forme": [norm[1]], "secondi": 10.0}, ora=1.3)
    st.applica({"tipo": "aggiorna_lista", "titolo": "Orologio", "indice": 0, "fatto": True}, ora=1.4)
    assert st.annotazioni[0]["voci"][0]["fatto"] is True


def test_lavagna_v3_pillola_e_aggiorna_per_id():
    norm = schermo_mcp.normalizza_forme(
        [{"tipo": "pillola", "x": 10, "y": 20, "testo": "Luke 1", "id": "punti"},
         {"tipo": "cerchio", "x": 5, "y": 5, "raggio": 3}],
        lambda x, y: (int(x * 2), int(y * 2)))
    assert norm[0] == {"tipo": "pillola", "x": 20, "y": 40, "testo": "Luke 1", "colore": "#39D5FF", "id": "punti"}
    assert "id" not in norm[1]
    assert guardia.valuta("mcp__schermo__aggiorna_annotazione", {"id": "punti"}, livello="sempre") is None
    assert "aggiorna_annotazione" in pilota_live._SOLO_LETTURA

    st = sovrimpressione.StatoSovrimpressione()
    st.applica({"tipo": "annota", "forme": norm, "secondi": 5.0}, ora=1.0)
    st.applica({"tipo": "aggiorna_annotazione", "id": "punti", "testo": "Luke 2", "x": 50, "y": 60,
                "secondi": 30}, ora=2.0)
    a = st.annotazioni[0]
    assert (a["testo"], a["x"], a["y"]) == ("Luke 2", 50, 60) and a["scadenza"] == 32.0
    assert st.annotazioni[1]["scadenza"] == 6.0, "le altre forme restano come sono"
    st.applica({"tipo": "aggiorna_annotazione", "id": "nessuna", "testo": "x"}, ora=2.1)
    assert st.annotazioni[0]["testo"] == "Luke 2"


def test_websocket_client_loopback():
    import base64
    import hashlib
    import struct

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    porta = srv.getsockname()[1]
    ricevuti_srv = []
    pong_ricevuto = threading.Event()

    def _server():
        conn, _ = srv.accept()
        req = b""
        while b"\r\n\r\n" not in req:
            req += conn.recv(4096)
        key = ""
        for ln in req.decode("latin1").split("\r\n"):
            if ln.lower().startswith("sec-websocket-key:"):
                key = ln.split(":", 1)[1].strip()
        acc = base64.b64encode(hashlib.sha1((key + pilota_live._WS_GUID).encode("ascii")).digest()).decode("ascii")
        conn.sendall(
            f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {acc}\r\n\r\n".encode("ascii")
        )
        # Ricevi un frame JSON dal client
        b1, b2 = conn.recv(2)
        n = b2 & 0x7F
        mask = conn.recv(4)
        data = bytearray(conn.recv(n))
        for i in range(n):
            data[i] ^= mask[i % 4]
        ricevuti_srv.append(json.loads(data.decode("utf-8")))

        # Invia Ping al client -> deve rispondere Pong automaticamente
        conn.sendall(struct.pack("!BB", 0x89, 2) + b"hi")
        pb1, pb2 = conn.recv(2)
        pn = pb2 & 0x7F
        pmask = conn.recv(4)
        pdata = bytearray(conn.recv(pn))
        for i in range(pn):
            pdata[i] ^= pmask[i % 4]
        if (pb1 & 0x0F) == 0xA and bytes(pdata) == b"hi":
            pong_ricevuto.set()

        # Invia JSON al client e poi chiudi
        msg = json.dumps({"ok": True}).encode("utf-8")
        conn.sendall(struct.pack("!BB", 0x81, len(msg)) + msg)
        conn.sendall(struct.pack("!BB", 0x88, 0))
        conn.close()
        srv.close()

    t = threading.Thread(target=_server, daemon=True)
    t.start()

    ws = pilota_live.WebSocketClient(f"ws://127.0.0.1:{porta}/ws", headers={"X-Test": "1"})
    ws.invia_json({"ciao": "jarvis"})
    risp = ws.ricevi_json(timeout=2.0)
    assert risp == {"ok": True}
    assert ws.ricevi_json(timeout=2.0) is None
    assert ricevuti_srv == [{"ciao": "jarvis"}]
    assert pong_ricevuto.wait(2.0)


def test_pilota_live_flusso_tool_guardia_bargein_ed_escalation():
    class _FakeWS:
        def __init__(self, coda_in):
            self.inviati = []
            self._coda = list(coda_in)
            self.chiuso = False

        def invia_json(self, obj):
            self.inviati.append(obj)

        def ricevi_json(self, timeout=1.0):
            if not self._coda or self.chiuso:
                time.sleep(0.01)
                return None
            return self._coda.pop(0)

        def chiudi(self):
            self.chiuso = True

    class _SchermoFinto:
        def __init__(self):
            self.clic_fatti = []

        def clic(self, x, y, guarda=True):
            self.clic_fatti.append((x, y))
            return "clic ok"

        def tasti(self, combinazione, guarda=True):
            return "premuto"

    schermo_finto = _SchermoFinto()
    ws_ref = []
    coda_ws = [
        {"setupComplete": {}},
        {"serverContent": {"interrupted": True}},
        {"toolCall": {"functionCalls": [
            {"id": "c1", "name": "clic", "args": {"x": 120, "y": 240}},
            {"id": "c2", "name": "tasti", "args": {"combinazione": "alt+f4"}},
        ]}},
        {"serverContent": {"modelTurn": {"parts": [{"text": "Fatto in diretta."}]}, "turnComplete": True}},
    ]
    fine_ev = threading.Event()
    barge_ev = threading.Event()
    esiti = []

    def _ws_factory():
        w = _FakeWS(coda_ws)
        ws_ref.append(w)
        return w

    with tempfile.TemporaryDirectory() as tmp:
        pl = pilota_live.PilotaLive(
            Path(tmp),
            {"conferme": "irreversibili", "velocita_pilota": "razzo", "coordinate_live": "libere"},
            47802, "chiave", Path(tmp) / "cfg.json",
            ws_factory=_ws_factory,
            strumenti_mod=schermo_finto,
            cattura_fn=lambda: PILImage.new("RGB", (64, 64), (10, 20, 30)),
            solo_testo=True,
        )
        pl._chiedi_conferma_jarvis = lambda *a, **k: False
        pl.ascoltatori(
            lambda t: None,
            lambda a: None,
            lambda r, e: (esiti.append((r, e)), fine_ev.set()),
            interruzione=lambda: barge_ev.set(),
        )
        pl.chiedi("Clicca lì")
        pl.invia_audio_pcm(b"\x00\x01" * 160)
        assert fine_ev.wait(5)

    assert esiti == [("Fatto in diretta.", None)]
    assert barge_ev.is_set()
    assert schermo_finto.clic_fatti == [(120, 240)]
    inviati = ws_ref[0].inviati
    assert "setup" in inviati[0]
    decls = inviati[0]["setup"]["tools"][0]["functionDeclarations"]
    # strumenti bloccanti (un'azione dipende dalla precedente) e niente screenshot (lo schermo è nel flusso)
    assert all("behavior" not in d for d in decls)
    assert "screenshot" not in [d["name"] for d in decls]
    tool_resps = [m for m in inviati if "toolResponse" in m]
    assert len(tool_resps) == 2
    assert "risultato" in tool_resps[0]["toolResponse"]["functionResponses"][0]["response"]
    assert "errore" in tool_resps[1]["toolResponse"]["functionResponses"][0]["response"]
    assert "motore=live" in pl.ultime_metriche

    # Facciata Pilota: live senza chiave Gemini fa fallback automatico su claude
    with tempfile.TemporaryDirectory() as tmp:
        old_g = os.environ.pop("GEMINI_API_KEY", None)
        old_gg = os.environ.pop("GOOGLE_API_KEY", None)
        try:
            p = Pilota(Path(tmp), {"modello_pilota": "live", "privata": True}, 47802, "k", Path(tmp) / "cfg.json")
            assert p.motore == "claude"
        finally:
            if old_g is not None:
                os.environ["GEMINI_API_KEY"] = old_g
            if old_gg is not None:
                os.environ["GOOGLE_API_KEY"] = old_gg


def test_stili_attivita_e_configura_portabile():
    attese = {
        "ascolto": ("#39D5FF", "onda_voce"),
        "pensa": ("#FFB341", "orbita_pensa"),
        "scrive": ("#60A5FA", "battito_scrive"),
        "clicca": ("#39D5FF", "mirino_clicca"),
        "annota": ("#C084FC", "pennello_annota"),
        "parlo": ("#4DFFB8", "equalizzatore_parlo"),
        "conferma": ("#FF5468", "radar_allerta"),
    }
    for att, (col, anim) in attese.items():
        s = sovrimpressione.stile_attivita(att)
        assert s["colore"] == col and s["animazione"] == anim

    st = sovrimpressione.StatoSovrimpressione()
    st.applica({"tipo": "stato", "attivo": True, "attivita": "scrive"}, ora=1.0)
    assert st.colore_corrente() == "#60A5FA" and st.animazione_corrente() == "battito_scrive"
    st.applica({"tipo": "cursore", "x": 10, "y": 20}, ora=1.1)
    assert st.animazione_corrente() == "mirino_clicca"
    st.applica({"tipo": "annota", "forme": [{"tipo": "cerchio", "x": 5, "y": 5}]}, ora=1.2)
    assert st.colore_corrente() == "#C084FC" and st.animazione_corrente() == "pennello_annota"

    # Configura portabile: gemini_chiave NON deve mai finire in jarvis.json
    import configura
    from jarvis import gemini

    with tempfile.TemporaryDirectory() as tmp:
        srv_dir = Path(tmp)
        vecchio_srv = configura.SERVER
        vecchio_file_chiave = gemini.FILE_CHIAVE
        try:
            configura.SERVER = srv_dir
            gemini.FILE_CHIAVE = srv_dir / "jarvis-dati" / "gemini.json"
            r1 = configura.imposta_jarvis({"modello_pilota": "live", "velocita_pilota": "razzo"}, "", 47802, False)
            assert r1["salvate"]["modello_pilota"] == "live"
            r2 = configura.imposta_jarvis({"gemini_chiave": "AIzaTestSegreta123"}, "", 47802, False)
            assert r2["salvate"]["gemini_chiave"] is True
            assert gemini.FILE_CHIAVE.exists()
            jarvis_json = (srv_dir / "jarvis.json").read_text(encoding="utf-8")
            assert "AIzaTestSegreta123" not in jarvis_json
            assert "gemini_chiave" not in jarvis_json
        finally:
            configura.SERVER = vecchio_srv
            gemini.FILE_CHIAVE = vecchio_file_chiave


# ── correzioni del 2026-12-15 (revisione: difetti provati a mano) ──────────────

def _server_ws(copione):
    """Server WebSocket locale. copione(conn, ricevi, invia) parla col client; ritorna la porta."""
    import base64
    import hashlib
    import struct

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)

    def ricevi(conn):
        def esatti(n):
            d = b""
            while len(d) < n:
                c = conn.recv(n - len(d))
                if not c:
                    raise OSError("chiuso")
                d += c
            return d
        b1, b2 = esatti(2)
        n = b2 & 0x7F
        if n == 126:
            (n,) = struct.unpack("!H", esatti(2))
        elif n == 127:
            (n,) = struct.unpack("!Q", esatti(8))
        mask = esatti(4)
        dati = bytes(b ^ mask[i % 4] for i, b in enumerate(esatti(n)))
        return json.loads(dati) if (b1 & 0x0F) == 1 else None

    def invia(conn, obj):
        dati = json.dumps(obj).encode("utf-8")
        if len(dati) < 126:
            conn.sendall(struct.pack("!BB", 0x81, len(dati)) + dati)
        else:
            conn.sendall(struct.pack("!BBH", 0x81, 126, len(dati)) + dati)

    def _accetta():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            req = b""
            while b"\r\n\r\n" not in req:
                req += conn.recv(4096)
            key = [ln.split(":", 1)[1].strip() for ln in req.decode("latin1").split("\r\n")
                   if ln.lower().startswith("sec-websocket-key:")][0]
            acc = base64.b64encode(hashlib.sha1((key + pilota_live._WS_GUID).encode()).digest()).decode()
            conn.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                         f"Sec-WebSocket-Accept: {acc}\r\n\r\n".encode())
            threading.Thread(target=copione, args=(conn, lambda c=conn: ricevi(c), lambda o, c=conn: invia(c, o)),
                             daemon=True).start()

    threading.Thread(target=_accetta, daemon=True).start()
    return srv.getsockname()[1], srv


def _pilota_live_di_prova(tmp, porta, schermo, cattura=None, conteggio=None):
    def _fabbrica():
        if conteggio is not None:
            conteggio.append(1)
        return pilota_live.WebSocketClient(f"ws://127.0.0.1:{porta}/", timeout=5.0)

    return pilota_live.PilotaLive(
        Path(tmp), {"conferme": "irreversibili", "velocita_pilota": "razzo", "coordinate_live": "libere"}, 47802, "k",
        Path(tmp) / "c.json",
        ws_factory=_fabbrica, strumenti_mod=schermo,
        cattura_fn=cattura or (lambda: PILImage.new("RGB", (64, 64), (1, 2, 3))), solo_testo=True)


def test_live_regge_un_modello_lento():
    """Prima: con 1 s di silenzio del modello la sessione finiva con 'PilotaLive: timed out'."""
    def copione(conn, ricevi, invia):
        assert "setup" in ricevi()
        invia({"setupComplete": {}})
        while True:   # fotogrammi e richiesta
            m = ricevi()
            if m and "clientContent" in m:
                break
        time.sleep(2.5)   # il modello "pensa"
        invia({"serverContent": {"modelTurn": {"parts": [{"text": "Fatto."}]}, "turnComplete": True}})
        time.sleep(1)

    porta, srv = _server_ws(copione)
    esiti, fine = [], threading.Event()
    with tempfile.TemporaryDirectory() as tmp:
        pl = _pilota_live_di_prova(tmp, porta, SimpleNamespace())
        pl.ascoltatori(lambda t: None, lambda a: None, lambda r, e: (esiti.append((r, e)), fine.set()))
        pl.chiedi("apri il blocco note")
        assert fine.wait(10)
        pl.ferma()
    srv.close()
    assert esiti == [("Fatto.", None)], esiti


def test_live_coordinate_del_flusso_e_fotogramma_dopo_azione():
    """Prima: il primo clic usava la scala 1.0 (su un 4K finiva 3,75 volte troppo vicino all'angolo), e ogni azione
    aspettava e codificava uno screenshot che Live buttava via."""
    ordine = []

    class _Schermo:
        def __init__(self):
            self.allineata = None
            self.clic_fatti = []

        def allinea_riferimento(self, sinistra, alto, scala, larghezza, altezza, schermo=1, scala_y=None):
            self.allineata = (sinistra, alto, scala, scala_y or scala)

        def clic(self, x, y, guarda=True):
            self.clic_fatti.append((x, y, guarda))
            # coordinate vere con la stessa formula di schermo_mcp._vero
            _s, _a, scala, scala_y = self.allineata
            ordine.append(("clic", round(x / scala), round(y / scala_y)))
            return "clic ok"

    def copione(conn, ricevi, invia):
        assert "setup" in ricevi()
        invia({"setupComplete": {}})
        while True:
            m = ricevi()
            if m and "clientContent" in m:
                break
        invia({"toolCall": {"functionCalls": [{"id": "c1", "name": "clic", "args": {"x": 500, "y": 520}}]}})
        while True:
            m = ricevi()
            if m and "realtimeInput" in m:
                ordine.append(("fotogramma",))
            if m and "toolResponse" in m:
                ordine.append(("risposta",))
                break
        invia({"serverContent": {"modelTurn": {"parts": [{"text": "Cliccato."}]}, "turnComplete": True}})
        time.sleep(1)

    porta, srv = _server_ws(copione)
    schermo = _Schermo()
    fine = threading.Event()
    with tempfile.TemporaryDirectory() as tmp:
        pl = _pilota_live_di_prova(tmp, porta, schermo, cattura=lambda: PILImage.new("RGB", (3840, 2160)))
        pl.ascoltatori(lambda t: None, lambda a: None, lambda r, e: fine.set())
        pl.chiedi("clicca al centro in alto")
        assert fine.wait(10)
        pl.ferma()
    srv.close()
    # coordinate 0-1000 di Gemini (provato dal vivo): (500,520) su un 4K = (1920,1123)
    assert schermo.allineata[2] == 1000 / 3840 and schermo.allineata[3] == 1000 / 2160
    assert schermo.clic_fatti == [(500, 520, False)]          # guarda=False: niente screenshot buttato
    assert ("clic", 1920, 1123) in ordine
    i_clic = ordine.index(("clic", 1920, 1123))
    assert ("fotogramma",) in ordine[i_clic:ordine.index(("risposta",))]   # esito visibile prima della risposta

    # e schermo_mcp vero: dopo allinea_riferimento il punto del fotogramma va nel punto vero dello schermo
    vecchio = dict(schermo_mcp._ultima)
    try:
        schermo_mcp.allinea_riferimento(0, 0, 1024 / 3840, 1024, 576)
        assert schermo_mcp._vero(512, 300) == (1920, 1125)
        schermo_mcp.allinea_riferimento(0, 0, 1000 / 3840, 1000, 1000, 1, scala_y=1000 / 2160)
        assert schermo_mcp._vero(500, 520) == (1920, 1123)
        assert schermo_mcp._zona_ultima() == {"left": 0, "top": 0, "width": 3840, "height": 2160}
        # PilotaGemini (REST): dopo uno screenshot da 1024x576 di un 4K, la scala 0-1000 del modello
        schermo_mcp._ultima.update(sinistra=0, alto=0, scala=1024 / 3840, scala_y=None, larghezza=1024, altezza=576)
        schermo_mcp.usa_scala_modello()
        schermo_mcp.usa_scala_modello()   # idempotente finché non arriva un'immagine nuova
        assert schermo_mcp._vero(500, 520) == (1920, 1123)
        assert schermo_mcp._vero(161, 843) == (618, 1821)
    finally:
        schermo_mcp._ultima.update(vecchio)


def test_live_aspetta_la_continuazione_e_riusa_la_connessione():
    """turnComplete subito dopo un'azione non chiude il compito; il comando dopo riusa la connessione."""
    def copione(conn, ricevi, invia):
        assert "setup" in ricevi()
        invia({"setupComplete": {}})
        for giro in range(2):
            while True:
                m = ricevi()
                if m and "clientContent" in m:
                    break
            if giro == 0:
                invia({"toolCall": {"functionCalls": [{"id": "a", "name": "tasti", "args": {"combinazione": "ctrl+s"}}]}})
                while True:
                    m = ricevi()
                    if m and "toolResponse" in m:
                        break
                invia({"serverContent": {"turnComplete": True}})   # turno chiuso senza dire niente
                time.sleep(0.5)
                invia({"serverContent": {"modelTurn": {"parts": [{"text": "Salvato."}]}, "turnComplete": True}})
            else:
                invia({"serverContent": {"modelTurn": {"parts": [{"text": "Chiuso."}]}, "turnComplete": True}})
        time.sleep(2)

    porta, srv = _server_ws(copione)
    aperture, esiti = [], []
    fine = threading.Event()
    schermo = SimpleNamespace(tasti=lambda combinazione, guarda=True: "premuto")
    with tempfile.TemporaryDirectory() as tmp:
        pl = _pilota_live_di_prova(tmp, porta, schermo, conteggio=aperture)
        pl.ascoltatori(lambda t: None, lambda a: None, lambda r, e: (esiti.append((r, e)), fine.set()))
        pl.chiedi("salva")
        assert fine.wait(10)
        fine.clear()
        pl.chiedi("ora chiudi")
        assert fine.wait(10)
        riusata = pl.riusata
        pl.ferma()
    srv.close()
    assert esiti == [("Salvato.", None), ("Chiuso.", None)], esiti
    assert len(aperture) == 1 and riusata


def test_pilota_senza_chiave_gemini_usa_un_modello_claude_vero():
    """Prima: 'live' (predefinito) senza chiave finiva in 'claude --model live' e il pilota non partiva mai."""
    for scelto in ("live", "gemini"):
        with tempfile.TemporaryDirectory() as tmp:
            p = Pilota(Path(tmp), {"modello_pilota": scelto, "privata": True}, 47802, "k", Path(tmp) / "c.json")
            assert p.motore == "claude"
            cmd = p.claude._comando("claude.exe")
            assert cmd[cmd.index("--model") + 1] == "sonnet"


def test_schemi_gemini_hanno_items_e_tasti_pericolosi_normalizzati():
    from jarvis.pilota import STRUMENTI_PILOTA_GEMINI

    def controlla(schema, dove):
        if isinstance(schema, dict):
            if schema.get("type") == "ARRAY":
                assert "items" in schema, f"ARRAY senza items in {dove}"
            for k, v in schema.items():
                controlla(v, f"{dove}.{k}")
        elif isinstance(schema, list):
            for i, v in enumerate(schema):
                controlla(v, f"{dove}[{i}]")

    controlla(STRUMENTI_PILOTA_GEMINI, "strumenti")
    controlla(pilota_live._dichiarazioni_live(), "live")
    for combo in ("ctrl+alt+delete", "alt+ctrl+del", "delete+shift"):
        assert guardia.valuta("mcp__schermo__tasti", {"combinazione": combo}), combo

    # gemini-3.8-flash non accetta Live: anche se salvato, si usa un modello live vero
    assert pilota_live.modello_live({"gemini_live_modello": "gemini-3.8-flash"}) == "gemini-4-live"
    assert pilota_live.modello_live({"gemini_live_modello": "gemini-3.8-live"}) == "gemini-3.8-live"
    assert pilota_live.modello_live({}) == "gemini-4-live"
    assert principale.PREDEFINITE["gemini_live_modello"] == "gemini-4-live"


def test_live_si_ferma_se_ripete_la_stessa_azione():
    """Provato dal vivo: con uno schermo che non cambia gemini-3.8-live cliccava lo stesso punto all'infinito."""
    def copione(conn, ricevi, invia):
        assert "setup" in ricevi()
        invia({"setupComplete": {}})
        while True:
            m = ricevi()
            if m and "clientContent" in m:
                assert any("inlineData" in p for p in m["clientContent"]["turns"][0]["parts"])   # schermo allegato
                break
        try:
            for i in range(10):
                invia({"toolCall": {"functionCalls": [{"id": f"c{i}", "name": "clic", "args": {"x": 10, "y": 10}}]}})
                while True:
                    m = ricevi()
                    if m and "toolResponse" in m:
                        break
        except OSError:
            pass

    porta, srv = _server_ws(copione)
    clic, esiti, fine = [], [], threading.Event()
    schermo = SimpleNamespace(clic=lambda x, y, guarda=True: clic.append((x, y)) or "ok")
    with tempfile.TemporaryDirectory() as tmp:
        pl = _pilota_live_di_prova(tmp, porta, schermo)
        pl.ascoltatori(lambda t: None, lambda a: None, lambda r, e: (esiti.append((r, e)), fine.set()))
        pl.chiedi("clicca")
        assert fine.wait(10)
        pl.ferma()
    srv.close()
    assert len(clic) == pilota_live.MAX_RIPETIZIONI - 1
    assert esiti[0][0].startswith("[PASSA_ESECUTORE] Ripeto la stessa azione")


def test_sovrimpressione_presenza_mostra_la_sfera_senza_lavoro():
    """Il widget di Jarvis compare quando ascolta, pensa o parla, senza alone/STOP/ganci (attivo resta False)."""
    from jarvis.sovrimpressione import StatoSovrimpressione
    st = StatoSovrimpressione()
    st.sempre = False                 # qui si prova la presenza; la sfera piccola a riposo è in test_senza_tablet
    assert not st.visibile and not st.sfera
    st.applica({"tipo": "presenza", "attivita": "ascolto"})
    assert st.visibile and st.sfera and not st.attivo
    assert st.stile_corrente()["etichetta"] == "IN ASCOLTO"
    st.applica({"tipo": "presenza", "attivita": "pensa"})
    assert st.stile_corrente()["animazione"] == "orbita_pensa"
    st.applica({"tipo": "stato", "attivo": True, "testo": "Apro il Blocco note", "attivita": "clicca"})
    assert st.stile_corrente()["animazione"] == "mirino_clicca", "durante il lavoro vince lo stile del lavoro"
    st.applica({"tipo": "stato", "attivo": False})
    assert st.sfera and st.stile_corrente()["animazione"] == "orbita_pensa"
    st.applica({"tipo": "presenza", "attivita": ""})
    assert not st.visibile and not st.sfera
    st.applica({"tipo": "presenza", "attivita": "inventata"})
    assert not st.visibile


def test_live_registro_azioni_leggibile():
    """Ogni strumento usato dal pilota Live finisce nel log di Jarvis in una riga corta, senza immagini."""
    from jarvis.pilota_live import riga_registro
    r = riga_registro("scrivi", {"testo": "Prova di Jarvis", "guarda": False}, {"risultato": "Scritto."}, 2.34)
    assert r == "  2.3s scrivi(testo='Prova di Jarvis') -> Scritto.", r
    r = riga_registro("clic", {"x": 500, "y": 520}, {"errore": "fuori dallo schermo"}, 0.5)
    assert "ERRORE fuori dallo schermo" in r and "x=500" in r
    lungo = riga_registro("passi", {"azioni": [{"tipo": "scrivi", "testo": "x" * 300}]}, {"risultato": "ok"}, 1)
    assert len(lungo) < 200

def test_scrivi_segnala_i_caratteri_persi():
    """Se il campo attivo si legge e il testo non c'è (tasti persi), scrivi lo dice al modello."""
    from jarvis import schermo_mcp as sm
    assert sm._controlla_scritto("Prova di Jarvis", leggi=lambda: "Prova di Jarvis, tutto ok.") == ""
    msg = sm._controlla_scritto("Prova di Jarvis", leggi=lambda: "Prova i Jarvis")
    assert msg.startswith("ATTENZIONE") and "Prova i Jarvis" in msg
    assert sm._controlla_scritto("Prova", leggi=lambda: None) == "", "campo non leggibile: nessun allarme"
    assert sm._controlla_scritto("riga1\nriga2", leggi=lambda: "x") == "", "testi su più righe non si controllano"

def test_apri_app_nome_sicuro_e_guardia():
    """apri_app accetta nomi di app e pagine ms-settings:, rifiuta percorsi e comandi; la guardia lo controlla."""
    from jarvis import guardia, schermo_mcp as sm
    assert sm._NOME_APP.match("Blocco note") and sm._NOME_APP.match("Microsoft Edge")
    assert sm._PAGINA_IMPOSTAZIONI.match("ms-settings:bluetooth")
    for cattivo in ("C:\\Windows\\system32\\cmd.exe", "cmd /c del x", "powershell -c \"x\"", "a" * 80,
                    "ms-settings:../x"):
        assert not sm._NOME_APP.match(cattivo) and not sm._PAGINA_IMPOSTAZIONI.match(cattivo), cattivo
    try:
        sm._apri_app_interno("cmd /c del x")
        assert False, "doveva rifiutare"
    except ValueError:
        pass
    assert guardia.valuta("mcp__schermo__apri_app", {"nome": "Blocco note"}) is None
    assert guardia.valuta("mcp__schermo__apri_app", {"nome": "format c:"}), "comando pericoloso: conferma"
    passi = {"azioni": [{"azione": "apri_app", "nome": "format c:"}]}
    assert guardia.valuta("mcp__schermo__passi", passi), "anche dentro passi"
    from jarvis.pilota import _decl_schermo
    nomi = {f["name"] for d in _decl_schermo() for f in d["functionDeclarations"]}
    assert "apri_app" in nomi

def test_esito_pronto_salta_la_conferma_e_tiene_quelle_di_altri_turni():
    """Esito di un compito di questo turno: la conferma ancora in coda non si dice; compito di un turno vecchio:
    la risposta in coda resta (es. una domanda nuova mentre l'esecutore lavorava in sottofondo)."""
    import queue, types, time as _t
    import jarvis.principale as P
    from jarvis.principale import Jarvis
    vecchio_log, P.log = P.log, (lambda *a: None)   # niente righe di prova nel jarvis.log vero
    try:
        _prova_frasi_in_coda(queue, types, _t, Jarvis)
    finally:
        P.log = vecchio_log


def _prova_frasi_in_coda(queue, types, _t, Jarvis):

    def finto(t_compito, inizio_turno):
        j = types.SimpleNamespace(da_dire=queue.Queue(), pronte=queue.Queue(), gen_voce=0, scarta=False,
                                  imp={"esito_diretto": True}, inizio_turno=inizio_turno, eventi=[],
                                  richiesta="", memoria=None)
        j.claude = types.SimpleNamespace(t_compito=t_compito, lavora_in_sottofondo=lambda: True)
        j._svuota = Jarvis._svuota
        j._butta_frasi_in_coda = lambda motivo: Jarvis._butta_frasi_in_coda(j, motivo)
        j.evento = lambda **d: j.eventi.append(d)
        j.da_dire.put("Ci provo, scrivo il testo.")
        j.da_dire.put(None)
        return j

    ora = _t.time()
    j = finto(t_compito=ora, inizio_turno=ora - 1)
    assert Jarvis._di_esito(j, "Non ci sono campi di testo in questa pagina.")
    dette = [j.da_dire.get_nowait() for _ in range(j.da_dire.qsize())]
    assert "Ci provo, scrivo il testo." not in dette and dette[0].startswith("Non ci sono campi"), dette
    assert j.gen_voce == 1, "le frasi già sintetizzate della conferma si buttano"

    j = finto(t_compito=ora, inizio_turno=ora - 1)
    j.da_dire = queue.Queue(); j.da_dire.put(None)
    assert Jarvis._di_esito(j, "Fatto.") and j.gen_voce == 0, "solo il segno di fine: niente da buttare"

    j = finto(t_compito=ora - 30, inizio_turno=ora)
    assert Jarvis._di_esito(j, "Fatto.")
    dette = [j.da_dire.get_nowait() for _ in range(j.da_dire.qsize())]
    assert dette[0] == "Ci provo, scrivo il testo.", "compito di un turno vecchio: la risposta nuova resta"


def test_maverick_e_turbo_dritti_al_pilota():
    from jarvis.cervello import corsia_veloce
    for si in ("apri il blocco note", "Jarvis, apri Firefox e scrivi ciao", "clicca su Salva",
               "puoi aprire il blocco note", "chiudila", "vai su impostazioni", "scrivi ciao Marco\n[nota]"):
        assert corsia_veloce(si), si
    for no in ("accendi la luce", "metti musica", "cerca un volo per Roma", "apri il cassetto?",
               "come si apre un file zip", "che ore sono", "", "apri " + "x" * 300, "aprile è il mese"):
        assert not corsia_veloce(no), no
    for si in ("modalità maverick", "attiva maverick", "attiva la modalità maverik", "mavrick"):
        assert principale._MAVERICK_SI.match(si) and not principale._MAVERICK_NO.match(si), si
        assert not principale._TURBO_SI.match(si), si
    for no in ("disattiva la modalità maverick", "maverick spento", "basta maverick"):
        assert principale._MAVERICK_NO.match(no) and not principale._MAVERICK_SI.match(no), no
    for si in ("turbo", "modalità turbo", "attiva il turbo", "maverick turbo", "attiva maverick turbo", "turbo maverick"):
        assert principale._TURBO_SI.match(si) and not principale._TURBO_NO.match(si), si
        assert not principale._MAVERICK_SI.match(si), si
    for no in ("disattiva turbo", "spegni il turbo", "turbo spento", "basta turbo"):
        assert principale._TURBO_NO.match(no) and not principale._TURBO_SI.match(no), no
    assert principale.PREDEFINITE["turbo"] is False, "il turbo si accende solo a scelta dell'utente"
    assert principale.PREDEFINITE["pilota_attivo"] is True, "Maverick è il pilota: acceso di base come prima"

    class _Finto:
        def __init__(self):
            self.occupato, self.ricevuti = False, []

        def chiedi(self, *a):
            self.ricevuti.append(a[0])

    def cervello(imp):
        c = Cervello.__new__(Cervello)
        c.log = lambda *a: None
        c.imp = imp
        c.voce, c.pilota = _Finto(), _Finto()
        c.locale = False
        c.contesto = lambda: ""
        c._azione = c._testo = lambda *a: None
        c.fini = []
        c._fine = lambda r, e: c.fini.append((r, e))
        c._scambi, c._nota_per_voce, c._risposta_voce = [], "", ""
        c._azioni_pilota, c._richiesta_pilota, c._inizio_pilota = [], "", 0.0
        c._affidato_nel_turno = False
        c.su_stato_schermo = None
        return c

    c = cervello({"turbo": True, "pilota_attivo": True})
    c.chiedi("apri il blocco note\n[nota di Ultron]")
    time.sleep(0.05)
    assert c.voce.ricevuti == [] and c.fini == [("Vado.", None)]
    assert len(c.pilota.ricevuti) == 1 and "apri il blocco note" in c.pilota.ricevuti[0]
    assert c._richiesta_pilota == "apri il blocco note" and "turbo" in c._nota_per_voce
    c.chiedi("che tempo fa domani")
    assert len(c.voce.ricevuti) == 1 and "turbo" in c.voce.ricevuti[0], "la voce sa cosa è andato al pilota"

    for imp in ({"turbo": False, "pilota_attivo": True}, {"turbo": True, "pilota_attivo": False},
                {"turbo": True, "pilota_attivo": True, "privata": True}):
        c = cervello(imp)
        c.chiedi("apri il blocco note")
        assert len(c.voce.ricevuti) == 1 and c.pilota.ricevuti == [], imp
    c = cervello({"turbo": True, "pilota_attivo": True})
    c.chiedi("apri questa", b"jpeg", "ritaglio.jpg")
    assert len(c.voce.ricevuti) == 1, "con un ritaglio della bacchetta decide la voce"


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
