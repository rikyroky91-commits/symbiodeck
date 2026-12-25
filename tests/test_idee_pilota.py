"""Prove per le idee del 2026-12-16 sul pilota (fonte: progetto MIT walidboulanouar, vedi LEGGIMI): conferma dal testo
del dialogo, trova nel pilota Live, comandi istantanei, note per app, tolleranza assistiva, orologi, privata a
finestra singola, pilota Gemini in streaming e profili dei modelli. python tests/test_idee_pilota.py."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from jarvis import pilota_live, rischio, trova  # noqa: E402


# ── 1. conferma dal testo del dialogo, invisibili e sosia ──────────────────────

def test_rischio_etichetta_e_sosia():
    assert rischio.rischio_etichetta("Invia") == "invia"
    assert rischio.rischio_etichetta("Salva") is None
    # «а» cirillica e spazio a larghezza zero dentro la parola: prima passavano
    assert rischio.rischio_etichetta("Pаga") == "paga"
    assert rischio.rischio_etichetta("Eli​mina") == "elimina"
    assert rischio.rischio_etichetta("Non salvare") == "non salvare"
    assert rischio.rischio_etichetta("x" * 70 + " invia") is None      # un paragrafo non è un pulsante


def test_rischio_dialogo():
    dialogo = "Elimina file · Eliminare definitivamente 5 file? L'operazione non potrà essere annullata."
    assert rischio.rischio_dialogo("OK", dialogo)
    assert rischio.rischio_dialogo("Sì", dialogo)
    assert rischio.rischio_dialogo("Annulla", dialogo) is None          # torna indietro
    assert rischio.rischio_dialogo("No", dialogo) is None
    assert rischio.rischio_dialogo("OK", "Aggiornamento completato.") is None
    assert rischio.rischio_dialogo("OK", "") is None
    # «Annulla abbonamento» non torna indietro: chiede già per il nome
    assert rischio.motivo_conferma("Annulla abbonamento", "")
    assert "nel dialogo" in rischio.motivo_conferma("OK", dialogo)
    assert rischio.motivo_conferma("Continua", "Vuoi chiudere? Le modifiche non salvate andranno perse")
    assert rischio.motivo_conferma("Apri", "Scegli un file") is None


def test_schermo_chiede_per_il_dialogo():
    from jarvis import schermo_mcp as sm
    domande = []
    sm.controlla_clic_rischioso("OK", chiedi=lambda d: domande.append(d) or True,
                                dialogo="Svuotare il cestino? Gli elementi verranno eliminati definitivamente.")
    assert domande and "OK" in domande[0]
    try:
        sm.controlla_clic_rischioso("Sì", chiedi=lambda d: False, dialogo="Eliminare definitivamente?")
        raise AssertionError("doveva fermarsi")
    except ValueError as e:
        assert "non l'ha confermato" in str(e)
    domande.clear()
    sm.controlla_clic_rischioso("Annulla", chiedi=lambda d: domande.append(d) or True,
                                dialogo="Eliminare definitivamente?")
    assert domande == []


# ── 2. trova nel pilota Live ───────────────────────────────────────────────

def _candidati():
    C = trova.Candidato
    return [
        C("Indietro", "ButtonControl", 20, 20),
        C("Cerca", "EditControl", 500, 40, 300, 20),
        C("Cerca", "ButtonControl", 700, 40),
        C("Risultato uno", "HyperlinkControl", 300, 200),
        C("Risultato due", "HyperlinkControl", 300, 260),
        C("Invia messaggio", "ButtonControl", 900, 700),
    ]


def test_trova_scegli_ruolo_nome_e_ordinale():
    c = _candidati()
    assert trova.scegli("il campo di ricerca", c).tipo == "EditControl"      # ruolo «campo», nome «ricerca»≈«Cerca»?
    assert trova.scegli("il pulsante Cerca", c).tipo == "ButtonControl"
    assert trova.scegli("il secondo risultato", c).nome == "Risultato due"
    assert trova.scegli("l'ultimo link", c).nome == "Risultato due"
    assert trova.scegli("Invia", c).nome == "Invia messaggio"
    assert trova.scegli("«Indietro»", c).nome == "Indietro"
    assert trova.scegli("il pulsante Elimina", c) is None
    assert trova.scegli("quello", c) is None


def test_trova_scala_riferimenti_e_riquadro():
    geo = {"sinistra": 0, "alto": 0, "larghezza_vera": 2000, "altezza_vera": 1000}
    assert trova.in_scala_modello(trova.Candidato("x", "ButtonControl", 1000, 250), geo) == (500, 250)
    assert trova.in_scala_modello(trova.Candidato("x", "ButtonControl", 3000, 250), geo) is None
    rif = [(500, 250, "x")]
    assert trova.vicino_a_riferimento(510, 240, rif)
    assert not trova.vicino_a_riferimento(560, 250, rif)
    assert trova.punti_grezzi("clic", {"x": 1, "y": 2}) == [(1, 2)]
    assert trova.punti_grezzi("passi", {"azioni": [{"azione": "scrivi", "testo": "a"},
                                                   {"azione": "trascina", "x0": 1, "y0": 2, "x1": 3, "y1": 4}]}) \
        == [(1, 2), (3, 4)]
    assert trova.punti_grezzi("scorri", {"x": 1, "y": 2}) == []
    assert trova.leggi_riquadro('{"trovato": true, "box_2d": [100, 200, 140, 300]}') == (250, 120)
    assert trova.leggi_riquadro('```json\n{"trovato": false}\n```') is None
    assert trova.leggi_riquadro("boh") is None


class _SchermoFinto:
    def __init__(self):
        self.fatti = []

    def clic(self, x, y, pulsante="sinistro", doppio=False, guarda=True):
        self.fatti.append(("clic", x, y, doppio))
        return "clic ok"

    def scrivi(self, testo, guarda=True):
        self.fatti.append(("scrivi", testo))
        return "scritto"

    def scorri(self, x, y, scatti=-3, guarda=True):
        self.fatti.append(("scorri", x, y))
        return "scorso"


class _StreamFinto:
    geometria = {"sinistra": 0, "alto": 0, "scala": 1.0, "larghezza": 1000, "altezza": 1000,
                 "larghezza_vera": 1000, "altezza_vera": 1000}

    def fotogramma(self):
        return b"jpeg"

    def invia_dopo_azione(self):
        pass


def _live(imp=None, candidati=None, gemini_trova=None):
    schermo = _SchermoFinto()
    pl = pilota_live.PilotaLive(Path(tempfile.mkdtemp()), dict(imp or {"conferme": "mai"}), 1, "k", "c",
                                strumenti_mod=schermo, candidati_uia=lambda: list(candidati or []),
                                trova_gemini=gemini_trova)
    pl._stream = _StreamFinto()
    pl._t0 = 1.0
    return pl, schermo


def test_live_trova_e_agisce_e_rifiuta_le_coordinate_a_occhio():
    pl, schermo = _live(candidati=_candidati())
    # coordinate a occhio: rifiutate senza toccare lo schermo
    assert pl._esegui_tool_call("c1", "clic", {"x": 300, "y": 260})
    assert schermo.fatti == [] and "a occhio" in pl.registro[-1]
    # trova con azione: un solo strumento, clic nel punto giusto
    assert pl._esegui_tool_call("c2", "trova", {"descrizione": "il secondo risultato", "azione": "clic"})
    assert schermo.fatti == [("clic", 300, 260, False)]
    # ora un clic vicino a quel punto passa
    assert pl._esegui_tool_call("c3", "clic", {"x": 305, "y": 255})
    assert schermo.fatti[-1] == ("clic", 305, 255, False)
    # scorrere non ha limiti
    assert pl._esegui_tool_call("c4", "scorri", {"x": 10, "y": 10})
    # trascinare nemmeno (disegnare in Paint: «disegna un orologio», 2026-12-16)
    schermo.trascina = lambda x0, y0, x1, y1, guarda=True: schermo.fatti.append(("trascina", x0, y0, x1, y1)) or "ok"
    assert pl._esegui_tool_call("c4b", "trascina", {"x0": 450, "y0": 200, "x1": 650, "y1": 400})
    assert schermo.fatti[-1] == ("trascina", 450, 200, 650, 400)
    # il verbo coniugato dal modello («cliccato») vale come clic
    assert pl._esegui_tool_call("c4c", "trova", {"descrizione": "il secondo risultato", "azione": "cliccato"})
    assert schermo.fatti[-1] == ("clic", 300, 260, False)
    # scrivi in un campo
    assert pl._esegui_tool_call("c5", "trova", {"descrizione": "il campo Cerca", "azione": "scrivi", "testo": "ciao"})
    assert schermo.fatti[-2:] == [("clic", 500, 40, False), ("scrivi", "ciao")]


def test_live_trova_usa_gemini_e_dopo_un_fallimento_libera_le_coordinate():
    chieste = []
    pl, schermo = _live(candidati=[], gemini_trova=lambda d, j, imp: chieste.append(d) or (420, 610))
    assert pl._esegui_tool_call("c1", "trova", {"descrizione": "la stella gialla", "azione": "doppio_clic"})
    assert chieste == ["la stella gialla"] and schermo.fatti == [("clic", 420, 610, True)]
    pl2, schermo2 = _live(candidati=[], gemini_trova=lambda d, j, imp: None)
    pl2._esegui_tool_call("c1", "trova", {"descrizione": "boh"})
    assert pl2._esegui_tool_call("c2", "clic", {"x": 1, "y": 2})      # trova ha fallito: coordinate libere
    assert schermo2.fatti == [("clic", 1, 2, False)]
    # impostazione «libere»: nessun controllo
    pl3, schermo3 = _live({"conferme": "mai", "coordinate_live": "libere"})
    pl3._esegui_tool_call("c1", "clic", {"x": 7, "y": 8})
    assert schermo3.fatti == [("clic", 7, 8, False)]
    decls = pilota_live._dichiarazioni_live()[0]["functionDeclarations"]
    assert "trova" in [d["name"] for d in decls]
    assert "Niente coordinate a occhio" in pl._messaggio_setup()["setup"]["systemInstruction"]["parts"][0]["text"]


# ── 3. comandi istantanei ──────────────────────────────────────────────────

def test_istantanei_grammatica():
    from jarvis import istantanei as ist
    c = ist.capisci
    assert c("Scorri giù") == [("scorri", {"scatti": -ist.SCATTI})]
    assert c("Jarvis, scorri su di un po'") == [("scorri", {"scatti": ist.SCATTI_POCO})]
    assert c("sali") == [("scorri", {"scatti": ist.SCATTI})]
    assert c("scendi di 3") == [("scorri", {"scatti": -3})]
    assert c("scorri giù di due pagine") == [("tasti", {"combinazione": "pgdn"})] * 2
    assert c("pagina su") == [("tasti", {"combinazione": "pgup"})]
    assert c("torna su") == [("scorri", {"scatti": ist.SCATTI})]
    assert c("vai su youtube") == [("apri_url", {"url": "https://www.youtube.com/"})]   # sito conosciuto (siti.py)
    assert c("vai su quella roba") is None and c("torna indietro") is None  # fuori da un browser
    assert c("torna indietro", browser=True) == [("tasti", {"combinazione": "alt+left"})]
    assert c("ricarica la pagina", browser=True) == [("tasti", {"combinazione": "f5"})]
    assert c("scheda successiva") == [("tasti", {"combinazione": "ctrl+tab"})]
    assert c("zoom avanti") == [("tasti", {"combinazione": "ctrl+plus"})]
    assert c("premi invio") == [("tasti", {"combinazione": "enter"})]
    assert c("premi control più shift t") == [("tasti", {"combinazione": "ctrl+shift+t"})]
    assert c("premi freccia giù") == [("tasti", {"combinazione": "down"})]
    assert c("premi il pulsante rosso") is None
    assert c("doppio clic") == [("clic", {"pulsante": "sinistro", "doppio": True})]
    assert c("clicca") == [("clic", {"pulsante": "sinistro", "doppio": False})]
    assert c("clicca su invia") is None                                    # ha un bersaglio: al modello
    assert c("Digita Ciao Marco, a dopo!") == [("scrivi", {"testo": "Ciao Marco, a dopo!"})]
    assert c("scrivi una mail a Marco") is None
    assert c("apri Spotify", app_esiste=lambda n: n == "spotify") == [("apri_app", {"nome": "spotify"})]
    assert c("Apri la calcolatrice", app_esiste=lambda n: n == "calcolatrice") == \
        [("apri_app", {"nome": "calcolatrice"})]                         # l'articolo non è nel nome dell'app
    assert c("apri Spotify e metti una canzone", app_esiste=lambda n: True) is None
    assert c("apri la cartella dei documenti", app_esiste=lambda n: False) is None
    assert c("che tempo fa domani?") is None


def test_istantanei_ancora_entro_15_secondi_e_esecuzione():
    from jarvis import istantanei as ist
    assert ist.capisci("ancora", (100.0, -5), adesso=110.0) == [("scorri", {"scatti": -5})]
    assert ist.capisci("ancora un po'", (100.0, -5), adesso=110.0) == [("scorri", {"scatti": -2})]
    assert ist.capisci("ancora", (100.0, -5), adesso=120.0) is None
    assert ist.capisci("ancora", None) is None

    class Schermo:
        def __init__(self):
            self.fatti = []
            self.conferma_clic = None

        def scorri_qui(self, s):
            self.fatti.append(("scorri", s))
            return "ok"

        def _tasti_interno(self, comb):
            self.fatti.append(("tasti", comb))
            return "ok"

    ora = [100.0]
    s = Schermo()
    i = ist.Istantanei(schermo=s, ora=lambda: ora[0], processo_davanti=lambda: "chrome.exe")
    i.esegui(i.capisci("scorri giù"))
    ora[0] = 105.0
    i.esegui(i.capisci("di più"))
    i.esegui(i.capisci("indietro"))                 # in Chrome: alt+sinistra
    assert s.fatti == [("scorri", -5), ("scorri", -5), ("tasti", "alt+left")]
    # alt+f4 passa dalla guardia: senza modo di chiedere, non parte
    try:
        i.esegui(i.capisci("premi alt più f4"), chiedi_fn=None)
        raise AssertionError("alt+f4 senza conferma")
    except ValueError:
        pass
    assert s.fatti[-1] == ("tasti", "alt+left")
    assert ist.descrivi([("scorri", {"scatti": -5}), ("tasti", {"combinazione": "enter"})]) == \
        "scorro giù (5), premo enter"


# ── 4. note per app e tolleranza assistiva ─────────────────────────────────

def test_note_per_app():
    from jarvis import note_app as na
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "note.json"
        assert "Segnato" in na.aggiungi("WhatsApp", "Scrivi senza punto finale", f)
        na.aggiungi("WhatsApp", "Firma con Riccardo", f)
        assert na.per_app("WhatsApp.exe", "Chat", f) == ("whatsapp", ["Scrivi senza punto finale", "Firma con Riccardo"])
        assert na.per_app("chrome.exe", "Gmail - Google Chrome", f) == ("", [])
        assert na.per_app("ApplicationFrameHost.exe", "WhatsApp", f)[0] == "whatsapp"   # app dello Store
        blocco = na.blocco_prompt("whatsapp", ["a"])
        assert "solo in quest'app" in blocco and "conferme" in blocco
        for i in range(3):
            na.aggiungi("WhatsApp", f"nota {i}", f)
        try:
            na.aggiungi("WhatsApp", "sesta", f)
            raise AssertionError("limite di 5 note")
        except ValueError:
            pass
        assert na.togli("whatsapp", f) and not na.togli("whatsapp", f)
    assert na.dividi_app_e_nota("WhatsApp: niente punto finale") == ("WhatsApp", "niente punto finale")
    assert na.dividi_app_e_nota("visual studio code usa gli spazi", lambda n: n == "visual studio code") == \
        ("visual studio code", "usa gli spazi")
    assert na.dividi_app_e_nota("mail firma Sam") == ("mail", "firma Sam")
    assert na.NOTA_SI.match("Nota per WhatsApp scrivi corto").group("resto") == "WhatsApp scrivi corto"


def test_tolleranza_assistiva():
    from jarvis import schermo_mcp as sm
    ora = [0.0]
    r = sm.RilevatorePresa(orologio=lambda: ora[0])
    r.azzera(0.0)
    for i in range(4):          # deriva lenta di un controller: 4 eventi da 15
        ora[0] = 1 + i * 0.05
        r.movimento(10, 5)
    assert r.presa()            # normale: è una presa
    r.imposta_tolleranza("assistiva")
    r.azzera(2.0)
    for i in range(4):
        ora[0] = 3 + i * 0.05
        r.movimento(10, 5)
    assert not r.presa()        # assistiva: deriva ignorata
    for i in range(8):          # movimento deciso
        ora[0] = 4 + i * 0.03
        r.movimento(40, 10)
    assert r.presa()
    r.azzera(5.0)
    ora[0] = 6.0
    r.movimento(0, 0, clic=True)
    assert r.presa()            # il clic conta sempre


# ── 5. orologi e banco di velocità ─────────────────────────────────────────

def test_orologi_tappe_registro_e_tabella():
    from jarvis import orologi
    ora = [10.0]
    with tempfile.TemporaryDirectory() as d:
        o = orologi.Orologi("live", Path(d) / "pilota" / "live" / "orologi", ora=lambda: ora[0]).inizio()
        ora[0] = 10.8
        o.segna("feedback")
        o.segna("puntatore")
        ora[0] = 10.85
        o.segna("azione")
        o.segna("feedback")                      # la seconda volta non conta
        o.azione("clic", inferenza=800, guardia=1, azione=20, assestamento=300, totale=321)
        ora[0] = 11.9
        r = o.fine("ok")
        assert r["feedback"] == 800 and r["azione"] == 850 and r["fine"] == 1900 and r["n_azioni"] == 1
        assert o.fine("ok") is None              # già chiuso
        righe = orologi.leggi(d, giorni=1)
        assert len(righe) == 1 and righe[0]["motore"] == "live"
        tab = orologi.tabella(righe)
        assert "| feedback | 800 | 800 |" in tab and "| assestamento | 300 | 300 |" in tab
        assert "fine=1900ms" in orologi.riga_log(r)
    assert orologi.percentile([1, 2, 3, 4, 100], 50) == 3 and orologi.percentile([], 50) is None


def test_banco_velocita_gira():
    import banco_velocita
    r = banco_velocita.main(["--giri", "1", "--modello-ms", "50", "--scenari", "clic_trova,istantaneo"])
    assert r["clic_trova"][0]["esito"] == "ok" and "azione" in r["clic_trova"][0]
    assert r["istantaneo"][0]["azione"] < 500


# ── 6. una sola app e sottofondo ───────────────────────────────────────────

def test_solo_app_maschera_e_file():
    from PIL import Image

    from jarvis import solo_app
    img = Image.new("RGB", (200, 100), (255, 255, 255))
    zona = {"left": 1000, "top": 0, "width": 400, "height": 200}      # l'immagine è ridotta a metà
    m = solo_app.maschera(img, zona, [(1100, 50, 1300, 150)])           # finestra al centro
    assert m.getpixel((100, 50)) == (255, 255, 255)                     # dentro: si vede
    assert m.getpixel((10, 10)) == (0, 0, 0)                            # fuori: nero
    assert m.getpixel((190, 90)) == (0, 0, 0)
    assert solo_app.maschera(img, zona, []).getpixel((100, 50)) == (0, 0, 0)
    assert solo_app.dentro(5, 5, [(0, 0, 10, 10)]) and not solo_app.dentro(10, 5, [(0, 0, 10, 10)])
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "solo.txt"
        assert solo_app.pid_attivo(f) is None
        solo_app.imposta(4242, f)
        assert solo_app.pid_attivo(f) == 4242
        solo_app.imposta(0, f)
        assert solo_app.pid_attivo(f) is None


def test_sottofondo_messaggi():
    from jarvis import sottofondo as so
    vk = {"enter": 0x0D, "tab": 0x09, "ctrl": 0x11, "s": 0x53}
    assert so.messaggi_clic(10, 20) == [(0x0201, 1, (20 << 16) | 10), (0x0202, 0, (20 << 16) | 10)]
    assert len(so.messaggi_clic(1, 1, doppio=True)) == 4
    assert so.messaggi_clic(1, 1, "destro")[0][0] == 0x0204
    msg, wp, lp = so.messaggio_rotella(5, 6, -3)
    assert msg == 0x020A and wp >> 16 == (-360 & 0xFFFF) and lp == (6 << 16) | 5
    assert [m[0] for m in so.messaggi_tasti("enter", vk)] == [so.WM_KEYDOWN, so.WM_KEYUP]
    for combinazione in ("ctrl+s", "ctrl"):
        try:
            so.messaggi_tasti(combinazione, vk)
            raise AssertionError(combinazione)
        except so.NonInSottofondo:
            pass
    assert [m[1] for m in so.messaggi_testo("a\nb")] == [ord("a"), 0x0D, ord("b")]
    assert len(so.messaggi_testo("😀")) == 2                        # due unità UTF-16


def test_pilota_avvisa_una_sola_app_e_sottofondo():
    import os

    from jarvis import solo_app
    from jarvis.pilota import Pilota, _env_schermo
    env = _env_schermo({"input_pilota": "sottofondo", "tolleranza_puntatore": "assistiva"}, {})
    assert env["JARVIS_INPUT_PILOTA"] == "sottofondo" and env["JARVIS_TOLLERANZA_PUNTATORE"] == "assistiva"
    with tempfile.TemporaryDirectory() as d:
        os.environ["JARVIS_SOLO_APP"] = str(Path(d) / "solo.txt")
        try:
            p = Pilota(Path(d), {"modello_pilota": "sonnet", "schermo_condiviso": "app", "input_pilota": "sottofondo"},
                       1, "k", Path(d) / "c.json", log=lambda *a: None)
            chieste = []
            p.claude.chiedi = lambda testo: chieste.append(testo)
            p.chiedi("apri il menu")
            # senza nessuna finestra in primo piano (schermo bloccato, focus perso) non c'è un'app da condividere:
            # succedeva anche in mezzo alla suite e il test falliva senza un difetto vero
            if os.name == "nt" and solo_app.pid_davanti():
                assert "una sola app" in chieste[0] and solo_app.pid_attivo() is not None
            assert "In sottofondo" in chieste[0]
            p._on_fine_claude("Fatto.", None)
            assert solo_app.pid_attivo() is None                     # a fine compito torna tutto lo schermo
        finally:
            os.environ.pop("JARVIS_SOLO_APP", None)


# ── 7. pilota Gemini in streaming ──────────────────────────────────────────

def _fc(nome, **args):
    return {"functionCall": {"name": nome, "args": args}}


def test_guardia_flusso():
    from jarvis.pilota import GuardiaFlusso
    g = GuardiaFlusso()
    assert [g.nuova(_fc("scorri", s=1)), g.nuova(_fc("scorri", s=1))] == ["esegui", "esegui"]   # volute
    g.nuovo_tentativo()
    assert g.nuova(_fc("scorri", s=1)) == "salta" and g.nuova(_fc("scorri", s=1)) == "salta"
    assert g.nuova(_fc("clic", x=1, y=2)) == "esegui"
    g.nuovo_tentativo()
    assert g.nuova(_fc("tasti", combinazione="enter")) == "diverso" and g.diverso


def test_pilota_gemini_esegue_mentre_il_modello_scrive_e_non_rifa_dopo_la_caduta():
    import threading

    from jarvis.pilota import PilotaGemini

    class Schermo:
        def __init__(self):
            self.fatti = []

        def clic(self, x, y, guarda=True):
            self.fatti.append(("clic", x, y))
            return "ok"

        def scrivi(self, testo, guarda=True):
            self.fatti.append(("scrivi", testo))
            return "ok"

    schermo = Schermo()
    turni = []
    visto_prima_della_fine = []

    def flusso(corpo):
        turni.append(len(corpo["contents"]))
        if len(turni) == 1:          # primo tentativo: clic, poi la connessione cade
            yield _fc("clic", x=10, y=20)
            visto_prima_della_fine.append(list(schermo.fatti))     # il clic è già stato fatto
            raise OSError("connessione caduta")
        if len(turni) == 2:          # secondo tentativo dello stesso turno: ricomincia da capo
            yield _fc("clic", x=10, y=20)
            yield _fc("scrivi", testo="ciao")
            return
        yield {"text": "Fatto."}

    fine = threading.Event()
    esiti = []
    with tempfile.TemporaryDirectory() as d:
        pg = PilotaGemini(Path(d), {"conferme": "mai"}, 1, "k", Path(d) / "c.json", strumenti_mod=schermo,
                          chiama_flusso=flusso)
        pg._schermo_iniziale = lambda: []
        pg.ascoltatori(lambda t: None, lambda a: None, lambda r, e: (esiti.append((r, e)), fine.set()))
        pg.chiedi("clicca e scrivi")
        assert fine.wait(5)
    assert visto_prima_della_fine == [[("clic", 10, 20)]]
    assert schermo.fatti == [("clic", 10, 20), ("scrivi", "ciao")]     # il clic una volta sola
    assert esiti == [("Fatto.", None)]
    assert pg.ultimi_orologi["azione"] >= 0 and pg.ultimi_orologi["n_azioni"] == 2


# ── 8. profili dei modelli ─────────────────────────────────────────────────

def test_profili_dei_modelli():
    from jarvis import principale, profili
    assert set(profili.SCELTE) == set(principale.SCELTE["profilo_modelli"])
    for nome, valori in profili.PROFILI.items():          # ogni valore di un profilo è un'impostazione valida
        for k, v in valori.items():
            assert k in principale.PREDEFINITE, (nome, k)
            assert k not in principale.SCELTE or v in principale.SCELTE[k], (nome, k, v)
    gc = profili.espandi({"profilo_modelli": "gemini_claude"}, {})
    assert gc["modello_voce"] == "haiku" and gc["modello_compiti"] == "opus"
    assert gc["modello_pilota"] == "live" and gc["gemini_live_modello"] == "gemini-4-live"
    assert gc["coordinate_live"] == "trova" and gc["istantanei"] and gc["turbo"]
    # quello scritto a mano nella stessa richiesta vince
    assert profili.espandi({"profilo_modelli": "gemini_claude", "modello_voce": "sonnet"}, {})["modello_voce"] == "sonnet"
    # cambiare a mano un modello del profilo lo fa tornare personalizzato; il resto no
    attuali = {"profilo_modelli": "gemini_claude", **profili.PROFILI["gemini_claude"]}
    assert profili.espandi({"modello_pilota": "sonnet"}, attuali)["profilo_modelli"] == "personalizzato"
    assert "profilo_modelli" not in profili.espandi({"modello_pilota": "live"}, attuali)
    assert "profilo_modelli" not in profili.espandi({"velocita_pilota": "razzo"}, attuali)


def test_configura_accetta_il_profilo():
    import configura
    assert "gemini_claude" in configura.CHIAVI_JARVIS["profilo_modelli"]
    html = (Path(__file__).resolve().parent.parent / "web" / "configura.html").read_text(encoding="utf-8")
    assert 'data-motore-pc="gemini_claude"' in html and 'profilo_modelli: "gemini_claude"' in html


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
