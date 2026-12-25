"""Revisione di Holo Desk / Touch OS (2026-12-19, Claude Code sul PC di casa): i difetti trovati dopo l'implementazione
di Antigravity. Uso: python tests/test_holodesk_revisione.py"""
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

QUI = Path(__file__).resolve().parent
RADICE = QUI.parent
sys.path.insert(0, str(RADICE / "server"))

from jarvis import principale  # noqa: E402


def _post_jarvis(corpo):
    """/jarvis/scrivi sul Gestore di Jarvis, senza server vero."""
    risposte = []
    dati = json.dumps(corpo).encode("utf-8")
    g = object.__new__(principale.Gestore)
    g.client_address = ("127.0.0.1", 55555)
    g.headers = {"X-Token": "tok-tablet", "Content-Length": str(len(dati))}
    g.path = "/jarvis/scrivi"
    g.rfile = io.BytesIO(dati)
    g.server = mock.Mock()
    g.server.jarvis = mock.Mock()
    g.server.jarvis.azione_menu.return_value = True
    g.manda = lambda codice, corpo: risposte.append((codice, corpo))
    with mock.patch.object(principale.Gestore, "j", new=property(lambda self: self.server.jarvis)), \
            mock.patch.object(principale, "token_pannello", return_value=("tok-tablet", "tok-pc")):
        g.do_POST()
    return risposte[-1], g.server.jarvis


def test_scrivi_con_destinazione_va_al_pilota():
    """Holo Desk manda {"destinazione": "maverick"}: prima /jarvis/scrivi la ignorava e il comando andava alla voce."""
    (codice, corpo), j = _post_jarvis({"testo": "apri Chrome", "destinazione": "maverick"})
    assert codice == 200 and corpo.get("ok"), corpo
    j.azione_menu.assert_called_once_with("scrivi", "apri Chrome", destinazione="maverick")
    j.scrivi.assert_not_called()


def test_scrivi_senza_destinazione_resta_come_prima():
    """Il tablet e il telefono non mandano destinazione: risposta della voce, come sempre."""
    (codice, _), j = _post_jarvis({"testo": "che ore sono"})
    assert codice == 200
    j.scrivi.assert_called_once_with("che ore sono")
    j.azione_menu.assert_not_called()


