/* Injected into every dictionary page (entries, search results, about).
 * It provides what Qt's custom URL schemes and QWebEngineView did:
 *   - audio:  links play the MP3 in the browser (QMediaPlayer in Qt)
 *   - lookup: links fill the search box of the main window
 *   - tells the main window which page was loaded (title, pronunciations)
 */
(function () {
  "use strict";

  var framed = window.top !== window;

  function post(msg) {
    try { window.top.postMessage(msg, location.origin); } catch (e) { /* ignore */ }
  }

  // ---- zoom (set from the main window's A-/A+ buttons) ----
  try {
    var z = parseFloat(localStorage.getItem("ldoce.zoom"));
    if (z && z !== 1) document.documentElement.style.zoom = z;
  } catch (e) { /* ignore */ }

  // ---- audio ----
  var player = null;
  function play(url) {
    if (player) { try { player.pause(); } catch (e) { /* ignore */ } }
    player = new Audio(url);
    player.play().catch(function () { /* blocked or missing */ });
  }

  document.addEventListener("click", function (ev) {
    if (ev.defaultPrevented || ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
    var a = ev.target.closest ? ev.target.closest("a") : null;
    if (!a) return;
    var href = a.getAttribute("href") || "";

    if (a.classList.contains("audio") || href.indexOf("/audio/") === 0) {
      ev.preventDefault();
      play(href);
      return;
    }

    if (href.indexOf("/lookup?") === 0 && framed) {
      ev.preventDefault();
      var q = new URL(a.href, location.href).searchParams.get("q") || "";
      post({ type: "ldoce-lookup", q: q });
      return;
    }

    if (a.classList.contains("external")) {
      a.target = "_blank";
      a.rel = "noopener noreferrer";
    }
  }, true);

  // ---- typing in the entry starts a new search (as in the Qt window) ----
  if (framed) {
    document.addEventListener("keydown", function (ev) {
      if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
      var t = ev.target;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT")) return;
      if (ev.key === "Backspace" || (ev.key.length === 1 && /[\p{L}\p{N}]/u.test(ev.key))) {
        ev.preventDefault();
        post({ type: "ldoce-key", key: ev.key });
      }
    });
  }

  // ---- report the loaded page to the main window ----
  // (only for the top-level frame content, not for nested colorbox iframes)
  if (window.parent === window.top && framed) {
    window.addEventListener("load", function () {
      function meta(name) {
        var m = document.querySelector('meta[name="' + name + '"]');
        return m ? m.getAttribute("content") : "";
      }
      var params = new URLSearchParams(location.search);
      post({
        type: "ldoce-loaded",
        path: location.pathname + location.hash,
        title: document.title,
        gb: meta("gb_pron"),
        us: meta("us_pron"),
        sidebar: !!meta("ldoce-sidebar"),
        phrase: params.get("phrase") || "",
        filters: params.get("filters") || ""
      });
    });
  }
})();
