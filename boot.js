/* Runs before first paint: enables scroll-reveal styles and restores the saved accent colour. */
(function () {
  var d = document.documentElement;
  d.classList.add("js");
  try {
    var a = localStorage.getItem("oblivionx_accent");
    if (a === "violet" || a === "crimson") d.setAttribute("data-accent", a);
  } catch (e) { /* storage unavailable */ }
})();
