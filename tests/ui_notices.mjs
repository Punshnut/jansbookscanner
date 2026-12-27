// Messages box: toast, bell, one message removed, the list emptied, quiet messages read by themselves (Chrome DevTools protocol) (node >= 22 has a global WebSocket).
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
  check("page loads, nav translated (EN)", (await ev(pagesLabel)) === "Pages");
  check("only the language in use is fetched, not all of them", (await ev("Object.keys(TABLES).length")) === 0, String(await ev("Object.keys(TABLES)")));

  await ev("localStorage.setItem('lang','en')"); await send("Page.reload"); await sleep(2500);
  await ev("toast('Export finished: Test', 'ok'); toast('A warning', 'warn'); toast('Saved', 'ok')"); await sleep(400);
  check("messages float and the bell counts them", (await ev("document.querySelectorAll('#toast .tcard').length")) === 3 && (await ev("document.querySelector('#bellBtn b').textContent")) === "3");
  await ev("toggleDrawer(true)"); await sleep(400);
  check("the list shows them with a trash can each and an X to close", (await ev("document.querySelectorAll('#drawerList li .del').length")) === 3 && !!(await ev("document.querySelector('#drawerClose.x')")) && (await ev("document.querySelector('#drawerClear').textContent")) === "Empty");
  await ev("document.querySelector('#drawerList li .del').click()"); await sleep(600);
  check("one message is taken away on its own", (await ev("NOTES.length")) === 2 && (await ev("document.querySelectorAll('#drawerList li').length")) === 2);
  await ev("toggleDrawer(false); NOTES.forEach((x) => (x.seen = false)); NOTES.forEach((x) => (x.at = Date.now() - 200000))"); await sleep(21000);
  check("quiet messages become read after three minutes, warnings stay unread", (await ev("NOTES.filter((x) => !x.seen).map((x) => x.kind).join()")) === "warn", await ev("NOTES.filter((x) => !x.seen).map((x) => x.kind).join()"));
  await ev("toggleDrawer(true)"); await sleep(300);
  await ev("document.querySelector('#drawerClear').click()"); await sleep(900);
  check("Empty takes everything away in one go", (await ev("NOTES.length")) === 0 && !!(await ev("document.querySelector('#drawerList .hint')")));
  check("no JavaScript errors", errors.length === 0, errors.join(" | "));
  ws.close();
}
try { await main(); } catch (e) { console.log("FAIL exception", e); failures++; } finally { chrome.kill(); await sleep(300); try { rmSync(profile, { recursive: true, force: true }); } catch {} }
console.log("Result:", failures ? `${failures} failures` : "all ok");
process.exit(failures ? 1 : 0);
