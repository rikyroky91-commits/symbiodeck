#!/usr/bin/env python3
"""I modelli 3D della "magia" di Jarvis XR: bacchetta, mouse virtuale e freccia del puntatore, in .glb, generati da
qui (niente file presi in giro). La luce è dipinta nella texture (materiale "unlit"): si vedono uguali in qualsiasi
stanza, senza luci della scena.

Assi scelti per non dipendere da come il visore converte il glTF (destro) nel suo mondo (sinistro): la lunghezza è
sempre +Y, e i modelli sono simmetrici rispetto agli altri due assi.

    python strumenti/modelli.py                       scrive in app/src/main/assets/modelli/
    python strumenti/modelli.py --anteprima out.png   disegna anche un'anteprima sul PC (senza visore)
"""
import argparse
import io
import json
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

QUI = Path(__file__).resolve().parent.parent
USCITA = QUI / "app" / "src" / "main" / "assets" / "modelli"

# la bacchetta: l'impugnatura (dove sta la mano) è l'origine, la punta è a +Y
CODA, PUNTA = -0.085, 0.275
MANICO = 0.062          # dove finisce il manico intagliato
LUCE = np.array([0.45, 0.35, 0.82])
LUCE = LUCE / np.linalg.norm(LUCE)


# ------------------------------------------------------------------ geometria
def superficie(nu, nv, funzione):
    """Griglia (nv+1) x (nu+1) di punti funzione(u, v) con u, v in 0..1; u è il giro (si chiude su sé stesso)."""
    p = np.array([[funzione(i / nu, j / nv) for i in range(nu + 1)] for j in range(nv + 1)], dtype=np.float64)
    uv = np.array([[(i / nu, j / nv) for i in range(nu + 1)] for j in range(nv + 1)], dtype=np.float32)
    tri = []
    for j in range(nv):
        for i in range(nu):
            a = j * (nu + 1) + i
            b, c, d = a + 1, a + nu + 1, a + nu + 2
            tri += [(a, c, b), (b, c, d)]
    return p.reshape(-1, 3), uv.reshape(-1, 2), np.array(tri, dtype=np.uint32)


def normali(p, tri):
    n = np.zeros_like(p)
    f = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
    for k in range(3):
        np.add.at(n, tri[:, k], f)
    # i punti doppi della cucitura hanno la stessa normale
    chiavi = {}
    for i, v in enumerate(np.round(p, 6)):
        chiavi.setdefault(tuple(v), []).append(i)
    for stessi in chiavi.values():
        n[stessi] = n[stessi].sum(axis=0)
    lung = np.linalg.norm(n, axis=1, keepdims=True)
    return n / np.where(lung < 1e-12, 1, lung)


def campana(x, centro, largo):
    return math.exp(-((x - centro) / largo) ** 2)


def raggio_bacchetta(y, ang):
    """Il profilo: pomolo, manico intagliato a spirale, anelli, asta che si assottiglia con tre nodi, punta."""
    if y <= MANICO:
        r = 0.0112
        r += 0.0042 * campana(y, CODA + 0.012, 0.009)          # pomolo
        r += 0.0030 * campana(y, CODA + 0.034, 0.0045)         # anello sopra il pomolo
        r += 0.0034 * campana(y, MANICO - 0.004, 0.0050)       # ghiera in cima al manico
        if CODA + 0.042 < y < MANICO - 0.012:                  # intaglio: tre solchi che salgono a spirale
            bordo = min(1.0, (y - CODA - 0.042) / 0.012, (MANICO - 0.012 - y) / 0.012)
            r += bordo * 0.0019 * math.copysign(abs(math.sin(1.5 * ang + (y - CODA) * 130)) ** 0.5,
                                                math.sin(3 * ang + (y - CODA) * 260))
        if y < CODA + 0.008:                                   # fondo arrotondato
            r *= math.sqrt(max(0.0, 1 - ((CODA + 0.008 - y) / 0.008) ** 2))
        return r
    t = (y - MANICO) / (PUNTA - MANICO)
    r = 0.0092 * (1 - t) ** 0.85 + 0.0021
    for centro, alto in ((MANICO + 0.030, 0.0032), (MANICO + 0.092, 0.0024), (MANICO + 0.150, 0.0016)):
        r += alto * campana(y, centro, 0.0058) * (1 + 0.35 * math.sin(2 * ang + centro * 90))
    r *= 1 + 0.07 * math.sin(3 * ang + y * 55) * math.sin(y * 140)      # legno non tornito a macchina
    if y > PUNTA - 0.006:
        r *= math.sqrt(max(0.0, 1 - ((y - (PUNTA - 0.006)) / 0.006) ** 2))
    return r


