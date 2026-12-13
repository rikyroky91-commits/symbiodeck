"""App più usate per la fila del tablet (server/uso_app.py, dal 2026-12-12). Gira anche fuori da Windows:
python tests/test_uso_app.py"""
import codecs
import shutil
import struct
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import uso_app  # noqa: E402

TMP = Path(__file__).resolve().parent / "_tmp_uso_app"

CHROME = {"lnk": r"C:\Start\Google Chrome.lnk", "nome": "Google Chrome",
          "exe": r"C:\Program Files\Google\Chrome\Application\chrome.exe", "aumid": "Chrome"}
FIREFOX = {"lnk": r"C:\Start\Firefox.lnk", "nome": "Firefox", "exe": r"C:\Program Files\Mozilla Firefox\firefox.exe",
           "aumid": "308046B0AF4A39CB"}
STEAM = {"lnk": r"C:\Start\Steam\Steam.lnk", "nome": "Steam", "exe": r"C:\Program Files (x86)\Steam\steam.exe", "aumid": ""}
FILE_EXPLORER = {"lnk": r"C:\Start\File Explorer.lnk", "nome": "File Explorer", "exe": r"C:\Windows\explorer.exe",
                 "aumid": "Microsoft.Windows.Explorer"}
FC = {"nome": "EA SPORTS FC 27 Demo", "target": "steam://rungameid/123",
      "cartella": r"J:\SteamLibrary\steamapps\common\EA SPORTS FC 27 Demo"}
CLAUDE = {"nome": "Claude", "target": "shell:AppsFolder\\Claude_pzs8sxrjxfjjc!Claude"}
ESPLORA = {"nome": "Esplora file", "target": "shell:AppsFolder\\Microsoft.Windows.Explorer"}


def _ric(esistenti=()):
    return uso_app.Riconoscitore([CHROME, FIREFOX, STEAM, FILE_EXPLORER], [FC], [CLAUDE, ESPLORA],
                                 esiste=lambda p: p in esistenti)


def test_riconosce_le_app():
    r = _ric({r"J:\games\Phantom Blade Zero\PBZ.exe"})
    assert r.voce(r"C:\Program Files\Mozilla Firefox\firefox.exe", "308046B0AF4A39CB")["target"] == FIREFOX["lnk"]
    assert r.voce(CHROME["exe"], "")["nome"] == "Google Chrome", "senza AppID vale l'exe del collegamento"
    assert r.voce(r"C:\Program Files\WindowsApps\Claude\claude-desktop.exe", "Claude_pzs8sxrjxfjjc!Claude") == \
        {"target": CLAUDE["target"], "nome": "Claude"}
    assert r.voce(r"J:\SteamLibrary\steamapps\common\EA SPORTS FC 27 Demo\FC27.exe")["target"] == FC["target"]
    assert r.voce(r"J:\games\Phantom Blade Zero\PBZ.exe") == {"target": r"J:\games\Phantom Blade Zero\PBZ.exe",
                                                             "nome": "PBZ"}
    assert r.voce(r"C:\non\esiste.exe") is None
    senza_collegamento = uso_app.Riconoscitore([], [], [ESPLORA])
    assert senza_collegamento.voce("", "Microsoft.Windows.Explorer")["target"] == ESPLORA["target"]
    assert r.voce("", "Altro_abc!App") == {"target": "shell:AppsFolder\\Altro_abc!App", "nome": "App"}


def test_ignora_sistema_e_strumenti_degli_assistenti():
    """«ignora app come prompt di comandi che lo usi tu quando scrivi le app»"""
    r = _ric({r"C:\Windows\System32\cmd.exe", r"C:\Python\python.exe"})
    for exe in (r"C:\Windows\System32\cmd.exe", r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                r"C:\Program Files\PowerShell\7\pwsh.exe", r"C:\Program Files\Git\usr\bin\mintty.exe",
                r"C:\Python\python.exe", r"C:\Windows\explorer.exe", r"C:\Program Files\nodejs\node.exe"):
        assert r.voce(exe) is None, exe
        assert uso_app.ignorata(exe), exe
    assert r.voce("", "Microsoft.WindowsTerminal_8wekyb3d8bbwe!App") is None
    assert r.voce("", "windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft.windows.immersivecontrolpanel") is None
    # un'app dello Store ospitata da un processo "di sistema" conta lo stesso
    assert not uso_app.ignorata(r"C:\Windows\explorer.exe", "Qualcosa_abc!App")



def test_pezzi_di_windows_e_steam_fuori_anche_se_gia_contati():
    """2026-12-13: sul tablet uscivano "steamwebhelper" e "ShellHost" tra le più usate, contati prima del filtro."""
    r = _ric({r"C:\Program Files (x86)\Steam\bin\cef\cef.win64\steamwebhelper.exe", r"C:\Windows\System32\ShellHost.exe"})
    for exe in (r"C:\Program Files (x86)\Steam\bin\cef\cef.win64\steamwebhelper.exe", r"C:\Windows\System32\ShellHost.exe"):
        assert uso_app.ignorata(exe) and r.voce(exe) is None, exe
    propri = [(r"C:\Program Files (x86)\Steam\bin\cef\cef.win64\steamwebhelper.exe", "steamwebhelper", 9000),
              (r"C:\Windows\System32\ShellHost.exe", "ShellHost", 8000),
              ("steam://rungameid/2694490", "Path of Exile 2", 7000)]
    assert [a["nome"] for a in uso_app.scegli(propri, [], r, [])] == ["Path of Exile 2"]

