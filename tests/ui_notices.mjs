// Messages: what floats and goes, what stays behind the bell, reading, removing, reload, plain words (Chrome DevTools protocol) (node >= 22 has a global WebSocket).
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

  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=pages` });
  // the label of the "Pages" tab; the second navigation row only shows the views of the active group, so go there if needed
  const pagesLabel = "(() => { const b = document.querySelector('#subnav button[data-v=pages]'); return b ? b.textContent : t('Pages'); })()";
  await sleep(2500);
  // start from English whatever the language of this machine is
  await ev("localStorage.setItem('lang','en')"); await send("Page.reload"); await sleep(2500);
  check("page loads, nav translated (EN)", (await ev(pagesLabel)) === "Pages");
  check("only the language in use is fetched, not all of them", (await ev("Object.keys(TABLES).length")) === 0, String(await ev("Object.keys(TABLES)")));

  await ev("localStorage.setItem('lang','en')"); await send("Page.reload"); await sleep(2500);
  await ev("tellNews({ drop: NOTES.filter((x) => x.srv).map((x) => x.srv) })"); await sleep(1200);
  await ev("toast('Saved', 'ok'); toast('A hint', 'warn'); toast('Moved', '', { label: 'Undo', fn: () => (window.undone = 1) })"); await sleep(400);
  check("all three float, only the one with an undo stays in the list, nothing rings", (await ev("document.querySelectorAll('#toast .tcard').length")) === 3 && (await ev("NOTES.map((x) => x.msg).join()")) === "Moved" && (await ev("document.querySelector('#bellBtn b').textContent")) === "", await ev("NOTES.map((x) => x.msg).join()"));
  await ev("document.querySelector('#toast .tact').click()"); await sleep(300);
  check("undo works from the floating card", (await ev("window.undone")) === 1);
  await ev("toast('An error of the server', 'bad', null, null, 'read')");
  check("an answer to a click is kept without ringing", (await ev("NOTES.length")) === 2 && (await ev("document.querySelector('#bellBtn b').textContent")) === "");
  await ev("askedAt = 0; api('projects/NoSuchBook').catch(() => {})"); await sleep(400);
  check("a question the page asks by itself fails quietly", (await ev("NOTES.length")) === 2, await ev("NOTES.map((x) => x.msg).join(' | ')"));
  check("a Python error is told in plain words", /went wrong inside jbs/.test(await ev("plainError(\"AttributeError: 'NoneType' object has no attribute 'x'\")")) && (await ev("plainError('Page 3 does not exist')")) === "Page 3 does not exist");
  // a real task: the message comes from the server, stays over a reload and is read and removed for every browser
  await ev("api('jobs/batch', 'POST', { kind: 'check', projects: ['" + project + "'] })");
  const told = "NOTES.filter((x) => x.srv && /Check finished/.test(x.msg)).length";
  for (let i = 0; i < 60 && !(await ev(told)); i++) await sleep(1000);
  check("a finished check rings the bell and names its book", (await ev(told)) === 1 && (await ev("document.querySelector('#bellBtn b').textContent")) === "1" && !!(await ev("NOTES.find((x) => x.srv).head")));
  check("the ringing bell keeps its place beside the status", await ev("(()=>{const b=document.querySelector('#bellBtn');b.classList.add('ring');return getComputedStyle(b).position==='relative'&&b.offsetWidth>=34})()"));
  await send("Page.reload"); await sleep(3000);
  check("after a reload it still waits there, and does not float again", (await ev(told)) === 1 && (await ev("document.querySelector('#bellBtn b').textContent")) === "1" && (await ev("document.querySelectorAll('#toast .tcard').length")) === 0);
  await ev("useLang('de').then(applyLanguage)"); await sleep(1200);
  check("another language: the messages follow", /fertig/.test(await ev("NOTES.find((x) => x.srv).msg")), await ev("NOTES.find((x) => x.srv).msg"));
  await ev("useLang('en').then(applyLanguage)"); await sleep(1000);
  await ev("toggleDrawer(true)"); await sleep(500);
  if (process.env.SHOT) { const { writeFileSync } = await import("node:fs"); writeFileSync(process.env.SHOT, Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); }
  check("the list has a trash can each and an X to close", !!(await ev("document.querySelector('#drawerList li .del')")) && !!(await ev("document.querySelector('#drawerClose.x')")) && (await ev("document.querySelector('#drawerClear').textContent")) === "Empty");
  await ev("toggleDrawer(false)"); await send("Page.reload"); await sleep(3000);
  check("read is read, also after a reload", (await ev(told)) === 1 && (await ev("document.querySelector('#bellBtn b').textContent")) === "");
  await ev("toggleDrawer(true)"); await sleep(300); await ev("document.querySelector('#drawerList .tact').click()"); await sleep(1500);
  check("its button leads to the place, and the message stays", ["issues", "export"].includes(await ev("S.view")) && (await ev(told)) === 1, await ev("S.view"));
  await ev("toggleDrawer(true)"); await sleep(300);
  await ev("document.querySelector('#drawerClear').click()"); await sleep(1200);
  check("Empty takes everything away in one go", (await ev("NOTES.length")) === 0 && !!(await ev("document.querySelector('#drawerList .hint')")));
  await send("Page.reload"); await sleep(3000);
  check("and it stays away", (await ev(told)) === 0);
  // a page made from older files than the server has now offers a reload
  check("the page carries the mark of its files", !!(await ev("document.querySelector('meta[name=jbs-web]') && document.querySelector('meta[name=jbs-web]').content.length > 5")));
  await ev("document.querySelector('meta[name=jbs-web]').content = 'old'; banner('')"); await sleep(11000);
  check("a page from older files offers a reload", !!(await ev("!document.querySelector('#banner').classList.contains('hidden') && /Reload/.test(document.querySelector('#banner').textContent)")));
  check("no JavaScript errors", errors.length === 0, errors.join(" | "));
  ws.close();
}
try { await main(); } catch (e) { console.log("FAIL exception", e); failures++; } finally { chrome.kill(); await sleep(300); try { rmSync(profile, { recursive: true, force: true }); } catch {} }
console.log("Result:", failures ? `${failures} failures` : "all ok");
process.exit(failures ? 1 : 0);
