"""Quando un clic va confermato: il nome del pulsante e il testo del dialogo attorno (dal 2026-12-16).

Idea da Freefall (https://github.com/walidboulanouar/freefall, MIT, `src/freefall/safety/gate.py` regola 4 e
`src/freefall/decide/local.py`), riscritta da zero:
- un pulsante dal nome a rischio («Invia», «Elimina», «Paga») chiede conferma, come prima;
- un pulsante qualsiasi («OK», «Sì», «Continua») dentro un dialogo il cui testo è a rischio («Eliminare
  definitivamente 5 file?») chiede anche lui, a meno che non sia un pulsante che torna indietro (Annulla, No);
- prima di cercare le parole il testo si ripulisce: caratteri invisibili (spazi a larghezza zero, trattino morbido)
  e lettere «sosia» di altri alfabeti (la «а» cirillica dentro «Pаga») non bastano più a far passare un pulsante.

Modulo puro (niente Windows): lo usano schermo_mcp.py e i test.
"""
import re
import unicodedata

MAX_ETICHETTA = 60      # un testo più lungo non è il nome di un pulsante
MAX_DIALOGO = 600       # del testo del dialogo si guarda l'inizio

# Caratteri che non si vedono: spazi a larghezza zero, unione/non unione, trattino morbido, segni di direzione
_INVISIBILI = re.compile("[­͏؜ᅟᅠ឴឵᠎​-‏‪-‮"
                         "⁠-⁤⁦-⁯ㅤ﻿ﾠ]")
# Lettere di altri alfabeti identiche a quelle latine (cirillico e greco, minuscole e maiuscole)
_SOSIA = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ј": "j", "ѕ": "s",
    "ԁ": "d", "һ": "h", "ӏ": "l", "ԛ": "q", "ԝ": "w", "ɡ": "g",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C", "Т": "T",
    "Х": "X", "І": "I", "Ј": "J", "Ѕ": "S",
    "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u", "χ": "x",
    "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N", "Ο": "O",
    "Ρ": "P", "Τ": "T", "Υ": "Y", "Χ": "X",
})

PAROLE_RISCHIO = re.compile(
    r"\b(invia(?! a\b)|inviare|send(?! to\b)|elimina|eliminare|delete|cancella(?:re)?|rimuovi definitivamente|"
    r"svuota (?:il )?cestino|empty trash|paga|pagare|pay|acquista|compra|buy|conferma (?:l'|il )?ordine|"
    r"place order|formatta|disinstalla|uninstall|pubblica|publish|submit|abbonati|subscribe|"
    r"annulla (?:l'|il )?abbonamento|cancel subscription|bonifico|trasferisci|non salvare|don'?t save|"
    r"esci senza salvare|scarta|discard)\b", re.I)

# Nel testo di un dialogo pesano anche le frasi che dicono che non si torna indietro
PAROLE_RISCHIO_DIALOGO = re.compile(
    PAROLE_RISCHIO.pattern[:-3] + r"|definitivamente|permanentemente|permanently|irreversibil\w*|"
    r"non (?:potra|puo|potrai) essere annullat\w*|cannot be undone|can't be undone|perderai|will be lost|"
    r"modifiche non salvate|unsaved changes)\b", re.I)

# Pulsanti che tornano indietro: in un dialogo a rischio non chiedono nulla (tutta l'etichetta, non una parte:
# «Annulla abbonamento» non torna indietro)
TORNA_INDIETRO = re.compile(
    r"^(?:annulla|no|cancel|chiudi|close|indietro|back|non ora|not now|mantieni|keep|lascia stare|"
    r"tieni|torna indietro|go back|x)$", re.I)


def normalizza(testo) -> str:
    """Testo su una riga, senza invisibili, sosia e accenti: quello su cui cercare le parole."""
    t = _INVISIBILI.sub("", str(testo or ""))
    t = unicodedata.normalize("NFKC", t).translate(_SOSIA)
    t = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")
    return " ".join(t.replace("’", "'").split())


def rischio_etichetta(etichetta):
    """La parola a rischio nel nome di un pulsante (es. «invia»), o None. Solo nomi brevi: un paragrafo che
    contiene «send» non è un pulsante."""
    testo = normalizza(etichetta)
    if not testo or len(testo) > MAX_ETICHETTA:
        return None
    m = PAROLE_RISCHIO.search(testo)
    return m.group(1).lower() if m else None


def torna_indietro(etichetta) -> bool:
    return bool(TORNA_INDIETRO.match(normalizza(etichetta).rstrip(".!")))


def rischio_dialogo(etichetta, testo_dialogo):
    """La parola a rischio del dialogo in cui sta il pulsante, o None. None anche se il pulsante torna indietro."""
    if torna_indietro(etichetta):
        return None
    testo = normalizza(testo_dialogo)[:MAX_DIALOGO]
    if not testo:
        return None
    m = PAROLE_RISCHIO_DIALOGO.search(testo)
    return m.group(1).lower() if m else None


def motivo_conferma(etichetta, testo_dialogo=""):
    """Perché il clic va confermato (testo per la domanda), o None se può partire."""
    parola = rischio_etichetta(etichetta)
    if parola:
        return f"cliccare «{normalizza(etichetta)[:50]}» sullo schermo"
    parola = rischio_dialogo(etichetta, testo_dialogo)
    if parola:
        nome = normalizza(etichetta)[:30] or "il pulsante"
        return f"cliccare «{nome}» nel dialogo «{normalizza(testo_dialogo)[:80]}»"
    return None
