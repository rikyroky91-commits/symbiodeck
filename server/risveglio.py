"""Accendere il PC dal tablet (Wake-on-LAN, dal 2026-11-29).

Il tablet resta acceso anche quando il PC dorme: è il posto giusto da cui svegliarlo. Il server gli dice, mentre il
PC è acceso, l'indirizzo MAC della scheda di rete e l'indirizzo di broadcast della rete; il tablet se li salva e, a
PC spento, manda il "pacchetto magico" (6 byte 0xFF e poi 16 volte il MAC, UDP sulle porte 9 e 7).

Qui: quali schede di rete servono al tablet (schede_wol), il pacchetto (pacchetto_magico, usato dalle prove e
identico a quello di Risveglio.java) e, su Windows, cosa manca perché il PC si svegli davvero (diagnosi).
Solo libreria standard + psutil (già richiesto dal pannello).
"""
import ipaddress
import json
import re
import subprocess
import sys
import time

try:
    import psutil
except ImportError:
    psutil = None

SENZA_FINESTRA = 0x08000000  # CREATE_NO_WINDOW
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
# schede virtuali o che non possono svegliare il PC (macchine virtuali, VPN, Bluetooth, WSL...)
VIRTUALI = re.compile(r"vethernet|virtualbox|vmware|hyper-v|loopback|bluetooth|tailscale|zerotier|wsl|docker|"
                      r"vpn|tap-|tun|wireguard|npcap|isatap|teredo|^lo$|^veth|^br-|^virbr", re.I)
WIFI = re.compile(r"wi-?fi|wlan|wireless|802\.11", re.I)


def mac_normale(mac):
    """'aa-bb-cc-dd-ee-ff' o 'aabb.ccdd.eeff' -> 'AA:BB:CC:DD:EE:FF'; ValueError se non è un MAC."""
    cifre = re.sub(r"[^0-9a-fA-F]", "", str(mac or ""))
    if len(cifre) != 12 or cifre.strip("0") == "" or cifre.upper() == "F" * 12:
        raise ValueError(f"MAC non valido: {mac}")
    return ":".join(cifre[i:i + 2] for i in range(0, 12, 2)).upper()


def pacchetto_magico(mac):
    """Il pacchetto che sveglia il PC: FF x6 + MAC x16 (102 byte)."""
    grezzo = bytes.fromhex(mac_normale(mac).replace(":", ""))
    return b"\xff" * 6 + grezzo * 16


def _broadcast(ip, maschera, dato=None):
    if dato:
        return dato
    try:
        return str(ipaddress.ip_network(f"{ip}/{maschera}", strict=False).broadcast_address)
    except ValueError:
        return "255.255.255.255"


def schede_wol(ip_tablet=None, indirizzi=None, stati=None):
    """Le schede di rete del PC con cui il tablet può svegliarlo: [{"nome", "mac", "ip", "broadcast", "wifi"}].
    Con ip_tablet (il tablet arriva in Wi-Fi) prima quelle sulla sua stessa rete; senza (USB) tutte quelle in rete
    locale. `indirizzi` e `stati` sostituiscono psutil nelle prove."""
    if indirizzi is None:
        if psutil is None:
            return []
        try:
            indirizzi, stati = psutil.net_if_addrs(), psutil.net_if_stats()
        except OSError:
            return []
    stati = stati or {}
    link = {-1, 17} | ({int(psutil.AF_LINK)} if psutil else set())   # AF_LINK (-1 su Windows), AF_PACKET (17)
    trovate = []
    for nome, voci in indirizzi.items():
        if VIRTUALI.search(nome):
            continue
        st = stati.get(nome)
        if st is not None and not getattr(st, "isup", True):
            continue
        mac = next((v.address for v in voci if int(v.family) in link), None)
        try:
            mac = mac_normale(mac)
        except ValueError:
            continue
        for v in voci:
            if int(v.family) != 2:   # AF_INET
                continue
            try:
                a = ipaddress.ip_address(v.address)
            except ValueError:
                continue
            if not a.is_private or a.is_loopback or a.is_link_local or a in TAILSCALE:
                continue
            trovate.append({"nome": nome, "mac": mac, "ip": v.address, "wifi": bool(WIFI.search(nome)),
                            "broadcast": _broadcast(v.address, v.netmask or "255.255.255.0",
                                                    getattr(v, "broadcast", None)),
                            "_rete": f"{v.address}/{v.netmask or '255.255.255.0'}"})
            break
    if ip_tablet:
        try:
            t = ipaddress.ip_address(ip_tablet)
            stessa = [s for s in trovate if t in ipaddress.ip_network(s["_rete"], strict=False)]
            if stessa:
                trovate = stessa
        except ValueError:
            pass
    trovate.sort(key=lambda s: (s["wifi"], s["nome"].lower()))   # prima il cavo: dal Wi-Fi quasi mai si sveglia
    for s in trovate:
        s.pop("_rete", None)
    return trovate[:4]


