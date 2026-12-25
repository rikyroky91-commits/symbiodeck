"""Menu rapido delle mani, come il menu del Meta Quest. Chiesto dall'utente il 2026-12-19: «quando voglio andare
sulla barra applicazioni non riesco e viene scomodo. vorrei si aprisse un menu contestuale come su meta quest [...]
mostra desktop, start, esplora risorse, browser, impostazioni. menu figo graficamente».

Gesto: la **V** (indice e medio alzati, palmo verso la camera, le altre dita chiuse) tenuta ferma 0,5 s. Il puntatore
resta fermo mentre si fa la V. Prima la V mossa su o giù scorreva la pagina: tolto, perché tenendola ferma la mano
oscilla e partiva lo scorrimento al posto del menu («lo riconosce come scorrere le finestre e basta»).

Strade provate e scartate dal vivo, il 2026-12-19:
- palmo girato verso di sé con pollice e indice vicini: il «dorso» (prodotto vettoriale delle nocche) usciva negativo
  anche puntando normalmente, così il menu si apriva da solo;
- scelta ruotando il polso, con conferma aprendo pollice e indice: imprecisa, e apriva voci mai chieste;
- indice e medio puntati verso la camera: le dita, viste di punta, sembrano un pizzico (45 pizzichi falsi su 109
  letture) e non c'è un valore che le separi dall'uso normale.

A menu aperto la mano torna a puntare normalmente: si porta il puntatore su una voce e si pizzica (scelta al
rilascio). Un pizzico fuori dalle voci chiude il menu senza aprire niente. Il menu si chiude da solo dopo 8 s o se la
mano esce dall'inquadratura.
"""
from __future__ import annotations

import math
import os
import subprocess
import sys

VOCI = [
    {"id": "desktop", "nome": "Desktop"},
    {"id": "start", "nome": "Start"},
    {"id": "finestre", "nome": "Finestre"},
    {"id": "esplora", "nome": "Esplora file"},
    {"id": "browser", "nome": "Browser"},
    {"id": "impostazioni", "nome": "Impostazioni"},
    {"id": "tastiera", "nome": "Tastiera"},         # senza, con le sole mani non si poteva scrivere (2026-12-25)
    {"id": "jarvis", "nome": "Jarvis"},             # comincia ad ascoltare, come «Hey Jarvis»
]
RAGGIO = 168            # pixel logici dal centro alle voci
RAGGIO_VOCE = 58        # pixel logici: dentro questo cerchio la voce è puntata
TENUTA_S = 0.5          # V ferma per aprire
DURATA_MAX_S = 8.0


def e_v(m: dict) -> bool:
    """La V: indice e medio alzati, le altre dita chiuse (come la riconosce classifica_gesto)."""
    return str(m.get("gesto") or "") == "vittoria" and not m.get("pizzico")


def posizioni(cx: float, cy: float, sw: float, sh: float, ox: float = 0.0,
              oy: float = 0.0) -> tuple[tuple[float, float], list[tuple[float, float]]]:
    """Centro (spostato perché il menu stia dentro lo schermo) e centri delle voci, in pixel logici. Prima voce in
    alto, poi in senso orario."""
    m = RAGGIO + RAGGIO_VOCE + 12
    cx = min(max(cx, ox + m), ox + sw - m) if sw > 2 * m else ox + sw / 2
    cy = min(max(cy, oy + m), oy + sh - m) if sh > 2 * m else oy + sh / 2
    pts = []
    for i in range(len(VOCI)):
        a = -math.pi / 2 + i * 2 * math.pi / len(VOCI)
        pts.append((cx + RAGGIO * math.cos(a), cy + RAGGIO * math.sin(a)))
    return (cx, cy), pts


def voce_puntata(x: float, y: float, pts) -> int | None:
    migliore, dist = None, RAGGIO_VOCE
    for i, (px, py) in enumerate(pts):
        d = math.hypot(x - px, y - py)
        if d <= dist:
            migliore, dist = i, d
    return migliore


# ── azioni ───────────────────────────────────────────────────────────────────
def _tasti(*vk) -> None:
    import ctypes
    u = ctypes.windll.user32
    for k in vk:
        u.keybd_event(k, 0, 0, 0)
    for k in reversed(vk):
        u.keybd_event(k, 0, 2, 0)


