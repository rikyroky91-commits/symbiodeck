"""Modalità Ultron (2026-12-04): comandi a voce, Stanza (sguardo, suoni, presenza, nota per Claude), telefoni, udito
con un processo finto, vista nel pannello (gesti.py) e ascolto senza parola chiave quando guardi il tablet, nel ciclo
di ascolto vero con modelli finti. Senza audio, tablet, MediaPipe né Windows: python tests/test_jarvis_ultron.py"""
import sys
import tempfile
import time
import types
from pathlib import Path
from unittest import mock

import numpy as np

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parent / "server"))
import gesti  # noqa: E402
import gesti_processo  # noqa: E402
import udito_processo  # noqa: E402
from jarvis import principale, ultron  # noqa: E402
from jarvis.ultron import Orecchio, Stanza, Telefoni, Udito  # noqa: E402

principale.REGISTRO = Path(tempfile.gettempdir()) / "jarvis-prove.log"
import test_jarvis_parola as parola  # noqa: E402  (stessi modelli finti del ciclo di ascolto)


class Orologio:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


# ---------------------------------------------------------------- comandi a voce
def test_comandi_a_voce():
    for detto in ("attiva modalità ultron", "attiva la modalità ultron", "modalità ultron", "ultron",
                  "accendi ultron per favore", "vai in modalità ultron", "attiva modalità altron"):
        assert ultron.ULTRON_SI.match(detto) and not ultron.ULTRON_NO.match(detto), detto
    for detto in ("disattiva modalità ultron", "spegni ultron", "esci dalla modalità ultron", "basta ultron"):
        assert ultron.ULTRON_NO.match(detto), detto
        assert not ultron.ULTRON_SI.match(detto), detto
    for detto in ("metti il film di ultron", "chi è ultron", "guarda ultron su netflix"):
        assert not ultron.ULTRON_SI.match(detto), detto
    for detto in ("cosa vedi", "che cosa vedi adesso", "chi c'è", "chi c'è nella stanza", "cosa hai sentito",
                  "cosa è successo mentre ero via", "cosa succede intorno"):
        assert ultron.VEDI.match(detto), detto
    for detto in ("cosa vedi in questo codice python di strano", "cosa è successo al server ieri",
                  "chi c'è nel cast di avengers"):
        assert not ultron.VEDI.match(detto), detto          # domande per Claude


def test_comando_locale_non_passa_da_claude():
    j = principale.Jarvis.__new__(principale.Jarvis)
    j.dettatura, j.ultron_attiva = False, False
    chiamati = []
    j.comanda_ultron = lambda attiva: chiamati.append(attiva)
    j.vedi = lambda: chiamati.append("vedi")
    with mock.patch.object(principale.casa_voce, "capisci", lambda t: None), \
            mock.patch.object(principale, "token_pannello", lambda: ("", "")), \
            mock.patch.object(principale.casa_voce, "pronta", lambda t: False):
        assert j._comando_locale("Jarvis, attiva modalità Ultron.")
        assert j._comando_locale("Disattiva modalità Ultron")
        time.sleep(0.1)
        assert chiamati == [True, False]
        j.imp = dict(principale.PREDEFINITE)
        assert not j._comando_locale("cosa vedi?")      # Ultron spenta: "cosa vedi?" va a Claude (con la foto)
        j.ultron_attiva = True
        assert j._comando_locale("Cosa vedi?")
        time.sleep(0.1)
        assert chiamati[-1] == "vedi"


def test_frase_per_jarvis():
    assert principale.frase_per_jarvis("Apri Spotify")
    assert principale.frase_per_jarvis("che ore sono?")
    for no in ("", "ok", "Grazie.", "sì", "Sottotitoli a cura di", "..."):
        assert not principale.frase_per_jarvis(no), no


# ---------------------------------------------------------------- Stanza
def test_sguardo():
    o = Orologio()
    s = Stanza(o, fronte=0.6)
    s.vista({"volti": 1, "fronte": 0.9})
    assert s.guarda_ora()
    o.t += 1.0
    assert not s.guarda_ora()                       # fotogramma troppo vecchio
    s.vista({"volti": 1, "fronte": 0.3})            # girato: di profilo
    assert not s.guarda_ora()
    s.vista({"volti": 0, "fronte": 0})
    assert not s.guarda_ora()
    o.t = 2000
    for i in range(8):                              # 2 s a 4 fotogrammi al secondo: 6 su 8 guardando
        s.vista({"volti": 1, "fronte": 0.8 if i < 6 else 0.2}, t=2000 + i * 0.25)
    assert abs(s.sguardo_tra(2000, 2002) - 0.75) < 1e-9
    assert s.sguardo_tra(3000, 3002) == 0.0


