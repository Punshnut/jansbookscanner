// The closing screen: its bar glides without steps and shines alike at both ends (the closing itself is only played). Chrome DevTools protocol, node >= 22.
// Usage (the server must already run, with a test home): node tests/ui_closing.mjs <port> <folder for pictures>
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const [port, out] = process.argv.slice(2), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const dbg = 9300 + Math.floor(Math.random() * 500), profile = mkdtempSync(join(tmpdir(), "jbs-ui-"));
const chrome = spawn(process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", `--remote-debugging-port=${dbg}`, `--user-data-dir=${profile}`, "--no-first-run", "--window-size=900,600", "about:blank"], { stdio: "ignore" });
let bad = 0;
const check = (n, ok, d = "") => { console.log(ok ? "OK  " : "FAIL", n, ok ? "" : JSON.stringify(d)); if (!ok) bad++; };
try {
  let targets = [];
  for (let i = 0; i < 50 && !targets.length; i++) { try { targets = await (await fetch(`http://127.0.0.1:${dbg}/json`)).json(); } catch { await sleep(200); } }
  const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl); await new Promise((r) => (ws.onopen = r));
  let id = 0; const pending = new Map();
  ws.onmessage = (m) => { const d = JSON.parse(m.data); if (pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); } };
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async (expression) => (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result?.result?.value;
  await send("Page.enable");
  for (const theme of ["dark", "light"]) {
    await send("Page.navigate", { url: `http://127.0.0.1:${port}/?${theme}` }); await sleep(1800);
    await ev(`document.documentElement.dataset.theme = '${theme}'; window.real = fetch; window.t0 = performance.now();
      window.fetch = (u, o) => String(u).startsWith('/api/shutdown') ? Promise.resolve(new Response(JSON.stringify({ closing: true, done: Math.min(4, Math.floor((performance.now() - t0) / 700)), total: 5, step: 'jobs' }))) : real(u, o);
      shutDown(true); 0`);
    const seen = await ev(`new Promise((r) => { const w = []; const f = () => { const b = document.querySelector('#sdBar'); if (b) w.push(b.getBoundingClientRect().width); w.length < 170 ? requestAnimationFrame(f) : r(w); }; f(); })`);
    const d = seen.slice(1).map((x, i) => x - seen[i]), still = d.slice(5, 150).filter((x) => x === 0).length;
    check(`${theme}: the bar only grows, in small steps`, d.every((x) => x >= -0.01) && Math.max(...d.slice(5)) < 12, { most: Math.max(...d.slice(5)) });
    check(`${theme}: it does not stand still`, still < 15, still);
    const r = await ev(`(() => { const b = document.querySelector('.closing .bar').getBoundingClientRect(); return { x: b.x - 40, y: b.y - 30, width: b.width + 80, height: b.height + 60, scale: 2 }; })()`);
    if (out) writeFileSync(join(out, `closing_${theme}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png", clip: r })).result.data, "base64"));
  }
} finally { chrome.kill(); await sleep(300); rmSync(profile, { recursive: true, force: true, maxRetries: 5 }); }
console.log("Result:", bad ? bad + " failures" : "all ok"); process.exit(bad ? 1 : 0);
