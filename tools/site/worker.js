// worker.js - the model's own Python (Pyodide) on the snapshot in state.pkl.gz.
// messages in: {id, op: "boot"} | {id, op: "call", path, query}
// messages out: {id, ok, result} | {id, ok: false, error}
"use strict";
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
importScripts(PYODIDE + "pyodide.js");
let py = null, boot = null;

async function start() {
  py = await loadPyodide({ indexURL: PYODIDE });
  await py.loadPackage(["numpy"]);
  const [model, state] = await Promise.all([
    fetch("model.json").then((r) => { if (!r.ok) throw new Error("model.json " + r.status); return r.json(); }),
    fetch("state.pkl.gz").then((r) => { if (!r.ok) throw new Error("state.pkl.gz " + r.status); return r.arrayBuffer(); }),
  ]);
  const FS = py.FS;
  FS.mkdirTree("/tennis/data");
  for (const [name, txt] of Object.entries(model.text)) FS.writeFile("/tennis/" + name, txt);
  for (const [name, b64] of Object.entries(model.binary)) {
    const bin = atob(b64), bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    FS.writeFile("/tennis/" + name, bytes);
  }
  FS.writeFile("/tennis/state.pkl.gz", new Uint8Array(state));
  py.runPython("import os, sys\nos.chdir('/tennis')\nsys.path.insert(0, '/tennis')");
  boot = py.pyimport("web_boot");
  return boot.boot();
}

let ready = null;
self.onmessage = async (e) => {
  const m = e.data || {};
  try {
    if (!ready) ready = start();
    const info = await ready;
    let result;
    if (m.op === "boot") result = info;
    else if (m.op === "call") result = boot.call(m.path, m.query || "");
    else throw new Error("unknown op " + m.op);
    self.postMessage({ id: m.id, ok: true, result: String(result) });
  } catch (err) {
    self.postMessage({ id: m.id, ok: false, error: String((err && err.message) || err) });
  }
};
