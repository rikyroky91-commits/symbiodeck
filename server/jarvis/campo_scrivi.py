"""Campo per scrivere a Jarvis: si apre cliccando la sfera, nel primo posto del menu (vedi sovrimpressione.py).

`python -m jarvis.campo_scrivi X Y LARGHEZZA ALTEZZA` (pixel veri dello schermo). Invio manda il testo dritto
all'esecutore (`/jarvis/interno/menu`, azione «scrivi», chiave interna dall'ambiente della sovrimpressione) ed
esce; Esc esce senza mandare. Una finestra vera (tkinter) perché la sovrimpressione è trasparente ai clic e non
può ricevere la tastiera. Esclusa dagli screenshot come la sfera: il pilota non la vede.
"""
import ctypes
import json
import os
import sys
import urllib.request

SEGNAPOSTO = "Scrivi all'esecutore…  (Invio per mandare, Esc per chiudere)"
SFONDO, BORDO, TESTO, SPENTO = "#061019", "#39D5FF", "#E6F7FF", "#6B8794"


def manda(testo, porta=None, chiave=None):
    porta = porta or int(os.environ.get("JARVIS_PORTA", "47802") or 47802)
    chiave = chiave or os.environ.get("JARVIS_INTERNO", "")
    req = urllib.request.Request(
        f"http://127.0.0.1:{porta}/jarvis/interno/menu",
        data=json.dumps({"azione": "scrivi", "testo": testo}).encode("utf-8"),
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


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    x, y, w, h = (int(v) for v in argv[:4])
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
    fondo = tk.Frame(rad, bg=SFONDO)
    fondo.pack(fill="both", expand=True, padx=2, pady=2)
    voce = tk.Entry(fondo, bg=SFONDO, fg=SPENTO, insertbackground=BORDO, relief="flat", font=("Segoe UI", 12),
                    highlightthickness=0, borderwidth=0)
    voce.pack(fill="both", expand=True, padx=14, pady=6)
    voce.insert(0, SEGNAPOSTO)
    stato = {"vuoto": True}

    def _tasto(ev):
        if stato["vuoto"] and ev.keysym not in ("Return", "Escape") and (ev.char or ev.keysym == "BackSpace"):
            voce.delete(0, "end")
            voce.configure(fg=TESTO)
            stato["vuoto"] = False

    def _invio(_ev=None):
        testo = "" if stato["vuoto"] else voce.get().strip()
        if not testo:
            return "break"
        voce.configure(state="disabled")
        try:
            manda(testo)
        except OSError:
            pass
        rad.destroy()
        return "break"

    voce.bind("<Key>", _tasto, add=True)
    voce.bind("<Return>", _invio)
    rad.bind("<Escape>", lambda _e: rad.destroy())
    rad.update_idletasks()
    hwnd = ctypes.windll.user32.GetParent(rad.winfo_id()) or rad.winfo_id()
    try:
        ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11)                  # WDA_EXCLUDEFROMCAPTURE
    except (AttributeError, OSError):
        pass
    _davanti(hwnd)
    rad.after(50, lambda: (rad.focus_force(), voce.focus_set(), voce.icursor(0)))
    rad.mainloop()


if __name__ == "__main__":
    main()
