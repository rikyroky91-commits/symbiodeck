"""Configurazione guidata e cervello locale (server/configura.py, server/modello_locale.py, 2026-12-05): impostazioni,
scelta della build di llama.cpp, link di Hugging Face, scaricamento con ripresa, avvio, prova con l'API di Anthropic,
lavori in sottofondo e indirizzi del pannello. Niente rete vera né modelli veri: server HTTP finto in locale.
python tests/test_configura.py"""
import http.server
import io
import json
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parent / "server"))
import configura  # noqa: E402
import modello_locale as ml  # noqa: E402

PC = "pc-prova"


def _isola():
    """modello_locale in una cartella temporanea: niente config vero, niente cartella del worker."""
    t = Path(tempfile.mkdtemp())
    return mock.patch.multiple(ml, CONFIG=t / "modello-locale.json", CARTELLA=t / "llm", BIN=t / "llm" / "bin",
                               MODELLI=t / "llm" / "modelli", PID=t / "llm" / "pid", CARTELLA_WORKER=t / "worker"), t


class Finto(http.server.BaseHTTPRequestHandler):
    """Un server che fa da Hugging Face (file con Range) e da llama-server (/health, /v1/messages)."""
    DATI = bytes(range(256)) * 4096          # 1 MB
    messages = 200

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/health":
            return self._json(200, {"status": "ok"})
        inizio = 0
        if self.headers.get("Range"):
            inizio = int(self.headers["Range"].split("=")[1].rstrip("-"))
            self.send_response(206)
        else:
            self.send_response(200)
        corpo = self.DATI[inizio:]
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        d = json.loads(self.rfile.read(n))
        if self.path == "/v1/messages" and Finto.messages == 200:
            assert d["model"] and d["messages"][0]["role"] == "user"
            return self._json(200, {"content": [{"type": "text", "text": "Ciao, sono il cervello locale di Jarvis."}]})
        return self._json(Finto.messages if self.path == "/v1/messages" else 404, {"error": "no"})

    def _json(self, codice, d):
        corpo = json.dumps(d).encode()
        self.send_response(codice)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


def _finto():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Finto)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


# ---------------------------------------------------------------- modello_locale


def test_avvia_dalla_cartella_torna_con_il_server_pronto():
    """start-server.ps1 lascia acceso llama-server (Start-Process), che eredita le maniglie: con l'uscita in una pipe
    avvia() aspettava che llama-server si spegnesse e non tornava mai (2026-12-13). Qui il "server" è un PowerShell
    che dorme 40 s."""
    if sys.platform != "win32":
        return
    p, t = _isola()
    with p:
        (t / "worker").mkdir()
        (t / "worker" / "start-server.ps1").write_text(
            "Start-Process -FilePath powershell -ArgumentList '-NoProfile','-Command','Start-Sleep 40' "
            "-WindowStyle Hidden -RedirectStandardOutput (Join-Path $PSScriptRoot 'srv.log') -PassThru | Out-Null\n"
            "Write-Output 'avviato'\n", encoding="utf-8")
        risposte = iter([False, True])
        with mock.patch.object(ml, "attivo", lambda *a, **k: next(risposte, True)):
            inizio = time.time()
            assert ml.avvia(attesa=60) is True
            assert time.time() - inizio < 25, "avvia() ha aspettato il processo lasciato acceso"
        risposte = iter([False, False])
        with mock.patch.object(ml, "attivo", lambda *a, **k: next(risposte, False)):
            try:
                ml.avvia(attesa=60)
                assert False, "server mai pronto: deve dirlo"
            except RuntimeError as e:
                assert "avviato" in str(e)                      # l'uscita dello script finisce nell'errore

