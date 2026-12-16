"""Prove per le idee prese da airglide (MIT, github.com/castor639/airglide) il 2026-12-16: frase finita dalle parole
(bozza invece di mezza richiesta, intercalari scartati), coda e «nel frattempo», esiti dei compiti fermati buttati,
conferma legata al bersaglio visto. python tests/test_idee_airglide.py."""
import queue
import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from jarvis import principale, schermo_mcp  # noqa: E402
from jarvis.cervello import MAX_CODA, Cervello, modo_affidamento  # noqa: E402
from jarvis.principale import Jarvis, frase_sospesa, solo_riempitivi  # noqa: E402


# ── 1. frase finita dalle parole ───────────────────────────────────────────

def test_frase_sospesa_attacchi_e_riempitivi():
    for t in ("Apri la cartella e", "Puoi", "Jarvis, mi serve", "Cerca sul", "Manda la foto dalla", "e poi",
              "Potresti per favore"):
        assert frase_sospesa(t), t
    for t in ("Apri la cartella Download", "Che ore sono?", "Lo faccio dopo", "Spegni la luce"):
        assert not frase_sospesa(t), t
    assert solo_riempitivi("Ehm...") and solo_riempitivi("Jarvis?") and solo_riempitivi("Allora, ehm")
    assert not solo_riempitivi("Allora apri Spotify") and not solo_riempitivi("") and not solo_riempitivi("sì")


def _jarvis_ascolto(**imp):
    j = types.SimpleNamespace(imp=dict(principale.PREDEFINITE, **imp), richieste=queue.Queue(), utente_parla=False,
                              dettatura=False, eventi=[], suoni=[])
    j.evento = lambda **d: j.eventi.append(d)
    j._suona = j.suoni.append
    j._trascrivi_frase = lambda dato: dato
    j._bozza = lambda testo: Jarvis._bozza(j, testo)
    return j


def test_mezza_frase_diventa_bozza_e_non_parte():
    j = _jarvis_ascolto(attesa_bozza=0.3)
    t0 = time.time()
    assert Jarvis._unisci_seguito(j, "Apri la cartella e") == ""            # niente richiesta
    assert time.time() - t0 >= 0.3                                        # ha aspettato che riprendessi
    assert j.eventi[-1]["bozza"] == "Apri la cartella e"                  # nel campo di testo
    assert Jarvis._unisci_seguito(j, "Apri la cartella Download") == "Apri la cartella Download"


def test_mezza_frase_ripresa_si_unisce():
    j = _jarvis_ascolto(attesa_bozza=3)
    j.richieste.put(("voce", "copia le foto"))
    assert Jarvis._unisci_seguito(j, "Apri la cartella e") == "Apri la cartella e copia le foto"
    assert not j.eventi


def test_mezza_frase_in_dettatura_non_e_bozza():
    j = _jarvis_ascolto(attesa_bozza=3)
    j.dettatura = True
    assert Jarvis._unisci_seguito(j, "Caro Mario, ti scrivo per") == "Caro Mario, ti scrivo per"


def test_mi_senti_risponde_subito_anche_se_lavora():
    j = types.SimpleNamespace(imp=dict(principale.PREDEFINITE, istantanei=False), detti=[], dettatura=False, stato="lavoro")
    j.di = j.detti.append
    j.claude = types.SimpleNamespace(occupato=True, lavora_in_sottofondo=lambda: True)
    j._torna_libero = lambda: None
    assert Jarvis._comando_locale(j, "Jarvis, mi senti?")
    assert j.detti == ["Sì, ti sento. Sto ancora lavorando."]


# ── 2. coda e «nel frattempo» ──────────────────────────────────────────────