def test_suoni_volte_pausa_e_voce():
    o = Orologio()
    s = Stanza(o)
    assert s.suoni([["Baby cry, infant cry", 0.8]]) == []              # una finestra sola: non basta
    o.t += 1
    assert s.suoni([["Baby cry, infant cry", 0.7]]) == ["pianto"]
    o.t += 1
    assert s.suoni([["Baby cry, infant cry", 0.9]]) == []              # già avvisato: pausa di 120 s
    o.t += 130
    s.suoni([["Crying, sobbing", 0.6]])
    o.t += 1
    assert s.suoni([["Crying, sobbing", 0.6]]) == ["pianto"]
    assert s.suoni([["Doorbell", 0.5]]) == ["campanello"]              # basta una volta
    assert s.suoni([["Doorbell", 0.2]]) == []                          # sotto soglia
    assert s.suoni([["Shatter", 0.3], ["Glass", 0.9]]) == []           # "Glass" da solo (bicchieri) non conta
    o.t = 5000
    assert not s.presente()
    s.suoni([["Speech", 0.9]])                                         # qualcuno parla: c'è qualcuno
    assert s.presente()


def test_presenza_e_nota_per_claude():
    o = Orologio()
    s = Stanza(o)
    assert s.nota_per_claude() == ""                 # niente di nuovo: zero token
    o.t += 10
    s.suoni([["Doorbell", 0.9]])
    nota = s.nota_per_claude()
    assert "suonato il campanello" in nota and nota.startswith("(Modalità Ultron")
    assert s.nota_per_claude() == ""                 # già detta
    o.t += 1000                                       # nessuno da 16 minuti
    assert not s.presente() and s.vuota_da() >= 900
    s.inattivita(5)                                   # mouse toccato 5 s fa
    assert s.presente()
    assert "qualcuno è al PC" in s.nota_per_claude()  # tornato dopo più di 6 minuti: Claude lo sa


def test_riassunto():
    o = Orologio()
    s = Stanza(o)
    assert "Non ricevo immagini" in s.riassunto()
    s.vista({"volti": 1, "fronte": 0.9, "persone": 2, "animali": ["cat"]})
    s.inattivita(3)
    s.suoni([["Doorbell", 0.9]])
    r = s.riassunto(telefoni="In casa, dai telefoni: Riccardo.", gioco=True)
    assert "2 persone e un gatto" in r and "mi stai guardando" in r and "Usi il PC" in r
    assert "Stai giocando" in r and "campanello" in r and "Riccardo" in r
    assert "vedo" not in s.riassunto(vista=False)


def test_come_avvisare():
    assert ultron.avviso_a_voce("fumo") == "urgente"
    assert ultron.avviso_a_voce("vetro") == "voce" and ultron.avviso_a_voce("vetro", in_gioco=True) is None
    assert ultron.avviso_a_voce("pianto") is None                      # sei lì: lo senti da te
    assert ultron.avviso_a_voce("pianto", in_gioco=True) == "voce"     # in cuffia no
    assert ultron.avviso_a_voce("campanello", visore=True) == "voce"
    assert ultron.avviso_a_voce("telefono", in_gioco=True) is None     # solo sul pannello


# ---------------------------------------------------------------- telefoni
def test_telefoni():
    o = Orologio()
    visti = {"192.168.1.50": True, "192.168.1.51": True}
    t = Telefoni([{"nome": "Riccardo", "ip": "192.168.1.50"}, {"nome": "Casa", "ip": "192.168.1.51", "mac": "AA-BB-CC-DD-EE-FF"},
                  {"nome": "senza ip"}], prova=lambda ip, mac: visti[ip], orologio=o)
    assert [e["nome"] for e in t.elenco] == ["Riccardo", "Casa"] and t.elenco[1]["mac"] == "aa:bb:cc:dd:ee:ff"
    assert t.controlla() == [] and not t.tutti_fuori()
    visti["192.168.1.50"] = visti["192.168.1.51"] = False
    o.t += 600
    assert t.controlla() == []                       # un iPhone che dorme: 10 minuti non bastano
    o.t += 700
    assert sorted(t.controlla()) == [("Casa", "uscito"), ("Riccardo", "uscito")] and t.tutti_fuori()
    assert "non c'è nessuno" in t.frase()
    visti["192.168.1.50"] = True
    assert t.controlla() == [("Riccardo", "arrivato")] and not t.tutti_fuori()
    assert t.frase() == "In casa, dai telefoni: Riccardo."
    assert not Telefoni([]).tutti_fuori()            # nessun telefono impostato: mai "tutti fuori"
    assert ultron.prova_telefono("192.168.1.50") is False or sys.platform == "win32"


