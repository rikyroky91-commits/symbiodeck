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
      el.style.top = (p.y * 100) + "%";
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

  function applicaStato(d) {
    if (!d) return;
    stato = d;
    aggiornaVideo(!!d.holodesk_attivo && !(d.webcam || {}).demo);
    $("btn-maverick").classList.toggle("si", !!d.maverick_attivo);
    $("btn-turbo").classList.toggle("si", !!(d.maverick_attivo && d.turbo));
    $("btn-holodesk").classList.toggle("si-blu", !!d.holodesk_attivo);
    $("btn-3d").classList.toggle("si-blu", !!d.modalita_3d);
    var mvr = d.mouse_vr || {};
    $("btn-mouse-vr").classList.toggle("si", !!mvr.attivo);
    $("btn-touch-os").classList.toggle("si", !!d.touch_os_attivo);
    $("btn-zoom-modo").textContent = "Zoom: " + (mvr.modalita_zoom === "finestra" ? "Finestra" : "Rotella");
    var baz = $("badge-azione-vr");
    if (mvr.azione) {
      baz.textContent = mvr.azione;
      baz.classList.add("mostra");
    } else {
      baz.classList.remove("mostra");
    }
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
    } else {
      txt.textContent = "In pausa";
    }

    applicaPannelli(d.pannelli);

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

    disegnaMani(d.mani || [], mvr.zoom_barra || null);
    if (!mvr.attivo) gestisciInterazioneMani(d.mani || []);
    else if ((d.mani || []).length >= 2 && d.mani[0].pizzico && d.mani[1].pizzico) {
      var dz = Math.hypot(d.mani[0].cursore[0] - d.mani[1].cursore[0], d.mani[0].cursore[1] - d.mani[1].cursore[1]);
      var sz = Math.max(58, Math.min(150, Math.round(dz * 220)));
      var fg = $("file-griglia");
      if (fg) fg.style.setProperty("--dim-icona", sz + "px");
      segnaTutorial("3d");
    }
  }

  // ── Disegno scheletro e cursore mani + raggio pinch-zoom 2 mani ────────────
  var CONN = [[0,1],[1,2],[2,3],[3,4],[0,5],[5,6],[6,7],[7,8],[5,9],[9,10],[10,11],[11,12],
              [9,13],[13,14],[14,15],[15,16],[13,17],[17,18],[18,19],[19,20],[0,17]];
  function disegnaMani(mani, zoomBarra) {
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
      ctx.moveTo(zoomBarra.x0 * w, zoomBarra.y0 * h);
      ctx.lineTo(zoomBarra.x1 * w, zoomBarra.y1 * h);
      ctx.stroke();
      ctx.restore();
      var mx = ((zoomBarra.x0 + zoomBarra.x1) * 0.5) * w;
      var my = ((zoomBarra.y0 + zoomBarra.y1) * 0.5) * h;
      ctx.fillStyle = "#ffb341";
      ctx.font = "700 13px Segoe UI, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText((zoomBarra.modo === "finestra" ? "FINESTRA " : "ZOOM ") + Math.round(zoomBarra.dist * 100) + "%", mx, my - 12);
    }
    mani.forEach(function (m) {
      var pts = m.punti || [];
      if (pts.length < 21) return;
      ctx.strokeStyle = m.pizzico ? "#ffb341" : (m.pinch_medio ? "#3ddc97" : "rgba(53,200,255,0.85)");
      ctx.lineWidth = 2;
      CONN.forEach(function (ab) {
        ctx.beginPath();
        ctx.moveTo(pts[ab[0]][0] * w, pts[ab[0]][1] * h);
        ctx.lineTo(pts[ab[1]][0] * w, pts[ab[1]][1] * h);
        ctx.stroke();
      });
      var cur = m.cursore || [0.5, 0.5];
      ctx.beginPath();
      ctx.arc(cur[0] * w, cur[1] * h, m.pizzico ? 15 : 10, 0, Math.PI * 2);
      ctx.fillStyle = m.pizzico ? "rgba(255,179,65,0.35)" : (m.pinch_medio ? "rgba(61,220,151,0.32)" : "rgba(53,200,255,0.22)");
      ctx.fill();
      ctx.strokeStyle = m.pizzico ? "#ffb341" : (m.pinch_medio ? "#3ddc97" : "#35c8ff");
      ctx.lineWidth = 2.5;
      ctx.stroke();
      if (m.gesto && m.gesto !== "neutro") {
        ctx.fillStyle = "#f4f4f5";
        ctx.font = "600 11px Segoe UI, sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(m.gesto.replace("_", " "), cur[0] * w, cur[1] * h + 28);
      }
    });
  }

  function gestisciInterazioneMani(mani) {
    if (!mani.length) {
      if (gestoDragAttivo) {
        gestoDragAttivo = false;
        if (gestoPanelId) {
          var pEl = $("hp-" + gestoPanelId);
          if (pEl) pEl.classList.remove("attivo");
          post("/api/holodesk/azione", { azione: "in_mano", id: "" });
        }
        gestoPanelId = "";
      }
      return;
    }
    var m0 = mani[0];
    var cx = m0.cursore[0], cy = m0.cursore[1];
    if (m0.pizzico && !gestoDragAttivo && stato && stato.pannelli) {
      var keys = Object.keys(stato.pannelli);
      for (var i = 0; i < keys.length; i++) {
        var p = stato.pannelli[keys[i]];
        if (!p.aperto) continue;
        if (cx >= p.x && cx <= p.x + p.w && cy >= p.y && cy <= p.y + p.h) {
          gestoDragAttivo = true;
          gestoPanelId = p.id;
          gestoOffset = { x: cx - p.x, y: cy - p.y };
          $("hp-" + p.id).classList.add("attivo");
          post("/api/holodesk/azione", { azione: "in_mano", id: p.id });
          segnaTutorial("sposta");
          break;
        }
      }
    } else if (m0.pizzico && gestoDragAttivo && gestoPanelId) {
      var nx = Math.max(0, Math.min(0.85, cx - gestoOffset.x));
      var ny = Math.max(0.08, Math.min(0.85, cy - gestoOffset.y));
      var el = $("hp-" + gestoPanelId);
      if (el) { el.style.left = (nx * 100) + "%"; el.style.top = (ny * 100) + "%"; }
      post("/api/holodesk/azione", { azione: "pannello", id: gestoPanelId, x: nx, y: ny });
    } else if (!m0.pizzico && gestoDragAttivo) {
      gestoDragAttivo = false;
      if (gestoPanelId) {
        var el2 = $("hp-" + gestoPanelId);
        if (el2) el2.classList.remove("attivo");
      }
      gestoPanelId = "";
      post("/api/holodesk/azione", { azione: "in_mano", id: "" });
    }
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
  document.querySelectorAll(".hp-testa").forEach(function (t) {
    t.addEventListener("pointerdown", function (ev) {
      if (ev.target.closest("button")) return;
      var card = t.closest(".hpannello");
      var id = card.getAttribute("data-id");
      var r = card.getBoundingClientRect();
      pannelloDrag = { id: id, dx: ev.clientX - r.left, dy: ev.clientY - r.top };
      card.classList.add("attivo");
      t.setPointerCapture(ev.pointerId);
    });
  });
  document.querySelectorAll(".hp-resize").forEach(function (rh) {
    rh.addEventListener("pointerdown", function (ev) {
      ev.stopPropagation();
      var id = rh.getAttribute("data-resize");
      var card = $("hp-" + id);
      var r = card.getBoundingClientRect();
      pannelloResize = { id: id, sx: ev.clientX, sy: ev.clientY, sw: r.width, sh: r.height };
      rh.setPointerCapture(ev.pointerId);
    });
  });
  window.addEventListener("pointermove", function (ev) {
    if (pannelloDrag) {
      var nx = Math.max(0, Math.min(0.9, (ev.clientX - pannelloDrag.dx) / window.innerWidth));
      var ny = Math.max(0.06, Math.min(0.88, (ev.clientY - pannelloDrag.dy) / window.innerHeight));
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
    var prox = (stato && stato.mouse_vr && stato.mouse_vr.modalita_zoom === "finestra") ? "zoom" : "finestra";
    post("/api/holodesk/azione", { azione: "mouse_zoom_modo", modo: prox });
  };
  $("btn-calibra").onclick = function () {
    post("/api/holodesk/azione", { azione: "calibra", secondi: 5 }).then(function (r) {
      if (!r.ok) { avviso(r.errore || "Calibrazione non partita."); return; }
      avviso("Calibrazione: per 5 secondi muovi la mano fino agli angoli che vuoi raggiungere.");
      var giro = setInterval(function () {
        getJson("/api/holodesk/stato").then(function (d) {
          var c = d.calibrazione || {};
          if (c.in_corso) { avviso("Calibrazione: ancora " + Math.ceil(c.secondi_rimasti) + " s…"); return; }
          clearInterval(giro);
          var u = c.ultima || {};
          avviso(u.ok ? "Fatto: quella zona ora copre tutto lo schermo." : (u.errore || "Calibrazione non riuscita."));
        });
      }, 1000);
    });
  };
  $("btn-sfondo").onclick = function () {
    $("video-cam").classList.toggle("oscura");
  };
  $("btn-facelock").onclick = function () {
    var fl = (stato && stato.facelock) || {};
    post("/api/facelock/abilita", { attivo: !fl.abilitato }).then(function (r) {
      if (!r.ok) avviso(r.errore || "Configura prima un PIN in Moduli & Tutorial.");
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
          c.titolo + '</b><br><span style="font-size:11px;color:#35c8ff">' + c.stato + ' · ' + c.agente + '</span></div>';
      }).join("");
    });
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
  var fileDrag = "";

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
        return '<div class="file-voce" draggable="true" data-path="' + v.percorso.replace(/"/g, "&quot;") +
          '" data-dir="' + (v.cartella ? "1" : "0") + '" title="' + v.nome.replace(/"/g, "&quot;") + '">' +
          '<span class="ic">' + ic + '</span><span>' + v.nome.replace(/</g, "&lt;") + '</span></div>';
      }).join("") || '<div style="color:var(--tenue);font-size:12px">Cartella vuota.</div>';

      gr.querySelectorAll(".file-voce").forEach(function (el) {
        var p = el.getAttribute("data-path");
        var eDir = el.getAttribute("data-dir") === "1";
        el.ondblclick = function () {
          if (eDir) caricaFile(p);
          else post("/api/holodesk/file/azione", { azione: "apri", percorso: p }).then(function (r) {
            if (!r.ok) avviso(r.errore || "Errore apertura");
          });
        };
        el.addEventListener("dragstart", function (ev) {
          fileDrag = p;
          ev.dataTransfer.setData("text/plain", p);
        });
        if (eDir) {
          el.addEventListener("dragover", function (ev) { ev.preventDefault(); el.classList.add("drop-attivo"); });
          el.addEventListener("dragleave", function () { el.classList.remove("drop-attivo"); });
          el.addEventListener("drop", function (ev) {
            ev.preventDefault();
            el.classList.remove("drop-attivo");
            var src = fileDrag || ev.dataTransfer.getData("text/plain");
            if (!src || src === p) return;
            post("/api/holodesk/file/azione", { azione: "sposta", origine: src, destinazione: p }).then(function (r) {
              avviso(r.ok ? "Spostato! (puoi premere ↶ Annulla)" : (r.errore || "Errore spostamento"));
              if (r.ok) { caricaFile(dirCorrente); segnaTutorial("annulla"); }
            });
          });
        }
      });
    });
  }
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
                         new Blob([JSON.stringify({ azione: "ferma" })], { type: "application/json" }));
  });
})();