class Esec:
    def __init__(self):
        self.occupato, self.ricevuti, self.interrotto = False, [], 0
        self._fine = None

    def chiedi(self, testo):
        self.occupato = True
        self.ricevuti.append(testo)

    def interrompi(self):
        self.interrotto += 1

    def lavora_in_sottofondo(self):
        return False

    def ascoltatori(self, _t, _a, fine):
        self._fine = fine

    def finisci(self, risultato, errore=None):     # come Claude Code: libero, poi l'esito
        self.occupato = False
        self._fine(risultato, errore)


def _cervello():
    c = Cervello.__new__(Cervello)
    c.voce = types.SimpleNamespace(ricevuti=[])
    c.voce.chiedi = c.voce.ricevuti.append
    c.esec = Esec()
    c.esec._fine = c._e_fine
    c.pilota = None
    c.azioni, c.richiesta_lavoro, c.inizio_lavoro = [], "", 0.0
    c._ultima_frase, c._immagine, c.imp = "", "", {}
    c._azione = c.log = lambda *a: None
    c.su_errore = lambda e: False
    c.contesto = lambda: ""
    c._notifica_stato_schermo = lambda *a: None
    c._chiedi_esecutore = c.esec.chiedi          # sincrono
    c._dati = Path("_tmp_airglide")
    creati = []

    def crea(cartella):
        e = Esec()
        creati.append((cartella, e))
        return e
    c._crea_esecutore = crea
    c._chiedi_parallelo = lambda s, testo: s["esec"].chiedi(testo)
    return c, creati


def test_modo_affidamento():
    assert modo_affidamento("nel frattempo controlla la mail") == "parallelo"
    assert modo_affidamento("Jarvis, intanto apri Spotify") == "parallelo"
    assert modo_affidamento("e poi mandalo a Mario") == "aggiunta"
    assert modo_affidamento("anzi, in PDF") == "aggiunta"
    assert modo_affidamento("controlla lo spazio sul disco") == "coda"
    assert modo_affidamento("controlla lo spazio sul disco", "parallelo") == "parallelo"   # la voce decide


def test_compito_nuovo_aspetta_il_suo_turno():
    c, _creati = _cervello()
    c._ultima_frase = "scarica il driver"
    c._affida("scarica il driver della scheda video")
    assert c.esec.occupato and len(c.esec.ricevuti) == 1
    c._ultima_frase = "controlla lo spazio sul disco"
    c._affida("controlla lo spazio sul disco")
    assert len(c.esec.ricevuti) == 1 and len(c.coda) == 1                 # non si mescola al lavoro in corso
    assert c.stato_lavoro()["coda"] == ["controlla lo spazio sul disco"]
    assert c.ultimo_affidamento["modo"] == "coda" and c.ultimo_affidamento["posizione"] == 1
    c._ultima_frase = "e poi installalo"
    c._affida("installa il driver scaricato")
    assert len(c.esec.ricevuti) == 2 and len(c.coda) == 1                 # un'aggiunta va nel lavoro in corso
    c.esec.finisci("Driver installato.")
    assert "Driver installato." in c.voce.ricevuti[-1]                    # l'esito si racconta
    assert len(c.esec.ricevuti) == 3 and not c.coda                       # e parte quello in coda
    assert "controlla lo spazio sul disco" in c.esec.ricevuti[-1]
    assert c.richiesta_lavoro == "controlla lo spazio sul disco"


def test_coda_piena():
    c, _creati = _cervello()
    c._affida("uno")
    for i in range(MAX_CODA):
        c._affida(f"in coda {i}")
    c._affida("di troppo")
    assert len(c.coda) == MAX_CODA and c.ultimo_affidamento["modo"] == "piena"
    assert "NON è stato affidato" in c._nota_per_voce


