"""HTTPS in rete di casa per Jarvis XR (il Quest 3 apre la realtà mista e il microfono solo da pagine https:// o da
localhost). Il pannello genera da solo un certificato per gli indirizzi del PC e serve le stesse pagine e API anche
sulla porta 47443 in HTTPS: niente cavo, niente Tailscale. Il visore la prima volta avvisa che il certificato non è
di un'autorità ("Avanzate" > "Procedi"), poi se lo ricorda. Il certificato si rifà da solo se cambiano gli indirizzi
del PC (e allora il visore lo richiede una volta).

File in server/xr-certificato/ (fuori da git). Serve il pacchetto `cryptography` (in requirements-jarvis.txt).

Dal 2026-12-06 lo stesso certificato protegge anche il tablet in Wi-Fi (idea dall'abbinamento di PhoneBox, riscritta):
il tablet fissa l'impronta della chiave pubblica (SHA-256 della SubjectPublicKeyInfo) e accetta solo quella. Per
questo la chiave privata resta la stessa quando il certificato si rifà per un IP nuovo: cambia il certificato, non
l'impronta, e il tablet non va riabbinato.
"""
import datetime
import hashlib
import hmac
import ipaddress
import json
import socket
import ssl
from pathlib import Path

PORTA_XR = 47443
CARTELLA = Path(__file__).resolve().parent / "xr-certificato"


def _nomi(indirizzi):
    nome_pc = socket.gethostname().lower()
    nomi = {"localhost", nome_pc, nome_pc + ".local"}
    ip = {"127.0.0.1"}
    for a in indirizzi or ():
        s = str(a).split("%", 1)[0].strip()   # gli IPv6 link-local possono portare lo scope (%eth0)
        if not s:
            continue
        try:
            ip.add(str(ipaddress.ip_address(s)))
        except ValueError:
            continue
    return sorted(nomi), sorted(ip)


def _scrivi_atomico(percorso: Path, dati: bytes):
    tmp = percorso.with_name(percorso.name + ".tmp")
    tmp.write_bytes(dati)
    import os
    os.replace(tmp, percorso)


def _restringi_permessi(chiave_path: Path):
    """Su Windows limita l'accesso alla chiave privata all'utente corrente (best-effort)."""
    import os
    import sys
    if sys.platform != "win32":
        try:
            os.chmod(chiave_path, 0o600)
        except OSError:
            pass
        return
    try:
        import subprocess
        utente = os.environ.get("USERNAME")
        if utente:
            subprocess.run(["icacls", str(chiave_path), "/inheritance:r", "/grant:r", f"{utente}:(R,W)"],
                           capture_output=True, timeout=5, creationflags=0x08000000)
    except Exception:
        pass


def certificato(indirizzi, cartella=CARTELLA):
    """(file del certificato, file della chiave), rifatti se mancano, scadono a breve o cambiano gli indirizzi."""
    cartella.mkdir(parents=True, exist_ok=True)
    crt, key, info = cartella / "jarvis-xr.crt", cartella / "jarvis-xr.key", cartella / "indirizzi.json"
    nomi, ip = _nomi(indirizzi)
    from cryptography import x509
    try:
        if crt.exists() and key.exists() and json.loads(info.read_text(encoding="utf-8")) == {"nomi": nomi, "ip": ip}:
            esistente = x509.load_pem_x509_certificate(crt.read_bytes())
            scade = getattr(esistente, "not_valid_after_utc", None)
            if scade is None:
                scade = esistente.not_valid_after.replace(tzinfo=datetime.timezone.utc)
            if scade > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30):
                return crt, key
    except (OSError, ValueError):
        pass
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    chiave = None
    try:   # la chiave di prima, se c'è: l'impronta fissata sul tablet resta valida
        chiave = serialization.load_pem_private_key(key.read_bytes(), password=None)
        if not isinstance(chiave, rsa.RSAPrivateKey):
            chiave = None
    except (OSError, ValueError, TypeError):
        chiave = None
    if chiave is None:
        chiave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Jarvis XR (" + nomi[-1] + ")")])
    ora = datetime.datetime.now(datetime.timezone.utc)
    alt = [x509.DNSName(n) for n in nomi] + [x509.IPAddress(ipaddress.ip_address(a)) for a in ip]
    cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(chiave.public_key())
            .serial_number(x509.random_serial_number())
            # 390 giorni: sotto il limite ATS/TLS di Apple (398 giorni)
            .not_valid_before(ora - datetime.timedelta(days=1)).not_valid_after(ora + datetime.timedelta(days=390))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(chiave, hashes.SHA256()))
    _scrivi_atomico(key, chiave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                              serialization.NoEncryption()))
    _restringi_permessi(key)
    _scrivi_atomico(crt, cert.public_bytes(serialization.Encoding.PEM))
    _scrivi_atomico(info, json.dumps({"nomi": nomi, "ip": ip}).encode("utf-8"))
    return crt, key


