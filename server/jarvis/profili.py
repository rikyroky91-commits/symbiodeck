"""Profili dei modelli: una scelta sola che imposta tutti i modelli di Jarvis (dal 2026-12-16).

La scelta modello per modello resta (profilo «personalizzato»: impostazioni del tablet). Un profilo è solo un
gruppo di valori già provati insieme; se poi cambi a mano uno dei suoi modelli, il profilo torna «personalizzato».

- gemini_claude: Gemini dove conta la velocità (lo schermo: Maverick in Live con gemini-4-live, il più preciso
  provato, 0,75-1,2 s a clic; trova-bersaglio e riserva REST con gemini-3.8-flash), Claude dove conta
  l'affidabilità (la voce con Haiku, ~1,4 s e il carattere di Jarvis; i compiti lunghi con Opus). Più i comandi
  istantanei e Turbo, che saltano del tutto i modelli quando non servono. È il profilo dell'utente.
- solo_claude: niente chiave Gemini; Maverick con Sonnet.
- gemini: Gemini ovunque si può (voce e schermo); i compiti lunghi restano a Claude Code (non c'è alternativa).
- locale: tutto sul PC (cervello locale sempre), niente Internet.
"""

PROFILI = {
    "gemini_claude": {
        "modello_voce": "haiku", "effort_voce": "low",
        "modello_compiti": "opus", "effort_compiti": "medium",
        "modello_pilota": "live", "gemini_live_modello": "gemini-4-live", "gemini_modello": "gemini-3.8-flash",
        "velocita_pilota": "normale", "coordinate_live": "trova", "pilota_streaming": True,
        "turbo": True, "istantanei": True, "pilota_attivo": True, "emergenza": "auto",
    },
    "solo_claude": {
        "modello_voce": "haiku", "effort_voce": "low",
        "modello_compiti": "opus", "effort_compiti": "medium",
        "modello_pilota": "sonnet", "effort_pilota": "low",
        "turbo": False, "istantanei": True, "pilota_attivo": True, "emergenza": "auto",
    },
    "gemini": {
        "modello_voce": "gemini", "gemini_modello": "gemini-3.8-flash",
        "modello_compiti": "opus", "effort_compiti": "medium",
        "modello_pilota": "live", "gemini_live_modello": "gemini-4-live", "coordinate_live": "trova",
        "pilota_streaming": True, "turbo": True, "istantanei": True, "pilota_attivo": True, "emergenza": "auto",
    },
    "locale": {"emergenza": "sempre", "istantanei": True},
}
NOMI = {"personalizzato": "Personalizzato", "gemini_claude": "Gemini + Claude (il più veloce e affidabile)",
        "solo_claude": "Solo Claude", "gemini": "Gemini ovunque si può", "locale": "Solo locale (offline)"}
SCELTE = list(NOMI)
# i valori che decidono quale modello fa cosa: se cambiano a mano il profilo diventa «personalizzato»
CHIAVI_MODELLI = {"modello_voce", "modello_compiti", "modello_pilota", "gemini_live_modello", "gemini_modello",
                  "emergenza"}


def espandi(nuove: dict, attuali: dict) -> dict:
    """Le impostazioni da cambiare: con un profilo scelto, tutti i suoi valori (quelli scritti a mano nella stessa
    richiesta vincono); con un modello cambiato a mano, anche profilo_modelli = personalizzato."""
    nuove = dict(nuove)
    profilo = nuove.get("profilo_modelli")
    if profilo in PROFILI:
        return {**PROFILI[profilo], **nuove}
    attivo = attuali.get("profilo_modelli")
    if profilo is None and attivo in PROFILI:
        valori = PROFILI[attivo]
        if any(k in valori and nuove[k] != valori[k] for k in nuove if k in CHIAVI_MODELLI):
            nuove["profilo_modelli"] = "personalizzato"
    return nuove
