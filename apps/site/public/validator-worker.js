/* Runs the repository's own Python validator in the browser (Pyodide, in a Web Worker).
 *
 * The engine files are fetched from /engine/, checked against the SHA-256 digests the site build
 * recorded from apps/api (so the browser runs exactly the committed validator), written into
 * Pyodide's file system, and imported. Nothing here decides legality: demo_site.challenge plans
 * times for the visitor's lanes and dispatch_api.independent_validator judges them.
 */
/* global importScripts, loadPyodide */

let run = null;

const SETUP = `
import json, sys
sys.path.insert(0, "/home/pyodide/engine")
from demo_site.codec import decode_request
from demo_site.travel import Stop, TravelMatrix, MatrixTravelTimeProvider
from demo_site.challenge import evaluate

_payload = json.loads(CHALLENGE_JSON)
_stops = {s["stop_id"]: Stop(**s) for s in _payload["scenario"]["stops"]}
_request = decode_request(_payload["scenario"]["request"], _stops)
_matrix = TravelMatrix.from_json(json.dumps(_payload["matrix"]))
_provider = MatrixTravelTimeProvider(_matrix, list(_stops.values()))

def run(lanes_json):
    return json.dumps(evaluate(_request, _provider, json.loads(lanes_json)))
`;

async function sha256(text) {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function init(indexURL) {
  const started = performance.now();
  self.postMessage({ type: "progress", message: "Downloading Python (Pyodide)" });
  importScripts(`${indexURL}pyodide.js`);
  const pyodide = await loadPyodide({ indexURL });
  self.postMessage({ type: "progress", message: "Loading time-zone data" });
  await pyodide.loadPackage("tzdata");
  self.postMessage({ type: "progress", message: "Loading the validator" });
  const manifest = await (await fetch("/engine/manifest.json")).json();
  for (const file of manifest.files) {
    const text = await (await fetch(`/engine/${file.path}`)).text();
    const digest = await sha256(text);
    if (digest !== file.sha256) throw new Error(`${file.path} does not match the build manifest`);
    const full = `/home/pyodide/engine/${file.path}`;
    pyodide.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
    pyodide.FS.writeFile(full, text);
  }
  const challenge = await (await fetch("/data/challenge-morning.json")).text();
  pyodide.globals.set("CHALLENGE_JSON", challenge);
  await pyodide.runPythonAsync(SETUP);
  run = pyodide.globals.get("run");
  const version = pyodide.runPython("import sys; sys.version.split()[0]");
  self.postMessage({
    type: "ready",
    python: version,
    files: manifest.files.map((f) => f.path),
    seconds: (performance.now() - started) / 1000,
  });
}

self.onmessage = async (event) => {
  const message = event.data;
  if (message.type === "init") {
    try {
      await init(message.indexURL);
    } catch (error) {
      self.postMessage({ type: "error", message: String(error && error.message ? error.message : error) });
    }
    return;
  }
  if (message.type === "evaluate") {
    try {
      const started = performance.now();
      const result = JSON.parse(run(JSON.stringify(message.lanes)));
      self.postMessage({ type: "result", id: message.id, result, ms: performance.now() - started });
    } catch (error) {
      self.postMessage({ type: "result-error", id: message.id, message: String(error) });
    }
  }
};
