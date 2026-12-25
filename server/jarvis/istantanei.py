"""Comandi istantanei: una piccola grammatica italiana riconosciuta prima di qualsiasi modello (dal 2026-12-16).

Idea da Freefall (https://github.com/walidboulanouar/freefall, MIT, `src/freefall/instant.py`), riscritta da zero.
Turbo manda «apri, clicca, scrivi…» dritti al pilota, ma il pilota è comunque un modello (~1 s). Questi invece si
eseguono in pochi millisecondi, senza rete né chiavi, passando dalla stessa guardia delle conferme:

    scorri giù | su [di N | un po' | tanto | una pagina | N pagine]   (anche «scendi», «sali», «torna su»)
    ancora | di più | continua          → rifà l'ultimo scorrimento (entro 15 s)
    ancora un po' | un altro po'        → metà dell'ultimo scorrimento
    pagina giù | pagina su              → PagGiù / PagSu
    scheda successiva | scheda precedente → ctrl+tab | ctrl+shift+tab
    zoom avanti | zoom indietro | zoom normale → ctrl+più | ctrl+meno | ctrl+0
    (solo in un browser) indietro, avanti, ricarica, nuova scheda, cerca nella pagina
    premi <tasti>                       → «premi invio», «premi control più t», «premi freccia giù»
    clicca | doppio clic | clic destro  → dove sta il puntatore
    digita <testo> | scrivi testualmente <testo>
    apri <app>                          → solo se l'app è nel menu Start (o un alias noto)
    apri YouTube | vai su Gmail         → il sito, se è tra quelli conosciuti (siti.py)
    cerca <cosa> su YouTube | apri Amazon e cerca <cosa> | vai su Reddit a cercare <cosa> → la pagina dei risultati
    ti ho detto Reddit | ti ho detto: vai su Reddit   → la ricerca di prima (entro 90 s), ma su quel sito

Tutto il resto, anche una frase che sembra simile («apri le impostazioni e attiva il Bluetooth», «scrivi una mail a
Marco»), restituisce None e va al modello come prima.
"""
import re
import time

from . import siti

FINESTRA_RIPETI = 15.0      # «ancora» vale entro così dall'ultimo scorrimento
SCATTI = 5                  # scatti di rotellina di uno «scorri» semplice
SCATTI_POCO = 2
SCATTI_TANTO = 12
MAX_SCATTI = 40
MAX_TESTO = 200
BROWSER = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "iexplore", "arc", "librewolf", "waterfox"}

_NUMERI = {"uno": 1, "una": 1, "un": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7,
           "otto": 8, "nove": 9, "dieci": 10, "venti": 20}
_GIU = r"(?:giu|in basso|sotto|verso il basso)"
_SU = r"(?:su|in alto|sopra|verso l'alto)"
_SCORRI = re.compile(
    rf"^(?P<verbo>scorri|scorrere|scroll(?:a)?|scendi|sali|torna|vai|manda)(?: la pagina)?"
    rf"(?: (?P<dir>{_GIU}|{_SU}))?"
    r"(?: (?:di )?(?P<q>un po'?|un poco|poco|pochino|un pochino|tanto|molto|parecchio|\d{1,2}|"
    r"una pagina|mezza pagina|(?:\d{1,2}|uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci) pagine))?$")
_RIPETI = re.compile(r"^(?:ancora|di piu|ancora di piu|continua|continua a scorrere|vai avanti a scorrere|"
                     r"(?:un'altra|altra) pagina|ancora una pagina)$")
_RIPETI_META = re.compile(r"^(?:ancora un po'?|un altro po'?|un po' di piu|un pochino di piu|ancora un pochino)$")
_PAGINA = re.compile(rf"^pagina (?P<dir>{_GIU}|{_SU}|successiva|precedente)$")

