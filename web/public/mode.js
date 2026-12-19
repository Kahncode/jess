// The mode, light or dark, set on <html> as data-mode before the first paint: the saved choice, else light.
// A blocking classic script, so the page never shows the other mode first. Whatever saves the choice uses this key.
(function () {
  var saved = null;
  try {
    saved = window.localStorage.getItem("jess-mode");
  } catch (error) {
    saved = null;
  }
  document.documentElement.setAttribute("data-mode", saved === "dark" ? "dark" : "light");
})();