def _browser_predefinito() -> str | None:
    """L'eseguibile del browser predefinito (dalla scelta dell'utente per http), None se non si legge."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations"
                                                      r"\UrlAssociations\http\UserChoice") as k:
            progid = winreg.QueryValueEx(k, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid + r"\shell\open\command") as k:
            cmd = winreg.QueryValueEx(k, "")[0]
    except OSError:
        return None
    cmd = cmd.strip()
    if cmd.startswith('"'):
        return cmd[1:cmd.index('"', 1)]
    return cmd.split(" ")[0]


def esegui(voce: str) -> bool:
    if sys.platform != "win32":
        return False
    import avvio_normale                            # le app non ereditano i privilegi del pannello
    VK_LWIN, VK_D, VK_E = 0x5B, 0x44, 0x45
    if voce == "desktop":
        _tasti(VK_LWIN, VK_D)
    elif voce == "start":
        _tasti(VK_LWIN)
    elif voce == "esplora":
        _tasti(VK_LWIN, VK_E)
    elif voce == "finestre":
        _tasti(VK_LWIN, 0x09)                       # visione attività: tutte le finestre aperte
    elif voce == "browser":
        exe = _browser_predefinito()
        if exe and os.path.isfile(exe):
            avvio_normale.apri(exe)
        else:
            avvio_normale.apri("https://www.google.com")
    elif voce == "impostazioni":
        avvio_normale.apri("ms-settings:")
    elif voce == "tastiera":
        from jarvis.holodesk_sistema import tastiera_touch
        return tastiera_touch()
    else:
        return False
    return True


# ── disegno (overlay di Touch OS, processo DPI-aware: pixel veri) ───────────
COLORI = [(53, 200, 255), (120, 150, 255), (255, 120, 170), (255, 196, 84), (61, 220, 151), (178, 132, 255),
          (140, 220, 255), (255, 150, 90)]


def _font(nome: str, px: int):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", nome), px)
    except OSError:
        return ImageFont.load_default()


def _icona(d, voce: str, cx: float, cy: float, s: float, col) -> None:
    """Icone vettoriali disegnate a mano (le emoji a colori in Pillow non sono affidabili)."""
    w = max(2, int(s * 0.09))
    c = (*col, 255)
    _icona_nuove(d, voce, cx, cy, s, c, w)
    if voce == "desktop":                          # monitor
        d.rounded_rectangle([cx - s * .42, cy - s * .32, cx + s * .42, cy + s * .2], radius=s * .06, outline=c, width=w)
        d.line([cx, cy + s * .2, cx, cy + s * .34], fill=c, width=w)
        d.line([cx - s * .2, cy + s * .36, cx + s * .2, cy + s * .36], fill=c, width=w)
    elif voce == "start":                          # quattro riquadri
        g, q = s * .05, s * .3
        for dx in (-1, 1):
            for dy in (-1, 1):
                x0 = cx + (g if dx > 0 else -g - q)
                y0 = cy + (g if dy > 0 else -g - q)
                d.rounded_rectangle([x0, y0, x0 + q, y0 + q], radius=s * .04, fill=c)
    elif voce == "finestre":                       # due finestre sovrapposte
        d.rounded_rectangle([cx - s * .40, cy - s * .30, cx + s * .16, cy + s * .10], radius=s * .05, outline=c,
                            width=w)
        d.rounded_rectangle([cx - s * .16, cy - s * .10, cx + s * .40, cy + s * .30], radius=s * .05,
                            fill=(18, 22, 32, 255), outline=c, width=w)
    elif voce == "esplora":                        # cartella
        d.polygon([(cx - s * .42, cy - s * .26), (cx - s * .12, cy - s * .26), (cx - s * .04, cy - s * .16),
                   (cx + s * .42, cy - s * .16), (cx + s * .42, cy + s * .3), (cx - s * .42, cy + s * .3)],
                  outline=c, width=w)
        d.line([cx - s * .42, cy - s * .06, cx + s * .42, cy - s * .06], fill=c, width=w)
    elif voce == "browser":                        # globo
        r = s * .38
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=c, width=w)
        d.ellipse([cx - r * .45, cy - r, cx + r * .45, cy + r], outline=c, width=w)
        d.line([cx - r, cy, cx + r, cy], fill=c, width=w)
    elif voce == "impostazioni":                   # ingranaggio
        r = s * .26
        for k in range(8):
            a = k * math.pi / 4
            d.line([cx + r * math.cos(a), cy + r * math.sin(a), cx + r * 1.55 * math.cos(a),
                    cy + r * 1.55 * math.sin(a)], fill=c, width=int(w * 1.8))
        d.ellipse([cx - r * 1.2, cy - r * 1.2, cx + r * 1.2, cy + r * 1.2], fill=(18, 22, 32, 255), outline=c, width=w)
        d.ellipse([cx - r * .45, cy - r * .45, cx + r * .45, cy + r * .45], outline=c, width=w)


def _icona_nuove(d, voce: str, cx: float, cy: float, s: float, c, w: int) -> None:
    if voce == "tastiera":
        d.rounded_rectangle([cx - s * .44, cy - s * .28, cx + s * .44, cy + s * .28], radius=s * .07, outline=c, width=w)
        for dy in (-.12, .02):
            for dx in (-.28, -.14, 0, .14, .28):
                d.rectangle([cx + s * (dx - .035), cy + s * (dy - .03), cx + s * (dx + .035), cy + s * (dy + .03)], fill=c)
        d.line([cx - s * .18, cy + s * .16, cx + s * .18, cy + s * .16], fill=c, width=w)
    elif voce == "jarvis":                         # microfono
        d.rounded_rectangle([cx - s * .13, cy - s * .36, cx + s * .13, cy + s * .06], radius=s * .13, fill=c)
        d.arc([cx - s * .24, cy - s * .20, cx + s * .24, cy + s * .20], 0, 180, fill=c, width=w)
        d.line([cx, cy + s * .20, cx, cy + s * .34], fill=c, width=w)
        d.line([cx - s * .14, cy + s * .35, cx + s * .14, cy + s * .35], fill=c, width=w)


def disegna_menu(scala_px: float, sel: int | None, apertura: float = 1.0):
    """Immagine RGBA quadrata del menu (centro = centro dell'immagine). scala_px: pixel veri per pixel logico.
    apertura 0..1 per l'animazione d'apertura."""
    from PIL import Image, ImageDraw, ImageFilter
    k = scala_px
    lato = int(2 * (RAGGIO + RAGGIO_VOCE + 40) * k)
    img = Image.new("RGBA", (lato, lato), (0, 0, 0, 0))
    c = lato / 2
    e = 1 - (1 - max(0.0, min(1.0, apertura))) ** 3           # ease-out
    rr = RAGGIO * k * (0.6 + 0.4 * e)
    # alone sfumato dietro l'anello
    alone = Image.new("RGBA", (lato, lato), (0, 0, 0, 0))
    da = ImageDraw.Draw(alone)
    R = rr + RAGGIO_VOCE * k * 0.9
    da.ellipse([c - R, c - R, c + R, c + R], fill=(8, 10, 18, int(170 * e)))
    da.ellipse([c - rr, c - rr, c + rr, c + rr], outline=(53, 200, 255, int(120 * e)), width=int(10 * k))
    alone = alone.filter(ImageFilter.GaussianBlur(10 * k))
    img.alpha_composite(alone)
    d = ImageDraw.Draw(img)
    # anello sottile a due colori
    d.arc([c - rr, c - rr, c + rr, c + rr], 200, 340, fill=(53, 200, 255, int(200 * e)), width=max(2, int(2 * k)))
    d.arc([c - rr, c - rr, c + rr, c + rr], 20, 160, fill=(178, 132, 255, int(200 * e)), width=max(2, int(2 * k)))
    # centro
    rc = 30 * k * e
    d.ellipse([c - rc, c - rc, c + rc, c + rc], fill=(18, 22, 32, 235), outline=(255, 255, 255, 90), width=max(1, int(k)))
    f_c = _font("seguisb.ttf", int(11 * k))
    if e > 0.6:
        d.text((c, c), "MENU", fill=(228, 228, 231, 220), font=f_c, anchor="mm")
    f_v = _font("seguisb.ttf", int(13 * k))
    for i, voce in enumerate(VOCI):
        a = -math.pi / 2 + i * 2 * math.pi / len(VOCI)
        px, py = c + rr * math.cos(a), c + rr * math.sin(a)
        col = COLORI[i % len(COLORI)]
        scelto = i == sel
        rv = RAGGIO_VOCE * k * (0.78 if not scelto else 0.92) * e
        if scelto:
            bagliore = Image.new("RGBA", (lato, lato), (0, 0, 0, 0))
            ImageDraw.Draw(bagliore).ellipse([px - rv * 1.25, py - rv * 1.25, px + rv * 1.25, py + rv * 1.25],
                                             fill=(*col, 150))
            img.alpha_composite(bagliore.filter(ImageFilter.GaussianBlur(9 * k)))
            d = ImageDraw.Draw(img)
        d.ellipse([px - rv, py - rv, px + rv, py + rv], fill=(*(int(v * 0.22) for v in col), 235) if scelto
                  else (16, 19, 28, 225), outline=(*col, 255 if scelto else 170), width=max(2, int((3 if scelto else 2) * k)))
        if e > 0.5:
            _icona(d, voce["id"], px, py - rv * 0.14, rv * 0.9, col if scelto else tuple(int(v * .85 + 38) for v in col))
            f = f_v
            for dim in (13, 12, 11, 10):
                f = _font("seguisb.ttf", int(dim * k))
                if d.textlength(voce["nome"], font=f) <= rv * 1.6:
                    break
            d.text((px, py + rv * 0.52), voce["nome"], fill=(244, 244, 245, 255 if scelto else 205), font=f,
                   anchor="mm")
    return img
