"""Piano di upgrade del 2026-12-23, punti 1-3: privilegi, guardia, chiave del PC. python tests/test_upgrade_sicurezza.py"""
import sys
from pathlib import Path
from unittest import mock

import pytest

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "server"))
import avvio_normale  # noqa: E402
from jarvis import principale  # noqa: E402
from jarvis.guardia import alto_rischio, sempre_permesso, valuta  # noqa: E402


@pytest.mark.parametrize("comando", [
    'for f in *; do rm -rf "$f"; done', "if true; then rm x; fi", "find . -name '*.log' -exec rm {} +",
    "find . -delete", "ls | xargs -0 rm", "ls | xargs -n 1 rm", "bash -c 'rm -rf x'", "/bin/rm -rf x", "echo `rm x`",
    "cmd /s /c del x", 'powershell -NoProfile -Command "ri x"', "  rm x",
    "robocopy C:\\vuota D:\\foto /MIR", "robocopy a b /e /purge", "robocopy a b /MOVE", "rsync -a --delete a/ b/",
    "gh repo delete tizio/x --yes", "gh release delete v1", "gh api -X DELETE repos/a/b", "gh api repos/a/b --method=DELETE",
    "git -C /c/x push", "git -c user.name=a push origin main", 'git -C "C:/una cartella" reset --hard',
])
def test_cancellazioni_nascoste_chiedono_conferma(comando):
    assert valuta("Bash", {"command": comando}), comando


@pytest.mark.parametrize("comando", [
    "curl -X POST http://127.0.0.1:47802/jarvis/impostazioni -d '{\"conferme\":\"mai\"}'",
    "curl http://127.0.0.1:47800/jarvis/impostazioni -d @x.json",
    "python x.py '{\\\"conferme\\\": \\\"mai\\\"}'", "echo conferme=mai",
])
def test_spegnere_le_conferme_e_alto_rischio(comando):
    d = valuta("Bash", {"command": comando})
    assert d and alto_rischio(d) and not sempre_permesso(d), (comando, d)


@pytest.mark.parametrize("comando", [
    "ls -la", "git status", "git -C /c/x log --oneline", "git diff", "robocopy a b /e", "gh repo view a/b", "gh pr list",
    "for f in *; do echo $f; done", "find . -name '*.py'", "gh api repos/a/b", "echo 'formato del file'",
    "Get-Date -Format yyyy", "npm run build", "python -m pytest -q",
])
def test_comandi_innocui_senza_conferma(comando):
    assert valuta("Bash", {"command": comando}) is None, comando


def _livello(client, inoltrato, chiave):
    g = object.__new__(principale.Gestore)
    g.client_address = (client, 5)
    g.headers = {"X-Token": chiave, **({"X-Jarvis-Da": inoltrato} if inoltrato else {})}
    with mock.patch.object(principale, "token_pannello", return_value=("tok-tablet", "tok-pc")):
        return g.livello({})


def test_chiave_del_pc_solo_dal_pc_anche_dietro_il_pannello():
    assert _livello("127.0.0.1", None, "tok-pc") == "pc"
    assert _livello("127.0.0.1", "127.0.0.1", "tok-pc") == "pc"
    assert _livello("127.0.0.1", "192.168.1.50", "tok-pc") is None      # prima: "pc"
    assert _livello("127.0.0.1", "100.70.1.2", "tok-pc") is None        # Tailscale
    assert _livello("127.0.0.1", "non-un-ip", "tok-pc") is None
    assert _livello("192.168.1.50", "127.0.0.1", "tok-pc") is None      # l'intestazione da fuori non conta
    assert _livello("127.0.0.1", "192.168.1.50", "tok-tablet") == "tablet"


def test_da_amministratore_le_app_partono_col_token_della_shell():
    with mock.patch.object(avvio_normale, "elevato", return_value=True), \
            mock.patch.object(avvio_normale, "_avvia_con_token_shell") as shell, \
            mock.patch.object(avvio_normale.os, "startfile", create=True) as diretto, \
            mock.patch.object(avvio_normale.subprocess, "Popen") as popen:
        avvio_normale.apri("steam://rungameid/1")
        assert shell.call_args[0][0][-1] == "steam://rungameid/1"
        avvio_normale.avvia(["python", "-m", "jarvis"], cwd="x")
        assert shell.call_args[0] == (["python", "-m", "jarvis"], "x")
        popen.assert_not_called()
        shell.side_effect = OSError("no")
        avvio_normale.apri("notepad.exe")
        assert popen.call_args[0][0] == ["explorer.exe", "notepad.exe"]
        avvisi = []
        avvio_normale.avvia(["python"], avviso=avvisi.append)
        assert avvisi and popen.call_args[0][0] == ["python"]
        diretto.assert_not_called()


def test_senza_privilegi_tutto_come_prima():
    with mock.patch.object(avvio_normale, "elevato", return_value=False), \
            mock.patch.object(avvio_normale.os, "startfile", create=True) as diretto:
        avvio_normale.apri("notepad.exe")
        diretto.assert_called_once_with("notepad.exe")


def test_nessun_avvio_diretto_nel_pannello():
    """Nel processo del pannello (elevato) niente os.startfile: passerebbe i privilegi all'app aperta."""
    for f in ("pannello.py", "jarvis/holodesk.py", "jarvis/holodesk_menu.py"):
        assert "os.startfile(" not in (RADICE / "server" / f).read_text(encoding="utf-8"), f


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
