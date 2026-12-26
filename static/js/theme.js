/* Charge avant l'affichage pour eviter un flash clair en theme sombre. */
(function () {
  var racine = document.documentElement;
  var sombre = window.matchMedia("(prefers-color-scheme: dark)");
  window.appliquerTheme = function (preference) {
    racine.dataset.themePref = preference;
    racine.dataset.bsTheme = preference === "dark" || (preference === "auto" && sombre.matches) ? "dark" : "light";
    document.dispatchEvent(new CustomEvent("theme-change"));
  };
  window.appliquerTheme(racine.dataset.themePref || "auto");
  sombre.addEventListener("change", function () { if (racine.dataset.themePref === "auto") window.appliquerTheme("auto"); });
})();