def test_nel_frattempo_parte_in_parallelo():
    c, creati = _cervello()
    c._affida("riordina i download")
    c._ultima_frase = "nel frattempo dimmi che tempo fa a Roma"
    c._affida("cerca il meteo di Roma")
    assert len(creati) == 1 and "parallelo-1" in str(creati[0][0])
    secondo = creati[0][1]
    assert "meteo di Roma" in secondo.ricevuti[0] and "Lavori in parallelo" in secondo.ricevuti[0]
    assert c.stato_lavoro()["paralleli"][0]["richiesta"] == "cerca il meteo di Roma"
    secondo.finisci("A Roma 14 gradi.")
    assert "A Roma 14 gradi." in c.voce.ricevuti[-1]
    c._affida("di nuovo in parallelo", "parallelo")                       # si riusa quello libero
    assert len(creati) == 1 and len(secondo.ricevuti) == 2


# ── 3. esiti dei compiti fermati ───────────────────────────────────────────

def test_esito_di_un_compito_fermato_non_si_racconta():
    c, _creati = _cervello()
    c._affida("riordina i download")
    c._affida("dopo questo, svuota il cestino")
    c.ferma_lavoro()
    assert c.esec.interrotto == 1 and not c.coda                          # fermato tutto, coda compresa
    c.esec.finisci("", "interrotto dall'utente")                          # l'esito dell'interruzione arriva tardi
    assert not c.voce.ricevuti                                            # non si dice
    c._affida("apri la cartella Documenti")                               # il compito dopo si racconta
    c.esec.finisci("Aperta.")
    assert "Aperta." in c.voce.ricevuti[-1]


# ── 4. conferma legata al bersaglio ────────────────────────────────────────

def test_conferma_vale_solo_per_il_bersaglio_visto():
    prima = ("Elimina", "Eliminare il file?", 101)
    assert schermo_mcp.bersaglio_cambiato(prima, ("Elimina", "Eliminare il file?", 101)) == ""
    assert "un'altra finestra" in schermo_mcp.bersaglio_cambiato(prima, ("Elimina", "Eliminare il file?", 202))
    assert "«invia»" in schermo_mcp.bersaglio_cambiato(prima, ("Invia", "Eliminare il file?", 101)).lower()
    assert "dialogo" in schermo_mcp.bersaglio_cambiato(prima, ("Elimina", "Svuotare il cestino?", 101))
    schermo_mcp.controlla_clic_rischioso("Elimina", chiedi=lambda d: True,
                                         ricontrolla=(prima, lambda: ("Elimina", "Eliminare il file?", 101)))
    try:
        schermo_mcp.controlla_clic_rischioso("Elimina", chiedi=lambda d: True,
                                             ricontrolla=(prima, lambda: ("Invia", "", 202)))
        raise AssertionError("doveva rifiutare")
    except ValueError as e:
        assert "lo schermo è cambiato" in str(e)


def test_scritto_va_dritto_all_esecutore_e_ogni_compito_dice_maverick():
    """«quando scrivo parlo direttamente all'esecutore» e «l'esecutore deve sapere che il comando viene da maverick
    e che ogni comando viene in direzione del controllo del pc» (2026-12-16)."""
    import time as _t
    from jarvis.cervello import ORIGINE_COMANDO
    c, _ = _cervello()
    c._scambi = []
    c.affida_scritto("apri Paint e disegna un cerchio")
    _t.sleep(0.2)                                  # _affida lancia l'esecutore in un thread
    testo = c.esec.ricevuti[-1]
    assert testo.startswith(ORIGINE_COMANDO)
    assert "scritta dalla barra di Maverick" in testo and "Canale=barra_maverick" in testo and "«apri Paint e disegna un cerchio»" in testo
    assert "Istruzioni di Jarvis" not in testo     # nessun mediatore
    assert not c._scritto
    # anche a voce c'è l'origine, con le istruzioni della voce
    c._ultima_frase = "apri la calcolatrice"
    t2 = c._testo_compito("Apri la Calcolatrice")
    assert t2.startswith(ORIGINE_COMANDO) and "(a voce)" in t2 and "Istruzioni di Jarvis" in t2


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
            print("ok", nome)
