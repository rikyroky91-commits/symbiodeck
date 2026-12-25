"""La mano di vetro di Touch OS, disegnata sopra Windows (dal 2026-12-25): la stessa di web/mano-vetro.js.

Semitrasparente, col bordo di luce che sfuma verso il polso e i polpastrelli che si accendono mentre il pizzico si chiude.
Le idee vengono da Meta Quest e Apple Vision Pro, il disegno è rifatto da zero con OpenCV. Si usa solo nel processo
dell'overlay: il riconoscimento non aspetta mai il disegno. Senza OpenCV resta l'anellino di sempre.

    bgra, (ax, ay) = disegna(punti, lato, chiusura, contatto)     # bgra premoltiplicato; (ax, ay) = dove sta la presa
"""
from __future__ import annotations

import math

DITA = ((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15, 16), (17, 18, 19, 20))
RAGGI = ((.112, .122, .104, .080), (.118, .102, .088, .068), (.120, .104, .090, .070), (.114, .098, .085, .066),
         (.100, .084, .073, .057))       # mezza larghezza a ogni nodo, in frazioni del palmo
LATO_MAX = 112                           # oltre si disegna più piccolo e si ingrandisce: il bordo è morbido comunque


def palmo(p) -> float:
    d = lambda a, b: math.hypot(p[a][0] - p[b][0], p[a][1] - p[b][1])       # noqa: E731
    return max(d(0, 9), d(0, 5), d(0, 17), 1.35 * d(5, 17), 1e-6)


def _curva(np, p, d, s):
    """Il dito come una curva morbida: righe (x, y, mezza larghezza)."""
    n, r, out = DITA[d], RAGGI[d], []
    for i in range(3):
        a, b, c, e = (np.array(p[n[j]]) for j in (max(0, i - 1), i, i + 1, min(3, i + 2)))
        for k in range(4):
            t = k / 4
            q = .5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - e) * t * t + (3 * b - a - 3 * c + e) * t ** 3)
            out.append((q[0], q[1], (r[i] + (r[i + 1] - r[i]) * t) * s))
    out.append((p[n[3]][0], p[n[3]][1], r[3] * s))
    return np.array(out)


