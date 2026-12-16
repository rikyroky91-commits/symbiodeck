"""Diagnostica locale e configurazione MCP pronta per SymbioDeck / Jarvis (idea da DeskDive).

Non invia mai credenziali, prompt o fotogrammi dello schermo verso l'esterno: esegue solo verifiche locali.

    python -m jarvis.dottore
    python -m jarvis.dottore --json
    python -m jarvis.dottore --mcp-config
"""
import importlib.util
import json
import os
import shutil
import socket
import sys
import time
from pathlib import Path

QUI = Path(__file__).resolve().parent
SERVER = QUI.parent
RADICE_PREDEFINITA = SERVER.parent


def _porta_aperta(porta: int, attesa: float = 0.25) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(porta)), timeout=attesa):
            return True
    except OSError:
        return False


def _ha_chiave_gemini(radice: Path) -> bool:
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return True
    for nome_file in ("jarvis.json",):
        cfg = radice / "server" / "jarvis-dati" / nome_file
        if cfg.is_file():
            try:
                dati = json.loads(cfg.read_text(encoding="utf-8"))
                if str(dati.get("gemini_chiave") or dati.get("api_key") or "").strip():
                    return True
            except (OSError, ValueError):
                pass
    return False


def diagnostica(radice=None) -> dict:
    """Esegue verifiche locali di sistema e restituisce un dizionario serializzabile in JSON."""
    root = Path(radice) if radice else RADICE_PREDEFINITA
    checks = []

    def aggiungi(name: str, ok: bool, detail: str, fix: str = ""):
        checks.append({
            "name": name,
            "ok": bool(ok),
            "detail": detail,
            "fix": None if ok else fix,
        })

    # 1. Python >= 3.10
    v = sys.version_info
    aggiungi(
        "python",
        (v.major, v.minor) >= (3, 10),
        f"{v.major}.{v.minor}.{v.micro}",
        "Installa Python 3.10 o superiore",
    )

    # 2. Dipendenze core
    moduli = ("numpy", "PIL", "mss", "onnxruntime", "scipy", "psutil")
    mancanti = [m for m in moduli if importlib.util.find_spec(m) is None]
    aggiungi(
        "dipendenze_core",
        not mancanti,
        "tutte presenti" if not mancanti else f"mancano: {', '.join(mancanti)}",
        f'"{sys.executable}" -m pip install -r "{root / "requirements.txt"}"',
    )

    # 3. Cattura schermo mss (latenza reale in ms)
    try:
        import mss
        t0 = time.perf_counter()
        with mss.mss() as m:
            mons = m.monitors
            if len(mons) > 1:
                _ = m.grab(mons[1])
            ms = (time.perf_counter() - t0) * 1000.0
            n_mon = max(0, len(mons) - 1)
        aggiungi("cattura_schermo", n_mon >= 1, f"{n_mon} monitor, {ms:.1f} ms",
                 "Verifica la sessione grafica attiva")
    except Exception as e:
        aggiungi("cattura_schermo", False, f"errore cattura: {e}",
                 f'"{sys.executable}" -m pip install mss')

    # 4. Overlay Win32 escluso dagli screenshot
    if os.name == "nt":
        try:
            from . import sovrimpressione
            ok_ov = bool(getattr(sovrimpressione, "WDA_EXCLUDEFROMCAPTURE", 0))
            aggiungi("overlay_win32", ok_ov, "WDA_EXCLUDEFROMCAPTURE disponibile",
                     "Verifica server/jarvis/sovrimpressione.py")
        except Exception as e:
            aggiungi("overlay_win32", False, f"errore import overlay: {e}",
                     "Verifica server/jarvis/sovrimpressione.py")
    else:
        aggiungi("overlay_win32", True, f"piattaforma {os.name} (overlay Windows non richiesto)")

    # 5. Chiavi o motori disponibili (solo presenza booleana, mai segreti)
    gemini_ok = _ha_chiave_gemini(root)
    claude_ok = bool(shutil.which("claude"))
    ollama_ok = _porta_aperta(11434, 0.25)
    motori = []
    if gemini_ok:
        motori.append("gemini")
    if claude_ok:
        motori.append("claude-cli")
    if ollama_ok:
        motori.append("ollama")
    aggiungi(
        "chiavi_o_motori",
        bool(motori),
        ", ".join(motori) if motori else "nessun motore rilevato (Gemini / Claude CLI / Ollama)",
        "Imposta GEMINI_API_KEY, installa Claude Code CLI o avvia Ollama su 127.0.0.1:11434",
    )

    # 6. Porte locali SymbioDeck (informativo: pronto se in ascolto o libero)
    p_pan = _porta_aperta(47800, 0.15)
    p_jar = _porta_aperta(47802, 0.15)
    aggiungi(
        "porte_locali",
        True,
        f"pannello(47800)={'attivo' if p_pan else 'spento'}, jarvis(47802)={'attivo' if p_jar else 'spento'}",
    )

    # 7. Launcher Windows portatile
    exe_ok = (root / "Symbiodeck.exe").is_file()
    aggiungi(
        "launcher_exe",
        exe_ok,
        "Symbiodeck.exe presente" if exe_ok else "Symbiodeck.exe assente nella radice",
        f'"{sys.executable}" "{root / "server" / "app_desktop.py"}" --crea-exe --portabile',
    )

    next_steps = []
    for c in checks:
        if c["fix"] and c["fix"] not in next_steps:
            next_steps.append(c["fix"])
    status = "ok" if not next_steps else "issues"
    if not next_steps:
        next_steps.append(f'"{sys.executable}" -m jarvis.dottore --mcp-config')
    return {"status": status, "checks": checks, "next_steps": next_steps}


