"""Lettura in blocco dei controlli di una finestra (UI Automation con la cache).

`schermo_mcp._raccogli` visita l'albero un controllo alla volta e per ognuno chiede nome, tipo, valore, posizione:
ogni domanda è una chiamata tra processi, e in un browser sono migliaia (10,6 s per niente, misurato il 2026-12-16).
Qui si chiede una volta sola «tutti i controlli utili e visibili, con queste proprietà» e Windows li manda insieme.

`leggi(hwnd)` restituisce una lista di dizionari (nome, tipo, valore, x, y, larghezza, altezza, attivo, password) in
ordine di lettura, oppure None se la lettura in blocco non è possibile (si torna alla visita).
"""
import threading

# identificatori di UI Automation (UIAutomationClient.h)
_NOME, _TIPO, _RETTANGOLO, _ATTIVO, _FUORI, _PASSWORD, _VALORE = 30005, 30003, 30001, 30010, 30022, 30019, 30045
_DISCENDENTI = 4
TIPI = {50000: "ButtonControl", 50002: "CheckBoxControl", 50003: "ComboBoxControl", 50004: "EditControl",
        50005: "HyperlinkControl", 50007: "ListItemControl", 50011: "MenuItemControl", 50013: "RadioButtonControl",
        50015: "SliderControl", 50019: "TabItemControl", 50020: "TextControl", 50024: "TreeItemControl",
        50029: "DataItemControl", 50030: "DocumentControl", 50031: "SplitButtonControl"}
SENZA_TESTI = tuple(t for t in TIPI if t != 50020)    # le scritte ferme non si cliccano e sono la maggior parte
MASSIMO = 1500


def _condizione(uia, tipi):
    """visibile E (tipo1 O tipo2 O …)"""
    per_tipo = [uia.CreatePropertyCondition(_TIPO, t) for t in tipi]
    cond = per_tipo[0]
    for altra in per_tipo[1:]:
        cond = uia.CreateOrCondition(cond, altra)
    return uia.CreateAndCondition(uia.CreatePropertyCondition(_FUORI, False), cond)


def _leggi_ora(hwnd, tipi, massimo, vivi=False):
    import uiautomation
    from uiautomation import uiautomation as interno
    with uiautomation.UIAutomationInitializerInThread():
        uia = interno._AutomationClient.instance().IUIAutomation
        richiesta = uia.CreateCacheRequest()
        for p in (_NOME, _TIPO, _RETTANGOLO, _ATTIVO, _PASSWORD, _VALORE):
            richiesta.AddProperty(p)
        # di solito niente riferimenti vivi agli elementi, solo i valori; per premerne uno servono (vivi=True)
        richiesta.AutomationElementMode = 1 if vivi else 0
        radice = uia.ElementFromHandle(int(hwnd))
        trovati = radice.FindAllBuildCache(_DISCENDENTI, _condizione(uia, tipi), richiesta)
        out = []
        for i in range(min(trovati.Length, massimo)):
            e = trovati.GetElement(i)
            try:
                r = e.CachedBoundingRectangle
                w, h = r.right - r.left, r.bottom - r.top
                if w <= 0 or h <= 0:
                    continue
                password = bool(e.CachedIsPassword)
                nome = str(e.CachedName or "").strip()[:120]
                valore = "" if password else str(e.GetCachedPropertyValue(_VALORE) or "")[:120]
                if not nome and not valore and e.CachedControlType not in (50004, 50003, 50030):
                    continue
                out.append({"nome": nome, "tipo": TIPI.get(e.CachedControlType, "CustomControl"), "valore": valore,
                            "x": r.left + w // 2, "y": r.top + h // 2, "larghezza": w, "altezza": h,
                            "attivo": bool(e.CachedIsEnabled), "password": password,
                            **({"elemento": e} if vivi else {})})
            except Exception:
                continue
        return out


def leggi(hwnd, secondi=1.5, testi=False, massimo=MASSIMO):
    """I controlli di `hwnd`, o None se in `secondi` non è arrivato niente. La domanda gira in un thread suo perché
    non si può interrompere: un'app bloccata non deve bloccare il pilota."""
    if not hwnd:
        return None
    esito = {}

    def lavora():
        try:
            esito["c"] = _leggi_ora(hwnd, tuple(TIPI) if testi else SENZA_TESTI, massimo)
        except Exception as e:     # noqa: BLE001  (qualsiasi guaio COM: si torna alla visita uno per uno)
            esito["errore"] = e
    t = threading.Thread(target=lavora, daemon=True, name="controlli-veloci")
    t.start()
    t.join(secondi)
    if t.is_alive():
        return []        # finestra lenta a rispondere: anche la visita lo sarebbe, meglio guardare lo schermo
    return esito.get("c")