def test_impostazioni_e_modo_automatico():
    p, t = _isola()
    with p:
        assert ml.modo() == "nessuno"
        (t / "worker").mkdir()
        (t / "worker" / "start-server.ps1").write_text("")
        assert ml.modo() == "cartella"                         # come da noi: la cartella del worker c'è
        assert ml.indirizzo() == "http://127.0.0.1:8099" and ml.nome_modello() == "worker"
        imp = ml.salva({"modo": "esterno", "indirizzo": "http://127.0.0.1:11434/", "nome": "qwen3:8b", "x": 1})
        assert imp["indirizzo"] == "http://127.0.0.1:11434" and "x" not in imp
        assert ml.modo() == "esterno" and ml.indirizzo() == "http://127.0.0.1:11434" and ml.nome_modello() == "qwen3:8b"
        for sbagliate in ({"modo": "boh"}, {"gpu": "amd"}, {"indirizzo": "ftp://x"}, {"modello": "..\\x.gguf"},
                          {"modello": "x.bin"}):
            try:
                ml.salva(sbagliate)
                assert False, sbagliate
            except ValueError:
                pass
        assert ml.salva({"contesto": 100})["contesto"] == 4096
        ml.salva({"modo": ""})
        (t / "worker" / "start-server.ps1").unlink()
        ml.BIN.mkdir(parents=True)
        (ml.BIN / "llama-server.exe").write_text("")
        ml.MODELLI.mkdir(parents=True)
        (ml.MODELLI / "a.gguf").write_text("")
        (ml.MODELLI / "mmproj-a.gguf").write_text("")
        assert ml.modo() == "gestito" and ml.modelli_scaricati() == ["a.gguf"]


def test_llm_locale_di_jarvis_segue_le_impostazioni():
    p, t = _isola()
    with p:
        from jarvis import llm_locale
        ml.salva({"modo": "esterno", "indirizzo": "http://10.0.0.2:11434", "nome": "qwen3:8b"})
        assert llm_locale.indirizzo() == "http://10.0.0.2:11434" and llm_locale.nome() == "qwen3:8b"


def test_catalogo_secondo_la_scheda_video():
    def consigliato(mb):
        return next(m["id"] for m in ml.catalogo({"mb": mb} if mb else None) if m["consigliato"])
    assert consigliato(None) == "qwen3-4b"
    assert consigliato(8192) == "qwen3-8b"
    assert consigliato(12288) == "qwen3.8-27b"                 # la nostra RTX 3080 Ti: il modello che usiamo
    assert consigliato(16384) == "qwen3.8-27b-iq4"
    assert consigliato(24576) == "qwen3.8-27b-q4"
    assert [m["entra"] for m in ml.catalogo({"mb": 8192})] == [True, True, False, False, False]


def _rilascio(tag, nomi):
    return {"tag_name": tag, "assets": [{"name": n, "browser_download_url": "https://x/" + n} for n in nomi]}


def test_scelta_della_build_di_llama():
    nomi = ["cudart-llama-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-13.5-x64.zip",
            "llama-b13019-bin-win-cpu-x64.zip", "llama-b13019-bin-win-cuda-12.4-x64.zip",
            "llama-b13019-bin-win-cuda-13.5-x64.zip", "llama-b13019-bin-win-cuda-13.5-arm64.zip",
            "llama-b13019-bin-win-vulkan-x64.zip", "llama-b13019-bin-win-vulkan-arm64.zip"]
    rilasci = [_rilascio("v1.1.1", ["nightly-tag.txt"]), _rilascio("b13019", nomi)]   # "latest" senza build
    file, versione = ml.scegli_build(rilasci, "cuda", "617.42")
    assert versione == "b13019" and [f for f, _ in file] == ["llama-b13019-bin-win-cuda-13.5-x64.zip",
                                                             "cudart-llama-bin-win-cuda-13.5-x64.zip"]
    file, _ = ml.scegli_build(rilasci, "cuda", "560.10")      # driver vecchio: CUDA 12.4
    assert [f for f, _ in file] == ["llama-b13019-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip"]
    assert [f for f, _ in ml.scegli_build(rilasci, "vulkan")[0]] == ["llama-b13019-bin-win-vulkan-x64.zip"]
    assert [f for f, _ in ml.scegli_build(rilasci, "cpu")[0]] == ["llama-b13019-bin-win-cpu-x64.zip"]
    try:
        ml.scegli_build([_rilascio("v1", [])], "cpu")
        assert False
    except RuntimeError:
        pass


def test_link_di_hugging_face():
    assert ml.da_link("https://huggingface.co/unsloth/Qwen3-8B-GGUF/blob/main/Qwen3-8B-Q4_K_M.gguf") == \
        ("unsloth/Qwen3-8B-GGUF", "Qwen3-8B-Q4_K_M.gguf")
    assert ml.da_link("https://huggingface.co/a/b/resolve/main/Q4/x.gguf?download=true") == ("a/b", "Q4/x.gguf")
    assert ml.da_link(" ISTA-DASLab/Qwen3.8-27B-GSQ-RCO-GGUF:Qwen3.8-27B-GSQ-RCO-IQ3_XXS.gguf ") == \
        ("ISTA-DASLab/Qwen3.8-27B-GSQ-RCO-GGUF", "Qwen3.8-27B-GSQ-RCO-IQ3_XXS.gguf")
    for no in ("", "https://example.com/x.gguf", "https://huggingface.co/a/b/blob/main/x.bin", "a/b:../x.gguf"):
        try:
            ml.da_link(no)
            assert False, no
        except ValueError:
            pass


