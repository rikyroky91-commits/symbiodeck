"""Prove dell'accensione del PC dal tablet (server/risveglio.py; Risveglio.java manda lo stesso pacchetto):
python tests/test_risveglio.py oppure pytest."""
import socket
import sys
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import risveglio  # noqa: E402

Ind = namedtuple("Ind", "family address netmask broadcast")
Stato = namedtuple("Stato", "isup")
LINK = -1   # psutil.AF_LINK su Windows


def schede_finte():
    return {
        "Ethernet": [Ind(LINK, "AA-BB-CC-DD-EE-01", None, None), Ind(socket.AF_INET, "192.168.1.10", "255.255.255.0", None)],
        "Wi-Fi": [Ind(LINK, "AA-BB-CC-DD-EE-02", None, None), Ind(socket.AF_INET, "192.168.50.7", "255.255.255.0", None)],
        "vEthernet (WSL)": [Ind(LINK, "00-15-5D-00-00-01", None, None), Ind(socket.AF_INET, "172.20.0.1", "255.255.240.0", None)],
        "Tailscale": [Ind(LINK, "00-00-00-00-00-00", None, None), Ind(socket.AF_INET, "100.101.1.2", "255.192.0.0", None)],
        "Ethernet 2": [Ind(LINK, "AA-BB-CC-DD-EE-03", None, None), Ind(socket.AF_INET, "10.0.0.5", "255.0.0.0", None)],
    }


def test_pacchetto_magico():
    p = risveglio.pacchetto_magico("aa-bb-cc-dd-ee-01")
    assert len(p) == 102 and p[:6] == b"\xff" * 6 and p[6:12] == bytes.fromhex("aabbccddee01") and p[-6:] == p[6:12]


def test_mac_non_validi():
    for m in ("", "zz", "00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF", "AA:BB:CC"):
        try:
            risveglio.mac_normale(m)
            assert False, m
        except ValueError:
            pass
    assert risveglio.mac_normale("aabb.ccdd.ee01") == "AA:BB:CC:DD:EE:01"


def test_schede_dal_cavo_usb_tutte_quelle_vere():
    s = risveglio.schede_wol(None, schede_finte(), {"Ethernet 2": Stato(False)})
    assert [x["nome"] for x in s] == ["Ethernet", "Wi-Fi"]       # niente virtuali, Tailscale né schede spente
    assert s[0] == {"nome": "Ethernet", "mac": "AA:BB:CC:DD:EE:01", "ip": "192.168.1.10", "wifi": False,
                    "broadcast": "192.168.1.255"}
    assert s[1]["wifi"] is True                                    # il cavo prima del Wi-Fi


def test_schede_dalla_rete_del_tablet():
    s = risveglio.schede_wol("192.168.50.33", schede_finte(), {})
    assert [x["nome"] for x in s] == ["Wi-Fi"]
    s = risveglio.schede_wol("10.9.9.9", schede_finte(), {})
    assert [x["nome"] for x in s] == ["Ethernet 2"] and s[0]["broadcast"] == "10.255.255.255"
    # tablet su una rete che il PC non ha (es. dietro un altro router): tutte
    assert len(risveglio.schede_wol("192.168.7.2", schede_finte(), {})) == 3


def test_diagnosi():
    schede = risveglio.schede_wol(None, schede_finte(), {"Ethernet 2": Stato(False)})
    grezza = {"schede": [{"nome": "Ethernet", "descrizione": "Intel(R) Ethernet Controller I225-V",
                          "mac": "AA-BB-CC-DD-EE-01", "magico": "Enabled", "proprieta_magico": "Enabled"},
                         {"nome": "Wi-Fi", "descrizione": "Intel(R) Wi-Fi 6 AX200", "mac": "AA-BB-CC-DD-EE-02",
                          "magico": "Disabled"}],
              "armati": ["Intel(R) Ethernet Controller I225-V"], "avvio_rapido": 1}
    d = risveglio.valuta(grezza, schede)
    assert d["schede"][0]["pronta"] and d["avvio_rapido"] is True
    wifi = d["schede"][1]
    assert not wifi["pronta"] and len(wifi["problemi"]) == 3        # non armata, magico spento, Wi-Fi
    # PowerShell con una scheda sola restituisce un oggetto, non una lista
    d = risveglio.valuta({"schede": grezza["schede"][0], "armati": "Intel(R) Ethernet Controller I225-V"}, schede[:1])
    assert d["schede"][0]["pronta"] and d["avvio_rapido"] is None


def test_il_pacchetto_arriva():
    """Lo stesso invio di Risveglio.java (UDP), su questa macchina."""
    ricevi = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    ricevi.bind(("127.0.0.1", 0))
    ricevi.settimeout(3)
    manda = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    manda.sendto(risveglio.pacchetto_magico("AA:BB:CC:DD:EE:01"), ricevi.getsockname())
    dati, _ = ricevi.recvfrom(200)
    assert dati == risveglio.pacchetto_magico("AA:BB:CC:DD:EE:01")
    ricevi.close()
    manda.close()


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
