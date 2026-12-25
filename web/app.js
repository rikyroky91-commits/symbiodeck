// App desktop Symbiodeck (web/app.html): pagine, stato, ricerca, impostazioni, consigli, primi passi.
//   app.html#<chiave del PC>          uso normale (server/app_desktop.py)
//   app.html?demo=1                   dati finti, nessun collegamento: per provare la grafica e girare le clip
//   app.html?demo=1&scheda=scopri     una pagina precisa · &tour=1 parte il tour
(function () {
  "use strict";
  var q = new URLSearchParams(location.search), DEMO = q.has("demo");
  var chiave = location.hash.slice(1) || (DEMO ? "demo" : "");
  var $ = function (id) { return document.getElementById(id); };
  var tutti = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var T = window.T || function (x) { return x; };
  var ITALIANO = (window.LINGUA || "it") === "it";
  function el(tag, classe, testo) {
    var e = document.createElement(tag);
    if (classe) e.className = classe;
    if (testo != null) e.textContent = testo;
    return e;
  }
  function ricorda(k, v) {
    try {
      if (v === undefined) return localStorage.getItem("app-" + k);
      localStorage.setItem("app-" + k, v);
    } catch (e) { /* senza memoria si riparte ogni volta da capo */ }
    return null;
  }

  // ------------------------------------------------------------ icone (tratti, dello stesso peso)
  var ICONE = {
    casa: "M4 11l8-7 8 7M6 9.5V20h12V9.5", microfono: "M12 3a3 3 0 013 3v5a3 3 0 01-6 0V6a3 3 0 013-3zM5.5 11a6.5 6.5 0 0013 0M12 17.5V21",
    bussola: "M12 3a9 9 0 100 18 9 9 0 000-18zM15.5 8.5l-2 5-5 2 2-5z",
    mano: "M8 12V6a1.5 1.5 0 013 0v5V4.5a1.5 1.5 0 013 0V11 6a1.5 1.5 0 013 0v8a6 6 0 01-6 6c-2.6 0-4-1.2-5.2-3.3L4 13.4a1.4 1.4 0 012.3-1.6L8 14",
    cursori: "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.500v5", aiuto: "M12 3a9 9 0 100 18 9 9 0 000-18zM9.700 9.500a2.400 2.400 0 114 1.800c-1 .8-1.700 1.200-1.700 2.400M12 16.800v.1",
    orologio: "M12 3a9 9 0 100 18 9 9 0 000-18zM12 7.500V12l3 2",
    tablet: "M6 3h12v18H6zM11 18h2", chiave: "M12 4v11M7.500 11l4.500 4.500 4.500-4.500M5 20h14",
    lampada: "M9 18h6M10 21h4M12 3a6 6 0 00-3.500 10.900c.6.500.9 1.100.9 1.900h5.200c0-.8.3-1.400.9-1.900A6 6 0 0012 3z", spunta: "M5 12.500l4.500 4.500L19 7.500"
  };
  function icona(nome) {
    var s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "ico"); s.setAttribute("aria-hidden", "true");
    p.setAttribute("d", ICONE[nome]); s.appendChild(p);
    return s;
  }
  tutti("[data-icona]").forEach(function (e) { e.insertBefore(icona(e.getAttribute("data-icona")), e.firstChild); });

  if (!chiave) {
    $("senza-chiave").style.display = "flex";
    document.querySelector("aside").style.display = "none";
    $("suggerimento").hidden = true;
    return;
  }
  // Jarvis con la chiave del PC (vale solo da questo PC) e il pannello sempre aperto dentro la finestra
  window.JARVIS_TOKEN = chiave;
  window.JARVIS_DESKTOP = true;

  // ------------------------------------------------------------ chiamate
  var FINTI = {
    imp: { attivo: true, pilota_attivo: true, turbo: false, conferme: "irreversibili", velocita_pilota: "normale", volume: 90, voce: "it-IT-DiegoNeural",
      microfono: "pc", casse: "pc", sensibilita: 0.5, seguito: 10, interrompibile: true, aggiornamenti: true, aggiornamenti_ogni: 20, verifica_esito: "auto",
      presa_controllo_mouse: true, profilo_modelli: "gemini_claude", emergenza: "auto", modalita_gioco: true, privata: false, memoria: true, lezioni: true,
      istantanei: true, sovrimpressione: true, avvisi_temperatura: true, citta: "Catania", soglia_quota: 90, input_pilota: "guida" },
    holo: { holodesk_attivo: false, touch_os_attivo: false, facelock: { abilitato: false }, webcam: {}, mani: [], calibrazione: {},
      mouse_vr: { scelte: { precisione: 0.6, k_palmi: 3.5, mano: "auto", sosta_s: 0, pugno_finestre: true, mostra_mano: true, modalita_zoom: "zoom" } } },
    configura: { controlli: { jarvis: [{ id: "accesso", ok: true }], tablet: [{ id: "abbinato", ok: null }], jarvis_imp: { gemini_pronto: true } } }
  };
  function chiama(url, corpo) {
    if (DEMO) return Promise.resolve(finto(url, corpo));
    var o = { headers: { "X-Token": chiave } };
    if (corpo !== undefined) {
      o.method = "POST"; o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(corpo);
    }
    return fetch(url, o).then(function (r) {
      return r.json().then(function (j) { if (!r.ok) throw new Error(j.errore || "errore " + r.status); return j; });
    });
  }
  function finto(url, corpo) {
    if (url.indexOf("/api/holodesk/azione") === 0) {
      if (corpo.azione === "modulo") FINTI.holo[corpo.modulo + "_attivo"] = corpo.attivo;
      if (corpo.azione === "mani") Object.assign(FINTI.holo.mouse_vr.scelte, corpo.scelte);
      return { ok: true, scelte: FINTI.holo.mouse_vr.scelte };
    }
    if (url.indexOf("/api/holodesk/stato") === 0) return FINTI.holo;
    if (url.indexOf("/api/pc/configura") === 0) return FINTI.configura;
    if (url.indexOf("/jarvis/impostazioni") >= 0) { Object.assign(FINTI.imp, corpo); return { impostazioni: FINTI.imp }; }
    return { ok: true };
  }
  var JARVIS = location.protocol === "https:" ? "" : location.protocol + "//" + location.hostname + ":47802";
  function jarvis(percorso, corpo) { return chiama(JARVIS + percorso, corpo); }
  function mani(dati) { return dati ? chiama("/api/holodesk/azione", dati) : chiama("/api/holodesk/stato?t=" + encodeURIComponent(chiave)); }

  var ta = null;
  function avviso(testo, buono) {
    $("avviso").textContent = testo;
    $("avviso").className = buono ? "buono" : "";
    $("avviso").style.display = "block";
    clearTimeout(ta);
    ta = setTimeout(function () { $("avviso").style.display = "none"; }, 5000);
  }
  window.addEventListener("errore-nativo", function (e) { avviso(e.detail); });

  // ------------------------------------------------------------ stato
  var imp = DEMO ? FINTI.imp : {}, holo = {}, passiPC = null, disp = null, collegato = DEMO, statoJ = "riposo", CAT = { gruppi: [], funzioni: [] };
  var NOMI = { spento: "spento", riposo: "in attesa", ascolto: "ti ascolto", penso: "elaboro", lavoro: "al lavoro",
               parlo: "parlo", conferma: "aspetta una conferma", seguito: "ti ascolto" };
  function funz(id) { return CAT.funzioni.filter(function (f) { return f.id === id; })[0]; }
  function testi(f) { return ITALIANO || !f.en ? f : f.en; }

  // ------------------------------------------------------------ pagine
  var CORNICI = { holodesk: "/holodesk?tutorial=0#", moduli: "/moduli#", automazioni: "/automazioni#", pannello: "/impostazioni#", configura: "/configura#" };
  var SEZIONI = { jarvis: "jarvis-sezione", casa: "casa-sezione", sentinella: "sentinella-sezione", gesti: "gesti-sezione",
                  accensione: "risveglio-sezione", monitor: "monitor-app", app: "app", iphone: "j-app-dati", visore: "j-xr", sessioni: "j-mcp" };
  var pagina = "", primaDiHolo = "inizio";
  function mostra(nome, sezione) {
    if (!$("p-" + nome)) nome = "inizio";
    if (pagina && pagina !== "holodesk" && pagina !== nome) primaDiHolo = pagina;
    pagina = nome;
    document.body.classList.toggle("holo-pieno", nome === "holodesk");
    tutti("[data-pagina]", document.querySelector("aside")).forEach(function (b) {
      var si = b.getAttribute("data-pagina") === nome;
      b.classList.toggle("attiva", si);
      if (si) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    });
    tutti(".pagina").forEach(function (p) { p.classList.toggle("attiva", p.id === "p-" + nome); });
    if (CORNICI[nome]) cornice(nome, sezione);
    if (nome === "mani") preparaMani();
    if (nome === "regola") disegnaImpostazioni();
    if (nome === "inizio") aggiornaPassi();
    ricorda("scheda", nome === "holodesk" ? "mani" : nome);
    consiglio();
  }
  function cornice(nome, sezione) {        // le pagine già esistenti si caricano la prima volta che si aprono
    var p = $("p-" + nome), f = p.querySelector("iframe");
    function vai() {
      if (!sezione) return;
      try {
        var d = f.contentDocument, tutte = d.querySelector("[data-gruppo=tutte]"), e = d.getElementById(sezione);
        if (tutte) tutte.click();          // una sezione può essere nascosta dal filtro
        if (e) (e.closest("section") || e).scrollIntoView({ block: "start" });
      } catch (err) { /* pagina non ancora pronta: si apre dall'inizio */ }
    }
    if (f) return vai();
    f = el("iframe");
    f.title = T($("p-" + nome).getAttribute("aria-label"));
    f.allow = "fullscreen";
    f.onload = function () { setTimeout(vai, 250); };
    f.src = (DEMO ? CORNICI[nome].replace(/^(\/\w+)/, "$1.html") : CORNICI[nome]) + chiave;
    p.appendChild(f);
  }
  function apri(dove) {
    var i = String(dove || "").indexOf(":"), a = i < 0 ? dove : dove.slice(0, i), b = i < 0 ? "" : dove.slice(i + 1);
    if (a === "impostazioni") return mostra("pannello", SEZIONI[b] || b);
    if (a === "moduli" || a === "automazioni") return mostra(a, b);
    if (a === "configura") return mostra("configura", b && "s-" + b);
    if (a === "regola") { mostra("regola"); return vaiAllImpostazione(b); }
    if (a === "holodesk") return mostra("mani");
    if (a === "tour") return tour();
    if (a === "jarvis" && b) {                    // un punto preciso delle impostazioni dentro la pagina Jarvis
      mostra("jarvis");
      var scheda = document.querySelector("[data-pagina=j-p-imp]");
      if (scheda) scheda.click();
      setTimeout(function () { if ($(b)) $(b).scrollIntoView({ block: "center" }); }, 350);
      return;
    }
    mostra(a || "scopri");
  }
  tutti("[data-pagina]").forEach(function (b) { b.onclick = function () { mostra(b.getAttribute("data-pagina")); }; });
  function schermoIntero(si) {
    try {
      if (si && !document.fullscreenElement) document.documentElement.requestFullscreen().catch(function () {});
      if (!si && document.fullscreenElement) document.exitFullscreen().catch(function () {});
    } catch (e) { /* finestra senza schermo intero */ }
  }
  // dalla pagina di Holo Desk: «⟵ App» torna alla pagina di prima con la barra laterale
  window.addEventListener("message", function (e) {
    if (e.origin !== location.origin) return;
    if (e.data === "holodesk-esci") { schermoIntero(false); mostra(primaDiHolo); }
    if (e.data === "holodesk-schermo-intero") schermoIntero(!document.fullscreenElement);
  });

  // lingua: si salva sul PC e vale per tutte le pagine
  function lingue(d) {
    var sel = $("app-lingua");
    sel.textContent = "";
    sel.setAttribute("data-no-tr", "");
    var nomi = d.lingue || window.LINGUE || { it: "Italiano" };
    Object.keys(nomi).forEach(function (k) {
      var o = el("option", "", nomi[k]);
      o.value = k; o.selected = k === (d.lingua || "it");
      sel.appendChild(o);
    });
    sel.onchange = function () {
      chiama("/api/pc/lingua", { lingua: sel.value }).then(function () { location.reload(); }, function (e) { avviso(e.message); });
    };
  }
  fetch("/lingua.json").then(function (r) { return r.json(); }).then(lingue, function () { lingue({}); });

  // ------------------------------------------------------------ interruttori a sinistra
  function modo(id, acceso, spento) {
    var b = $(id);
    b.classList.toggle("si", !!acceso);
    b.classList.toggle("spento", !!spento);
    b.setAttribute("aria-checked", acceso ? "true" : "false");
    $(id.replace("-btn", "") + "-stato").textContent = acceso ? "acceso" : "spento";
  }
  function disegnaModi() {
    var mav = imp.pilota_attivo !== false;
    if (imp.attivo !== undefined) {
      $("maverick").disabled = $("turbo").disabled = false;
      modo("maverick", mav);
      modo("turbo", mav && imp.turbo, !mav);
    }
    modo("touchos-btn", holo.touch_os_attivo);
    modo("facelock-btn", holo.facelock && holo.facelock.abilitato);
  }
  // Maverick (pilota_attivo) e Turbo: lo stato arriva da jarvis.js (evento jarvis-impostazioni)
  window.addEventListener("jarvis-impostazioni", function (e) {
    if (!e.detail || e.detail.attivo === undefined) return;
    imp = e.detail;
    aggiornaTutto();
  });
  $("maverick").onclick = function () { cambia("pilota_attivo", imp.pilota_attivo === false); };
  $("turbo").onclick = function () {
    var si = !(imp.pilota_attivo !== false && imp.turbo);
    if (si && imp.pilota_attivo === false) cambia("pilota_attivo", true);     // Turbo da solo non ha senso
    cambia("turbo", si);
  };
  $("touchos-btn").onclick = function () { touchOS(!holo.touch_os_attivo); };
  $("facelock-btn").onclick = function () { faceLock(!(holo.facelock && holo.facelock.abilitato)); };
  function touchOS(si) {
    return mani({ azione: "modulo", modulo: "touch_os", attivo: si }).then(function (r) {
      if (r && r.ok === false) avviso(r.errore || "Touch OS non è partito.");
      else if (si) avviso("Touch OS acceso: metti la mano davanti alla webcam. Esc due volte per uscire.", true);
      aggiornaHolo();
    }, function (e) { avviso(e.message); });
  }
  function faceLock(si) {
    return chiama("/api/facelock/abilita", { attivo: si }).then(function (r) {
      if (r.ok === false) { avviso(r.errore || "Prima imposta un PIN."); apri("moduli:tutorial-facelock"); }
      aggiornaHolo();
    }, function (e) { avviso(e.message); });
  }
  function holoDesk() {
    var primo = !ricorda("holo-visto");
    if (primo && !$("p-holodesk").firstChild) CORNICI.holodesk = "/holodesk?tutorial=1#";
    ricorda("holo-visto", "1");
    schermoIntero(true);                                   // il clic vero permette lo schermo intero
    mani({ azione: "avvia" }).then(function (r) {
      if (r && r.ok === false) avviso(r.errore || "Holo Desk non è partito.");
      aggiornaHolo();
    }, function (e) { avviso(e.message); });
    mostra("holodesk");
  }
  // Jarvis tace per qualche secondo ogni volta che la pagina si apre, e fino a un minuto mentre carica la voce: prima di
  // dire che non risponde si aspetta (25/12: falso allarme a ogni avvio).
  var ATTESA_JARVIS = 45000, taceDa = Date.now();
  function comeSta() {
    return collegato ? "su" : holo.jarvis_chiuso ? "chiuso" : Date.now() - taceDa < ATTESA_JARVIS ? "attesa" : "giu";
  }
  var claudeOk = true, tabletOk = true;
  function accediClaude() {
    chiama("/api/pc/configura/claude", { azione: "accedi" }).then(function () {
      avviso("Si è aperta una finestra: segui i passi per accedere a Claude, poi rifai la domanda a Jarvis.");
    }, function (e) { avviso(e.message); });
  }
  window.addEventListener("jarvis-claude", function (e) { claudeOk = !!e.detail || DEMO; consiglio(); });
  window.addEventListener("jarvis-tablet", function (e) { tabletOk = !!e.detail || DEMO; consiglio(); });
  function riapriJarvis() {
    taceDa = Date.now();
    chiama("/api/azione", { tipo: "jarvis", azione: "riapri" }).then(function () { holo.jarvis_chiuso = false; aggiornaTutto(); },
      function (e) { avviso(e.message); });
  }
  function aggiornaHolo() {
    if (document.hidden) return;
    mani().then(function (d) { holo = d || {}; aggiornaTutto(); }, function () {});
  }

  function cambia(k, v) {
    // passa da jarvis.js, che tiene la sua copia e manda la modifica una volta sola
    if (DEMO) { imp[k] = v; aggiornaTutto(); return; }
    if (k === "citta" && v) mani({ azione: "citta_meteo", citta: v }).catch(function () {});   // una città sola, anche per il meteo di Holo Desk
    window.dispatchEvent(new CustomEvent("jarvis-cambia", { detail: { chiave: k, valore: v } }));
  }
  function acceso(f) {
    if (!f.stato) return null;
    if (f.stato.tipo === "jarvis") return !!(imp[f.stato.chiave] === undefined ? false : imp[f.stato.chiave]);
    if (f.stato.chiave === "facelock") return !!(holo.facelock && holo.facelock.abilitato);
    return !!holo[f.stato.chiave + "_attivo"];
  }
  function accendi(f, si) {
    if (f.stato.tipo === "jarvis") return cambia(f.stato.chiave, si);
    if (f.stato.chiave === "facelock") return faceLock(si);
    if (f.stato.chiave === "touch_os") return touchOS(si);
    if (si) return holoDesk();
    mani({ azione: "ferma" }).then(aggiornaHolo);
  }

  // ------------------------------------------------------------ guida di una funzione
  function guida(f) {
    if (!f) return;
    var viste = (ricorda("viste") || "").split(" ");
    if (viste.indexOf(f.id) < 0) ricorda("viste", viste.concat(f.id).join(" ").trim());
    window.Guida.apri(f, {
      testi: testi, foto: function (x) { return "/foto/" + x; }, prova: prova, acceso: acceso, cambia: accendi,
      apri: function (x) { apri(x.apri); },
      vicina: function (x, passo) {
        var n = CAT.funzioni.length;
        guida(CAT.funzioni[(CAT.funzioni.indexOf(x) + passo + n) % n]);
      }
    });
  }
  // una frase d'esempio si scrive nel campo di Jarvis e la manda l'utente: qualcuna apre programmi o cambia cose
  function prova(frase) {
    mostra("jarvis");
    var t = $("j-testo"), chat = document.querySelector("[data-pagina=j-p-chat]");
    if (!t) return;
    if (chat) chat.click();
    t.value = frase;
    t.dispatchEvent(new Event("input"));
    t.focus();
    avviso("Premi Invio per mandarla, o dilla a voce.", true);
  }
  function frase(x) {
    var b = el("button", "frase", x);
    b.type = "button"; b.setAttribute("data-no-tr", "");
    b.onclick = function () { prova(x); };
    return b;
  }
  function interruttore(si, nome, fn) {
    var b = el("button", "int");
    b.type = "button"; b.setAttribute("role", "switch"); b.setAttribute("aria-checked", si ? "true" : "false");
    b.setAttribute("aria-label", nome);
    b.onclick = function () { fn(b.getAttribute("aria-checked") !== "true"); };
    return b;
  }
  function rigaFunzione(f) {
    var r = el("div", "funz"), b = el("button"), t = testi(f), a = acceso(f);
    b.type = "button";
    b.appendChild(el("b", "", t.nome)); b.appendChild(el("small", "", t.breve));
    b.onclick = function () { guida(f); };
    r.appendChild(b);
    if (a !== null) {
      var i = interruttore(a, t.nome, function (si) { accendi(f, si); });
      i.setAttribute("data-stato-di", f.id);
      r.appendChild(i);
    }
    return r;
  }

  // ------------------------------------------------------------ ricerca (senza accenti, tutte le parole)
  function norma(x) { return String(x || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }
  function combacia(testo, cerca) {
    var t = norma(testo);
    return norma(cerca).split(/\s+/).every(function (p) { return t.indexOf(p) >= 0; });
  }
  function testoFunzione(f) {
    var t = testi(f);
    return [t.nome, t.breve, f.nome, f.alias.join(" "), f.frasi.join(" ")].join(" ");
  }
  function cercaFunzioni(x) {
    return CAT.funzioni.filter(function (f) { return combacia(testoFunzione(f), x); }).sort(function (a, b) {
      return (combacia(testi(b).nome, x) ? 1 : 0) - (combacia(testi(a).nome, x) ? 1 : 0);
    });
  }
  var REGOLE = window.IMPOSTAZIONI_APP;
  function testoRegola(v) { return [v[3], v[4], T(v[3]), T(v[4]), v[1], (v[5].scelte || []).map(function (s) { return s[1]; }).join(" ")].join(" "); }

  // ------------------------------------------------------------ Inizio
  var ESEMPI = ["maverick", "istantanei", "promemoria", "mostrami", "finestre"];
  function disegnaInizio() {
    var e = $("esempi");
    e.textContent = "";
    ESEMPI.forEach(function (id) { var f = funz(id); if (f && f.frasi[0]) e.appendChild(frase(f.frasi[0])); });
    var g = $("griglia-base");
    g.textContent = "";
    CAT.funzioni.filter(function (f) { return f.base; }).forEach(function (f) { g.appendChild(rigaFunzione(f)); });
    disegnaOggi();
  }
  function disegnaOggi() {       // ogni giorno una funzione diversa, prima quelle mai guardate
    var viste = (ricorda("viste") || "").split(" "), c = $("oggi-corpo");
    var nuove = CAT.funzioni.filter(function (f) { return viste.indexOf(f.id) < 0; });
    var fonte = nuove.length ? nuove : CAT.funzioni;
    if (!fonte.length) return;
    var f = fonte[(DEMO ? 0 : Math.floor(Date.now() / 864e5)) % fonte.length];
    if (DEMO) f = funz("maverick") || f;
    var t = testi(f);
    c.textContent = "";
    if (f.foto) {
      var img = el("img"); img.alt = ""; img.src = "/foto/" + f.foto; img.onerror = function () { img.remove(); };
      c.appendChild(img);
    }
    c.appendChild(el("b", "", t.nome)); c.appendChild(el("p", "", t.breve));
    var a = el("div", "azioni"), b = el("button", "b si", "Come si fa");
    b.type = "button"; b.onclick = function () { guida(f); };
    a.appendChild(b);
    if (f.frasi[0]) a.appendChild(frase(f.frasi[0]));
    c.appendChild(a);
  }
  $("vedi-tutte").onclick = function () { mostra("scopri"); };

  var PASSI = [
    ["jarvis", "Jarvis risponde", "È il cervello di tutto: senza, l'app non può fare niente.", "Sistema", function () { apri("configura:jarvis"); }],
    ["cervello", "Un'intelligenza collegata", "Gemini, Claude o un modello su questo PC.", "Collega", function () { apri("configura:jarvis"); }],
    ["tour", "Il giro dell'app", "Due minuti per sapere dove sta ogni cosa.", "Comincia", function () { tour(); }],
    ["frase", "La prima richiesta", "Scrivila o dilla a voce.", "Prova", function () { prova("Cosa sai fare?"); }],
    ["mani", "La tua mano calibrata", "Solo se vuoi comandare il PC con la webcam.", "Calibra", function () { mostra("mani"); }],
    ["tablet", "Un tablet o un telefono", "Facoltativo: diventa il pannello del PC.", "Collega", function () { apri("configura:tablet"); }]
  ];
  function voce(gruppo, id) {
    var l = (passiPC && passiPC[gruppo]) || [];
    return l.filter(function (v) { return v.id === id; })[0] || {};
  }
  function fatto(id) {
    if (id === "jarvis") return collegato;
    if (id === "cervello") return voce("jarvis", "accesso").ok === true || !!((passiPC || {}).jarvis_imp || {}).gemini_pronto || imp.emergenza === "sempre";
    if (id === "tour") return !!ricorda("tour");
    if (id === "frase") return !!ricorda("frase");
    if (id === "mani") return !!ricorda("mani");
    return voce("tablet", "abbinato").ok === true;
  }
  function disegnaPassi() {
    var ol = $("passi"), n = 0;
    ol.textContent = "";
    PASSI.forEach(function (p) {
      var ok = fatto(p[0]), li = el("li", ok ? "fatto" : ""), s = el("span", "segno"), d = el("div");
      if (ok) { n++; s.appendChild(icona("spunta")); }
      d.appendChild(el("b", "", p[1]));
      if (!ok) d.appendChild(el("small", "", p[2]));
      li.appendChild(s); li.appendChild(d);
      if (!ok) { var b = el("button", "b", p[3]); b.type = "button"; b.onclick = p[4]; li.appendChild(b); }
      ol.appendChild(li);
    });
    $("passi-conto").textContent = n + " / " + PASSI.length;
    $("passi-conto").setAttribute("data-no-tr", "");
    $("primi-passi").hidden = n === PASSI.length;            // finiti: il posto resta alla funzione di oggi
    document.querySelector(".due").classList.toggle("sola", n === PASSI.length);
  }
  var lettiPassi = 0;
  function aggiornaPassi() {
    disegnaPassi();
    if (Date.now() - lettiPassi < 20000) return;             // la verifica del PC costa qualche secondo
    lettiPassi = Date.now();
    chiama("/api/pc/configura").then(function (d) { passiPC = d.controlli || {}; disegnaPassi(); consiglio(); }, function () {});
  }

  // il campo grande: scrive a Jarvis, e intanto propone funzioni e impostazioni con quel nome
  var campo = $("chiedi-testo"), lista = $("chiedi-lista"), scelta = -1;
  function proposte() {
    var x = campo.value.trim();
    lista.textContent = ""; scelta = -1;
    if (x.length < 2) { lista.hidden = true; return; }
    var voci = cercaFunzioni(x).slice(0, 4).map(function (f) {
      return [testi(f).nome, testi(f).breve, function () { guida(f); }];
    }).concat(REGOLE.voci.filter(function (v) { return combacia(testoRegola(v), x); }).slice(0, 3).map(function (v) {
      return [v[3], v[4] || "Impostazione", function () { if (v[2] === "pagina") apri(v[1]); else apri("regola:" + v[1]); }];
    }));
    voci.forEach(function (v) {
      var b = el("button");
      b.type = "button"; b.appendChild(el("b", "", v[0])); b.appendChild(el("small", "", v[1]));
      b.onclick = function () { campo.value = ""; lista.hidden = true; v[2](); };
      lista.appendChild(b);
    });
    lista.hidden = !voci.length;
  }
  campo.oninput = proposte;
  campo.onkeydown = function (e) {
    var b = tutti("button", lista);
    if (e.key === "Escape") lista.hidden = true;
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !lista.hidden) {
      e.preventDefault();
      scelta = (scelta + (e.key === "ArrowDown" ? 1 : -1) + b.length + 1) % (b.length + 1);
      if (scelta === b.length) scelta = -1;
      b.forEach(function (x, i) { x.classList.toggle("scelta", i === scelta); });
    }
  };
  document.addEventListener("click", function (e) { if (!$("chiedi").contains(e.target)) lista.hidden = true; });
  $("chiedi").onsubmit = function (e) {
    e.preventDefault();
    var b = tutti("button", lista);
    if (!lista.hidden && scelta >= 0 && b[scelta]) return b[scelta].click();
    var t = campo.value.trim();
    if (!t) return;
    campo.value = ""; lista.hidden = true;
    mostra("jarvis");
    if (!$("j-testo")) return;
    $("j-testo").value = t;
    $("j-form").requestSubmit();
    ricorda("frase", "1");
  };

  // ------------------------------------------------------------ Scopri
  var gruppoScelto = "";
  function disegnaFiltri() {
    var c = $("filtri-gruppi");
    c.textContent = "";
    [{ id: "", nome: "Tutte", en: "" }].concat(CAT.gruppi).forEach(function (g) {
      var b = el("button", "", g.id && !ITALIANO ? g.en : g.nome);
      b.type = "button"; b.setAttribute("aria-pressed", g.id === gruppoScelto ? "true" : "false");
      b.onclick = function () { gruppoScelto = g.id; disegnaFiltri(); disegnaScopri(); };
      c.appendChild(b);
    });
  }
  function disegnaScopri() {
    var x = $("cerca-funzioni").value.trim(), c = $("elenco-funzioni"), n = 0;
    c.textContent = "";
    CAT.gruppi.forEach(function (g) {
      if (gruppoScelto && g.id !== gruppoScelto) return;
      var l = (x ? cercaFunzioni(x) : CAT.funzioni).filter(function (f) { return f.gruppo === g.id; });
      if (!l.length) return;
      n += l.length;
      var s = el("section", "gruppo"), gr = el("div", "griglia");
      s.appendChild(el("h2", "", ITALIANO ? g.nome : g.en));
      l.forEach(function (f) { gr.appendChild(rigaFunzione(f)); });
      s.appendChild(gr); c.appendChild(s);
    });
    if (!n) {
      var p = el("div", "niente", "Nessuna funzione con questo nome. Prova una parola più semplice, oppure chiedilo a Jarvis."), b = el("button", "b", "Chiedilo a Jarvis");
      b.type = "button"; b.style.marginLeft = "12px";
      b.onclick = function () { prova("Come faccio a " + x + "?"); };
      p.appendChild(b); c.appendChild(p);
    }
  }
  $("cerca-funzioni").oninput = disegnaScopri;
  $("cerca-funzioni").onkeydown = function (e) {          // Invio apre il primo risultato
    if (e.key !== "Enter" || !this.value.trim()) return;
    var primo = CAT.gruppi.reduce(function (r, g) {
      return r || (gruppoScelto && g.id !== gruppoScelto ? null : cercaFunzioni($("cerca-funzioni").value).filter(function (f) { return f.gruppo === g.id; })[0]);
    }, null);
    if (primo) { e.preventDefault(); guida(primo); }
  };

  // ------------------------------------------------------------ Mani
  var GESTI = [
    ["🖐️", "Muovi la mano", "Il cursore la segue. Vicino a un pulsante rallenta: diventa più preciso."],
    ["🤏", "Pizzica e lascia", "Pollice e indice uniti per un istante: è il clic. Due volte di fila: doppio clic."],
    ["🤏↕︎", "Pizzica e alza la mano: scorri", "La pagina scende, come col dito sul telefono. Abbassa la mano per risalire. Vale anche in Esplora file."],
    ["🤏", "Pizzica, tieni e muovi", "Trascini file e finestre. In un elenco parti di lato, oppure tieni fermo un attimo prima di muoverti. Riapri le dita per lasciare."],
    ["✊", "Pugno fermo su una finestra", "La prendi e la sposti. Portala su un bordo per agganciarla a metà schermo."],
    ["✌️", "Vittoria tenuta ferma", "Apre il menu attorno alla mano: Start, finestre, tastiera, Jarvis e altro."],
    ["🤏🤏", "Due pizzichi insieme", "Allontanali o avvicinali per ingrandire e rimpicciolire."]
  ];
  (function () {
    GESTI.forEach(function (g) {
      var r = el("div", "gesto"), s = el("span", g[0].length > 3 ? "doppio" : "", g[0]), d = el("div");
      s.setAttribute("aria-hidden", "true");
      d.appendChild(el("b", "", g[1])); d.appendChild(el("small", "", g[2]));
      r.appendChild(s); r.appendChild(d); $("gesti").appendChild(r);
    });
    $("mani-calibra").onclick = function () { window.ManiUI.calibra(document.body, mani); };
    $("mani-touchos").onclick = function () { touchOS(!holo.touch_os_attivo); };
    $("mani-holodesk").onclick = holoDesk;
    $("mani-spegni").onclick = function () { mani({ azione: "ferma" }).then(aggiornaHolo); };
  })();
  function preparaMani() {
    if (!$("mani-scelte").firstChild) $("mani-scelte").appendChild(window.ManiUI.modulo(mani));
    else $("mani-scelte").firstChild.aggiorna();
    aggiornaHolo();
  }
  function disegnaMani() {
    var w = holo.webcam || {}, s = $("mani-stato"), male = w.errore || w.occupata_da;
    s.hidden = !(holo.holodesk_attivo || male);
    s.classList.toggle("male", !!male);
    s.firstChild.textContent = w.occupata_da ? "La webcam è occupata da un altro programma: chiudilo e riprova." : w.errore ? w.errore
      : w.poca_luce ? "La webcam è accesa, ma c'è poca luce: accendi una lampada davanti a te e le mani saranno più precise."
      : "La webcam è accesa e guarda le mani.";
    $("mani-spegni").hidden = !holo.holodesk_attivo;
    $("mani-touchos").querySelector("b").textContent = holo.touch_os_attivo ? "Spegni Touch OS" : "2. Accendi Touch OS";
    $("mani-calibra").classList.toggle("prima", !fatto("mani"));
    var c = (holo.calibrazione || {}).ultima;
    if (c && c.ok && !ricorda("mani")) { ricorda("mani", "1"); disegnaPassi(); }
  }

  // ------------------------------------------------------------ Impostazioni
  var VOCI = [["it-IT-DiegoNeural", "Diego (uomo)"], ["it-IT-GiuseppeMultilingualNeural", "Giuseppe (uomo)"], ["it-IT-ElsaNeural", "Elsa (donna)"],
    ["it-IT-IsabellaNeural", "Isabella (donna)"], ["gemini:Charon", "Charon — Gemini (uomo)"], ["gemini:Puck", "Puck — Gemini (uomo, vivace)"],
    ["gemini:Aoede", "Aoede — Gemini (donna)"], ["gemini:Kore", "Kore — Gemini (donna, decisa)"]];
  function mostraNumero(v, x) {
    var o = v[5];
    if (o.unita) return (o.min < 0 && x > 0 ? "+" : "") + (o.passo < 1 ? Number(x).toFixed(1) : x) + o.unita;
    return Math.round((o.inverso ? 1 - x : x) * 100) + "%";
  }
  function tendina(voci, valore, fn) {
    var s = el("select");
    voci.forEach(function (x) { var o = el("option", "", x[1]); o.value = x[0]; o.selected = String(x[0]) === String(valore); s.appendChild(o); });
    s.onchange = function () { fn(voci[s.selectedIndex][0]); };
    return s;
  }
  function controllo(v) {
    var k = v[1], tipo = v[2], o = v[5], x = imp[k], c;
    if (tipo === "si") return interruttore(!!x, v[3], function (si) { cambia(k, si); });
    if (tipo === "pagina") {
      c = el("button", "b", "Apri"); c.type = "button"; c.onclick = function () { apri(k); };
      return c;
    }
    if (tipo === "testo") {
      c = el("input"); c.type = "text"; c.value = x || ""; c.placeholder = o.segnaposto || "";
      c.onchange = function () { cambia(k, c.value.trim()); };
      return c;
    }
    if (tipo === "voci") {
      c = el("div", "ctl"); c.style.flex = "1";
      c.appendChild(tendina(VOCI, x, function (z) { cambia(k, z); }));
      var p = el("button", "b", "Ascolta"); p.type = "button";
      p.onclick = function () { jarvis("/jarvis/prova-voce", {}).catch(function (e) { avviso(e.message); }); };
      c.appendChild(p);
      return c;
    }
    if (tipo === "ingresso" || tipo === "uscita") {
      var l = ((disp || {})[tipo === "ingresso" ? "ingressi" : "uscite"] || []).map(function (d) { return [d.nome, d.nome]; });
      return tendina([["", tipo === "ingresso" ? "Predefinito" : "Predefinite"]].concat(l), x || "", function (z) { cambia(k, z); });
    }
    if (tipo === "numero") {
      c = el("div", "ctl"); c.style.flex = "1";
      var i = el("input"), u = el("output");
      i.type = "range"; i.min = o.min; i.max = o.max; i.step = o.passo;
      // «quanto facilmente si sveglia» è il contrario della soglia: si gira il cursore
      var gira = function (z) { return o.inverso ? Math.round((o.min + o.max - z) * 100) / 100 : z; };
      i.value = gira(x === undefined ? o.min : x);
      u.textContent = mostraNumero(v, gira(+i.value)); u.setAttribute("data-no-tr", "");
      i.oninput = function () { u.textContent = mostraNumero(v, gira(+i.value)); };
      i.onchange = function () { cambia(k, gira(+i.value)); };
      c.appendChild(i); c.appendChild(u);
      return c;
    }
    if (o.tendina || o.scelte.length > 4) return tendina(o.scelte, x, function (z) { cambia(k, z); });
    c = el("div", "seg");
    o.scelte.forEach(function (s) {
      var b = el("button", "", s[1]);
      b.type = "button"; b.setAttribute("aria-pressed", String(x) === String(s[0]) ? "true" : "false");
      b.onclick = function () { cambia(k, s[0]); };
      c.appendChild(b);
    });
    return c;
  }
  function rigaImpostazione(v) {
    var r = el("div", "imp"), d = el("div"), c = el("div", "ctl"), o = v[5], k = v[1], ctl = controllo(v);
    r.setAttribute("data-chiave", k);
    d.appendChild(el("b", "", v[3]));
    if (v[4]) d.appendChild(el("small", "", v[4]));
    if (o.consigliato !== undefined && imp[k] !== undefined && imp[k] !== o.consigliato) {
      var t = el("button", "torna", "Torna al consigliato"); t.type = "button";
      t.onclick = function () { cambia(k, o.consigliato); };
      d.appendChild(t);
    }
    if (/^(INPUT|SELECT)$/.test(ctl.nodeName)) ctl.setAttribute("aria-label", v[3]);
    tutti("input,select", ctl).forEach(function (e) { e.setAttribute("aria-label", v[3]); });
    c.appendChild(ctl);
    r.appendChild(d); r.appendChild(c);
    return r;
  }
  var chiestiDispositivi = false;
  function disegnaImpostazioni() {
    if (pagina !== "regola") return;
    var c = $("elenco-imp"), x = $("cerca-imp").value.trim(), avanzate = $("imp-avanzate").checked, n = 0, attivo = document.activeElement;
    if (attivo && c.contains(attivo) && /^(text|range)$/.test(attivo.type || "") && attivo.matches(":active")) return;   // non si toglie da sotto le dita
    var riprendi = attivo && c.contains(attivo) && attivo.closest(".imp");
    riprendi = riprendi && riprendi.getAttribute("data-chiave");
    if (!chiestiDispositivi && !DEMO && collegato) {
      chiestiDispositivi = true;
      jarvis("/jarvis/dispositivi").then(function (d) { disp = d; disegnaImpostazioni(); }, function () {});
    }
    c.textContent = "";
    if (imp.attivo === undefined) {
      c.appendChild(el("p", "niente", comeSta() === "attesa" ? "Mi collego a Jarvis…" : "Jarvis non risponde: le sue impostazioni compaiono appena si collega. Le altre pagine funzionano lo stesso."));
    }
    REGOLE.categorie.forEach(function (g) {
      var l = REGOLE.voci.filter(function (v) {
        if (v[0] !== g[0]) return false;
        if (v[2] !== "pagina" && imp.attivo === undefined) return false;
        if (v[5].se && imp[v[5].se[0]] !== v[5].se[1]) return false;
        return x ? combacia(testoRegola(v), x) : avanzate || v[5].base;
      });
      if (!l.length) return;
      n += l.length;
      var s = el("section", "gruppo");
      s.appendChild(el("h2", "", g[1])); s.appendChild(el("p", "", g[2]));
      l.forEach(function (v) { s.appendChild(rigaImpostazione(v)); });
      c.appendChild(s);
    });
    if (!n && x) c.appendChild(el("p", "niente", "Nessuna impostazione con questo nome."));
    if (riprendi) {
      var r = c.querySelector('.imp[data-chiave="' + riprendi + '"]'), f = r && r.querySelector("[aria-checked],[aria-pressed=true],input,select,button");
      if (f) f.focus({ preventScroll: true });
    }
  }
  function vaiAllImpostazione(k) {
    var v = REGOLE.voci.filter(function (y) { return y[1] === k; })[0];
    if (!v) return;
    $("cerca-imp").value = "";
    if (!v[5].base) { $("imp-avanzate").checked = true; ricorda("avanzate", "1"); }
    disegnaImpostazioni();
    var r = document.querySelector('.imp[data-chiave="' + k + '"]');
    if (!r) return;
    r.scrollIntoView({ block: "center" });
    r.classList.add("trovata");
    setTimeout(function () { r.classList.remove("trovata"); }, 2600);
  }
  $("cerca-imp").oninput = disegnaImpostazioni;
  $("imp-avanzate").checked = ricorda("avanzate") === "1";
  $("imp-avanzate").onchange = function () { ricorda("avanzate", $("imp-avanzate").checked ? "1" : ""); disegnaImpostazioni(); };

  // ------------------------------------------------------------ il consiglio sempre presente
  var GRUPPI_PAGINA = { jarvis: ["voce", "schermo"], mani: ["mani"], regola: ["cervello", "voce"], pannello: ["casa", "dispositivi", "pc"],
                        configura: ["dispositivi", "cervello"], moduli: ["casa", "schermo"] };
  var giroConsigli = Math.floor(Math.random() * 40), mostrato = "";
  function consiglioUrgente() {     // prima quello che adesso non va, con il rimedio
    var come = comeSta();
    if (come === "chiuso") return ["Hai chiuso Jarvis: non ascolta e non risponde.", "Riaccendi", riapriJarvis];
    if (come === "giu") return ["Jarvis non risponde. Se non riparte da solo in un minuto, controlla il passo 3 dell'installazione.", "Controlla", function () { apri("configura:jarvis"); }];
    if (collegato && !claudeOk) return ["L'accesso di Claude manca o è scaduto: Jarvis non può rispondere alle domande.", "Accedi", accediClaude];
    if (collegato && imp.attivo === false) return ["Jarvis è spento: non ascolta e non risponde.", "Accendi", function () { cambia("attivo", true); }];
    if (collegato && imp.microfono === "tablet" && !tabletOk) return ["Jarvis ascolta dal tablet, che adesso non è collegato: non ti sente.", "Ascolta dal PC", function () { cambia("microfono", "pc"); }];
    if (pagina === "mani" && (holo.webcam || {}).occupata_da) return ["Un altro programma sta usando la webcam. Chiudilo, o scegli un'altra webcam.", "Scegli", function () { apri("moduli:tutorial-webcam"); }];
    if (pagina === "mani" && !fatto("mani")) return ["Comincia dalla calibrazione: adatta cursore e pizzico alla tua mano.", "Calibra", $("mani-calibra").onclick];
    if (pagina === "jarvis" && imp.pilota_attivo === false) return ["Maverick è spento: Jarvis risponde, ma non usa mouse e tastiera.", "Accendi", function () { cambia("pilota_attivo", true); }];
    if (pagina === "inizio" && !ricorda("tour") && !window.Guida.tourAperto()) return ["Prima volta qui? Il giro dell'app dura due minuti.", "Comincia", function () { tour(); }];
    return null;
  }
  function consiglio() {
    var u = consiglioUrgente(), g = GRUPPI_PAGINA[pagina], f = null;
    if (!u) {
      var l = CAT.funzioni.filter(function (x) { return x.trucco && (!g || g.indexOf(x.gruppo) >= 0); });
      if (!l.length) return;
      f = l[giroConsigli % l.length];
    }
    var chi = u ? u[0] : f.id;
    if (chi === mostrato) return;             // non si riscrive a ogni aggiornamento di stato
    mostrato = chi;
    $("sug-testo").textContent = "";
    if (f) $("sug-testo").appendChild(el("b", "", testi(f).nome));
    $("sug-testo").appendChild(document.createTextNode(u ? u[0] : testi(f).trucco || testi(f).breve));
    $("sug-prova").textContent = u ? u[1] : "Come si fa";
    $("sug-prova").onclick = u ? u[2] : function () { guida(f); };
    $("sug-altro").hidden = !!u;
    $("suggerimento").classList.toggle("urgente", !!u);
  }
  $("sug-altro").onclick = function () { giroConsigli++; consiglio(); };
  setInterval(function () { if (!document.hidden && !document.querySelector(".velo,.tour")) { giroConsigli++; consiglio(); } }, 45000);

  // ------------------------------------------------------------ tour
  var TOUR = [
    { pagina: "inizio", titolo: "Benvenuto in SymbioDeck", testo: "Il tuo PC che ascolta, vede lo schermo e si comanda anche con le mani. In due minuti ti mostro dove sta ogni cosa." },
    { pagina: "inizio", su: "#chiedi", titolo: "Chiedi qui", testo: "Scrivi il risultato che vuoi, con parole tue: «apri le impostazioni Bluetooth». Se scrivi il nome di una funzione, te la trova." },
    { pagina: "jarvis", su: ".j-lato", titolo: "Qui vi parlate", testo: "Vedi quello che hai detto, che cosa sta facendo e le domande a cui rispondere. A voce basta «Ehi Jarvis»." },
    { pagina: "inizio", su: "#maverick", titolo: "Maverick fa al posto tuo", testo: "Acceso, usa mouse e tastiera quando glielo chiedi. Prima di inviare, pagare o cancellare aspetta il tuo sì. Se muovi il mouse si ferma." },
    { pagina: "scopri", su: "#p-scopri .barra-cerca", titolo: "Tutte le funzioni, spiegate", testo: "Ogni funzione ha i suoi passi, le frasi da provare e quello che serve. Cerca una parola e aprila." },
    { pagina: "mani", su: "#mani-azioni", titolo: "Il PC con le mani", testo: "Con una webcam: prima calibri la mano, poi accendi Touch OS. Per uscire, Esc due volte." },
    { pagina: "regola", su: "#p-regola .barra-cerca", titolo: "Tutte le impostazioni", testo: "Vedi subito quelle che servono, con parole semplici. Le altre compaiono con «Mostra anche le avanzate», o cercandole." },
    { pagina: "inizio", su: "#suggerimento", titolo: "Un consiglio sempre qui", testo: "Cambia con la pagina in cui sei. Se qualcosa non va, qui trovi che cosa e il pulsante per sistemarlo." },
    { pagina: "inizio", su: "#primi-passi", titolo: "Da dove cominciare", testo: "Questi sono i primi passi. Il tour lo ritrovi quando vuoi in basso a sinistra." }
  ];
  function tour() {
    mostrato = "";
    window.Guida.tour(TOUR, { pagina: mostra, fine: function () { ricorda("tour", "1"); disegnaPassi(); mostrato = ""; consiglio(); } });
  }
  $("btn-tour").onclick = tour;

  // ------------------------------------------------------------ avvio
  function disegnaStato() {
    var come = comeSta();
    $("punto").classList.toggle("vivo", collegato);
    $("punto").classList.toggle("attesa", come === "attesa");
    $("stato").textContent = collegato ? "Jarvis: " + (NOMI[statoJ] || statoJ)
      : come === "chiuso" ? "Jarvis è chiuso" : come === "attesa" ? "Mi collego a Jarvis…" : "Jarvis non risponde";
  }
  function aggiornaTutto() {
    disegnaModi(); disegnaStato(); disegnaMani(); disegnaImpostazioni(); consiglio();
    tutti("[data-stato-di]").forEach(function (b) {
      b.setAttribute("aria-checked", acceso(funz(b.getAttribute("data-stato-di"))) ? "true" : "false");
    });
  }
  window.addEventListener("jarvis-collegato", function (e) {
    if (collegato && !e.detail) taceDa = Date.now();
    collegato = !!e.detail || DEMO; disegnaStato(); disegnaPassi(); disegnaImpostazioni(); consiglio();
  });
  window.addEventListener("jarvis-stato", function (e) {
    statoJ = e.detail;
    if (statoJ === "conferma" && !DEMO) mostra("jarvis");          // una domanda di Jarvis non resta nascosta
    if (statoJ === "penso" || statoJ === "lavoro") ricorda("frase", "1");
    disegnaStato();
  });

  function pronto() {
    disegnaInizio(); disegnaFiltri(); disegnaScopri(); disegnaPassi();
    mostra(q.get("scheda") || (DEMO ? "inizio" : ricorda("scheda")) || "inizio");
    aggiornaTutto(); aggiornaHolo();
    setInterval(aggiornaHolo, 4000);
    if (q.has("tour") || (!DEMO && !q.get("scheda") && !ricorda("tour") && !ricorda("tour-proposto"))) {
      ricorda("tour-proposto", "1");      // si apre da solo una volta sola; poi resta il consiglio e il pulsante
      setTimeout(tour, 500);
    }
    if (q.get("funzione")) guida(funz(q.get("funzione")));
  }
  fetch("/funzioni.json").then(function (r) { return r.json(); }).then(function (d) { CAT = d; pronto(); }, function () {
    pronto(); avviso("Non trovo l'elenco delle funzioni: riavvia il pannello.");
  });
  var js = el("script");
  js.src = "/jarvis.js";
  document.body.appendChild(js);
})();
