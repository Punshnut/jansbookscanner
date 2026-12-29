// Where things lie, as settings: choosing a folder with the search, for all books and for one book (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home): node tests/ui_placeset.mjs <port> <project> <folder for pictures> <language> <path of a second folder>
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [port, project, out, lang = "en", drive] = process.argv.slice(2);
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `placeset_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const q = JSON.stringify(project);
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/` }); await sleep(1200);
  await ev(`localStorage.setItem('lang','${lang}'); localStorage.setItem('setScope','all'); localStorage.setItem('setLevel','basic'); localStorage.setItem('setCur','')`); await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=settings` }); await send("Page.reload"); await sleep(1500);
  const where = () => ev(`fetch('/api/projects/' + ${q} + '/places').then((r) => r.json())`), key = (k) => ev(`document.querySelector('#plPick input').dispatchEvent(new KeyboardEvent('keydown', { key: '${k}', bubbles: true, cancelable: true }))`);
  const type = (text) => ev(`(() => { const i = document.querySelector('#plPick input'); i.value = ${JSON.stringify(text)}; i.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  const open = async (k) => { await ev(`document.querySelector('[data-place=${k}]').click()`); for (let i = 0; i < 40 && !(await ev("!!document.querySelector('#plPick li[data-i]')")); i++) await sleep(150); };
  const redraw = async () => { await sleep(1500); await ev("(async () => { go('settings'); await viewSettings(); const s = [...document.querySelectorAll('.sxg')].find((x) => x.querySelector('[data-row=place_work]')); document.querySelector(`[data-go=\"${s.id}\"]`).click(); })()"); await sleep(700); };
  for (let i = 0; i < 40 && !(await ev("!!document.querySelector('[data-place]')")); i++) await sleep(200); await redraw();
  check("three places as settings, first in their group", await ev("[...document.querySelectorAll('[data-row]:not(.hidden)')].filter((r) => r.offsetParent).slice(0, 3).map((r) => r.dataset.row).join() === 'place_book,place_work,place_finished'"));
  await shot("all_" + lang);
  const edges = JSON.parse(await ev(`(() => { localStorage.setItem('setLevel', 'all'); document.querySelector('[data-lv=all]').click(); const right = new Set(), high = new Set(), cur = SETCUR;
    for (const b of document.querySelectorAll('[data-go]:not(.hidden)')) { b.click(); for (const r of document.querySelectorAll('.sxg:not(.off) .sr:not(.wide) .src')) { const c = r.lastElementChild; if (!c || !r.offsetParent) continue; right.add(Math.round(c.getBoundingClientRect().right)); const f = c.matches('.sw') ? null : c.querySelector('input,button') || c; if (f) high.add(Math.round(f.getBoundingClientRect().height)); } }
    document.querySelector('[data-lv=basic]').click(); document.querySelector('[data-go="' + cur + '"]').click(); return JSON.stringify([[...right], [...high]]); })()`));
  check("every control of every group has one height and ends on one line", edges[0].length === 1 && edges[1].length === 1, JSON.stringify(edges));
  await open("place_work"); await shot("pick_" + lang);
  check("known folders and 'with the book' are offered", await ev("document.querySelectorAll('#plPick li[data-i]').length >= 2"));
  await type("zzz-nothing"); await sleep(500); check("a search without a hit says so", await ev("!!document.querySelector('#plPick li.none')"));
  await type(drive.slice(0, -2)); await sleep(700); check("a typed path is completed", await ev(`[...document.querySelectorAll('#plPick li')].some((l) => l.textContent.includes(${JSON.stringify(drive)}))`)); await shot("typed_" + lang);
  await key("Escape"); await sleep(200); check("Escape changes nothing", await ev("!document.querySelector('#plPick')") && (await where()).work.place === "");
  await open("place_work"); await type(drive); await sleep(700); await key("Enter"); await sleep(1500);
  check("for all books it is noted, the book stays until its export", await ev(`fetch('/api/places').then((r) => r.json()).then((l) => l.some((f) => f.path === ${JSON.stringify(drive)} && f.work))`) && (await where()).work.place === "");
  await ev("localStorage.setItem('setScope','book')"); await redraw(); await shot("book_" + lang);
  await open("place_work"); await type(drive); await sleep(700); await key("Enter"); await sleep(900); await shot("ask_" + lang);
  await ev("document.querySelector('#askYes').click()"); for (let i = 0; i < 80 && (await where()).work.place !== drive; i++) await sleep(400);
  check("for one book the files move at once", (await where()).work.place === drive, JSON.stringify(await where()));
  await sleep(1800); await redraw(); await shot("moved_" + lang);
  check("the straightened pages went along and are found", await ev(`fetch('/api/cleanup/plan').then((r) => r.json()).then((p) => !!p.books.find((b) => b.name === ${q}).cells.processed)`));
  await ev("THEME.set('light')"); await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 1000, deviceScaleFactor: 2, mobile: true }); await sleep(600);
  check("nothing sticks out on a phone", await ev("document.documentElement.scrollWidth <= innerWidth + 1")); await shot("phone"); await send("Emulation.clearDeviceMetricsOverride"); await ev("THEME.set('dark')");
  await open("place_work"); await key("Enter"); await sleep(900); await ev("document.querySelector('#askYes').click()"); for (let i = 0; i < 80 && (await where()).work.place !== ""; i++) await sleep(400);
  check("and back to the book", (await where()).work.place === "");
  check("no script error", !errors.length, errors.join(" | "));
}
main().catch((e) => { console.log("FAIL", e.message); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log("Result:", failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 400); });
