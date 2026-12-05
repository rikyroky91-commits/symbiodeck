"""Consente dal PC stesso (come le impostazioni del pannello) le richieste di collegamento di Jarvis XR in attesa.
Uso: python strumenti/consenti_vetrina.py [ip]   (senza ip: elenca soltanto). La chiave del PC non viene stampata."""
import json, pathlib, sys, urllib.request

CFG = pathlib.Path(__file__).resolve().parents[2] / "pc-panel" / "server" / "config.json"
cfg = json.loads(CFG.read_text(encoding="utf-8"))
base = "http://127.0.0.1:47800"


def chiama(percorso, dati=None):
    req = urllib.request.Request(base + percorso, data=None if dati is None else json.dumps(dati).encode(),
                                 headers={"X-Token": cfg["token_pc"], "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=5).read())


richieste = chiama("/api/pc/stato")["app_jarvis"]["xr"]["richieste"]
print("in attesa:", [(r.get("ip"), r.get("codice")) for r in richieste])
if len(sys.argv) > 1:
    for r in richieste:
        if r.get("ip") == sys.argv[1]:
            print("consento", r["ip"], chiama("/api/xr/consenti", {"id": r["id"], "ok": True}))
