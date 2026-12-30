// Bookmarks and marked words in the reader of the main page: the ribbon, a selection that gets a colour, a note, the list, undo, and what the phone marked meanwhile.
// Usage (the server must already run, the sample book is exported): node tests/ui_reading.mjs <port> <project> [picture folder] [language]
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [port, project, out, lang = "en"] = process.argv.slice(2);
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const dbg = 9300 + Math.floor(Math.random() * 500), profile = mkdtempSync(join(tmpdir(), "jbs-ui-"));
const chrome = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${dbg}`, `--user-data-dir=${profile}`, "--no-first-run", `--accept-lang=${lang}`, "--window-size=1280,900", "about:blank"], { stdio: "ignore" });
for (const s of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(s, () => { chrome.kill(); process.exit(1); });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const check = (name, ok, detail = "") => { ok = ok === true; console.log(ok ? "OK  " : "FAIL", name, ok ? "" : `-> ${detail}`.slice(0, 300)); if (!ok) failures++; };

async function main() {
  let targets;
  for (let i = 0; i < 50; i++) { try { targets = await (await fetch(`http://127.0.0.1:${dbg}/json`)).json(); if (targets.length) break; } catch {} await sleep(200); }
  const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((ok) => (ws.onopen = ok));
  let id = 0; const pending = new Map(), errors = [];
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); }
    if (d.method === "Runtime.exceptionThrown") errors.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text);
    if (d.method === "Log.entryAdded" && /Content Security/.test(d.params.entry.text)) errors.push(d.params.entry.text);
  };
  const send = (method, params = {}) => new Promise((ok) => { const i = ++id; pending.set(i, ok); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
  const until = async (expr, ms = 8000) => { for (const end = Date.now() + ms; Date.now() < end; await sleep(80)) if (await ev(expr)) return true; return false; };
  const shot = async (n) => { if (out) writeFileSync(join(out, `reading_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const mouse = (type, x, y, buttons = 1) => send("Input.dispatchMouseEvent", { type, x, y, button: "left", buttons, clickCount: 1 });
  const drag = async (a, b) => { await mouse("mouseMoved", ...a, 0); await mouse("mousePressed", ...a); for (let i = 1; i <= 5; i++) await mouse("mouseMoved", a[0] + ((b[0] - a[0]) * i) / 5, a[1] + ((b[1] - a[1]) * i) / 5); await mouse("mouseReleased", ...b, 0); await sleep(200); };
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${project}&view=read` }); await until("typeof S !== 'undefined' && S.project && document.readyState === 'complete'"); await sleep(600);
  await ev(`useLang('${lang}').then(applyLanguage)`); await ev(`S.project = '${project}'; go('read')`); check("the reader opens", await until("document.querySelectorAll('#rBook .sheet:not(.off) .words span').length > 100")); await ev("READ.at = 1; paintRead(true)"); await sleep(900);
  const sheet = "document.querySelector('#rBook .sheet[data-key=\"' + READ.pages[1].key + '\"]')", at = (i, f = 0.5) => ev(`(() => { const r = ${sheet}.querySelector('.words span[data-i="${i}"]').getBoundingClientRect(); return [r.left + r.width * ${f}, r.top + r.height / 2]; })()`);
  await until(`${sheet}.querySelectorAll('.words span').length > 100`);
  await drag(await at(20, 0.05), await at(25, 0.9)); check("selected words offer their colours", await ev("!!RM.bar && RM.pick && RM.pick.from === 20 && RM.pick.to === 25"), await ev("JSON.stringify(RM.pick)")); await shot("select");
  await ev("RM.bar.querySelector('.green').click()"); check("a colour marks them", await until(`READ.marks.length === 1 && READ.marks[0].color === 'green' && ${sheet}.querySelectorAll('.rmark.green').length > 0 && !!RM.bar && !!RM.bar.querySelector('input')`));
  await ev("const i1 = RM.bar.querySelector('input'); i1.value = 'compare'; i1.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))"); check("with a note", await until("READ.marks[0].note === 'compare' && !RM.bar"));
  const c = await at(22); await mouse("mouseMoved", ...c, 0); await mouse("mousePressed", ...c); await mouse("mouseReleased", ...c, 0); await sleep(200); check("a click on them opens it again", await ev("!!RM.bar && RM.bar.querySelector('input').value === 'compare'")); await shot("note"); await ev("rmClose()");
  await ev(`${sheet}.querySelector('.ribbon').click()`); check("the ribbon marks the page", await until(`${sheet}.querySelector('.ribbon').classList.contains('on') && READ.marks.length === 2`)); await shot("page");
  await fetch(`http://127.0.0.1:${port}/api/projects/${project}/reading`, { method: "POST", headers: { "X-JBS": "1", "Content-Type": "application/json" }, body: JSON.stringify({ action: "add", key: await ev("READ.pages[4].key"), from: 3, to: 9, color: "pink" }) });
  check("what the phone marks appears by itself", await until("READ.marks.length === 3", 9000)); await ev("$('#rMarks').click()"); check("the list", await until("document.querySelectorAll('#modalBody .olrow').length === 3")); await sleep(250); await shot("list");
  await ev("document.querySelectorAll('#modalBody [data-del]')[2].click()"); check("one is deleted", await until("READ.marks.length === 2 && document.querySelectorAll('#modalBody .olrow').length === 2")); await ev("S.undo[S.undo.length - 1].fn()"); check("and undone", await until("READ.marks.length === 3"));
  await ev("openMarks(); document.querySelectorAll('#modalBody [data-go]')[2].click()"); check("a row turns to its page", await ev("READ.at === 4 && $('#modal').classList.contains('hidden')"));
  await ev("document.activeElement.blur(); document.dispatchEvent(new KeyboardEvent('keydown', { key: 'b' }))"); check("the key B sets a bookmark", await until("READ.marks.length === 4"));
  // a quotation with its source as a link to the page of the finished PDF
  await ev("go('read')"); await until("document.querySelectorAll('#rBook .sheet:not(.off) .words span').length > 50"); await sleep(500);
  await ev(`(() => { navigator.clipboard.write = async (x) => { window.took = {}; for (const k of x[0].types) took[k] = await (await x[0].getType(k)).text(); }; READ.lang = "de-DE"; const sh = document.querySelector("#rBook .sheet:not(.off)"), w = sh.querySelectorAll(".words span"), r = document.createRange(); r.setStart(w[3].firstChild, 0); r.setEnd(w[6].firstChild, 1); getSelection().removeAllRanges(); getSelection().addRange(r); window.nth = READ.pages.findIndex((p) => p.key === sh.dataset.key) + 1; return copyCited(true); })()`);
  check("a quotation carries a link to its page in the PDF", await ev("!!window.took && took['text/plain'].startsWith('„') && new RegExp('\\nfile:///.*\\.pdf#page=' + nth + '$').test(took['text/plain']) && took['text/html'].includes('<a href=\"file:///')"), await ev("JSON.stringify([window.took, READ.pdf])"));
  check("no script errors", !errors.length, errors.join(" | ")); ws.close();
}
main().catch((e) => { console.error(e); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log(failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 300); });