def bacchetta():
    def f(u, v):
        ang, y = u * 2 * math.pi, CODA + v * (PUNTA - CODA)
        r = raggio_bacchetta(y, ang)
        return (r * math.cos(ang), y, r * math.sin(ang))
    return superficie(72, 460, f)


def rumore(w, h, passo_x, passo_y, seme):
    """Rumore morbido che si richiude in orizzontale (la texture gira attorno al legno)."""
    r = np.random.default_rng(seme).random((h // passo_y + 3, w // passo_x))
    x = np.arange(w) / passo_x
    y = np.arange(h) / passo_y
    x0, y0 = x.astype(int) % r.shape[1], y.astype(int)
    x1 = (x0 + 1) % r.shape[1]
    fx, fy = (x % 1)[None, :], (y % 1)[:, None]
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a = r[y0][:, x0] * (1 - fx) + r[y0][:, x1] * fx
    b = r[y0 + 1][:, x0] * (1 - fx) + r[y0 + 1][:, x1] * fx
    return a * (1 - fy) + b * fy


def luce_dipinta(p, nor, tri, uv, w, h):
    """Per ogni pixel della texture: chiaroscuro e riflesso calcolati dalle normali (griglia regolare)."""
    nu = int(round(len(np.unique(uv[:, 0])))) - 1
    nv = len(p) // (nu + 1) - 1
    n = nor.reshape(nv + 1, nu + 1, 3)
    if np.sum(n[..., [0, 2]] * p.reshape(nv + 1, nu + 1, 3)[..., [0, 2]]) < 0:
        n = -n          # le normali devono uscire dal modello
    xs = np.linspace(0, nu, w)
    ys = np.linspace(0, nv, h)
    x0, y0 = np.minimum(xs.astype(int), nu - 1), np.minimum(ys.astype(int), nv - 1)
    fx, fy = (xs - x0)[None, :, None], (ys - y0)[:, None, None]
    a = n[y0][:, x0] * (1 - fx) + n[y0][:, x0 + 1] * fx
    b = n[y0 + 1][:, x0] * (1 - fx) + n[y0 + 1][:, x0 + 1] * fx
    m = a * (1 - fy) + b * fy
    m /= np.linalg.norm(m, axis=2, keepdims=True) + 1e-9
    diffusa = np.clip(m @ LUCE, 0, 1)
    contro = np.clip(m @ np.array([-0.8, 0.2, -0.56]), 0, 1)
    riflesso = diffusa ** 22
    return diffusa, contro, riflesso


def texture_bacchetta(p, uv, tri, w=512, h=2048):
    nor = normali(p, tri)
    diffusa, contro, riflesso = luce_dipinta(p, nor, tri, uv, w, h)
    y = CODA + (np.arange(h) / (h - 1)) * (PUNTA - CODA)
    ang = np.arange(w) / w * 2 * math.pi
    Y, A = np.meshgrid(y, ang, indexing="ij")

    venature = rumore(w, h, 8, 128, 1) * 0.6 + rumore(w, h, 4, 48, 2) * 0.4
    fibre = np.sin(venature * 34 + A * 2 + Y * 40)
    grana = rumore(w, h, 2, 6, 3)
    scuro = np.array([38, 20, 11.0])
    chiaro = np.array([128, 79, 42.0])
    k = np.clip(0.45 + 0.34 * fibre + 0.5 * (grana - 0.5), 0, 1)[..., None]
    colore = scuro * (1 - k) + chiaro * k

    manico = (Y <= MANICO)[..., None]
    colore = np.where(manico, colore * np.array([0.72, 0.62, 0.58]), colore)
    # il fondo dei solchi è più scuro, le creste consumate dalla mano più chiare
    solco = np.sin(3 * A + (Y - CODA) * 260)
    intaglio = ((Y > CODA + 0.046) & (Y < MANICO - 0.016))
    colore = np.where(intaglio[..., None], colore * (1 + 0.42 * np.clip(solco, -1, 1))[..., None], colore)
    # ghiere d'ottone
    for centro, mezzo in ((CODA + 0.034, 0.0032), (MANICO - 0.004, 0.0038)):
        d = np.abs(Y - centro)
        oro = np.array([196, 152, 72.0]) * (0.82 + 0.3 * rumore(w, h, 3, 3, 7))[..., None]
        rigo = (np.abs(d - mezzo * 0.55) < 0.00045)[..., None]
        oro = np.where(rigo, oro * 0.45, oro)
        colore = np.where((d < mezzo)[..., None], oro, colore)
    metallo = ((np.abs(Y - CODA - 0.034) < 0.0032) | (np.abs(Y - MANICO + 0.004) < 0.0038))

    luce = 0.62 + 0.62 * diffusa + 0.55 * contro
    img = colore * luce[..., None]
    img += (riflesso * np.where(metallo, 170, 62))[..., None] * np.array([1.0, 0.92, 0.78])
    img += (contro ** 3 * 26)[..., None] * np.array([0.35, 0.6, 1.0])      # un filo di luce fredda sul bordo
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


# ------------------------------------------------------------------ mouse e freccia
def mouse():
    """Un ciottolo allungato: +Y è il davanti. Uguale sopra e sotto (vedi la nota sugli assi in testa)."""
    def f(u, v):
        ang = u * 2 * math.pi
        lat = (v - 0.5) * math.pi
        s = math.sin(lat)
        c = max(0.0, math.cos(lat)) ** 0.8
        y = 0.056 * math.copysign(abs(s) ** 0.85, s)
        larghezza = 0.031 * (1 - 0.10 * campana(y, 0.012, 0.022)) * (1.0 if y < 0 else 0.94)
        z = math.sin(ang)
        return (larghezza * c * math.cos(ang), y, 0.0175 * c * math.copysign(abs(z) ** 0.75, z))
    return superficie(96, 96, f)


# i colori di Apple Intelligence, come nell'app (magia/Arcobaleno.kt)
ARCOBALENO = np.array([[69, 211, 255], [8, 148, 255], [201, 89, 221], [255, 46, 84], [255, 144, 4]], dtype=np.float64)


def arcobaleno(x):
    """x (array) 0..1 = un giro: i cinque colori sfumati e richiusi."""
    n = len(ARCOBALENO)
    p = (np.asarray(x) % 1.0) * n
    i = p.astype(int) % n
    f = p - np.floor(p)
    k = (f * f * (3 - 2 * f))[..., None]
    return ARCOBALENO[i] * (1 - k) + ARCOBALENO[(i + 1) % n] * k


def texture_mouse(p, uv, tri, w=1024, h=512):
    """Bianco perla lucido, i due tasti divisi da un filo, la rotella scura che brilla e, tutto attorno al bordo, una
    striscia di luce coi colori della bacchetta (il modello è uguale sopra e sotto: si vede sempre la parte giusta)."""
    nor = normali(p, tri)
    diffusa, contro, riflesso = luce_dipinta(p, nor, tri, uv, w, h)
    nu = 96
    griglia = p.reshape(-1, nu + 1, 3)
    xs = np.minimum((np.arange(w) / (w - 1) * nu).round().astype(int), nu)
    ys = np.minimum((np.arange(h) / (h - 1) * (len(griglia) - 1)).round().astype(int), len(griglia) - 1)
    P = griglia[ys][:, xs]
    X, Y, Z = P[..., 0], P[..., 1], P[..., 2]
    perla = np.array([236, 239, 245.0]) * (1 - 0.06 * np.clip(-Y / 0.056, 0, 1))[..., None]   # un filo più scuro dietro
    img = perla * (0.50 + 0.42 * diffusa + 0.18 * contro)[..., None]
    img += (riflesso ** 0.6 * 70)[..., None]
    # i due tasti: un solco sottile al centro e uno di traverso
    solco = ((np.abs(X) < 0.0006) & (Y > 0.010)) | ((np.abs(Y - 0.010) < 0.0005) & (np.abs(X) < 0.024))
    img = np.where(solco[..., None], img * 0.62, img)
    # la rotella: scura col bordo che brilla
    e = (X / 0.0042) ** 2 + ((Y - 0.028) / 0.0105) ** 2
    img = np.where((e < 1)[..., None], np.array([28, 32, 42.0]) + (riflesso * 60)[..., None], img)
    bordo_rotella = (e > 0.62) & (e < 1)
    img = np.where(bordo_rotella[..., None], arcobaleno(0.15 + Y * 4) * 0.9 + 25, img)
    # la striscia di luce attorno al bordo (dove Z ≈ 0), con un alone che sfuma sul guscio
    giro = (np.arctan2(Y, X) / (2 * np.pi)) % 1.0
    luce = arcobaleno(giro)
    vicino = np.abs(Z) / 0.0175
    pieno = np.clip(1 - (vicino - 0.16) / 0.07, 0, 1)[..., None]
    alone = np.clip(1 - (vicino - 0.16) / 0.55, 0, 1)[..., None] ** 1.6
    img = img * (1 - 0.55 * alone) + luce * 0.55 * alone
    img = img * (1 - pieno) + (luce * 0.85 + 45) * pieno
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


def _area(poligono):
    return 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poligono, poligono[1:] + poligono[:1]))


