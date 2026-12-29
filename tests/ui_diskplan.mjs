// Sharing out the disks: the window with its measurement and proposal. The answers of the server are played in, so no second disk is needed (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home): node tests/ui_diskplan.mjs <port> <project> <folder for pictures> <language>
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [port, project, out, lang = "en"] = process.argv.slice(2);
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const dbg = 9300 + Math.floor(Math.random() * 500), profile = mkdtempSync(join(tmpdir(), "jbs-ui-"));
const chrome = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${dbg}`, `--user-data-dir=${profile}`, "--no-first-run", "--window-size=1280,820", "about:blank"], { stdio: "ignore" });
for (const s of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(s, () => { chrome.kill(); process.exit(1); });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const check = (name, ok, detail = "") => { ok = ok === true; console.log(ok ? "OK  " : "FAIL", name, ok ? "" : `-> ${detail}`.slice(0, 300)); if (!ok) failures++; };

async function main() {
  let targets;
  for (let i = 0; i < 50; i++) { try { targets = await (await fetch(`http://127.0.0.1:${dbg}/json`)).json(); if (targets.length) break; } catch {} await sleep(200); }
  const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0; const pending = new Map(), errors = [];
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); }
    if (d.method === "Runtime.exceptionThrown") errors.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text);
  };
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
  const shot = async (n) => { if (out) writeFileSync(join(out, `diskplan_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/` }); await sleep(1200);
  await ev(`localStorage.setItem('lang','${lang}'); localStorage.setItem('setScope','all'); localStorage.setItem('setLevel','all')`); await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}` }); await send("Page.reload"); await sleep(1500); await ev("(async () => { go('settings'); await viewSettings(); })()");
  for (let i = 0; i < 40 && !(await ev("!!document.querySelector('#setPlaces [data-tune]')")); i++) await sleep(200);
  check("the way in is in the settings", await ev("!!document.querySelector('#setPlaces [data-tune]')"));
  await ev(`(() => {
    const d = (path, name, disk, solid, used, more = {}) => ({ path, name, disk, solid, used, ok: true, free_gb: 300, warn: "", ...more }), speed = (read, write, both) => ({ speed: { read, write, both, wait: 8 } });
    const rows = [d("/A/Scans", "Alpha", "disk4", false, true), d("/B/Scans", "Beta", "disk5", false, false), d("/C/Scans", "Gamma", "disk5", false, false), d("/D/Scans", "Delta", "disk6", null, false, { warn: "FAT disk" })], now = { books: "/A/Scans", work: "/A/Scans", finished: "/A/Scans" };
    const real = window.fetch; window.sent = [];
    window.fetch = async (u, o) => {
      if (!String(u).includes("places/plan")) return real(u, o);
      const say = (x) => new Response(JSON.stringify(x), { status: 200, headers: { "Content-Type": "application/json" } });
      if (!o || !o.method || o.method === "GET") return say({ disks: rows, now, at: "Alpha" });
      const b = JSON.parse(o.body); window.sent.push(b);
      if (b.action === "apply") return say({ now, jobs: [] });
      await new Promise((r) => setTimeout(r, 900));
      return say({ disks: [{ ...rows[0], ...speed(151, 143, 62) }, { ...rows[1], ...speed(120, 110, 48) }], now, best: { ...now, work: "/B/Scans" }, seconds_now: 21.3, seconds: 7.4, change: true, moves: [{ name: "x", mb: 3400, work: "/B/Scans" }], mb: 3400 });
    };
  })()`);
  await ev("document.querySelector('#setPlaces [data-tune]').click()"); await sleep(600);
  check("only disks jbs uses are ticked", await ev("[...document.querySelectorAll('[data-disk]')].map((x) => +x.checked).join('') === '1000'"));
  check("one disk is not enough, a FAT disk cannot be chosen", await ev("document.querySelector('#tuGo').disabled && document.querySelectorAll('[data-disk]')[3].disabled")); await shot("start_" + lang);
  await ev("document.querySelectorAll('[data-disk]')[1].click()"); check("two disks are", await ev("!document.querySelector('#tuGo').disabled"));
  await ev("document.querySelector('#tuGo').click()"); await sleep(300); check("it says that it measures", await ev("document.querySelector('#tuGo').disabled && document.querySelector('#tuSay').textContent.length > 3"));
  await sleep(1200); await shot("plan_" + lang); check("the proposal names the disks", await ev("[...document.querySelectorAll('.tuat')].map((x) => x.textContent).join() === 'Alpha,Beta,Alpha'"));
  check("books that are there stay unless asked for", await ev("!document.querySelector('#tuMove').checked"));
  await ev("THEME.set('light')"); await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 1000, deviceScaleFactor: 2, mobile: true }); await sleep(600);
  check("nothing sticks out on a phone", await ev("document.documentElement.scrollWidth <= innerWidth + 1 && document.querySelector('#tuBox').scrollWidth <= document.querySelector('#tuBox').clientWidth + 1")); await shot("phone_" + lang); await send("Emulation.clearDeviceMetricsOverride"); await ev("THEME.set('dark')");
  await ev("document.querySelector('#tuSet').click()"); await sleep(600);
  check("applied as asked", await ev("JSON.stringify(window.sent) === JSON.stringify([{ action: 'measure', paths: ['/A/Scans', '/B/Scans'] }, { action: 'apply', move: false }]) && document.querySelector('#modal').classList.contains('hidden')"), JSON.stringify(await ev("window.sent")));
  check("no script error", !errors.length, errors.join(" | "));
}
main().catch((e) => { console.log("FAIL", e.message); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log("Result:", failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 400); });
