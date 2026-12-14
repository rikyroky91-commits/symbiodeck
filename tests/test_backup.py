"""Test per esportazione e ripristino cifrato AES-256-GCM (FEAT-16)."""
import base64
import json
import sys
import zlib
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "server"
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

import backup  # noqa: E402


def _prepara_server(tmp_path: Path):
    (tmp_path / "jarvis-dati").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config.json").write_text('{"porta": 47800}', encoding="utf-8")
    (tmp_path / "jarvis.json").write_text('{"modello_voce": "gemini"}', encoding="utf-8")
    (tmp_path / "jarvis-dati" / "fatti.json").write_text('{"fatti": ["prova"]}', encoding="utf-8")
    (tmp_path / "casa-login.json").write_text('{"cookie": "segreto"}', encoding="utf-8")
    (tmp_path / "jarvis-dati" / "gemini.json").write_text('{"chiave": "AIza-segreta"}', encoding="utf-8")
    (tmp_path / "jarvis-dati" / "muse.json").write_text('{"chiave": "muse-segreta"}', encoding="utf-8")


def test_roundtrip_senza_segreti(tmp_path: Path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _prepara_server(src)
    dst.mkdir()

    inv = backup.esporta(src, "password-molto-sicura")
    assert inv["formato"] == backup.FORMATO
    assert inv["quanti"] == 3

    res = backup.importa(dst, inv, "password-molto-sicura")
    assert res["ripristinati"] == ["config.json", "jarvis-dati/fatti.json", "jarvis.json"]
    assert json.loads((dst / "jarvis.json").read_text(encoding="utf-8"))["modello_voce"] == "gemini"
    assert not (dst / "casa-login.json").exists()
    assert not (dst / "jarvis-dati" / "gemini.json").exists()


def test_roundtrip_con_segreti(tmp_path: Path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _prepara_server(src)
    dst.mkdir()

    inv = backup.esporta(src, "password-molto-sicura", includi_segreti=True)
    assert inv["quanti"] == 6

    # Senza consenso esplicito in importa, i segreti vengono comunque saltati
    res_no = backup.importa(dst, inv, "password-molto-sicura", includi_segreti=False)
    assert "casa-login.json" not in res_no["ripristinati"]
    assert not (dst / "jarvis-dati" / "gemini.json").exists()

    res_si = backup.importa(dst, inv, "password-molto-sicura", includi_segreti=True)
    assert "casa-login.json" in res_si["ripristinati"]
    assert "jarvis-dati/gemini.json" in res_si["ripristinati"]
    assert json.loads((dst / "jarvis-dati" / "gemini.json").read_text(encoding="utf-8"))["chiave"] == "AIza-segreta"


def test_password_corta_o_sbagliata_o_manomessa(tmp_path: Path):
    _prepara_server(tmp_path)
    with pytest.raises(ValueError, match="almeno 8 caratteri"):
        backup.esporta(tmp_path, "1234567")

    inv = backup.esporta(tmp_path, "password-corretta")
    with pytest.raises(ValueError, match="password sbagliata"):
        backup.importa(tmp_path, inv, "password-sbagliata")

    manomesso = dict(inv, iterazioni=inv["iterazioni"] + 1)
    with pytest.raises(ValueError, match="password sbagliata"):
        backup.importa(tmp_path, manomesso, "password-corretta")


def test_rifiuta_percorsi_fuori_allowlist_e_json_rotto(tmp_path: Path):
    sale = b"0123456789abcdef"
    nonce = b"123456789012"
    chiave = backup._chiave("password-corretta", sale, backup.ITERAZIONI)

    for payload in (
        {"file": {"../evil.txt": "{}"}},
        {"file": {"config.json": "{non-json"}},
    ):
        comp = zlib.compress(json.dumps(payload).encode("utf-8"))
        cifrato = AESGCM(chiave).encrypt(nonce, comp, backup._aad(backup.FORMATO, backup.ITERAZIONI))
        inv = {
            "formato": backup.FORMATO,
            "iterazioni": backup.ITERAZIONI,
            "sale": base64.b64encode(sale).decode("ascii"),
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "dati": base64.b64encode(cifrato).decode("ascii"),
        }
        with pytest.raises(ValueError):
            backup.importa(tmp_path, inv, "password-corretta")


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