_TASTI_SEMPLICI = [
    (re.compile(r"^(?:scheda|tab|linguetta) (?:successiva|dopo|seguente)|(?:prossima|la prossima) (?:scheda|tab)$"),
     "ctrl+tab", False),
    (re.compile(r"^(?:scheda|tab|linguetta) (?:precedente|prima)$"), "ctrl+shift+tab", False),
    (re.compile(r"^(?:zoom (?:avanti|in|piu)|aumenta (?:lo )?zoom|ingrandisci (?:la pagina|il testo))$"),
     "ctrl+plus", False),
    (re.compile(r"^(?:zoom (?:indietro|out|meno)|riduci (?:lo )?zoom|rimpicciolisci(?: (?:la pagina|il testo))?)$"),
     "ctrl+minus", False),
    (re.compile(r"^(?:zoom (?:normale|al cento(?: per cento)?|al 100(?: per cento|%)?)|ripristina (?:lo )?zoom)$"),
     "ctrl+0", False),
    # solo in un browser: altrove «indietro» o «avanti» vogliono dire altro
    (re.compile(r"^(?:indietro|torna indietro|vai indietro|pagina precedente)$"), "alt+left", True),
    (re.compile(r"^(?:avanti|vai avanti|pagina successiva)$"), "alt+right", True),
    (re.compile(r"^(?:ricarica|aggiorna|ricarica la pagina|aggiorna la pagina)$"), "f5", True),
    (re.compile(r"^(?:nuova scheda|apri una nuova scheda|apri nuova scheda)$"), "ctrl+t", True),
    (re.compile(r"^(?:cerca|trova) (?:nella|in questa|sulla) pagina$"), "ctrl+f", True),
]
_CLIC = re.compile(r"^(?:clicca|clic|click|fai clic|fai click|clicca qui|clicca li)$")
_DOPPIO = re.compile(r"^(?:doppio clic|doppio click|fai doppio clic|clicca due volte)$")
_DESTRO = re.compile(r"^(?:clic destro|click destro|tasto destro|fai clic destro|clicca col destro)$")
_DIGITA = re.compile(r"^(?:digita|scrivi testualmente|scrivi la parola|scrivi esattamente) (?P<testo>.+)$")
_PREMI = re.compile(r"^(?:premi|schiaccia|pigia) (?:il tasto |i tasti |il )?(?P<tasti>.+)$")
_APRI = re.compile(r"^(?:apri|avvia|lancia|fai partire) (?:l'app |l'applicazione |il programma |il sito |la pagina )?(?P<nome>.+)$")
_VAI_SU = re.compile(r"^vai (?:su|a|sul sito) (?P<nome>.+)$")

_TLD_VALIDI = {
    "com", "it", "org", "net", "io", "dev", "ai", "app", "edu", "gov", "eu",
    "co", "uk", "de", "fr", "es", "tv", "me", "gg", "xyz", "cloud", "tech",
    "info", "news", "shop", "store", "live", "pro",
}
_HOST_SICURO = re.compile(r"^(?:https?://)?[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+(?:/[^\s<>\"']*)?$", re.I)


def url_detto(testo: str):
    """Converte un dominio parlato («github.com», «amazon.com.», «github punto com») in https://..., o None."""
    s = " ".join(str(testo or "").strip().split())
    if not s or len(s) > 160:
        return None
    low = s.lower()
    if any(low.startswith(bad) for bad in ("javascript:", "file:", "data:", "vbscript:")):
        return None
    s = re.sub(r"\s+punto\s+", ".", s, flags=re.I)
    s = s.rstrip(".,;:!?")
    if " " in s or not _HOST_SICURO.match(s):
        return None
    senza_schema = re.sub(r"^https?://", "", s, flags=re.I)
    host = senza_schema.split("/", 1)[0].lower()
    parti = host.split(".")
    if len(parti) < 2 or parti[-1] not in _TLD_VALIDI:
        return None
    return s if re.match(r"^https?://", s, flags=re.I) else f"https://{s}"

# nomi detti → nomi di schermo_mcp.VK (prima quelli di più parole)
_NOMI_TASTI = [
    ("freccia giu", "down"), ("freccia in giu", "down"), ("freccia su", "up"), ("freccia in su", "up"),
    ("freccia sinistra", "left"), ("freccia a sinistra", "left"), ("freccia destra", "right"),
    ("freccia a destra", "right"), ("pagina giu", "pgdn"), ("pagina su", "pgup"), ("barra spaziatrice", "space"),
    ("control", "ctrl"), ("controllo", "ctrl"), ("ctrl", "ctrl"), ("maiuscolo", "shift"), ("maiusc", "shift"),
    ("shift", "shift"), ("alt", "alt"), ("windows", "win"), ("win", "win"), ("invio", "enter"), ("enter", "enter"),
    ("esc", "esc"), ("escape", "esc"), ("tab", "tab"), ("spazio", "space"), ("backspace", "backspace"),
    ("indietro", "backspace"), ("canc", "delete"), ("elimina", "delete"), ("home", "home"), ("inizio", "home"),
    ("fine", "end"), ("stamp", "printscreen"), ("piu", "plus"), ("meno", "minus"),
]
_VALIDI = {v for _k, v in _NOMI_TASTI} | {f"f{i}" for i in range(1, 13)} | set("abcdefghijklmnopqrstuvwxyz0123456789")