def test_scaricamento_con_ripresa():
    srv, base = _finto()
    try:
        dest = Path(tempfile.mkdtemp()) / "m.gguf"
        parte = dest.with_name("m.gguf.part")
        parte.write_bytes(Finto.DATI[:300000])                 # scaricamento interrotto prima
        visti = []
        ml.scarica(base + "/m.gguf", dest, lambda f, t: visti.append((f, t)))
        assert dest.read_bytes() == Finto.DATI and not parte.exists()
        assert visti[-1] == (len(Finto.DATI), len(Finto.DATI))
    finally:
        srv.shutdown()


def test_installa_llama_estrae_e_porta_su():
    p, t = _isola()

    def zip_finto(url, dest, avanzamento=None):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            if "cudart" in url:
                z.writestr("cudart64_13.dll", "x")
            else:
                z.writestr("build/bin/llama-server.exe", "exe")
                z.writestr("build/bin/ggml.dll", "dll")
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(buf.getvalue())
        return Path(dest)

    rilasci = [_rilascio("b13019", ["llama-b13019-bin-win-cuda-13.5-x64.zip", "cudart-llama-bin-win-cuda-13.5-x64.zip"])]
    with p, mock.patch.object(ml, "_json", lambda url: rilasci), mock.patch.object(ml, "scarica", zip_finto), \
            mock.patch.object(ml, "gpu", lambda: {"nome": "RTX", "mb": 12288, "driver": "617.42"}):
        testi = []
        assert ml.installa_llama(lambda testo, *a: testi.append(testo)) == "b13019"
        assert (ml.BIN / "llama-server.exe").exists() and (ml.BIN / "ggml.dll").exists()
        assert (ml.BIN / "cudart64_13.dll").exists()
        assert (ml.BIN / "versione.txt").read_text() == "b13019 cuda" and ml.stato()["llama"]
        assert any("installato" in x for x in testi)


def test_comando_e_avvio():
    p, t = _isola()
    with p:
        try:
            ml.comando_gestito()
            assert False
        except RuntimeError as e:
            assert "llama.cpp" in str(e)
        ml.BIN.mkdir(parents=True)
        (ml.BIN / "llama-server.exe").write_text("")
        (ml.BIN / "versione.txt").write_text("b13019 cuda")
        ml.MODELLI.mkdir(parents=True)
        (ml.MODELLI / "q.gguf").write_text("")
        cmd = ml.comando_gestito()
        assert cmd[cmd.index("--alias") + 1] == "worker" and cmd[cmd.index("--port") + 1] == "8099"
        assert cmd[cmd.index("-ngl") + 1] == "99" and cmd[cmd.index("-c") + 1] == "32768"
        (ml.BIN / "versione.txt").write_text("b13019 cpu")
        assert ml.comando_gestito()[ml.comando_gestito().index("-ngl") + 1] == "0"
        ml.salva({"modo": "nessuno"})
        try:
            ml.avvia()
            assert False
        except RuntimeError:
            pass
        ml.salva({"modo": "esterno", "indirizzo": "http://127.0.0.1:9"})    # nessuno in ascolto
        try:
            ml.avvia(attesa=5)
            assert False
        except RuntimeError as e:
            assert "va acceso a mano" in str(e)


def test_prova_con_l_api_di_anthropic():
    p, t = _isola()
    srv, base = _finto()
    try:
        with p:
            ml.salva({"modo": "esterno", "indirizzo": base, "nome": "qwen3:8b"})
            assert ml.attivo()
            assert ml.avvia() is False                          # già acceso: non è nostro
            r = ml.prova()
            assert r["testo"].startswith("Ciao") and r["secondi"] >= 0
            Finto.messages = 404                                # server senza /v1/messages (solo API OpenAI)
            try:
                ml.prova()
                assert False
            except RuntimeError as e:
                assert "Anthropic" in str(e)
    finally:
        Finto.messages = 200
        srv.shutdown()


# ---------------------------------------------------------------- configura

def _aspetta(nome, secondi=10):
    fine = time.time() + secondi
    while time.time() < fine:
        if configura.LAVORI[nome].finito:
            return configura.LAVORI[nome].stato()
        time.sleep(0.05)
    raise AssertionError("lavoro non finito")