def disegna(punti, lato: float, chiusura: float = 0.0, contatto: bool = False, medio: bool = False):
    import cv2
    import numpy as np
    s0 = palmo(punti)
    s = min(float(lato), LATO_MAX)
    p = np.array([(q[0], q[1]) for q in punti], np.float32) * (s / s0)
    u = (p[9] - p[0]) / max(1e-6, float(np.hypot(*(p[9] - p[0]))))
    fuori = np.vstack([p, p[:1] - u * s * .5])              # il riquadro giusto per la mano e l'inizio del polso
    margine = s * .24 + 9
    origine = fuori.min(0) - margine
    p -= origine
    w, h = (int(v) for v in np.ceil(fuori.max(0) - origine + margine))
    fianco = np.array((-u[1], u[0]))
    m = .185 * s * (1 if float(np.dot(p[1] - p[0], fianco)) > 0 else -1)
    pa, pb = p[0] + fianco * m, p[0] - fianco * m
    Q = 16                                                  # coordinate a sedicesimi di pixel

    def poligono(img, v, spesso=0.0):
        v = np.round(np.array(v) * Q).astype(np.int32)
        cv2.fillPoly(img, [v], 255, cv2.LINE_AA, 4)
        if spesso > 1:
            cv2.polylines(img, [v], True, 255, max(1, int(round(2 * spesso))), cv2.LINE_AA, 4)

    def arco(a, c, b, n=6):
        t = np.linspace(0, 1, n)[:, None]
        return (1 - t) ** 2 * a + 2 * t * (1 - t) * c + t ** 2 * b

    pieno = np.zeros((h, w), np.uint8)
    pelle = (p[1] + (p[2] - p[1]) * .75) * .58 + p[5] * .42             # tra pollice e indice
    q = (p[17] + pb) / 2
    centro = (p[5] + p[1]) / 2
    z = q + (pb - q) * .55
    giu = u * s * .75
    poligono(pieno, np.concatenate([
        [pa - giu], arco(pa - giu * .35, pa, p[1]), arco(p[1], pelle, p[5]), [p[9], p[13]],
        arco(p[17], centro + (q - centro) * 1.07, z), arco(z, pb, pb - giu * .35), [pb - giu]]), .105 * s)
    for i in range(1, 4):
        a, b = DITA[i], DITA[i + 1]
        poligono(pieno, [p[a[0]], p[a[0]] + (p[a[1]] - p[a[0]]) * .34, p[b[0]] + (p[b[1]] - p[b[0]]) * .34, p[b[0]]])
    segni = np.zeros((h, w), np.uint8)                                  # i contorni delle dita dentro la mano
    for d in range(5):
        c = _curva(np, p, d, s)
        dir_ = np.gradient(c[:, :2], axis=0)
        dir_ /= np.maximum(1e-6, np.hypot(dir_[:, 0], dir_[:, 1]))[:, None]
        nor = np.stack([-dir_[:, 1], dir_[:, 0]], 1) * c[:, 2:3]
        sx, dx = c[:, :2] + nor, c[:, :2] - nor
        for i in range(len(c) - 1):
            poligono(pieno, [sx[i], sx[i + 1], dx[i + 1], dx[i]])
            luce = int(30 + 170 * i / (len(c) - 1))
            for lati in (sx, dx):
                if i > 1:
                    cv2.line(segni, *(tuple(int(v) for v in np.round(lati[j] * Q)) for j in (i, i + 1)), luce, 1, cv2.LINE_AA, 4)
        for x, y, r in c:
            cv2.circle(pieno, (int(x * Q), int(y * Q)), int(r * Q), 255, -1, cv2.LINE_AA, 4)
        # la punta: solo la metà davanti, un cerchio intero sembrava una radiografia
        gradi = math.degrees(math.atan2(dir_[-1, 1], dir_[-1, 0]))
        cv2.ellipse(segni, (int(c[-1, 0] * Q), int(c[-1, 1] * Q)), (int(c[-1, 2] * Q),) * 2, gradi, -90, 90, 200, 1, cv2.LINE_AA, 4)

    f = np.float32
    pieno = cv2.multiply(pieno, 1 / 255, dtype=cv2.CV_32F)
    morbido = cv2.GaussianBlur(pieno, (5, 5), 1.0)
    bordo = np.minimum(1.25 * (1 - np.abs(2 * morbido - 1)), 1)
    # aloni larghi: calcolati a un quarto dei pixel, a occhio sono uguali
    meta = (max(1, w // 2), max(1, h // 2))
    largo = lambda x, q: cv2.resize(cv2.GaussianBlur(cv2.resize(x, meta, interpolation=cv2.INTER_AREA), (0, 0), q), (w, h))     # noqa: E731
    alone, ombra = largo(bordo, 2.5), largo(pieno, 3.0) * (1 - pieno)
    fine = p[0] - u * s * .72                                           # da qui (0) alle punte (1)
    xs, ys = np.arange(w, dtype=f) - fine[0], np.arange(h, dtype=f) - fine[1]
    t = np.clip((xs[None, :] * u[0] + ys[:, None] * u[1]) * f(1 / (s * 1.67)), 0, 1).astype(f)
    scala = np.interp(np.linspace(0, 1, 256), (0, .24, .46, 1), (0, .25, 1, 1)).astype(f)
    sfuma = scala[(t * 255).astype(np.uint8)]
    corpo = pieno * (f(.12) + f(.24) * t) * sfuma
    linea = np.minimum(bordo * (f(.45) + f(.55) * t) + segni * f(.55 / 255) * pieno, 1) * sfuma
    img = np.zeros((h, w, 4), f)                                        # BGRA premoltiplicato

    def sopra(a, colore, dove=None):
        z = img if dove is None else img[dove]
        a4 = cv2.merge([a, a, a, a])
        z *= 1 - a4
        a4 *= np.array((*colore[::-1], 255), f)
        z += a4

    sopra(ombra * f(.42) * sfuma, (4, 10, 20))
    sopra(alone * f(.75) * sfuma, (90, 190, 255))
    sopra(corpo, (196, 222, 250))
    sopra(linea, (240, 249, 255))
    k = 1.0 if contatto else max(0.0, min(1.0, float(chiusura)))
    altro = 12 if medio else 8
    if k > .02:
        raggio = s * (.10 + .10 * k)
        colore = (255, 196, 110) if contatto else (120, 214, 255)
        for n in (4, altro):
            x0, y0 = (max(0, int(v - raggio)) for v in p[n])
            x1, y1 = min(w, int(p[n][0] + raggio) + 2), min(h, int(p[n][1] + raggio) + 2)
            dist = np.hypot(np.arange(x0, x1, dtype=f)[None, :] - p[n][0], np.arange(y0, y1, dtype=f)[:, None] - p[n][1]) / f(raggio)
            dove = (slice(y0, y1), slice(x0, x1))
            sopra(np.clip(1 - dist, 0, 1) * f(.8 * k), colore, dove)
            sopra(np.clip(1 - dist / f(.45), 0, 1) * f(.8 * k), (255, 255, 255), dove)
    ancora = (p[4] + p[altro]) / 2
    if lato > s:
        g = lato / s
        img = cv2.resize(img, None, fx=g, fy=g, interpolation=cv2.INTER_LINEAR)
        ancora = ancora * g
    img = cv2.convertScaleAbs(img)
    return img, (float(ancora[0]), float(ancora[1]))