def pulisci(testo) -> str:
    t = str(testo or "").lower().replace("’", "'").replace("ù", "u").replace("è", "e").replace("é", "e")
    t = t.replace("à", "a").replace("ò", "o").replace("ì", "i")
    t = re.sub(r"^(?:ehi |hey )?jarvis\W*", "", " ".join(t.split()))
    t = re.sub(r"^(?:per favore |puoi |potresti )", "", t)
    return t.strip(" .!?,;:")


def tasti_detti(testo):
    """«control più shift t» → "ctrl+shift+t"; None se una parte non è un tasto."""
    t = f" {pulisci(testo)} ".replace("+", " + ")
    for detto, nome in _NOMI_TASTI:
        if " " in detto:
            t = t.replace(f" {detto} ", f" {nome} ")
    parti = [p for p in re.split(r"\s+(?:\+|piu|e|insieme a|con)\s+|\s+", t.strip()) if p and p != "+"]
    nomi = []
    for p in parti:
        nome = dict(_NOMI_TASTI).get(p, p)
        if nome not in _VALIDI:
            return None
        nomi.append(nome)
    if not nomi or len(nomi) > 4:
        return None
    if nomi[-1] == "plus" and len(nomi) == 1:
        return None
    return "+".join(nomi)


def _quanti(q):
    """(scatti, pagine) per la quantità detta."""
    if not q:
        return SCATTI, 0
    if q in ("un po'", "un po", "un poco", "poco", "pochino", "un pochino"):
        return SCATTI_POCO, 0
    if q in ("tanto", "molto", "parecchio"):
        return SCATTI_TANTO, 0
    if q == "una pagina":
        return 0, 1
    if q == "mezza pagina":
        return SCATTI, 0
    if q.endswith(" pagine"):
        n = q.split()[0]
        return 0, min(10, int(n) if n.isdigit() else _NUMERI.get(n, 1))
    return min(MAX_SCATTI, max(1, int(q))), 0


