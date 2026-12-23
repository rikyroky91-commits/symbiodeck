"""Esportazione e ripristino cifrato della configurazione (FEAT-16).

Usa PBKDF2-HMAC-SHA256 (600.000 iterazioni) + AES-256-GCM con AAD su formato e iterazioni.
Di default esclude credenziali, chiavi API e certificati TLS; i segreti si includono solo su
richiesta esplicita dell'utente. Solo i file JSON nella allowlist possono essere scritti.
"""
import base64
import json
import os
import secrets
import time
import zlib
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

FORMATO = "symbiodeck-backup-v1"
ITERAZIONI = 600_000
MIN_ITERAZIONI = 100_000
MAX_ITERAZIONI = 2_000_000
MAX_COMPRESSO = 4 * 1024 * 1024
MAX_APERTO = 8 * 1024 * 1024

FILE_BASE = (
    "config.json",
    "jarvis.json",
    "abitudini.json",
    "partite.json",
    "modello-locale.json",
    "jarvis-dati/fatti.json",
    "jarvis-dati/lezioni.json",
    "jarvis-dati/diario.json",
    "jarvis-dati/promemoria.json",
    "jarvis-dati/permessi.json",
)
FILE_SEGRETI = (
    "casa-login.json",
    "jarvis-dati/muse.json",
    "jarvis-dati/gemini.json",
)
TUTTI_CONSENTITI = frozenset(FILE_BASE + FILE_SEGRETI)


def _chiave(password: str, sale: bytes, iterazioni: int) -> bytes:
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("la password deve avere almeno 8 caratteri")
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=sale, iterations=iterazioni)
    return kdf.derive(password.encode("utf-8"))


def _aad(formato: str, iterazioni: int) -> bytes:
    return f"{formato}:{iterazioni}".encode("utf-8")


def esporta(cartella_server, password: str, includi_segreti: bool = False) -> dict:
    """Raccoglie i file consentiti da `cartella_server`, comprime e cifra con AES-256-GCM."""
    radice = Path(cartella_server)
    elenco = FILE_BASE + (FILE_SEGRETI if includi_segreti else ())
    file_raccolti = {}
    for rel in elenco:
        p = radice / rel
        if p.is_file():
            file_raccolti[rel] = p.read_text(encoding="utf-8")
    pacchetto = json.dumps(
        {"file": file_raccolti, "segreti": bool(includi_segreti)},
        ensure_ascii=False,
    ).encode("utf-8")
    compresso = zlib.compress(pacchetto, level=6)
    sale = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    chiave = _chiave(password, sale, ITERAZIONI)
    cifrato = AESGCM(chiave).encrypt(nonce, compresso, _aad(FORMATO, ITERAZIONI))
    return {
        "formato": FORMATO,
        "creato": int(time.time()),
        "iterazioni": ITERAZIONI,
        "sale": base64.b64encode(sale).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "dati": base64.b64encode(cifrato).decode("ascii"),
        "quanti": len(file_raccolti),
    }


def _decodifica_b64(valore, nome: str) -> bytes:
    if not isinstance(valore, str) or not valore:
        raise ValueError(f"campo '{nome}' mancante nel backup")
    try:
        return base64.b64decode(valore, validate=True)
    except Exception as e:
        raise ValueError(f"campo '{nome}' non valido") from e


def importa(cartella_server, inviluppo: dict, password: str, includi_segreti: bool = False) -> dict:
    """Decifra, verifica l'allowlist e ripristina atomicamente i file in `cartella_server`."""
    if not isinstance(inviluppo, dict) or inviluppo.get("formato") != FORMATO:
        raise ValueError("formato di backup non riconosciuto")
    try:
        iterazioni = int(inviluppo.get("iterazioni", 0))
    except (TypeError, ValueError) as e:
        raise ValueError("iterazioni non valide") from e
    if not MIN_ITERAZIONI <= iterazioni <= MAX_ITERAZIONI:
        raise ValueError("numero di iterazioni fuori intervallo")
    sale = _decodifica_b64(inviluppo.get("sale"), "sale")
    nonce = _decodifica_b64(inviluppo.get("nonce"), "nonce")
    cifrato = _decodifica_b64(inviluppo.get("dati"), "dati")
    if len(sale) != 16 or len(nonce) != 12:
        raise ValueError("parametri crittografici non validi")
    if len(cifrato) > MAX_COMPRESSO + 16:
        raise ValueError("backup troppo grande")

    chiave = _chiave(password, sale, iterazioni)
    try:
        compresso = AESGCM(chiave).decrypt(nonce, cifrato, _aad(FORMATO, iterazioni))
    except InvalidTag as e:
        raise ValueError("password sbagliata o backup danneggiato") from e

    decomp = zlib.decompressobj()
    try:
        aperto = decomp.decompress(compresso, MAX_APERTO + 1)
    except zlib.error as e:
        raise ValueError("backup compresso danneggiato") from e
    if len(aperto) > MAX_APERTO or decomp.unconsumed_tail:
        raise ValueError("backup decompresso troppo grande")

    try:
        pacchetto = json.loads(aperto.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise ValueError("contenuto del backup non valido") from e
    if not isinstance(pacchetto, dict) or not isinstance(pacchetto.get("file"), dict):
        raise ValueError("struttura del backup non valida")

    radice = Path(cartella_server).resolve()
    da_scrivere = {}
    for rel, testo in pacchetto["file"].items():
        if rel not in TUTTI_CONSENTITI:
            raise ValueError(f"percorso non consentito nel backup: {rel}")
        if rel in FILE_SEGRETI and not includi_segreti:
            continue
        if not isinstance(testo, str):
            raise ValueError(f"contenuto non testuale per {rel}")
        try:
            json.loads(testo)
        except ValueError as e:
            raise ValueError(f"JSON non valido per {rel}") from e
        dest = (radice / rel).resolve()
        if radice not in dest.parents:
            raise ValueError(f"percorso fuori cartella: {rel}")
        da_scrivere[rel] = (dest, testo)

    ripristinati = []
    for rel in sorted(da_scrivere):
        dest, testo = da_scrivere[rel]
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        tmp.write_text(testo, encoding="utf-8")
        os.replace(tmp, dest)
        ripristinati.append(rel)
    return {"ripristinati": ripristinati}
