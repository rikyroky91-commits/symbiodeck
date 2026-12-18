"""Barra di scrittura fluttuante stile Spotlight per Jarvis & Maverick (`jarvis/campo_scrivi.py`).

`python -m jarvis.campo_scrivi X Y LARGHEZZA ALTEZZA` (pixel veri dello schermo).
- Finestra arrotondata su Windows 11 (`DWMWA_WINDOW_CORNER_PREFERENCE = 2`) con bordo grigio sottile via DWM;
- Campo multi-riga auto-espandibile (1-4 righe a capo compreso: Invio invia, Shift+Invio va a capo, Esc/fuori chiude);
- Cronologia degli ultimi 10 comandi (`Su`/`Giù`) in `jarvis-dati/cronologia-barra.json`;
- Selettore esplicito della destinazione (`Esecutore`, `Maverick`, `Auto`, ciclabile con `Tab`);
- Esclusa dagli screenshot come la sfera (`WDA_EXCLUDEFROMCAPTURE`, salvo `JARVIS_OVERLAY_REGISTRABILE=1`).

Grafica rifatta il 2026-12-18 («la grafica di maverick è orrenda, la barra di scrittura esce oltre il widget e non
c'è feedback al passaggio del mouse»). Prima i font erano in punti: con lo schermo a 200% un 11 pt diventava 40 px
per riga e il contenuto chiedeva ~180 px in una finestra di 108, così il campo era tagliato a metà e i pulsanti
non si vedevano. Ora tutto è in pixel veri e le misure escono da `disposizione()` (funzione pura, provata in
`tests/test_campo_scrivi_grafica.py`): campo, pillole e pulsanti stanno sempre dentro la finestra, con margini
uguali; il testo lungo va a capo e la finestra si allunga riga per riga (massimo 4). Tutto è disegnato su un Canvas
(rettangoli arrotondati) e ogni pulsante ha gli stati normale / passaggio del mouse / premuto; il campo ha
contorno grigio, più chiaro al passaggio e ambra quando ha il fuoco.
"""
import ctypes
import json
import os
import sys
import urllib.request
from pathlib import Path

SEGNAPOSTO = "Scrivi un comando…   Invio invia · Shift+Invio a capo"
SUGGERIMENTO = "Tab cambia"

# Palette scura opaca dello stile Skydive (2026-12-16) con l'ambra di Maverick
SFONDO = "#18181B"
SUPERFICIE = "#222226"
CONTORNO, CONTORNO_SOPRA = "#34343A", "#55555E"
FUOCO, FUOCO_SOPRA = "#9A6B22", "#FFB341"          # ambra smorzata col fuoco, piena col mouse sopra
TESTO, TENUE, SPENTO = "#F4F4F5", "#8E8E95", "#5E5E66"
AMBRA, AMBRA_TXT = "#FFB341", "#1A0E00"
VERDE, ROSSO = "#3DDC97", "#F87171"
BORDO_FINESTRA = "#3A3A40"

# (riempimento, contorno, testo) per stato: normale, sopra (mouse), premuto
STILI = {
    "pillola": {"normale": ("#202024", "#2E2E33", TENUE), "sopra": ("#34343A", "#62626C", TESTO),
                "premuto": ("#42424A", "#70707A", TESTO)},
    # Maverick non scelto: al passaggio del mouse anticipa la sua ambra
    "pillola_ambra": {"normale": ("#202024", "#2E2E33", TENUE), "sopra": ("#2E2416", "#9A6B22", AMBRA),
                      "premuto": ("#3D2E17", AMBRA, AMBRA)},
    "scelta_chiara": {"normale": ("#E4E4E7", "#E4E4E7", SFONDO), "sopra": ("#FFFFFF", "#FFFFFF", SFONDO),
                      "premuto": ("#C9C9CF", "#C9C9CF", SFONDO)},
    "scelta_ambra": {"normale": (AMBRA, AMBRA, AMBRA_TXT), "sopra": ("#FFC870", "#FFC870", AMBRA_TXT),
                     "premuto": ("#E39A2C", "#E39A2C", AMBRA_TXT)},
    "invia": {"normale": ("#E4E4E7", "#E4E4E7", SFONDO), "sopra": ("#FFFFFF", AMBRA, SFONDO),
              "premuto": ("#C9C9CF", "#C9C9CF", SFONDO)},
    "invia_spento": {"normale": ("#26262A", "#2E2E33", SPENTO), "sopra": ("#26262A", "#2E2E33", SPENTO),
                     "premuto": ("#26262A", "#2E2E33", SPENTO)},
    "chiudi": {"normale": (SFONDO, SFONDO, TENUE), "sopra": ("#34343A", "#34343A", TESTO),
               "premuto": ("#5A2626", "#5A2626", TESTO)},
    "inviato": {"normale": (VERDE, VERDE, "#03140C")},
    "errore": {"normale": (ROSSO, ROSSO, "#1F0606")},
}