def _allarga(poligono, d):
    """Il poligono spostato in fuori di d (spigoli a mitra, la punta non oltre 3 d)."""
    s = 1 if _area(poligono) > 0 else -1          # antiorario: il fuori è a destra dei lati
    n = len(poligono)
    fuori = []
    for i in range(n):
        a, b, c = np.array(poligono[i - 1]), np.array(poligono[i]), np.array(poligono[(i + 1) % n])
        def normale(p, q):
            t = (q - p) / np.linalg.norm(q - p)
            return np.array([t[1], -t[0]]) * s
        m = normale(a, b) + normale(b, c)
        m = m / max(np.linalg.norm(m), 1e-9)
        lungo = d / max(np.dot(m, normale(a, b)), 1 / 3)
        fuori.append(tuple(b + m * lungo))
    return fuori


def _triangoli(poligono):
    """Taglio delle orecchie: va bene anche per la freccia, che non è convessa."""
    resto = list(range(len(poligono)))
    s = 1 if _area(poligono) > 0 else -1
    tri = []
    def dentro(p, a, b, c):
        def lato(p1, p2, p3):
            return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
        d1, d2, d3 = lato(p, a, b), lato(p, b, c), lato(p, c, a)
        return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))
    while len(resto) > 3:
        for k in range(len(resto)):
            i, j, l = resto[k - 1], resto[k], resto[(k + 1) % len(resto)]
            a, b, c = poligono[i], poligono[j], poligono[l]
            croce = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if croce * s <= 0:
                continue
            if any(dentro(poligono[m], a, b, c) for m in resto if m not in (i, j, l)):
                continue
            tri.append((i, j, l))
            resto.pop(k)
            break
        else:
            break
    tri.append(tuple(resto))
    return tri


