"""Prove per il PC senza tablet e con il solo Claude Code dell'app Claude (2026-12-16): Jarvis trova il claude.exe
che l'app porta con sé, non eredita le variabili della sessione di Claude da cui parte, e senza tablet usa microfono e
casse del PC senza salvarlo (al primo tablet torna al tablet). python tests/test_senza_tablet.py."""
import json
import os
import sys
import tempfile
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from jarvis import esecutore, principale  # noqa: E402


def test_claude_dell_app_desktop_il_piu_nuovo():
    if os.name != "nt":
        return      # l'app Claude con il suo claude.exe c'è solo su Windows
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "Claude-Data" / "claude_abc123" / "claude-code"
        for versione in ("2.1.99", "2.1.347", "2.1.345"):
            exe = base / versione / "e269f208" / "claude.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"x")
        prima = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = d
        try:
            trovato = esecutore.claude_app_desktop()
            assert trovato and "2.1.347" in trovato, trovato
            assert esecutore.claude_valido(trovato)                     # si può anche scegliere a mano
        finally:
            os.environ["LOCALAPPDATA"] = prima or ""
    with tempfile.TemporaryDirectory() as d:
        os.environ["LOCALAPPDATA"] = d
        try:
            assert esecutore.claude_app_desktop() is None               # app Claude non installata
        finally:
            os.environ["LOCALAPPDATA"] = prima or ""


