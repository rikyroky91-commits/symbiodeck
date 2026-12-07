"""Prove delle novità per iPhone, Apple Watch e Comandi Rapidi (/jarvis/eventi): python tests/test_jarvis_remoto.py"""
import sys
import tempfile
import threading
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import jarvis.principale as p  # noqa: E402

# i test non scrivono nel registro vero di Jarvis (server/jarvis.log)
p.REGISTRO = Path(tempfile.gettempdir()) / "jarvis-prove.log"


def finto():
    f = types.SimpleNamespace(cond=threading.Condition(), eventi=[], n_evento=0, conferma=None, stato="riposo",
                              claude=types.SimpleNamespace(lavora_in_sottofondo=lambda: False),
                              emergenza=types.SimpleNamespace(attiva=False))

    def ev(**d):
        f.n_evento += 1
        f.eventi.append((f.n_evento, d))
    return f, ev


def test_risposta_a_meta_arriva_intera_dopo():
    f, ev = finto()
    ev(utente="quanto spazio?")
    ev(jarvis_pezzo="Sul disco C ")
    ev(jarvis_pezzo="restano 94 giga")
    a = p.Jarvis.novita(f, 0)
    assert a["messaggi"] == [{"chi": "utente", "testo": "quanto spazio?"}]
    ev(jarvis_pezzo=", un po' tirato.")
    ev(fine=True)
    b = p.Jarvis.novita(f, a["ultimo"])
    assert b["messaggi"] == [{"chi": "jarvis", "testo": "Sul disco C restano 94 giga, un po' tirato."}]
    assert p.Jarvis.novita(f, b["ultimo"])["messaggi"] == []


def test_azioni_e_frasi_intere():
    f, ev = finto()
    ev(azione="Eseguo: Get-PSDrive")
    ev(jarvis="Ci guardo.")
    n = p.Jarvis.novita(f, 0)
    assert [m["chi"] for m in n["messaggi"]] == ["azione", "jarvis"]
    assert n["ultimo"] == 2


def test_conferma_in_attesa_visibile():
    f, _ev = finto()
    f.conferma = {"id": "ab12", "descrizione": "cancellare dei file: Remove-Item x", "esito": None, "ok": False}
    n = p.Jarvis.novita(f, 0)
    assert n["conferma"] == {"id": "ab12", "descrizione": "cancellare dei file: Remove-Item x"}


def test_indirizzi_tailscale_accettati():
    assert p.rete_locale("100.101.5.7") and p.rete_locale("192.168.1.20") and p.rete_locale("127.0.0.1")
    assert not p.rete_locale("8.8.8.8")


def con_conferma(**pubblico):
    """Un Jarvis finto con una conferma (o domanda) in attesa, per chiedi_e_aspetta dal telefono."""
    f, ev = finto()
    f.evento = ev
    f.solo_remoto = False
    f.risposte = []
    c = {"id": "cd34", "descrizione": "spegnere il PC: Stop-Computer", "pubblico": dict(pubblico, scade=p.time.time() + 30)}
    if pubblico.get("domanda"):
        c["domanda"] = True
    if pubblico.get("alto"):
        c["alto"] = True
    f.conferma = c
    f.conferma_dal_pannello = lambda id_, ok, sempre=False, testo=None: f.risposte.append((id_, ok, sempre, testo))
    return f


def test_conferma_remota_con_pulsanti_e_tempo():
    f = con_conferma(domanda=True, opzioni=["rosso", "blu"])
    v = p.conferma_remota(f.conferma)
    assert v["domanda"] is True and v["opzioni"] == ["rosso", "blu"] and 28 <= v["restano"] <= 30
    assert p.conferma_remota(None) is None


def test_si_dal_telefono_alla_conferma():
    f = con_conferma(sempre_ok=True)
    r = p.Jarvis.chiedi_e_aspetta(f, "sì, sempre")
    assert f.risposte == [("cd34", True, True, None)] and r["risposta"] == "Ok, procedo." and r["conferma"] is None


def test_azione_delicata_solo_col_tocco():
    f = con_conferma(alto=True)
    r = p.Jarvis.chiedi_e_aspetta(f, "sì")
    assert f.risposte == [] and "tocco" in r["risposta"] and r["conferma"]["alto"] is True
    p.Jarvis.chiedi_e_aspetta(f, "no")
    assert f.risposte == [("cd34", False, False, None)]


def test_risposta_libera_a_una_domanda():
    f = con_conferma(domanda=True, opzioni=["rosso", "blu"])
    r = p.Jarvis.chiedi_e_aspetta(f, "quello blu")
    assert f.risposte == [("cd34", True, False, "quello blu")] and r["risposta"] == "Ricevuto."


def test_frasi_delle_conferme_per_il_telefono():
    assert p.frase_conferma({"descrizione": "Che colore?", "domanda": True, "opzioni": ["rosso", "blu"]}) ==         "Che colore? Puoi dire: rosso, blu."
    assert p.frase_conferma({"descrizione": "cancellare dei file: rm x"}) == "Devo cancellare dei file. Confermi?"
    assert "tocca Sì" in p.frase_conferma({"descrizione": "spegnere il PC: x", "alto": True})


def test_dal_telefono_il_tablet_non_parla():
    """2026-12-07: "quando scrivo dal telefono il tablet non deve parlare". Parla solo per il PC, il tablet e il
    visore (gli indirizzi che hanno aperto altoparlante o microfono di Jarvis), anche se passano dal pannello."""
    def richiesta(ip, inoltrato=None):
        g = types.SimpleNamespace(client_address=(ip, 5000), headers={"X-Jarvis-Da": inoltrato} if inoltrato else {},
                                  j=types.SimpleNamespace(di_casa={"192.168.1.192"}))
        g.origine = lambda: p.Gestore.origine(g)
        return p.Gestore.da_casa(g)
    assert richiesta("192.168.1.192")                        # tablet diretto
    assert richiesta("127.0.0.1")                            # PC (o tablet via USB)
    assert richiesta("127.0.0.1", "192.168.1.192")           # tablet attraverso il pannello
    assert not richiesta("192.168.1.50")                     # telefono
    assert not richiesta("127.0.0.1", "192.168.1.50")        # telefono attraverso il pannello
    assert not richiesta("192.168.1.50", "127.0.0.1")        # l'intestazione vale solo se arriva dal PC
    assert not richiesta("127.0.0.1", "nonsense")


def test_frase_sospesa():
    assert p.frase_sospesa("Devo vedere se l'iPad e")
    assert p.frase_sospesa("Il problema è che,") and p.frase_sospesa("allora...")
    assert p.frase_sospesa("Non mi va in 4K perché")
    assert not p.frase_sospesa("Spegni le luci del salone.") and not p.frase_sospesa("")
    assert not p.frase_sospesa("Che ore sono?")


if __name__ == "__main__":
    for nome, fn in list(globals().items()):
        if nome.startswith("test_"):
            fn()
            print("ok", nome)
