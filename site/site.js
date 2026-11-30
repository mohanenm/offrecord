/* offrecord site: copy buttons, and the Exhibit A replay. Nothing here talks to the network. */
(function () {
  "use strict";

  if (navigator.clipboard) {
    document.querySelectorAll(".cmd").forEach(function (box) {
      var code = box.querySelector("code");
      var b = document.createElement("button");
      b.type = "button";
      b.className = "copy";
      b.textContent = "Copy";
      b.setAttribute("aria-label", "Copy command");
      b.addEventListener("click", function () {
        var text = code.innerText.split("\n")
          .filter(function (l) { return !/^\s*#/.test(l); })
          .map(function (l) { return l.replace(/\s+#.*$/, ""); })
          .join("\n").trim();
        navigator.clipboard.writeText(text).then(function () {
          b.textContent = "Copied";
          setTimeout(function () { b.textContent = "Copy"; }, 1500);
        });
      });
      box.appendChild(b);
    });
  }

  var tx = document.getElementById("tx");
  if (!tx) return;
  var btn = tx.querySelector(".tx-toggle");
  function show(view) {
    tx.dataset.view = view;
    btn.textContent = view === "out" ? "Show the original" : "Show the redacted";
  }
  btn.hidden = false;
  btn.addEventListener("click", function () {
    tx.classList.remove("play");
    show(tx.dataset.view === "out" ? "in" : "out");
  });

  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (still || !("IntersectionObserver" in window)) { show("out"); return; }

  /* the input waits, unredacted, until the reader gets to it */
  show("in");
  var io = new IntersectionObserver(function (entries) {
    if (!entries[0].isIntersecting) return;
    io.disconnect();
    var last = tx.querySelector(".tx-lines > li:last-child .t-out");
    last.addEventListener("animationend", function () {
      tx.classList.remove("play");
      show("out");
    }, { once: true });
    tx.classList.add("play");
  }, { threshold: 0.35 });
  io.observe(tx);
})();