def freccia():
    """Il puntatore classico (come su Mac): corpo bianco con una sfumatura, bordo nero, la punta nell'origine e il corpo
    verso +X e -Y (in basso a destra della punta). Piatta nel piano XY, uguale davanti e dietro."""
    u = 0.00125
    corpo = [(0, 0), (0, -21), (5, -16.2), (8.6, -24.2), (12, -22.8), (8.5, -15), (15, -15)]
    corpo = [(x * u, y * u) for x, y in corpo]
    bordo = _allarga(corpo, 1.5 * u)

    def prisma(pts, z, colore):
        """colore(x, y) → (u, v) nella texture."""
        tri2 = _triangoli(pts)
        n = len(pts)
        p = [(x, y, z) for x, y in pts] + [(x, y, -z) for x, y in pts]
        uvp = [colore(x, y) for x, y in pts] * 2
        tri = []
        for a, b, c in tri2:
            tri += [(a, b, c), (n + a, n + c, n + b)]
        for i in range(n):
            j = (i + 1) % n
            tri += [(i, n + i, j), (j, n + i, n + j)]
        return np.array(p), np.array(uvp, dtype=np.float32), np.array(tri, dtype=np.uint32)

    a = prisma(bordo, 0.0011, lambda x, y: (0.8, 0.5))
    b = prisma(corpo, 0.0017, lambda x, y: (0.25, min(0.98, max(0.02, -y / (24.2 * u)))))
    p = np.vstack([a[0], b[0]])
    uv = np.vstack([a[1], b[1]])
    tri = np.vstack([a[2], b[2] + len(a[0])])
    tex = Image.new("RGB", (64, 64), (255, 255, 255))
    d = ImageDraw.Draw(tex)
    for y in range(64):                          # dall'alto bianco pieno a un grigio perla in fondo
        g = int(255 - 26 * (y / 63) ** 1.4)
        d.line((0, y, 31, y), fill=(g, g, min(255, g + 4)))
    d.rectangle((32, 0, 64, 64), fill=(10, 13, 18))
    return p, uv, tri, tex


