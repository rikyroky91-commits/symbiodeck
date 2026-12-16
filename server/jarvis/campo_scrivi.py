"""Barra di scrittura fluttuante stile Spotlight per Jarvis & Maverick (`jarvis/campo_scrivi.py`).

`python -m jarvis.campo_scrivi X Y LARGHEZZA ALTEZZA` (pixel veri dello schermo).
- Finestra arrotondata su Windows 11 (`DWMWA_WINDOW_CORNER_PREFERENCE = 2`), scura e leggibile;
- Campo multi-riga auto-espandibile (1-4 righe: Invio invia, Shift+Invio va a capo, Esc/fuori chiude);
- Cronologia degli ultimi 10 comandi (`Su`/`Giù`) in `jarvis-dati/cronologia-barra.json`;
- Selettore esplicito della destinazione (`Esecutore`, `Maverick`, `Auto`, ciclabile con `Tab`);
- Esclusa dagli screenshot come la sfera (`WDA_EXCLUDEFROMCAPTURE`, salvo `JARVIS_OVERLAY_REGISTRABILE=1`).
"""
import ctypes
import json
import os
import sys
import urllib.request
from pathlib import Path

SEGNAPOSTO = "Scrivi a Jarvis o Maverick…  (Invio invia · Shift+Invio a capo · Tab cambia motore)"
SFONDO, SUPERFICIE, BORDO, TESTO, TENUE = "#070D16", "#0D1726", "#39D5FF", "#EAF7FF", "#7693A8"
AMBRA, AMBRA_TXT = "#FFB341", "#1A0E00"
DESTINAZIONI = [
    ("esecutore", "🧠 Esecutore"),
    ("maverick", "✈ Maverick"),
    ("auto", "✨ Auto"),
]
FILE_CRONOLOGIA = Path(__file__).resolve().parent.parent / "jarvis-dati" / "cronologia-barra.json"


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