def test_lavori_in_sottofondo():
    evento = threading.Event()

    def lungo(lavoro):
        lavoro.scrivi("Scarico x", 10, 100)
        lavoro.scrivi("Scarico x", 50, 100)                    # stessa riga aggiornata, non una nuova
        evento.wait(5)
    configura.avvia_lavoro("prova", lungo, log=lambda *a: None)
    try:
        configura.avvia_lavoro("prova", lungo, log=lambda *a: None)
        assert False
    except RuntimeError:
        pass
    evento.set()
    s = _aspetta("prova")
    assert s["finito"] and not s["errore"] and s["righe"] == ["Scarico x", "✓ Fatto"]

    def rotto(lavoro):
        raise RuntimeError("niente rete")
    configura.avvia_lavoro("prova", rotto, log=lambda *a: None)
    s = _aspetta("prova")
    assert s["errore"] == "niente rete" and s["righe"][-1] == "✗ niente rete"
    assert configura.lavori()["prova"]["errore"] == "niente rete"


def test_esegui_scrive_le_righe():
    lavoro = configura.Lavoro("x")
    configura.esegui(lavoro, [sys.executable, "-c", "print('uno'); print('due')"])
    assert lavoro.righe[-2:] == ["uno", "due"]
    try:
        configura.esegui(lavoro, [sys.executable, "-c", "import sys; sys.exit(3)"])
        assert False
    except RuntimeError as e:
        assert "codice 3" in str(e)


def test_controlli():
    with mock.patch.object(configura, "trova_claude", lambda: None), \
            mock.patch.object(configura, "attivita", lambda nome: True), \
            mock.patch.object(configura, "jarvis_librerie", lambda: False):
        c = configura.controlli({"abbinato": True}, lambda: True, tablet_visti=1)
    assert {"pannello", "tablet", "jarvis", "extra", "nascosti", "jarvis_imp"} <= set(c)
    per = {v["id"]: v for parte in ("pannello", "tablet", "jarvis", "extra") for v in c[parte]}
    assert per["python"]["ok"] and per["avvio"]["ok"] and per["abbinato"]["ok"]
    assert per["claude"]["ok"] is False and per["accesso"]["ok"] is False and per["acceso"]["ok"] is False
    assert per["apollo"]["ok"] in (True, None) and per["sensori"]["ok"] in (True, None)   # facoltativi
    json.dumps(c)


# ---------------------------------------------------------------- PC diversi dal nostro (rileva.py)

def test_marche_e_scheda_da_usare():
    import rileva
    assert [rileva.marca(n) for n in ("NVIDIA GeForce RTX 3060", "AMD Radeon RX 7800 XT", "Intel(R) Arc(TM) A770",
                                      "Intel(R) UHD Graphics 770", "Parsec Virtual Display")] == \
        ["nvidia", "amd", "intel", "intel", "altro"]
    registro = [{"nome": "Intel UHD", "marca": "intel", "mb": 128, "dedicata": False},
                {"nome": "AMD Radeon RX 7800 XT", "marca": "amd", "mb": 16368, "dedicata": True}]
    assert rileva.scheda_migliore(None, registro)["nome"].startswith("AMD")
    assert rileva.scheda_migliore(None, registro[:1]) is None          # solo integrata: processore
    assert rileva.scheda_migliore({"nome": "RTX", "mb": 12288, "driver": "617"}, registro)["marca"] == "nvidia"


def test_cervello_locale_su_pc_diversi():
    p, t = _isola()
    with p:
        amd = {"nome": "AMD Radeon RX 7800 XT", "marca": "amd", "mb": 16368, "dedicata": True}
        assert ml.tipo_gpu(sc=amd) == "vulkan" and ml.tipo_gpu(sc=None) == "cpu"
        assert ml.tipo_gpu(sc={"nome": "RTX", "mb": 8192, "marca": "nvidia"}) == "cuda"
        ml.salva({"gpu": "cpu"})
        assert ml.tipo_gpu(sc=amd) == "cpu"                              # scelto a mano
        assert next(m for m in ml.catalogo(amd) if m["consigliato"])["id"] == "qwen3.8-27b-iq4"
        # senza scheda dedicata conta la RAM e si consiglia il più piccolo
        solo_cpu = ml.catalogo(None, 16 * 1024)
        assert next(m for m in solo_cpu if m["consigliato"])["id"] == "qwen3-4b"
        assert [m["entra"] for m in solo_cpu] == [True, True, False, False, False]
        assert solo_cpu[1].get("nota_ram") == "sul processore: lento"
        assert [m["entra"] for m in ml.catalogo(None, 8 * 1024)] == [True, False, False, False, False]


