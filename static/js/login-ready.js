(function () {
  var r = document.documentElement;
  var go = function () { requestAnimationFrame(function () { r.classList.add("ready"); }); };
  if (document.readyState === "complete") go(); else addEventListener("load", go);
  setTimeout(function () { r.classList.add("ready"); }, 3500);
})();
