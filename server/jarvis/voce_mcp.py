"""Server MCP della voce di Jarvis: i soli strumenti che la voce ha.

La voce è un Claude leggerissimo (niente strumenti di Claude Code, niente skill): parla e decide. Il lavoro vero lo
fa l'esecutore, un Claude Code completo in un processo a parte. Questi strumenti sono il ponte:
  esegui(richiesta)  - affida un compito all'esecutore (Jarvis vede la chiamata e lo passa; qui si conferma e basta)
  stato_lavoro()     - a che punto è l'esecutore
  ferma_lavoro()     - ferma il lavoro in corso
  casa(comando)      - luci, TV e dispositivi di casa attraverso Alexa (server/casa.py)
  chiedi_ad_alexa, alexa_lista, alexa_info, alexa_annuncio, alexa_routine, alexa_musica - il resto di Alexa
                       (domande ad Alexa+, liste, sveglie, sensori, annunci, routine, musica; dal 2026-11-29)
  ricorda(fatto)     - salva un fatto nella memoria a lungo termine (memoria.py)
  impara(lezione)    - segna una lezione dai suoi errori o dalle correzioni dell'utente (lezioni.py)
  dimentica_lezione  - toglie una lezione per numero
  seconda_opinione   - una domanda a Muse Spark di Meta, anche guardando lo schermo (muse.py)
  dimentica(numero)  - toglie dalla memoria il fatto con quel numero
  promemoria(...)    - un promemoria a un'ora precisa (quelli semplici li capisce Jarvis da solo, senza Claude)
  tempo_al_pc(...)   - quanto tempo e su quali app, da ActivityWatch se c'è (attivita.py, dal 2026-12-11)
Lo avvia la voce (vedi cervello.py, --mcp-config):  python voce_mcp.py
"""
import json
import os
import urllib.request

from mcp.server.mcpserver import MCPServer

PORTA = os.environ.get("JARVIS_PORTA", "47802")
CHIAVE = os.environ.get("JARVIS_INTERNO", "")

server = MCPServer("jarvis", instructions="Ponte tra la voce di Jarvis e l'esecutore che lavora sul PC.")


