// Lingue delle pagine (tablet, impostazioni, configurazione guidata, Jarvis XR). I testi sono scritti in italiano;
// qui si traducono nella lingua scelta sul PC (config.json "lingua", GET /lingua.json) con web/lingue/<codice>.json:
// { "frase italiana": "traduzione" }. Una frase con parti che cambiano usa {0}, {1}…: "Abbinamento aperto ({0} min)".
// Si traduce tutto quello che compare nella pagina, anche dopo (MutationObserver): testi, placeholder, title, alt,
// aria-label. window.T(testo) serve a chi disegna testo fuori dalla pagina (le tele di Jarvis XR).
(function () {
  "use strict";
  function leggi(url) {
    try {
      var x = new XMLHttpRequest();
      x.open("GET", url, false);   // sincrono apposta: le pagine partono già tradotte, senza lampeggiare in italiano
      x.send();
      if (x.status === 200) return JSON.parse(x.responseText);
    } catch (e) { /* senza server si resta in italiano */ }
    return null;
  }
  var info = leggi("/lingua.json") || {};
  var L = info.lingua || "it";
  var D = L === "it" ? {} : (leggi("/lingue/" + L + ".json") || {});
  var esatte = new Map(), modelli = [];
  Object.keys(D).forEach(function (k) {
    if (k.charAt(0) === "_") return;
    if (/\{\d\}/.test(k)) {
      var re = k.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{(\d)\}/g, "(.+?)");
      var ordine = (k.match(/\{\d\}/g) || []).map(function (x) { return +x.charAt(1); });
      modelli.push({ re: new RegExp("^" + re + "$"), a: D[k], ordine: ordine });
    } else esatte.set(k, D[k]);
  });
  modelli.sort(function (x, y) { return y.re.source.length - x.re.source.length; });   // prima i più lunghi

  function cerca(t) {
    if (esatte.has(t)) return esatte.get(t);
    for (var i = 0; i < modelli.length; i++) {
      var m = modelli[i].re.exec(t);
      if (m) {
        var valori = {};
        modelli[i].ordine.forEach(function (n, j) { valori[n] = m[j + 1]; });
        return modelli[i].a.replace(/\{(\d)\}/g, function (_, n) { return valori[n] != null ? T(valori[n]) : ""; });
      }
    }
    return null;
  }
  var DAVANTI = /^([^\p{L}\p{N}"'«“(¿¡]+)([\s\S]*)$/u;   // emoji e simboli davanti: "📲 Apri l'abbinamento"
  function T(s) {
    if (L === "it" || s == null) return s;
    s = String(s);
    var t = s.trim();
    if (!t || t.length > 2000) return s;
    // le frasi lunghe nell'HTML vanno a capo: "trova\n      questo PC" si cerca come "trova questo PC"
    var chiave = t.replace(/\s+/g, " ");
    var r = cerca(chiave);
    if (r == null) {
      var m = DAVANTI.exec(chiave);
      if (m && m[2]) {
        var dentro = m[2].replace(/[\s:]+$/, ""), coda = m[2].slice(dentro.length);
        var c = cerca(dentro);
        if (c != null) r = m[1] + c + coda;
      }
    }
    if (r == null) return s;
    var i = s.indexOf(t);
    return s.slice(0, i) + r + s.slice(i + t.length);
  }

  var NO = { SCRIPT: 1, STYLE: 1, TEXTAREA: 1, CODE: 1, KBD: 1, PRE: 1 };
  var fatti = new WeakMap();   // nodo -> ultimo testo tradotto (per non ritradurre il proprio risultato)
  function testo(n) {
    var p = n.parentNode;
    if (!p || NO[p.nodeName] || (p.closest && p.closest("[data-no-tr],[contenteditable]"))) return;
    var v = n.nodeValue;
    if (fatti.get(n) === v) return;
    var r = T(v);
    fatti.set(n, r);
    if (r !== v) n.nodeValue = r;
  }
  var ATTR = ["placeholder", "title", "aria-label", "alt"];
  function attributi(el) {
    if (el.closest && el.closest("[data-no-tr]")) return;
    ATTR.forEach(function (a) {
      var v = el.getAttribute(a);
      if (v) { var r = T(v); if (r !== v) el.setAttribute(a, r); }
    });
    if (el.nodeName === "INPUT" && /^(button|submit)$/.test(el.type) && el.value) {
      var r = T(el.value); if (r !== el.value) el.value = r;
    }
  }
  function albero(radice) {
    if (radice.nodeType === 3) return testo(radice);
    if (radice.nodeType !== 1 || NO[radice.nodeName]) return;
    attributi(radice);
    var w = document.createTreeWalker(radice, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (var n = w.nextNode(); n; n = w.nextNode()) {
      if (n.nodeType === 3) testo(n); else attributi(n);
    }
  }
  function avvia() {
    document.documentElement.lang = L;
    if (document.title) document.title = T(document.title);
    if (L === "it") return;
    albero(document.body);
    new MutationObserver(function (cambi) {
      cambi.forEach(function (c) {
        if (c.type === "characterData") testo(c.target);
        else if (c.type === "attributes") attributi(c.target);
        else c.addedNodes.forEach(albero);
      });
    }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true,
                                attributeFilter: ATTR });
  }
  window.T = T;
  window.LINGUA = L;
  window.LINGUE = info.lingue || { it: "Italiano" };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", avvia); else avvia();
})();