# ---------------------------------------------------------------- udito
class _UditoFinto:
    def __init__(self, classi=(("Doorbell", 0.9),), guasto=False):
        self.classi, self.guasto, self.ricevuti, self.errore = [list(c) for c in classi], guasto, [], ""

    def classifica(self, pcm):
        self.ricevuti.append(len(pcm))
        if self.guasto:
            raise RuntimeError("librerie mancanti")
        return self.classi

    def chiudi(self):
        pass


def test_orecchio_pezzi_da_un_secondo():
    u, presi = _UditoFinto(), []
    o = Orecchio(u, presi.append, log=lambda *a: None)
    forte, zitto = np.full(1280, 3000, np.int16), np.zeros(1280, np.int16)
    for _ in range(12):
        o.blocco(forte, 0.09)
    time.sleep(0.2)
    assert u.ricevuti == [12 * 1280 * 2] and presi == [[["Doorbell", 0.9]]]
    for _ in range(12):
        o.blocco(zitto, 0.0)                          # silenzio: non si classifica nemmeno
    for _ in range(6):
        o.blocco(forte, 0.09)
    o.blocco(forte, 0.09, parla=True)                 # Jarvis parla: il pezzo si butta
    for _ in range(6):
        o.blocco(forte, 0.09)
    time.sleep(0.2)
    assert len(u.ricevuti) == 1
    guasto = _UditoFinto(guasto=True)
    o = Orecchio(guasto, presi.append, log=lambda *a: None)
    for _ in range(24):
        o.blocco(forte, 0.09)
        time.sleep(0.005)
    time.sleep(0.2)
    assert len(guasto.ricevuti) == 1 and guasto.errore    # non va: si riprova fra 10 minuti, non a ogni pezzo


FINTO_UDITO = r'''
import json, struct, sys
sys.stdout.buffer.write(b'{"pronto": true}\n'); sys.stdout.buffer.flush()
while True:
    t = sys.stdin.buffer.read(4)
    if len(t) < 4: break
    n = struct.unpack(">I", t)[0]
    sys.stdin.buffer.read(n)
    sys.stdout.buffer.write(json.dumps({"classi": [["Knock", 0.7]], "n": n}).encode() + b"\n"); sys.stdout.buffer.flush()
'''


def test_udito_processo_finto():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "finto.py"
        f.write_text(FINTO_UDITO, encoding="utf-8")
        u = Udito([sys.executable, str(f)], attesa=10)
        assert u.classifica(b"\x00" * 3200) == [["Knock", 0.7]]
        assert u.attivo()
        u.chiudi()
        assert not u.attivo()
        rotto = Udito([sys.executable, "-c", "print('{\"errore\": \"manca mediapipe\"}')"], attesa=10)
        try:
            rotto.classifica(b"\x00" * 10)
            assert False
        except RuntimeError as e:
            assert "mediapipe" in str(e)


def test_classi_da_yamnet():
    cat = lambda n, p: types.SimpleNamespace(category_name=n, score=p)  # noqa: E731
    seg = lambda *c: types.SimpleNamespace(classifications=[types.SimpleNamespace(categories=list(c))])  # noqa: E731
    r = udito_processo.classi_da([seg(cat("Speech", 0.4), cat("Doorbell", 0.2)), seg(cat("Doorbell", 0.8))])
    assert r == [["Doorbell", 0.8], ["Speech", 0.4]]


def test_fronte_dai_punti_del_volto():
    p = lambda x: types.SimpleNamespace(x=x, y=0.5)  # noqa: E731
    assert gesti_processo.fronte([p(0.4), p(0.6), p(0.5)]) == 1.0          # naso in mezzo agli occhi
    assert gesti_processo.fronte([p(0.4), p(0.6), p(0.58)]) < 0.2          # girato
    assert gesti_processo.fronte([p(0.4)]) == 0.0


# ---------------------------------------------------------------- vista nel pannello (gesti.py)
class _RiconoscitoreFinto:
    def __init__(self):
        self.richieste, self.risposta = [], {"mani": [], "volti": [{"fronte": 0.9, "w": 0.2}], "ms": 3}

    def riconosci(self, jpeg, rotazione=0, richieste=0):
        self.richieste.append(richieste)
        r = dict(self.risposta)
        if richieste & gesti.CHIEDI_OGGETTI:
            r["oggetti"] = [{"nome": "person", "p": 0.9}, {"nome": "cat", "p": 0.7}]
        return r

    def attivo(self):
        return True

    def chiudi(self):
        pass