def test_porta_occupata_da_un_altro_programma():
    import rileva
    p, t = _isola()
    with p:
        ml.salva({"modo": "gestito"})
        occupate = {8099: "Steam.exe"}
        with mock.patch.object(rileva, "chi_ascolta", lambda porte: {q: occupate.get(q) for q in porte}):
            imp = ml.porta_libera(ml.carica(), log=lambda *a: None)
            assert imp["porta"] == 8100 and ml.indirizzo() == "http://127.0.0.1:8100"
            occupate[8100] = "llama-server.exe"                           # il nostro: va bene così
            assert ml.porta_libera(ml.carica(), log=lambda *a: None)["porta"] == 8100
        ml.salva({"modo": "cartella"})
        assert ml.indirizzo() == "http://127.0.0.1:8099"                # lo script della cartella usa la 8099
    assert rileva.porte_in_conflitto({47800: "python.exe", 47802: "Docker.exe", 8099: None}) == \
        [{"porta": 47802, "per": "Jarvis", "processo": "Docker.exe"}]


def test_sensori_spiegati():
    import rileva
    assert rileva.sensori(None, False, False, False)["nota"]
    pieno = {"fonte": "afterburner", "cpu": {"temp": 60}, "gpu": {"carico": 5}, "rtss": "ok", "fps": {}}
    assert rileva.sensori(pieno, True, True, True)["manca"] == []
    s = rileva.sensori({"fonte": "afterburner", "cpu": {"temp": None}, "gpu": {"carico": 5}, "rtss": "spento",
                        "fps": {"ora": None}}, True, True, True)
    assert any("Temperatura CPU" in m for m in s["manca"]) and any("RivaTuner" in m for m in s["manca"])
    s = rileva.sensori({"fonte": "base", "cpu": {"temp": None}, "gpu": {"carico": None}, "fps": {}}, False, False, False)
    assert any("non è NVIDIA" in m for m in s["manca"]) and any("serve MSI Afterburner" in m for m in s["manca"])


def test_tipo_di_python():
    import rileva
    assert rileva.tipo_python(r"C:\Users\a\AppData\Local\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.11_x\python.exe") \
        == "Microsoft Store"
    assert rileva.tipo_python(r"C:\Users\a b\AppData\Local\Programs\Python\Python312\python.exe") == "python.org"
    assert rileva.tipo_python(r"C:\ProgramData\anaconda3\python.exe") == "Anaconda"


def test_nascondere_e_impostazioni_di_jarvis_a_jarvis_spento():
    cfg = {}
    assert configura.nascondi(cfg, "gesti") == ["gesti"] and configura.nascondi(cfg, "tablet") == ["gesti", "tablet"]
    assert configura.nascondi(cfg, "gesti", False) == ["tablet"]
    try:
        configura.nascondi(cfg, "python")
        assert False
    except ValueError:
        pass
    t = Path(tempfile.mkdtemp())
    (t / "jarvis.json").write_text(json.dumps({"voce": "x", "microfono": "tablet"}), encoding="utf-8")
    with mock.patch.object(configura, "SERVER", t):
        r = configura.imposta_jarvis({"microfono": "pc", "microfono_pc": "Microfono (USB)", "emergenza": "sempre"},
                                     "k", 1, acceso=False)
        assert r["dove"] == "jarvis.json"
        salvate = json.loads((t / "jarvis.json").read_text(encoding="utf-8"))
        assert salvate == {"voce": "x", "microfono": "pc", "microfono_pc": "Microfono (USB)", "emergenza": "sempre"}
        for sbagliate in ({"modello_voce": "opus"}, {"emergenza": "boh"}, {"cartella_lavoro": str(t / "non-c-e")}):
            try:
                configura.imposta_jarvis(sbagliate, "k", 1, acceso=False)
                assert False, sbagliate
            except ValueError:
                pass
        with mock.patch.object(configura, "trova_claude", lambda: None), \
                mock.patch.object(configura, "jarvis_librerie", lambda: False):
            c = configura.controlli({"abbinato": True}, tablet_ip=["127.0.0.1", "192.168.1.20"], ambiente={
                "rete": [{"scheda": "Wi-Fi", "privata": False}],
                "conflitti": [{"porta": 47802, "per": "Jarvis", "processo": "Docker.exe"}]})
    per = {v["id"]: v for parte in ("pannello", "tablet", "jarvis") for v in c[parte]}
    assert per["accesso"]["ok"] is None and per["accesso"]["solo_locale"]      # senza abbonamento: va bene
    assert per["audio"]["microfono"] == "pc" and per["audio"]["microfono_pc"] == "Microfono (USB)"
    assert per["rete"]["ok"] is False and "Privata" in per["rete"]["dettaglio"]
    assert per["porte"]["ok"] is False and "Docker.exe" in per["porte"]["dettaglio"]
    assert "USB" in per["abbinato"]["dettaglio"] and "192.168.1.20" in per["abbinato"]["dettaglio"]
    assert c["jarvis_imp"]["emergenza"] == "sempre"


