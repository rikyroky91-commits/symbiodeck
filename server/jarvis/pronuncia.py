"""Pronuncia per Piper (dal 2026-12-10): le parole inglesi scritte come si dicono in italiano.

Piper (it_IT-paola-medium, la voce di emergenza e della modalità privata) usa le regole di pronuncia italiane di
espeak e legge le parole inglesi "all'italiana": "Steam" diventa "ste-am", "driver" "drì-ver", "Windows" "uin-dò-ues".
Jarvis parla del PC tutto il giorno, quindi qui c'è il lessico che gli serve, scritto come si dice, con l'accento
dove cade. edge-tts (le voci neurali online) queste parole le sa già: si usa solo prima di Piper
(emergenza.SintesiLocale). Unità e simboli li sistema già trame.pulisci_per_voce.

Idea da rayban-claude (Pronuncia.kt, MIT, https://github.com/martucc/rayban-claude), con il dizionario rifatto per
il PC. Per aggiungere una parola: PAROLE (maiuscole indifferenti) o SIGLE (solo scritte in maiuscolo, così "ram" o
"pc" dentro una frase normale restano come sono).
"""
import re

PAROLE = {
    # Jarvis e i suoi pezzi
    "jarvis": "giàrvis", "claude": "clod", "claude code": "clod còud", "haiku": "àicu", "ultron": "àltron",
    "alexa": "alèxa", "echo": "ècou", "moonlight": "mùnlait", "apollo": "apòllo", "tailscale": "tèilsceil",
    "afterburner": "àfterbèrner", "rivatuner": "rivatiùner", "whisper": "uìsper",
    # programmi e servizi
    "windows": "uìndous", "microsoft": "màicrosoft", "steam": "stìm", "discord": "dìscord", "chrome": "cròum",
    "google": "gùgol", "youtube": "iutùb", "spotify": "spòtifai", "whatsapp": "uotsàpp", "netflix": "nètflix",
    "amazon": "àmazon", "twitch": "tuìc", "github": "ghìtab", "copilot": "còpailot", "chatgpt": "ciat gi pi tì",
    "teams": "tìms", "outlook": "àutluk", "office": "òffis", "explorer": "esplòrer", "edge": "ègg",
    "nvidia": "envìdia", "geforce": "gifòrs", "apple": "èpol", "apple watch": "èpol uòc", "iphone": "aifòn",
    "meta": "mèta", "quest": "cuèst",
    # parole del PC e dei giochi
    "driver": "dràiver", "update": "àpdeit", "download": "daunlòd", "upload": "aplòd", "file": "fàil",
    "files": "fàils", "desktop": "dèsktop", "screenshot": "scrìnsciot", "mouse": "màus", "browser": "bràuser",
    "router": "ràuter", "wifi": "uaifài", "wi-fi": "uaifài", "bluetooth": "blutùt", "online": "onlàin",
    "offline": "oflàin", "email": "imèil", "e-mail": "imèil", "mail": "mèil", "computer": "compiùter",
    "smartphone": "smàrtfon", "tablet": "tàblet", "headset": "èdset", "software": "sòftuer", "hardware": "àrduer",
    "account": "accàunt", "login": "lògin", "logout": "logàut", "password": "pàssuord", "backup": "bècap",
    "cloud": "clàud", "hard disk": "ard disc", "streaming": "strìming", "stream": "strìm", "bitrate": "bìtreit",
    "gaming": "ghèiming", "game": "ghèim", "replay": "riplèi", "screen": "scrìn", "timer": "tàimer",
    "weekend": "uikènd", "meeting": "mìting", "team": "tìm", "ok": "okèi", "okay": "okèi",
}

SIGLE = {
    "GPU": "gi pi ù", "CPU": "ci pi ù", "VRAM": "vu ram", "RAM": "ram", "SSD": "esse esse dì", "USB": "u esse bì",
    "PC": "pi cì", "RTX": "erre ti ics", "HDMI": "acca di emme ì", "HEVC": "acca e vu ci", "AV1": "a vu uno",
    "VPN": "vu pi ènne", "LAN": "lan", "NAS": "nas", "BIOS": "bàios", "OBS": "o bi esse",
}


def _regola(chiavi, maiuscole):
    # prima le chiavi più lunghe ("apple watch" prima di "apple"); confini senza lettere, cifre o trattini attorno
    alternative = "|".join(re.escape(k) for k in sorted(chiavi, key=len, reverse=True))
    return re.compile(rf"(?<![\w-])({alternative})(?![\w-])", 0 if maiuscole else re.I)


_PAROLE = _regola(PAROLE, maiuscole=False)
_SIGLE = _regola(SIGLE, maiuscole=True)


def per_piper(testo):
    """Il testo con le parole inglesi e le sigle scritte come si dicono, pronto per Piper."""
    if not testo:
        return testo
    testo = _SIGLE.sub(lambda m: SIGLE[m.group(1)], testo)
    return _PAROLE.sub(lambda m: PAROLE[m.group(1).lower()], testo)
