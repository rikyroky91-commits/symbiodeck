r"""Alexa in un processo a parte, con un Python più nuovo di quello del pannello (dal 2026-11-29).

aioamazondevices dalla 0.8 vuole Python 3.12 o più nuovo, mentre il pannello gira sul Python 3.11 dove sono
installate le librerie di Jarvis (Whisper, CUDA...): spostarle tutte non vale la pena per tre comandi ad Alexa.
casa.py (_AlexaEsterna) avvia questo file con `py -3.12` (o più nuovo), con la libreria in server/casa-librerie
(`py -3.12 -m pip install --target server\casa-librerie -r requirements-casa.txt`), e gli parla con una riga
JSON per richiesta:

    entra: {"id": 3, "op": "testo", "args": {"seriale": "G0...", "comando": "spegni la tv"}}
    esce:  {"id": 3, "ok": true, "risultato": null}   oppure   {"id": 3, "ok": false, "errore": "Tipo: motivo"}

Operazioni: verifica, accedi, accedi_inizia, accedi_codice, ripristina, dispositivi, testo, chiama (il resto:
casa.METODI), chiudi. La password arriva solo per "accedi" e "accedi_inizia", dal tubo (mai dalla riga di comando)
e non si scrive da nessuna parte. Lo stdout è riservato alle risposte: quello che la libreria stampasse finisce su
stderr.
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import casa  # noqa: E402  (solo libreria standard in cima: va anche qui)

sys.path.insert(0, str(casa.LIBRERIE))   # aioamazondevices installata lì (vedi requirements-casa.txt)


async def principale(cartella):
    uscita = sys.stdout
    sys.stdout = sys.stderr
    alexa = casa._Alexa(cartella)
    echo = {}                       # seriale -> oggetto della libreria

    async def esegui(op, a):
        if op == "verifica":
            import aioamazondevices  # noqa: F401
            import aiohttp  # noqa: F401
            return {"python": sys.version.split()[0]}
        if op == "accedi":
            return await alexa.accedi(a["email"], a["password"], a["otp"])
        if op == "accedi_inizia":     # accesso in due passi: il codice arriva dopo, per SMS o email
            return await alexa.accedi_inizia(a["email"], a["password"])
        if op == "accedi_codice":
            return await alexa.accedi_codice(a["codice"])
        if op == "ripristina":
            return await alexa.ripristina(a["email"], a["login_data"])
        if op == "dispositivi":
            trovati = await alexa.dispositivi()
            echo.clear()
            echo.update({s: d for s, _, d in trovati})
            return [[s, nome] for s, nome, _ in trovati]
        if op == "testo":
            if a["seriale"] not in echo:
                raise LookupError("Echo non più in elenco: rileggo i dispositivi")
            return await alexa.testo(echo[a["seriale"]], a["comando"])
        if op == "chiama":            # liste, sveglie, sensori, annunci, routine, musica (casa._Alexa.m_*)
            seriale = a.get("seriale")
            if seriale and seriale not in echo:
                raise LookupError("Echo non più in elenco: rileggo i dispositivi")
            return await alexa.chiama(a["metodo"], echo.get(seriale) if seriale else None, a.get("args"))
        if op == "chiudi":
            return await alexa.chiudi()
        raise ValueError(f"operazione sconosciuta: {op}")

    while True:
        riga = await asyncio.to_thread(sys.stdin.readline)
        if not riga:
            break
        try:
            r = json.loads(riga)
        except ValueError:
            continue
        try:
            risposta = {"id": r.get("id"), "ok": True, "risultato": await esegui(r.get("op"), r.get("args") or {})}
        except Exception as e:
            risposta = {"id": r.get("id"), "ok": False, "errore": casa._breve(e)}
        uscita.write(json.dumps(risposta, default=str) + "\n")   # solo ASCII: lo stdout di un tubo è in cp1252
        uscita.flush()
        if r.get("op") == "chiudi":
            break
    try:
        await alexa.chiudi()
    except Exception:
        pass


if __name__ == "__main__":
    asyncio.run(principale(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent))
