"""Quanto tempo davanti al PC e su cosa, da ActivityWatch (dal 2026-12-11).

ActivityWatch (MPL-2.0, https://activitywatch.net) registra sul PC, in locale, quali app e finestre usi e quando sei
via. Se è installato, Jarvis risponde a "quanto ho giocato oggi?" o "su cosa ho passato la serata?" leggendo la sua
API sul PC (http://127.0.0.1:5600): niente esce di casa e Jarvis non registra niente lui stesso. Senza
ActivityWatch lo strumento lo dice e basta.
"""
import datetime as dt
import json
import urllib.request

URL = "http://127.0.0.1:5600/api/0"

QUERY = [
    'afk = flood(query_bucket(find_bucket("aw-watcher-afk_")));',
    'not_afk = filter_keyvals(afk, "status", ["not-afk"]);',
    'events = flood(query_bucket(find_bucket("aw-watcher-window_")));',
    'events = filter_period_intersect(events, not_afk);',
    'events = merge_events_by_keys(events, ["app"]);',
    'RETURN = sort_by_duration(events);',
]


def periodo(nome, adesso=None):
    """"oggi", "ieri", "settimana" (ultimi 7 giorni) -> (inizio, fine) con il fuso del PC."""
    adesso = adesso or dt.datetime.now().astimezone()
    mezzanotte = adesso.replace(hour=0, minute=0, second=0, microsecond=0)
    nome = (nome or "oggi").strip().lower()
    if nome == "ieri":
        return mezzanotte - dt.timedelta(days=1), mezzanotte
    if nome in ("settimana", "7 giorni", "ultimi 7 giorni"):
        return mezzanotte - dt.timedelta(days=6), adesso
    return mezzanotte, adesso


def _durata(secondi):
    m = int(round(secondi / 60))
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def tempo_per_app(nome_periodo="oggi", url=URL, adesso=None, attesa=5):
    """[(app, secondi)] dalla più usata; ConnectionError se ActivityWatch non risponde."""
    inizio, fine = periodo(nome_periodo, adesso)
    corpo = json.dumps({"timeperiods": [f"{inizio.isoformat()}/{fine.isoformat()}"], "query": QUERY}).encode()
    r = urllib.request.Request(url + "/query/", data=corpo, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=attesa) as risposta:
            dati = json.loads(risposta.read().decode("utf-8"))
    except OSError as e:
        raise ConnectionError(str(e))
    eventi = dati[0] if dati and isinstance(dati[0], list) else []
    tempi = {}
    for e in eventi:
        app = str((e.get("data") or {}).get("app") or "").strip()
        if app.lower().endswith(".exe"):
            app = app[:-4]
        if app:
            tempi[app] = tempi.get(app, 0.0) + float(e.get("duration") or 0)
    return sorted(tempi.items(), key=lambda x: -x[1])


def riassunto(nome_periodo="oggi", quante=8, **k):
    try:
        tempi = tempo_per_app(nome_periodo, **k)
    except ConnectionError:
        return ("ActivityWatch non risponde: non è installato o non è avviato (https://activitywatch.net). "
                "Senza, non so quanto tempo hai passato sulle app.")
    if not tempi:
        return f"Nessuna attività registrata ({nome_periodo})."
    totale = sum(s for _a, s in tempi)
    righe = [f"Davanti al PC ({nome_periodo}): {_durata(totale)} in tutto."]
    righe += [f"- {a}: {_durata(s)}" for a, s in tempi[:quante] if s >= 60]
    return "\n".join(righe)
