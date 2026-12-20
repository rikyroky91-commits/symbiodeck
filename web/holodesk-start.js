// Holo Start: il sistema operativo dentro Holo Desk, a riquadri grandi per le mani e il tocco (2026-12-19:
// «replica tutte le funzioni del sistema operativo in modo che sia facilitato con le gesture e il touch»).
// Tre viste a tutto schermo: App (quelle di Start, con le icone vere), Finestre (davanti, riduci, ingrandisci,
// metà sinistra/destra, chiudi) e Rapide (volume, tema, multimedia, tasti di Windows, Impostazioni, energia).
// Si apre col menu a V (Start, Finestre, Impostazioni) o col pulsante ⊞ della barra in basso.
(function () {
  "use strict";
  var H = window.HoloDesk;               // post, getJson, chiave, avviso (da holodesk.js)
  if (!H) return;
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }

  var vista = "";
  var app = null, filtro = "", lettera = "";
  var usate = {};
  try { usate = JSON.parse(localStorage.getItem("holostart-usate") || "{}") || {}; } catch (e) { usate = {}; }
  var giroFinestre = null, chiudiArmato = {}, energiaArmata = "";
  var dimRiquadro = 116;

  function sistema(corpo) { return H.post("/api/holodesk/sistema/azione", corpo); }
  function icona(param) {
    return "/api/holodesk/sistema/icona?" + param + "&t=" + encodeURIComponent(H.chiave);
  }
  function chiudi() { H.post("/api/holodesk/azione", { azione: "vista", vista: "" }); mostra(""); }
  function vai(v) { H.post("/api/holodesk/azione", { azione: "vista", vista: v }); mostra(v); }

  // ── App ──────────────────────────────────────────────────────────────────
  function riquadroApp(a) {
    var iniziale = esc((a.nome || "?").charAt(0).toUpperCase());
    return '<button class="hs-app" data-id="' + esc(a.id) + '" title="' + esc(a.nome) + '">' +
      '<span class="hs-ic"><img loading="lazy" alt="" src="' + icona("app=" + encodeURIComponent(a.id)) +
      '" onerror="this.parentNode.classList.add(\'senza\');this.remove()"><i>' + iniziale + '</i></span>' +
      '<span class="hs-nome">' + esc(a.nome) + '</span></button>';
  }
  function disegnaApp() {
    var gr = $("hs-app-griglia");
    if (!app) { gr.innerHTML = '<div class="hs-vuoto">Carico le app…</div>'; return; }
    var f = filtro.toLowerCase();
    var lista = app.filter(function (a) {
      var n = a.nome.toLowerCase();
      if (f && n.indexOf(f) < 0) return false;
      if (lettera) {
        var c = n.charAt(0);
        if (lettera === "#") return !/[a-z]/.test(c);
        return c === lettera.toLowerCase();
      }
      return true;
    });
    var html = "";
    if (!f && !lettera) {
      var top = app.filter(function (a) { return usate[a.id]; })
        .sort(function (x, y) { return usate[y.id] - usate[x.id]; }).slice(0, 8);
      if (top.length) html += '<div class="hs-sez">Usate spesso</div><div class="hs-riga">' +
        top.map(riquadroApp).join("") + "</div>" + '<div class="hs-sez">Tutte le app</div>';
    }
    html += '<div class="hs-riga">' + (lista.map(riquadroApp).join("") ||
      '<div class="hs-vuoto">Nessuna app.</div>') + "</div>";
    gr.innerHTML = html;
    gr.style.setProperty("--dim-riquadro", dimRiquadro + "px");
  }
  function caricaApp() {
    if (app) { disegnaApp(); return; }
    disegnaApp();
    H.getJson("/api/holodesk/sistema/app").then(function (d) { app = (d && d.app) || []; disegnaApp(); });
  }
  $("hs-app-griglia").addEventListener("click", function (ev) {
    var b = ev.target.closest(".hs-app");
    if (!b) return;
    var id = b.getAttribute("data-id");
    usate[id] = (usate[id] || 0) + 1;
    try { localStorage.setItem("holostart-usate", JSON.stringify(usate)); } catch (e) { /* niente memoria */ }
    b.classList.add("parte");
    sistema({ tipo: "app", id: id }).then(function (r) {
      H.avviso(r && r.ok ? "Avvio " + b.title + "…" : "Non riesco ad avviare " + b.title);
      if (r && r.ok) setTimeout(chiudi, 350);
    });
  });
  (function () {
    var lett = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("");
    $("hs-lettere").innerHTML = '<button data-l="" class="si">Tutte</button>' +
      lett.map(function (l) { return '<button data-l="' + l + '">' + l + "</button>"; }).join("");
    $("hs-lettere").addEventListener("click", function (ev) {
      var b = ev.target.closest("button");
      if (!b) return;
      lettera = b.getAttribute("data-l");
      Array.prototype.forEach.call($("hs-lettere").children, function (x) { x.classList.toggle("si", x === b); });
      disegnaApp();
    });
    $("hs-cerca").addEventListener("input", function () { filtro = this.value.trim(); disegnaApp(); });
  })();

  // ── Finestre ─────────────────────────────────────────────────────────────
  function disegnaFinestre(lista) {
    var gr = $("hs-fin-griglia");
    if (!lista.length) { gr.innerHTML = '<div class="hs-vuoto">Nessuna finestra aperta.</div>'; return; }
    gr.innerHTML = lista.map(function (f) {
      var stato = f.attiva ? "in primo piano" : (f.minimizzata ? "ridotta" : (f.massimizzata ? "a tutto schermo" : "aperta"));
      var armata = chiudiArmato[f.hwnd] && Date.now() - chiudiArmato[f.hwnd] < 3000;
      return '<div class="hs-fin' + (f.attiva ? " attiva" : "") + '" data-hwnd="' + f.hwnd + '">' +
        '<button class="hs-fin-testa" data-az="davanti">' +
        '<span class="hs-ic"><img alt="" src="' + icona("hwnd=" + f.hwnd) + '" onerror="this.parentNode.classList.add(\'senza\');this.remove()"><i>' +
        esc((f.processo || "?").charAt(0).toUpperCase()) + '</i></span>' +
        '<span class="hs-fin-txt"><b>' + esc(f.titolo) + '</b><small>' + esc(f.processo.replace(/\.exe$/i, "")) +
        " · " + stato + '</small></span></button>' +
        '<div class="hs-fin-az">' +
        '<button data-az="riduci" title="Riduci">▁</button>' +
        '<button data-az="' + (f.massimizzata ? "ripristina" : "massimizza") + '" title="' +
        (f.massimizzata ? "Ripristina" : "Ingrandisci") + '">' + (f.massimizzata ? "❐" : "▢") + '</button>' +
        '<button data-az="sinistra" title="Metà sinistra">◧</button>' +
        '<button data-az="destra" title="Metà destra">◨</button>' +
        '<button data-az="chiudi" class="' + (armata ? "armata" : "") + '" title="Chiudi">' +
        (armata ? "Sicuro?" : "✕") + '</button></div></div>';
    }).join("");
  }
  function caricaFinestre() {
    H.getJson("/api/holodesk/sistema/finestre").then(function (d) { disegnaFinestre((d && d.finestre) || []); });
  }
  $("hs-fin-griglia").addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-az]");
    if (!b) return;
    var card = b.closest(".hs-fin");
    var hwnd = +card.getAttribute("data-hwnd");
    var az = b.getAttribute("data-az");
    if (az === "chiudi" && !(chiudiArmato[hwnd] && Date.now() - chiudiArmato[hwnd] < 3000)) {
      chiudiArmato[hwnd] = Date.now();            // chiudere chiede un secondo tocco (può perdere lavoro)
      b.textContent = "Sicuro?"; b.classList.add("armata");
      return;
    }
    delete chiudiArmato[hwnd];
    sistema({ tipo: "finestra", hwnd: hwnd, azione: az }).then(function (r) {
      if (!r || !r.ok) H.avviso("La finestra non ha risposto.");
      if (az === "davanti" || az === "massimizza" || az === "sinistra" || az === "destra") chiudi();
      else setTimeout(caricaFinestre, 300);
    });
  });

  // ── Rapide ───────────────────────────────────────────────────────────────
  function applicaRapide(d) {
    var v = (d && d.volume) || {};
    if (v.livello != null) {
      $("hs-vol").value = v.livello;
      $("hs-vol-val").textContent = v.livello + "%";
    }
    $("hs-muto").classList.toggle("si", !!v.muto);
    $("hs-muto").textContent = v.muto ? "🔇 Muto" : "🔊 Audio";
    if (d && d.tema_scuro != null) {
      $("hs-tema").classList.toggle("si", !!d.tema_scuro);
      $("hs-tema").textContent = d.tema_scuro ? "🌙 Tema scuro" : "☀️ Tema chiaro";
    }
  }
  function caricaRapide() { H.getJson("/api/holodesk/sistema/rapide").then(applicaRapide); }
  var volTimer = null;
  $("hs-vol").addEventListener("input", function () {
    var lv = +this.value;
    $("hs-vol-val").textContent = lv + "%";
    clearTimeout(volTimer);
    volTimer = setTimeout(function () { sistema({ tipo: "volume", livello: lv }); }, 60);
  });
  function passoVolume(d) {
    var lv = Math.max(0, Math.min(100, (+$("hs-vol").value) + d));
    $("hs-vol").value = lv;
    sistema({ tipo: "volume", livello: lv }).then(applicaRapide);
  }
  $("hs-vol-meno").onclick = function () { passoVolume(-10); };
  $("hs-vol-piu").onclick = function () { passoVolume(10); };
  $("hs-muto").onclick = function () {
    sistema({ tipo: "volume", muto: !$("hs-muto").classList.contains("si") }).then(applicaRapide);
  };
  $("hs-tema").onclick = function () {
    sistema({ tipo: "tema", scuro: !$("hs-tema").classList.contains("si") }).then(applicaRapide);
  };
  $("hs-rapide").addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-tasto],[data-imp],[data-energia],[data-tastiera]");
    if (!b) return;
    if (b.hasAttribute("data-tasto")) {
      sistema({ tipo: "tasto", nome: b.getAttribute("data-tasto") });
    } else if (b.hasAttribute("data-tastiera")) {
      sistema({ tipo: "tastiera" });
    } else if (b.hasAttribute("data-imp")) {
      sistema({ tipo: "impostazioni", pagina: b.getAttribute("data-imp") });
      chiudi();
    } else {
      var az = b.getAttribute("data-energia");
      var serve = az === "riavvia" || az === "spegni";
      if (serve && energiaArmata !== az) {          // riavvia e spegni: secondo tocco entro 4 s
        energiaArmata = az;
        b.classList.add("armata");
        var testo = b.textContent;
        b.textContent = "Tocca di nuovo";
        setTimeout(function () { energiaArmata = ""; b.classList.remove("armata"); b.textContent = testo; }, 4000);
        return;
      }
      energiaArmata = "";
      sistema({ tipo: "energia", azione: az, conferma: serve });
    }
    b.classList.add("premuto");
    setTimeout(function () { b.classList.remove("premuto"); }, 250);
  });

  // ── viste ────────────────────────────────────────────────────────────────
  function mostra(v) {
    if (v === vista) return;
    vista = v;
    var el = $("holo-start");
    el.classList.toggle("mostra", !!v);
    // sotto le due barre in alto (la barra principale può andare su più righe)
    var dock = document.querySelector(".dock-pannelli");
    if (dock) { el.style.top = Math.round(dock.getBoundingClientRect().bottom + 8) + "px"; el.style.bottom = "12px"; }
    Array.prototype.forEach.call(document.querySelectorAll("[data-hs-vista]"), function (b) {
      b.classList.toggle("si", b.getAttribute("data-hs-vista") === v);
    });
    Array.prototype.forEach.call(document.querySelectorAll(".hs-vista"), function (s) {
      s.classList.toggle("mostra", s.id === "hs-v-" + v);
    });
    clearInterval(giroFinestre);
    if (v === "app") caricaApp();
    if (v === "finestre") { caricaFinestre(); giroFinestre = setInterval(caricaFinestre, 2000); }
    if (v === "rapide") caricaRapide();
  }
  Array.prototype.forEach.call(document.querySelectorAll("[data-hs-vista]"), function (b) {
    b.onclick = function () { vai(b.getAttribute("data-hs-vista")); };
  });
  $("hs-chiudi").onclick = chiudi;
  Array.prototype.forEach.call(document.querySelectorAll("[data-apri-vista]"), function (b) {
    b.onclick = function () {
      var v = b.getAttribute("data-apri-vista");
      vai(vista === v ? "" : v);
    };
  });

  // pinch a due dita sulla griglia delle app: riquadri più grandi o più piccoli
  window.HoloStart = {
    applica: function (d) { if (d && typeof d.vista === "string") mostra(d.vista); },
    zoom: function (fattore) {
      dimRiquadro = Math.max(84, Math.min(220, Math.round(dimRiquadro * fattore)));
      $("hs-app-griglia").style.setProperty("--dim-riquadro", dimRiquadro + "px");
    },
    aperta: function () { return !!vista; }
  };
})();
