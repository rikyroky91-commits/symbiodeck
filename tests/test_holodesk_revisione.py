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
