/* Main window logic - a browser port of qtgui/main.py (instant search,
 * result list, selection, auto-pronunciation, navigation). */
(function () {
  "use strict";

  const $ = (s) => document.querySelector(s);
  const input = $("#q");
  const list = $("#results");
  const frame = $("#content");
  const statusEl = $("#status");
  const suggestEl = $("#suggest");
  const searchingEl = $("#searching");
  const LS = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* ignore */ } },
  };

  // Result item: [labelHtml, path, sortkey, prio]
  const state = {
    incr: null,      // incremental results (null = not available yet)
    fts: null,       // full-text results
    found: [],       // merged list currently displayed
    row: -1,         // selected row
    selectionPending: false,
    loadingPending: false,
    incrCtl: null,
    ftsCtl: null,
    updateTimer: null,
    searchingTimer: null,
    pronTimer: null,
    currentPath: null,
  };

  // ---- helpers ---------------------------------------------------------------

  function normalizeKey(s) {            // utils.text.normalize_index_key
    s = s.trim().toLowerCase().replace(/\u00a9/g, "c");
    return Array.from(s.normalize("NFKD")).filter((c) => /[\p{Ll}\p{Nd}]/u.test(c)).join("");
  }

  function incrDelay(count) {           // main._incr_delay_func
    const x = Math.max(0.3, Math.min(1, count / window.LDOCE.incrLimit));
    return Math.floor(100 * x);
  }

  function quickRatio(a, b) {           // difflib.SequenceMatcher.quick_ratio
    if (!a.length && !b.length) return 1;
    const counts = {};
    for (const c of a) counts[c] = (counts[c] || 0) + 1;
    let matches = 0;
    for (const c of b) {
      if (counts[c] > 0) { counts[c]--; matches++; }
    }
    return (2 * matches) / (a.length + b.length);
  }

  function showStatus(msg) {
    statusEl.textContent = msg || "";
    statusEl.hidden = !msg;
  }

  async function getJSON(url, signal) {
    const r = await fetch(url, { signal });
    let data = {};
    try { data = await r.json(); } catch (e) { /* ignore */ }
    if (!r.ok) {
      const err = new Error(data.error || r.statusText);
      err.setup = !!data.setup;
      throw err;
    }
    return data;
  }

  function handleError(e) {
    if (e.name === "AbortError") return;
    if (e.setup) { location.href = "/setup"; return; }
    showStatus(e.message);
  }

  // ---- search (MainWindow._instantSearch and friends) -----------------------------

  function instantSearch(opts) {
    opts = Object.assign({ pending: false, delay: true }, opts || {});
    const query = input.value;
    state.selectionPending = opts.pending;
    state.loadingPending = opts.pending;

    clearTimeout(state.searchingTimer);
    searchingEl.hidden = true;
    clearTimeout(state.updateTimer);
    if (state.incrCtl) state.incrCtl.abort();
    if (state.ftsCtl) state.ftsCtl.abort();
    state.incr = null;
    state.fts = null;
    suggestEl.hidden = true;
    showStatus("");
    updateButtons();

    if (!query.trim()) {
      updateIndex();
      return;
    }

    const wild = /[*?]/.test(query);
    const incrCtl = (state.incrCtl = new AbortController());

    const startFts = () => {
      const ctl = (state.ftsCtl = new AbortController());
      const params = new URLSearchParams({ q: query });
      if (wild) params.set("types", "hm");
      state.searchingTimer = setTimeout(() => { searchingEl.hidden = false; }, 200);
      getJSON("/api/fulltext?" + params, ctl.signal).then((data) => {
        clearTimeout(state.searchingTimer);
        searchingEl.hidden = true;
        state.fts = data.items;
        updateIndex();
      }).catch((e) => {
        clearTimeout(state.searchingTimer);
        searchingEl.hidden = true;
        handleError(e);
      });
    };

    if (wild) {
      state.incr = [];
      startFts();
      state.updateTimer = setTimeout(updateIndex, 0);
      return;
    }

    getJSON("/api/search?" + new URLSearchParams({ q: query }), incrCtl.signal).then((data) => {
      state.incr = data.items;
      startFts();
      state.updateTimer = setTimeout(updateIndex, opts.delay ? incrDelay(data.items.length) : 0);
    }).catch(handleError);
  }

  // Port of MainWindow._updateIndex
  function updateIndex() {
    const incr = state.incr;
    const full = state.fts;
    const query = input.value.trim();

    if (incr !== null && full !== null && incr.length === 0 && full.length === 0 &&
        query.split(/\s+/).length === 1 && query) {
      requestSuggestions(query);
    }

    const prev = state.row >= 0 ? state.found[state.row] : null;

    let found;
    if (incr && incr.length && full && full.length) {
      const closed = new Set(incr.map((it) => it[1]));
      found = incr.concat(full.filter((it) => !closed.has(it[1])));
    } else if (incr && incr.length) {
      found = incr.slice();
    } else if (full && full.length) {
      found = full.slice();
    } else {
      found = [];
    }
    state.found = found;

    list.innerHTML = found.map((it, i) =>
      '<li role="option" data-row="' + i + '">' + it[0] + "</li>").join("");

    state.row = -1;
    if (prev) {
      for (let i = 0; i < found.length; i++) {
        if (found[i][2] === prev[2] && found[i][3] === prev[3] && found[i][1] === prev[1]) {
          state.row = i;
          break;
        }
      }
    }
    syncSelectionWithFrame(false);
    if (state.row >= 0) markSelected(state.row, true); else list.parentElement.scrollTop = 0;

    if (state.selectionPending && found.length) {
      state.selectionPending = false;
      selectItemRelative(0, false);
    }
    if (state.loadingPending && found.length) {
      state.loadingPending = false;
      loadItem();
    }
  }

  async function requestSuggestions(word) {
    try {
      const data = await getJSON("/api/suggest?" + new URLSearchParams({ q: word }));
      if (input.value.trim() !== word || !data.words.length) return;
      suggestEl.innerHTML = "Did you mean: " + data.words.map((w) =>
        '<a href="#" data-word="' + w.replace(/"/g, "&quot;") + '">' +
        w.replace(/&/g, "&amp;").replace(/</g, "&lt;") + "</a>").join(", ");
      suggestEl.hidden = false;
    } catch (e) { /* ignore */ }
  }

  suggestEl.addEventListener("click", (ev) => {
    const a = ev.target.closest("a[data-word]");
    if (!a) return;
    ev.preventDefault();
    input.value = a.dataset.word;
    instantSearch({ pending: true, delay: false });
  });

  // ---- selection (selectItemRelative / _loadItem) -------------------------------

  function markSelected(row, scroll) {
    const prev = list.querySelector("li.sel");
    if (prev) prev.classList.remove("sel");
    state.row = row;
    const li = list.querySelector('li[data-row="' + row + '"]');
    if (li) {
      li.classList.add("sel");
      if (scroll) li.scrollIntoView({ block: "nearest" });
    }
  }

  function selectItemRelative(rel, load) {
    if (load === undefined) load = true;
    const found = state.found;
    if (!found.length) { state.selectionPending = true; return; }

    if (state.row === -1 || document.activeElement === input) {
      // prefix / exact match first
      const text = normalizeKey(input.value).toLowerCase();
      for (let i = 0; i < found.length; i++) {
        if (found[i][2].toLowerCase().startsWith(text)) {
          markSelected(i, true);
          if (load) loadItem(i);
          return;
        }
      }
      // otherwise the most similar item
      let row = -1, best = 0;
      for (let i = 0; i < found.length; i++) {
        const r = quickRatio(text, found[i][2]);
        if (r > best) { best = r; row = i; }
      }
      if (row >= 0) { markSelected(row, true); if (load) loadItem(row); }
    } else {
      const row = Math.max(0, Math.min(found.length - 1, state.row + rel));
      if (row !== state.row) { markSelected(row, true); if (load) loadItem(row); }
    }
  }

  function loadItem(row) {
    if (row === undefined) row = state.row;
    if (!state.found.length) { state.loadingPending = true; return; }
    if (row >= 0 && row < state.found.length) {
      const url = "/dict" + state.found[row][1];
      if (currentFramePath() !== url) frame.contentWindow.location.assign(url);
    }
  }

  function currentFramePath() {
    try {
      const l = frame.contentWindow.location;
      return decodeURI(l.pathname + l.hash);
    } catch (e) { return null; }
  }

  list.addEventListener("click", (ev) => {
    const li = ev.target.closest("li[data-row]");
    if (!li) return;
    const row = parseInt(li.dataset.row, 10);
    markSelected(row, false);
    loadItem(row);
  });

  function syncSelectionWithFrame(scroll) {
    const cur = state.currentPath;
    if (!cur) return;
    for (let i = 0; i < state.found.length; i++) {
      if ("/dict" + state.found[i][1] === cur) {
        markSelected(i, scroll !== false);
        return;
      }
    }
  }

  // ---- search box / keyboard -----------------------------------------------------

  input.addEventListener("input", () => {
    instantSearch();
  });

  input.addEventListener("keydown", (ev) => {
    const ctrl = ev.ctrlKey || ev.metaKey;
    const down = ev.key === "ArrowDown" || (ctrl && ev.key === "j") || (ev.key === "Enter" && !ev.shiftKey);
    const up = ev.key === "ArrowUp" || (ctrl && ev.key === "k") || (ev.key === "Enter" && ev.shiftKey);
    if (down || up) {
      ev.preventDefault();
      selectItemRelative(down ? 1 : -1);   // with the box focused: prefix/exact match
      input.blur();                        // focus moves to the list, like the Qt window
    }
  });

  function handleKey(k) {
    // Typing anywhere outside the box focuses it (as in the Qt window).
    const noMod = !k.ctrl && !k.meta && !k.alt;
    if (k.key === "ArrowDown" || (k.ctrl && k.key === "j") || (k.key === "Enter" && !k.shift)) {
      selectItemRelative(1); return true;
    }
    if (k.key === "ArrowUp" || (k.ctrl && k.key === "k") || (k.key === "Enter" && k.shift)) {
      selectItemRelative(-1); return true;
    }
    if (noMod && k.key === "Backspace") {
      input.focus();
      input.value = input.value.slice(0, -1);
      instantSearch();
      return true;
    }
    if (noMod && k.key.length === 1 && /[\p{L}\p{N}]/u.test(k.key)) {
      input.focus();
      input.value = k.key;
      instantSearch();
      return true;
    }
    return false;
  }

  document.addEventListener("keydown", (ev) => {
    const t = ev.target;
    if (t && ["INPUT", "SELECT", "TEXTAREA", "BUTTON", "A", "IFRAME"].indexOf(t.tagName) >= 0) return;
    if (handleKey({ key: ev.key, ctrl: ev.ctrlKey || ev.metaKey, alt: ev.altKey, shift: ev.shiftKey })) ev.preventDefault();
  });

  // ---- toolbar ---------------------------------------------------------------------

  function updateButtons() {
    const has = !!input.value.trim();
    $("#btn-examples").disabled = !has;
    $("#btn-definitions").disabled = !has;
  }

  function webSearch(mode) {
    const q = input.value.trim();
    if (!q) return;
    frame.contentWindow.location.assign("/search?" + new URLSearchParams({ phrase: q, mode: mode }));
  }
  $("#btn-examples").addEventListener("click", () => webSearch("examples"));
  $("#btn-definitions").addEventListener("click", () => webSearch("definitions"));
  $("#btn-advanced").addEventListener("click", () => frame.contentWindow.location.assign("/advanced"));
  $("#btn-back").addEventListener("click", () => frame.contentWindow.history.back());
  $("#btn-forward").addEventListener("click", () => frame.contentWindow.history.forward());

  $("#btn-selection").addEventListener("click", () => {
    let text = "";
    try { text = frame.contentWindow.getSelection().toString().trim(); } catch (e) { /* ignore */ }
    if (!text) return;
    if (text.length > 100) text = text.slice(0, 100).replace(/\s+\S*$/, "");  // searchSelectedText
    input.value = text;
    instantSearch({ pending: true, delay: false });
  });

  // zoom (shared with bridge.js through localStorage)
  function applyZoom() {
    const z = parseFloat(LS.get("ldoce.zoom", "1")) || 1;
    try { frame.contentDocument.documentElement.style.zoom = z; } catch (e) { /* ignore */ }
  }
  function setZoom(delta) {
    const z = Math.max(0.5, Math.min(3, (parseFloat(LS.get("ldoce.zoom", "1")) || 1) + delta));
    LS.set("ldoce.zoom", z.toFixed(2));
    applyZoom();
  }
  $("#zoom-in").addEventListener("click", () => setZoom(0.1));
  $("#zoom-out").addEventListener("click", () => setZoom(-0.1));

  // auto pronunciation
  const autopron = $("#autopron");
  autopron.value = LS.get("ldoce.autopron", "");
  autopron.addEventListener("change", () => LS.set("ldoce.autopron", autopron.value));
  let pronAudio = null;
  function autoPlay(meta) {
    const lang = autopron.value;
    if (lang !== "US" && lang !== "GB") return;
    const name = lang === "US" ? meta.us : meta.gb;
    if (!name) return;
    clearTimeout(state.pronTimer);
    state.pronTimer = setTimeout(() => {
      if (pronAudio) pronAudio.pause();
      pronAudio = new Audio("/audio/" + lang.toLowerCase() + "_hwd_pron/" + encodeURIComponent(name));
      pronAudio.play().catch(() => { /* autoplay blocked */ });
    }, 500);   // _INTERVAL_AUTO_PRON
  }

  // ---- messages from the content frame (see bridge.js) -------------------------------

  window.addEventListener("message", (ev) => {
    if (ev.origin !== location.origin || !ev.data || typeof ev.data !== "object") return;
    const d = ev.data;
    switch (d.type) {
      case "ldoce-loaded":
        state.currentPath = decodeURI(d.path);
        document.title = (d.title ? d.title + " - " : "") + "LDOCE5 Viewer";
        applyZoom();
        syncSelectionWithFrame(true);
        autoPlay(d);
        if (d.sidebar) {
          input.value = d.phrase || "";
          sidebarFullSearch(d.phrase || "", d.filters || "");
        }
        break;
      case "ldoce-lookup":
        input.value = d.q || "";
        instantSearch({ pending: true, delay: false });
        break;
      case "ldoce-key":
        handleKey(d);
        break;
    }
  });

  // MainWindow.fullSearch(): headword search with filters, not merged
  function sidebarFullSearch(phrase, filters) {
    if (state.ftsCtl) state.ftsCtl.abort();
    const ctl = (state.ftsCtl = new AbortController());
    state.incr = [];
    state.fts = null;
    state.selectionPending = false;
    state.loadingPending = false;
    updateButtons();
    const params = new URLSearchParams({ q: phrase, types: "hm", limit: "none" });
    if (filters) params.set("filters", filters);
    searchingEl.hidden = false;
    getJSON("/api/fulltext?" + params, ctl.signal).then((data) => {
      searchingEl.hidden = true;
      state.incr = [];
      state.fts = data.items;
      updateIndex();
    }).catch((e) => { searchingEl.hidden = true; handleError(e); });
  }

  // ---- start ---------------------------------------------------------------------------

  updateButtons();
  if (input.value.trim()) instantSearch({ pending: window.LDOCE.go, delay: false });
  frame.addEventListener("load", applyZoom);
})();
