/* Vetro (dal 2026-12-16): decide se le superfici di vetro sfocano davvero quello che hanno dietro.
   La sfocatura (backdrop-filter) è bella ma pesa: sul vecchio SHIELD Tablet il WebView deve restare fluido, quindi lì
   resta il vetro «finto» (trasparenze, riflessi e bordi di luce, senza sfocare). Vero: app desktop, iPhone, Quest e
   tablet recenti. Si può forzare con localStorage.vetro = "si" | "no". Classe html.vetro-vero; html.vetro sempre. */
(function () {
  var html = document.documentElement;
  html.classList.add("vetro");
  var scelta = null;
  try { scelta = localStorage.getItem("vetro"); } catch (e) { /* WebView senza localStorage */ }
  var supporta = window.CSS && CSS.supports &&
    (CSS.supports("backdrop-filter", "blur(2px)") || CSS.supports("-webkit-backdrop-filter", "blur(2px)"));
  var ua = navigator.userAgent || "";
  var android = /Android/i.test(ua);
  var versione = parseInt((ua.match(/Android (\d+)/) || [0, 99])[1], 10);
  var debole = android && (versione < 10 || (navigator.hardwareConcurrency || 4) <= 4);
  var meno = window.matchMedia && (matchMedia("(prefers-reduced-transparency: reduce)").matches ||
    matchMedia("(prefers-reduced-motion: reduce)").matches);
  var vero = scelta === "si" ? !!supporta : scelta === "no" ? false : !!supporta && !debole && !meno;
  if (vero) html.classList.add("vetro-vero");
})();