def test_gesti_con_ultron():
    o = Orologio()
    mandati, cfg = [], {}
    r = _RiconoscitoreFinto()
    g = gesti.Gesti(cfg, riconoscitore=r, orologio=o, log=lambda *a: None, manda_scena=mandati.append)
    assert g.per_flusso() == {"attivi": False}                    # gesti spenti, Ultron spenta: telecamera spenta
    g.imposta_ultron(True)
    assert cfg["ultron"] == {"attiva": True}
    assert g.per_flusso() == {"attivi": True, "ultron": True, "ogni_ms": gesti.ULTRON_OGNI_MS}
    jpeg = parola_jpeg = b"\xff\xd8" + b"\x00" * 50
    g.elabora(jpeg, 90, True, o.t)
    assert r.richieste == [gesti.CHIEDI_VOLTI | gesti.CHIEDI_OGGETTI] and g.ultimo_jpeg == (parola_jpeg, 90)
    time.sleep(0.2)
    assert mandati == [{"volti": 1, "fronte": 0.9, "persone": 1, "animali": ["cat"], "mano": False}]
    o.t += 0.25
    g.elabora(jpeg, 90, True, o.t)                                # 0,25 s dopo: niente persone (ogni 2 s)
    assert r.richieste[-1] == gesti.CHIEDI_VOLTI
    time.sleep(0.1)
    assert len(mandati) == 1                                      # niente di cambiato: non si manda
    # volto davanti e nessuna mano: il tablet continua, più piano
    assert g.fotogramma(jpeg)["ritmo_ms"] == gesti.ULTRON_RITMO_MS
    r.risposta = {"mani": [], "volti": [{"fronte": 0.2}], "ms": 3}  # girato: cambia, si manda subito
    o.t += 0.25
    g.elabora(jpeg, 90, True, o.t)
    time.sleep(0.2)
    assert len(mandati) == 2 and mandati[-1]["fronte"] == 0.2
    o.t += 2.5                                                     # battito: anche senza cambi
    g.elabora(jpeg, 90, True, o.t)
    time.sleep(0.2)
    assert len(mandati) == 3
    # solo Ultron (gesti spenti): la mano si vede, ma i gesti non fanno niente
    r.risposta = {"mani": [{"gesto": "Closed_Fist", "p": 0.95, "x": 0.5, "y": 0.5}], "volti": [], "ms": 3}
    for _ in range(12):
        o.t += 0.1
        assert g.elabora(jpeg, 0, True, o.t) is None
    assert g.ultimo is None and g.fotogramma(jpeg)["mano"] is False
    g.cambia_impostazioni({"attivi": True})
    for _ in range(12):
        o.t += 0.1
        g.elabora(jpeg, 0, True, o.t)
    assert g.ultimo and g.ultimo["nome"] == "Closed_Fist"
    g.cambia_impostazioni({"attivi": False})
    g.imposta_ultron(False)
    assert g.ultimo_jpeg is None and g.per_flusso() == {"attivi": False}
    prima = len(r.richieste)
    g.elabora(jpeg, 0, True, o.t)
    assert len(r.richieste) == prima                               # spenti: nessun lavoro


# ---------------------------------------------------------------- ascolto senza parola chiave
def _jarvis_ultron(guarda):
    j = parola._jarvis(lambda pcm: (False, ""))
    j.ultron_attiva = True
    j.imp["ultron_sguardo"] = True
    j.orecchio = types.SimpleNamespace(blocco=lambda *a: None)
    j.stanza = types.SimpleNamespace(guarda_ora=lambda: guarda["ora"], sguardo_tra=lambda a, b: guarda["quota"])
    return j


def test_mi_guardi_e_parli():
    guarda = {"ora": True, "quota": 0.9}
    j = _jarvis_ultron(guarda)
    parola._avvia(j)
    parola._manda(j, [parola._blocco(parola.SILENZIO) for _ in range(5)]
                  + [parola._blocco(parola.VOCE) for _ in range(15)]
                  + [parola._blocco(parola.SILENZIO) for _ in range(12)], pausa=0.002)
    time.sleep(0.4)
    tipo, dato = j.richieste.get(timeout=1)
    assert tipo == "voce_sguardo"
    pcm = dato[0] if isinstance(dato, tuple) else dato
    assert len(pcm) >= 15 * 1280                                   # l'inizio della frase non si perde
    assert "attivo" not in j.suoni                                 # nessun suono sopra le tue parole