def config_mcp(python_exe=None, radice=None) -> dict:
    """Restituisce snippet MCP stdio non distruttivi per Claude Code / Cursor, OpenCode e Codex."""
    py = str(python_exe or sys.executable)
    root = Path(radice) if radice else RADICE_PREDEFINITA
    schermo_script = str(root / "server" / "jarvis" / "schermo_mcp.py")
    jarvis_script = str(root / "server" / "jarvis" / "jarvis_mcp.py")

    claude_cursor = {
        "mcpServers": {
            "symbiodeck-schermo": {"command": py, "args": [schermo_script]},
            "symbiodeck-jarvis": {"command": py, "args": [jarvis_script]},
        }
    }
    opencode = {
        "mcp": {
            "servers": {
                "symbiodeck-schermo": {"type": "local", "command": [py, schermo_script]},
                "symbiodeck-jarvis": {"type": "local", "command": [py, jarvis_script]},
            }
        }
    }
    py_toml = py.replace("\\", "\\\\")
    sch_toml = schermo_script.replace("\\", "\\\\")
    jar_toml = jarvis_script.replace("\\", "\\\\")
    codex_toml = (
        f'[mcp_servers.symbiodeck_schermo]\ncommand = "{py_toml}"\nargs = ["{sch_toml}"]\n\n'
        f'[mcp_servers.symbiodeck_jarvis]\ncommand = "{py_toml}"\nargs = ["{jar_toml}"]\n'
    )
    return {
        "claude_cursor": claude_cursor,
        "opencode": opencode,
        "codex_toml": codex_toml,
    }


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--mcp-config" in args:
        cfg = config_mcp()
        if "--format" in args:
            idx = args.index("--format")
            fmt = args[idx + 1] if idx + 1 < len(args) else "json"
            if fmt == "toml":
                print(cfg["codex_toml"])
                return 0
        print(json.dumps(cfg, indent=2, ensure_ascii=False))
        return 0

    rep = diagnostica()
    if "--json" in args:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print(f"SymbioDeck dottore — stato: {rep['status']}")
        for c in rep["checks"]:
            tag = "ok" if c["ok"] else "manca"
            print(f"[{tag}] {c['name']}: {c['detail']}")
            if c["fix"]:
                print(f"  Fix: {c['fix']}")
    return 0 if rep["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