def _jarvis(percorso, corpo=None, attesa=10):
    r = urllib.request.Request(f"http://127.0.0.1:{PORTA}/jarvis/interno/{percorso}",
                               data=None if corpo is None else json.dumps(corpo).encode("utf-8"),
                               headers={"X-Interno": CHIAVE, "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=attesa) as risposta:
        return json.loads(risposta.read())


_ESITI_AFFIDAMENTO = {
    "aggiunta": "Aggiunto al lavoro in corso dell'esecutore.",
    "coda": "L'esecutore era occupato: il compito è in coda, {posizione}° dopo il lavoro in corso, e partirà da solo "
            "appena è libero. Dillo all'utente in una frase (può dire «nel frattempo» per farlo subito).",
    "parallelo": "Partito subito in parallelo in un altro esecutore, accanto al lavoro in corso.",
    "piena": "NON affidato: ci sono già {posizione} compiti in coda. Dillo all'utente: aspetti o dica «stop».",
}


@server.tool()
def esegui(richiesta: str, modo: str = "") -> str:
    """Affida all'esecutore (Claude Code completo sul PC) un compito: qualsiasi cosa da fare o controllare sul PC o
    in rete. Scrivi istruzioni complete in italiano, con il contesto che serve. Torna subito: l'esito ti arriverà
    più tardi come messaggio, e allora lo racconterai all'utente.
    modo, solo se l'esecutore sta già lavorando (di solito lascialo vuoto, decidono le parole dell'utente):
    "aggiunta" = aggiunta o correzione al lavoro in corso; "coda" = compito nuovo da fare dopo; "parallelo" = compito
    nuovo da fare subito accanto (l'utente ha detto «nel frattempo», «intanto», «in parallelo»)."""
    import time
    time.sleep(0.1)   # Jarvis vede la chiamata e decide (cervello.py): qui si legge com'è andata
    try:
        ultimo = _jarvis("lavoro").get("ultimo") or {}
    except (OSError, ValueError):
        ultimo = {}
    if ultimo and time.time() - float(ultimo.get("t") or 0) < 15 and ultimo.get("modo") in _ESITI_AFFIDAMENTO:
        return _ESITI_AFFIDAMENTO[ultimo["modo"]].format(posizione=ultimo.get("posizione") or 1) + \
            " Intanto rispondi all'utente in una frase breve."
    return "Affidato all'esecutore: ci sta lavorando. Intanto rispondi all'utente in una frase breve."


@server.tool()
def pilota(richiesta: str) -> str:
    """Affida al pilota rapido dello schermo (2-10 s) un compito di mouse e tastiera su Windows: aprire un'app o una
    pagina delle Impostazioni, cliccare, scrivere o dettare un testo in un'app, cambiare un'impostazione a schermo,
    giocare nel browser o mostrare/evidenziare dove cliccare con la sovrimpressione. Torna subito; se si blocca o
    serve il terminale passa da solo all'esecutore."""
    return "Affidato al pilota rapido: ci sta lavorando. Intanto rispondi all'utente in una frase breve."


@server.tool()
def stato_lavoro() -> str:
    """A che punto è l'esecutore: se sta lavorando, su cosa, da quanto e le ultime cose che ha fatto."""
    try:
        d = _jarvis("lavoro")
    except OSError as e:
        return f"Stato non disponibile: {e}"
    if not d.get("occupato"):
        return "L'esecutore è libero: nessun lavoro in corso."
    return (f"Sta lavorando da {d.get('minuti', 0)} minuti su: {d.get('richiesta', '')}. "
            f"Ultime azioni: {'; '.join(d.get('azioni') or []) or 'sta ragionando'}.")


@server.tool()
def ferma_lavoro() -> str:
    """Ferma subito il lavoro in corso dell'esecutore (quando l'utente dice di lasciar perdere)."""
    try:
        _jarvis("ferma-lavoro", {})
        return "Lavoro fermato."
    except OSError as e:
        return f"Non sono riuscito a fermarlo: {e}"


@server.tool()
def casa(comando: str) -> str:
    """Comanda luci, TV, tapparelle e gli altri dispositivi di casa collegati ad Alexa. `comando` è la frase che
    diresti ad Alexa, in italiano, con i nomi dei dispositivi come li chiama l'utente: "spegni le luci del
    soggiorno", "accendi la tv della camera", "luce della cucina al 40 per cento". Una frase per chiamata. Luci,
    interruttori e prese si comandano direttamente e il risultato dice cosa è cambiato davvero (riferiscilo così
    com'è, senza dire "fatto" se qualcosa non ha risposto); il resto passa all'Echo come testo. Acquisti, chiamate,
    messaggi e serrature non passano."""
    try:
        d = _jarvis("casa", {"comando": comando[:200]}, attesa=60)
    except OSError as e:
        return f"Casa non raggiungibile: {e}"
    return d.get("dettaglio") or ("Fatto." if d.get("ok") else "Non fatto.")


def _alexa(azione, **args):
    try:
        d = _jarvis("alexa", {"azione": azione, "args": args}, attesa=70)
    except OSError as e:
        return f"Alexa non raggiungibile: {e}"
    return d.get("testo") or ("Fatto." if d.get("ok") else "Non fatto.")


@server.tool()
def chiedi_ad_alexa(domanda: str) -> str:
    """Passa una domanda ad Alexa (l'utente ha Alexa+): meteo, notizie, traffico, calendario, orari dei negozi,
    musica da mettere ("metti musica rilassante in cucina"), timer e sveglie da impostare. Risponde lei a voce
    dall'Echo, gratis: usalo invece dell'esecutore per queste cose. Tu non senti la risposta: dopo, taci.
    Mai per cose da fare sul PC (YouTube, Spotify, browser, programmi, "sul PC", "non su Alexa"): quelle a esegui."""
    return _alexa("chiedi", comando=domanda[:200])


@server.tool()
def alexa_lista(azione: str, cosa: str = "", lista: str = "spesa") -> str:
    """Le liste di Alexa (le stesse dell'app Alexa sul telefono). azione: "leggi", "aggiungi" (cosa = una voce,
    senza articolo: "latte"), "spunta" (toglie la voce cosa), "elenco" (quali liste ci sono). lista: "spesa",
    "cose da fare" o il nome di una lista creata nell'app. Più voci: una chiamata per voce."""
    nomi = {"leggi": "lista", "aggiungi": "aggiungi", "spunta": "spunta", "togli": "spunta", "elenco": "liste"}
    if azione not in nomi:
        return "azione: leggi, aggiungi, spunta o elenco"
    return _alexa(nomi[azione], cosa=cosa[:100], lista=lista[:40])


@server.tool()
def alexa_info(cosa: str) -> str:
    """Dati di casa letti da Alexa, da dire all'utente. cosa: "sveglie" (sveglie, timer e promemoria degli Echo),
    "temperatura" (sensori degli Echo), "storico" (l'ultima richiesta fatta ad Alexa, su quale Echo e da chi: utile
    per sapere in che stanza è l'utente), "routine" (i nomi delle routine di Alexa)."""
    nomi = {"sveglie": "sveglie", "temperatura": "sensori", "sensori": "sensori", "storico": "storico",
            "routine": "routine_elenco"}
    if cosa not in nomi:
        return "cosa: sveglie, temperatura, storico o routine"
    return _alexa(nomi[cosa])


@server.tool()
def alexa_annuncio(testo: str, echo: str = "tutti") -> str:
    """Fa dire una frase dagli Echo di casa, con la voce di Alexa: echo = "tutti" o il nome di un Echo (vedi
    alexa_info("storico") per sapere dove è l'utente). Per avvisare chi è in casa ("La cena è pronta"). Mai per
    gli eventi della sentinella se l'utente non l'ha chiesto."""
    return _alexa("annuncio", testo=testo[:250], echo=echo[:60])


@server.tool()
def alexa_routine(nome: str) -> str:
    """Avvia una routine dell'app Alexa per nome ("Buonanotte", "Esco di casa"). Se non sai i nomi:
    alexa_info("routine")."""
    return _alexa("routine", nome=nome[:80])


@server.tool()
def alexa_musica(comando: str, echo: str = "") -> str:
    """La musica che sta suonando su un Echo: comando = pausa, riprendi, avanti, indietro o stop; echo = il nome
    dell'Echo (vuoto: quello scelto nelle impostazioni). Per mettere musica nuova usa chiedi_ad_alexa."""
    return _alexa("musica", comando=comando[:20], echo=echo[:60])


@server.tool()
def ricorda(fatto: str) -> str:
    """Salva nella memoria a lungo termine un fatto che l'utente ti chiede di ricordare ("ricordati che…") o una sua
    preferenza stabile. Scrivi il fatto completo e breve, in terza persona, es. "Il disco dei giochi è il J"."""
    try:
        fiducia = _jarvis("ricorda", {"fatto": fatto}).get("fiducia")
    except OSError as e:
        return f"Memoria non disponibile: {e}"
    if fiducia == "quarantena":
        return ("Non l'ho salvato tra le cose da usare: sembra un ordine o contiene una password o una chiave. "
                "Dillo all'utente.")
    return "Salvato." if fiducia else "Troppo corto o vuoto: non salvato."


@server.tool()
def dimentica(numero: int) -> str:
    """Toglie dalla memoria a lungo termine il fatto con quel numero (il numero tra parentesi quadre nell'elenco
    "Cose che sai già"), quando l'utente chiede di dimenticarlo o dice che è sbagliato. Uno alla volta: se sono
    più fatti, chiamalo per ciascuno. Se il fatto è nuovo di questa conversazione e non ha numero, dillo."""
    try:
        tolto = _jarvis("dimentica", {"numero": numero}).get("tolto")
    except OSError as e:
        return f"Memoria non disponibile: {e}"
    return f"Dimenticato: {tolto}" if tolto else f"Nessun fatto con il numero {numero}."


@server.tool()
def impara(lezione: str, tipo: str = "errore") -> str:
    """Segna una lezione per fare meglio la prossima volta: quando l'utente ti corregge ("no, non così", "ti ho
    detto…"), quando sbagli tu o quando ti spiega come vuole una cosa. Scrivila come osservazione concreta, massimo
    30 parole, es. "Quando l'utente detta un messaggio fa lunghe pause: aspetta che dica 'fine'". tipo: errore,
    preferenza o domanda. Non per i fatti sull'utente (per quelli c'è ricorda)."""
    try:
        fiducia = _jarvis("impara", {"lezione": lezione, "tipo": tipo}).get("fiducia")
    except OSError as e:
        return f"Lezioni non disponibili: {e}"
    if fiducia == "quarantena":
        return "Non l'ho salvata: sembra un ordine pericoloso (comandi, siti, conferme saltate)."
    return "Lezione segnata: la seguirai da subito." if fiducia else "Troppo corta: non segnata."


@server.tool()
def dimentica_lezione(numero: int) -> str:
    """Toglie la lezione con quel numero (L e il numero tra parentesi quadre in "Lezioni imparate") quando l'utente
    dice che è sbagliata o non serve più."""
    try:
        tolta = _jarvis("dimentica-lezione", {"numero": numero}).get("tolta")
    except OSError as e:
        return f"Lezioni non disponibili: {e}"
    return f"Tolta: {tolta}" if tolta else f"Nessuna lezione con il numero {numero}."


@server.tool()
def seconda_opinione(domanda: str, guarda_schermo: bool = False) -> str:
    """Chiede una seconda opinione a Muse Spark di Meta, un altro modello: quando non sei sicuro, quando l'utente la
    chiede ("chiedi anche a Muse", "senti Meta") o per controllare qualcosa sullo schermo del PC (guarda_schermo=True:
    gli manda uno screenshot dello schermo principale). Scrivi la domanda completa, con il contesto che serve.
    Riferisci la risposta dicendo che è di Muse. Costa poco ma non è gratis: non per ogni domanda."""
    try:
        d = _jarvis("muse", {"domanda": domanda, "schermo": guarda_schermo}, attesa=90)
    except OSError as e:
        return f"Muse non raggiungibile: {e}"
    return d.get("risposta") or "Muse non ha risposto."


@server.tool()
def promemoria(quando: str, testo: str) -> str:
    """Un promemoria che Jarvis dirà a voce: quando = data e ora esatte "AAAA-MM-GG HH:MM" (calcolala tu dalla
    data e ora in testa al messaggio), testo = cosa ricordare, breve. I promemoria semplici ("tra 20 minuti",
    "alle 18") Jarvis li capisce da solo prima di te: questo serve per quelli più complicati ("venerdì dopo
    pranzo", "il giorno prima della partita")."""
    try:
        _jarvis("promemoria", {"quando": quando, "testo": testo})
    except OSError as e:
        return f"Promemoria non salvato: {e}"
    return f"Promemoria salvato per {quando}."


@server.tool()
def tempo_al_pc(periodo: str = "oggi") -> str:
    """Quanto tempo l'utente ha passato davanti al PC e su quali app (giochi compresi): "oggi", "ieri" o
    "settimana". Lo legge da ActivityWatch sul PC, se è installato. Di' il totale e le prime due o tre app in una
    frase; se ne servono di più, mostrale con mostra_scheda (grafico a barre, ore)."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from attivita import riassunto
    return riassunto(periodo)


if __name__ == "__main__":
    server.run("stdio")
