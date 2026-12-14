"""Funzioni HTTP comuni tra pannello.py e jarvis/principale.py: rete locale, auth, CORS e Range."""
import ipaddress
import re
import secrets
from urllib.parse import urlparse

TAILSCALE = ipaddress.ip_network("100.64.0.0/10")   # rete privata di Tailscale (iPhone e Watch da fuori casa)
_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)$")


def rete_locale(ip):
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private or a.is_loopback or a in TAILSCALE
    except ValueError:
        return False


def livello_token(token, client_ip, token_tablet, token_pc):
    """Restituisce 'pc' (chiave PC su loopback), 'tablet' (chiave tablet) oppure None."""
    if not token:
        return None
    try:
        loopback = ipaddress.ip_address(client_ip).is_loopback
    except ValueError:
        loopback = False
    if token_pc and loopback and secrets.compare_digest(token, token_pc):
        return "pc"
    if token_tablet and secrets.compare_digest(token, token_tablet):
        return "tablet"
    return None


def origine_cors(origin):
    """L'origine da mettere in Access-Control-Allow-Origin, o None se viene da un sito esterno."""
    if not origin or origin == "null":
        return None
    try:
        host = urlparse(origin).hostname or ""
    except ValueError:
        return None
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        return origin
    return origin if rete_locale(host) else None


def calcola_range(header_range, totale, max_blocco=None):
    """Interpreta l'header HTTP Range.
    Restituisce (codice, inizio, fine):
      - (200, 0, totale - 1) se non c'è Range (per totale == 0 -> (200, 0, -1))
      - (206, inizio, fine) se valido
      - (416, 0, -1) se fuori dai limiti (es. file vuoto con Range, o inizio >= totale)
    """
    m = _RANGE_RE.match((header_range or "").strip())
    if not m or (not m.group(1) and not m.group(2)):
        return 200, 0, totale - 1
    if totale <= 0:
        return 416, 0, -1
    if m.group(1):
        inizio = int(m.group(1))
        if m.group(2):
            fine = min(int(m.group(2)), totale - 1)
        elif max_blocco:
            fine = min(inizio + max_blocco - 1, totale - 1)
        else:
            fine = totale - 1
    else:
        suffisso = int(m.group(2))
        if suffisso <= 0:
            return 416, 0, -1
        inizio = max(0, totale - suffisso)
        fine = totale - 1
    if inizio >= totale or inizio > fine:
        return 416, 0, -1
    return 206, inizio, fine