# ------------------------------------------------------------------ scrittura del .glb
def glb(percorso, p, uv, tri, tex, doppia=True):
    nor = normali(p, tri)
    png = io.BytesIO()
    tex.save(png, "PNG", optimize=True)
    pezzi = [p.astype("<f4").tobytes(), nor.astype("<f4").tobytes(), uv.astype("<f4").tobytes(),
             tri.astype("<u4").reshape(-1).tobytes(), png.getvalue()]
    binario, viste = b"", []
    for i, b in enumerate(pezzi):
        viste.append({"buffer": 0, "byteOffset": len(binario), "byteLength": len(b),
                      **({"target": 34962} if i < 3 else {"target": 34963} if i == 3 else {})})
        binario += b + b"\0" * (-len(b) % 4)
    d = {
        "asset": {"version": "2.0", "generator": "jarvis-xr strumenti/modelli.py"},
        "extensionsUsed": ["KHR_materials_unlit"],
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2}, "indices": 3,
                                    "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.0,
                                                "roughnessFactor": 0.6},
                       "extensions": {"KHR_materials_unlit": {}}, "doubleSided": doppia}],
        "textures": [{"source": 0, "sampler": 0}],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 33071}],
        "images": [{"bufferView": 4, "mimeType": "image/png"}],
        "buffers": [{"byteLength": len(binario)}], "bufferViews": viste,
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(p), "type": "VEC3",
             "min": [float(v) for v in p.min(axis=0)], "max": [float(v) for v in p.max(axis=0)]},
            {"bufferView": 1, "componentType": 5126, "count": len(p), "type": "VEC3"},
            {"bufferView": 2, "componentType": 5126, "count": len(p), "type": "VEC2"},
            {"bufferView": 3, "componentType": 5125, "count": int(tri.size), "type": "SCALAR"},
        ],
    }
    testo = json.dumps(d, separators=(",", ":")).encode()
    testo += b" " * (-len(testo) % 4)
    totale = 12 + 8 + len(testo) + 8 + len(binario)
    percorso.parent.mkdir(parents=True, exist_ok=True)
    with open(percorso, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, totale))
        f.write(struct.pack("<II", len(testo), 0x4E4F534A) + testo)
        f.write(struct.pack("<II", len(binario), 0x004E4942) + binario)
    return totale


