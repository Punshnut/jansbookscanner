"""The page makes its event stream anew whenever that falls silent. Its timers and listeners must be set up only once: they used to be added again with every
new stream, and a page left open over a night without a server asked 1400 times a second afterwards. And a question that is not answered yet is not asked again.

Runs bookscan/web/live.js in node with a stand-in for the browser (skipped without node)."""
import shutil
import subprocess
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "bookscan" / "web"
SCRIPT = r"""
const fs = require("fs"), vm = require("vm"), web = process.argv[1];
let timers = [], listeners = 0, streams = 0;
const any = () => new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => "" : k === "length" ? 0 : k === Symbol.iterator ? [][Symbol.iterator] : any()), apply: () => any(), set: () => true });
const store = { getItem: () => null, setItem() {}, removeItem() {} };
const box = { console, Date, JSON, Math, Set, URL, Number, String, Promise, localStorage: store, sessionStorage: store, navigator: {}, location: { href: "http://x/" }, EMBED: false,
  setTimeout: () => 0, clearTimeout() {}, clearInterval() {}, setInterval: (fn, ms) => timers.push([fn, ms]), addEventListener: () => listeners++, matchMedia: () => ({ matches: false }), requestAnimationFrame() {},
  fetch: () => new Promise(() => {}), EventSource: class { constructor() { streams++; } addEventListener() {} close() {} },
  document: { hidden: false, addEventListener: () => listeners++, querySelector: () => any(), querySelectorAll: () => [], createElement: () => any(), body: any(), documentElement: any() } };
box.window = box; vm.createContext(box);
const src = (f) => fs.readFileSync(web + "/" + f, "utf8");
const helper = src("app.js").match(/^function poll\(.*$/m);
vm.runInContext("const S = { jobs: [], project: null }; const $ = () => document.querySelector(); const t = (x) => x;\n" + (helper ? helper[0] : "") + "\n" + src("live.js") + "\nthis.connect = connect; this.poll = typeof poll === 'function' ? poll : null;", box);
(async () => {
  box.connect(); const n = timers.length, l = listeners;
  for (let i = 0; i < 20; i++) box.connect();
  let ok = true; const check = (name, cond, info) => { ok = ok && cond; console.log(cond ? "OK  " : "FAIL", name, info); };
  check("every silence makes a new stream", streams === 21, streams);
  check("timers are set up once", timers.length === n && n > 2, `${n} -> ${timers.length}`);
  check("listeners are set up once", listeners === l, `${l} -> ${listeners}`);
  let asked = 0, answer; timers = [];
  if (box.poll) { box.poll(() => { asked++; return new Promise((r) => (answer = r)); }, 10); const tick = timers[0][0]; tick(); tick(); tick();
    const waiting = asked; answer(); await new Promise((r) => setImmediate(r)); tick(); check("no second question before the answer", waiting === 1 && asked === 2, `${waiting} then ${asked}`); }
  else check("no second question before the answer", false, "no poll()");
  process.exit(ok ? 0 : 1);
})();
"""
node = shutil.which("node")
if not node:
    print("SKIP node is not installed")
    sys.exit(0)
r = subprocess.run([node, "-e", SCRIPT, str(WEB)], capture_output=True, text=True, timeout=60)
print(r.stdout + r.stderr[-1500:])
print("ALL OK" if r.returncode == 0 else "Result: FAILURES")
sys.exit(r.returncode)
