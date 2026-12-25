/* La mano come si vede sui visori (dal 2026-12-25): di vetro, morbida, col bordo di luce che sfuma verso il polso e i
 * polpastrelli che si accendono man mano che il pizzico si chiude. Idee da Meta Quest (mano semitrasparente col
 * contorno, luce che cresce con la forza del pizzico) e da Apple Vision Pro (si illumina la cosa che stai per
 * toccare, non un mirino), riscritte da zero su canvas. Va anche nel WebView del tablet (Chrome 88).
 *
 *   ManoVetro.disegna(ctx, punti, { chiusura, contatto, medio, alfa, dpr })   punti = 21 [x, y] in pixel
 *   ManoVetro.sulPunto(punti, x, y, lato)     la stessa mano, grande uguale per tutti, con la presa su (x, y)
 *   ManoVetro.luce(ctx, r, x, y, forza, premuto)     il riflesso sul pulsante che verrà toccato */
(function () {
  "use strict";
  var DITA = [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16], [17, 18, 19, 20]];
  // mezza larghezza delle dita a ogni nodo, in frazioni del palmo (polso - nocca del medio)
  var RAGGI = [[.112, .122, .104, .080], [.118, .102, .088, .068], [.120, .104, .090, .070], [.114, .098, .085, .066],
               [.100, .084, .073, .057]];
  var tela = {};
  function telaDi(nome, w, h) {
    var c = tela[nome] || (tela[nome] = document.createElement("canvas"));
    if (c.width < w || c.height < h) { c.width = Math.max(c.width, w); c.height = Math.max(c.height, h); }
    var x = c.getContext("2d");
    x.setTransform(1, 0, 0, 1, 0, 0); x.globalCompositeOperation = "source-over"; x.globalAlpha = 1;
    x.clearRect(0, 0, c.width, c.height);
    return x;
  }
  function dist(a, b) { return Math.hypot(a[0] - b[0], a[1] - b[1]); }
  function tra(a, b, k) { return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]; }
  function palmo(p) { return Math.max(dist(p[0], p[9]), dist(p[0], p[5]), dist(p[0], p[17]), 1.35 * dist(p[5], p[17]), 1); }

  // il dito come una curva morbida: [x, y, mezza larghezza]
  function curva(p, d, s) {
    var n = DITA[d], r = RAGGI[d], out = [];
    for (var i = 0; i < 3; i++) {
      var a = p[n[Math.max(0, i - 1)]], b = p[n[i]], c = p[n[i + 1]], e = p[n[Math.min(3, i + 2)]];
      for (var k = 0; k < 5; k++) {
        var t = k / 5, t2 = t * t, t3 = t2 * t;
        out.push([.5 * (2 * b[0] + (c[0] - a[0]) * t + (2 * a[0] - 5 * b[0] + 4 * c[0] - e[0]) * t2 + (3 * b[0] - a[0] - 3 * c[0] + e[0]) * t3),
                  .5 * (2 * b[1] + (c[1] - a[1]) * t + (2 * a[1] - 5 * b[1] + 4 * c[1] - e[1]) * t2 + (3 * b[1] - a[1] - 3 * c[1] + e[1]) * t3),
                  (r[i] + (r[i + 1] - r[i]) * t) * s]);
      }
    }
    out.push([p[n[3]][0], p[n[3]][1], r[3] * s]);
    return out;
  }
  function tondo(x, c, e) { x.moveTo(c[0] + c[2] + e, c[1]); x.arc(c[0], c[1], Math.max(.1, c[2] + e), 0, Math.PI * 2); }
  // tutti i pezzi girano dallo stesso verso, se no dove si sovrappongono resterebbero buchi
  function pezzo(x, v) {
    var area = 0, i;
    for (i = 0; i < v.length; i++) { var a = v[i], b = v[(i + 1) % v.length]; area += a[0] * b[1] - b[0] * a[1]; }
    if (area < 0) v = v.slice().reverse();
    x.moveTo(v[0][0], v[0][1]);
    for (i = 1; i < v.length; i++) x.lineTo(v[i][0], v[i][1]);
    x.closePath();
  }
  function ditoPieno(x, c, e) {
    x.beginPath();
    for (var i = 0; i < c.length; i++) {
      tondo(x, c[i], e);
      if (!i) continue;
      var a = c[i - 1], b = c[i], l = dist(a, b) || 1, nx = -(b[1] - a[1]) / l, ny = (b[0] - a[0]) / l, ra = a[2] + e, rb = b[2] + e;
      pezzo(x, [[a[0] + nx * ra, a[1] + ny * ra], [b[0] + nx * rb, b[1] + ny * rb], [b[0] - nx * rb, b[1] - ny * rb], [a[0] - nx * ra, a[1] - ny * ra]]);
    }
    x.fill();
  }
  function forma(p, s) {
    var ux = (p[9][0] - p[0][0]) / (dist(p[0], p[9]) || 1), uy = (p[9][1] - p[0][1]) / (dist(p[0], p[9]) || 1);
    var lato = (p[1][0] - p[0][0]) * -uy + (p[1][1] - p[0][1]) * ux > 0 ? 1 : -1, m = .185 * s * lato;
    var pa = [p[0][0] - uy * m, p[0][1] + ux * m], pb = [p[0][0] + uy * m, p[0][1] - ux * m];     // i due lati del polso
    var giu = function (q, k) { return [q[0] - ux * s * k, q[1] - uy * s * k]; };
    return { u: [ux, uy], polso: [pa, pb], avambraccio: [giu(pa, .75), giu(pb, .75)], dita: DITA.map(function (_, d) { return curva(p, d, s); }) };
  }
  function sagoma(x, p, f, s, e) {
    var r = .105 * s + e;
    x.fillStyle = x.strokeStyle = "#fff"; x.lineJoin = x.lineCap = "round";
    x.lineWidth = Math.max(.2, 2 * r);
    x.beginPath();
    x.moveTo(f.avambraccio[0][0], f.avambraccio[0][1]);
    var g0 = tra(f.polso[0], f.avambraccio[0], .35), g1 = tra(f.polso[1], f.avambraccio[1], .35);
    x.lineTo(g0[0], g0[1]); x.quadraticCurveTo(f.polso[0][0], f.polso[0][1], p[1][0], p[1][1]);
    var w = tra(tra(p[1], p[2], .75), p[5], .42);                    // la pelle tra pollice e indice
    x.quadraticCurveTo(w[0], w[1], p[5][0], p[5][1]);
    x.lineTo(p[9][0], p[9][1]); x.lineTo(p[13][0], p[13][1]); x.lineTo(p[17][0], p[17][1]);
    var q = tra(p[17], f.polso[1], .5), fuori = tra(tra(p[5], p[1], .5), q, 1.07);
    var z = tra(q, f.polso[1], .55);
    x.quadraticCurveTo(fuori[0], fuori[1], z[0], z[1]); x.quadraticCurveTo(f.polso[1][0], f.polso[1][1], g1[0], g1[1]);
    x.lineTo(f.avambraccio[1][0], f.avambraccio[1][1]); x.closePath();
    x.fill(); x.stroke();
    for (var i = 1; i < 4; i++) {                                    // e quella tra le altre dita
      var a = DITA[i], b = DITA[i + 1];
      x.beginPath(); pezzo(x, [p[a[0]], tra(p[a[0]], p[a[1]], .34), tra(p[b[0]], p[b[1]], .34), p[b[0]]]); x.fill();
    }
    f.dita.forEach(function (c) { ditoPieno(x, c, e); });
  }
  function sfuma(x, a, b, tappe) {
    var g = x.createLinearGradient(a[0], a[1], b[0], b[1]);
    tappe.forEach(function (t) { g.addColorStop(t[0], t[1]); });
    return g;
  }

  function disegna(ctx, punti, o) {
    if (!punti || punti.length < 21) return;
    o = o || {};
    var dpr = o.dpr || 1, k = o.contatto ? 1 : Math.max(0, Math.min(1, o.chiusura || 0)), alfa = o.alfa == null ? 1 : o.alfa;
    if (alfa <= .01) return;
    var x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9, i;
    for (i = 0; i < 21; i++) { x0 = Math.min(x0, punti[i][0]); y0 = Math.min(y0, punti[i][1]); x1 = Math.max(x1, punti[i][0]); y1 = Math.max(y1, punti[i][1]); }
    var s = palmo(punti), m = s * 1.0 + 8;
    x0 -= m; y0 -= m; x1 += m; y1 += m;
    var w = Math.ceil((x1 - x0) * dpr), h = Math.ceil((y1 - y0) * dpr);
    if (!(w > 0 && h > 0 && w < 5000 && h < 5000)) return;
    var p = punti.map(function (q) { return [q[0] - x0, q[1] - y0]; }), f = forma(p, s);
    var medio = tra(p[9], p[0], 0), cima = [medio[0] + f.u[0] * s * .95, medio[1] + f.u[1] * s * .95];
    var fine = [p[0][0] - f.u[0] * s * .72, p[0][1] - f.u[1] * s * .72];
    var spento = [[0, "rgba(255,255,255,0)"], [.24, "rgba(255,255,255,.25)"], [.46, "rgba(255,255,255,1)"], [1, "rgba(255,255,255,1)"]];
    // il vetro
    var a = telaDi("corpo", w, h); a.scale(dpr, dpr);
    sagoma(a, p, f, s, 0);
    a.globalCompositeOperation = "source-in";
    a.fillStyle = sfuma(a, fine, cima, [[0, "rgba(120,160,205,.10)"], [.5, "rgba(150,190,230,.20)"], [1, "rgba(214,236,255,.34)"]]);
    a.fillRect(0, 0, w, h);
    a.globalCompositeOperation = "source-atop"; a.lineCap = "round"; a.lineJoin = "round";
    f.dita.forEach(function (c, d) {                                 // rilievo: il fianco di ogni dito e una luce al centro
      var base = c[0], punta = c[c.length - 1], n = c.length;
      a.beginPath();
      for (i = 0; i < n; i++) (i ? a.lineTo(c[i][0], c[i][1]) : a.moveTo(c[i][0], c[i][1]));
      a.strokeStyle = sfuma(a, base, punta, [[0, "rgba(255,255,255,0)"], [1, "rgba(255,255,255,.20)"]]);
      a.lineWidth = RAGGI[d][2] * s * .9; a.stroke();
      [1, -1].forEach(function (v) {
        a.beginPath();
        for (i = 1; i < n; i++) {
          var l = dist(c[i - 1], c[i]) || 1, nx = -(c[i][1] - c[i - 1][1]) / l * v * c[i][2], ny = (c[i][0] - c[i - 1][0]) / l * v * c[i][2];
          (i > 1 ? a.lineTo(c[i][0] + nx, c[i][1] + ny) : a.moveTo(c[i][0] + nx, c[i][1] + ny));
        }
        a.strokeStyle = sfuma(a, base, punta, [[0, "rgba(235,246,255,0)"], [.4, "rgba(235,246,255,.42)"], [1, "rgba(235,246,255,.80)"]]);
        a.lineWidth = Math.max(1, s * .012); a.stroke();
      });
      var verso = Math.atan2(punta[1] - c[n - 2][1], punta[0] - c[n - 2][0]);        // della punta solo la metà davanti
      a.beginPath(); a.arc(punta[0], punta[1], punta[2], verso - Math.PI / 2, verso + Math.PI / 2);
      a.strokeStyle = "rgba(235,246,255,.80)"; a.stroke();
    });
    // il bordo di luce: la sagoma allargata meno la sagoma
    var b = telaDi("bordo", w, h); b.scale(dpr, dpr);
    sagoma(b, p, f, s, .9);
    b.globalCompositeOperation = "destination-out"; sagoma(b, p, f, s, -.9);
    b.globalCompositeOperation = "source-in";
    b.fillStyle = sfuma(b, fine, cima, [[0, "rgba(140,200,255,.35)"], [.55, "rgba(205,234,255,.85)"], [1, "rgba(255,255,255,1)"]]);
    b.fillRect(0, 0, w, h);
    [a, b].forEach(function (x) {
      x.globalCompositeOperation = "destination-in"; x.fillStyle = sfuma(x, fine, cima, spento); x.fillRect(0, 0, w, h);
    });
    ctx.save();
    ctx.globalAlpha = alfa;
    var metti = function (t) { ctx.drawImage(t.canvas, 0, 0, w, h, x0, y0, w / dpr, h / dpr); };
    ctx.shadowColor = "rgba(4,10,20,.55)"; ctx.shadowBlur = 14 * dpr; metti(a);        // stacca la mano da uno sfondo chiaro
    ctx.shadowColor = "rgba(90,190,255,.75)"; ctx.shadowBlur = 12 * dpr; metti(b);
    ctx.shadowBlur = 0; ctx.shadowColor = "transparent";
    // i polpastrelli che si stanno toccando: la luce cresce con la chiusura, ambra quando premono
    if (k > .02) {
      var altro = o.medio ? 12 : 8, tinta = o.contatto ? "255,196,110" : "120,214,255";
      [4, altro].forEach(function (n) {
        var q = punti[n], r = s * (.10 + .10 * k), g = ctx.createRadialGradient(q[0], q[1], 0, q[0], q[1], r);
        g.addColorStop(0, "rgba(255,255,255," + .85 * k + ")"); g.addColorStop(.4, "rgba(" + tinta + "," + .55 * k + ")");
        g.addColorStop(1, "rgba(" + tinta + ",0)");
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(q[0], q[1], r, 0, Math.PI * 2); ctx.fill();
      });
    }
    ctx.restore();
  }

  function sulPunto(punti, x, y, lato, medio) {
    var s = palmo(punti), k = lato / s, a = tra(punti[4], punti[medio ? 12 : 8], .5);
    return punti.map(function (q) { return [x + (q[0] - a[0]) * k, y + (q[1] - a[1]) * k]; });
  }

  function rettangolo(ctx, r, raggio) {
    var a = Math.min(raggio, r.w / 2, r.h / 2), d = r.x + r.w, g = r.y + r.h;
    ctx.beginPath(); ctx.moveTo(r.x + a, r.y);
    ctx.arcTo(d, r.y, d, g, a); ctx.arcTo(d, g, r.x, g, a); ctx.arcTo(r.x, g, r.x, r.y, a); ctx.arcTo(r.x, r.y, d, r.y, a);
    ctx.closePath();
  }
  function luce(ctx, r, x, y, forza, premuto) {
    if (forza <= .01) return;
    var q = premuto ? 2 : -3 * forza, z = { x: r.x + q, y: r.y + q, w: r.w - 2 * q, h: r.h - 2 * q };
    ctx.save(); ctx.globalAlpha = forza;
    rettangolo(ctx, z, r.r - q); ctx.save(); ctx.clip();
    var g = ctx.createRadialGradient(x, y, 0, x, y, Math.max(70, Math.min(260, Math.max(r.w, r.h) * .8)));
    g.addColorStop(0, premuto ? "rgba(255,214,150,.50)" : "rgba(255,255,255,.34)"); g.addColorStop(1, premuto ? "rgba(255,196,110,.14)" : "rgba(255,255,255,.07)");
    ctx.fillStyle = g; ctx.fillRect(z.x, z.y, z.w, z.h); ctx.restore();
    ctx.shadowColor = premuto ? "rgba(255,180,80,.7)" : "rgba(120,205,255,.55)"; ctx.shadowBlur = 16;
    ctx.strokeStyle = premuto ? "rgba(255,214,150,.95)" : "rgba(255,255,255,.80)"; ctx.lineWidth = 1.6; ctx.stroke();
    ctx.restore();
  }
  window.ManoVetro = { disegna: disegna, sulPunto: sulPunto, luce: luce, palmo: palmo };
})();