# ------------------------------------------------------------------ anteprima sul PC
def disegna(tela, zbuf, p, uv, tri, tex, giro, scala, centro):
    """Rasterizzatore minimo (proiezione parallela) per guardare un modello senza visore."""
    c, s = math.cos(giro), math.sin(giro)
    # il modello sdraiato (Y verso destra), ruotato attorno al suo asse per vederne un lato
    x, y, z = p[:, 0] * c + p[:, 2] * s, p[:, 1], -p[:, 0] * s + p[:, 2] * c
    sx, sy, sz = centro[0] + y * scala, centro[1] + x * scala, z
    t = np.asarray(tex.convert("RGB"))
    th, tw = t.shape[:2]
    h, w = zbuf.shape
    for tr in tri:
        ax, ay, bx, by, cx, cy = sx[tr[0]], sy[tr[0]], sx[tr[1]], sy[tr[1]], sx[tr[2]], sy[tr[2]]
        area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(area) < 1e-9:
            continue
        x0, x1 = max(0, int(min(ax, bx, cx))), min(w - 1, int(max(ax, bx, cx)) + 1)
        y0, y1 = max(0, int(min(ay, by, cy))), min(h - 1, int(max(ay, by, cy)) + 1)
        if x0 > x1 or y0 > y1:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        l1 = ((gx - ax) * (cy - ay) - (gy - ay) * (cx - ax)) / area
        l2 = ((bx - ax) * (gy - ay) - (by - ay) * (gx - ax)) / area
        l0 = 1 - l1 - l2
        dentro = (l0 >= -1e-4) & (l1 >= -1e-4) & (l2 >= -1e-4)
        zz = l0 * sz[tr[0]] + l1 * sz[tr[1]] + l2 * sz[tr[2]]
        zona = zbuf[y0:y1 + 1, x0:x1 + 1]
        vedi = dentro & (zz > zona)
        if not vedi.any():
            continue
        u = l0 * uv[tr[0], 0] + l1 * uv[tr[1], 0] + l2 * uv[tr[2], 0]
        v = l0 * uv[tr[0], 1] + l1 * uv[tr[1], 1] + l2 * uv[tr[2], 1]
        col = t[np.clip((v * (th - 1)).astype(int), 0, th - 1), np.clip((u * (tw - 1)).astype(int), 0, tw - 1)]
        zona[vedi] = zz[vedi]
        tela[y0:y1 + 1, x0:x1 + 1][vedi] = col[vedi]


def main():
    arg = argparse.ArgumentParser()
    arg.add_argument("--anteprima")
    a = arg.parse_args()

    bp, buv, btri = bacchetta()
    btex = texture_bacchetta(bp, buv, btri)
    mp, muv, mtri = mouse()
    mtex = texture_mouse(mp, muv, mtri)
    fp, fuv, ftri, ftex = freccia()
    for nome, dati in (("bacchetta", (bp, buv, btri, btex)), ("mouse", (mp, muv, mtri, mtex)),
                       ("freccia", (fp, fuv, ftri, ftex))):
        n = glb(USCITA / f"{nome}.glb", *dati)
        print(f"{nome}.glb: {len(dati[0])} punti, {len(dati[2])} triangoli, {n // 1024} KB")

    if a.anteprima:
        tela = np.zeros((900, 1600, 3), dtype=np.uint8) + np.array([22, 30, 42], dtype=np.uint8)
        z = np.full((900, 1600), -1e9)
        disegna(tela, z, bp, buv, btri, btex, 0.0, 4100, (440, 120))
        disegna(tela, z, bp, buv, btri, btex, 2.2, 4100, (440, 260))
        disegna(tela, z, mp, muv, mtri, mtex, 0.0, 4200, (450, 560))
        disegna(tela, z, mp, muv, mtri, mtex, 1.0, 4200, (450, 800))
        disegna(tela, z, fp, fuv, ftri, ftex, 0.0, 5200, (1200, 620))
        Image.fromarray(tela).save(a.anteprima)
        print("anteprima:", a.anteprima)


if __name__ == "__main__":
    main()
