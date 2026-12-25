(function () {
  var mode = "system";
  try {
    mode = localStorage.getItem("theme") || "system";
  } catch (error) {
    mode = "system";
  }
  var light = mode === "light" || (mode === "system" && window.matchMedia("(prefers-color-scheme: light)").matches);
  document.documentElement.dataset.theme = light ? "light" : "dark";
})();