# ---------------------------------------------------------------- pannello

def test_indirizzi_del_pannello():
    import casa
    import pannello
    pannello.REGISTRO = Path(tempfile.gettempdir()) / "pannello-prove.log"
    p, t = _isola()
    cfg = {"token": "tablet-prova", "token_pc": PC, "app": [], "scorciatoie": [], "abbinato": False}
    vero = pannello.CONFIG.read_bytes() if pannello.CONFIG.exists() else None
    srv = pannello.ThreadingHTTPServer(("127.0.0.1", 0), pannello.Gestore)
    srv.daemon_threads = True
    srv.cfg, srv.campionatore, srv.tablet, srv.jarvis = cfg, pannello.Campionatore(), {}, False
    srv.casa = casa.Casa(Path(tempfile.mkdtemp()), log=lambda *a: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def chiama(percorso, corpo=None, token=PC):
        intestazioni = {"X-Token": token, "Content-Type": "application/json"}
        if token != PC:         # come il tablet vero: urllib dal PC stesso non abbina (sono Jarvis e il pannello)
            intestazioni["User-Agent"] = "Dalvik/2.1.0 (Linux; U; Android 11)"
        r = urllib.request.Request(base + percorso, data=json.dumps(corpo).encode() if corpo is not None else None,
                                   headers=intestazioni)
        try:
            with urllib.request.urlopen(r, timeout=30) as risposta:
                return risposta.status, json.loads(risposta.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")
    try:
        with p, mock.patch.object(configura, "trova_claude", lambda: None), \
                mock.patch.object(configura, "jarvis_librerie", lambda: False):
            with urllib.request.urlopen(base + "/configura", timeout=10) as r:
                assert b"Configurazione guidata" in r.read()
            assert chiama("/api/pc/configura", token="tablet-prova")[0] == 404     # solo dal PC, con la sua chiave
            codice, d = chiama("/api/pc/configura")
            assert codice == 200 and d["modello"]["modo"] == "nessuno" and "jarvis" in d["controlli"]
            codice, d = chiama("/api/pc/configura/modello", {"modo": "esterno", "indirizzo": "http://127.0.0.1:9",
                                                              "nome": "m"})
            assert codice == 200 and d["stato"]["modo"] == "esterno" and d["stato"]["nome"] == "m"
            assert chiama("/api/pc/configura/modello", {"modo": "boh"})[0] == 400
            assert chiama("/api/pc/configura/installa", {"cosa": "virus"})[0] == 400
            assert chiama("/api/pc/configura/modello/scarica", {"id": "nessuno"})[0] == 400
            assert chiama("/api/pc/configura/modello/misura", {"link": "non è un link"})[0] == 400
            with mock.patch.object(ml, "misura", lambda repo, file: {"repo": repo, "file": file}):
                assert chiama("/api/pc/configura/modello/misura", {"link": "org/m-GGUF:m-Q4.gguf"}) == \
                    (200, {"repo": "org/m-GGUF", "file": "m-Q4.gguf"})
            codice, d = chiama("/api/pc/configura/modello/prova", {})
            assert codice == 200
            s = _aspetta("modello", 30)
            assert s["errore"]                                   # nessun server su 127.0.0.1:9
            assert chiama("/api/pc/configura/lavori")[1]["lavori"]["modello"]["finito"]
        # la chiave del tablet qui sopra ha chiuso l'abbinamento (abbinato: True) e salvato la config: prima finiva
        # sopra il config.json vero (chiavi "tablet-prova", niente app sul tablet, 2026-12-13)
        assert cfg["abbinato"] is True
        assert (pannello.CONFIG.read_bytes() if pannello.CONFIG.exists() else None) == vero, "config.json vero toccato"
    finally:
        srv.shutdown()


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
