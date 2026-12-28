// After the scan: the card that says what happens now, the check that starts by itself in the queue, and progress that names what is done already (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home): node tests/ui_plan.mjs <port> <project> [folder for pictures] [language]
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
const check = (name, ok, detail = "") => { console.log(ok ? "OK  " : "FAIL", name, ok ? "" : `-> ${detail}`.slice(0, 300)); if (!ok) failures++; };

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
  const shot = async (n) => { if (out) writeFileSync(join(out, `plan_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const mouse = async (x, y) => send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y, pointerType: "mouse" });
  const point = async () => { const [x, y] = await ev("(() => { const r = document.querySelector('#disk').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()"); await mouse(x, y); await sleep(500); };
  const open = "!document.querySelector('#diskPop').classList.contains('hidden')", chip = "document.querySelector('#disk')";
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=queue` }); await sleep(1500);
  await ev(`localStorage.setItem('lang','${lang}')`); await send("Page.reload"); await sleep(2500);
  const text = (sel) => ev(`(document.querySelector('${sel}') || {}).innerText || ''`);
  // the queue: a check that starts by itself says when, and has one button for now
  await ev("setInterval(() => {}, 1e6); window.KEEP = S.jobs; window.auto = { id: 'x1', project: S.project, kind: 'check', params: { auto: true }, state: 'queued', order: 1, started: 1, est_s: 600, waits_for: 'quiet', starts_at: Date.now() / 1000 + 240 }; S.jobs = [auto]; paintQueue()");
  const row = await text("#queueLine");
  check("the queue says when the check starts by itself", lang !== "en" || /starts by itself at .* if nothing is scanned/.test(row), row);
  check("and has one button to start it now, no arrows", await ev("document.querySelectorAll('#queueLine [data-qmove]').length === 1"));
  await shot("queue");
  check("work left to do does not look like the whole book", lang !== "en" || /74\/96 \(1186 already done\)/.test(await ev("jobSay({ state: 'running', stage: 'Dewarping pages', done: 74, total: 96, ready: 1186 })")));
  // the card of the scan view, painted on a page of its own (opening the scan view would take the camera)
  await ev("go('pages')"); await sleep(1200); await ev("renewLoad()");
  await ev("document.body.insertAdjacentHTML('beforeend', '<div class=\"card\" id=\"doneCard\" style=\"position:fixed;z-index:99;left:24px;top:120px;width:340px\"></div>')");
  const card = async (jobs, chk) => { await ev(`S.jobs = ${jobs}; S.doneSummary = { captures: 40, minutes: 6 }; RN.data = { stale: [], stale_by: { pdf: [], text: [] }, est_s: null, ...RN.data, check: ${chk} }; if (${chk ? "true" : "false"}) paintAfterScan()`); return text("#doneCard"); };
  let c = await card("[auto]", "{ done: false, findings: 0 }");
  check("after the scan: three steps, the check with its time", (await ev("document.querySelectorAll('#doneCard li').length")) === 3 && (lang !== "en" || /starts by itself at/.test(c)), c);
  await shot("wait");
  c = await card("[]", "{ done: true, findings: 3 }");
  check("checked: the findings are named, no button to check again", (lang !== "en" || /3 findings/.test(c)) && !(await ev("!!document.querySelector('#doneCard [data-plan=check]')")), c);
  await ev("RN.data.stale = [{ kind: 'added', positions: [3, 4] }]; RN.data.stale_by = { pdf: RN.data.stale, text: RN.data.stale }; RN.data.check = { done: false, findings: 0 }; paintAfterScan()");
  check("one button for check and files", await ev("!!document.querySelector('#doneCard .pri[data-renew][data-check]')"), await text("#doneCard"));
  await shot("make");
  check("no errors in the page", !errors.length, errors.join(" | "));
  ws.close();
}
main().catch((e) => { console.log("FAIL", e); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log("Result:", failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 400); });
