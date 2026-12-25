// Loaded as a separate file (the CSP forbids inline scripts). Keeps the theme and the style from flashing when the page opens.
(function () {
  // Background of each style [light, dark]; the first one = the default style. Must match src/skins.ts (guarded by skins.test.ts).
  var SKINS = {
    studio: ["#e9e8e4", "#1a1a19"],
    kertas: ["#f6f1e7", "#1b1813"],
    bengkel: ["#fffdf5", "#14140f"],
    mesin: ["#efeae0", "#15130f"],
    kaca: ["#eef3f1", "#0c1a18"],
    terakota: ["#f3ebe1", "#19110d"],
    laut: ["#f1efe8", "#0a111c"]
  };
  var pref = "system";
  var skin = null;
  try {
    pref = localStorage.getItem("panel-theme") || "system";
    skin = localStorage.getItem("panel-skin");
  } catch (e) {}
  if (!skin || !Object.prototype.hasOwnProperty.call(SKINS, skin)) skin = "studio";
  var dark = pref === "dark" || (pref === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  var el = document.documentElement;
  el.setAttribute("data-theme", dark ? "dark" : "light");
  el.setAttribute("data-pref", pref);
  el.setAttribute("data-skin", skin);
  var meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", SKINS[skin][dark ? 1 : 0]);
})();
