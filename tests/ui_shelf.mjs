// The shelves and the overview of the pages: sort, filter by place, one size for every card, the wheel works beside the pages, a repaint keeps the place (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home of several books): node tests/ui_shelf.mjs <port> <project with many pages> [folder for pictures] [language]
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `shelf_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=home` }); await sleep(1500);
  await ev(`localStorage.setItem('lang','${lang}'); localStorage.removeItem('libView')`); await send("Page.reload"); await sleep(2500);
  const until = async (expr, ms = 8000) => { for (const end = Date.now() + ms; Date.now() < end; await sleep(100)) if (await ev(expr)) return true; return false; };
  const wheel = (x, y) => send("Input.dispatchMouseEvent", { type: "mouseWheel", x, y, deltaX: 0, deltaY: 300 });
  const set = (k, v) => ev(`(() => { const s = document.querySelector('.view.on [data-lib=${k}]'); s.value = ${JSON.stringify(v)}; s.dispatchEvent(new Event('change')); })()`);
  const names = () => ev("[...document.querySelectorAll('.view.on .lbook[data-proj]')].map((c) => c.dataset.proj)");
  for (const view of ["library", "projects"]) {
    await ev(`go('${view}')`); check(view + ": the books come", await until("document.querySelectorAll('.view.on .lbook[data-proj]').length > 1"));
    const all = (await names()).length;
    check(view + ": every card has the same height", (await ev("new Set([...document.querySelectorAll('.view.on .lbook[data-proj]')].map((c) => Math.round(c.getBoundingClientRect().height))).size")) === 1);
    check(view + ": no button leaves its card", await ev("[...document.querySelectorAll('.view.on .lacts .b')].every((b) => b.getBoundingClientRect().right <= b.closest('.lbook').getBoundingClientRect().right + 1)"));
    check(view + ": the tools have one height", (await ev("new Set([...document.querySelectorAll('.view.on .libbar :is(input,select,.b,.seg)')].map((n) => n.offsetHeight)).size")) === 1);
    await set("sort", "pages"); const n = await ev("[...document.querySelectorAll('.view.on .lbook[data-proj]')].map((c) => Number((c.querySelectorAll('.l1')[1].textContent.match(/(\\d+) (?:pages|Seiten)/) || [])[1]))");
    check(view + ": sorted by pages", n.every((x, i) => !i || n[i - 1] >= x), n.join());
    await ev("document.querySelector('.view.on #libDown').click()"); check(view + ": and the other way round", (await names()).join() !== "" && (await ev("LIB.down")) === true); await ev("document.querySelector('.view.on #libDown').click()");
    const place = await ev("document.querySelector('.view.on [data-lib=place]').options[1].value"); await set("place", place);
    check(view + ": only the books of one place", (await names()).length <= all && (await ev(`[...document.querySelectorAll('.view.on .lbook .plc')].every((x) => x.dataset.folder === ${JSON.stringify(place)})`)));
    await set("place", "all"); await ev("document.querySelector('.view.on [data-look=list]').click()"); await sleep(200); await shot(view + "_list_" + lang);
    check(view + ": rows of one height", (await ev("new Set([...document.querySelectorAll('.view.on .lbook[data-proj]')].map((c) => c.offsetHeight)).size")) === 1);
    await ev("document.querySelector('.view.on [data-look=cover]').click()"); await shot(view + "_" + lang); await set("sort", "recent");
    const width = () => ev("document.querySelector('.view.on .lbook[data-proj]').offsetWidth"), slide = (n) => ev(`(() => { const s = document.querySelector('.view.on #libSize'); s.value = ${n}; s.oninput(); s.onchange(); })()`);
    const wide = await width();
    for (const n of [130, 170, 400]) {
      await slide(n); await sleep(150); if (n !== 170) await shot(view + "_" + n + "_" + lang);
      check(view + ": size " + n + ", no button leaves its card", await ev("[...document.querySelectorAll('.view.on .lacts .b')].filter((b) => b.offsetWidth).every((b) => b.getBoundingClientRect().right <= b.closest('.lbook').getBoundingClientRect().right + 1)"));
      check(view + ": size " + n + ", every card has the same height", (await ev("new Set([...document.querySelectorAll('.view.on .lbook[data-proj]')].map((c) => Math.round(c.getBoundingClientRect().height))).size")) === 1);
    }
    check(view + ": the slider makes the cards larger", (await width()) > wide); check(view + ": and the size is kept", (await ev("JSON.parse(localStorage.getItem('libView')).size")) === 400); await slide(212);
    const box = "document.querySelector('.view.on .cv:has(img)')";
    await ev(`(() => { const b = ${box}, u = new URL(b.querySelector('img').src); showCovers({ [b.dataset.cover]: [decodeURIComponent(u.pathname.split('/').pop()), 4711] }); })()`);
    check(view + ": a new cover comes without a reload", await until(`${box}.querySelector('img').src.includes('v=4711')`));
  }
  // several books at once, saved views, the window for series and tags
  await ev("go('library')"); await until("document.querySelectorAll('.view.on .lbook[data-proj]').length > 1"); await sleep(300);
  const topOf = "Math.round(document.querySelector('.view.on .lbook[data-proj]').getBoundingClientRect().top)", before = await ev(topOf), click = (n, more = "") => ev(`document.querySelectorAll('.view.on .lbook[data-proj]')[${n}].dispatchEvent(new MouseEvent('click', { bubbles: true, ${more} }))`), picked = () => ev("document.querySelectorAll('.view.on .lbook.picked').length");
  await click(0, "metaKey: true"); check("marking starts with the command key", (await picked()) === 1 && (await ev("S.view")) === "library"); await click(1); check("then a click is enough", (await picked()) === 2); await shot("pick_" + lang);
  check("the bar for the marked books moves nothing", Math.abs((await ev(topOf)) - before) <= 1, `${before} ${await ev(topOf)}`);
  await click(1); check("and takes it back", (await picked()) === 1); await ev("viewLibrary()"); await sleep(500); check("a repaint keeps what is marked", (await picked()) === 1);
  await ev("document.querySelector('[data-pick=all]').click()"); check("all", (await picked()) === (await names()).length);
  await ev("void document.querySelector('[data-pick=series]').click()"); check("a window of its own asks for series and tags", await until("!!document.querySelector('dialog.askd[open]')")); await shot("series_" + lang);
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 }); check("Escape leaves it, nothing is changed", await until("!document.querySelector('dialog.askd')") && (await picked()) > 0);
  await ev("document.querySelector('[data-pick=shut]').click()"); check("marking ends", (await picked()) === 0 && (await ev("!!document.querySelector('.view.on #libSize')")));
  await ev("localStorage.removeItem('libViews')"); await set("sort", "title"); await ev("document.querySelector('#libViews').click()"); await sleep(150); await ev("void document.querySelector('.ctxm button, .ctxm [role=menuitem]').click()"); await until("!!document.querySelector('dialog.askd[open]')");
  await ev("(() => { const d = document.querySelector('dialog.askd'); d.querySelector('input').value = 'By title'; d.querySelector('.pri').click(); })()"); await until("libViews().length === 1"); await set("sort", "pages"); await ev("document.querySelector('#libViews').click()"); await sleep(150); await ev("document.querySelector('.ctxm button, .ctxm [role=menuitem]').click()"); check("a saved view comes back", await until("LIB.sort === 'title'")); await ev("localStorage.removeItem('libViews')"); await set("sort", "recent");
  await ev("go('pages')"); await until("document.querySelectorAll('#pgrid .pg').length > 20"); await sleep(600);
  for (const [name, x, y] of [["over the pages", 640, 500], ["at the left edge", 4, 500], ["at the right edge", 1262, 500], ["over the tools", 640, 150], ["over the head", 700, 30]]) {
    await ev("document.querySelector('#pgrid').scrollTop = 0"); await sleep(80); await wheel(x, y); check("the wheel turns the pages " + name, await until("document.querySelector('#pgrid').scrollTop > 50", 1500));
  }
  check("the window itself does not scroll", await ev("scrollY === 0 && getComputedStyle(document.documentElement).overflowY === 'hidden'"));
  await ev("document.querySelector('#pgrid').scrollTop = 900"); await sleep(200); await ev("viewPages()"); check("painted anew, the pages stay where they were", (await ev("document.querySelector('#pgrid').scrollTop")) === 900); await shot("pages_" + lang);
  for (const view of ["issues", "export", "settings"]) {
    await ev(`go('${view}')`); check(view + ": bar and pane", await until("!!document.querySelector('.view.on .libbar') && !!document.querySelector('.view.on .libbody.pane')")); await sleep(900);
    check(view + ": the tools have one height", (await ev("new Set([...document.querySelectorAll('.view.on .libbar :is(input,select,.b,.seg)')].filter((n) => n.offsetHeight).map((n) => n.offsetHeight)).size")) === 1);
    check(view + ": nothing runs out at the side", await ev("(() => { const p = document.querySelector('.view.on .pane'); return p.scrollWidth <= p.clientWidth + 1; })()"));
    if (await ev("(() => { const p = document.querySelector('.view.on .pane'); return p.scrollHeight > p.clientHeight + 60; })()")) { await wheel(700, 30); check(view + ": the wheel over the head moves the contents", await until("document.querySelector('.view.on .pane').scrollTop > 40", 1500)); await ev(`(${JSON.stringify(view)} === 'issues' ? viewIssues : ${JSON.stringify(view)} === 'export' ? viewExport : viewSettings)()`); check(view + ": painted anew, it stays there", await until("document.querySelector('.view.on .pane').scrollTop > 40", 2500)); }
    check(view + ": the window itself does not scroll", await ev("getComputedStyle(document.documentElement).overflowY === 'hidden' && scrollY === 0")); await shot(view + "_" + lang);
  }
  await ev("go('issues')"); await sleep(900); await ev("(() => { const q = document.querySelector('#iq'); q.value = 'zzzz'; q.oninput({ target: q }); })()"); check("the search in the findings", (await ev("document.querySelectorAll('#ibody td').length")) === 0); await ev("(() => { const q = document.querySelector('#iq'); q.value = ''; q.oninput({ target: q }); })()");
  await ev("go('export')"); await until("!!document.querySelector('#xDots')"); await ev("document.querySelector('#xDots').click()"); check("export: what is seldom needed is behind the dots", (await ev("document.querySelectorAll('.ctxm button, .ctxm [role=menuitem]').length")) >= 4);
  check("no script error", !errors.length, errors.join(" | "));
}
main().catch((e) => { console.log("FAIL", e.message); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log("Result:", failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 400); });