def contesto(indirizzi, cartella=CARTELLA):
    crt, key = certificato(indirizzi, cartella)
    return _contesto(crt, key)


def _contesto(crt, key):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.minimum_version = ssl.TLSVersion.TLSv1_2
    c.load_cert_chain(crt, key)
    return c


def contesto_esistente(cartella=CARTELLA):
    """Il contesto TLS col certificato che il pannello ha già fatto, senza rifarlo (per Jarvis, che gira in un altro
    processo); None se non c'è ancora."""
    crt, key = cartella / "jarvis-xr.crt", cartella / "jarvis-xr.key"
    if not (crt.exists() and key.exists()):
        return None
    return _contesto(crt, key)


def impronta(cartella=CARTELLA):
    """SHA-256 (esadecimale minuscolo) della chiave pubblica del certificato, quella che il tablet fissa; "" se il
    certificato non c'è."""
    crt = cartella / "jarvis-xr.crt"
    try:
        dati = crt.read_bytes()
    except OSError:
        return ""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    spki = x509.load_pem_x509_certificate(dati).public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(spki).hexdigest()


def codice_controllo(impronta_hex, nonce):
    """Le 6 cifre che tablet e PC mostrano durante l'abbinamento in Wi-Fi. Legano l'impronta che il tablet ha visto
    al nonce che il tablet ha scelto dopo averla vista: chi si mettesse in mezzo con un altro certificato farebbe
    comparire sul tablet un codice diverso da quello del PC. Stesso calcolo in Sicurezza.java."""
    h = hashlib.sha256(f"{impronta_hex}:{nonce}".encode("utf-8")).digest()
    return f"{int.from_bytes(h, 'big') % 1_000_000:06d}"


def firma_conferma(token, nonce, impronta_hex):
    """Prova che questo PC conosce la chiave del tablet, senza mandarla: HMAC-SHA256(chiave, nonce:impronta).
    Serve a un tablet già abbinato che non ha ancora l'impronta (o la vede cambiata): la verifica col suo token e,
    se torna, fissa l'impronta. Contiene l'impronta, quindi non serve a un intermediario con un altro certificato."""
    return hmac.new(token.encode("utf-8"), f"symbiodeck:{nonce}:{impronta_hex}".encode("utf-8"),
                    hashlib.sha256).hexdigest()


def avvolgi(server, ctx):
    """Il server ascolta in TLS; la stretta di mano si fa nel thread della richiesta (un client lento non blocca
    gli altri)."""
    server.socket = ctx.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    finish = server.finish_request

    def finish_request(request, client_address):
        try:
            request.settimeout(15)
            request.do_handshake()
            request.settimeout(60)
        except (ssl.SSLError, OSError):
            return   # certificato rifiutato, client sparito: niente da rispondere
        finish(request, client_address)
    server.finish_request = finish_request
    return server
