// Queue tab: line, batch, finished, open in all books; the open book's own list of what is still open (Chrome DevTools protocol) (node >= 22 has a global WebSocket).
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
  const text = (sel) => ev(`(document.querySelector('${sel}') || {}).innerText || ''`);
  await ev("go('queue')"); await sleep(900);
  const top = await ev("[...document.querySelectorAll('#nav button')].map((b) => b.textContent.replace(/[0-9\u21bb]+/g, '').trim()).join(',')");
  check("the top row has Start, Scan, Book, Queue, Settings", /Start,Scan,Book,Queue,Settings/.test(top), top);
  check("Queue shows Line, Batch, Finished, Open in all books", (await ev("[...document.querySelectorAll('#subnav button')].map((b) => b.textContent.trim()).join(',')")).startsWith("Line,Batch,Done,Open in all books"), await ev("[...document.querySelectorAll('#subnav button')].map((b) => b.textContent.trim()).join(',')"));
  await ev("go('pages')"); await sleep(400);
  check("Book has Still open between Check and Export", /Check,Still open,Export/.test(await ev("[...document.querySelectorAll('#subnav button')].map((b) => b.textContent.replace(/[0-9\u21bb]+/g, '').trim()).join(',')")));
  await ev("go('todo')"); await sleep(900);
  check("Still open shows the open book only", /Still open/.test(await text("#v-todo h2")) && (await ev("document.querySelectorAll('#v-todo .card').length")) <= 1);
  await ev("go('overview')"); await sleep(900);
  check("Open in all books renders", /Open in all books/.test(await text("#v-overview h2")));
  await ev("go('batch')"); await sleep(1200);
  check("Batch has the books and the options", !!(await ev("document.querySelector('#v-batch #qBooks') && document.querySelector('#v-batch #qOpts #qGo')")));
  check("Batch has the same option panel as the export view", !!(await ev("document.querySelectorAll('#qPanel .xchips [data-preset]').length >= 5 && document.querySelectorAll('#qPanel .xg').length >= 5 && !!document.querySelector('#qPanel [id=qSavePreset]')")));
  check("untouched options show a dash (as set in each book)", !!(await ev("document.querySelectorAll('#qPanel input[type=checkbox]:indeterminate').length > 3")));
  await ev("document.querySelector('#qPanel [data-preset=archive]').click()"); await sleep(300);
  check("a chosen preset fills the draft", (await ev("QOPT.preset === 'archive' && JSON.stringify(QOPT.draft.variants)")) === '["color","gray","bw"]');
  await ev("document.querySelector('#qPanel select[data-k=paper_clean]').value = 'normal'; document.querySelector('#qPanel select[data-k=paper_clean]').dispatchEvent(new Event('change', { bubbles: true }))"); await sleep(300);
  check("a changed option goes into the draft", (await ev("QOPT.draft.paper_clean")) === "normal");
  await ev("document.querySelector('#qKind [data-k=check]').click()"); await sleep(300);
  check("the options are hidden when the batch only checks", !!(await ev("document.querySelector('#qPanel').classList.contains('hidden')")));
  await ev("QOPT.preset = ''; QOPT.draft = {}; paintQueueForm()");
  await ev("api('jobs/batch', 'POST', { kind: 'check', projects: ['" + project + "'] })"); await sleep(1500);
  const jid = await ev("(S.jobs || []).find((j) => j.state === 'running' || j.state === 'queued')?.id");        // a check takes long: it is stopped, a stopped task is finished work too
  await ev("api('jobs/" + jid + "/cancel', 'POST', {})");
  for (let i = 0; i < 40 && (await ev("(S.jobs || []).some((j) => j.state === 'running' || j.state === 'queued')")); i++) await sleep(500);
  await sleep(1500);
  await ev("go('history')"); await sleep(1200);
  check("Finished lists the check that just ran, with Run again", /Run again/.test(await text("#v-history")) && /check/i.test(await text("#v-history")), (await text("#v-history")).slice(0, 200));
  await ev("go('queue')"); await sleep(1200);
  check("the line shows the last finished tasks", /Done/.test(await text("#v-queue")), (await text("#v-queue")).slice(0, 200));
  // the background held by hand keeps its line and its button, and names the check that follows (nothing is asked of the server)
  const held = await ev(`(() => { const was = [S.bg, S.jobs]; S.bg = { project: ${JSON.stringify(project)}, user_paused: true, total: 9, done: 4, waiting: 5, running: 0, active: [] };
    S.jobs = [{ id: "x", kind: "check", state: "queued", project: ${JSON.stringify(project)}, params: { auto: true }, total: 0, done: 0 }]; paintQueue();
    const b = document.querySelector("#queueLine"), out = [b.querySelectorAll(".qrow").length, !!b.querySelector('[data-bgpause=""]'), b.textContent.includes(t("then the check of the book"))];
    [S.bg, S.jobs] = was; paintQueue(); return JSON.stringify(out); })()`);
  check("background and the check behind it are one line with one switch", held === "[1,true,true]", held);
  const ended = await ev(`(() => { const d = document.createElement("div"); d.innerHTML = queueRow({ id: "x", kind: "export", state: "cancelled", cancel: true, ended: 1767100000, project: ${JSON.stringify(project)}, params: {}, total: 0, done: 0 }, []); return d.textContent; })()`);
  check("a cancelled task no longer says that it is stopping", /Cancelled/.test(ended) && !/stopping/.test(ended) && /\d\d[:.]\d\d/.test(ended), ended);
  check("no JavaScript errors", errors.length === 0, errors.join(" | "));
  ws.close();
}
try { await main(); } catch (e) { console.log("FAIL exception", e); failures++; } finally { chrome.kill(); await sleep(300); try { rmSync(profile, { recursive: true, force: true }); } catch {} }
console.log("Result:", failures ? `${failures} failures` : "all ok");
process.exit(failures ? 1 : 0);
