"""Siti conosciuti e ricerche dirette: «apri YouTube», «cerca le ricette della carbonara su YouTube».

Prima «apri YouTube» passava dal pilota: 13,3 s (registro del 2026-12-19) per cercare il browser, la barra degli
indirizzi, scrivere e premere Invio. L'indirizzo giusto si conosce già: si apre e basta, in pochi millisecondi. Vale
per i comandi istantanei (istantanei.py) e per il pilota (strumenti `apri_sito` e `cerca_su` di schermo_mcp).

Tutto puro, senza rete: qui si costruiscono solo indirizzi https di siti in elenco.
"""
import re
import unicodedata
import urllib.parse

# nome: (pagina iniziale, ricerca con {q} o "", altri nomi)
SITI = {
    "google": ("https://www.google.com/", "https://www.google.com/search?q={q}", ()),
    "google immagini": ("https://images.google.com/", "https://www.google.com/search?tbm=isch&q={q}",
                        ("immagini di google", "google images")),
    "google maps": ("https://www.google.com/maps", "https://www.google.com/maps/search/{q}",
                    ("maps", "mappe", "google mappe")),
    "google drive": ("https://drive.google.com/", "https://drive.google.com/drive/search?q={q}", ("drive",)),
    "google calendar": ("https://calendar.google.com/", "", ("google calendario",)),
    "google traduttore": ("https://translate.google.com/", "https://translate.google.com/?sl=auto&text={q}",
                          ("traduttore", "google translate")),
    "gmail": ("https://mail.google.com/", "https://mail.google.com/mail/u/0/#search/{q}", ("google mail",)),
    "youtube": ("https://www.youtube.com/", "https://www.youtube.com/results?search_query={q}", ("you tube", "yt")),
    "youtube music": ("https://music.youtube.com/", "https://music.youtube.com/search?q={q}", ()),
    "bing": ("https://www.bing.com/", "https://www.bing.com/search?q={q}", ()),
    "duckduckgo": ("https://duckduckgo.com/", "https://duckduckgo.com/?q={q}", ("duck duck go",)),
    "wikipedia": ("https://it.wikipedia.org/", "https://it.wikipedia.org/w/index.php?search={q}", ("wiki",)),
    "amazon": ("https://www.amazon.it/", "https://www.amazon.it/s?k={q}", ()),
    "ebay": ("https://www.ebay.it/", "https://www.ebay.it/sch/i.html?_nkw={q}", ()),
    "subito": ("https://www.subito.it/", "https://www.subito.it/annunci-italia/vendita/usato/?q={q}", ("subito it",)),
    "netflix": ("https://www.netflix.com/", "https://www.netflix.com/search?q={q}", ()),
    "prime video": ("https://www.primevideo.com/", "https://www.primevideo.com/search/?phrase={q}", ("amazon prime",)),
    "disney plus": ("https://www.disneyplus.com/", "", ("disney",)),
    "raiplay": ("https://www.raiplay.it/", "https://www.raiplay.it/ricerca.html?q={q}", ("rai play",)),
    "twitch": ("https://www.twitch.tv/", "https://www.twitch.tv/search?term={q}", ()),
    "spotify web": ("https://open.spotify.com/", "https://open.spotify.com/search/{q}", ()),
    "facebook": ("https://www.facebook.com/", "https://www.facebook.com/search/top?q={q}", ()),
    "instagram": ("https://www.instagram.com/", "", ()),
    "whatsapp web": ("https://web.whatsapp.com/", "", ()),
    "telegram web": ("https://web.telegram.org/", "", ()),
    "x": ("https://x.com/", "https://x.com/search?q={q}", ("twitter",)),
    "reddit": ("https://www.reddit.com/", "https://www.reddit.com/search/?q={q}", ()),
    "tiktok": ("https://www.tiktok.com/", "https://www.tiktok.com/search?q={q}", ("tik tok",)),
    "linkedin": ("https://www.linkedin.com/", "https://www.linkedin.com/search/results/all/?keywords={q}", ()),
    "pinterest": ("https://www.pinterest.it/", "https://www.pinterest.it/search/pins/?q={q}", ()),
    "github": ("https://github.com/", "https://github.com/search?q={q}", ("git hub",)),
    "stack overflow": ("https://stackoverflow.com/", "https://stackoverflow.com/search?q={q}", ("stackoverflow",)),
    "chatgpt": ("https://chatgpt.com/", "", ("chat gpt",)),
    "claude": ("https://claude.ai/", "", ("claude ai",)),
    "gemini": ("https://gemini.google.com/", "", ()),
    "booking": ("https://www.booking.com/", "https://www.booking.com/searchresults.it.html?ss={q}", ()),
    "tripadvisor": ("https://www.tripadvisor.it/", "https://www.tripadvisor.it/Search?q={q}", ("trip advisor",)),
    "trenitalia": ("https://www.trenitalia.com/", "", ()),
    "steam": ("https://store.steampowered.com/", "https://store.steampowered.com/search/?term={q}", ("steam store",)),
    "imdb": ("https://www.imdb.com/", "https://www.imdb.com/find/?q={q}", ()),
}
MAX_RICERCA = 200


def normalizza(testo) -> str:
    t = unicodedata.normalize("NFD", str(testo or "").lower().replace("’", "'"))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^\w+' ]+", " ", t).split())


_NOMI = {n: n for n in SITI}
for _n, (_h, _r, _altri) in SITI.items():
    _NOMI.update({a: _n for a in _altri})


def conosciuto(nome):
    """Il nome canonico del sito («you tube» → «youtube»), o None."""
    n = normalizza(nome)
    n = re.sub(r"^(?:il |la |lo |l')?(?:sito (?:web )?(?:di |del |della )?|pagina (?:di |web di )?)", "", n)
    return _NOMI.get(n)


