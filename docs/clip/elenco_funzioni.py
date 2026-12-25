"""Scrive nei due README l'elenco di tutte le funzioni, preso dal catalogo dell'app (web/funzioni.json).

    python docs/clip/elenco_funzioni.py

Una funzione nuova si aggiunge solo al catalogo: app, Jarvis e pagina della repo dicono la stessa cosa. Se ci si dimentica
di rilanciarlo, se ne accorge tests/test_app_guidata.py."""
import json
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
INIZIO, FINE = "<!-- funzioni: scritte da docs/clip/elenco_funzioni.py, non a mano -->", "<!-- fine funzioni -->"
FOTO = {       # per ogni gruppo: (file, didascalia italiana, didascalia inglese)
    "voce": [("docs/clip/jarvis-demo.gif", "Jarvis capisce la richiesta, guida Spotify, risponde e fa un secondo lavoro accanto",
              "Jarvis hears the request, drives Spotify, answers and runs a second job alongside")],
    "schermo": [("docs/symbiodeck-maverick-demo.gif", "Maverick lavora sullo schermo", "Maverick at work on the screen"),
                ("docs/symbiodeck-gmail-guard.png", "Prima di Invia aspetta il tuo sì", "Before Send it waits for your yes")],
    "mani": [("docs/clip/touch-os.gif", "Touch OS: doppio clic, finestra presa e agganciata, zoom e menu",
              "Touch OS: double click, grab and snap a window, zoom and menu"),
             ("docs/clip/holo-desk.gif", "Holo Desk: pannelli e app presi con le mani", "Holo Desk: panels and apps in your hands")],
    "casa": [("docs/app/sentinella{l}.png", "Ogni funzione si spiega da sola nell'app", "Every feature explains itself in the app")],
    "dispositivi": [("docs/jarvis-xr.png", "Il PC in realtà mista con Quest 3", "Your PC in mixed reality on Quest 3")],
    "pc": [("docs/pannello.png", "Il pannello sul tablet", "The deck on the tablet")],
    "cervello": [("docs/clip/configura-vetro.png", "Una scelta per tutti i modelli", "One choice for every model")],
}


def elenco(inglese: bool) -> str:
    dati = json.loads((RADICE / "web" / "funzioni.json").read_text(encoding="utf-8"))
    righe = []
    for g in dati["gruppi"]:
        righe += [f"### {g['en'] if inglese else g['nome']}", ""]
        for file, it, en in FOTO[g["id"]]:
            righe += [f"![{en if inglese else it}]({file.replace('{l}', '-en' if inglese else '')})", ""]
        righe += ["| Feature | What it does | Try it |" if inglese else "| Funzione | Che cosa fa | Provala |", "|---|---|---|"]
        for f in (f for f in dati["funzioni"] if f["gruppo"] == g["id"]):
            t = f["en"] if inglese else f
            prova = f"«{f['frasi'][0]}»" if f.get("frasi") else t["passi"][0]
            righe.append("| " + " | ".join(x.replace("|", "/") for x in (f"**{t['nome']}**", t["breve"], prova)) + " |")
        righe.append("")
    return "\n".join(righe)


def aggiorna(scrivi: bool = True) -> list[str]:
    """I README non allineati al catalogo (e, con scrivi=True, li sistema)."""
    vecchi = []
    for nome, inglese in (("README.it.md", False), ("README.md", True)):
        p = RADICE / nome
        b = p.read_bytes()
        t = b.decode("utf-8").replace("\r\n", "\n")
        i, j = t.index(INIZIO) + len(INIZIO), t.index(FINE)
        nuovo = t[:i] + "\n\n" + elenco(inglese) + "\n" + t[j:]
        if nuovo != t:
            vecchi.append(nome)
            if scrivi:
                p.write_bytes(nuovo.replace("\n", "\r\n" if b"\r\n" in b else "\n").encode("utf-8"))
    return vecchi


if __name__ == "__main__":
    print("aggiornati:", aggiorna() or "niente, erano già a posto")
