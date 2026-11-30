/* Exhibit C: run offrecord's Tier 0 in this tab with Pyodide (Python compiled to WebAssembly).
   Everything is loaded from this site; the page's Content-Security-Policy allows no other
   connections. Nothing typed here is stored or sent. */
(function () {
  "use strict";

  var form = document.getElementById("try-form");
  if (!form) return;
  var input = document.getElementById("try-in");
  var names = document.getElementById("try-names");
  var out = document.getElementById("try-out");
  var log = document.getElementById("try-log");
  var status = document.getElementById("try-status");
  var go = form.querySelector(".go");
  form.hidden = false;

  var ready = null;
  function boot() {
    if (ready) return ready;
    var base = new URL("py/", document.baseURI).href;
    ready = (async function () {
      var mod = await import(base + "pyodide/pyodide.mjs");
      var py = await mod.loadPyodide({
        indexURL: base + "pyodide/",
        stdout: function () {},
        stderr: function () {},
      });
      await py.loadPackage(["pyyaml", "cryptography"], { messageCallback: function () {} });
      var zip = await fetch(base + "offrecord.zip").then(function (r) {
        if (!r.ok) throw new Error("offrecord.zip: " + r.status);
        return r.arrayBuffer();
      });
      var site = py.runPython("import site; site.getsitepackages()[0]");
      py.unpackArchive(zip, "zip", { extractDir: site });
      var glue = await fetch(base + "demo.py").then(function (r) { return r.text(); });
      py.runPython(glue);
      return py.globals.get("redact");
    })();
    ready.catch(function () { ready = null; });
    return ready;
  }

  function escape(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
  function render(text) {
    return escape(text).replace(/&lt;[A-Z]+[0-9]+&gt;/g, function (m) {
      return '<span class="ph">' + m + "</span>";
    });
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    go.disabled = true;
    var first = !ready;
    status.textContent = first
      ? "Loading Python and offrecord (about 15 MB, once)…"
      : "Redacting…";
    var started = performance.now();
    boot().then(function (redact) {
      status.textContent = "Redacting…";
      /* let the status paint before Python takes the thread */
      return new Promise(function (res) { setTimeout(res, 30); }).then(function () {
        var t0 = performance.now();
        var res = JSON.parse(redact(input.value, JSON.stringify({
          compress: document.getElementById("try-compress").value,
          format: document.getElementById("try-format").value,
          confidential: document.getElementById("try-conf").checked,
          names: names.value.split("\n"),
        })));
        var ms = Math.round(performance.now() - t0);
        out.innerHTML = res.out ? render(res.out) : "";
        log.textContent = res.err.trim();
        log.classList.toggle("bad", res.code !== 0);
        status.textContent = res.code === 0
          ? "Done in " + (ms < 1000 ? ms + " ms" : (ms / 1000).toFixed(1) + " s") +
            (first ? " (" + ((performance.now() - started) / 1000).toFixed(1) + " s with loading)" : "") + "."
          : "offrecord stopped with an error; see below.";
      });
    }).catch(function () {
      status.textContent = "Python could not be loaded in this browser.";
    }).finally(function () {
      go.disabled = false;
    });
  });
})();