def _server_pannello():
    import pannello
    pannello.REGISTRO = Path(tempfile.gettempdir()) / "pannello-prove.log"
    pannello.salva_config = lambda cfg: None
    srv = pannello.ThreadingHTTPServer(("127.0.0.1", 0), pannello.Gestore)
    srv.daemon_threads = True
    srv.cfg = {"token": "tablet-prova", "token_pc": "pc-prova", "app": [], "scorciatoie": [], "abbinato": True,
               "jarvis": False}
    srv.campionatore, srv.tablet, srv.jarvis = pannello.Campionatore(), {}, False
    cartella = Path(tempfile.mkdtemp(prefix="holodesk-prova-"))
    from jarvis.holodesk import GestoreHoloDesk
    srv.holodesk_mgr = GestoreHoloDesk(cartella, usa_webcam_reale=False)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _chiama(base, percorso, corpo, token):
    r = urllib.request.Request(base + percorso, data=json.dumps(corpo).encode(), method="POST",
                               headers={"X-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as risposta:
            return risposta.status, json.loads(risposta.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}


def test_azioni_holodesk_solo_dal_pc():
    """Con la chiave del tablet niente mouse con le mani, Touch OS, comandi a Maverick o compiti."""
    if os.name != "nt":
        return
    srv, base = _server_pannello()
    try:
        for corpo in ({"azione": "modulo", "modulo": "mouse_mani", "attivo": True},
                      {"azione": "comando_maverick", "testo": "apri Chrome"},
                      {"azione": "avvia", "demo": True}):
            codice, _ = _chiama(base, "/api/holodesk/azione", corpo, "tablet-prova")
            assert codice != 200, (corpo, codice)
        assert not srv.holodesk_mgr.mouse_vr.attivo and not srv.holodesk_mgr.holodesk_attivo
        codice, _ = _chiama(base, "/api/compiti", {"richiesta": "prova"}, "tablet-prova")
        assert codice != 200, codice
        codice, r = _chiama(base, "/api/holodesk/azione", {"azione": "avvia", "demo": True}, "pc-prova")
        assert codice == 200 and r.get("holodesk_attivo"), r
        codice, r = _chiama(base, "/api/holodesk/azione", {"azione": "ferma"}, "pc-prova")
        assert codice == 200 and not r.get("holodesk_attivo"), r
    finally:
        srv.shutdown()


def test_compito_fallisce_se_jarvis_spento():
    """I compiti non sono più un segnaposto: senza Jarvis il compito risulta fallito, non «fatto»."""
    if os.name != "nt":
        return
    srv, base = _server_pannello()
    try:
        codice, r = _chiama(base, "/api/compiti", {"richiesta": "riassumi le note"}, "pc-prova")
        assert codice == 200, r
        cm = srv.compiti_obj
        fine = time.time() + 5
        while time.time() < fine and cm.elenca()[0]["stato"] in ("in_coda", "in_corso"):
            time.sleep(0.05)
        c = cm.elenca()[0]
        assert c["stato"] == "fallito" and "spento" in c.get("errore", ""), c
    finally:
        srv.shutdown()


def test_overlay_si_chiude_se_muore_il_pannello():
    """Touch OS esce dal job del pannello: con --genitore si chiude da solo invece di restare orfano."""
    if os.name != "nt":
        return
    g = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    o = subprocess.Popen([sys.executable, str(RADICE / "server" / "holodesk_overlay.py"), "20", "--genitore",
                          str(g.pid)], env=dict(os.environ, JARVIS_OVERLAY_REGISTRABILE="1"))
    try:
        time.sleep(1.5)
        assert o.poll() is None, "l'overlay deve partire"
        g.kill()
        o.wait(timeout=5)
    finally:
        for p in (g, o):
            if p.poll() is None:
                p.kill()


def test_anello_touch_os_sul_cursore_vero():
    """L'overlay disegna l'anello della mano dove il mouse VR ha messo la freccia (con margine e smorzamento)."""
    from jarvis.holodesk_mouse import MouseManiVR

    class Finto:
        def schermo(self): return (1001, 501)
        def cursore(self): return self.xy
        def sposta(self, x, y): self.xy = (x, y)
        def sinistra_giu(self): pass
        def sinistra_su(self): pass
        xy = (0, 0)

    m = MouseManiVR(driver=Finto(), orologio=lambda: 1.0)
    assert m.cursore_normalizzato() is None
    m.imposta_attivo(True)
    m.aggiorna([{"cursore": [0.5, 0.5], "gesto": "indice"}], ora=1.0)
    assert m.cursore_normalizzato() == [0.5, 0.5], m.cursore_normalizzato()
    m.imposta_attivo(False)
    assert m.cursore_normalizzato() is None


def test_holodesk_accende_maverick_anche_in_jarvis():
    from jarvis.holodesk import GestoreHoloDesk
    chiamate = []
    hd = GestoreHoloDesk(Path(tempfile.mkdtemp(prefix="holodesk-prova-")), usa_webcam_reale=False,
                         callback_modulo=lambda k, v: chiamate.append((k, v)))
    hd.imposta_modulo("maverick", False)
    hd.avvia_holodesk(demo=True)
    assert hd.maverick_attivo and chiamate[-1] == ("pilota_attivo", True), chiamate
    hd.ferma_holodesk()


def test_mano_rilevata_si_scrive_in_json():
    """Con una mano davanti, il risultato del tracker va in JSON (stato, flusso della pagina, Touch OS). Prima i punti
    erano numpy.float32 (M_inv float32, NumPy 2) e alla prima mano cadeva tutto: Holo Desk fermo, Touch OS col tasto
    del mouse premuto."""
    import pytest
    pytest.importorskip("cv2")                                    # facoltativo: senza OpenCV Holo Desk non vede le mani
    import numpy as np
    import holodesk_processo as hp

    class PalmoFinto:
        def setInput(self, b): pass
        def getUnconnectedOutLayersNames(self): return ("Identity", "Identity_1")
        def forward(self, nomi):
            reg = np.zeros((1, 2016, 18), np.float32)
            reg[0, 1000, 2:4] = 40.0                              # un palmo largo 40 px su 192
            conf = np.full((1, 2016, 1), -10.0, np.float32)
            conf[0, 1000, 0] = 8.0
            return [reg, conf]

    class ManoFinta:
        def setInput(self, b): pass
        def getUnconnectedOutLayersNames(self): return ("Identity", "Identity_1", "Identity_2", "Identity_3")
        def forward(self, nomi):
            lm = np.array([[112 + (i % 5) * 9, 180 - i * 7, 0.0] for i in range(21)], np.float32).reshape(1, 63)
            return [lm, np.array([[0.99]], np.float32), np.array([[0.8]], np.float32), np.zeros((1, 63), np.float32)]

    tr = hp.TrackerMani()
    tr._palm_net, tr._hand_net, tr._ancore = PalmoFinto(), ManoFinta(), hp._genera_ancore()
    ris = tr.analizza(np.full((360, 640, 3), 120, np.uint8), ora=1.0)
    assert len(ris["mani"]) == 1, ris
    testo = json.dumps(ris)                                       # senza default: deve riuscire da solo
    assert '"punti"' in testo and '"cursore"' in testo


def test_calibrazione_zona_mano():
    """Camera lontana: la mano si muove in un pezzo piccolo dell'inquadratura. «Calibra» lo fa diventare tutto lo
    schermo, lo salva e lo ricarica; «azzera» torna ai margini di serie."""
    from jarvis.holodesk import GestoreHoloDesk
    t = [0.0]
    cartella = Path(tempfile.mkdtemp(prefix="holodesk-prova-"))
    hd = GestoreHoloDesk(cartella, usa_webcam_reale=False, orologio=lambda: t[0])
    hd.driver_pagina.davanti = lambda: False      # fuori dalla pagina: il driver di Windows (qui calibra soltanto)
    hd.avvia_holodesk(demo=False)
    assert hd.avvia_calibrazione(5)["ok"]
    for i in range(40):                                   # la mano va da (0.54, 0.41) a (0.71, 0.61)
        t[0] = i * 0.1
        f = i / 39
        hd._applica_mani({"mani": [{"cursore": [0.54 + 0.17 * f, 0.41 + 0.20 * f], "gesto": "indice",
                                    "palmo_scala": 0.06}]})
    t[0] = 6.0
    hd._applica_mani({"mani": []})
    ult = hd.stato()["calibrazione"]["ultima"]
    assert ult and ult["ok"], ult
    x0, x1, y0, y1 = hd.mouse_vr.zona
    assert 0.54 < x0 < 0.58 and 0.67 < x1 < 0.71 and 0.41 < y0 < 0.46 and 0.56 < y1 < 0.61, hd.mouse_vr.zona
    sw, sh = hd.mouse_vr.driver.schermo()
    assert hd.mouse_vr._mappa(x1, y1) == (sw - 1, sh - 1) and hd.mouse_vr._mappa(x0, y0) == (0, 0)
    # la zona diventa «quanti palmi» (vale a ogni distanza dalla camera), salvata e ricaricata
    assert 3.0 < hd.mouse_vr.k_palmi < 6.0, hd.mouse_vr.k_palmi
    hd2 = GestoreHoloDesk(cartella, usa_webcam_reale=False)
    assert hd2.mouse_vr.k_palmi == round(hd.mouse_vr.k_palmi, 3)
    hd2.azzera_calibrazione()
    m = hd2.mouse_vr.margine
    assert hd2.mouse_vr.zona == (m, 1 - m, m, 1 - m) and not (cartella / "holodesk-zona.json").exists()
    assert hd2.mouse_vr.k_palmi == hd2.mouse_vr.K_PALMI
    hd.ferma_holodesk()


def test_maverick_al_lavoro_e_contesto_del_puntatore():
    """Mentre Maverick lavora le mani si fermano; Maverick sa cosa indica la mano (mira assistita)."""
    from jarvis.holodesk import GestoreHoloDesk
    hd = GestoreHoloDesk(Path(tempfile.mkdtemp(prefix="holodesk-prova-")), usa_webcam_reale=False)
    hd.driver_pagina.davanti = lambda: True       # la pagina di Holo Desk è davanti
    hd.avvia_holodesk(demo=False)
    hd.pilota_occupato = True
    hd._applica_mani({"mani": [{"slot": 0, "cursore": [0.5, 0.5], "gesto": "indice"}]})
    # sulla pagina le mani vanno alla pagina (niente mouse vero, niente mira UIA di Windows)
    assert hd.mouse_vr.pausa_pilota and not hd.mouse_vr.assistito and hd.mouse_vr.driver is hd.driver_pagina
    assert hd.mouse_vr.pagina                    # Holo Desk acceso: le mani toccano la sua pagina
    hd.mouse_vr.bersaglio = {"rect": (1, 1, 9, 9), "nome": "Documenti", "tipo": "ListItem"}
    hd.mouse_vr.puntatori = [{"x": 0.5, "y": 0.5, "contatto": False}]
    assert "Documenti" in hd._riga_contesto()
    hd.ferma_holodesk()


def test_pagina_holodesk():
    html = (RADICE / "web" / "holodesk.html").read_text(encoding="utf-8")
    js = (RADICE / "web" / "holodesk.js").read_text(encoding="utf-8")
    # three.min.js è un modulo ES: come script normale non si carica («Unexpected token 'export'»)
    assert '<script src="/lib/three.min.js">' not in html and 'type="module"' in html
    # la telemetria del campionatore è a gruppi: cpu.carico, ram.usata/totale (prima «NaN%»)
    assert ".carico" in js and "Math.round(tel.cpu)" not in js
    # aprire la pagina non accende la webcam (l'app riapre l'ultima scheda vista)
    assert 'post("/api/holodesk/azione", { azione: "avvia", demo: demo }).then(function () {\n    if (!demo' not in js
    assert "pagehide" in js


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
