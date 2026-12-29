// The day a book goes back, a part of it as the goal, the way from an open line to its place, a search hit in the reader, the same thing erased in the whole book.
// Usage (the server must already run, the sample book is exported): node tests/ui_goal.mjs <port> <project> [picture folder] [language]
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [port, project, out, lang = "en", far = ""] = process.argv.slice(2);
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `goal_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const mouse = (type, x, y, button = "none", more = {}) => send("Input.dispatchMouseEvent", { type, x, y, button, buttons: { none: 0, left: 1, right: 2, middle: 4 }[button], clickCount: type === "mouseMoved" ? 0 : 1, ...more });
  const key = async (k, code = k, more = {}) => { await send("Input.dispatchKeyEvent", { type: "keyDown", key: k, code, ...(k.length === 1 ? { text: k } : {}), ...more }); await send("Input.dispatchKeyEvent", { type: "keyUp", key: k, code, ...more }); };
  const spot = (sel, fx = 0.5, fy = 0.5) => ev(`(() => { const n = document.querySelector(${JSON.stringify(sel)}); if (!n) return null; n.scrollIntoView({ block: "center" }); const r = n.getBoundingClientRect(); return [r.left + r.width * ${fx}, r.top + r.height * ${fy}]; })()`);
  const right = async (sel, fx, fy) => { const p = await spot(sel, fx, fy); if (!p) return 0; await sleep(120); await mouse("mouseMoved", ...p); await mouse("mousePressed", ...p, "right"); await mouse("mouseReleased", ...p, "right"); await sleep(120); return ev("document.querySelectorAll('.ctxm [data-i]').length"); };
  const until = async (expr, ms = 8000) => { for (const end = Date.now() + ms; Date.now() < end; await sleep(100)) if (await ev(expr)) return true; return false; };
  const pick = (label, level = 0) => ev(`(() => { const m = document.querySelectorAll('.ctxm')[${level}], b = m && [...m.querySelectorAll('[data-i]')].find((x) => x.querySelector('span').textContent === ${/^(t|cap)\(/.test(label) ? label : JSON.stringify(label)}); if (b) b.click(); return !!b; })()`);
  const shut = () => ev("closeCtx()"), view = async (v, sel) => { await ev(`go('${v}')`); await until(`!!document.querySelector(${JSON.stringify(sel)})`); await sleep(250); };
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=home` }); await sleep(1500);
  await ev(`localStorage.setItem('lang','${lang}')`); await send("Page.reload"); await sleep(1800);

  // the day it goes back and a part as the goal
  const P1 = `projects/${encodeURIComponent(project)}`, day = (n) => new Date(Date.now() + n * 864e5 + 1).toLocaleDateString("sv");
  await until("!!document.querySelector('[data-proj]')");
  await ev(`showHandover('${project}')`); await until("!!document.querySelector('#hoDay')");
  check("an open line has its way there", (await ev("document.querySelectorAll('#modalBody [data-hfix]').length")) > 0);
  await ev(`(() => { const x = document.querySelector('#hoDay'); x.value = '${day(3)}'; x.onchange({ target: x }); })()`);
  check("the day is said", await until("(document.querySelector('#modalBody .due') || {}).textContent === t('Goes back in {n} days', { n: 3 })"), await ev("document.querySelector('#modalBody').textContent"));
  await ev("(() => { const x = document.querySelector('#hoPart'); x.value = '9-3'; x.onchange({ target: x }); })()"); await sleep(500);
  check("a wrong range is not kept", (await ev(`api('${P1}').then((x) => x.settings.scan_range)`)) === "");
  await ev("(() => { const x = document.querySelector('#hoPart'); x.value = '1-4'; x.onchange({ target: x }); })()");
  check("a part is kept", await until(`api('${P1}').then((x) => x.settings.scan_range === '1-4' && x.goal_pages === 4)`)); await sleep(500); await shot("hand_" + lang);
  await ev("closeModal()"); await sleep(300); check("closed stays closed", await ev("document.querySelector('#modal').classList.contains('hidden')")); await ev("go('home')"); await sleep(700); await ev("document.querySelector('#books').scrollIntoView()"); await sleep(300);
  check("the book on the start page names the day", (await ev("!!document.querySelector('.hbook .due.warn')"))); await shot("home_" + lang);
  await ev("document.querySelector('.hbook .due').click()"); check("a click on it opens the list", await until("!document.querySelector('#modal').classList.contains('hidden')"));
  await ev("document.querySelector('[data-hfix=cover],[data-hfix=export]').click()"); check("the button leads there", await until("['scan','export'].includes(S.view)")); await ev("go('home')"); await sleep(300);
  await ev(`api('${P1}', 'PATCH', { settings: { return_by: '', scan_range: '' } })`);

  // a hit of the search opens the page in the reader
  await ev("go('library')"); await sleep(500); await ev("document.querySelector('#qBox').value = 'Alice'; document.querySelector('#qGo').click()");
  check("the search finds something", await until("!!document.querySelector('[data-hit]')"));
  const want = await ev(`api('search?q=Alice').then((h) => { const k = h.length - 1; window.hitAt = h[k].index; document.querySelector('[data-hit="' + k + '"]').click(); return h[k].index; })`);
  check("and it is opened at its page", await until(`S.view === 'read' && READ.pages.length && READ.at === ${want}`), await ev("S.view + ' ' + READ.at"));

  // the eraser looks for the same thing too
  await ev("api(P('pages')).then((p) => { S.pages = p; openEditor(p[p.length - 2]); })"); await until("!!document.querySelector('#edPaper')"); await sleep(900); await ev("edTool('erase')"); await sleep(500);
  await until("document.querySelector('#edImg').naturalWidth > 0");
  check("the box for the same thing is there", await ev("!document.querySelector('#edSm').classList.contains('hidden')"));
  await ev("document.querySelector('#edSmText').value = 'Alice'; document.querySelector('#edSmGo').click()");
  check("the places are offered", await until("!!document.querySelector('#smGo')", 15000)); await sleep(500); await shot("erase_" + lang);
  check("as places to erase", await ev("document.querySelector('#smGo').textContent.replace(/\\d+/, '') === t('Erase: {n}', { n: '' })"), await ev("document.querySelector('#smGo') && document.querySelector('#smGo').textContent"));
  await ev("document.querySelectorAll('#modalBody [data-sm]').forEach((x, i) => { x.checked = i === 0; x.onchange(); }); document.querySelector('#smGo').click()");
  check("the ticked one is erased, nothing is blacked out", await until("S.pages.filter((p) => (p.overrides.erase || []).length).length === 1 && !S.pages.some((p) => (p.overrides.redact || []).length)"));
  await sleep(300); await ev("[...document.querySelectorAll('#toast button')].find((b) => b.textContent.includes(t('Undo'))).click()");
  check("and it can be taken back", await until("!S.pages.some((p) => (p.overrides.erase || []).length)"));
  check("no script errors", !errors.length, errors.join(" | ")); ws.close();
}
main().catch((e) => { console.error(e); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log(failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 300); });
