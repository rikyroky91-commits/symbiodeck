// Tour guidato e guida di ogni funzione dell'app Symbiodeck.
//   Guida.tour(passi, {fine})   passi: [{pagina, su: "selettore", titolo, testo}]; senza «su» la scheda sta al centro
//   Guida.apri(f, azioni)       la scheda di una funzione del catalogo, con passi, frasi da provare e consiglio
(function () {
  "use strict";
  function el(tag, classe, testo) {
    var e = document.createElement(tag);
    if (classe) e.className = classe;
    if (testo != null) e.textContent = testo;
    return e;
  }
  function b(testo, si, fn) { var x = el("button", "b" + (si ? " si" : ""), testo); x.type = "button"; x.onclick = fn; return x; }
  function visibile(q) {
    var e = q && document.querySelector(q);
    if (!e) return null;
    var r = e.getBoundingClientRect();
    return r.width && r.height ? e : null;
  }

  var aperto = null;
  function tour(passi, opz) {
    if (aperto) aperto(false);
    var i = 0, prima = document.activeElement;
    var fermo = el("div", "tour-fermo"), buco = el("div", "tour-buco"), sch = el("div", "tour");
    sch.setAttribute("role", "dialog"); sch.setAttribute("aria-modal", "true");
    [fermo, buco, sch].forEach(function (x) { document.body.appendChild(x); });
    function posa() {
      var p = passi[i], e = visibile(p.su), m = 16, L = window.innerWidth, H = window.innerHeight;
      if (e) e.scrollIntoView({ block: "nearest" });
      var r = e ? e.getBoundingClientRect() : { left: L / 2, top: H / 2, width: 0, height: 0, right: L / 2, bottom: H / 2 };
      var x0 = Math.max(4, r.left - 6), y0 = Math.max(4, r.top - 6);
      buco.style.left = x0 + "px"; buco.style.top = y0 + "px";
      buco.style.width = (e ? Math.min(L - 4, r.right + 6) - x0 : 0) + "px";
      buco.style.height = (e ? Math.min(H - 4, r.bottom + 6) - y0 : 0) + "px";
      buco.style.opacity = 1;
      var w = sch.offsetWidth, h = sch.offsetHeight, x, y;
      if (!e) { x = (L - w) / 2; y = (H - h) / 2; }
      else if (r.right + m + w + 8 < L) { x = r.right + m; y = r.top; }          // a destra
      else if (r.bottom + m + h + 8 < H) { x = r.left; y = r.bottom + m; }       // sotto
      else if (r.top - m - h > 8) { x = r.left; y = r.top - m - h; }             // sopra
      else { x = r.right - w - m; y = r.bottom - h - m; }                        // dentro, in basso a destra
      sch.style.left = Math.max(8, Math.min(L - w - 8, x)) + "px";
      sch.style.top = Math.max(8, Math.min(H - h - 8, y)) + "px";
    }
    function mostra() {
      var p = passi[i], ultimo = i === passi.length - 1;
      if (p.pagina && opz.pagina) opz.pagina(p.pagina);
      sch.textContent = "";
      sch.setAttribute("aria-label", p.titolo);
      sch.appendChild(el("h2", "", p.titolo));
      sch.appendChild(el("p", "", p.testo));
      var piede = el("div", "piede"), conto = el("span", "", (i + 1) + " / " + passi.length);
      conto.setAttribute("data-no-tr", "");
      piede.appendChild(conto);
      if (i) piede.appendChild(b("Indietro", false, function () { i--; mostra(); }));
      else piede.appendChild(b("Più tardi", false, function () { chiudi(false); }));
      var av = b(ultimo ? "Fine" : i ? "Avanti" : "Comincia", true, function () { if (ultimo) chiudi(true); else { i++; mostra(); } });
      piede.appendChild(av);
      sch.appendChild(piede);
      posa();
      av.focus();
      setTimeout(posa, 60);      // la pagina appena mostrata prende posto
    }
    function tasto(e) {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); chiudi(false); }
      if (e.key === "ArrowRight" && i < passi.length - 1) { i++; mostra(); }
      if (e.key === "ArrowLeft" && i) { i--; mostra(); }
    }
    function chiudi(finito) {
      aperto = null;
      document.removeEventListener("keydown", tasto, true);
      window.removeEventListener("resize", posa);
      [fermo, buco, sch].forEach(function (x) { x.remove(); });
      if (prima && prima.focus) prima.focus();
      if (opz.fine) opz.fine(finito);
    }
    aperto = chiudi;
    document.addEventListener("keydown", tasto, true);
    window.addEventListener("resize", posa);
    mostra();
  }

  // azioni: {testi(f), foto(percorso), prova(frase), apri(f), acceso(f), cambia(f, si), vicina(f, passo)}
  function apri(f, az) {
    var vecchia = document.querySelector(".velo.v-guida"), prima = vecchia ? null : document.activeElement;
    if (vecchia) vecchia.remove();
    var t = az.testi(f), velo = el("div", "velo v-guida"), g = el("article", "guida"), d = el("div", "dentro");
    g.setAttribute("role", "dialog"); g.setAttribute("aria-modal", "true"); g.setAttribute("aria-label", t.nome);
    function chiudi() {
      velo.remove(); document.removeEventListener("keydown", tasto, true);
      if (prima && prima.focus) prima.focus();
    }
    function tasto(e) {
      if (!velo.isConnected) return document.removeEventListener("keydown", tasto, true);
      if (e.key === "Escape") { e.preventDefault(); chiudi(); }
    }
    document.addEventListener("keydown", tasto, true);
    velo.onclick = function (e) { if (e.target === velo) chiudi(); };
    if (f.foto) {
      var img = el("img"); img.alt = ""; img.src = az.foto(f.foto); img.onerror = function () { img.remove(); };
      g.appendChild(img);
    }
    d.appendChild(el("h2", "", t.nome));
    d.appendChild(el("div", "", t.breve));
    d.appendChild(el("h3", "", "Come si fa"));
    var ol = el("ol");
    t.passi.forEach(function (p) { var li = el("li"); li.appendChild(el("span", "", p)); ol.appendChild(li); });
    d.appendChild(ol);
    if (f.frasi.length) {
      d.appendChild(el("h3", "", "Prova a dire"));
      var fr = el("div", "azioni");
      f.frasi.forEach(function (x) {
        var q = el("button", "frase", x); q.type = "button"; q.setAttribute("data-no-tr", "");
        q.onclick = function () { chiudi(); az.prova(x); };
        fr.appendChild(q);
      });
      d.appendChild(fr);
    }
    if (t.serve.length) {
      d.appendChild(el("h3", "", "Che cosa serve"));
      var ul = el("ul", "serve");
      t.serve.forEach(function (x) { ul.appendChild(el("li", "", x)); });
      d.appendChild(ul);
    }
    if (t.trucco) d.appendChild(el("p", "consiglio", t.trucco));
    var piede = el("div", "piede"), sx = el("div", "azioni"), dx = el("div", "azioni");
    sx.appendChild(b("Precedente", false, function () { az.vicina(f, -1); }));
    sx.appendChild(b("Successiva", false, function () { az.vicina(f, 1); }));
    var acceso = az.acceso(f);
    if (acceso !== null) dx.appendChild(b(acceso ? "Spegni" : "Accendi", !acceso, function () { chiudi(); az.cambia(f, !acceso); }));
    if (f.apri) dx.appendChild(b("Apri", acceso !== false, function () { chiudi(); az.apri(f); }));
    dx.appendChild(b("Chiudi", false, chiudi));
    piede.appendChild(sx); piede.appendChild(dx);
    d.appendChild(piede);
    g.appendChild(d); velo.appendChild(g); document.body.appendChild(velo);
    dx.firstChild.focus();
  }
  window.Guida = { tour: tour, apri: apri, tourAperto: function () { return !!aperto; } };
})();