def test_conto_classifica_e_pulizia():
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    u = uso_app.Uso(TMP / "uso.json")
    oggi = date.today()
    vecchio = (oggi - timedelta(days=40)).isoformat()
    fuori = (oggi - timedelta(days=25)).isoformat()
    a, b = {"target": "A", "nome": "App A"}, {"target": "B", "nome": "App B"}
    u.conta(a, 100)
    u.conta(b, 300)
    u.conta(a, 500, giorno=(oggi - timedelta(days=3)).isoformat())
    u.conta(b, 9999, giorno=fuori)          # oltre le 3 settimane: non conta
    u.conta({"target": "C", "nome": "C"}, 50, giorno=vecchio)
    assert u.classifica() == [("A", "App A", 600), ("B", "App B", 300)]
    u.salva()
    assert vecchio not in u.giorni and fuori in u.giorni, "si tengono 35 giorni"
    di_nuovo = uso_app.Uso(TMP / "uso.json")
    assert di_nuovo.classifica() == u.classifica() and "C" not in di_nuovo.nomi
    shutil.rmtree(TMP, ignore_errors=True)


def test_scegli_prima_i_propri_poi_userassist_senza_le_fisse():
    r = _ric({r"J:\games\PBZ.exe", r"C:\Tools\qbittorrent.exe"})
    escludi = [FIREFOX["lnk"], STEAM["lnk"], CHROME["lnk"], CLAUDE["target"], ESPLORA["target"], "Firefox"]
    propri = [(FIREFOX["lnk"], "Firefox", 9000),            # fissa: fuori
              ("steam://rungameid/123", "EA SPORTS FC 27 Demo", 4000),
              (r"J:\games\PBZ.exe", "PBZ", 60)]              # troppo poco per ora
    ua = [("", "308046B0AF4A39CB", 25_000_000),            # Firefox (fissa)
          (r"C:\Windows\System32\cmd.exe", "", 1_400_000),  # strumento: fuori
          (r"J:\SteamLibrary\steamapps\common\EA SPORTS FC 27 Demo\FC27.exe", "", 7_000_000),  # già presa
          (r"C:\Tools\qbittorrent.exe", "", 300_000),
          (r"J:\games\PBZ.exe", "", 100_000),
          ("", "Microsoft.Windows.Explorer", 3_600_000),   # Esplora file fissa, vista dal suo collegamento
          ("", "Chrome", 2_000_000),                        # Chrome fisso, dal suo AppID
          ("", "Altro_abc!Lettore", 50_000)]
    scelte = uso_app.scegli(propri, ua, r, escludi)
    assert [a["nome"] for a in scelte] == ["EA SPORTS FC 27 Demo", "qbittorrent", "PBZ", "Lettore"]
    assert [a["id"] for a in scelte] == ["u0", "u1", "u2", "u3"]
    assert len(uso_app.scegli(propri, ua, r, escludi, quante=2)) == 2
    assert uso_app.scegli([], [], r, escludi) == []
    assert r.voce("", "Microsoft.Windows.Explorer")["target"] == FILE_EXPLORER["lnk"]
    assert FILE_EXPLORER["lnk"].lower() in r.chiavi(ESPLORA["target"]), "stessa app, due nomi"


def _valore_userassist(ms, quando):
    dati = bytearray(72)
    struct.pack_into("<III", dati, 4, 3, 5, ms)
    ft = int((quando - datetime(1601, 1, 1)).total_seconds() * 10_000_000)
    struct.pack_into("<Q", dati, 60, ft)
    return bytes(dati)


def test_voci_di_userassist():
    ora = datetime(2026, 12, 10, 12, 0)
    v = uso_app.voce_userassist(codecs.encode(r"J:\games\PBZ.exe", "rot13"), _valore_userassist(5000, ora))
    assert v[:3] == (r"J:\games\PBZ.exe", "", 5000) and abs((v[3] - ora).total_seconds()) < 1
    v = uso_app.voce_userassist(codecs.encode("Claude_pzs8sxrjxfjjc!Claude", "rot13"), _valore_userassist(7, ora))
    assert v[:3] == ("", "Claude_pzs8sxrjxfjjc!Claude", 7)
    assert uso_app.voce_userassist(codecs.encode(r"C:\x.exe", "rot13"), b"corto") is None
    assert uso_app.voce_userassist(codecs.encode(r"{00000000-0000-0000-0000-000000000000}\x.exe", "rot13"),
                                   _valore_userassist(1, ora)) is None, "cartella sconosciuta"
    assert uso_app.voce_userassist(codecs.encode("UEME_CTLSESSION", "rot13"), _valore_userassist(1, ora))[1] == \
        "UEME_CTLSESSION"   # innocuo: nessun collegamento o app ha questo AppID


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