def _stile_win11(hwnd):
    """Angoli arrotondati reali, barra scura e bordo ciano via DWM su Windows 11 (senza errori su Windows 10)."""
    try:
        dwmapi = ctypes.windll.dwmapi
        c_int = ctypes.c_int
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(c_int(1)), ctypes.sizeof(c_int))   # DARK_MODE
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(c_int(2)), ctypes.sizeof(c_int))   # DWMWCP_ROUND
    except (AttributeError, OSError):
        pass


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    x, y, w, h = (int(v) for v in argv[:4])
    w = max(560, w)
    h = max(108, h)
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # pixel veri, come la sfera
    except (AttributeError, OSError):
        pass
    import tkinter as tk

    rad = tk.Tk()
    rad.overrideredirect(True)
    rad.attributes("-topmost", True)
    rad.configure(bg=BORDO)
    rad.geometry(f"{w}x{h}+{x}+{y}")

    esterno = tk.Frame(rad, bg=SFONDO)
    esterno.pack(fill="both", expand=True, padx=1, pady=1)

    # Intestazione sottile: stato + chiudi
    testa = tk.Frame(esterno, bg=SFONDO)
    testa.pack(fill="x", padx=12, pady=(7, 2))
    tk.Label(testa, text="●", bg=SFONDO, fg=BORDO, font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
    lbl_stato = tk.Label(testa, text="Maverick · Comando diretto (Ctrl+Shift+J)", bg=SFONDO, fg=TENUE,
                         font=("Segoe UI", 9, "bold"))
    lbl_stato.pack(side="left")
    btn_chiudi = tk.Label(testa, text="✕", bg=SFONDO, fg=TENUE, font=("Segoe UI", 10, "bold"), cursor="hand2")
    btn_chiudi.pack(side="right")
    btn_chiudi.bind("<Button-1>", lambda _e: rad.destroy())

    # Campo testo multi-riga dentro contenitore morbido
    riquadro = tk.Frame(esterno, bg=SUPERFICIE, highlightbackground="#1B354D", highlightthickness=1)
    riquadro.pack(fill="both", expand=True, padx=12, pady=4)
    voce = tk.Text(riquadro, bg=SUPERFICIE, fg=TENUE, insertbackground=BORDO, relief="flat",
                   font=("Segoe UI", 11), height=2, wrap="word", undo=True, highlightthickness=0, borderwidth=0)
    voce.pack(fill="both", expand=True, padx=10, pady=6)
    voce.insert("1.0", SEGNAPOSTO)

    cronologia = _leggi_cronologia()
    stato = {"vuoto": True, "dest": "esecutore", "idx": len(cronologia), "inviando": False}

    def _pulisci_segnaposto():
        if stato["vuoto"]:
            voce.delete("1.0", "end")
            voce.configure(fg=TESTO)
            stato["vuoto"] = False

    def _adatta_altezza(_ev=None):
        if stato["vuoto"]:
            return
        righe = max(2, min(4, int(voce.index("end-1c").split(".")[0])))
        voce.configure(height=righe)
        nuova_h = max(h, 80 + righe * 22)
        rad.geometry(f"{w}x{nuova_h}+{x}+{y}")

    # Barra inferiore: pillole destinazione + Invio
    piede = tk.Frame(esterno, bg=SFONDO)
    piede.pack(fill="x", padx=12, pady=(2, 8))
    pillole = {}

    def _seleziona(dest):
        stato["dest"] = dest
        for k, btn in pillole.items():
            if k == dest:
                col_bg = AMBRA if k == "maverick" else BORDO
                col_fg = AMBRA_TXT if k == "maverick" else "#02131A"
                btn.configure(bg=col_bg, fg=col_fg)
            else:
                btn.configure(bg="#0E1B2B", fg=TENUE)

    for k, etichetta in DESTINAZIONI:
        b = tk.Label(piede, text=etichetta, bg="#0E1B2B", fg=TENUE, font=("Segoe UI", 9, "bold"),
                     padx=10, pady=3, cursor="hand2")
        b.pack(side="left", padx=(0, 6))
        b.bind("<Button-1>", lambda _e, d=k: (_seleziona(d), voce.focus_set()))
        pillole[k] = b
    _seleziona("esecutore")

    btn_invia = tk.Label(piede, text="Invia ↵", bg=BORDO, fg="#02131A", font=("Segoe UI", 9, "bold"),
                         padx=14, pady=4, cursor="hand2")
    btn_invia.pack(side="right")

    def _invio(_ev=None):
        if stato["inviando"]:
            return "break"
        testo = "" if stato["vuoto"] else voce.get("1.0", "end-1c").strip()
        if not testo:
            return "break"
        stato["inviando"] = True
        voce.configure(state="disabled")
        _salva_cronologia(testo)
        lbl_stato.configure(text=f"Inviato a {stato['dest']}…", fg=BORDO)
        btn_invia.configure(text="Inviato ✓", bg="#3DDC97")
        rad.update_idletasks()
        try:
            manda(testo, destinazione=stato["dest"])
        except OSError:
            pass
        rad.after(220, rad.destroy)
        return "break"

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
        _adatta_altezza()
        return "break"

    def _tasto(ev):
        if stato["vuoto"] and ev.keysym not in ("Return", "Escape", "Tab", "Up", "Down", "Shift_L", "Shift_R",
                                                "Control_L", "Control_R", "Alt_L", "Alt_R"):
            _pulisci_segnaposto()
        rad.after(10, _adatta_altezza)

    voce.bind("<Button-1>", lambda _e: _pulisci_segnaposto(), add=True)
    voce.bind("<<Paste>>", lambda _e: _pulisci_segnaposto(), add=True)
    voce.bind("<KeyPress>", _tasto, add=True)
    voce.bind("<Return>", _tasto_invio)
    voce.bind("<Tab>", _su_tab)
    voce.bind("<Up>", lambda _e: _su_freccia(-1) if voce.index("insert").startswith("1.") else None)
    voce.bind("<Down>", lambda _e: _su_freccia(1) if int(voce.index("insert").split(".")[0]) >= int(voce.index("end-1c").split(".")[0]) else None)
    btn_invia.bind("<Button-1>", _invio)
    rad.bind("<Escape>", lambda _e: rad.destroy())
    rad.bind("<FocusOut>", lambda _e: rad.after(120, lambda: (None if rad.focus_get() or stato["inviando"] else rad.destroy())))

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
