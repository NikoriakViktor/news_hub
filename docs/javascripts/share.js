/* «Поділитися»: копіювання посилання і системне меню (Web Share API).
   Делегування на document, тож працює і після миттєвої навігації (navigation.instant). */
(function () {
  function bar(el) { return el.closest(".nk-share"); }

  function showNative() {
    if (!navigator.share) return;
    document.querySelectorAll(".nk-share__native[hidden]").forEach(function (b) { b.hidden = false; });
  }

  function status(box, text) {
    var s = box.querySelector(".nk-share__status");
    if (!s) return;
    s.textContent = text;
    clearTimeout(s._t);
    s._t = setTimeout(function () { s.textContent = ""; }, 2500);
  }

  function copy(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise(function (resolve, reject) {
      var ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy") ? resolve() : reject(); } catch (e) { reject(e); }
      document.body.removeChild(ta);
    });
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest(".nk-share__copy, .nk-share__native");
    if (!button) return;
    var box = bar(button);
    var url = box.getAttribute("data-nk-share-url");
    var title = box.getAttribute("data-nk-share-title");
    if (button.classList.contains("nk-share__copy")) {
      copy(url).then(function () { status(box, button.getAttribute("data-nk-done")); }, function () { window.prompt(title, url); });
    } else {
      navigator.share({ title: title, url: url }).catch(function () { /* закрили меню — нічого не робимо */ });
    }
  });

  if (window.document$ && window.document$.subscribe) window.document$.subscribe(showNative);
  else if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", showNative);
  else showNative();
})();
