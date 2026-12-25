(function () {
  "use strict";
  var params = new URLSearchParams(location.search);
  var chiave = location.hash.slice(1) || params.get("t") || window.JARVIS_TOKEN || "";
  var demo = params.get("demo") === "1";
  var $ = function (id) { return document.getElementById(id); };
  var headers = function () {
    return chiave ? { "X-Token": chiave, "Content-Type": "application/json" } : { "Content-Type": "application/json" };
  };

  var stato = null;
  var pannelloDrag = null;
  var pannelloResize = null;
  var gestoDragAttivo = false;
  var gestoPanelId = "";
  var gestoOffset = { x: 0, y: 0 };
  var tutFatti = {};
  var threeObj = null;

  var detto = {};                     // avvisi già dati, per non ripeterli a ogni stato
  function avviso(msg) {
    var el = $("avviso-hd");
    el.textContent = msg;
    el.classList.add("mostra");
    clearTimeout(avviso._t);
    avviso._t = setTimeout(function () { el.classList.remove("mostra"); }, 3200);
  }

  function segnaTutorial(step) {
    if (tutFatti[step]) return;
    tutFatti[step] = true;
    var li = document.querySelector('#tut-passi li[data-step="' + step + '"]');
    if (li) li.classList.add("fatto");
  }

  function post(url, body) {
    return fetch(url, { method: "POST", headers: headers(), body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json(); })
      .catch(function (e) { return { ok: false, errore: String(e) }; });
  }

  function getJson(url) {
    var sep = url.indexOf("?") >= 0 ? "&" : "?";
    return fetch(url + (chiave ? sep + "t=" + encodeURIComponent(chiave) : ""))
      .then(function (r) { return r.json(); })
      .catch(function () { return {}; });
  }

  // il titolo di un pannello non finisce mai sotto le barre in alto: da lì non si riesce a prenderlo
  function sottoBarra() {
    var d = document.querySelector(".dock-pannelli");
    return d ? d.getBoundingClientRect().bottom + 8 : 0;
  }
  var pianoAlto = 1;
  function inPrimoPiano(el) {         // il pannello che prendi viene davanti agli altri e ci resta
    if (el && +el.style.zIndex !== pianoAlto) el.style.zIndex = ++pianoAlto;
  }
  function applicaPannelli(pannelli) {
    if (!pannelli) return;
    Object.keys(pannelli).forEach(function (id) {
      var p = pannelli[id];
      var el = $("hp-" + id);
      if (!el) return;
      el.classList.toggle("nascosto", !p.aperto);
      if (pannelloDrag && pannelloDrag.id === id) return;
      if (pannelloResize && pannelloResize.id === id) return;
      el.style.left = (p.x * 100) + "%";
      el.style.top = Math.max(sottoBarra(), p.y * window.innerHeight) + "px";
      el.style.width = (p.w * 100) + "%";
      el.style.height = (p.h * 100) + "%";
    });
  }

  // il video MJPEG si ferma quando Holo Desk si spegne: si riaggancia quando si riaccende (anche da fuori pagina,
  // per esempio dal pulsante HOLO DESK dell'app), e senza video l'<img> resta nascosta (niente icona rotta)
  var videoAttivo = false;
  function aggiornaVideo(on) {
    var img = $("video-cam");
    if (on && !demo && chiave && !videoAttivo) {
      img.src = "/api/holodesk/video?t=" + encodeURIComponent(chiave) + "&_=" + Date.now();
      img.classList.add("vivo");
    } else if (!on && videoAttivo) {
      img.removeAttribute("src");
      img.classList.remove("vivo");
    }
    videoAttivo = !!(on && !demo && chiave);
  }

  // ── Mani: il motore manda un punto a ogni fotogramma della webcam (30 al secondo), qui si disegna a ogni fotogramma
  // dello schermo portando il puntatore verso l'ultimo punto: a scatti sembrava impreciso anche quando non lo era
  var maniOra = [], mvrOra = {}, visti = [], giroMani = 0, tDisegno = 0;
  var maniViste = {}, mira = { r: null, meta: null, forza: 0, premuto: false, x: 0, y: 0 };
  function applicaMani(d) {
    var mvr = d.mouse_vr || {};
    spazioPagina = mvr.spazio === "pagina";
    eseguiEventiPagina(d.eventi_pagina || []);
    maniOra = d.mani || []; mvrOra = mvr;
    cercaMira(mvr);
    if (!giroMani) { tDisegno = performance.now(); giroMani = requestAnimationFrame(giroDisegno); }
    gestisciInterazioneMani(maniOra);
    var baz = $("badge-azione-vr");
    if (mvr.azione) { baz.textContent = mvr.azione; baz.classList.add("mostra"); }
    else baz.classList.remove("mostra");
  }
  function giroDisegno(t) {
    var dt = Math.min(0.1, Math.max(0, (t - tDisegno) / 1000)), k = 1 - Math.exp(-dt / 0.014);
    tDisegno = t;
    var p = (mvrOra.puntatori || []).map(function (q, i) {
      var v = visti[i];
      if (!v || Math.hypot(q.x - v.x, q.y - v.y) > 0.5) v = { x: q.x, y: q.y };
      else v = { x: v.x + k * (q.x - v.x), y: v.y + k * (q.y - v.y) };
      visti[i] = v;
      return Object.assign({}, q, v);
    });
    visti.length = p.length;
    seguiMani(p, dt, k);
    seguiMira(p, dt);
    disegnaMani(maniOra, mvrOra, p);
    giroMani = (maniOra.length || p.length || mvrOra.menu || mira.forza > 0.01 || Object.keys(maniViste).length) ? requestAnimationFrame(giroDisegno) : 0;
  }

  function applicaStato(d) {
    if (!d) return;
    if (d.parziale) {               // solo le mani: si unisce all'ultimo stato intero
      if (stato) Object.assign(stato, d, { parziale: false });
      applicaMani(d);
      return;
    }
    stato = d;
    aggiornaVideo(!!d.holodesk_attivo && !(d.webcam || {}).demo);
    $("btn-maverick").classList.toggle("si", !!d.maverick_attivo);
    $("btn-turbo").classList.toggle("si", !!(d.maverick_attivo && d.turbo));
    $("btn-holodesk").classList.toggle("si-blu", !!d.holodesk_attivo);
    $("btn-3d").classList.toggle("si-blu", !!d.modalita_3d);
    var mvr = d.mouse_vr || {};
    $("btn-mouse-vr").classList.toggle("si", !!mvr.attivo);
    $("btn-touch-os").classList.toggle("si", !!d.touch_os_attivo);
    $("btn-zoom-modo").textContent = "Due mani: " + ({ finestra: "Finestra", dita: "Dita" }[mvr.modalita_zoom] || "Zoom");
    var fl = d.facelock || {};
    $("btn-facelock").classList.toggle("si", !!fl.abilitato);
    $("overlay-lock").classList.toggle("mostra", !!fl.bloccato);
    $("btn-annulla").disabled = !d.annulla_prossima;
    $("btn-annulla").title = d.annulla_prossima ? "Annulla: " + d.annulla_prossima : "Nulla da annullare";

    var wc = d.webcam || {};
    var badge = $("badge-cam");
    var txt = $("badge-cam-txt");
    badge.classList.remove("demo", "err");
    if (wc.demo || demo) {
      badge.classList.add("demo");
      txt.textContent = "DEMO MOUSE";
    } else if (wc.errore) {
      badge.classList.add("err");
      txt.textContent = wc.errore;
    } else if (d.holodesk_attivo) {
      txt.textContent = (wc.attiva || "Webcam") + (wc.fps ? " · " + wc.fps + " fps" : "");
      if (wc.poca_luce && !detto.luce) avviso("Poca luce: accendi una lampada davanti a te, le mani saranno più precise.");
      detto.luce = !!wc.poca_luce;
    } else {
      txt.textContent = "In pausa";
    }

    applicaPannelli(d.pannelli);
    if (window.HoloStart) window.HoloStart.applica(d);

    // la telemetria del campionatore ha i gruppi cpu/gpu/ram/fps (carico, usata/totale, ora), non numeri nudi
    var tel = d.telemetria || {};
    var num = function (v) { return typeof v === "number" && isFinite(v) ? v : null; };
    var cpu = num((tel.cpu || {}).carico), gpu = num((tel.gpu || {}).carico);
    var ram = tel.ram || {}, ramPct = num(ram.usata) !== null && num(ram.totale) ? ram.usata / ram.totale * 100 : null;
    var fps = num((tel.fps || {}).ora);
    $("tel-cpu").textContent = cpu === null ? "—" : Math.round(cpu) + "%";
    $("tel-gpu").textContent = gpu === null ? "—" : Math.round(gpu) + "%";
    $("tel-ram").textContent = ramPct === null ? "—" : Math.round(ramPct) + "%";
    $("tel-fps").textContent = fps && fps > 0 ? Math.round(fps) : "—";
    $("tel-extra").textContent = "Tracker: " + (d.tracker_ms || 0) + " ms · Gesto: " + (d.ultimo_gesto || "—");

    // Conferma pendente
    var conf = d.conferma;
    var bc = $("banner-conferma");
    if (conf) {
      bc.classList.add("mostra");
      bc.classList.toggle("irrev", !conf.reversibile);
      $("conf-titolo").textContent = conf.titolo || "Conferma";
      $("conf-dettaglio").textContent = conf.dettaglio || "";
      $("conf-regola").textContent = conf.reversibile
        ? "Reversibile: puoi confermare con POLLICE SU / GIÙ o clic."
        : "Irreversibile: gesti disabilitati, conferma solo con clic fisico.";
    } else {
      bc.classList.remove("mostra");
    }

    if (threeObj && d.rotazione_3d) {
      threeObj.group.scale.setScalar(d.rotazione_3d.scala || 1);
    }

    applicaMani(d);
    // I pizzichi sulla pagina sono tocchi veri di Windows (motore delle mani sul PC, modo «pagina»): pannelli,
    // pulsanti, cartelle e file si toccano come su un tablet. Qui resta solo il nucleo 3D a due mani.
    var hm = $("hud-mani");
    if (hm) {
      var modi = { sistema: "su tutto Windows", pagina: "su questa pagina", spento: "spente" };
      hm.textContent = "Mani " + (modi[mvr.modo] || "spente") + (mvr.tocco ? " · tocco" : " · mouse") +
        (mvr.assistito ? " · mira assistita" : "") + (mvr.pausa_pilota ? " · ferme: Maverick al lavoro" : "");
    }
  }

  // Punto sullo schermo (0..1, dal motore delle mani) -> coordinate della pagina
  // Dove sta questa pagina sullo schermo, in pixel logici (= px CSS a zoom 100%). Dentro l'app Symbiodeck la pagina
  // è un iframe spostato dalla barra laterale: si somma la sua posizione nella finestra.
  function areaSchermo() {
    var w = window, ox = 0, oy = 0, visibile = document.visibilityState !== "hidden";
    try {
      while (w !== w.top && w.frameElement) {
        var fr = w.frameElement, r = fr.getBoundingClientRect();
        if (!fr.offsetParent && fr.getClientRects().length === 0) visibile = false;   // scheda dell'app nascosta
        ox += r.left; oy += r.top;
        w = w.parent;
      }
    } catch (e) { w = window; }
    var bordoX = Math.max(0, (w.outerWidth - w.innerWidth) / 2);
    var bordoY = Math.max(0, w.outerHeight - w.innerHeight - bordoX);
    return { x: w.screenX + bordoX + ox, y: w.screenY + bordoY + oy, w: window.innerWidth, h: window.innerHeight,
             visibile: visibile && window.innerWidth > 0 && window.innerHeight > 0 };
  }
  var spazioPagina = false;           // il motore lavora in frazioni di questa pagina (DriverPagina)
  function daSchermo(q) {
    if (spazioPagina) return { x: q.x * window.innerWidth, y: q.y * window.innerHeight };
    var a = areaSchermo();
    return { x: q.x * screen.width - a.x, y: q.y * screen.height - a.y };
  }
  // il motore delle mani deve sapere dove sta la pagina: in modo «pagina» il puntatore resta qui dentro
  var ultimaArea = "";
  function mandaArea(forza) {
    if (!chiave || demo) return;
    var a = areaSchermo();
    var k = [Math.round(a.x), Math.round(a.y), Math.round(a.w), Math.round(a.h), a.visibile].join(",");
    if (!forza && k === ultimaArea && Date.now() - (mandaArea.t || 0) < 1500) return;
    ultimaArea = k; mandaArea.t = Date.now();
    post("/api/holodesk/azione", { azione: "area_pagina", x: a.x, y: a.y, w: a.w, h: a.h, visibile: a.visibile });
  }
  setInterval(mandaArea, 1000);
  window.addEventListener("resize", function () { mandaArea(true); });
  document.addEventListener("visibilitychange", function () { mandaArea(true); });

  // ── La mano di vetro (mano-vetro.js), la luce su ciò che verrà toccato e il raggio dello zoom a due mani ──
  // La mano sta sul punto che tocca, grande uguale per tutti: prima era uno scheletro a righe dove la vedeva la webcam,
  // lontano dal puntatore. Senza puntatore (gesti, mani ferme) resta dov'è nella webcam.
  function nellaPagina(q) {           // punto della webcam (0..1) -> pixel, come object-fit: cover del video
    var v = $("video-cam"), asp = v.naturalWidth && v.naturalHeight ? v.naturalWidth / v.naturalHeight : 16 / 9;
    var w = window.innerWidth, h = window.innerHeight, ah = Math.max(h, w / asp), aw = ah * asp;
    return [(w - aw) / 2 + q[0] * aw, (h - ah) / 2 + q[1] * ah];
  }
  function seguiMani(puntatori, dt, k) {
    var presenti = {};
    maniOra.forEach(function (m, i) {
      if (!m.punti || m.punti.length < 21) return;
      var s = m.slot == null ? i : m.slot, v = maniViste[s], q = null;
      puntatori.forEach(function (x, j) { if ((x.slot == null ? j : x.slot) === s) q = x; });
      var px = m.punti.map(nellaPagina), medio = !!m.pinch_medio && !m.pizzico;
      var lato = Math.max(84, Math.min(118, window.ManoVetro.palmo(px)));
      var forma = window.ManoVetro.sulPunto(px, 0, 0, lato, medio), a = px[4], b = px[medio ? 12 : 8];
      var qui = q ? daSchermo(q) : { x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2 };
      var chiuso = q && q.chiusura != null ? q.chiusura
        : m.dist_pizzico == null ? (m.pizzico ? 1 : 0) : Math.max(0, Math.min(1, 1 - (m.dist_pizzico - 0.28) / 0.5));
      presenti[s] = true;
      if (!v) v = maniViste[s] = { forma: forma, alfa: 0, sx: 0, sy: 0, chiusura: 0 };
      else if (v.conPuntatore !== !!q) { v.sx += v.x - qui.x; v.sy += v.y - qui.y; }      // ci arriva scivolando, senza salti
      v.conPuntatore = !!q; v.x = qui.x; v.y = qui.y;
      v.forma = v.forma.map(function (z, n) { return [z[0] + k * (forma[n][0] - z[0]), z[1] + k * (forma[n][1] - z[1])]; });
      var piano = Math.exp(-dt / 0.07);
      v.sx *= piano; v.sy *= piano;
      v.chiusura += (1 - Math.exp(-dt / 0.03)) * (chiuso - v.chiusura);
      v.contatto = !!(q ? q.contatto : m.pizzico || medio); v.medio = medio;
      v.alfa = Math.min(1, v.alfa + dt / 0.14);
    });
    Object.keys(maniViste).forEach(function (s) {           // sparita: si dissolve
      if (presenti[s]) return;
      maniViste[s].alfa -= dt / 0.2;
      if (maniViste[s].alfa <= 0) delete maniViste[s];
    });
  }
  // La cosa che il prossimo pizzico toccherà si illumina già quando ti avvicini: stessa ricerca del tocco (bersaglio),
  // quindi quello che si accende è quello che si apre
  function cercaMira(mvr) {
    var q = (mvr.puntatori || [])[0], r = null, bz = mvr.bersaglio;
    if (q && !mvr.menu && !mvr.zoom_barra && !pannelloDrag && !pannelloResize && !(fileDrag && fileDrag.via)) {
      var c = daSchermo(q);
      if (bz && bz.rect) {
        var a = daSchermo({ x: bz.rect[0], y: bz.rect[1] }), b = daSchermo({ x: bz.rect[2], y: bz.rect[3] });
        r = { x: a.x, y: a.y, w: b.x - a.x, h: b.y - a.y, r: 8 };
      } else if (spazioPagina) {
        var el = bersaglio(c.x, c.y).el;
        el = el && el.closest && el.closest(CLICCABILI);
        if (el && !el.classList.contains("hpannello")) {
          var t = el.getBoundingClientRect();
          if (mira.el !== el) { mira.el = el; mira.raggio = parseFloat(getComputedStyle(el).borderTopLeftRadius) || 6; }
          if (t.width * t.height < window.innerWidth * window.innerHeight * 0.3) r = { x: t.left, y: t.top, w: t.width, h: t.height, r: mira.raggio };
        }
      }
    }
    mira.meta = r;
    mira.premuto = !!(q && q.contatto);
  }
  function seguiMira(puntatori, dt) {
    var m = mira, k = 1 - Math.exp(-dt / 0.04);
    if (!puntatori.length) m.meta = null;
    else { var c = daSchermo(puntatori[0]); m.x = c.x; m.y = c.y; }
    if (m.meta) {
      if (!m.r || m.forza < 0.05) m.r = Object.assign({}, m.meta);
      else ["x", "y", "w", "h", "r"].forEach(function (z) { m.r[z] += k * (m.meta[z] - m.r[z]); });
    }
    m.forza += (1 - Math.exp(-dt / 0.06)) * ((m.meta ? 1 : 0) - m.forza);
  }
  function disegnaMani(mani, mvr, puntatori) {
    var zoomBarra = mvr.zoom_barra || null;
    var cv = $("canvas-mani");
    var dpr = window.devicePixelRatio || 1;
    var w = window.innerWidth, h = window.innerHeight;
    if (cv.width !== w * dpr || cv.height !== h * dpr) {
      cv.width = w * dpr; cv.height = h * dpr;
    }
    var ctx = cv.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    if (zoomBarra) {
      ctx.save();
      ctx.strokeStyle = "#ffb341";
      ctx.lineWidth = 3;
      ctx.setLineDash([8, 6]);
      ctx.beginPath();
      var za = daSchermo({ x: zoomBarra.x0, y: zoomBarra.y0 }), zb = daSchermo({ x: zoomBarra.x1, y: zoomBarra.y1 });
      ctx.moveTo(za.x, za.y);
      ctx.lineTo(zb.x, zb.y);
      ctx.stroke();
      ctx.restore();
      var mx = (za.x + zb.x) * 0.5;
      var my = (za.y + zb.y) * 0.5;
      ctx.fillStyle = "#ffb341";
      ctx.font = "700 13px Segoe UI, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText((zoomBarra.modo === "finestra" ? "FINESTRA " : "ZOOM ") + Math.round(zoomBarra.dist * 100) + "%", mx, my - 12);
    }
    // menu rapido (palmo girato): anello di voci, la voce puntata in evidenza
    var mn = mvr.menu;
    if (mn && mn.voci) {
      var cm = daSchermo({ x: mn.x, y: mn.y });
      ctx.save();
      ctx.fillStyle = "rgba(8,10,18,0.62)";
      ctx.beginPath(); ctx.arc(cm.x, cm.y, 230, 0, Math.PI * 2); ctx.fill();
      var colori = ["#35c8ff", "#7896ff", "#ff78aa", "#ffc454", "#3ddc97", "#b284ff", "#8cdcff", "#ff965a"];
      mn.voci.forEach(function (v, i) {
        var pv = daSchermo(v), scelto = i === mn.sel;
        ctx.beginPath(); ctx.arc(pv.x, pv.y, scelto ? 54 : 45, 0, Math.PI * 2);
        ctx.fillStyle = scelto ? "rgba(255,196,84,0.25)" : "rgba(16,19,28,0.9)";
        ctx.fill();
        ctx.lineWidth = scelto ? 3 : 2; ctx.strokeStyle = colori[i % colori.length]; ctx.stroke();
        ctx.fillStyle = "#f4f4f5"; ctx.font = "600 13px Segoe UI, sans-serif"; ctx.textAlign = "center";
        ctx.fillText(v.nome, pv.x, pv.y + 5);
      });
      ctx.fillStyle = "#e4e4e7"; ctx.font = "600 11px Segoe UI, sans-serif"; ctx.fillText("MENU", cm.x, cm.y + 4);
      ctx.restore();
    }
    if (mira.r) window.ManoVetro.luce(ctx, mira.r, mira.x, mira.y, mira.forza, mira.premuto);
    var vetro = (mvr.scelte || {}).mostra_mano !== false;
    if (vetro) Object.keys(maniViste).forEach(function (s) {
      var v = maniViste[s], x = v.x + v.sx, y = v.y + v.sy;
      window.ManoVetro.disegna(ctx, v.forma.map(function (z) { return [z[0] + x, z[1] + y]; }),
        { chiusura: v.chiusura, contatto: v.contatto, medio: v.medio, alfa: v.alfa, dpr: Math.min(1.5, dpr) });
    });
    // il punto che tocca: un anellino che si chiude con le dita (ambra = appoggiato); l'arco verde si riempie mentre tieni
    puntatori.forEach(function (q) {
      var c = daSchermo(q), chiuso = q.contatto ? 1 : (q.chiusura || 0), rg = (vetro ? 11 : 20) - (vetro ? 6 : 9) * chiuso;
      ctx.beginPath();
      ctx.arc(c.x, c.y, rg, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(6,10,18,0.45)"; ctx.lineWidth = 4.5; ctx.stroke();
      ctx.fillStyle = q.contatto ? "#ffd08a" : "rgba(255,255,255," + (0.12 + 0.5 * chiuso) + ")";
      ctx.fill();
      ctx.strokeStyle = q.contatto ? "#ffc46e" : "rgba(255,255,255,0.95)"; ctx.lineWidth = 2; ctx.stroke();
      if (q.tenuta > 0.02) {
        ctx.beginPath();
        ctx.arc(c.x, c.y, 24, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * q.tenuta);
        ctx.strokeStyle = "#3ddc97"; ctx.lineWidth = 4; ctx.lineCap = "round"; ctx.stroke();
      }
    });
    // il nome del gesto, solo quando non c'è un puntatore (la mano non sta comandando niente)
    if (!puntatori.length) mani.forEach(function (m, i) {
      var v = maniViste[m.slot == null ? i : m.slot];
      if (!v || !m.gesto || m.gesto === "neutro") return;
      ctx.fillStyle = "#f4f4f5"; ctx.font = "600 12px Segoe UI, sans-serif"; ctx.textAlign = "center";
      ctx.fillText(m.gesto.replace("_", " "), v.x + v.sx, v.y + v.sy + 34);
    });
  }

  function gestisciInterazioneMani(mani) {
    // 2 mani in pizzico -> scala il nucleo 3D
    if (mani.length >= 2 && mani[0].pizzico && mani[1].pizzico && threeObj) {
      var dx = mani[0].cursore[0] - mani[1].cursore[0];
      var dy = mani[0].cursore[1] - mani[1].cursore[1];
      var sc = Math.max(0.5, Math.min(2.2, Math.hypot(dx, dy) * 2.8));
      threeObj.group.scale.setScalar(sc);
      segnaTutorial("3d");
    }
  }

  // ── Drag & Resize col mouse (sempre attivo + fallback ?demo=1) ─────────────
  document.querySelectorAll(".hpannello").forEach(function (c) {
    c.addEventListener("pointerdown", function () { inPrimoPiano(c); }, true);
  });
  document.querySelectorAll(".hp-testa").forEach(function (t) {
    t.addEventListener("pointerdown", function (ev) {
      if (ev.target.closest("button")) return;
      var card = t.closest(".hpannello");
      var id = card.getAttribute("data-id");
      var r = card.getBoundingClientRect();
      pannelloDrag = { id: id, dx: ev.clientX - r.left, dy: ev.clientY - r.top };
      card.classList.add("attivo");
      try { t.setPointerCapture(ev.pointerId); } catch (e) { /* dito finto delle mani: niente cattura */ }
    });
  });
  document.querySelectorAll(".hp-resize").forEach(function (rh) {
    rh.addEventListener("pointerdown", function (ev) {
      ev.stopPropagation();
      var id = rh.getAttribute("data-resize");
      var card = $("hp-" + id);
      var r = card.getBoundingClientRect();
      pannelloResize = { id: id, sx: ev.clientX, sy: ev.clientY, sw: r.width, sh: r.height };
      try { rh.setPointerCapture(ev.pointerId); } catch (e) { /* dito finto delle mani */ }
    });
  });
  window.addEventListener("pointermove", function (ev) {
    if (pannelloDrag) {
      var nx = Math.max(0, Math.min(0.9, (ev.clientX - pannelloDrag.dx) / window.innerWidth));
      var ny = Math.max(sottoBarra() / window.innerHeight, Math.min(0.88, (ev.clientY - pannelloDrag.dy) / window.innerHeight));
      var el = $("hp-" + pannelloDrag.id);
      el.style.left = (nx * 100) + "%";
      el.style.top = (ny * 100) + "%";
    }
    if (pannelloResize) {
      var nw = Math.max(190, pannelloResize.sw + (ev.clientX - pannelloResize.sx));
      var nh = Math.max(120, pannelloResize.sh + (ev.clientY - pannelloResize.sy));
      var el2 = $("hp-" + pannelloResize.id);
      el2.style.width = nw + "px";
      el2.style.height = nh + "px";
    }
  });
  window.addEventListener("pointerup", function () {
    if (pannelloDrag) {
      var el = $("hp-" + pannelloDrag.id);
      el.classList.remove("attivo");
      var r = el.getBoundingClientRect();
      post("/api/holodesk/azione", {
        azione: "pannello", id: pannelloDrag.id,
        x: r.left / window.innerWidth, y: r.top / window.innerHeight,
      });
      segnaTutorial("sposta");
      pannelloDrag = null;
    }
    if (pannelloResize) {
      var el2 = $("hp-" + pannelloResize.id);
      var r2 = el2.getBoundingClientRect();
      post("/api/holodesk/azione", {
        azione: "pannello", id: pannelloResize.id,
        w: r2.width / window.innerWidth, h: r2.height / window.innerHeight,
      });
      pannelloResize = null;
    }
  });

  // ── Pulsanti barra & pannelli ──────────────────────────────────────────────
  $("btn-maverick").onclick = function () {
    post("/api/holodesk/azione", { azione: "modulo", modulo: "maverick", attivo: !(stato && stato.maverick_attivo) });
    segnaTutorial("maverick");
  };
  $("btn-turbo").onclick = function () {
    post("/api/holodesk/azione", { azione: "modulo", modulo: "turbo", attivo: !(stato && stato.turbo) });
    segnaTutorial("maverick");
  };
  $("btn-holodesk").onclick = function () {
    var on = !(stato && stato.holodesk_attivo);
    post("/api/holodesk/azione", { azione: on ? "avvia" : "ferma", demo: demo }).then(function () {
      getJson("/api/holodesk/stato").then(applicaStato);
    });
  };
  $("btn-3d").onclick = function () {
    post("/api/holodesk/azione", { azione: "modulo", modulo: "modalita_3d", attivo: !(stato && stato.modalita_3d) });
  };
  $("btn-mouse-vr").onclick = function () {
    var on = !(stato && stato.mouse_vr && stato.mouse_vr.attivo);
    post("/api/holodesk/azione", { azione: "modulo", modulo: "mouse_mani", attivo: on }).then(function () {
      avviso(on ? "Mouse VR Mani ATTIVO (muovi il mouse fisico per mettere in pausa 3 s)." : "Mouse VR Mani spento.");
      segnaTutorial("mouse");
    });
  };
  $("btn-touch-os").onclick = function () {
    var on = !(stato && stato.touch_os_attivo);
    post("/api/holodesk/azione", { azione: "modulo", modulo: "touch_os", attivo: on }).then(function () {
      avviso(on ? "Touch OS ATTIVO su tutto Windows! Riduci pure questa finestra. Esc×2 per uscire." : "Touch OS spento.");
      segnaTutorial("mouse");
    });
  };
  $("btn-zoom-modo").onclick = function () {
    var ora = (stato && stato.mouse_vr && stato.mouse_vr.modalita_zoom) || "zoom";
    var prox = { zoom: "dita", dita: "finestra", finestra: "zoom" }[ora] || "zoom";
    post("/api/holodesk/azione", { azione: "mouse_zoom_modo", modo: prox });
  };
  // calibrazione e scelte delle mani: le stesse schede dell'app (mani.js)
  $("btn-calibra").onclick = function () { window.ManiUI.calibra(document.body, manda); };
  $("btn-mani").onclick = function () { window.ManiUI.scelte(document.body, manda); };
  function manda(dati) {
    return dati ? post("/api/holodesk/azione", dati) : getJson("/api/holodesk/stato");
  }
  $("btn-sfondo").onclick = function () {
    $("video-cam").classList.toggle("oscura");
  };
  $("btn-facelock").onclick = function () {
    var fl = (stato && stato.facelock) || {};
    post("/api/facelock/abilita", { attivo: !fl.abilitato }).then(function (r) {
      if (!r.ok) avviso(r.errore || "Prima imposta un PIN: app Symbiodeck, Impostazioni, Face Lock.");
    });
  };
  $("btn-annulla").onclick = function () {
    post("/api/holodesk/azione", { azione: "annulla" }).then(function (r) {
      avviso(r.ok ? "Annullato: " + r.etichetta : (r.messaggio || "Nulla da annullare."));
      segnaTutorial("annulla");
    });
  };
  $("btn-snap").onclick = function () {
    post("/api/holodesk/azione", { azione: "snapshot" }).then(function (r) {
      avviso(r.ok ? "Fotogramma catturato (" + Math.round(r.dimensione / 1024) + " KB)." : "Nessun frame disponibile.");
    });
  };
  function altro(si) { $("barra-altro").hidden = !si; $("btn-altro").setAttribute("aria-expanded", si ? "true" : "false"); }
  $("btn-altro").onclick = function () { altro($("barra-altro").hidden); };
  document.addEventListener("pointerdown", function (ev) {        // un tocco fuori lo chiude
    if (!$("barra-altro").hidden && !ev.target.closest("#barra-altro,#btn-altro")) altro(false);
  }, true);
  ["btn-calibra", "btn-tutorial", "btn-snap", "btn-facelock"].forEach(function (id) {
    $(id).addEventListener("click", function () { altro(false); });
  });
  $("btn-tutorial").onclick = function () { $("tutorial").classList.toggle("mostra"); };
  $("tut-chiudi").onclick = function () { $("tutorial").classList.remove("mostra"); };
  $("btn-chiudi").onclick = function () {
    post("/api/holodesk/azione", { azione: "ferma" }).then(function () {
      avviso("Holo Desk chiuso e webcam rilasciata.");
    });
  };
  window.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape") $("btn-chiudi").click();
  });

  $("conf-si").onclick = function () { post("/api/holodesk/azione", { azione: "conferma", accettata: true, fonte: "ui" }); };
  $("conf-no").onclick = function () { post("/api/holodesk/azione", { azione: "conferma", accettata: false, fonte: "ui" }); };

  document.querySelectorAll("[data-chiudi]").forEach(function (b) {
    b.onclick = function () { post("/api/holodesk/azione", { azione: "pannello", id: b.getAttribute("data-chiudi"), aperto: false }); };
  });
  document.querySelectorAll("[data-toggle]").forEach(function (b) {
    b.onclick = function () {
      var id = b.getAttribute("data-toggle");
      var aperto = stato && stato.pannelli && stato.pannelli[id] ? !stato.pannelli[id].aperto : true;
      post("/api/holodesk/azione", { azione: "pannello", id: id, aperto: aperto });
    };
  });

  // Maverick Live dentro Holo Desk
  function inviaMav() {
    var v = $("mav-input").value.trim();
    if (!v) return;
    $("esito-mav").textContent = "Invio: " + v;
    post("/api/holodesk/azione", { azione: "comando_maverick", testo: v }).then(function (r) {
      $("esito-mav").textContent = r.ok ? "Inviato a Maverick." : (r.errore || "Errore");
      if (r.ok) $("mav-input").value = "";
      segnaTutorial("finestra");
    });
  }
  $("mav-invia").onclick = inviaMav;
  $("mav-input").addEventListener("keydown", function (ev) { if (ev.key === "Enter") inviaMav(); });
  document.querySelectorAll("[data-fin]").forEach(function (b) {
    b.onclick = function () {
      post("/api/finestre/azione", { azione: b.getAttribute("data-fin") }).then(function (r) {
        $("esito-mav").textContent = r.esito || r.errore || "fatto";
        segnaTutorial("finestra");
      });
    };
  });
  document.querySelectorAll("[data-az='reset_layout']").forEach(function (b) {
    b.onclick = function () { post("/api/holodesk/azione", { azione: "reset_layout" }); };
  });

  // Note
  var tNote = null;
  $("note-area").addEventListener("input", function () {
    clearTimeout(tNote);
    tNote = setTimeout(function () {
      post("/api/holodesk/azione", { azione: "note", testo: $("note-area").value });
    }, 350);
  });

  // Meteo MET Norway
  function caricaMeteo(citta, forza) {
    var q = "/api/meteo?citta=" + encodeURIComponent(citta || $("met-citta").value || "Roma") + (forza ? "&forza=1" : "");
    getJson(q).then(function (m) {
      if (!m || !m.ok) { $("met-desc").textContent = (m && m.errore) || "Meteo non disponibile"; return; }
      $("met-icona").textContent = m.icona || "🌤️";
      $("met-temp").textContent = m.temperatura + " °C";
      $("met-desc").textContent = (m.citta || "") + " · " + (m.descrizione || "") + " · Vento " + m.vento_kmh + " km/h";
      $("met-citta").value = m.citta || "";
      $("met-ore").innerHTML = (m.ore || []).map(function (o) {
        return '<div class="meteo-ora"><div>' + o.ora + '</div><div>' + o.icona + '</div><b>' + o.temperatura + '°</b></div>';
      }).join("");
    });
  }
  $("met-agg").onclick = function () {
    post("/api/holodesk/azione", { azione: "citta_meteo", citta: $("met-citta").value || "Roma" });
    caricaMeteo($("met-citta").value || "Roma", true);
  };

  // Compiti in background
  function caricaCompiti() {
    getJson("/api/compiti").then(function (d) {
      var list = (d && d.compiti) || [];
      if (!list.length) { $("comp-lista").textContent = "Nessun compito recente."; return; }
      $("comp-lista").innerHTML = list.slice(0, 6).map(function (c) {
        return '<div style="padding:5px 0;border-bottom:1px solid rgba(255,255,255,.06)"><b>' +
          pulito(c.titolo) + '</b><br><span style="font-size:11px;color:#35c8ff">' + pulito(c.stato) + ' · ' + pulito(c.agente) +
          '</span></div>';
      }).join("");
    });
  }
  function pulito(t) {
    return String(t == null ? "" : t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
  }
  $("comp-avvia").onclick = function () {
    var txt = $("comp-input").value.trim();
    if (!txt) return;
    post("/api/compiti", { richiesta: txt, agente: "ricercatore" }).then(function () {
      $("comp-input").value = "";
      caricaCompiti();
    });
  };

  // Face Lock unlock
  $("lock-sblocca").onclick = function () {
    post("/api/facelock/sblocca", { pin: $("lock-pin").value }).then(function (r) {
      if (r.ok) { $("lock-pin").value = ""; $("lock-err").textContent = ""; $("overlay-lock").classList.remove("mostra"); }
      else { $("lock-err").textContent = r.errore || "PIN errato"; }
    });
  };
  $("lock-verifica").onclick = function () {
    post("/api/facelock/verifica", {}).then(function (r) {
      if (r.riconosciuto) { $("overlay-lock").classList.remove("mostra"); avviso("Volto riconosciuto."); }
      else { $("lock-err").textContent = r.errore || "Volto non riconosciuto."; }
    });
  };

  // ── Nucleo 3D olografico (three.js da /lib/three.min.js, che è un modulo ES: lo carica holodesk.html) ─────
  function avvia3D() {
    if (threeObj) return;
    if (!window.THREE) { window.addEventListener("three-pronto", avvia3D, { once: true }); return; }
    var wrap = $("holo3d-wrap");
    var w = wrap.clientWidth || 320, h = wrap.clientHeight || 240;
    var renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    renderer.setSize(w, h);
    wrap.innerHTML = "";
    wrap.appendChild(renderer.domElement);
    var scene = new THREE.Scene();
    var camera = new THREE.PerspectiveCamera(42, w / h, 0.1, 50);
    camera.position.z = 4.2;
    var group = new THREE.Group();
    var core = new THREE.Mesh(
      new THREE.IcosahedronGeometry(0.75, 1),
      new THREE.MeshBasicMaterial({ color: 0x35c8ff, wireframe: true, transparent: true, opacity: 0.78 })
    );
    var ring1 = new THREE.Mesh(
      new THREE.TorusGeometry(1.15, 0.025, 8, 64),
      new THREE.MeshBasicMaterial({ color: 0xffb341, transparent: true, opacity: 0.85 })
    );
    var ring2 = new THREE.Mesh(
      new THREE.TorusGeometry(1.42, 0.016, 8, 64),
      new THREE.MeshBasicMaterial({ color: 0x35c8ff, transparent: true, opacity: 0.5 })
    );
    ring2.rotation.x = Math.PI / 2.6;
    group.add(core, ring1, ring2);
    scene.add(group);
    threeObj = { group: group, renderer: renderer, camera: camera };

    var rotDrag = false, lx = 0, ly = 0;
    renderer.domElement.addEventListener("pointerdown", function (e) { rotDrag = true; lx = e.clientX; ly = e.clientY; });
    window.addEventListener("pointerup", function () { rotDrag = false; });
    window.addEventListener("pointermove", function (e) {
      if (!rotDrag) return;
      group.rotation.y += (e.clientX - lx) * 0.01;
      group.rotation.x += (e.clientY - ly) * 0.01;
      lx = e.clientX; ly = e.clientY;
      segnaTutorial("3d");
    });

    function loop() {
      requestAnimationFrame(loop);
      if (!rotDrag) {
        group.rotation.y += stato && stato.turbo ? 0.025 : 0.008;
        ring1.rotation.x += 0.012;
        ring2.rotation.z -= 0.009;
      }
      var nw = wrap.clientWidth || 320, nh = wrap.clientHeight || 240;
      if (renderer.domElement.width !== nw || renderer.domElement.height !== nh) {
        renderer.setSize(nw, nh);
        camera.aspect = nw / nh;
        camera.updateProjectionMatrix();
      }
      renderer.render(scene, camera);
    }
    loop();
  }

  // ── Browser File & Cartelle PC con Drag&Drop + Pinch-Zoom icone ───────────
  var dirCorrente = "desktop";
  var dirPadre = "";
  var dimIcona = 86;
  var fileDrag = null;

  function caricaFile(percorso) {
    var target = percorso || dirCorrente || "desktop";
    getJson("/api/holodesk/file?percorso=" + encodeURIComponent(target)).then(function (d) {
      if (!d || !d.ok) { avviso((d && d.errore) || "Impossibile leggere la cartella."); return; }
      dirCorrente = d.corrente;
      dirPadre = d.padre || "";
      $("file-path").textContent = dirCorrente;
      var gr = $("file-griglia");
      gr.style.setProperty("--dim-icona", dimIcona + "px");
      gr.innerHTML = (d.voci || []).map(function (v) {
        var ic = v.cartella ? "📁" : (v.estensione === ".png" || v.estensione === ".jpg" ? "🖼️" :
          (v.estensione === ".mp4" || v.estensione === ".mkv" ? "🎬" :
          (v.estensione === ".pdf" || v.estensione === ".txt" ? "📄" : "📦")));
        return '<div class="file-voce" data-path="' + v.percorso.replace(/"/g, "&quot;") +
          '" data-dir="' + (v.cartella ? "1" : "0") + '" title="' + v.nome.replace(/"/g, "&quot;") + '">' +
          '<span class="ic">' + ic + '</span><span>' + v.nome.replace(/</g, "&lt;") + '</span></div>';
      }).join("") || '<div style="color:var(--tenue);font-size:12px">Cartella vuota.</div>';

      gr.querySelectorAll(".file-voce").forEach(function (el) {
        var p = el.getAttribute("data-path");
        var eDir = el.getAttribute("data-dir") === "1";
        function apri() {
          if (eDir) caricaFile(p);
          else post("/api/holodesk/file/azione", { azione: "apri", percorso: p }).then(function (r) {
            avviso(r.ok ? "Apro " + el.title + "…" : (r.errore || "Errore apertura"));
          });
        }
        // tocco (dita vere dalle mani) = apri subito, come su un tablet; col mouse resta il doppio clic
        el.addEventListener("click", function (ev) {
          if (fileTrascinato) { fileTrascinato = false; return; }
          if (ev.pointerType === "touch" || ev.pointerType === "pen") apri();
        });
        el.ondblclick = apri;
        el.addEventListener("pointerdown", function (ev) {
          if (ev.button !== 0 && ev.pointerType === "mouse") return;
          fileDrag = { p: p, x: ev.clientX, y: ev.clientY, el: el, via: false, id: ev.pointerId };
        });
      });
    });
  }
  // trascinare un file su una cartella lo sposta (dito o mouse): parte oltre 14 px, con un'anteprima che segue
  var fileTrascinato = false, fantasma = null;
  window.addEventListener("pointermove", function (ev) {
    if (!fileDrag || ev.pointerId !== fileDrag.id || pinch) return;
    if (!fileDrag.via && Math.hypot(ev.clientX - fileDrag.x, ev.clientY - fileDrag.y) < 14) return;
    if (!fileDrag.via) {
      fileDrag.via = true;
      fantasma = fileDrag.el.cloneNode(true);
      fantasma.className = "file-voce file-fantasma";
      document.body.appendChild(fantasma);
    }
    fantasma.style.left = (ev.clientX - 40) + "px";
    fantasma.style.top = (ev.clientY - 40) + "px";
    document.querySelectorAll(".file-voce.drop-attivo").forEach(function (x) { x.classList.remove("drop-attivo"); });
    var dest = cartellaVicina(ev.clientX, ev.clientY, fileDrag.el);
    if (dest) { dest.classList.add("drop-attivo"); fileDrag.dest = dest; fileDrag.destT = Date.now(); }
  });
  // la cartella sotto il dito o la più vicina entro 40 px (le mani non sono precise come un mouse)
  function cartellaVicina(x, y, origine) {
    var migliore = null, dmin = 41;
    document.querySelectorAll('#file-griglia .file-voce[data-dir="1"]').forEach(function (c) {
      if (c === origine) return;
      var r = c.getBoundingClientRect();
      var dx = Math.max(r.left - x, 0, x - r.right), dy = Math.max(r.top - y, 0, y - r.bottom);
      var d = Math.hypot(dx, dy);
      if (d < dmin) { dmin = d; migliore = c; }
    });
    return migliore;
  }
  function fineFile(ev) {
    if (!fileDrag || ev.pointerId !== fileDrag.id) return;
    var fd = fileDrag;
    fileDrag = null;
    if (!fd.via) return;
    fileTrascinato = true;
    setTimeout(function () { fileTrascinato = false; }, 400);
    if (fantasma) { fantasma.remove(); fantasma = null; }
    document.querySelectorAll(".file-voce.drop-attivo").forEach(function (x) { x.classList.remove("drop-attivo"); });
    // aprendo le dita la mano scivola: vale la cartella evidenziata nell'ultimo mezzo secondo
    var dest = cartellaVicina(ev.clientX, ev.clientY, fd.el) ||
               (fd.dest && Date.now() - fd.destT < 600 ? fd.dest : null);
    if (!dest || dest === fd.el) return;
    var dp = dest.getAttribute("data-path");
    post("/api/holodesk/file/azione", { azione: "sposta", origine: fd.p, destinazione: dp }).then(function (r) {
      avviso(r.ok ? "Spostato! (puoi premere ↶ Annulla)" : (r.errore || "Errore spostamento"));
      if (r.ok) { caricaFile(dirCorrente); segnaTutorial("annulla"); }
    });
  }
  window.addEventListener("pointerup", fineFile);
  window.addEventListener("pointercancel", fineFile);
  document.querySelectorAll("[data-rad]").forEach(function (b) {
    b.onclick = function () { caricaFile(b.getAttribute("data-rad")); };
  });
  $("file-su").onclick = function () { if (dirPadre) caricaFile(dirPadre); };
  $("file-z-meno").onclick = function () {
    dimIcona = Math.max(58, dimIcona - 14);
    $("file-griglia").style.setProperty("--dim-icona", dimIcona + "px");
  };
  $("file-z-piu").onclick = function () {
    dimIcona = Math.min(150, dimIcona + 14);
    $("file-griglia").style.setProperty("--dim-icona", dimIcona + "px");
  };
  $("file-griglia").addEventListener("wheel", function (ev) {
    if (!ev.ctrlKey) return;
    ev.preventDefault();
    dimIcona = Math.max(58, Math.min(150, dimIcona + (ev.deltaY < 0 ? 10 : -10)));
    $("file-griglia").style.setProperty("--dim-icona", dimIcona + "px");
  }, { passive: false });

  // dentro l'app Symbiodeck: «⟵ App» torna alla barra laterale, ⛶ schermo intero (lo fa l'app)
  if (window.parent !== window) {
    $("btn-esci-app").hidden = false;
    $("btn-schermo").hidden = false;
    $("btn-esci-app").onclick = function () { window.parent.postMessage("holodesk-esci", location.origin); };
    $("btn-schermo").onclick = function () { window.parent.postMessage("holodesk-schermo-intero", location.origin); };
  }
  // la barra dei pannelli (Start, File PC, Compiti, Note…) sta in alto sotto la barra principale; Holo Start sotto
  // tutte e due, fino in fondo
  function posizionaBarre() {
    var barra = document.querySelector(".barra-top"), dock = document.querySelector(".dock-pannelli");
    if (!barra || !dock) return;
    dock.style.top = Math.round(barra.getBoundingClientRect().bottom + 6) + "px";
    var hs = $("holo-start");
    if (hs) { hs.style.top = Math.round(dock.getBoundingClientRect().bottom + 8) + "px"; hs.style.bottom = "12px"; }
  }
  window.addEventListener("resize", posizionaBarre);
  setTimeout(posizionaBarre, 0);
  setInterval(posizionaBarre, 1500);

  window.HoloDesk = { post: post, getJson: getJson, chiave: chiave, avviso: avviso,
                      eventi: function (l) { eseguiEventiPagina(l); } };   // anche per provare la pagina a mano

  // ── Due dita vere sulla pagina (dalle due mani in pizzico): zoom di quello che c'è sotto ──────────────────
  // Il motore, sulla pagina di Holo Desk, manda due tocchi veri invece di Ctrl+rotella (che ingrandirebbe tutta la
  // pagina): pannello sotto le dita = più grande/piccolo, icone dei file e riquadri delle app = più grandi/piccoli.
  var dita = {}, pinch = null;
  function distDita() {
    var k = Object.keys(dita);
    if (k.length < 2) return 0;
    var a = dita[k[0]], b = dita[k[1]];
    return Math.hypot(a.x - b.x, a.y - b.y);
  }
  document.addEventListener("pointerdown", function (ev) {
    if (ev.pointerType !== "touch") return;
    dita[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
    if (Object.keys(dita).length === 2) {
      // bersaglio sotto il PRIMO dito: è dove punta la mano che ha pizzicato per prima (il secondo dito il motore
      // lo mette a 260 px; a metà tra i due si finiva sul pannello accanto: «sbaglia bersaglio»)
      var k = Object.keys(dita), a = dita[k[0]];
      var sotto = document.elementFromPoint(a.x, a.y) || document.body;
      var card = sotto.closest(".hpannello");
      pinch = { d0: Math.max(20, distDita()), ultimo: 1,
                tipo: sotto.closest("#hs-app-griglia") ? "app" : (sotto.closest("#file-griglia") ? "file" :
                      (card ? "pannello" : "")),
                card: card, w0: card ? card.getBoundingClientRect().width : 0,
                h0: card ? card.getBoundingClientRect().height : 0, icona0: dimIcona };
      pannelloDrag = null;                         // due dita: niente spostamento del pannello
    }
  }, true);
  document.addEventListener("pointermove", function (ev) {
    if (!dita[ev.pointerId]) return;
    dita[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
    if (!pinch || !pinch.tipo) return;
    var f = Math.max(0.4, Math.min(3, distDita() / pinch.d0));
    if (pinch.tipo === "pannello") {
      pinch.card.style.width = Math.max(220, Math.min(window.innerWidth * 0.75, pinch.w0 * f)) + "px";
      pinch.card.style.height = Math.max(140, Math.min(window.innerHeight * 0.75, pinch.h0 * f)) + "px";
    } else if (pinch.tipo === "file") {
      dimIcona = Math.max(58, Math.min(180, Math.round(pinch.icona0 * f)));
      $("file-griglia").style.setProperty("--dim-icona", dimIcona + "px");
    } else if (pinch.tipo === "app" && window.HoloStart) {
      window.HoloStart.zoom(f / pinch.ultimo);
    }
    pinch.ultimo = f;
  }, true);
  function fineDito(ev) {
    if (!dita[ev.pointerId]) return;
    delete dita[ev.pointerId];
    if (pinch && Object.keys(dita).length < 2) {
      if (pinch.tipo === "pannello" && pinch.card) {
        var r = pinch.card.getBoundingClientRect();
        post("/api/holodesk/azione", { azione: "pannello", id: pinch.card.getAttribute("data-id"),
                                        w: r.width / window.innerWidth, h: r.height / window.innerHeight });
      }
      pinch = null;
    }
  }
  document.addEventListener("pointerup", fineDito, true);
  document.addEventListener("pointercancel", fineDito, true);

  // ── Eventi delle mani sulla pagina (DriverPagina sul PC) ───────────────────
  // clic, doppio clic, tasto destro e dita giù/muovi/su arrivano numerati col flusso SSE e si eseguono qui, sotto il
  // cerchio della mano: niente mouse vero di Windows, la zona della mano copre tutta la pagina.
  var ultimoEvento = -1;
  var CLICCABILI = "button, a, input, textarea, select, label, [data-az], [data-id], .file-voce, .hs-app, .hs-fin-testa, .hs-tasto, .pillola, .hp-testa";
  function bersaglio(x, y) {
    // mira: se sotto non c'è niente di toccabile, il più vicino entro 34 px (pulsanti piccoli)
    var el = document.elementFromPoint(x, y);
    if (el && el.closest(CLICCABILI)) return { el: el.closest(CLICCABILI), x: x, y: y };
    var migliore = null, dmin = 1e9;
    for (var r = 12; r <= 34 && !migliore; r += 11) {
      for (var k = 0; k < 8; k++) {
        var a = k * Math.PI / 4, px = x + r * Math.cos(a), py = y + r * Math.sin(a);
        var e2 = document.elementFromPoint(px, py), c = e2 && e2.closest(CLICCABILI);
        if (c) {
          var rc = c.getBoundingClientRect(), cx = rc.left + rc.width / 2, cy = rc.top + rc.height / 2;
          var dd = Math.hypot(cx - x, cy - y);
          if (dd < dmin) { dmin = dd; migliore = { el: c, x: Math.min(Math.max(x, rc.left + 4), rc.right - 4),
                                                   y: Math.min(Math.max(y, rc.top + 4), rc.bottom - 4) }; }
        }
      }
    }
    return migliore || { el: el || document.body, x: x, y: y };
  }
  function evPuntatore(tipo, el, x, y, id, tasti) {
    var ev = new PointerEvent(tipo, { bubbles: true, cancelable: true, composed: true, pointerId: 100 + id,
      pointerType: "touch", isPrimary: id === 0, clientX: x, clientY: y, button: tipo === "pointermove" ? -1 : 0,
      buttons: tasti, width: 20, height: 20, pressure: tasti ? 0.5 : 0 });
    el.dispatchEvent(ev);
  }
  function scorribile(el) {
    while (el && el !== document.body) {
      var st = getComputedStyle(el);
      if (/(auto|scroll)/.test(st.overflowY + st.overflowX) &&
          (el.scrollHeight > el.clientHeight + 2 || el.scrollWidth > el.clientWidth + 2)) return el;
      el = el.parentElement;
    }
    return null;
  }
  var ditiPagina = {};
  function listaAperta() {
    if (window.HoloStart && window.HoloStart.aperta()) {
      var v = document.querySelector(".hs-vista.mostra");
      var l = v && (v.querySelector("#hs-app-griglia, #hs-fin-griglia") || v);
      return l && l.scrollHeight > l.clientHeight + 2 ? l : (v && v.scrollHeight > v.clientHeight + 2 ? v : null);
    }
    return null;
  }
  function cursoreRange(inp, x) {
    var r = inp.getBoundingClientRect();
    var f = Math.max(0, Math.min(1, (x - r.left) / Math.max(1, r.width)));
    var min = +inp.min || 0, max = +(inp.max || 100), passo = +inp.step || 1;
    inp.value = Math.round((min + f * (max - min)) / passo) * passo;
    inp.dispatchEvent(new Event("input", { bubbles: true }));
  }
  function dito(e, x, y) {
    var id = e.id || 0, d = ditiPagina[id];
    if (e.fase === "giu") {
      var b = bersaglio(x, y);
      // su un file o una cartella il dito la sposta (non scorre la lista); altrove trascinare scorre
      var suFile = b.el.closest && b.el.closest(".file-voce");
      // la lista da scorrere: quella sotto il dito, se no quella di Holo Start aperto (o la griglia dei file)
      var sc = suFile ? null : (scorribile(b.el) || listaAperta());
      d = ditiPagina[id] = { el: b.el, x: x, y: y, x0: x, y0: y, sc: sc,
                             range: b.el.closest && b.el.closest('input[type="range"]') };
      if (d.range) cursoreRange(d.range, x);
      evPuntatore("pointerdown", d.el, x, y, id, 1);
      return;
    }
    if (!d) return;
    if (e.fase === "muovi") {
      if (d.range) cursoreRange(d.range, x);
      // il trascinamento scorre la lista sotto il dito (gli eventi finti non scorrono da soli), se non si sta
      // spostando un pannello o un file
      if (d.sc && !pannelloDrag && !pannelloResize && !(fileDrag && fileDrag.via) && !pinch && !d.range) {
        d.sc.scrollTop -= (y - d.y);
        d.sc.scrollLeft -= (x - d.x);
        if (Math.abs(y - d.y0) > 60) segnaTutorial("scorri");
      }
      d.x = x; d.y = y;
      evPuntatore("pointermove", d.el, x, y, id, 1);
      return;
    }
    var fd = fileDrag, trascinava = !!(fd && fd.via);
    evPuntatore(e.fase === "annulla" ? "pointercancel" : "pointerup", d.el, x, y, id, 0);
    if (d.range) d.range.dispatchEvent(new Event("change", { bubbles: true }));
    delete ditiPagina[id];
    // dito giù e su senza spostarsi = tocco, come su un tablet (prima la presa un po' lunga «prendeva» e su un
    // pulsante di Holo Start non succedeva niente, 2026-12-20)
    var fermo = Math.hypot(x - d.x0, y - d.y0) < 28;
    if (e.fase === "su" && fermo && !trascinava && !pinch && !Object.keys(ditiPagina).length && !d.range) {
      clicca(d.el, d.x0, d.y0);
    } else if (trascinava && e.fase === "su" && !cartellaVicina(x, y, fd.el) && !(fd.dest && Date.now() - fd.destT < 600)) {
      avviso("Per spostarla, lasciala sopra un'altra cartella.");
    }
  }
  function tocca(x, y) {
    var b = bersaglio(x, y), el = b.el;
    evPuntatore("pointerdown", el, b.x, b.y, 0, 1);
    evPuntatore("pointerup", el, b.x, b.y, 0, 0);
    clicca(el, b.x, b.y);
  }
  function clicca(el, x, y) {
    var b = { x: x, y: y };
    if (fileTrascinato) fileTrascinato = false;
    if (el.matches && el.matches('input:not([type="range"]):not([type="checkbox"]), textarea')) {
      el.focus();
      if (window.HoloDesk) post("/api/holodesk/sistema/azione", { tipo: "tastiera" });   // tastiera touch
    }
    if (el.matches && el.matches('input[type="range"]')) { cursoreRange(el, b.x); return; }
    el.dispatchEvent(new PointerEvent("click", { bubbles: true, cancelable: true, pointerType: "touch",
                                                clientX: b.x, clientY: b.y, pointerId: 100, isPrimary: true }));
    mostraTocco(b.x, b.y);
  }
  function mostraTocco(x, y) {
    var o = document.createElement("div");
    o.className = "onda-tocco";
    o.style.left = x + "px"; o.style.top = y + "px";
    document.body.appendChild(o);
    setTimeout(function () { o.remove(); }, 450);
  }
  // registro di cosa tocca davvero la pagina: va al PC ogni 1,5 s (diagnosi dei tocchi persi)
  var diag = [];
  function descrivi(el) {
    if (!el || !el.tagName) return "?";
    var s = el.tagName.toLowerCase() + (el.id ? "#" + el.id : "");
    if (typeof el.className === "string" && el.className) s += "." + el.className.trim().split(/\s+/).slice(0, 2).join(".");
    var t = (el.getAttribute && (el.getAttribute("title") || el.getAttribute("data-az"))) || "";
    return t ? s + "[" + t.slice(0, 24) + "]" : s;
  }
  setInterval(function () {
    if (diag.length) post("/api/holodesk/azione", { azione: "diag_pagina", righe: diag.splice(0, 60) });
  }, 1500);
  function eseguiEventiPagina(lista) {
    // elenco vuoto = il motore non ha ancora mandato niente: il prossimo evento è nuovo. Prima il primo gesto dopo
    // l'avvio veniva preso per vecchio e buttato via (trovato girando la clip di Holo Desk, 2026-12-25)
    if (!lista.length) { ultimoEvento = 0; return; }
    var ultimo = lista[lista.length - 1].n;
    if (ultimoEvento < 0 || ultimo < ultimoEvento) { ultimoEvento = ultimo; return; }   // pagina appena aperta
    lista.forEach(function (e) {
      if (e.n <= ultimoEvento) return;
      ultimoEvento = e.n;
      var x = e.x * window.innerWidth, y = e.y * window.innerHeight;
      if (e.t !== "dito" || e.fase !== "muovi") {
        var bb = bersaglio(x, y);
        diag.push({ n: e.n, t: e.t + (e.fase ? ":" + e.fase : ""), x: Math.round(x), y: Math.round(y),
                    el: descrivi(bb.el), vista: (window.HoloStart && window.HoloStart.aperta()) ? 1 : 0,
                    fd: fileDrag ? (fileDrag.via ? 2 : 1) : 0 });
      }
      if (e.t === "clic") tocca(x, y);
      else if (e.t === "doppio") {
        var b = bersaglio(x, y);
        b.el.dispatchEvent(new MouseEvent("dblclick", { bubbles: true, cancelable: true, clientX: b.x, clientY: b.y }));
        mostraTocco(b.x, b.y);
      } else if (e.t === "destro") {
        var b2 = bersaglio(x, y);
        b2.el.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: b2.x, clientY: b2.y, button: 2 }));
      } else if (e.t === "dito") dito(e, x, y);
      else if (e.t === "rotella") {
        var sc = scorribile(document.elementFromPoint(x, y));
        if (sc) sc.scrollTop -= e.d;
      }
    });
  }

  // ── Avvio ──────────────────────────────────────────────────────────────────
  if (params.get("tutorial") === "1") $("tutorial").classList.add("mostra");
  // Aprire la pagina NON accende la webcam (l'app riapre l'ultima scheda vista: prima la webcam partiva da sola a
  // ogni avvio di Symbiodeck). Si accende col pulsante Holo Desk, con ?avvia=1 o in demo.
  var avvio = (demo || params.get("avvia") === "1")
    ? post("/api/holodesk/azione", { azione: "avvia", demo: demo })
    : Promise.resolve();
  avvio.then(function () { return getJson("/api/holodesk/stato"); }).then(function (d) {
    applicaStato(d);
    caricaMeteo("Roma", false);
    caricaCompiti();
    caricaFile("desktop");
    avvia3D();
    if (chiave && window.EventSource) {
      var es = new EventSource("/api/holodesk/eventi?t=" + encodeURIComponent(chiave));
      es.onmessage = function (ev) {
        try { applicaStato(JSON.parse(ev.data)); } catch (_e) {}
      };
    }
  });

  // Chiudere la pagina (o l'app) spegne la webcam, se non resta acceso Touch OS (che lavora su tutto Windows)
  window.addEventListener("pagehide", function () {
    if (!stato || !stato.holodesk_attivo || stato.touch_os_attivo || !chiave || !navigator.sendBeacon) return;
    navigator.sendBeacon("/api/holodesk/azione?t=" + encodeURIComponent(chiave),
                         new Blob([JSON.stringify({ azione: "ferma_uscita" })], { type: "application/json" }));
  });
})();