def pagina(nome):
    """L'indirizzo iniziale di un sito conosciuto, o None."""
    c = conosciuto(nome)
    return SITI[c][0] if c else None


def ricerca(cosa, dove="google"):
    """L'indirizzo dei risultati per `cosa` sul sito `dove`, o None (sito sconosciuto o senza ricerca diretta)."""
    q = " ".join(str(cosa or "").split())[:MAX_RICERCA].strip()
    c = conosciuto(dove or "google")
    if not q or not c or not SITI[c][1]:
        return None
    return SITI[c][1].format(q=urllib.parse.quote_plus(q) if "?" in SITI[c][1].split("{q}")[0]
                             else urllib.parse.quote(q, safe=""))


# Come Whisper scrive «Reddit» in mezzo a una frase italiana (registro del 2026-12-25: «vai su Reddit a cercare Samsung
# DeX» → «Avrei credito a cercare Samsung DeX», «vai su Reddit» → «Averreddit»; con voce sintetica «su reddita cercare»,
# «su redditi»). Suggerire i nomi dei siti a Whisper peggiora («GitHub» diventava «YouTube», provato): si corregge il
# testo, solo dove in italiano la parola vera non ci può stare («su reddito» senza articolo, «avrei credito a cercare»).
_REDDIT = r"(?:redd?it[aoie]?|red ?dit|red ?it|credito)"
_SENTITI = [
    (re.compile(rf"^(?:avrei|avere|verrei|vorrei|andrei) (?:su )?{_REDDIT} (?=(?:a|e|per) cerca)", re.I), "vai su Reddit "),
    (re.compile(r"\ba?ver+e?i? ?r?eddit\b", re.I), "vai su Reddit"),
    (re.compile(r"\bsu ?redd?it ?a cerca", re.I), "su Reddit a cerca"),
    (re.compile(rf"(?<=\bvai su ){_REDDIT}(?= (?:a|e|per) cerca|[ .!,]*$)", re.I), "Reddit"),
    (re.compile(rf"(?<=\bapri ){_REDDIT}(?= (?:a|e|per) cerca|[ .!,]*$)", re.I), "Reddit"),
    (re.compile(r"^(cerca\w* .+ su )redd?it[aoie]?(?=[ .!]*$)", re.I), r"\1Reddit"),
]
_VAI_STORPIATO = re.compile(r"^(?:dai|bai|bye|mai|fai|va|vado) su (?P<resto>.+)$", re.I)


def correggi_ascolto(testo) -> str:
    """La frase con i nomi dei siti sentiti male rimessi a posto; identica se non c'è niente da correggere."""
    s = " ".join(str(testo or "").split())
    nuovo = s
    m = _VAI_STORPIATO.match(nuovo)
    if m:
        parole = m.group("resto").split()
        if any(conosciuto(" ".join(parole[:n])) for n in (1, 2)) or re.match(rf"{_REDDIT}\b", m.group("resto"), re.I):
            nuovo = "vai su " + m.group("resto")
    for regola, giusto in _SENTITI:
        nuovo = regola.sub(giusto, nuovo, count=1)
    return str(testo or "") if nuovo == s else nuovo[:1].upper() + nuovo[1:]


_CERCA = re.compile(
    r"^(?:(?:apri|entra (?:su|in)|(?:vai|andare|torna) (?:su|a|sul sito)) (?P<prima>[\w' ]{1,24}?)(?:,? (?:e|ed|a|per)|,) )?"
    r"(?:cerca(?:mi|re)?|fammi una ricerca (?:di|su)|ricerca) "
    r"(?P<cosa>.+?)(?: (?:su|in|dentro|tramite|con) (?P<dopo>[\w' ]{1,24}))?$")
# «cerca» che non è una ricerca sul web: file, note, posta, impostazioni di Windows, la pagina aperta
_NON_WEB = re.compile(r"\b(?:file|cartell\w*|document\w*|pc|computer|disco|desktop|download\w*|pagina|email|mail|post\w|"
                      r"messagg\w+|not[ae]|calendario|rubrica|contatt\w+|impostazion\w+|telefono|tablet|foto|"
                      r"(?:il|la|un|una) (?:pulsante|campo|finestra|voce))\b")


def capisci_ricerca(testo):
    """(cosa, sito) per «cerca X su YouTube», «apri Amazon e cerca X»; None se non è una ricerca su un sito in
    elenco. Senza il nome di un sito non si indovina («cerca il contratto» può voler dire sul PC): va al modello."""
    t = " ".join(str(testo or "").replace("’", "'").split()).strip(" .!?,;:")
    t = re.sub(r"^(?:(?:ehi |hey )?jarvis\W+)?(?:per favore |puoi |potresti )?", "", t, flags=re.I)
    m = _CERCA.match(t.lower())
    if not m:
        return None
    dove = conosciuto(m.group("dopo") or "") or (conosciuto(m.group("prima") or "") if not m.group("dopo") else None)
    if not dove or not SITI[dove][1] or _NON_WEB.search(normalizza(m.group("cosa"))) and dove == "google":
        return None
    # le parole come dette (maiuscole e accenti): stesse posizioni, perché .lower() non cambia la lunghezza qui
    cosa = t[m.start("cosa"):m.end("cosa")] if len(t) == len(t.lower()) else m.group("cosa")
    if len(cosa) > MAX_RICERCA or re.search(r"\b(?:e poi|e (?:apri|clicca|metti|scrivi|manda|invia|compra|scarica|"
                                            r"fai|dimmi|leggi|riproduci|avvia))\b", cosa.lower()):
        return None              # c'è anche altro da fare: ci pensa il pilota
    return cosa.strip(" «»\""), dove