DESTINAZIONI = [
    ("esecutore", "Esecutore"),
    ("maverick", "Maverick"),
    ("auto", "Auto"),
]
FILE_CRONOLOGIA = Path(__file__).resolve().parent.parent / "jarvis-dati" / "cronologia-barra.json"

# Misure di base in pixel veri, pensate per il riquadro di 560 x 108 che dà la sfera (sovrimpressione.CAMPO_*)
BASE_L, BASE_A = 560, 108
RIGHE_MAX = 4


def scala(larghezza, altezza):
    """Fattore delle misure: 1 col riquadro di base, più grande se la sfera ne dà uno più grande (al massimo 2,5)."""
    return max(1.0, min(2.5, min(larghezza / BASE_L, altezza / BASE_A)))


def misure(s=1.0):
    """Margini, raggi e font (in pixel) per il fattore `s`."""
    r = lambda v: max(1, int(round(v * s)))  # noqa: E731
    return {"margine": r(10), "spazio": r(8), "piede": r(28), "pad_x": r(12), "pad_y": r(8),
            "spazio_pillole": r(6), "pad_pillola": r(12), "raggio_campo": r(10), "raggio_pillola": r(8),
            "font_testo": r(15), "font_piccolo": r(12)}


def disposizione(larghezza, altezza, righe, linea, larghezze_pillole, larghezza_invia, larghezza_suggerimento=0,
                 s=1.0):
    """Dove va ogni pezzo della barra, in pixel della finestra. Pura: niente Tk.

    `altezza` è quella minima data dalla sfera; con più righe la finestra si allunga (`altezza_finestra`).
    Restituisce i rettangoli (x0, y0, x1, y1) di campo, testo, pillole, chiudi e invia, e la posizione del
    suggerimento «Tab cambia» (None se non ci sta)."""
    m = misure(s)
    mg, sp, ph = m["margine"], m["spazio"], m["piede"]
    righe = max(1, min(RIGHE_MAX, int(righe)))
    campo_min = altezza - 2 * mg - sp - ph
    campo_h = max(campo_min, righe * linea + 2 * m["pad_y"])
    alt_fin = 2 * mg + campo_h + sp + ph
    campo = (mg, mg, larghezza - mg, mg + campo_h)
    testo_h = min(righe * linea, campo_h - 2 * m["pad_y"])
    testo_y = mg + max(m["pad_y"], (campo_h - testo_h) // 2)
    testo = (mg + m["pad_x"], testo_y, larghezza - mg - m["pad_x"], testo_y + testo_h)

    y0 = mg + campo_h + sp
    y1 = y0 + ph
    invia = (larghezza - mg - larghezza_invia, y0, larghezza - mg, y1)
    chiudi = (invia[0] - sp - ph, y0, invia[0] - sp, y1)
    pillole, x = [], mg
    for lw in larghezze_pillole:
        pillole.append((x, y0, x + lw, y1))
        x += lw + m["spazio_pillole"]
    fine_pillole = pillole[-1][2] if pillole else mg
    suggerimento = None
    if larghezza_suggerimento and fine_pillole + sp + larghezza_suggerimento <= chiudi[0] - sp:
        suggerimento = (fine_pillole + sp + m["pad_y"] // 2, (y0 + y1) // 2)
    return {"altezza_finestra": alt_fin, "campo": campo, "testo": testo, "pillole": pillole,
            "chiudi": chiudi, "invia": invia, "suggerimento": suggerimento, "righe": righe}


def punti_arrotondati(x0, y0, x1, y1, raggio):
    """Punti per `create_polygon(..., smooth=True)` di un rettangolo con gli angoli arrotondati."""
    r = max(0, min(raggio, (x1 - x0) / 2, (y1 - y0) / 2))
    return [x0 + r, y0, x0 + r, y0, x1 - r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y0 + r, x1, y1 - r,
            x1, y1 - r, x1, y1, x1 - r, y1, x1 - r, y1, x0 + r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
            x0, y1 - r, x0, y0 + r, x0, y0 + r, x0, y0]


def stile_pulsante(chiave, destinazione, vuoto, esito=None):
    """Nome dello stile di un pulsante (chiave: una destinazione, «invia» o «chiudi»)."""
    if chiave == "invia":
        return esito or ("invia_spento" if vuoto else "invia")
    if chiave == "chiudi":
        return "chiudi"
    if chiave == destinazione:
        return "scelta_ambra" if chiave == "maverick" else "scelta_chiara"
    return "pillola_ambra" if chiave == "maverick" else "pillola"


def colore_contorno_campo(fuoco, sopra):
    if fuoco:
        return FUOCO_SOPRA if sopra else FUOCO
    return CONTORNO_SOPRA if sopra else CONTORNO


def _leggi_cronologia(file_cronologia=FILE_CRONOLOGIA):
    try:
        voci = json.loads(Path(file_cronologia).read_text(encoding="utf-8"))
        return [str(v) for v in voci if str(v).strip()][-10:]
    except (OSError, ValueError, TypeError):
        return []


def _salva_cronologia(testo, file_cronologia=FILE_CRONOLOGIA):
    t = str(testo or "").strip()
    if not t:
        return
    voci = [v for v in _leggi_cronologia(file_cronologia) if v != t]
    voci.append(t)
    try:
        Path(file_cronologia).parent.mkdir(parents=True, exist_ok=True)
        Path(file_cronologia).write_text(json.dumps(voci[-10:], ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def manda(testo, porta=None, chiave=None, destinazione="esecutore"):
    porta = porta or int(os.environ.get("JARVIS_PORTA", "47802") or 47802)
    chiave = chiave or os.environ.get("JARVIS_INTERNO", "")
    req = urllib.request.Request(
        f"http://127.0.0.1:{porta}/jarvis/interno/menu",
        data=json.dumps({"azione": "scrivi", "testo": testo, "destinazione": destinazione}).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Interno": chiave},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"{}").get("ok", False)


def _davanti(hwnd):
    """Porta la finestra davanti con la tastiera. Windows lo nega a chi non ha ricevuto l'ultimo input (qui il clic
    l'ha preso il gancio della sfera): un Alt finto sblocca SetForegroundWindow."""
    u = ctypes.windll.user32
    u.keybd_event(0x12, 0, 0, 0)
    u.keybd_event(0x12, 0, 2, 0)
    u.ShowWindow(hwnd, 5)
    u.SetForegroundWindow(hwnd)


def _colorref(esadecimale):
    v = esadecimale.lstrip("#")
    return int(v[4:6], 16) << 16 | int(v[2:4], 16) << 8 | int(v[0:2], 16)


def _stile_win11(hwnd):
    """Angoli arrotondati reali, modalità scura e bordo grigio sottile via DWM su Windows 11 (niente errori su 10)."""
    try:
        dwmapi = ctypes.windll.dwmapi
        c_int = ctypes.c_int
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(c_int(1)), ctypes.sizeof(c_int))   # DARK_MODE
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(c_int(2)), ctypes.sizeof(c_int))   # DWMWCP_ROUND
        dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(ctypes.c_uint(_colorref(BORDO_FINESTRA))),
                                     ctypes.sizeof(ctypes.c_uint))                             # BORDER_COLOR
    except (AttributeError, OSError):
        pass


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    x, y, w, h = (int(v) for v in argv[:4])
    w = max(BASE_L, w)
    h = max(BASE_A, h)
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # pixel veri, come la sfera
    except (AttributeError, OSError):
        pass
    import tkinter as tk
    import tkinter.font as tkfont

    s = scala(w, h)
    m = misure(s)
    rad = tk.Tk()
    rad.overrideredirect(True)
    rad.attributes("-topmost", True)
    rad.configure(bg=SFONDO)
    rad.geometry(f"{w}x{h}+{x}+{y}")

    # font in pixel (dimensione negativa): con lo schermo al 200% i punti raddoppierebbero e la barra uscirebbe
    f_testo = tkfont.Font(family="Segoe UI", size=-m["font_testo"])
    f_pulsante = tkfont.Font(family="Segoe UI Semibold", size=-m["font_piccolo"])
    f_suggerimento = tkfont.Font(family="Segoe UI", size=-m["font_piccolo"])
    linea = f_testo.metrics("linespace")
    larghezze_pillole = [f_pulsante.measure(t) + 2 * m["pad_pillola"] for _k, t in DESTINAZIONI]
    larghezza_invia = max(f_pulsante.measure("Invia ↵"), f_pulsante.measure("Non inviato"),
                          f_pulsante.measure("Inviato ✓")) + 2 * m["pad_pillola"]
    larghezza_sugg = f_suggerimento.measure(SUGGERIMENTO)

    tela = tk.Canvas(rad, bg=SFONDO, highlightthickness=0, borderwidth=0)
    tela.pack(fill="both", expand=True)

    voce = tk.Text(tela, bg=SUPERFICIE, fg=TENUE, insertbackground=TESTO, insertwidth=max(2, int(2 * s)),
                   selectbackground="#5A4320", selectforeground=TESTO, inactiveselectbackground="#3A2E1A",
                   relief="flat", font=f_testo, height=1, wrap="word", undo=True, highlightthickness=0,
                   borderwidth=0, padx=0, pady=0, spacing1=0, spacing3=0)
    voce.insert("1.0", SEGNAPOSTO)
    voce_item = tela.create_window(0, 0, window=voce, anchor="nw")

    cronologia = _leggi_cronologia()
    stato = {"vuoto": True, "dest": "esecutore", "idx": len(cronologia), "inviando": False, "righe": 1,
             "sopra": None, "premuto": None, "fuoco": False, "sopra_campo": set(), "esito": None,
             "testo_invia": "Invia ↵", "lay": None}

    def _testo_vuoto():
        return stato["vuoto"] or not voce.get("1.0", "end-1c").strip()

    def _rettangolo(chiave):
        lay = stato["lay"]
        if chiave == "invia":
            return lay["invia"]
        if chiave == "chiudi":
            return lay["chiudi"]
        return lay["pillole"][[k for k, _ in DESTINAZIONI].index(chiave)]

    # Gli oggetti si creano una volta e poi si aggiornano sul posto: cancellare e ricreare quello sotto il mouse fa
    # rifare a Tk la scelta dell'oggetto corrente, con un nuovo <Enter> che ridisegna di nuovo (ciclo senza fine).
    oggetti = {}

    def _disegna_pulsante(chiave, etichetta):
        nome = stile_pulsante(chiave, stato["dest"], _testo_vuoto(), stato["esito"])
        stili = STILI[nome]
        quale = "normale"
        if stato["premuto"] == chiave and stato["sopra"] == chiave:
            quale = "premuto"
        elif stato["sopra"] == chiave:
            quale = "sopra"
        riemp, contorno, col_testo = stili.get(quale, stili["normale"])
        x0, y0, x1, y1 = _rettangolo(chiave)
        raggio = m["raggio_pillola"] if chiave != "chiudi" else (y1 - y0) // 2
        if chiave not in oggetti:
            oggetti[chiave] = (tela.create_polygon(0, 0, 1, 1, smooth=True, width=1, tags=(f"area_{chiave}",)),
                               tela.create_text(0, 0, tags=(f"area_{chiave}",),
                                                font=f_pulsante if chiave != "chiudi" else f_testo))
        fondo, scritta = oggetti[chiave]
        tela.coords(fondo, *punti_arrotondati(x0, y0, x1 - 1, y1 - 1, raggio))
        tela.itemconfigure(fondo, fill=riemp, outline=contorno)
        tela.coords(scritta, (x0 + x1) // 2, (y0 + y1) // 2)
        tela.itemconfigure(scritta, text=etichetta, fill=col_testo)

    def _disegna_campo():
        x0, y0, x1, y1 = stato["lay"]["campo"]
        sopra = bool(stato["sopra_campo"])
        if "campo" not in oggetti:
            oggetti["campo"] = tela.create_polygon(0, 0, 1, 1, smooth=True, fill=SUPERFICIE, tags=("campo",))
            tela.tag_lower("campo")
        tela.coords(oggetti["campo"], *punti_arrotondati(x0, y0, x1 - 1, y1 - 1, m["raggio_campo"]))
        tela.itemconfigure(oggetti["campo"], outline=colore_contorno_campo(stato["fuoco"], sopra),
                           width=max(1, int(round(1.5 * s))) if stato["fuoco"] else 1)

    def ridisegna(cambia_finestra=False):
        lay = disposizione(w, h, stato["righe"], linea, larghezze_pillole, larghezza_invia, larghezza_sugg, s)
        stato["lay"] = lay
        if cambia_finestra:
            rad.geometry(f"{w}x{lay['altezza_finestra']}+{x}+{y}")
        tela.configure(width=w, height=lay["altezza_finestra"])
        tx0, ty0, tx1, ty1 = lay["testo"]
        tela.coords(voce_item, tx0, ty0)
        tela.itemconfigure(voce_item, width=tx1 - tx0, height=ty1 - ty0)
        _disegna_campo()
        for k, etichetta in DESTINAZIONI:
            _disegna_pulsante(k, etichetta)
        _disegna_pulsante("chiudi", "×")
        _disegna_pulsante("invia", stato["testo_invia"])
        if "sugg" not in oggetti:
            oggetti["sugg"] = tela.create_text(0, 0, text=SUGGERIMENTO, anchor="w", fill=SPENTO,
                                               font=f_suggerimento, state="disabled")
        if lay["suggerimento"]:
            tela.coords(oggetti["sugg"], *lay["suggerimento"])
            tela.itemconfigure(oggetti["sugg"], state="disabled")
        else:
            tela.itemconfigure(oggetti["sugg"], state="hidden")

    def _aggiorna_pulsanti():
        for k, etichetta in DESTINAZIONI:
            _disegna_pulsante(k, etichetta)
        _disegna_pulsante("chiudi", "×")
        _disegna_pulsante("invia", stato["testo_invia"])

    def _pulisci_segnaposto():
        if stato["vuoto"]:
            voce.delete("1.0", "end")
            voce.configure(fg=TESTO)
            stato["vuoto"] = False
            _disegna_pulsante("invia", stato["testo_invia"])

    def _righe_visibili():
        """Righe a schermo, contando anche gli a capo automatici del testo lungo."""
        if stato["vuoto"]:
            return 1
        try:
            n = voce.count("1.0", "end-1c", "displaylines")
            n = (n[0] if isinstance(n, tuple) else n) or 0
        except tk.TclError:
            n = int(voce.index("end-1c").split(".")[0]) - 1
        return max(1, min(RIGHE_MAX, n + 1))

    def _adatta_altezza(_ev=None):
        righe = _righe_visibili()
        if righe != stato["righe"]:
            stato["righe"] = righe
            ridisegna(cambia_finestra=True)
        else:
            _disegna_pulsante("invia", stato["testo_invia"])
        voce.see("insert")

    def _seleziona(dest):
        stato["dest"] = dest
        _aggiorna_pulsanti()

    def _invio(_ev=None):
        if stato["inviando"]:
            return "break"
        testo = "" if stato["vuoto"] else voce.get("1.0", "end-1c").strip()
        if not testo:
            return "break"
        stato["inviando"] = True
        voce.configure(state="disabled")
        _salva_cronologia(testo)
        stato["testo_invia"] = "Invio…"
        _disegna_pulsante("invia", stato["testo_invia"])
        rad.update_idletasks()
        try:
            manda(testo, destinazione=stato["dest"])
            stato["esito"], stato["testo_invia"], attesa = "inviato", "Inviato ✓", 220
        except (OSError, ValueError):
            stato["esito"], stato["testo_invia"], attesa = "errore", "Non inviato", 1200
        _disegna_pulsante("invia", stato["testo_invia"])
        rad.update_idletasks()
        rad.after(attesa, rad.destroy)
        return "break"

    azioni = {"chiudi": rad.destroy, "invia": _invio}

    # ---- passaggio del mouse e clic sui pulsanti (fondo e scritta hanno lo stesso tag area_<chiave>)
    def _entra(chiave):
        stato["sopra"] = chiave
        attivo = not (chiave == "invia" and (_testo_vuoto() or stato["inviando"]))
        tela.configure(cursor="hand2" if attivo else "")
        _disegna_pulsante(chiave, _etichetta(chiave))

    def _esci(chiave):
        if stato["sopra"] == chiave:
            stato["sopra"] = None
        tela.configure(cursor="")
        _disegna_pulsante(chiave, _etichetta(chiave))

    def _premi(chiave):
        stato["premuto"] = chiave
        _disegna_pulsante(chiave, _etichetta(chiave))

    def _rilascia(chiave):
        era = stato["premuto"] == chiave and stato["sopra"] == chiave
        stato["premuto"] = None
        _disegna_pulsante(chiave, _etichetta(chiave))
        if not era:
            return
        if chiave in azioni:
            azioni[chiave]()
        else:
            _seleziona(chiave)
            voce.focus_set()

    def _etichetta(chiave):
        if chiave == "invia":
            return stato["testo_invia"]
        if chiave == "chiudi":
            return "×"
        return dict(DESTINAZIONI)[chiave]

    for chiave in [k for k, _ in DESTINAZIONI] + ["chiudi", "invia"]:
        area = f"area_{chiave}"
        tela.tag_bind(area, "<Enter>", lambda _e, c=chiave: _entra(c))
        tela.tag_bind(area, "<Leave>", lambda _e, c=chiave: _esci(c))
        tela.tag_bind(area, "<ButtonPress-1>", lambda _e, c=chiave: _premi(c))
        tela.tag_bind(area, "<ButtonRelease-1>", lambda _e, c=chiave: _rilascia(c))

    # ---- campo: contorno più chiaro col mouse sopra, ambra col fuoco
    def _campo_sopra(chi, dentro):
        (stato["sopra_campo"].add if dentro else stato["sopra_campo"].discard)(chi)
        if dentro:
            tela.configure(cursor="xterm")
        elif not stato["sopra"]:
            tela.configure(cursor="")
        _disegna_campo()

    def _campo_fuoco(dentro):
        stato["fuoco"] = dentro
        _disegna_campo()

    def _clic_campo(_ev=None):
        voce.focus_set()
        _pulisci_segnaposto()
        voce.mark_set("insert", "end-1c")

    tela.tag_bind("campo", "<Enter>", lambda _e: _campo_sopra("forma", True))
    tela.tag_bind("campo", "<Leave>", lambda _e: _campo_sopra("forma", False))
    tela.tag_bind("campo", "<Button-1>", _clic_campo)
    voce.bind("<Enter>", lambda _e: _campo_sopra("testo", True), add=True)
    voce.bind("<Leave>", lambda _e: _campo_sopra("testo", False), add=True)
    voce.bind("<FocusIn>", lambda _e: _campo_fuoco(True), add=True)
    voce.bind("<FocusOut>", lambda _e: _campo_fuoco(False), add=True)

    def _tasto_invio(ev):
        if ev.state & 0x0001:   # Shift+Invio: a capo normale
            _pulisci_segnaposto()
            rad.after(10, _adatta_altezza)
            return None
        return _invio()

    def _su_tab(_ev):
        ordine = [k for k, _ in DESTINAZIONI]
        _seleziona(ordine[(ordine.index(stato["dest"]) + 1) % len(ordine)])
        return "break"

    def _su_freccia(delta):
        if not cronologia:
            return "break"
        _pulisci_segnaposto()
        stato["idx"] = max(0, min(len(cronologia), stato["idx"] + delta))
        voce.delete("1.0", "end")
        if stato["idx"] < len(cronologia):
            voce.insert("1.0", cronologia[stato["idx"]])
        rad.after(10, _adatta_altezza)
        return "break"

    def _tasto(ev):
        if stato["vuoto"] and ev.keysym not in ("Return", "Escape", "Tab", "Up", "Down", "Shift_L", "Shift_R",
                                                "Control_L", "Control_R", "Alt_L", "Alt_R"):
            _pulisci_segnaposto()
        rad.after(10, _adatta_altezza)

    voce.bind("<Button-1>", lambda _e: _pulisci_segnaposto(), add=True)
    voce.bind("<<Paste>>", lambda _e: (_pulisci_segnaposto(), rad.after(10, _adatta_altezza)), add=True)
    voce.bind("<KeyPress>", _tasto, add=True)
    voce.bind("<Return>", _tasto_invio)
    voce.bind("<Tab>", _su_tab)
    voce.bind("<Up>", lambda _e: _su_freccia(-1) if voce.index("insert").startswith("1.") else None)
    voce.bind("<Down>", lambda _e: _su_freccia(1) if int(voce.index("insert").split(".")[0]) >= int(voce.index("end-1c").split(".")[0]) else None)
    rad.bind("<Escape>", lambda _e: rad.destroy())
    rad.bind("<FocusOut>", lambda _e: rad.after(120, lambda: (None if rad.focus_get() or stato["inviando"] else rad.destroy())))

    ridisegna(cambia_finestra=True)
    rad.update_idletasks()
    hwnd = ctypes.windll.user32.GetParent(rad.winfo_id()) or rad.winfo_id()
    _stile_win11(hwnd)
    if os.environ.get("JARVIS_OVERLAY_REGISTRABILE") != "1":
        try:
            ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11)                  # WDA_EXCLUDEFROMCAPTURE
        except (AttributeError, OSError):
            pass
    _davanti(hwnd)
    rad.after(50, lambda: (rad.focus_force(), voce.focus_set(), voce.mark_set("insert", "1.0")))
    rad.mainloop()


if __name__ == "__main__":
    main()
