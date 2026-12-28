// Responsive check through the Chrome DevTools protocol: every view at phone, tablet and desktop width must not scroll sideways,
// and the buttons must be big enough to hit on a touch screen (phone width only).
// Usage (the server must already run): node tests/ui_responsive.mjs <port> <project> [--list]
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
  const shots = process.env.SHOTS; const { writeFileSync } = await import("node:fs");
  const views = ["home", "projects", "scan", "pages", "read", "edit", "issues", "export", "library", "settings"];
  for (const [w, h, touch] of [[400, 800, true], [800, 1000, false], [1280, 800, false]]) {
    await send("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile: touch });
    for (const v of views) {
      await ev(`go('${v}')`); await sleep(700);
      // the widest thing that sticks out of the window, ignoring what sits in its own scroll container
      const over = await ev(`(() => { const W = innerWidth, out = []; for (const e of document.querySelectorAll('body *')) { const r = e.getBoundingClientRect(); if (r.width && r.right > W + 1 && getComputedStyle(e).position !== 'fixed') { let p = e.parentElement, boxed = false; while (p && p !== document.body) { const o = getComputedStyle(p).overflowX; if (o === 'auto' || o === 'scroll' || o === 'hidden') { boxed = true; break; } p = p.parentElement; } if (!boxed) out.push((e.id ? '#' + e.id : e.tagName.toLowerCase() + '.' + String(e.className).split(' ')[0]) + ' ' + Math.round(r.right)); } } return { scroll: document.documentElement.scrollWidth - W, out: out.slice(0, 4) }; })()`);
      if (shots && touch) writeFileSync(`${shots}/r_${v}.png`, Buffer.from((await send('Page.captureScreenshot', {})).result.data, 'base64'));
      check(`${v} at ${w}px does not scroll sideways`, over.scroll <= 1, `${over.scroll}px: ${over.out.join(", ")}`);
      if (touch) {
        const small = await ev(`(() => { const out = []; for (const b of document.querySelectorAll('button, a.btn, [role=button], select, input[type=checkbox]')) { const t = b.matches('input') ? (b.closest('label') || b) : b; const r = t.getBoundingClientRect(); if (r.width && r.height && b.offsetParent && (r.height < 34 || r.width < 34)) out.push((b.id ? '#' + b.id : b.className.toString().split(' ')[0] || b.tagName) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height)); } return out; })()`);
        if (LIST) console.log("  small targets", v, small.length, small.slice(0, 12).join("; "));
        check(`${v} at ${w}px: fewer than 6 small touch targets`, small.length < 6, small.slice(0, 6).join("; "));
      }
    }
  }
  // how much of every view fits on one screen without scrolling (desktop and tablet sizes); only reported, the rule is in the design principles
  for (const [w, h] of [[1280, 800], [1024, 768]]) {
    await send("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile: false });
    for (const v of views) {
      await ev(`go('${v}')`); await sleep(700);
      const tall = await ev("document.documentElement.scrollHeight");
      const dbl = await ev(`(() => { const inner = [...document.querySelectorAll('body *')].filter((e) => { const o = getComputedStyle(e).overflowY; return (o === 'auto' || o === 'scroll') && e.scrollHeight > e.clientHeight + 4 && e.clientHeight > 60 && e.offsetParent && !e.closest('#modal') && !e.closest('.hidden'); }).map((e) => (e.id ? '#' + e.id : e.tagName.toLowerCase() + '.' + String(e.className).split(' ')[0])); return { page: document.documentElement.scrollHeight > innerHeight + 8, inner }; })()`);
      check(`${v} at ${w}x${h}: no scrollbar inside a scrolling page`, !(dbl.page && dbl.inner.length), dbl.inner.join(", "));
      console.log(`  height ${w}x${h} ${v}: page is ${tall} px, screen ${h} px, ${(tall / h).toFixed(1)} screens`);
    }
  }
  // the page editor on a tablet or small laptop: tools beside the picture, all of it on one screen
  await send("Emulation.setDeviceMetricsOverride", { width: 1024, height: 768, deviceScaleFactor: 1, mobile: false });
  await ev("go('pages')"); await sleep(700);
  await ev("openEditor(S.pages[0])"); await sleep(2500);
  const eh = await ev("(() => { const m = document.querySelector('#ed'); return m ? Math.round(m.getBoundingClientRect().bottom) : -1; })()");
  const pageScroll = await ev("document.documentElement.scrollHeight - innerHeight");
  check("the Editor view at 1024x768 fits one screen", eh > 0 && eh <= 768 && pageScroll <= 4, `bottom ${eh}, page scrolls ${pageScroll}`);
  // the Editor view at phone width
  await send("Emulation.setDeviceMetricsOverride", { width: 400, height: 800, deviceScaleFactor: 1, mobile: true });
  await ev("go('pages')"); await sleep(700);
  await ev("openEditor(S.pages[0])"); await sleep(2500);
  const eov = await ev("document.documentElement.scrollWidth - innerWidth");
  check("the Editor view at 400px does not scroll sideways", eov <= 1, String(eov));
  if (shots) writeFileSync(`${shots}/r_editor.png`, Buffer.from((await send('Page.captureScreenshot', {})).result.data, 'base64'));
  ws.close();
}
try { await main(); } catch (e) { console.log("FAIL", e); failures++; }
chrome.kill();
console.log(failures ? `${failures} FAILED` : "all ok");
process.exit(failures ? 1 : 0);