def capisci(testo, ultimo_scorrimento=None, adesso=None, browser=False, app_esiste=lambda nome: False):
    """[(verbo, argomenti)] per un comando istantaneo, o None se la frase va al modello.

    verbi: scorri {scatti: <0 giù, >0 su}, tasti {combinazione}, scrivi {testo}, apri_app {nome},
    clic {pulsante, doppio}. ultimo_scorrimento = (quando, scatti) dell'ultimo, per «ancora»."""
    t = pulisci(testo)
    if not t or len(t) > MAX_TESTO + 30:
        return None
    adesso = time.monotonic() if adesso is None else adesso

    m = _SCORRI.match(t)
    if m and (m.group("dir") or m.group("verbo") in ("scorri", "scorrere", "scroll", "scrolla", "scendi", "sali")):
        verbo, direzione = m.group("verbo"), m.group("dir") or ""
        if verbo in ("vai", "torna", "manda") and not direzione:
            return None
        su = bool(re.fullmatch(_SU, direzione)) if direzione else verbo == "sali"
        if verbo == "torna" and not su:
            return None                     # «torna giù» non è un modo di dire comune: al modello
        scatti, pagine = _quanti(m.group("q"))
        if pagine:
            return [("tasti", {"combinazione": "pgup" if su else "pgdn"})] * pagine
        return [("scorri", {"scatti": scatti if su else -scatti})]

    m = _PAGINA.match(t)
    if m:
        d = m.group("dir")
        if d in ("successiva", "precedente"):
            return [("tasti", {"combinazione": "alt+right" if d == "successiva" else "alt+left"})] if browser else None
        return [("tasti", {"combinazione": "pgup" if re.fullmatch(_SU, d) else "pgdn"})]

    if ultimo_scorrimento and 0 <= adesso - ultimo_scorrimento[0] <= FINESTRA_RIPETI:
        scatti = ultimo_scorrimento[1]
        if _RIPETI.match(t):
            return [("scorri", {"scatti": scatti})]
        if _RIPETI_META.match(t):
            meta = max(1, abs(scatti) // 2)
            return [("scorri", {"scatti": meta if scatti > 0 else -meta})]

    for regola, combinazione, solo_browser in _TASTI_SEMPLICI:
        if regola.match(t):
            return [("tasti", {"combinazione": combinazione})] if (browser or not solo_browser) else None

    if _DOPPIO.match(t):
        return [("clic", {"pulsante": "sinistro", "doppio": True})]
    if _DESTRO.match(t):
        return [("clic", {"pulsante": "destro", "doppio": False})]
    if _CLIC.match(t):
        return [("clic", {"pulsante": "sinistro", "doppio": False})]

    m = _DIGITA.match(t)
    if m:
        # il testo com'è stato detto (maiuscole e accenti), non quello ripulito
        originale = re.sub(r"^.*?\b(?:digita|testualmente|la parola|esattamente)\s+", "", str(testo).strip(),
                           count=1, flags=re.I)
        originale = originale.strip().strip("«»\"")
        if 0 < len(originale) <= MAX_TESTO:
            return [("scrivi", {"testo": originale})]
        return None

    m = _PREMI.match(t)
    if m:
        combinazione = tasti_detti(m.group("tasti"))
        return [("tasti", {"combinazione": combinazione})] if combinazione else None

    trovata = siti.capisci_ricerca(testo)      # «cerca le ricette della carbonara su YouTube»
    if trovata:
        return [_ricerca(*trovata)]

    m = _APRI.match(t) or _VAI_SU.match(t)
    if m:
        # «apri la calcolatrice», «apri il blocco note»: l'articolo non fa parte del nome dell'app (provato il
        # 2026-12-16: senza toglierlo la frase passava al pilota, con 10 s in più)
        nome = re.sub(r"^(?:il |lo |la |i |gli |le |l'|un |una |uno )", "", m.group("nome").strip())
        if (len(nome) <= 40 and not re.search(r"\b(?:e|poi|per|dove|che|con|su|in|sul|nel|nella)\b", nome)
                and app_esiste(nome)):
            return [("apri_app", {"nome": nome})]
        url = siti.pagina(nome) or url_detto(nome)
        if url:
            return [("apri_url", {"url": url})]
    return None


def _ricerca(cosa, sito):
    return ("apri_url", {"url": siti.ricerca(cosa, sito), "detto": f"{cosa} su {sito}"})


FINESTRA_CORREZIONE = 90.0
_COSA_CERCATA = re.compile(r"\bcerca(?:re|mi|rmi)? (?P<cosa>.+?)(?: (?:su|in) [\w' ]{1,24})?[ .!?]*$", re.I)
_TI_HO_DETTO = re.compile(r"^(?:(?:no|ma)\W+)*(?:ti )?(?:ho|avevo) detto(?: di)?\W+(?P<resto>.+)$", re.I)


def sito_ribadito(testo):
    """«Ti ho detto: vai su Reddit», «ho detto Reddit» → "reddit"; None se non è una correzione con un sito."""
    m = _TI_HO_DETTO.match(" ".join(str(testo or "").split()))
    if not m:
        return None
    resto = re.sub(r"^(?:vai|andare|apri|cerca(?:re|lo)?|entra(?:re)?) (?:(?:su|in) )?|^su ", "", pulisci(m.group("resto")))
    sito = siti.conosciuto(resto)
    return sito if sito and siti.SITI[sito][1] else None


def descrivi(passi) -> str:
    """Una riga per la sovrimpressione e il registro."""
    pezzi = []
    for verbo, a in passi:
        if verbo == "scorri":
            pezzi.append(f"scorro {'su' if a['scatti'] > 0 else 'giù'} ({abs(a['scatti'])})")
        elif verbo == "tasti":
            pezzi.append(f"premo {a['combinazione']}")
        elif verbo == "scrivi":
            pezzi.append(f"scrivo «{a['testo'][:40]}»")
        elif verbo == "apri_app":
            pezzi.append(f"apro {a['nome']}")
        elif verbo == "apri_url":
            pezzi.append(f"cerco {a['detto']}" if a.get("detto") else f"apro {a['url']}")
        elif verbo == "clic":
            pezzi.append("doppio clic" if a.get("doppio") else ("clic destro" if a["pulsante"] == "destro" else "clic"))
    return ", ".join(pezzi)


class Istantanei:
    """Riconosce ed esegue i comandi istantanei; ricorda l'ultimo scorrimento per «ancora»."""

    def __init__(self, schermo=None, ora=time.monotonic, processo_davanti=None):
        self._schermo = schermo
        self._ora = ora
        self._processo_davanti = processo_davanti
        self.ultimo_scorrimento = None
        self.ultima_cosa = None             # (quando, cosa) dell'ultima ricerca chiesta, anche a un modello

    def _mod(self):
        if self._schermo is None:
            from . import schermo_mcp
            self._schermo = schermo_mcp
        return self._schermo

    def _browser(self) -> bool:
        try:
            nome = (self._processo_davanti or processo_davanti)()
        except Exception:
            return False
        return str(nome or "").lower().removesuffix(".exe") in BROWSER

    def _app_esiste(self, nome) -> bool:
        mod = self._mod()
        indice = getattr(mod, "_indice_app", None)
        if indice is None or not hasattr(mod, "trova_app"):
            return False
        indice["pronto"].wait(2.0)
        return mod.trova_app(nome, indice.get("app") or {}) is not None

    def capisci(self, testo):
        t = pulisci(testo)
        sito, prima = sito_ribadito(testo), self.ultima_cosa
        if sito and prima and 0 <= self._ora() - prima[0] <= FINESTRA_CORREZIONE:
            return [_ricerca(prima[1], sito)]
        cercata = _COSA_CERCATA.search(str(testo or ""))
        if cercata and len(cercata.group("cosa")) <= 80:
            self.ultima_cosa = (self._ora(), cercata.group("cosa").strip(" «»\""))
        browser = self._browser() if re.search(r"indietro|avanti|ricarica|aggiorna|scheda|pagina", t) else False
        return capisci(testo, self.ultimo_scorrimento, self._ora(), browser=browser,
                       app_esiste=self._app_esiste if t.startswith(("apri", "avvia", "lancia", "fai partire", "vai")) else
                       (lambda n: False))

    def esegui(self, passi, livello="irreversibili", chiedi_fn=None) -> str:
        """Esegue i passi attraverso la guardia. Restituisce l'esito; ValueError se una conferma è negata."""
        from . import guardia
        mod = self._mod()
        if chiedi_fn is not None and hasattr(mod, "conferma_clic"):   # clic «qui» su Invia/Elimina: conferma a voce
            mod.conferma_clic = lambda descrizione: chiedi_fn(descrizione)
        esiti = []
        for verbo, a in passi:
            nome_strumento = {"scorri": "scorri", "tasti": "tasti", "scrivi": "scrivi", "apri_app": "apri_app",
                              "apri_url": "apri_url", "clic": "clic"}[verbo]
            ok, motivo = guardia.controlla_azione_diretta(f"mcp__schermo__{nome_strumento}", dict(a), livello=livello,
                                                          chiedi_fn=chiedi_fn)
            if not ok:
                raise ValueError(motivo)
            if verbo == "scorri":
                esiti.append(mod.scorri_qui(a["scatti"]))
                self.ultimo_scorrimento = (self._ora(), a["scatti"])
            elif verbo == "tasti":
                esiti.append(mod._tasti_interno(a["combinazione"]))
                if a["combinazione"] in ("pgdn", "pgup"):
                    self.ultimo_scorrimento = None
            elif verbo == "scrivi":
                esiti.append(mod._scrivi_veloce(a["testo"]))
            elif verbo == "apri_app":
                esiti.append(mod._apri_app_interno(a["nome"]))
            elif verbo == "apri_url":
                esiti.append(mod.apri_url(a["url"]))
            elif verbo == "clic":
                esiti.append(mod.clic_qui(a["pulsante"], a.get("doppio", False)))
        return "; ".join(str(e) for e in esiti)


def processo_davanti() -> str:
    """Nome dell'eseguibile della finestra in primo piano (es. "chrome.exe"), "" se non si sa."""
    import ctypes
    import ctypes.wintypes as wt
    user32 = ctypes.windll.user32
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    if not pid.value:
        return ""
    import psutil
    return psutil.Process(pid.value).name()
