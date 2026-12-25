// Calibrazione e scelte delle mani: le stesse schede nella pagina di Holo Desk e nell'app Symbiodeck.
//   ManiUI.calibra(dove, manda)   finestra guidata: quattro angoli, cinque pizzichi, esito
//   ManiUI.scelte(dove, manda)    le stesse scelte in una finestra
//   ManiUI.modulo(manda)          l'elemento con le scelte, da mettere in una pagina
// `manda(dati)` spedisce un'azione a /api/holodesk/azione; senza dati legge /api/holodesk/stato. Restituisce una Promise.
(function () {
  "use strict";
  var CSS = ".mui-velo{position:fixed;inset:0;z-index:95;display:flex;align-items:center;justify-content:center;padding:20px;" +
    "background:rgba(6,8,14,.72)}" +
    ".mui-scheda{width:min(560px,100%);max-height:92vh;overflow:auto;background:#1a1d26;color:#f4f4f5;border:1px solid " +
    "rgba(255,255,255,.14);border-radius:18px;padding:22px 24px;font:14px/1.5 'Segoe UI',system-ui,sans-serif;box-shadow:0 24px 70px rgba(0,0,0,.55)}" +
    ".mui-scheda h2{margin:0 0 6px;font-size:19px;font-weight:650}.mui-scheda p{margin:0 0 14px;color:#b9bdc9}" +
    ".mui-riga{display:grid;grid-template-columns:1fr 226px;gap:4px 18px;align-items:center;padding:12px 0;border-top:1px solid rgba(255,255,255,.08)}" +
    ".mui-riga b{font-weight:600}.mui-riga small{grid-column:1;color:#9aa0ae;font-size:12.5px}" +
    ".mui-riga input[type=range],.mui-riga select{width:100%;accent-color:#35c8ff}" +
    ".mui-riga select{background:#10131b;color:inherit;border:1px solid rgba(255,255,255,.18);border-radius:9px;padding:7px 9px;font:inherit}" +
    ".mui-riga input[type=checkbox]{justify-self:end;width:20px;height:20px;accent-color:#35c8ff}" +
    ".mui-piede{display:flex;gap:10px;justify-content:flex-end;margin-top:18px;flex-wrap:wrap}" +
    ".mui-b{border:1px solid rgba(255,255,255,.18);background:transparent;color:inherit;border-radius:10px;padding:9px 16px;font:inherit;cursor:pointer}" +
    ".mui-b.si{background:#35c8ff;border-color:#35c8ff;color:#04202c;font-weight:650}.mui-b:focus-visible{outline:2px solid #fff;outline-offset:2px}" +
    ".mui-campo{position:relative;height:230px;border-radius:14px;background:#0e1119;border:1px solid rgba(255,255,255,.1);margin:0 0 14px;overflow:hidden}" +
    ".mui-ang{position:absolute;width:44px;height:44px;border:3px solid rgba(255,255,255,.28);border-radius:10px;transition:border-color .2s,background .2s}" +
    ".mui-ang.ok{border-color:#3ddc97;background:rgba(61,220,151,.22)}" +
    ".mui-mano{position:absolute;width:26px;height:26px;margin:-13px 0 0 -13px;border-radius:50%;border:3px solid #35c8ff;background:rgba(53,200,255,.25);transition:left .05s linear,top .05s linear}" +
    ".mui-pal{display:flex;gap:14px;justify-content:center;align-items:center;height:100%}" +
    ".mui-pal i{width:34px;height:34px;border-radius:50%;border:3px solid rgba(255,255,255,.25)}.mui-pal i.ok{background:#3ddc97;border-color:#3ddc97}" +
    ".mui-conto{position:absolute;right:12px;top:8px;font-variant-numeric:tabular-nums;color:#b9bdc9}";
  function el(tag, classe, testo) {
    var e = document.createElement(tag);
    if (classe) e.className = classe;
    if (testo != null) e.textContent = testo;
    return e;
  }
  function stile() {
    if (document.getElementById("mui-css")) return;
    var s = el("style"); s.id = "mui-css"; s.textContent = CSS; document.head.appendChild(s);
  }
  function finestra(dove, titolo, chiusa) {
    stile();
    var velo = el("div", "mui-velo"), sc = el("div", "mui-scheda"), prima = document.activeElement;
    sc.setAttribute("role", "dialog"); sc.setAttribute("aria-modal", "true"); sc.setAttribute("aria-label", titolo);
    function chiudi() {
      velo.remove(); document.removeEventListener("keydown", tasto, true);
      if (chiusa) chiusa();
      if (prima && prima.focus) prima.focus();
    }
    function tasto(ev) { if (ev.key === "Escape") { ev.stopPropagation(); ev.preventDefault(); chiudi(); } }
    document.addEventListener("keydown", tasto, true);
    velo.addEventListener("click", function (ev) { if (ev.target === velo) chiudi(); });
    velo.appendChild(sc); dove.appendChild(velo);
    return { scheda: sc, chiudi: chiudi };
  }
  function pulsante(testo, si, fn) {
    var b = el("button", "mui-b" + (si ? " si" : ""), testo); b.type = "button"; b.onclick = fn; return b;
  }
  function riga(titolo, aiuto, controllo) {
    var r = el("label", "mui-riga");
    r.appendChild(el("b", "", titolo)); r.appendChild(controllo); r.appendChild(el("small", "", aiuto));
    return r;
  }
  function cursore(min, max, passo) {
    var i = el("input"); i.type = "range"; i.min = min; i.max = max; i.step = passo; return i;
  }
  function scegli(voci) {
    var s = el("select");
    voci.forEach(function (v) { var o = el("option", "", v[1]); o.value = v[0]; s.appendChild(o); });
    return s;
  }

  function modulo(manda) {
    stile();
    var box = el("div"), pre = cursore(0, 85, 5), amp = cursore(2, 6, 0.25), pug = el("input"), vedi = el("input"),
        mano = scegli([["auto", "Automatica"], ["destra", "Destra"], ["sinistra", "Sinistra"]]),
        sosta = scegli([["0", "Spento"], ["0.8", "Dopo 0,8 secondi"], ["1.2", "Dopo 1,2 secondi"], ["2", "Dopo 2 secondi"]]),
        due = scegli([["zoom", "Ingrandire e rimpicciolire"], ["dita", "Due dita vere (app touch)"], ["finestra", "Ridimensionare la finestra"]]);
    pug.type = vedi.type = "checkbox";
    box.appendChild(riga("Mostra la mano", "La tua mano di vetro accanto al puntatore, come sui visori. Spenta, resta solo il puntatore.", vedi));
    box.appendChild(riga("Precisione quando rallenti", "Più è alta, meno strada fa il puntatore mentre miri con calma.", pre));
    box.appendChild(riga("Ampiezza del movimento", "A sinistra basta muovere poco la mano, a destra serve un gesto più largo ma più preciso.", amp));
    box.appendChild(riga("Mano che punta", "Con due mani davanti alla webcam, quale guida il puntatore.", mano));
    box.appendChild(riga("Clic a sosta", "Clicca da solo quando il puntatore resta fermo: comodo se il pizzico ti riesce male.", sosta));
    box.appendChild(riga("Pugno per spostare le finestre", "Pugno fermo su una finestra: la prende. Aprendo la mano la lasci.", pug));
    box.appendChild(riga("Due mani in pizzico", "Che cosa fanno allontanandosi e avvicinandosi.", due));
    function mostra(s) {
      if (!s) return;
      pre.value = Math.round(s.precisione * 100); amp.value = s.k_palmi; mano.value = s.mano; pug.checked = !!s.pugno_finestre; vedi.checked = s.mostra_mano !== false;
      due.value = s.modalita_zoom;
      sosta.value = ["0.8", "1.2", "2"].reduce(function (m, v) {
        return s.sosta_s && (m === "0" || Math.abs(v - s.sosta_s) < Math.abs(m - s.sosta_s)) ? v : m; }, "0");
    }
    function salva(k, v) { var s = {}; s[k] = v; manda({ azione: "mani", scelte: s }).then(function (r) { mostra(r.scelte); }); }
    pre.onchange = function () { salva("precisione", pre.value / 100); };
    amp.onchange = function () { salva("k_palmi", +amp.value); };
    mano.onchange = function () { salva("mano", mano.value); };
    sosta.onchange = function () { salva("sosta_s", +sosta.value); };
    pug.onchange = function () { salva("pugno_finestre", pug.checked); };
    vedi.onchange = function () { salva("mostra_mano", vedi.checked); };
    due.onchange = function () { salva("modalita_zoom", due.value); };
    box.aggiorna = function () { return manda().then(function (d) { mostra((d.mouse_vr || {}).scelte); }); };
    box.aggiorna();
    return box;
  }

  function scelte(dove, manda) {
    var f = finestra(dove, "Le mani"), m = modulo(manda), p = el("div", "mui-piede");
    f.scheda.appendChild(el("h2", "", "Le mani"));
    f.scheda.appendChild(el("p", "", "Ogni scelta vale subito: prova mentre la cambi."));
    f.scheda.appendChild(m);
    p.appendChild(pulsante("Torna come all'inizio", false, function () {
      manda({ azione: "mani", scelte: { precisione: 0.6, k_palmi: 3.5, mano: "auto", sosta_s: 0, pugno_finestre: true, mostra_mano: true, modalita_zoom: "zoom" } })
        .then(function () { return manda({ azione: "calibra_azzera" }); }).then(m.aggiorna);
    }));
    p.appendChild(pulsante("Calibra la tua mano", false, function () { f.chiudi(); calibra(dove, manda); }));
    p.appendChild(pulsante("Fatto", true, f.chiudi));
    f.scheda.appendChild(p);
  }

  function calibra(dove, manda) {
    var giro = 0, viva = true;
    var f = finestra(dove, "Calibra la tua mano", function () { viva = false; clearInterval(giro); });
    var sc = f.scheda;
    function pagina(titolo, testo, mezzo, pulsanti) {
      sc.textContent = "";
      sc.appendChild(el("h2", "", titolo)); sc.appendChild(el("p", "", testo));
      if (mezzo) sc.appendChild(mezzo);
      var p = el("div", "mui-piede");
      (pulsanti || []).forEach(function (b) { p.appendChild(b); });
      sc.appendChild(p);
      if (pulsanti && pulsanti.length) pulsanti[pulsanti.length - 1].focus();
    }
    function inizio() {
      pagina("Calibra la tua mano", "Dura venti secondi. Siediti dove usi di solito il PC, con la webcam accesa e la mano ben visibile. " +
        "Prima porti la mano ai quattro angoli, poi fai cinque pizzichi.", null,
        [pulsante("Non ora", false, f.chiudi), pulsante("Comincia", true, parti)]);
    }
    function errore(t) {
      pagina("Non è riuscita", t, null, [pulsante("Chiudi", false, f.chiudi), pulsante("Riprova", true, parti)]);
    }
    function parti() {
      pagina("Accendo la webcam…", "Un momento.", null, []);
      manda().then(function (d) {
        if (d.holodesk_attivo) return null;
        return manda({ azione: "avvia" }).then(function () { return new Promise(function (ok) { setTimeout(ok, 2500); }); });
      }).then(function () { return manda({ azione: "calibra", secondi: 8, pizzichi: true }); }).then(function (r) {
        if (!viva) return;
        if (!r || !r.ok) { errore((r && r.errore) || "Calibrazione non partita."); return; }
        segui();
      });
    }
    function segui() {
      var fase = "", campo = null, mano = null, angoli = [], palle = [], conto = null, vuoti = 0, lim = null;
      function angoliPagina() {
        campo = el("div", "mui-campo"); conto = el("span", "mui-conto"); mano = el("span", "mui-mano"); mano.hidden = true;
        [["left", "top"], ["right", "top"], ["left", "bottom"], ["right", "bottom"]].forEach(function (a) {
          var q = el("span", "mui-ang"); q.style[a[0]] = "12px"; q.style[a[1]] = "12px"; angoli.push(q); campo.appendChild(q);
        });
        campo.appendChild(mano); campo.appendChild(conto);
        pagina("Porta la mano ai quattro angoli", "Muovila fin dove ti è comodo: quella zona diventerà tutto lo schermo.", campo, []);
      }
      function pizzichiPagina() {
        var c = el("div", "mui-campo"), f5 = el("div", "mui-pal");
        for (var i = 0; i < 5; i++) { palle.push(el("i")); f5.appendChild(palle[i]); }
        c.appendChild(f5);
        pagina("Ora fai cinque pizzichi", "Unisci pollice e indice e riaprili, con calma, come per cliccare.", c, []);
      }
      giro = setInterval(function () {
        manda().then(function (d) {
          if (!viva) return;
          var c = d.calibrazione || {};
          if (!c.in_corso) {
            clearInterval(giro);
            var u = c.ultima || {};
            if (!u.ok) { errore(u.errore || "Calibrazione non riuscita."); return; }
            pagina("Fatto", u.pizzico === false
              ? "La zona è pronta. Ho visto pochi pizzichi, quindi per il clic restano le misure di prima: puoi riprovare quando vuoi."
              : "Holo Desk e Touch OS ora sono regolati sulla tua mano.", null,
              [pulsante("Riprova", false, parti), pulsante("Chiudi", true, f.chiudi)]);
            return;
          }
          if (c.fase !== fase) { fase = c.fase; if (fase === "zona") angoliPagina(); else pizzichiPagina(); }
          if (fase === "zona") {
            conto.textContent = Math.ceil(c.secondi_rimasti) + " s";
            var m = (d.mani || [])[0];
            mano.hidden = !m;
            if (!m) { vuoti++; return; }
            var x = m.cursore[0], y = m.cursore[1];
            lim = lim ? [Math.min(lim[0], x), Math.max(lim[1], x), Math.min(lim[2], y), Math.max(lim[3], y)] : [x, x, y, y];
            var lx = Math.max(0.12, lim[1] - lim[0]), ly = Math.max(0.12, lim[3] - lim[2]);
            var px = Math.min(1, Math.max(0, (x - lim[0]) / lx)), py = Math.min(1, Math.max(0, (y - lim[2]) / ly));
            mano.style.left = (4 + 92 * px) + "%"; mano.style.top = (8 + 84 * py) + "%";
            if (lim[1] - lim[0] > 0.1 && lim[3] - lim[2] > 0.08)
              angoli.forEach(function (q, i) {
                if ((i % 2 ? px > 0.75 : px < 0.25) && (i > 1 ? py > 0.7 : py < 0.3)) q.classList.add("ok");
              });
          } else palle.forEach(function (p, i) { p.classList.toggle("ok", i < (c.pizzichi || 0)); });
        });
      }, 120);
    }
    inizio();
  }
  window.ManiUI = { calibra: calibra, scelte: scelte, modulo: modulo };
})();
