// Keyboard check through the Chrome DevTools protocol: in every view what can be clicked can be reached by Tab, and every control has a name.
// Usage (the server must already run): node tests/ui_keyboard.mjs <port> <project> [--list]
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [port, project] = process.argv.slice(2);
const LIST = process.argv.includes("--list");
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const dbg = 9300 + Math.floor(Math.random() * 500);
const chrome = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${dbg}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), "jbs-rs-"))}`, "--no-first-run", "about:blank"], { stdio: "ignore" });
for (const s of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(s, () => { chrome.kill(); process.exit(1); });      // stopped from outside: the browser must not stay behind
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const check = (name, ok, detail = "") => { console.log(ok ? "OK  " : "FAIL", name, ok ? "" : `-> ${detail}`.slice(0, 400)); if (!ok) failures++; };

async function main() {
  let targets;
  for (let i = 0; i < 50; i++) { try { targets = await (await fetch(`http://127.0.0.1:${dbg}/json`)).json(); if (targets.length) break; } catch {} await sleep(200); }
  const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0; const pending = new Map();
  ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); } };
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=scan` });
  await sleep(2500);
  await ev("localStorage.setItem('lang','en')"); await send("Page.reload"); await sleep(2500);
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  const views = ["home", "projects", "scan", "pages", "read", "edit", "issues", "export", "library", "settings"];
  for (const v of views) {
    await ev(`go('${v}')`); await sleep(900);
    const r = await ev(`(() => {
      const FOC = 'a[href],button,input,select,textarea,summary,[tabindex],label,[contenteditable]';
      const name = (e) => (e.id ? '#' + e.id : e.tagName.toLowerCase() + '.' + String(e.className).split(' ')[0]);
      const loose = [], unnamed = [];
      for (const e of document.querySelectorAll('main *, header *, footer *')) {
        if (!e.offsetParent || e.closest('.hidden')) continue;
        if (getComputedStyle(e).cursor === 'pointer' && !e.matches(FOC) && !e.closest(FOC) && !e.querySelector(FOC)) loose.push(name(e));
      }
      for (const e of document.querySelectorAll('main button, main a[href], main select, main input, header button, header a[href]')) {
        if (!e.offsetParent || e.closest('.hidden') || e.disabled || e.type === 'hidden') continue;
        const txt = (e.textContent || '').trim() || e.getAttribute('aria-label') || e.getAttribute('title') || (e.labels && e.labels.length && e.labels[0].textContent.trim()) || e.getAttribute('placeholder') || e.closest('label')?.textContent.trim() || e.querySelector('svg[aria-label],img[alt]');
        if (!txt) unnamed.push(name(e));
      }
      const tabs = [...document.querySelectorAll('main [tabindex]')].filter((e) => +e.getAttribute('tabindex') > 0).length;
      return { loose: [...new Set(loose)], unnamed: [...new Set(unnamed)], tabs };
    })()`);
    if (LIST) console.log("  ", v, "loose:", r.loose.slice(0, 15).join("; "), "| unnamed:", r.unnamed.slice(0, 15).join("; "));
    check(`${v}: everything clickable can be reached by keyboard`, r.loose.length === 0, r.loose.slice(0, 8).join("; "));
    check(`${v}: every control has a name`, r.unnamed.length === 0, r.unnamed.slice(0, 8).join("; "));
    check(`${v}: no positive tabindex (it would break the order)`, r.tabs === 0);
  }
  console.log(failures ? `${failures} failed` : "all ok");
  chrome.kill(); process.exit(failures ? 1 : 0);
}
main().catch((e) => { console.error(e); chrome.kill(); process.exit(1); });