def test_niente_variabili_della_sessione_di_claude():
    dentro = {"PATH": "x", "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CODE_ENTRYPOINT": "desktop",
              "ANTHROPIC_BASE_URL": "http://127.0.0.1:1/proxy", "CLAUDE_AGENT_SDK_VERSION": "1",
              "CLAUDE_CODE_OAUTH_TOKEN": "t", "CLAUDE_CONFIG_DIR": "c"}
    pulito = esecutore.ambiente_senza_sessione(dentro)
    assert pulito == {"PATH": "x", "CLAUDE_CODE_OAUTH_TOKEN": "t", "CLAUDE_CONFIG_DIR": "c"}
    fuori = {"PATH": "x", "ANTHROPIC_BASE_URL": "http://mio-server", "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "8"}
    assert esecutore.ambiente_senza_sessione(fuori) == fuori           # scelte dell'utente: restano


def test_sessione_senza_registro_si_ricomincia():
    with tempfile.TemporaryDirectory() as d:
        e = esecutore.Esecutore.__new__(esecutore.Esecutore)
        e.file_sessione = Path(d) / "sessione.txt"
        e.file_sessione.write_text("7dfde8ed-finta", encoding="utf-8")
        e.sessione, e.imp = "7dfde8ed-finta", {}
        e.registro = lambda: Path(d) / "non-c-e.jsonl"
        avviati = []
        e._comando = lambda exe: avviati.append(e.sessione) or (_ for _ in ()).throw(RuntimeError("basta così"))
        vecchio = esecutore.trova_claude
        esecutore.trova_claude = lambda s="": "claude"
        try:
            e._avvia()
        except RuntimeError:
            pass
        finally:
            esecutore.trova_claude = vecchio
        assert avviati == [None] and not e.file_sessione.exists()     # niente --resume di una sessione che non c'è


def _cartella(abbinato, jarvis=None):
    d = Path(tempfile.mkdtemp())
    (d / "config.json").write_text(json.dumps({"token": "t", "abbinato": abbinato}), encoding="utf-8")
    if jarvis is not None:
        (d / "jarvis.json").write_text(json.dumps(jarvis), encoding="utf-8")
    principale.CONFIG_PANNELLO, principale.CONFIG = d / "config.json", d / "jarvis.json"
    return d


def test_senza_tablet_microfono_e_casse_del_pc_non_salvati():
    vecchi = principale.CONFIG_PANNELLO, principale.CONFIG
    try:
        d = _cartella(False)
        imp = principale.carica_impostazioni()
        principale.audio_senza_tablet(imp)
        assert imp["microfono"] == "pc" and imp["casse"] == "pc"
        principale.salva_impostazioni(imp)
        salvate = json.loads((d / "jarvis.json").read_text(encoding="utf-8"))
        assert "microfono" not in salvate and "casse" not in salvate   # la scelta automatica non resta

        _cartella(False, {"microfono": "tablet"})                       # scelto a mano: vince
        imp = principale.carica_impostazioni()
        principale.audio_senza_tablet(imp)
        assert imp["microfono"] == "tablet" and imp["casse"] == "pc"

        _cartella(True)                                                 # c'è un tablet: come sempre
        imp = principale.carica_impostazioni()
        principale.audio_senza_tablet(imp)
        assert imp["microfono"] == "tablet" and imp["casse"] == "tablet" and not principale.AUDIO_AUTOMATICO
    finally:
        principale.CONFIG_PANNELLO, principale.CONFIG = vecchi
        principale.AUDIO_AUTOMATICO.clear()


def test_al_primo_tablet_si_torna_al_tablet():
    vecchi = principale.CONFIG_PANNELLO, principale.CONFIG
    try:
        d = _cartella(False)
        j = types.SimpleNamespace(imp=principale.carica_impostazioni(), applicato=0, eventi=[])
        principale.audio_senza_tablet(j.imp)
        j._applica = lambda: setattr(j, "applicato", j.applicato + 1)
        j.evento = lambda **e: j.eventi.append(e)
        j.impostazioni_pubbliche = lambda: {}
        (d / "config.json").write_text(json.dumps({"token": "t", "abbinato": True}), encoding="utf-8")
        t0 = time.time()
        principale.Jarvis._aspetta_tablet(j, ogni=0.01)
        assert time.time() - t0 < 2
        assert j.imp["microfono"] == "tablet" and j.imp["casse"] == "tablet" and j.applicato == 1
    finally:
        principale.CONFIG_PANNELLO, principale.CONFIG = vecchi
        principale.AUDIO_AUTOMATICO.clear()


def test_configurazione_solo_gemini_e_senza_tablet():
    import configura
    voci = {}

    def controlli(imp_j, abbinato):
        configura.impostazioni_jarvis = lambda: imp_j
        configura.trova_claude = lambda: None
        r = configura.controlli({"abbinato": abbinato}, ambiente={})
        return {v["id"]: v for v in r["jarvis"]}
    originali = configura.impostazioni_jarvis, configura.trova_claude
    try:
        voci = controlli({"modello_voce": "gemini", "modello_pilota": "live"}, False)
        assert voci["claude"]["ok"] is None and voci["accesso"]["ok"] is None      # facoltativo, non «manca»
        assert voci["audio"]["microfono"] == "pc" and "microfono: PC" in voci["audio"]["dettaglio"]
        voci = controlli({"modello_voce": "haiku", "modello_pilota": "live"}, True)
        assert voci["claude"]["ok"] is False and voci["audio"]["microfono"] == "tablet"
    finally:
        configura.impostazioni_jarvis, configura.trova_claude = originali


def test_git_bash_installato_solo_per_l_utente():
    """Git in %LOCALAPPDATA%/Programs/Git: Claude Code da solo non lo trova e blocca ogni strumento (hook)."""
    if os.name != "nt":
        return
    d = Path(tempfile.mkdtemp())
    bash = d / "Programs" / "Git" / "bin" / "bash.exe"
    bash.parent.mkdir(parents=True)
    bash.write_bytes(b"")
    env = {"LOCALAPPDATA": str(d), "ProgramFiles": str(d / "PF"), "PATH": ""}
    assert esecutore.trova_git_bash(env) == str(bash)
    if os.name == "nt":
        assert esecutore.con_git_bash(dict(env))["CLAUDE_CODE_GIT_BASH_PATH"] == str(bash)
    # già indicato dall'utente: resta il suo
    assert esecutore.con_git_bash(dict(env, CLAUDE_CODE_GIT_BASH_PATH="x"))["CLAUDE_CODE_GIT_BASH_PATH"] == "x"
    assert esecutore.trova_git_bash({"PATH": ""}) is None


def test_menu_della_sfera():
    from jarvis import sovrimpressione as s
    st = s.StatoSovrimpressione()
    w = 1920
    sfera = s.rettangolo_sfera(w)
    cx, cy = (sfera[0] + sfera[2]) // 2, (sfera[1] + sfera[3]) // 2
    # a riposo c'è la pillola compatta «Controlla PC»: si afferra ovunque sulla pillola, non fuori
    assert st.solo_riposo
    assert s.clic_hud(st, cx, cy, w) == ("menu", True)
    assert s.clic_hud(st, cx + 60, cy, w) == ("menu", True)
    assert s.clic_hud(st, cx + 120, cy, w) == (None, False)
    # spenta (sfera_sempre=False): il clic passa
    st.applica({"tipo": "sempre", "valore": False}, ora=0.0)
    assert not st.visibile and s.clic_hud(st, cx, cy, w) == (None, False)
    st.applica({"tipo": "presenza", "attivita": "ascolto"}, ora=0.0)
    assert not st.solo_riposo
    assert s.clic_hud(st, cx, cy, w) == ("menu", True)
    assert s.clic_hud(st, 10, 500, w) == (None, False)          # altrove non si prende niente
    st.apri_menu(ora=0.0)
    assert [i for i, _ in st.menu] == ["pausa", "apri", "chiudi"]
    voci = s.rettangoli_menu(w, len(st.menu))
    x0, y0, x1, y1 = voci[-1]
    assert s.clic_hud(st, (x0 + x1) // 2, (y0 + y1) // 2, w) == ("chiudi", True)
    assert s.clic_hud(st, cx, cy, w) == ("chiudi_menu", True)    # di nuovo sulla sfera: si chiude
    assert s.clic_hud(st, 10, 500, w) == ("chiudi_menu", False)  # fuori: si chiude e il clic passa
    st.pota(ora=s.MENU_DURATA + 1)
    assert st.menu is None                                       # si chiude da solo
    # mentre lavora: «Ferma» in cima; in pausa: «Riprendi»
    st.applica({"tipo": "stato", "attivo": True}, ora=0.0)
    st.applica({"tipo": "pausa", "valore": True}, ora=0.0)
    st.apri_menu(ora=0.0)
    assert [i for i, _ in st.menu] == ["ferma", "riprendi", "apri", "chiudi"]
    # le voci stanno nel riquadro della sfera? no: il menu esce dal riquadro, quindi niente modalità compatta
    assert not s.modalita_compatta(st)


def test_chiudi_dal_menu_e_riapri_con_symbiodeck():
    if os.name != "nt":
        return      # pannello.py usa le API di Windows già all'import
    import app_desktop
    import pannello
    d = Path(tempfile.mkdtemp())
    f = d / "jarvis-dati" / "chiuso-dall-utente"
    f.parent.mkdir()
    vecchi = app_desktop.JARVIS_CHIUSO, pannello.QUI
    try:
        app_desktop.JARVIS_CHIUSO, pannello.QUI = f, d
        f.write_text("x")
        assert pannello.jarvis_chiuso_dall_utente()
        aperti = []
        app_desktop.apri = lambda scheda="": aperti.append(scheda)
        app_desktop.main([])
        assert aperti == [""] and not f.exists() and not pannello.jarvis_chiuso_dall_utente()
    finally:
        app_desktop.JARVIS_CHIUSO, pannello.QUI = vecchi


def test_il_pannello_parte_con_il_python_dell_app():
    """Il collegamento usa pythonw del venv: il pannello (e Jarvis) devono ripartire con il python.exe accanto,
    non con quello del PATH che non ha le librerie (portatile, 2026-12-16)."""
    import app_desktop
    d = Path(tempfile.mkdtemp())
    (d / "pythonw.exe").write_bytes(b"")
    (d / "python.exe").write_bytes(b"")
    assert app_desktop.python_console(str(d / "pythonw.exe")) == str(d / "python.exe")
    assert app_desktop.python_console(str(d / "altro" / "py.exe")) == str(d / "altro" / "py.exe")


def test_sfera_spostata_e_campo_per_scrivere():
    from jarvis import sovrimpressione as s
    w, schermo = 1920, (0, 0, 1920, 1200)
    st = s.StatoSovrimpressione()
    st.fondo = 1200
    # trascinata a destra e in basso: si clicca dov'è ora, non più al centro
    st.spostamento = s.limita_spostamento(600, 500, w, schermo)
    assert st.spostamento == (600, 500)
    r = s.rettangolo_sfera(w, *st.spostamento)
    cx, cy = (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
    assert (cx, cy) == (1560, 538)
    assert s.clic_hud(st, cx, cy, w) == ("menu", True)
    assert s.clic_hud(st, 960, 38, w) == (None, False)
    # non esce dallo schermo (ma può avvicinarsi a tutti i bordi e angoli)
    assert s.limita_spostamento(5000, -900, w, schermo) == (1920 - 96 - 960, 20 - 38)
    # menu con il campo: prima il campo, poi le voci; il clic nel campo passa alla finestrella
    st.apri_menu(ora=0.0)
    st.campo = True
    n = len(st.menu)
    campo = s.rettangolo_campo(w, n, *st.spostamento, st.fondo)
    voci = s.rettangoli_menu(w, n, *st.spostamento, True, st.fondo)
    assert campo[3] < voci[0][1]
    assert s.clic_hud(st, (campo[0] + campo[2]) // 2, (campo[1] + campo[3]) // 2, w) == (None, False)
    assert s.clic_hud(st, (voci[0][0] + voci[0][2]) // 2, (voci[0][1] + voci[0][3]) // 2, w)[0] == "pausa"
    # in fondo allo schermo il menu si apre sopra la sfera
    st.spostamento = s.limita_spostamento(0, 2000, w, schermo)
    campo = s.rettangolo_campo(w, n, *st.spostamento, st.fondo)
    voci = s.rettangoli_menu(w, n, *st.spostamento, True, st.fondo)
    assert voci[-1][3] <= 1200 and voci[-1][3] < 38 + st.spostamento[1]
    # la posizione si ricorda
    f = Path(tempfile.mkdtemp()) / "sfera.json"
    s.salva_spostamento(f, 12, 34)
    assert s.carica_spostamento(f) == (12, 34)
    assert s.carica_spostamento(f.with_name("manca.json")) == (0, 0)


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
