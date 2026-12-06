(function () {
  "use strict";
  var $ = function (s) { return document.querySelector(s); };
  var pathEl = $("#path"), stateEl = $("#path-state"), startBtn = $("#start");
  var cancelBtn = $("#cancel"), logEl = $("#log"), doneEl = $("#done");
  var existingBtn = $("#existing");
  var timer = null, since = 0, checkTimer = null;

  function post(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().then(function (d) { return { ok: r.ok, data: d }; });
    });
  }

  function validate() {
    var p = pathEl.value.trim();
    if (!p) { stateEl.textContent = ""; startBtn.disabled = true; return; }
    post("/api/index/check", { path: p }).then(function (res) {
      var valid = res.data.valid;
      startBtn.disabled = !valid;
      if (existingBtn) existingBtn.disabled = !valid;
      stateEl.textContent = valid
        ? 'The "ldoce5.data" folder is found. Click "Start indexing".'
        : p + " is not the LDOCE5 archive.";
      stateEl.className = "hint " + (valid ? "ok" : "bad");
    });
  }
  pathEl.addEventListener("input", function () {
    clearTimeout(checkTimer);
    checkTimer = setTimeout(validate, 250);
  });
  validate();

  function log(lines) {
    if (!lines.length) return;
    logEl.hidden = false;
    logEl.textContent += lines.join("\n") + "\n";
    logEl.scrollTop = logEl.scrollHeight;
  }

  function poll() {
    fetch("/api/index/status?since=" + since).then(function (r) { return r.json(); }).then(function (d) {
      log(d.messages);
      since = d.next;
      if (d.state === "running") {
        timer = setTimeout(poll, 1000);
      } else {
        cancelBtn.hidden = true;
        startBtn.hidden = false;
        pathEl.disabled = false;
        if (existingBtn) existingBtn.hidden = false;
        if (d.state === "done") {
          doneEl.hidden = false;
        } else if (d.state === "failed" || d.state === "aborted") {
          log(["Failed to create index"]);
        }
      }
    }).catch(function () { timer = setTimeout(poll, 2000); });
  }

  startBtn.addEventListener("click", function () {
    logEl.textContent = "";
    since = 0;
    post("/api/index/start", { path: pathEl.value.trim() }).then(function (res) {
      if (!res.ok) { stateEl.textContent = res.data.error; stateEl.className = "hint bad"; return; }
      startBtn.hidden = true;
      if (existingBtn) existingBtn.hidden = true;
      cancelBtn.hidden = false;
      pathEl.disabled = true;
      doneEl.hidden = true;
      poll();
    });
  });

  cancelBtn.addEventListener("click", function () {
    post("/api/index/cancel", {});
  });

  if (existingBtn) {
    existingBtn.addEventListener("click", function () {
      post("/api/index/use-existing", { path: pathEl.value.trim() }).then(function (res) {
        if (res.ok) { location.href = "/"; }
        else { stateEl.textContent = res.data.error; stateEl.className = "hint bad"; }
      });
    });
  }

  // an indexing job may already be running (page reload)
  fetch("/api/index/status").then(function (r) { return r.json(); }).then(function (d) {
    if (d.state === "running") {
      startBtn.hidden = true; cancelBtn.hidden = false; pathEl.disabled = true;
      if (existingBtn) existingBtn.hidden = true;
      poll();
    }
  });
})();
