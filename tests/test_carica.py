"""Prove del limitatore di carica del tablet (server/carica.py) con un adb finto: python tests/test_carica.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import carica  # noqa: E402


class AdbFinto:
    """Un tablet (T1) e un Quest senza il caricatore del tablet (Q1)."""

    def __init__(self, livello, accesa=True, root=False, root_riesce=True):
        self.livello, self.accesa, self.root, self.root_riesce = livello, accesa, root, root_riesce
        self.comandi = []

    def __call__(self, argomenti, attesa=15):
        self.comandi.append(argomenti)
        if argomenti == ["devices"]:
            return 0, "List of devices attached\nT1\tdevice\nQ1\tdevice\nX9\toffline\n\n"
        seriale, resto = argomenti[1], argomenti[2:]
        if resto == ["root"]:
            self.root = self.root or self.root_riesce
            return 0, "restarting adbd as root\n"
        if resto == ["wait-for-device"]:
            return 0, ""
        comando = resto[1]
        if seriale == "Q1":
            return 1, "2000\n87\ncat: /sys/devices/...: No such file or directory\n"
        if comando.startswith("id -u"):
            return 0, f"{0 if self.root else 2000}\n{self.livello}\n{'enabled' if self.accesa else 'disabled'}\n"
        if comando.startswith("echo "):
            if not self.root:
                return 1, "Permission denied\n"
            self.accesa = comando.split()[1] == "enabled"
            return 0, f"{'enabled' if self.accesa else 'disabled'}\n"
        raise AssertionError(argomenti)


def limitatore(adb, cfg=None):
    return carica.Limitatore(cfg or {}, log=lambda *a: None, esegui=adb)


def test_soglie():
    assert carica.soglie({}) == (87, 80)
    assert carica.soglie({"limite_carica": False}) is None
    assert carica.soglie({"limite_carica": {"massimo": 90, "minimo": 70}}) == (90, 70)
    for strano in ({"massimo": 87, "minimo": 86}, {"massimo": 101}, {"massimo": "x"}, "boh"):
        assert carica.soglie({"limite_carica": strano}) == (87, 80)
    assert [carica.decidi(x, 87, 80) for x in (96, 87, 85, 80, 50)] == [False, False, None, True, True]


def test_ferma_al_massimo_con_adb_root():
    adb = AdbFinto(96)
    lim = limitatore(adb)
    lim.giro()
    assert not adb.accesa and adb.root
    assert ["-s", "T1", "root"] in adb.comandi
    assert not any(c[:2] == ["-s", "Q1"] and c[2] != "shell" for c in adb.comandi)   # il Quest non si tocca
    assert lim.stato["T1"] == {"livello": 96, "carica": False, "alle": lim.stato["T1"]["alle"]}
    adb.comandi.clear()
    lim.giro()   # già ferma: nessuna scrittura
    assert not any("echo" in " ".join(c) for c in adb.comandi)


def test_tra_le_soglie_non_cambia_e_al_minimo_riparte():
    adb = AdbFinto(84, accesa=False, root=True)
    lim = limitatore(adb)
    lim.giro()
    assert not adb.accesa
    adb.livello = 80
    lim.giro()
    assert adb.accesa
    adb.livello = 85
    lim.giro()
    assert adb.accesa   # in salita tra le soglie resta accesa fino all'87
    adb.livello = 87
    lim.giro()
    assert not adb.accesa


def test_spento_riaccende_la_carica():
    adb = AdbFinto(95, accesa=False, root=True)
    limitatore(adb, {"limite_carica": False}).giro()
    assert adb.accesa


def test_root_che_non_riesce_si_riprova_dopo():
    adb = AdbFinto(96, root_riesce=False)
    lim = limitatore(adb)
    lim.giro()
    lim.giro()
    assert adb.accesa
    assert sum(c == ["-s", "T1", "root"] for c in adb.comandi) == 1   # non a ogni giro


def test_senza_adb():
    lim = limitatore(lambda argomenti, attesa=15: (-1, "adb non trovato"))
    lim.giro()
    assert lim.stato == {}


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
