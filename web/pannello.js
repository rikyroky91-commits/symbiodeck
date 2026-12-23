/* Pannello PC: dati in streaming (Server-Sent Events) e comandi verso il server sul PC.
   JavaScript semplice, compatibile con il WebView 88 dello SHIELD Tablet. */
(function () {
  "use strict";

  var parametri = new URLSearchParams(location.search);
  var token = parametri.get("t") || localStorage.getItem("token") || "";
  if (parametri.get("t")) { try { localStorage.setItem("token", token); } catch (e) {} }
  var nativo = window.Pannello || null;  // interfaccia dell'app Android, se c'è

  var $ = function (id) { return document.getElementById(id); };
  var CIRC = 314.16;
  var STORIA = 120;
  var storia = { fps: [], cpu: [], gpu: [] };
  var config = { app: [], scorciatoie: [] };
  var modifica = false;

  function api(percorso, corpo) {
    var opz = { headers: { "X-Token": token } };
    if (corpo !== undefined) {
      opz.method = "POST";
      opz.headers["Content-Type"] = "application/json";
      opz.body = JSON.stringify(corpo);
    }
    return fetch(percorso, opz).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok) throw new Error(j.errore || ("errore " + r.status));
        return j;
      });
    });
  }

  // ------------------------------------------------------------ proposte dalle abitudini (server/abitudini.py)
  // "Lo fai spesso: Steam + luci. Aggiungo un pulsante?" Una alla volta, al massimo ogni 10 minuti.
  var proposta = null, ultimaProposta = 0;
  function guardaAbitudini() {
    if (proposta || Date.now() - ultimaProposta < 600000) return;
    api("/api/abitudini").then(function (d) {
      var p = (d.proposte || [])[0];
      if (!p || proposta) return;
      proposta = p;
      ultimaProposta = Date.now();
      $("proposta-testo").textContent = "Lo fai spesso (" + p.giorni + " giorni): " + p.passi.join(" → ") + ". Un pulsante?";
      $("proposta").classList.remove("nascosto");
    }).catch(function () {});
  }
  function chiudiProposta() { proposta = null; $("proposta").classList.add("nascosto"); }
  $("proposta-si").onclick = function () {
    var p = proposta;
    chiudiProposta();
    api("/api/abitudini/accetta", { testo: p.testo, nome: p.nome }).then(function () {
      avviso("Aggiunto: " + p.nome); caricaConfig();
    }, function (e) { avviso(e.message); });
  };
  $("proposta-no").onclick = function () {
    var p = proposta;
    chiudiProposta();
    api("/api/abitudini/rifiuta", { testo: p.testo }).catch(function () {});
  };
  setTimeout(guardaAbitudini, 20000);
  setInterval(guardaAbitudini, 120000);

  function avviso(testo) {
    var a = $("avviso");
    a.textContent = testo;
    a.classList.remove("nascosto");
    clearTimeout(avviso.t);
    avviso.t = setTimeout(function () { a.classList.add("nascosto"); }, 3500);
  }

  // ------------------------------------------------------------ orologio
  var GIORNI = ["domenica", "lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato"];
  var MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"];
  function orologio() {
    var d = new Date();
    $("ora").textContent = ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
    $("data").textContent = GIORNI[d.getDay()] + " " + d.getDate() + " " + MESI[d.getMonth()];
  }
  orologio();
  setInterval(orologio, 10000);

  // ------------------------------------------------------------ metriche
  function testo(id, v) { var e = $(id); if (e.textContent !== v) e.textContent = v; }
  function num(v, cifre) { return v === null || v === undefined ? "—" : (cifre ? v.toFixed(cifre) : String(Math.round(v))); }
  function classeTemp(id, t, caldo, rovente) {
    var e = $(id);
    e.className = "num" + (t === null || t === undefined ? "" : t >= rovente ? " rovente" : t >= caldo ? " caldo" : " fresco");
  }
  function anello(id, p) {
    var v = p === null || p === undefined ? 0 : Math.max(0, Math.min(100, p));
    $(id).style.strokeDashoffset = (CIRC * (1 - v / 100)).toFixed(1);
  }
  function aggiungi(serie, v) {
    serie.push(v === undefined ? null : v);
    if (serie.length > STORIA) serie.shift();
  }

  // gesti davanti al tablet (server/gesti.py): quello che ha fatto qualcosa si vede in basso per un attimo
  var gestoVisto = null;
  function gestoDati(g) {
    if (gestoVisto === null) { gestoVisto = g ? g.t : 0; return; }   // al primo dato: niente avvisi vecchi
    if (!g || g.t === gestoVisto) return;
    gestoVisto = g.t;
    avviso(g.etichetta || g.nome);
  }

  // vista di gioco: FPS in grande e le scorciatoie di quel gioco; finita la partita torna il pannello di sempre.
  // Un tocco sulla scheda FPS passa da una vista all'altra fino alla fine della partita.
  var gioco = null, vistaChiusa = false;
  function giocoDati(g) {
    var prima = gioco ? gioco.processo + "|" + gioco.profilo : "", dopo = g ? g.processo + "|" + g.profilo : "";
    gioco = g || null;
    if (!g) vistaChiusa = false;
    if (prima !== dopo) aggiornaVista();
  }
  function vistaGioco() { return !!gioco && !vistaChiusa && !modifica && config.tablet_gioco !== false; }
  function aggiornaVista() {
    document.body.classList.toggle("in-gioco", vistaGioco());
    costruisci();
  }
  function profiloAttivo() {
    if (!vistaGioco() || !gioco.profilo) return null;
    return (config.profili_gioco || []).filter(function (p) { return p.id === gioco.profilo && p.scorciatoie.length; })[0] || null;
  }
  document.querySelector(".scheda.fps").onclick = function () {
    if (!gioco || modifica || config.tablet_gioco === false) return;
    vistaChiusa = !vistaChiusa;
    aggiornaVista();
  };

  var paginaVista = "", jarvisChiuso = null;
  // jarvis.js chiede di riaprire Jarvis: passa dal pannello, perché Jarvis chiuso non risponde
  window.addEventListener("riapri-jarvis", function () {
    api("/api/azione", { tipo: "jarvis", azione: "riapri" }).then(function () {
      avviso("Riapro Jarvis sul PC: pochi secondi…");
    }, function (e) { avviso("Jarvis: " + e.message); });
  });
  function mostra(d) {
    if (d) gestoDati(d.gesto);
    if (d && d.sentinella) sentinellaDati(d.sentinella);
    if (d && d.portal) portalDati(d.portal);
    // Jarvis chiuso dal menu sul PC: Jarvis (jarvis.js) mostra «Riapri Jarvis» invece di restare su «PC ✕»
    if (d && d.jarvis_chiuso !== undefined && d.jarvis_chiuso !== jarvisChiuso) {
      jarvisChiuso = d.jarvis_chiuso;
      window.dispatchEvent(new CustomEvent("jarvis-chiuso", { detail: !!jarvisChiuso }));
    }
    if (d && d.config && config.versione && d.config !== config.versione) caricaConfig();  // cambiata dal companion
    // pannello aggiornato sul PC: la pagina si ricarica da sola (prima restava quella vecchia fino a un errore di rete)
    if (d && d.pagina) {
      if (!paginaVista) paginaVista = d.pagina;
      else if (d.pagina !== paginaVista) { paginaVista = d.pagina; location.reload(); }
    }
    if (d && d.gioco !== undefined) giocoDati(d.gioco);
    if (!d || !d.cpu) return;
    var c = d.cpu, g = d.gpu, r = d.ram, f = d.fps;
    testo("cpu-carico", num(c.carico));
    anello("cpu-anello", c.carico);
    testo("cpu-temp", c.temp === null ? "—" : num(c.temp) + "°");
    classeTemp("cpu-temp", c.temp, 75, 88);
    testo("cpu-watt", c.watt === null ? "—" : num(c.watt) + " W");
    testo("cpu-clock", c.clock ? (c.clock / 1000).toFixed(2) + " GHz" : "— GHz");
    if (r.usata !== null && r.totale) {
      testo("ram", (r.usata / 1024).toFixed(1) + " GB");
      testo("ram-tot", "RAM / " + Math.round(r.totale / 1024));
      $("ram-barra").style.width = (100 * r.usata / r.totale).toFixed(1) + "%";
    }

    testo("gpu-carico", num(g.carico));
    anello("gpu-anello", g.carico);
    testo("gpu-temp", g.temp === null ? "—" : num(g.temp) + "°");
    classeTemp("gpu-temp", g.temp, 72, 83);
    testo("gpu-watt", g.watt === null ? "—" : num(g.watt) + " W");
    testo("gpu-clock", g.clock ? num(g.clock) + " MHz" + (g.ventola !== null ? " · ventola " + num(g.ventola) + "%" : "") : "— MHz");
    if (g.vram !== null && g.vram_tot) {
      testo("vram", (g.vram / 1024).toFixed(1) + " GB");
      testo("vram-tot", "VRAM / " + Math.round(g.vram_tot / 1024));
      $("vram-barra").style.width = (100 * g.vram / g.vram_tot).toFixed(1) + "%";
    }

    var conFps = f.ora !== null;
    $("fps-ora").parentNode.parentNode.classList.toggle("vuoto", !conFps);
    testo("fps-ora", conFps ? num(f.ora) : "—");
    testo("fps-low", num(f.low1));
    testo("fps-media", num(f.media));
    var pp = d.primo_piano || {};
    var nomePP = pp.titolo || pp.processo || "—";
    var senzaFps = d.rtss === "chiuso" ? "RivaTuner chiuso: niente FPS"
      : d.rtss === "spento" ? "RivaTuner non rileva i giochi" : "nessun gioco";
    testo("fps-gioco", conFps ? nomePP : senzaFps);
    testo("pp-etichetta", conFps ? "In gioco" : "In primo piano");
    testo("pp-nome", nomePP);

    aggiungi(storia.fps, f.ora);
    aggiungi(storia.cpu, c.temp);
    aggiungi(storia.gpu, g.temp);
    disegna();
  }

  // ------------------------------------------------------------ grafico (SVG, una volta al secondo)
  // SVG e non <canvas> (2026-12-13): sul tablet (WebView 88, Tegra K1) il canvas si disegna con la GPU per conto suo
  // e, dopo un crash della WebView, restava un rettangolo bianco ("GL ERROR: unknown program" nel logcat) mentre il
  // resto della pagina si vedeva. L'SVG si disegna come tutto il resto.
  var SVG = "http://www.w3.org/2000/svg";
  var tela = $("grafico"), larg = 560, alt = 150;
  function traccia(colore, spessore) {
    var p = document.createElementNS(SVG, "path");
    p.setAttribute("fill", "none");
    p.setAttribute("stroke", colore);
    p.setAttribute("stroke-width", spessore);
    p.setAttribute("stroke-linejoin", "round");
    p.setAttribute("stroke-linecap", "round");
    tela.appendChild(p);
    return p;
  }
  var griglia = traccia("rgba(255,255,255,0.06)", 1);
  var tracce = { cpu: traccia("rgba(255,106,61,0.75)", 1.5), gpu: traccia("rgba(118,185,0,0.75)", 1.5),
                 fps: traccia("#35c8ff", 2.5) };   // gli FPS sopra le temperature
  function adatta() {
    var r = tela.getBoundingClientRect();
    larg = Math.max(1, Math.round(r.width));
    alt = Math.max(1, Math.round(r.height));
    tela.setAttribute("viewBox", "0 0 " + larg + " " + alt);
    disegna();
  }
  function percorso(serie, massimo) {
    var passo = larg / (STORIA - 1), inizio = STORIA - serie.length, d = "", primo = true;
    for (var i = 0; i < serie.length; i++) {
      var v = serie[i];
      if (v === null || v === undefined) { primo = true; continue; }
      var x = (inizio + i) * passo, y = alt - 4 - (Math.min(v, massimo) / massimo) * (alt - 8);
      d += (primo ? "M" : "L") + x.toFixed(1) + " " + y.toFixed(1);
      primo = false;
    }
    return d;
  }
  function disegna() {
    var g = "";
    for (var k = 1; k < 4; k++) { var y = (alt * k / 4).toFixed(1); g += "M0 " + y + "H" + larg; }
    griglia.setAttribute("d", g);
    var maxFps = 60;
    storia.fps.forEach(function (v) { if (v !== null && v > maxFps) maxFps = v; });
    maxFps = Math.ceil(maxFps / 30) * 30;
    tracce.cpu.setAttribute("d", percorso(storia.cpu, 100));
    tracce.gpu.setAttribute("d", percorso(storia.gpu, 100));
    tracce.fps.setAttribute("d", percorso(storia.fps, maxFps));
  }
  window.addEventListener("resize", adatta);
  setTimeout(adatta, 50);

  // ------------------------------------------------------------ collegamento
  var sorgente = null, ultimoDato = 0;
  function collega() {
    if (sorgente) sorgente.close();
    sorgente = new EventSource("/api/flusso?t=" + encodeURIComponent(token));
    sorgente.onmessage = function (e) {
      ultimoDato = Date.now();
      $("punto").classList.add("vivo");
      document.body.classList.remove("scollegato");
      try { mostra(JSON.parse(e.data)); } catch (err) { /* lettura incompleta: si aspetta la prossima */ }
    };
    sorgente.onerror = function () { $("punto").classList.remove("vivo"); };
  }
  // se il flusso tace (PC in sospensione, Wi-Fi caduto) lo si riapre
  var paginaAperta = Date.now(), ricaricata = Date.now();
  setInterval(function () {
    if (Date.now() - ultimoDato > 8000) {
      // niente dati: i valori a schermo sono vecchi, lo si dice chiaramente invece di lasciarli "fermi"
      $("punto").classList.remove("vivo");
      document.body.classList.add("scollegato");
      collega();
    }
    // La pagina parla solo con l'indirizzo da cui è stata caricata: dopo la sospensione del PC il collegamento
    // USB (adb) può restare bloccato mentre il Wi-Fi funziona. Dopo 20 s di silenzio si chiede all'app di
    // ricaricare il pannello provando tutti gli indirizzi (USB, poi rete), al massimo ogni 30 s e solo a schermo
    // acceso.
    var silenzio = Date.now() - Math.max(ultimoDato, paginaAperta);
    if (silenzio > 20000 && Date.now() - ricaricata > 30000 && !document.hidden &&
        window.Pannello && window.Pannello.riprova) {
      ricaricata = Date.now();
      window.Pannello.riprova();
    }
  }, 5000);

  // ------------------------------------------------------------ comandi
  var COLORI = ["#3b82f6", "#8b5cf6", "#ef4444", "#10b981", "#f59e0b", "#ec4899", "#14b8a6", "#6366f1"];
  function colore(nome) { var h = 0; for (var i = 0; i < nome.length; i++) h = (h * 31 + nome.charCodeAt(i)) >>> 0; return COLORI[h % COLORI.length]; }

  function lampeggia(el, ok) {
    el.classList.add(ok ? "lampo" : "errore");
    setTimeout(function () { el.classList.remove("lampo", "errore"); }, 350);
  }

  function costruisci() {
    var app = $("app"), sc = $("scorciatoie");
    app.innerHTML = ""; sc.innerHTML = "";
    // in fondo alla fila le app più usate delle ultime settimane (server/uso_app.py), solo fuori dalla modifica
    var auto = modifica ? [] : (config.app_auto || []);
    var nApp = config.app.length + auto.length + (modifica ? 1 : 0);
    var profilo = profiloAttivo(), scorciatoie = profilo ? profilo.scorciatoie : config.scorciatoie;
    var nSc = scorciatoie.length + (modifica ? 1 : 0);
    // in modifica c'è una colonna in più per il "+", così la griglia non va a capo
    var massimo = modifica ? 7 : 10;   // 5 fisse + 4 più usate stanno su una riga sola
    app.style.setProperty("--colonne", Math.max(3, Math.min(massimo, nApp)));
    app.classList.toggle("stretta", Math.min(massimo, nApp) > 6);   // tante app: nome sotto l'icona
    sc.style.setProperty("--colonne", Math.max(3, Math.min(modifica ? 7 : 6, nSc)));

    function tesseraApp(a, tipo) {
      var b = document.createElement("button");
      b.className = "tessera" + (tipo === "app_auto" ? " auto" : "");
      var img = document.createElement("img");
      img.alt = "";
      img.src = "/api/icona?t=" + encodeURIComponent(token) + "&target=" + encodeURIComponent(a.target);
      img.onerror = function () {
        var l = document.createElement("span");
        l.className = "lettera"; l.textContent = a.nome.charAt(0).toUpperCase();
        l.style.setProperty("--colore", colore(a.nome));
        img.replaceWith(l);
      };
      var n = document.createElement("span"); n.className = "nome-t"; n.textContent = a.nome;
      b.appendChild(img); b.appendChild(n);
      b.onclick = function () {
        api("/api/azione", { tipo: tipo, id: a.id }).then(function () { lampeggia(b, true); },
          function (e) { lampeggia(b, false); avviso(e.message); });
      };
      return b;
    }

    config.app.forEach(function (a, i) {
      var b = tesseraApp(a, "app");
      aggiungiVia(b, function () { config.app.splice(i, 1); salva({ app: config.app }); });
      var apri = b.onclick;
      b.onclick = function () { if (modifica) return scegliApp(i); apri(); };
      app.appendChild(b);
    });
    auto.forEach(function (a) { app.appendChild(tesseraApp(a, "app_auto")); });
    if (modifica && config.app.length < 12) app.appendChild(tesseraAggiungi(function () { scegliApp(config.app.length); }));

    scorciatoie.forEach(function (s, i) {
      var b = document.createElement("button");
      b.className = "tessera";
      b.innerHTML = '<span class="ic"></span><span class="nome-t"><span class="n"></span><span class="tasti"></span></span>';
      b.querySelector(".ic").textContent = s.icona || "⌨️";
      b.querySelector(".n").textContent = s.nome;
      b.querySelector(".tasti").textContent = s.tasti;
      aggiungiVia(b, function () { config.scorciatoie.splice(i, 1); salva({ scorciatoie: config.scorciatoie }); });
      b.onclick = function () {
        if (modifica) return modificaTasti(i);
        var corpo = profilo ? { tipo: "scorciatoia_gioco", profilo: profilo.id, id: s.id } : { tipo: "scorciatoia", id: s.id };
        api("/api/azione", corpo).then(function () { lampeggia(b, true); },
          function (e) { lampeggia(b, false); avviso(e.message); });
      };
      sc.appendChild(b);
    });
    if (modifica && config.scorciatoie.length < 12) sc.appendChild(tesseraAggiungi(function () { modificaTasti(config.scorciatoie.length); }));
    setTimeout(adatta, 0);
  }

  function aggiungiVia(b, fn) {
    var x = document.createElement("span");
    x.className = "via"; x.textContent = "✕";
    x.onclick = function (e) { e.stopPropagation(); fn(); };
    b.appendChild(x);
  }
  function tesseraAggiungi(fn) {
    var b = document.createElement("button");
    b.className = "tessera aggiungi"; b.textContent = "+";
    b.onclick = fn;
    return b;
  }

  function salva(parziale) {
    return api("/api/config", parziale).then(function (c) { config = c; costruisci(); },
      function (e) { avviso(e.message); caricaConfig(); });
  }
  function caricaConfig() {
    return api("/api/config").then(function (c) {
      config = c;
      aggiornaVista();
      // schede di rete del PC: il tablet se le tiene per accenderlo quando dorme (Risveglio.java)
      if (c.wol && c.wol.length && nativo && nativo.salvaWol) nativo.salvaWol(JSON.stringify(c.wol));
      aggiornaAccendi();
    }, function (e) { avviso("Config: " + e.message); });
  }

  // ------------------------------------------------------------ accendere il PC dal tablet (Wake-on-LAN)
  function aggiornaAccendi() {
    document.body.classList.toggle("puo-accendere", !!(nativo && nativo.puoAccenderePc && nativo.puoAccenderePc()));
  }
  $("accendi-pc").onclick = function () {
    if (!(nativo && nativo.accendiPc && nativo.accendiPc())) {
      avviso("Il tablet non conosce ancora la scheda di rete del PC: la impara la prima volta che il PC è acceso");
      return;
    }
    avviso("Sveglio il PC… se in un minuto non si accende, guarda “Accensione dal tablet” nelle impostazioni");
  };
  aggiornaAccendi();

  // ------------------------------------------------------------ casa: luci e TV via Alexa (server/casa.py)
  function costruisciCasa() {
    var c = config.casa || { pulsanti: [] }, g = $("casa-pulsanti");
    g.innerHTML = "";
    (c.pulsanti || []).forEach(function (p) {
      var b = document.createElement("button");
      b.className = "casa-tasto";
      var ic = document.createElement("span"), nome = document.createElement("span");
      ic.className = "ic"; ic.textContent = p.icona || "💡";
      nome.className = "nome-c"; nome.textContent = p.nome;
      b.appendChild(ic); b.appendChild(nome);
      b.onclick = function () { comandaCasa({ id: p.id }, b); };
      g.appendChild(b);
    });
    testo("casa-stato", c.pronta ? "" : "Alexa non è collegata: impostazioni del pannello sul PC, sezione Casa");
  }
  function comandaCasa(corpo, b) {
    corpo.da = "tablet";
    return api("/api/casa", corpo).then(function (r) {
      if (b) lampeggia(b, true);
      avviso("Alexa: " + r.comando);
      return true;
    }, function (e) {
      if (b) lampeggia(b, false);
      avviso(e.message);
      return false;
    });
  }
  // stato vero delle luci, luminosità, stanze e scene (casa.py, 2026-12-23)
  var luciTocco = 0, luciGiro = null, luciFirma = "";
  function eli(tag, classe, scritta) {
    var e = document.createElement(tag);
    if (classe) e.className = classe;
    if (scritta !== undefined) e.textContent = scritta;
    return e;
  }
  function leggiLuci(aggiorna) {
    return api("/api/casa/luci" + (aggiorna ? "?aggiorna=1" : "")).then(function (d) {
      if (Date.now() - luciTocco > 2000) disegnaLuci(d);
    }, function (e) { $("casa-luci").innerHTML = ""; luciFirma = ""; $("casa-luci").appendChild(eli("div", "s-nota", e.message)); });
  }
  function cambiaLuci(richieste, b) {
    luciTocco = Date.now();
    return api("/api/casa/luci", { luci: richieste }).then(function (r) {
      if (r.non_cambiati.length) avviso("Non ha risposto: " + r.non_cambiati.join(", "));
      if (b) lampeggia(b, true);
      luciTocco = 0;
      leggiLuci(false);
      setTimeout(function () { leggiLuci(true); }, 2500);     // quello che dicono davvero le lampadine
    }, function (e) { luciTocco = 0; avviso(e.message); leggiLuci(true); });
  }
  function rigaLuce(a) {
    var r = eli("div", "riga-regola" + (a.raggiungibile ? "" : " lontano"));
    r.appendChild(eli("span", "nome-r", a.nome + (a.raggiungibile ? "" : " · non raggiungibile")));
    if (a.regola) {
      var c = eli("input"), v = eli("span", "valore", a.luminosita === null ? "—" : a.luminosita + "%");
      c.type = "range"; c.min = 1; c.max = 100; c.value = a.luminosita || 1; c.disabled = !a.raggiungibile;
      c.setAttribute("aria-label", "Luminosità " + a.nome);
      c.oninput = function () { luciTocco = Date.now(); v.textContent = c.value + "%"; };
      c.onchange = function () { cambiaLuci([{ id: a.id, op: "luminosita", valore: Number(c.value) }]); };
      r.appendChild(c); r.appendChild(v);
    }
    var b = eli("button", a.acceso ? "acceso" : "", a.acceso === null ? "Accendi" : a.acceso ? "Accesa" : "Spenta");
    b.disabled = !a.raggiungibile;
    b.setAttribute("aria-pressed", a.acceso ? "true" : "false");
    b.onclick = function () { cambiaLuci([{ id: a.id, op: a.acceso ? "spegni" : "accendi" }]); };
    r.appendChild(b);
    return r;
  }
  function disegnaLuci(d) {
    var firma = JSON.stringify([d.luci, d.scene]);
    if (firma === luciFirma) return;
    luciFirma = firma;
    var box = $("casa-luci"), sc = $("casa-scene"), stanza = null;
    box.innerHTML = ""; sc.innerHTML = "";
    d.scene.forEach(function (s) {
      // tenendo premuto compare la domanda; il rilascio non conta, si cancella solo con un altro tocco
      var b = eli("button", "", "🎬 " + s.nome), tieni, chiede = 0;
      b.onclick = function () {
        if (chiede === 1) { chiede = 2; return; }
        if (chiede === 2) { api("/api/casa/scena", { togli: s.id }).then(disegnaLuci, function (e) { avviso(e.message); }); return; }
        api("/api/casa/scena", { id: s.id }).then(function () { avviso("Scena " + s.nome); setTimeout(function () { leggiLuci(true); }, 2500); },
          function (e) { avviso(e.message); });
      };
      b.onpointerdown = function () {
        clearTimeout(tieni);
        if (!chiede) tieni = setTimeout(function () { chiede = 1; b.textContent = "🗑 Cancella " + s.nome + "?"; }, 800);
      };
      b.onpointerup = b.onpointerleave = function () { clearTimeout(tieni); };
      sc.appendChild(b);
    });
    if (d.luci.length) {
      var salva = eli("button", "", "＋ Salva come scena");
      salva.onclick = function () {
        var nome = $("casa-testo").value.trim();
        if (!nome) { avviso("Scrivi il nome della scena qui sotto, poi premi Salva"); $("casa-testo").focus(); return; }
        chiudiTastiera();
        api("/api/casa/scena", { salva: nome }).then(function (n) { $("casa-testo").value = ""; disegnaLuci(n); avviso("Scena salvata: " + nome); },
          function (e) { avviso(e.message); });
      };
      sc.appendChild(salva);
    }
    d.luci.forEach(function (a) {
      if (a.stanza !== stanza) {
        stanza = a.stanza;
        var t = eli("div", "titolo-stanza"), tutte = d.luci.filter(function (x) { return x.stanza === a.stanza && x.luce && x.raggiungibile; });
        t.appendChild(eli("span", "", stanza || "Altre"));
        if (stanza && tutte.length) {
          var accese = tutte.some(function (x) { return x.acceso; }), b = eli("button", "", accese ? "Spegni la stanza" : "Accendi la stanza");
          b.onclick = function () { cambiaLuci(tutte.map(function (x) { return { id: x.id, op: accese ? "spegni" : "accendi" }; })); };
          t.appendChild(b);
        }
        box.appendChild(t);
      }
      box.appendChild(rigaLuce(a));
    });
  }
  $("casa").onclick = function () {
    costruisciCasa(); apriFinestra("finestra-casa");
    if (!config.casa || !config.casa.pronta) return;
    leggiLuci(true);
    clearInterval(luciGiro);
    luciGiro = setInterval(function () { if (aperta("finestra-casa")) leggiLuci(true); else clearInterval(luciGiro); }, 10000);
  };

  // ------------------------------------------------------------ audio del PC: uscita e volume delle app (audio_pc.py)
  var audioTocco = 0, audioGiro = null, audioFirma = "";
  function leggiAudio() {
    return api("/api/audio").then(function (d) { if (Date.now() - audioTocco > 1500) disegnaAudio(d); }, function (e) {
      audioFirma = ""; $("au-uscite").innerHTML = ""; $("au-volumi").innerHTML = "";
      $("au-volumi").appendChild(eli("div", "s-nota", e.message));
    });
  }
  function cambiaAudio(corpo) {
    audioTocco = Date.now();
    return api("/api/audio", corpo).then(function (d) { audioTocco = 0; disegnaAudio(d); if (corpo.uscita) avviso(d.messaggio); },
      function (e) { audioTocco = 0; audioFirma = ""; avviso(e.message); leggiAudio(); });
  }
  function rigaVolume(id, nome, volume, muto) {
    var r = eli("div", "riga-regola"), c = eli("input"), v = eli("span", "valore", volume + "%"), b = eli("button", muto ? "zitto" : "", muto ? "🔇" : "🔊");
    r.appendChild(eli("span", "nome-r", nome));
    c.type = "range"; c.min = 0; c.max = 100; c.value = volume;
    c.setAttribute("aria-label", "Volume " + nome);
    c.oninput = function () { audioTocco = Date.now(); v.textContent = c.value + "%"; };
    c.onchange = function () { cambiaAudio({ app: id, volume: Number(c.value) }); };
    b.setAttribute("aria-label", "Muto " + nome);
    b.setAttribute("aria-pressed", muto ? "true" : "false");
    b.onclick = function () { cambiaAudio({ app: id, muto: !muto }); };
    r.appendChild(c); r.appendChild(v); r.appendChild(b);
    return r;
  }
  function disegnaAudio(d) {
    var firma = JSON.stringify([d.uscite, d.app, d.volume, d.muto]);
    if (firma === audioFirma) return;
    audioFirma = firma;
    var u = $("au-uscite"), box = $("au-volumi");
    u.innerHTML = ""; box.innerHTML = "";
    d.uscite.forEach(function (x) {
      if (x.virtuale && !x.scelta && !x.detta) return;       // uscite finte dei programmi di streaming
      var b = eli("button", x.scelta ? "scelta" : "", (x.scelta ? "✓ " : "") + (x.detta || x.nome));
      b.onclick = function () { cambiaAudio({ uscita: x.id }); };
      u.appendChild(b);
    });
    if (d.volume !== null) box.appendChild(rigaVolume("", "Tutto il PC", d.volume, d.muto));
    d.app.forEach(function (a) { box.appendChild(rigaVolume(a.id, a.nome, a.volume, a.muto)); });
  }
  $("audio").onclick = function () {
    apriFinestra("finestra-audio");
    leggiAudio();
    clearInterval(audioGiro);
    audioGiro = setInterval(function () { if (aperta("finestra-audio")) leggiAudio(); else clearInterval(audioGiro); }, 2500);
  };

  // ------------------------------------------------------------ sentinella in diretta: solo da un altro schermo
  function quadroDiretta() {
    if (!aperta("finestra-diretta")) { $("d-foto").removeAttribute("src"); return; }
    fetch("/api/sentinella/diretta", { headers: { "X-Token": token } }).then(function (r) {
      if (r.ok) return r.blob().then(function (b) {
        var vecchio = $("d-foto").src;
        $("d-foto").src = URL.createObjectURL(b);
        if (vecchio) URL.revokeObjectURL(vecchio);
        $("d-stato").textContent = "In diretta";
      });
      return r.json().then(function (j) { $("d-stato").textContent = j.errore; });
    }).catch(function () { $("d-stato").textContent = "Pannello non raggiungibile"; })
      .then(function () { setTimeout(quadroDiretta, 500); });
  }
  $("s-diretta").classList.toggle("nascosto", !!nativo);
  $("s-diretta").onclick = function () { $("d-stato").textContent = "…"; apriFinestra("finestra-diretta"); quadroDiretta(); };
  $("casa-invia").onclick = function () {
    var t = $("casa-testo").value.trim();
    if (!t) return;
    chiudiTastiera();
    comandaCasa({ comando: t }).then(function (ok) { if (ok) $("casa-testo").value = ""; });
  };
  $("casa-testo").addEventListener("keydown", function (e) { if (e.key === "Enter") $("casa-invia").onclick(); });

  // ------------------------------------------------------------ come sta il tablet (Salute.java)
  var saluteAvvisata = 0;
  function salute() {
    if (!(nativo && nativo.saluteTablet)) return;
    var s;
    try { s = JSON.parse(nativo.saluteTablet()); } catch (e) { return; }
    var t = typeof s.batteria === "number" ? s.batteria : null;
    var chip = $("salute-tablet");
    var livello = t === null ? "" : t >= 45 || s.salute === "surriscaldata" ? "rovente" : t >= 40 ? "caldo" : "";
    chip.className = "salute-tablet" + (livello ? " " + livello : " nascosto");
    if (livello) chip.textContent = "🔋 " + Math.round(t) + "°";
    var parti = [];
    if (typeof s.livello === "number") parti.push("tablet " + s.livello + "%" + (s.carica ? " in carica" : ""));
    if (t !== null) parti.push("batteria " + t.toFixed(1) + "°C");
    if (typeof s.cpu === "number") parti.push("processore " + Math.round(s.cpu) + "°C");
    if (s.salute && s.salute !== "buona" && s.salute !== "sconosciuta") parti.push("batteria " + s.salute);
    testo("salute-dettagli", parti.join(" · "));
    // avviso a voce alta (sul tablet) al massimo ogni 30 minuti: un tablet del 2014 sempre in carica
    if (livello === "rovente" && Date.now() - saluteAvvisata > 1800000) {
      saluteAvvisata = Date.now();
      avviso("Il tablet scalda: batteria a " + Math.round(t) + "°C. Staccalo dalla corrente o allontanalo dal PC");
    }
  }
  salute();
  setInterval(salute, 15000);

  Array.prototype.forEach.call(document.querySelectorAll("[data-media]"), function (b) {
    b.onclick = function () {
      api("/api/azione", { tipo: "media", tasto: b.getAttribute("data-media") }).catch(function (e) { avviso(e.message); });
    };
  });

  // ------------------------------------------------------------ Portal Boost (PlayStation Portal)
  // Stato nel flusso ogni secondo: attivo (verde), attesa / avvio (giallo), spento / chiuso (rosso), errore ("!").
  var portal = { fase: "chiuso", testo: "Portal Boost è chiuso" };
  var NOMI_PORTAL = { attivo: "collegato", attesa: "in attesa del Portal", avvio: "in avvio", spento: "spento",
    chiuso: "chiuso", errore: "problema", assente: "non installato" };
  function disegnaP(el, p) {
    el.className = "portal-btn " + p.fase;
    el.querySelector(".allarme").classList.toggle("nascosto", p.fase !== "errore");
  }
  function portalDati(p) {
    var prima = portal.fase;
    portal = p;
    disegnaP($("portal"), p);
    $("portal").setAttribute("aria-label", "Portal Boost: " + (NOMI_PORTAL[p.fase] || p.fase));
    if (prima !== p.fase && prima !== "chiuso" && p.fase === "attivo") avviso("🎮 Portal collegato" + (p.profilo ? " · " + p.profilo + " Mbps" : ""));
    if (prima !== p.fase && p.fase === "errore") avviso("⚠ Portal Boost: " + p.testo);
    if (aperta("finestra-portal")) mostraPortal();
  }
  function mostraPortal() {
    var p = portal, acceso = p.fase === "attivo" || p.fase === "attesa" || p.fase === "errore" || p.fase === "avvio";
    disegnaP($("p-icona"), p);
    $("p-testo").textContent = p.testo || NOMI_PORTAL[p.fase] || p.fase;
    var spegne = acceso && p.fase !== "errore";
    $("p-accendi").textContent = spegne ? "Disattiva" : "Attiva";
    $("p-accendi").setAttribute("data-azione", spegne ? "disattiva" : "attiva");   // il testo si traduce, questo no
    $("p-accendi").classList.toggle("primario", !acceso || p.fase === "errore");
    var su = p.fase !== "chiuso" && p.fase !== "avvio" && p.fase !== "assente";
    Array.prototype.forEach.call(document.querySelectorAll("[data-profilo]"), function (b) {
      b.classList.toggle("scelto", b.getAttribute("data-profilo") === String(p.profilo));
      b.disabled = !su;
    });
    $("p-ripara").disabled = !su;
  }
  function comandaPortal(azione, altro) {
    var corpo = { tipo: "portal", azione: azione };
    if (altro) corpo.profilo = altro;
    return api("/api/azione", corpo).then(function (r) { if (r.portal) portalDati(r.portal); },
      function (e) { avviso("Portal Boost: " + e.message); });
  }
  $("portal").onclick = function () {
    if (portal.fase === "assente") return avviso(portal.testo);
    // spento o chiuso: un tocco lo avvia; acceso: si apre la finestra con stato e comandi
    if (portal.fase === "chiuso" || portal.fase === "spento") {
      disegnaP($("portal"), { fase: "avvio" });   // giallo lampeggiante subito, senza aspettare il PC
      return comandaPortal("attiva");
    }
    apriFinestra("finestra-portal");
    mostraPortal();
  };
  $("p-accendi").onclick = function () {
    comandaPortal($("p-accendi").getAttribute("data-azione") === "disattiva" ? "disattiva" : "attiva");
  };
  $("p-ripara").onclick = function () { comandaPortal("ripara"); avviso("Portal Boost: riparo la rete…"); };
  Array.prototype.forEach.call(document.querySelectorAll("[data-profilo]"), function (b) {
    b.onclick = function () { comandaPortal("profilo", b.getAttribute("data-profilo")); };
  });

  // ------------------------------------------------------------ secondo monitor
  function secondoMonitor() {
    // spento finché in Apollo il monitor virtuale non è impostato come schermo aggiuntivo (config: "monitor": true)
    if (!config.monitor) return avviso("Secondo monitor in preparazione: va prima sistemato Apollo sul PC");
    if (nativo && nativo.secondoMonitor) nativo.secondoMonitor();
    else avviso("Il secondo monitor si apre dall'app del tablet");
  }
  $("monitor").onclick = secondoMonitor;
  window.addEventListener("errore-nativo", function (e) { avviso(e.detail); });
  // scorrimento dal bordo destro verso sinistra (come per "tirare dentro" lo schermo del PC)
  (function () {
    var scia = document.createElement("div"); scia.id = "scia"; document.body.appendChild(scia);
    var x0 = null, y0 = 0;
    document.addEventListener("touchstart", function (e) {
      var t = e.touches[0];
      x0 = (!modifica && t.clientX > window.innerWidth - 40) ? t.clientX : null; y0 = t.clientY;
    }, { passive: true });
    document.addEventListener("touchmove", function (e) {
      if (x0 === null) return;
      scia.style.width = Math.max(0, x0 - e.touches[0].clientX) + "px";
    }, { passive: true });
    document.addEventListener("touchend", function (e) {
      if (x0 === null) return;
      var t = e.changedTouches[0], dx = x0 - t.clientX, dy = Math.abs(t.clientY - y0);
      scia.style.width = "0";
      x0 = null;
      if (dx > window.innerWidth * 0.25 && dy < 120) secondoMonitor();
    });
  })();

  // ------------------------------------------------------------ modalità modifica
  function impostaModifica(v) {
    modifica = v;
    document.body.classList.toggle("modifica", v);
    $("barra-modifica").classList.toggle("nascosto", !v);
    aggiornaVista();
  }
  $("modifica").onclick = function () { impostaModifica(!modifica); };
  $("fine").onclick = function () { impostaModifica(false); };
  $("apri-android").onclick = function () {
    if (nativo && nativo.apriAndroid) nativo.apriAndroid(); else avviso("Disponibile solo nell'app del tablet");
  };
  $("luminosita").oninput = function () {
    try { localStorage.setItem("luce", this.value); } catch (e) {}
    if (nativo && nativo.luminosita) nativo.luminosita(Number(this.value) / 100);
  };
  (function () {
    var l = localStorage.getItem("luce");
    if (l) { $("luminosita").value = l; if (nativo && nativo.luminosita) nativo.luminosita(Number(l) / 100); }
  })();

  // ------------------------------------------------------------ tastiera
  function chiudiTastiera() {
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    if (nativo && nativo.chiudiTastiera) nativo.chiudiTastiera();
    document.body.classList.remove("tastiera");
  }
  document.addEventListener("focusin", function (e) {
    if (e.target.tagName === "INPUT" && e.target.type !== "range") document.body.classList.add("tastiera");
  });
  document.addEventListener("focusout", function () {
    setTimeout(function () {
      var a = document.activeElement;
      if (!a || a.tagName !== "INPUT") document.body.classList.remove("tastiera");
    }, 50);
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && e.target.tagName === "INPUT") { e.preventDefault(); chiudiTastiera(); }
  });
  Array.prototype.forEach.call(document.querySelectorAll(".via-tastiera"), function (b) { b.onclick = chiudiTastiera; });

  function apriFinestra(id) {
    $("velo").classList.remove("nascosto");
    Array.prototype.forEach.call(document.querySelectorAll(".finestra"), function (f) { f.classList.toggle("aperta", f.id === id); });
  }
  function chiudiFinestre() { chiudiTastiera(); clearInterval(controlloCerca); $("velo").classList.add("nascosto"); }
  Array.prototype.forEach.call(document.querySelectorAll(".chiudi"), function (b) { b.onclick = chiudiFinestre; });

  // tasto di spegnimento: sospendi, iberna, riavvia o spegni (il server aspetta un attimo prima di farlo)
  var FRASI_ENERGIA = { sospendi: "Sospendo il PC…", iberna: "Iberno il PC…", riavvia: "Riavvio il PC…", spegni: "Spengo il PC…" };
  $("energia").onclick = function () { apriFinestra("finestra-energia"); };
  Array.prototype.forEach.call(document.querySelectorAll("[data-energia]"), function (b) {
    b.onclick = function () {
      var modo = b.getAttribute("data-energia");
      chiudiFinestre();
      api("/api/azione", { tipo: "energia", modo: modo }).then(function () { avviso(FRASI_ENERGIA[modo]); },
        function (e) { avviso(e.message); });
    };
  });

  var elencoApp = null, controlloCerca = null;
  function scegliApp(posizione) {
    apriFinestra("finestra-app");
    var cerca = $("cerca");
    cerca.value = "";
    $("elenco").innerHTML = "<div class=\"vuoto-elenco\">Carico l’elenco…</div>";
    var pronto = elencoApp ? Promise.resolve(elencoApp) : api("/api/elenco-app").then(function (l) { elencoApp = l; return l; });
    pronto.then(function (l) {
      var ultimo = null;
      function aggiorna() {
        if (cerca.value === ultimo) return;
        ultimo = cerca.value;
        riempiElenco(l, posizione);
      }
      aggiorna();
      // il WebView del tablet non sempre manda "input" mentre si scrive: si controlla anche il valore
      cerca.oninput = cerca.onkeyup = cerca.onchange = aggiorna;
      clearInterval(controlloCerca);
      controlloCerca = setInterval(aggiorna, 300);
    }, function (e) { avviso(e.message); });
  }
  function normalizza(s) {
    return s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
  }
  function riempiElenco(lista, posizione) {
    var q = normalizza($("cerca").value), box = $("elenco");
    var parole = q ? q.split(" ") : [];
    box.innerHTML = "";
    var trovate = lista.filter(function (a) {
      var n = normalizza(a.nome);
      return parole.every(function (p) { return n.indexOf(p) >= 0; });
    });
    if (!trovate.length) { box.innerHTML = '<div class="vuoto-elenco">Nessun risultato per “' + $("cerca").value.replace(/[<&]/g, "") + '”</div>'; return; }
    trovate.slice(0, 90).forEach(function (a) {
      var b = document.createElement("button");
      var img = document.createElement("img");
      img.loading = "lazy"; img.alt = "";
      img.src = "/api/icona?t=" + encodeURIComponent(token) + "&target=" + encodeURIComponent(a.target);
      img.onerror = function () { img.style.visibility = "hidden"; };
      var n = document.createElement("span"); n.textContent = a.nome;
      b.appendChild(img); b.appendChild(n);
      b.onclick = function () {
        var nuove = config.app.slice();
        nuove[posizione] = { nome: a.nome, target: a.target };
        chiudiFinestre();
        salva({ app: nuove });
      };
      box.appendChild(b);
    });
  }

  var ICONE = ["⌨️", "📷", "🎬", "🎙️", "🔇", "🖥️", "📊", "🎯", "🎮", "🔴", "⏺️", "💬", "🌙", "🔒", "📁", "🌐", "⚡", "🎧"];
  function modificaTasti(posizione) {
    var s = config.scorciatoie[posizione] || { nome: "", tasti: "", icona: "⌨️" };
    var scelta = s.icona;
    $("t-nome").value = s.nome;
    $("t-tasti").value = s.tasti;
    var box = $("t-icone");
    box.innerHTML = "";
    ICONE.forEach(function (ic) {
      var b = document.createElement("button");
      b.textContent = ic;
      if (ic === scelta) b.className = "scelta";
      b.onclick = function () {
        scelta = ic;
        Array.prototype.forEach.call(box.children, function (c) { c.className = c === b ? "scelta" : ""; });
      };
      box.appendChild(b);
    });
    $("t-salva").onclick = function () {
      var nuove = config.scorciatoie.slice();
      nuove[posizione] = { nome: $("t-nome").value.trim(), tasti: $("t-tasti").value.trim(), icona: scelta };   // il server mette in minuscolo i tasti
      chiudiFinestre();
      salva({ scorciatoie: nuove });
    };
    apriFinestra("finestra-tasti");
  }

  // ------------------------------------------------------------ sentinella
  // Il tablet sorveglia (Sentinella.java); qui: pulsante 🛡 con gli eventi non visti, accensione, impostazioni
  // (salvate sul PC, il tablet le riceve nel flusso) ed eventi con foto, fotogrammi e audio.
  var sent = { dati: null, ultimo: null, eventi: [], ev: null, quadro: 0, clip: null };
  function sentinellaAttiva() {
    if (nativo && nativo.sentinellaAttiva) { try { return nativo.sentinellaAttiva(); } catch (e) {} }
    return !!(sent.dati && sent.dati.tablet && sent.dati.tablet.attiva);
  }
  function oraEvento(ev) {
    var d = new Date(ev.ora * 1000), oggi = new Date();
    var o = ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
    return d.toDateString() === oggi.toDateString() ? o : d.getDate() + " " + MESI[d.getMonth()].slice(0, 3) + " " + o;
  }
  function nomeEvento(ev) { return ev.cosa === "persona" ? "Persona" : ev.cosa === "animale" ? "Animale" : ev.tipo === "movimento" ? "Movimento" : ev.tipo === "ferma" ? "⚠ Sentinella ferma" : "Rumore"; }
  function fileEvento(ev, nome) {
    return "/api/sentinella/file?t=" + encodeURIComponent(token) + "&id=" + encodeURIComponent(ev.id) + "&nome=" + nome;
  }
  function sentinellaDati(s) {
    sent.dati = s;
    var n = s.non_visti || 0;
    $("sentinella-n").textContent = n > 9 ? "9+" : String(n);
    $("sentinella-n").classList.toggle("nascosto", !n);
    $("sentinella").classList.toggle("attiva", sentinellaAttiva());
    if (s.ultimo && s.ultimo.id) {
      if (sent.ultimo && sent.ultimo !== s.ultimo.id) {
        avviso("🛡 Sentinella: " + (s.ultimo.tipo === "movimento" ? "movimento" : s.ultimo.tipo === "ferma" ? "si è fermata (il tablet non risponde)" : "rumore") + " alle " + oraEvento(s.ultimo));
        if (aperta("finestra-sentinella")) caricaEventi();
      }
      sent.ultimo = s.ultimo.id;
    } else if (!sent.ultimo) sent.ultimo = "-";
    if (aperta("finestra-sentinella")) mostraStatoSentinella();
  }
  function aperta(id) { return !$("velo").classList.contains("nascosto") && $(id).classList.contains("aperta"); }
  function mostraStatoSentinella() {
    var s = sent.dati || {}, t = s.tablet, on = sentinellaAttiva(), testo;
    if (!t && !nativo) testo = "Stato del tablet sconosciuto";
    else if (!on) testo = "Spenta";
    else if (t && !t.armata) testo = "Si attiva fra " + (t.armamento || 0) + " s";
    else testo = "Sorveglia" + (t && !t.rumore ? " (solo telecamera: " + (t.perche_rumore || "microfono spento") + ")" : "");
    if (on && t && t.telecamera && t.telecamera !== "ok") testo += " · telecamera: " + t.telecamera;
    if (on && t && t.notte) testo += " · notte (bianco e nero)";
    if (t && t.in_coda) testo += " · " + t.in_coda + " in coda";
    $("s-stato").textContent = testo;
    $("s-stato").classList.toggle("on", on);
    $("s-accendi").textContent = on ? "Spegni" : "Attiva";
    $("s-accendi").classList.toggle("primario", !on);
    var imp = s.imp;
    if (imp && !sent.toccando) {
      $("s-movimento").checked = imp.movimento; $("s-rumore").checked = imp.rumore; $("s-voce").checked = imp.voce;
      $("s-sens-movimento").value = imp.sens_movimento; $("s-sens-movimento-v").textContent = imp.sens_movimento;
      $("s-sens-rumore").value = imp.sens_rumore; $("s-sens-rumore-v").textContent = imp.sens_rumore;
      $("s-notte").value = imp.notte || "auto";
    }
  }
  function caricaEventi() {
    return api("/api/sentinella?quanti=40").then(function (d) {
      sent.eventi = d.eventi;
      var box = $("s-eventi");
      box.innerHTML = "";
      if (!d.eventi.length) { box.innerHTML = '<div class="vuoto-elenco">Nessun evento registrato</div>'; return; }
      d.eventi.forEach(function (ev, i) {
        var b = document.createElement("button");
        if (ev.foto || ev.clip.length) {
          var img = document.createElement("img");
          img.loading = "lazy"; img.alt = "";
          img.src = fileEvento(ev, ev.foto ? "foto.jpg" : ev.clip[0]);
          b.appendChild(img);
        } else {
          var v = document.createElement("div"); v.className = "senza"; v.textContent = "🔊"; b.appendChild(v);
        }
        var n = document.createElement("span");
        n.textContent = nomeEvento(ev) + " · " + oraEvento(ev) + (ev.video ? " · 🎬" : ev.audio ? " · 🔊" : "");
        b.appendChild(n);
        b.onclick = function () { apriEvento(i); };
        box.appendChild(b);
      });
    }, function (e) { avviso(e.message); });
  }
  $("sentinella").onclick = function () {
    apriFinestra("finestra-sentinella");
    mostraStatoSentinella();
    caricaEventi();
    api("/api/sentinella/visti", {}).catch(function () {});
  };
  $("s-aggiorna").onclick = caricaEventi;
  $("s-accendi").onclick = function () {
    var voglio = !sentinellaAttiva();
    if (nativo && nativo.sentinella) { nativo.sentinella(voglio); if (voglio) chiudiFinestre(); }
    else api("/api/sentinella/comando", { attiva: voglio, da: "pagina" }).then(function (r) {
      avviso(r.tablet_collegato ? (voglio ? "Sentinella: comando mandato al tablet" : "Sentinella spenta")
        : "Il tablet non è collegato");
    }, function (e) { avviso(e.message); });
    setTimeout(mostraStatoSentinella, 300);
  };
  function salvaSentinella() {
    sent.toccando = false;
    api("/api/sentinella/impostazioni", {
      movimento: $("s-movimento").checked, rumore: $("s-rumore").checked, voce: $("s-voce").checked,
      sens_movimento: Number($("s-sens-movimento").value), sens_rumore: Number($("s-sens-rumore").value),
      notte: $("s-notte").value
    }).catch(function (e) { avviso(e.message); });
  }
  ["s-movimento", "s-rumore", "s-voce", "s-notte", "s-sens-movimento", "s-sens-rumore"].forEach(function (id) {
    var el = $(id);
    el.onchange = salvaSentinella;
    if (el.type === "range") el.oninput = function () { sent.toccando = true; $(id + "-v").textContent = el.value; };
  });
  function quadri(ev) { return (ev.foto ? ["foto.jpg"] : []).concat(ev.clip); }
  function mostraQuadro() {
    var ev = sent.ev, q = quadri(ev);
    if (!q.length) { $("e-foto").removeAttribute("src"); $("e-conta").textContent = "nessuna immagine"; return; }
    sent.quadro = (sent.quadro + q.length) % q.length;
    $("e-foto").src = fileEvento(ev, q[sent.quadro]);
    $("e-conta").textContent = (q[sent.quadro] === "foto.jpg" ? "foto" : "fotogramma " + q[sent.quadro].slice(5, 7)) +
      " · " + (sent.quadro + 1) + "/" + q.length;
  }
  function fermaClip() { clearInterval(sent.clip); sent.clip = null; $("e-clip").textContent = "▶ Clip"; }
  function apriEvento(i) {
    fermaClip();
    sent.ev = sent.eventi[i];
    sent.quadro = 0;
    var ev = sent.ev;
    $("e-titolo").textContent = nomeEvento(ev) + " · " + oraEvento(ev) +
      (ev.tipo === "rumore" && ev.valore ? " · " + ev.valore + " dB" : "");
    var vid = $("e-video");
    vid.classList.toggle("nascosto", !ev.video);
    $("e-foto").classList.toggle("nascosto", !!ev.video);
    ["e-indietro", "e-avanti", "e-clip", "e-conta"].forEach(function (id) { $(id).classList.toggle("nascosto", !!ev.video); });
    // nell'app del tablet la clip la riproduce Android (il lettore del WebView non ha il decoder): qui la foto
    var nativoVideo = ev.video && nativo && nativo.video;
    if (nativoVideo) { vid.classList.add("nascosto"); $("e-foto").classList.remove("nascosto"); mostraQuadro(); }
    $("e-guarda").classList.toggle("nascosto", !nativoVideo);
    if (ev.video && !nativoVideo) { vid.src = fileEvento(ev, "clip.mp4"); } else { vid.removeAttribute("src"); if (!ev.video) mostraQuadro(); }
    $("e-audio").classList.toggle("nascosto", !ev.audio);
    if (ev.audio) $("e-audio").src = fileEvento(ev, "audio.wav"); else $("e-audio").removeAttribute("src");
    apriFinestra("finestra-evento");
  }
  $("e-guarda").onclick = function () {
    nativo.video(location.origin + fileEvento(sent.ev, "clip.mp4"));
  };
  $("e-avanti").onclick = function () { fermaClip(); sent.quadro++; mostraQuadro(); };
  $("e-indietro").onclick = function () { fermaClip(); sent.quadro--; mostraQuadro(); };
  $("e-clip").onclick = function () {
    if (sent.clip) return fermaClip();
    var q = quadri(sent.ev);
    if (q.length < 2) return;
    // dai fotogrammi di prima a quelli di dopo, due al secondo (come sono stati presi)
    var ordine = sent.ev.clip.slice(), k = 0;
    $("e-clip").textContent = "■ Ferma";
    sent.clip = setInterval(function () {
      if (k >= ordine.length) return fermaClip();
      $("e-foto").src = fileEvento(sent.ev, ordine[k]);
      $("e-conta").textContent = "clip " + (k + 1) + "/" + ordine.length;
      k++;
    }, 500);
    if (sent.ev.audio) { try { $("e-audio").currentTime = 0; $("e-audio").play(); } catch (e) {} }
  };
  $("e-torna").onclick = function () { fermaClip(); $("e-audio").pause(); $("e-video").pause(); apriFinestra("finestra-sentinella"); caricaEventi(); };
  $("e-cancella").onclick = function () {
    fermaClip();
    api("/api/sentinella/cancella", { id: sent.ev.id }).then(function () {
      avviso("Evento cancellato"); apriFinestra("finestra-sentinella"); caricaEventi();
    }, function (e) { avviso(e.message); });
  };

  // ------------------------------------------------------------ dimostrazione senza PC (?demo=1, dal 2026-12-16)
  // Dati finti ma plausibili (un gioco a 140 FPS circa), app e scorciatoie d'esempio: per vedere la grafica e girare
  // le clip del README. Non chiama niente sul PC.
  if (parametri.get("demo")) {   // ?demo=1 (con Jarvis aperto) o ?demo=pannello
    config = { versione: "demo", app: [
      { nome: "Steam" }, { nome: "Spotify" }, { nome: "Discord" }, { nome: "Chrome" }, { nome: "OBS" }, { nome: "VS Code" }
    ], scorciatoie: [{ nome: "Screenshot" }, { nome: "Muto mic" }, { nome: "Clip 30 s" }] };
    try { costruisci(); } catch (e) { /* le tessere vogliono il PC: si lascia la griglia vuota */ }
    var passo = 0;
    var finto = function () {
      passo++;
      var onda = function (base, ampiezza, periodo) { return base + ampiezza * Math.sin(passo / periodo) + (Math.random() - 0.5) * ampiezza * 0.4; };
      mostra({
        cpu: { carico: onda(38, 9, 7), temp: onda(64, 4, 11), watt: onda(88, 14, 9), clock: onda(4950, 120, 5) },
        gpu: { carico: onda(92, 5, 6), temp: onda(69, 3, 13), watt: onda(318, 25, 8), clock: onda(1890, 40, 7),
          ventola: onda(58, 4, 15), vram: onda(9300, 200, 20), vram_tot: 12288 },
        ram: { usata: onda(17800, 300, 25), totale: 32768 },
        fps: { ora: onda(141, 9, 4), low1: 104, media: 138 },
        primo_piano: { titolo: "Cyber Racer 2077" },
        gioco: parametri.get("gioco") ? { nome: "Cyber Racer 2077", processo: "racer.exe", profilo: null } : null
      });
      $("punto").classList.add("vivo");
      document.body.classList.remove("scollegato");
    };
    for (var i = 0; i < STORIA; i++) finto();
    setInterval(finto, 1000);
    ultimoDato = Date.now() + 1e12;   // il controllo del flusso non lo dà mai per caduto
    sorgente = { close: function () {} };
    return;
  }

  // ------------------------------------------------------------ avvio
  if (!token) avviso("Manca il token: apri il pannello dall'app o dal link del PC");
  caricaConfig();
  collega();
  // se la config non è arrivata (PC spento all'avvio) la si richiede finché arriva
  setInterval(function () { if (!config.app.length && !config.scorciatoie.length) caricaConfig(); }, 10000);
})();
