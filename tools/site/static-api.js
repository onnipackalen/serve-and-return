// static-api.js - this copy has no server: the page's fetch('/api/...') calls
// are answered by the model's own Python running in worker.js. Read-only:
// anything but GET answers an error.
(function () {
  "use strict";
  const worker = new Worker("worker.js");
  let seq = 0;
  const waiting = new Map();
  worker.onmessage = (e) => {
    const m = e.data, w = waiting.get(m.id);
    if (!w) return;
    waiting.delete(m.id);
    m.ok ? w.res(m.result) : w.rej(new Error(m.error));
  };
  worker.onerror = (e) => {
    const msg = (e && e.message) || "the model could not start";
    waiting.forEach((w) => w.rej(new Error(msg)));
    waiting.clear();
    showLoading("The model couldn't start in this browser (" + msg + "). Try reloading, or a desktop browser.");
  };
  const ask = (msg) => new Promise((res, rej) => {
    const id = ++seq;
    waiting.set(id, { res, rej });
    worker.postMessage(Object.assign({ id }, msg));
  });

  let box = null;
  function showLoading(text) {
    if (!box) {
      box = document.createElement("div");
      box.id = "static-loading";
      box.setAttribute("role", "status");
      box.style.cssText = "position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:50;" +
        "background:#1d1d1f;color:#fff;font:14px/1.4 system-ui,sans-serif;padding:10px 16px;" +
        "border-radius:10px;box-shadow:0 4px 18px rgba(0,0,0,.25);max-width:min(92vw,520px);text-align:center";
      (document.body || document.documentElement).appendChild(box);
    }
    box.textContent = text;
  }
  const t0 = Date.now();
  const booted = ask({ op: "boot" });
  const tick = setInterval(() => {
    if (document.body) showLoading("Loading the model in your browser… " + Math.round((Date.now() - t0) / 1000) + " s (first visit downloads about 30 MB)");
  }, 500);
  booted.then(() => { clearInterval(tick); if (box) box.remove(); box = null; },
              (e) => { clearInterval(tick); showLoading("The model couldn't start (" + e.message + "). Try reloading."); });

  const realFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    const i = url.pathname.indexOf("/api/");
    if (i < 0) return realFetch(input, init);
    const path = url.pathname.slice(i);
    const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (init && init.method && init.method.toUpperCase() !== "GET")
      return Promise.resolve(json(405, { error: "This public copy is read-only: news reports can only be added in the app on its owner's Mac." }));
    return booted
      .then(() => ask({ op: "call", path, query: url.search.replace(/^\?/, "") }))
      .then((s) => { const r = JSON.parse(s); return json(r.status, r.body); })
      .catch((e) => json(500, { error: String(e.message || e) }));
  };
})();
