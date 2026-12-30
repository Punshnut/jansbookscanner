// Context menus everywhere and the ring of tools in the editor (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home): node tests/ui_menus.mjs <port> <project> <folder for pictures> <language> <a second folder>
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `menus_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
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

  // books
  await until("!!document.querySelector('[data-proj]')");
  check("a book on the start page has a menu", (await right("[data-proj]")) > 12);
  await pick("t('Finished files')"); check("finished files come as a second level", await until("document.querySelectorAll('.ctxm').length === 2"));
  check("the second level lists files and places", (await ev("document.querySelectorAll('.ctxm')[1].querySelectorAll('[data-i]').length")) >= 4); await shot("book_" + lang);
  await key("Escape"); await sleep(50); check("Escape closes one level", (await ev("document.querySelectorAll('.ctxm').length")) === 1); await key("Escape");
  check("and then the menu", (await ev("document.querySelectorAll('.ctxm').length")) === 0);
  check("the empty space has a menu of the view", (await right(".hstart", 0.03, 0.05)) >= 5); await shut();
  await ev("document.querySelector('#hFind').focus()"); check("a field to type in keeps the menu of the browser", (await right("#hFind")) === 0);

  // pages: open with the keyboard, change something, take it back
  await view("pages", ".pg[data-pos]");
  check("a page has a menu", (await right('.pg[data-pos="2"]')) > 12); await shot("page_" + lang);
  await pick("t('Type')"); await sleep(120); await pick("t(cap(PAGE_TYPES().chapter))", 1);
  check("the type is set from the menu", await until("S.pages[1].overrides.ptype === 'chapter'")); await sleep(300);
  await right('.pg[data-pos="2"]'); await key("ArrowDown"); await key("ArrowDown"); check("arrows walk through it", (await ev("document.querySelectorAll('.ctxm button').length && document.activeElement.closest('.ctxm') !== null"))); await shut();
  const k2 = await ev("S.pages[1].key"); await ev("movePageTo(S.pages[1], 0)"); await sleep(400); check("move to the front", (await ev("S.pages[0].key")) === k2);
  await ev("S.undo.pop().fn()"); await sleep(500); check("and back", (await ev("S.pages[1].key")) === k2);

  // the queue: a finished task again, with changes, and a copy on another folder
  await ev("api(P('jobs'), 'POST', { kind: 'check' })"); await view("queue", "#queueLine");
  await until("(S.jobs || []).some((j) => j.kind === 'check' && j.state === 'done')", 60000); await ev("paintQueueRecent()"); await until("!!document.querySelector('#qRecent [data-job-id]')");
  const more = await spot("#qRecent [data-job-id] [data-more]"); await mouse("mousePressed", ...more, "left"); await mouse("mouseReleased", ...more, "left"); await sleep(150);
  check("the button with the dots opens the menu of a finished task", (await ev("document.querySelectorAll('.ctxm [data-i]').length")) >= 5); await shot("queue_" + lang); await shut();
  await ev("window.sent = []; window.api0 = api; api = (p, m, b) => (m === 'POST' && /jobs$/.test(p) ? (sent.push(b), Promise.resolve({ id: 'x', state: 'running' })) : api0(p, m, b))");
  await ev("document.querySelector('#qRecent [data-again]').click()"); await sleep(200); check("Run again works on the queue page", (await ev("sent.length && sent[0].kind")) === "check");
  await ev("LASTJOBS.rows.unshift({ id: 'e1', project: S.project, kind: 'export', state: 'done', started: 1, ended: 60, params: { variants: ['color'], ocr: true } }); setHtml(document.querySelector('#qRecent'), historyRow(LASTJOBS.rows[0]))");
  await right("#qRecent [data-job-id=e1]"); await pick("t('Run again differently')"); await sleep(150); await shot("again_" + lang); await pick("t('Export and copy to')", 1); await until("document.querySelectorAll('.ctxm').length === 3"); await sleep(150); await shot("places_" + lang);
  check("the places are listed with their free room", /\d/.test(await ev("document.querySelectorAll('.ctxm')[2]?.innerText || ''")));
  await ev("document.querySelectorAll('.ctxm')[2].querySelector('[data-i]:not([aria-disabled])').click()"); await sleep(200);
  check("an export with a copy keeps its other wishes", (await ev("(() => { const b = sent[sent.length - 1]; return b.kind === 'export' && !!b.copy_to && b.variants[0] === 'color'; })()")), await ev("JSON.stringify(sent[sent.length - 1])"));
  await ev("api = api0");
  if (far) { await ev(`api(P('jobs'), 'POST', { kind: 'copy', to: ${JSON.stringify(far)} })`); await until(`(S.jobs || []).some((j) => j.kind === 'copy' && j.state !== 'queued' && j.state !== 'running')`, 20000);
    check("the finished files are copied without a new export", existsSync(join(far, project)) && readdirSync(join(far, project)).some((f) => f.endsWith(".pdf")), await ev("JSON.stringify((S.jobs || []).find((j) => j.kind === 'copy'))")); }

  // the switch for empty pages stands among the options, on at first; the preset Archive turns it off
  await view("export", "#xEmpty"); check("the switch for empty pages is there and on", await ev("document.querySelector('.xpanel #xEmpty').checked"));
  await ev("document.querySelector('[data-preset=archive]').click()"); await until("document.querySelector('#xEmpty') && !document.querySelector('#xEmpty').checked", 6000); check("Archive keeps them", await ev("!document.querySelector('#xEmpty').checked && document.querySelector('[data-preset=archive]').classList.contains('on')"));

  // a finished PDF opens in the PDF program of the computer, without it in a tab (both only written down here)
  await ev("window.asked = []; window.tabs = []; window.api1 = api; window.open0 = window.open; window.open = (u) => { tabs.push(u); return null; }; window.pdfFail = false; api = (p, m, b) => (/reveal$/.test(p) ? (asked.push(b), pdfFail ? Promise.reject(new Error('no')) : Promise.resolve({ ok: true })) : api1(p, m, b))");
  await view("export", "#files a[href$='.pdf']"); await ev("document.querySelector(\"#files a[href$='.pdf']\").click()"); await sleep(150);
  check("a click on a PDF asks for the PDF program", await ev("asked.length === 1 && asked[0].open === true && /\\.pdf$/.test(asked[0].file) && !tabs.length"), await ev("JSON.stringify([asked, tabs])"));
  await ev("pdfFail = true; document.querySelector(\"#files a[href$='.pdf']\").click()"); await sleep(150);
  check("without a PDF program it opens in a tab", await ev("tabs.length === 1 && /files\\/.+\\.pdf$/.test(tabs[0])"), await ev("JSON.stringify(tabs)"));
  await ev("api = api1; window.open = open0");

  // settings, reader, messages, a window
  await view("settings", ".sr[data-row]"); await ev("document.querySelector('.sxnav [data-go]:nth-child(3)').click()"); await sleep(150);
  check("a setting has a menu", (await right(".sxg:not(.off):not(.hidden) .sr[data-row]:not(.hidden)", 0.2)) >= 2); await shot("setting_" + lang); await shut();
  await view("read", ".sheet[data-key]"); check("a page in the reader has a menu", (await right(".sheet[data-key]", 0.5, 0.9)) >= 6); await shot("reader_" + lang); await shut();
  await ev("toast('x y z', 'ok', { label: 'u', fn() {} }); toggleDrawer(true)"); await sleep(200); check("a message has a menu", (await right("#drawerList li")) >= 2); await shut(); await ev("toggleDrawer(false)");

  // the editor: short right click, held right button, inner circle, Alt, W
  await view("edit", "#edImg"); await until("document.querySelector('#edImg').naturalWidth > 0"); await sleep(400);
  check("a short right click shows the menu", (await right("#edPaper", 0.5, 0.5)) >= 8); await shot("edmenu_" + lang); await shut(); await sleep(400);
  const c = await spot("#edPaper", 0.5, 0.5), hold = async (dx, dy, name) => { await mouse("mousePressed", ...c, "right"); await sleep(330); if (name) await shot(name + "_open_" + lang); for (const f of [0.3, 0.7, 1]) await mouse("mouseMoved", c[0] + dx * f, c[1] + dy * f, "right"); await sleep(60); if (name) await shot(name + "_" + lang); await mouse("mouseReleased", c[0] + dx, c[1] + dy, "right"); await sleep(250); };
  await hold(0, -105, "ring"); check("held and moved up: the first tool", (await ev("ED.tool")) === "mark" && !(await ev("RING.on")));
  await hold(0, 105); check("held and moved down: the opposite tool", (await ev("ED.tool")) === "spots", await ev("ED.tool"));
  await hold(150, 210); check("a wide flick still means a tool", (await ev("ED.tool")) === "redact" || (await ev("ED.tool")) === "erase", await ev("ED.tool"));
  await hold(0, -50, "ring2"); await hold(50, 0); check("the inner circle sets the right click", (await ev("localStorage.edSecond")) === "undo", await ev("localStorage.edSecond"));
  check("nothing was drawn by all this", (await ev("(ED.shown || []).length")) === 0);
  await ev("edTool('mark')"); await mouse("mouseMoved", c[0] + 3, c[1] + 3); await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Alt", code: "AltLeft", modifiers: 1 }); await sleep(500);
  check("Alt held: the ring", await ev("RING.on")); await mouse("mouseMoved", c[0] + 100, c[1] - 36); await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Alt", code: "AltLeft" }); await sleep(200);
  check("and let go: the tool", !(await ev("RING.on")) && (await ev("ED.tool")) !== "mark", await ev("ED.tool"));
  await key("w", "KeyW"); await key("ArrowRight"); await key("ArrowRight"); await key("Enter"); check("W, arrows, Enter: the keyboard way", (await ev("ED.tool")) === "note", await ev("ED.tool"));
  // an area: drawn, then recoloured and deleted from its menu
  await ev("localStorage.edSecond = 'menu'; edTool('mark')"); const a0 = await spot("#edPaper", 0.3, 0.3), a1 = await spot("#edPaper", 0.6, 0.4);
  await mouse("mousePressed", ...a0, "left"); await mouse("mouseMoved", (a0[0] + a1[0]) / 2, a1[1], "left"); await mouse("mouseMoved", ...a1, "left"); await mouse("mouseReleased", ...a1, "left"); await until("ED.notes.length === 1");
  const mid = [(a0[0] + a1[0]) / 2, (a0[1] + a1[1]) / 2];
  await mouse("mousePressed", ...mid, "right"); await mouse("mouseReleased", ...mid, "right"); await sleep(150); await pick("t('Colour')"); await sleep(120); await shot("area_" + lang); await pick("cap(t('blue'))", 1);
  check("an area gets another colour", await until("ED.notes.length === 1 && ED.notes[0].color === 'blue'"));
  await mouse("mousePressed", ...mid, "left"); await mouse("mouseMoved", mid[0] + 20, mid[1] + 20, "left"); await mouse("mouseMoved", mid[0] + 40, mid[1] + 40, "left"); await mouse("mouseReleased", mid[0] + 40, mid[1] + 40, "left"); await sleep(500);
  check("an area can be dragged", (await ev("ED.notes.length")) === 1, await ev("JSON.stringify(ED.notes)"));
  await ev("(async () => { while (ED.notes.length) await noteDrop(ED.notes[0].id); edPaint(); })()"); await sleep(200);
  const f0 = await spot("#edPaper", 0.5, 0.5);
  await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: f0[0], y: f0[1] }] }); await sleep(650); check("a resting finger opens the ring", await ev("RING.on")); await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }); await sleep(100); await ev("ringClose()");

  // a phone: the second level takes the place of the first
  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 800, deviceScaleFactor: 2, mobile: true }); await view("pages", ".pg[data-pos]");
  await right('.pg[data-pos="1"]'); await pick("t('Mode')"); await sleep(150); await shot("phone_" + lang);
  check("on a phone one menu with a way back", (await ev("document.querySelectorAll('.ctxm').length")) === 1 && !!(await ev("!!document.querySelector('.ctxm [data-back]')")));
  check("it stays inside the window", await ev("(() => { const r = document.querySelector('.ctxm').getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight; })()")); await shut();
  check("no script errors", !errors.length, errors.join(" | ")); ws.close();
}
main().catch((e) => { console.error(e); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log(failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 300); });
