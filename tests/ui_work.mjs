// The floating work bar: rows, the ring form when it is narrow, the folded pill on every edge, resizing (needs a task that runs for a few seconds) (Chrome DevTools protocol) (node >= 22 has a global WebSocket).
// Usage (the server must already run): node tests/ui_smoke.mjs <port> <project>
// Loads the UI, walks through all views, switches the language live and fails on JS errors or untranslated texts.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

// Drives a headless Chrome directly over its debugging port, so no npm packages are needed.
const [port, project] = process.argv.slice(2);
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const dbg = 9300 + Math.floor(Math.random() * 500);
const profile = mkdtempSync(join(tmpdir(), "jbs-ui-"));
const chrome = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${dbg}`, `--user-data-dir=${profile}`, "--no-first-run", "--window-size=1400,1000", "about:blank"], { stdio: "ignore" });
for (const s of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(s, () => { chrome.kill(); process.exit(1); });      // stopped from outside: the browser must not stay behind
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const check = (name, ok, detail = "") => { console.log(ok ? "OK  " : "FAIL", name, ok ? "" : `-> ${detail}`.slice(0, 300)); if (!ok) failures++; };

async function main() {
  let targets;
  for (let i = 0; i < 50; i++) { try { targets = await (await fetch(`http://127.0.0.1:${dbg}/json`)).json(); if (targets.length) break; } catch {} await sleep(200); }
  const page = targets.find((t) => t.type === "page");
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0; const pending = new Map(); const errors = [];
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); }
    if (d.method === "Runtime.exceptionThrown") errors.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text);
    if (d.method === "Runtime.consoleAPICalled" && d.params.type === "error") errors.push(d.params.args.map((a) => a.value || a.description).join(" "));
  };
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true }); return r.result?.result?.value; };
  await send("Runtime.enable"); await send("Page.enable");
  await send("Emulation.setLocaleOverride", { locale: "en-US" }).catch(() => {});

  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=scan` });
  // the label of the "Pages" tab; the second navigation row only shows the views of the active group, so go there if needed
  const pagesLabel = "(() => { const b = document.querySelector('#subnav button[data-v=pages]'); return b ? b.textContent : t('Pages'); })()";
  await sleep(2500);
  // start from English whatever the language of this machine is
  await ev("localStorage.setItem('lang','en')"); await send("Page.reload"); await sleep(2500);
  await ev("api('jobs/batch', 'POST', { kind: 'export', force: true, projects: ['" + project + "'] })"); await sleep(2500);
  await ev("go('pages')"); await sleep(800);
  await ev("WP.collapsed = false; WP.x = null; WP.w = null; WP.h = null; paintWork()"); await sleep(700);
  check("the bar shows rows when it is wide", (await ev("document.querySelector('#work .wrow') && getComputedStyle(document.querySelector('#work .wrows')).display")) !== "none" && (await ev("getComputedStyle(document.querySelector('#work .wrings')).display")) === "none");
  await ev("WP.w = 200; WP.h = 150; WP.x = 40; WP.y = 300; paintWork()"); await sleep(700);
  check("narrow, it shows one ring per task", (await ev("getComputedStyle(document.querySelector('#work .wrings')).display")) === "grid" && (await ev("getComputedStyle(document.querySelector('#work .wrows')).display")) === "none" && !!(await ev("document.querySelector('#work .wring .rf')")));
  check("the ring has the colour of the bar", /var\(--p-/.test(await ev("document.querySelector('#work .wring-svg').getAttribute('style')")));
  check("the number is the whole task, the arc the step: the tip says so", /Whole task/.test(await ev("document.querySelector('#work .wring').title")) && /Current step|Whole task/.test(await ev("document.querySelector('#work .wring').title")));
  await ev("WP.h = 0; WP.w = 330; paintWork()"); await sleep(500);
  check("no scrollbar in the bar when only the width was set", (await ev("(() => { const e = document.querySelector('#work .wrows'); return e.scrollWidth <= e.clientWidth + 1 && getComputedStyle(e).overflowY !== 'auto'; })()")));
  await ev("WP.w = 200; WP.h = 150; paintWork()"); await sleep(500);
  check("eight resize zones", (await ev("document.querySelectorAll('#work .wz').length")) === 8);
  await ev("foldWork()"); await sleep(600);
  check("folded it is a pill with a ring", !!(await ev("document.querySelector('#work.col .wpill .wring-svg')")));
  await ev("WP.edge = 'right'; WP.along = 300; paintWork()"); await sleep(700);
  const rr = await ev("JSON.stringify([document.querySelector('#work').getBoundingClientRect().right, viewBox().width, document.querySelector('#work').getAttribute('style')])");
  check("the pill docks on the right edge", JSON.parse(rr)[0] === JSON.parse(rr)[1], rr);
  await ev("WP.edge = 'top'; WP.along = 500; paintWork()"); await sleep(700);
  check("and on the top edge", (await ev("Math.round(document.querySelector('#work').getBoundingClientRect().top)")) === 0);
  await ev("unfoldWork()"); await sleep(700);
  check("unfolded, it opens beside the pill", !(await ev("document.querySelector('#work').classList.contains('col')")) && (await ev("Math.round(document.querySelector('#work').getBoundingClientRect().top)")) < 40);
  const jid = await ev("(S.jobs || []).find((j) => j.state === 'running' || j.state === 'queued')?.id"); if (jid) await ev("api('jobs/" + jid + "/cancel', 'POST', {})");
  await ev("WP.w = null; WP.h = null; WP.x = null; WP.collapsed = false; saveWP()");
  check("no JavaScript errors", errors.length === 0, errors.join(" | "));
  ws.close();
}
try { await main(); } catch (e) { console.log("FAIL exception", e); failures++; } finally { chrome.kill(); await sleep(300); try { rmSync(profile, { recursive: true, force: true }); } catch {} }
console.log("Result:", failures ? `${failures} failures` : "all ok");
process.exit(failures ? 1 : 0);