def test_parli_girato_dall_altra_parte():
    guarda = {"ora": False, "quota": 0.0}
    j = _jarvis_ultron(guarda)
    parola._avvia(j)
    parola._manda(j, [parola._blocco(parola.VOCE) for _ in range(15)]
                  + [parola._blocco(parola.SILENZIO) for _ in range(12)], pausa=0.002)
    time.sleep(0.4)
    assert j.richieste.empty() and j.stato == "riposo"            # non lo guardavi: niente


def test_guardavi_solo_all_inizio():
    guarda = {"ora": True, "quota": 0.2}                            # poi ti sei girato a parlare con qualcuno
    j = _jarvis_ultron(guarda)
    parola._avvia(j)
    parola._manda(j, [parola._blocco(parola.VOCE) for _ in range(15)]
                  + [parola._blocco(parola.SILENZIO) for _ in range(12)], pausa=0.002)
    time.sleep(0.4)
    assert j.richieste.empty() and j.stato == "riposo"


# ---------------------------------------------------------------- regole ogni 5 s
def _jarvis_regole():
    j = principale.Jarvis.__new__(principale.Jarvis)
    j.imp = dict(principale.PREDEFINITE, ultron_telefoni=[{"nome": "R", "ip": "1.2.3.4"}])
    j.ultron_attiva, j.visore_immersivo, j.in_gioco = True, False, False
    j.trattenuti, j.schermi_spenti, j.sentinella_ultron = [], False, False
    j.detti, j.eventi = [], []
    j.di_subito = j.detti.append
    j.evento = lambda **d: j.eventi.append(d)
    j.allarme = {"attiva": False}
    return j


def test_regole_stanza_vuota_e_telefoni():
    o = Orologio(10_000.0)
    j = _jarvis_regole()
    j.stanza = Stanza(o)
    visto = {"si": True}
    j.telefoni = Telefoni(j.imp["ultron_telefoni"], prova=lambda ip, mac: visto["si"], orologio=o)
    spenti, comandi = [], []
    with mock.patch.object(ultron, "spegni_schermi", lambda: spenti.append(1) or True), \
            mock.patch.object(principale, "schermo_intero", lambda: False), \
            mock.patch.object(principale, "api_pannello",
                              lambda p, c: comandi.append((p, c)) or {"ok": True, "tablet_collegato": True}):
        o.t += 700                                              # nessuno da quasi 12 minuti
        j.di_quando_ci_sei("Promemoria: chiama il dentista.")
        assert j.trattenuti and not j.detti                     # stanza vuota: lo tiene da parte
        j.passo_ultron(o.t, inattivo=900)
        assert spenti == [1]
        j.passo_ultron(o.t + 5, inattivo=905)
        assert spenti == [1]                                     # una volta sola
        visto["si"] = False
        o.t += 1300
        j.passo_ultron(o.t, inattivo=2200)                       # tutti fuori da 20 minuti: sentinella
        assert comandi[-1] == ("/api/sentinella/comando", {"attiva": True, "da": "ultron"}) and j.sentinella_ultron
        j.allarme = {"attiva": True}
        visto["si"] = True
        o.t += 61
        j.passo_ultron(o.t, inattivo=2300)                       # tornati: la spegne chi l'ha accesa
        assert comandi[-1][1]["attiva"] is False and "Bentornati" in j.detti[-1]
        j.passo_ultron(o.t + 5, inattivo=2)                     # al PC: il promemoria tenuto da parte
        assert any("Mentre non c'eri: Promemoria: chiama il dentista." == d for d in j.detti)
        assert not j.trattenuti


def test_niente_schermi_spenti_in_gioco():
    o = Orologio(10_000.0)
    j = _jarvis_regole()
    j.stanza, j.telefoni, j.in_gioco = Stanza(o), Telefoni([]), True
    with mock.patch.object(ultron, "spegni_schermi", lambda: (_ for _ in ()).throw(AssertionError("spenti"))), \
            mock.patch.object(principale, "schermo_intero", lambda: False):
        o.t += 3600
        j.passo_ultron(o.t, inattivo=3600)


def test_suoni_avvisano():
    j = _jarvis_regole()
    j.stanza = Stanza(Orologio())
    with mock.patch.object(principale, "token_pannello", lambda: ("", "")), \
            mock.patch.object(principale.casa_voce, "pronta", lambda t: False):
        j._ultron_suoni([["Doorbell", 0.9]])
        assert j.eventi[-1]["ultron_suono"] == "campanello" and not j.detti     # sei lì: solo sul pannello
        j.in_gioco = True
        j.stanza.avvisato.clear()
        j._ultron_suoni([["Doorbell", 0.9]])
        assert j.detti == ["Hanno suonato il campanello."]


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