# ---------------------------------------------------------------- diagnosi (Windows)

_PS_DIAGNOSI = r"""
$ErrorActionPreference = 'SilentlyContinue'
$schede = @(Get-NetAdapter | Where-Object { $_.Status -eq 'Up' } | ForEach-Object {
  $p = Get-NetAdapterPowerManagement -Name $_.Name
  $m = Get-NetAdapterAdvancedProperty -Name $_.Name | Where-Object { $_.DisplayName -match 'Magic|magico' } |
       Select-Object -First 1
  [pscustomobject]@{ nome = $_.Name; descrizione = $_.InterfaceDescription; mac = $_.MacAddress
                     magico = [string]$p.WakeOnMagicPacket; proprieta_magico = [string]$m.DisplayValue } })
$armati = @(powercfg /devicequery wake_armed | Where-Object { $_ -and $_ -ne 'NONE' })
$rapido = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power').HiberbootEnabled
[pscustomobject]@{ schede = $schede; armati = $armati; avvio_rapido = $rapido } | ConvertTo-Json -Depth 4 -Compress
"""
_cache = {"t": 0.0, "v": None}


def leggi_diagnosi_grezza():
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _PS_DIAGNOSI],
                       capture_output=True, text=True, timeout=25, creationflags=SENZA_FINESTRA)
    return json.loads(r.stdout or "{}")


def valuta(grezza, schede):
    """Dalla lettura di PowerShell: per ogni scheda usata dal tablet, se può svegliare il PC e cosa manca."""
    elenco = grezza.get("schede") or []
    if isinstance(elenco, dict):
        elenco = [elenco]
    armati = grezza.get("armati") or []
    if isinstance(armati, str):
        armati = [armati]
    armati = [a.strip().lower() for a in armati if a]
    esito = []
    for s in schede:
        info = next((e for e in elenco if mac_normale_o_vuoto(e.get("mac")) == s["mac"]), {})
        descr = str(info.get("descrizione") or "")
        armata = bool(descr) and any(descr.lower() == a or descr.lower() in a for a in armati)
        magico = str(info.get("magico") or "").lower()
        problemi = []
        if not armata:
            problemi.append("Windows non le permette di svegliare il PC (Gestione dispositivi > scheda di rete > "
                            "Risparmio energia: 'Consenti al dispositivo di riattivare il computer')")
        if magico in ("disabled", "unsupported") or str(info.get("proprieta_magico") or "").lower() in (
                "disabled", "disattivato", "disabilitato"):
            problemi.append("il risveglio con pacchetto magico è spento nelle proprietà avanzate della scheda")
        if s["wifi"]:
            problemi.append("è in Wi-Fi: quasi nessuna scheda Wi-Fi sveglia il PC, meglio il cavo")
        esito.append({"nome": s["nome"], "descrizione": descr, "mac": s["mac"], "pronta": not problemi,
                      "problemi": problemi})
    rapido = grezza.get("avvio_rapido")
    return {"schede": esito, "avvio_rapido": None if rapido is None else bool(int(rapido)),
            "nota": "Da sospensione basta Windows; da spento serve anche il BIOS: Wake on LAN (o 'Power on by "
                    "PCI-E') attivo ed ErP/risparmio in standby spento."}


def mac_normale_o_vuoto(mac):
    try:
        return mac_normale(mac)
    except ValueError:
        return ""


def diagnosi(schede=None, massimo=60):
    """Su Windows: le schede del tablet sono pronte a svegliare il PC? Tenuta in memoria per `massimo` secondi."""
    if sys.platform != "win32":
        return None
    if _cache["v"] is not None and time.time() - _cache["t"] < massimo:
        return _cache["v"]
    try:
        v = valuta(leggi_diagnosi_grezza(), schede if schede is not None else schede_wol())
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        v = {"errore": str(e)[:200], "schede": []}
    _cache.update(t=time.time(), v=v)
    return v
