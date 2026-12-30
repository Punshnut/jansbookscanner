// The phone page: the remote beside the library, a book opened on the phone, turned with a finger, zoomed, read as text, searched; nothing is stored on the phone.
// Usage (the server must already run, the sample book is exported): node tests/ui_phone.mjs <port> <project> [picture folder] [language]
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
  const r = await (await fetch(`http://127.0.0.1:${port}/api/remote`, { method: "POST", headers: { "X-JBS": "1", "Content-Type": "application/json" }, body: '{"on":true}' })).json();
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `phone_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const touch = (type, ...pts) => send("Input.dispatchTouchEvent", { type, touchPoints: pts.map(([x, y], i) => ({ x, y, id: i })) });
  const swipe = async (x0, y0, x1, y1, steps = 6, wait = 16) => { await touch("touchStart", [x0, y0]); for (let i = 1; i <= steps; i++) { await touch("touchMove", [x0 + ((x1 - x0) * i) / steps, y0 + ((y1 - y0) * i) / steps]); await sleep(wait); } await touch("touchEnd"); await sleep(380); };
  const tap = async (x, y, wait = 380) => { await touch("touchStart", [x, y]); await touch("touchEnd"); await sleep(wait); };
  const size = (width, height) => send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 2, mobile: true });
  const dark = (on) => send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: on ? "dark" : "light" }] });
  await send("Runtime.enable"); await send("Page.enable"); await send("Log.enable"); await size(390, 844); await send("Emulation.setTouchEmulationEnabled", { enabled: true }); await dark(true);
  await send("Page.navigate", { url: `http://127.0.0.1:${r.port}/` });
  check("the code is asked for first, no library before it", await until("document.body && document.body.classList.contains('locked') && getComputedStyle(document.querySelector('#nav')).display === 'none'"));
  await ev(`$('pin').value = '${r.pin}'; $('go').click()`);
  check("then the remote is there as before", await until("!$('main').classList.contains('hide') && !$('lay-scan').classList.contains('hide')")); await shot("remote");
  await ev("$('tLib').click()");
  check("the library shows the books with their covers", await until(`!!document.querySelector('[data-b="${project}"] img') && [...document.querySelectorAll('.bk img')].some((i) => i.naturalWidth > 50)`)); await sleep(300); await shot("library_" + lang);
  await ev(`document.querySelector('.bk[data-b="${project}"]').click()`);
  const seen = "RD.slides.get(RD.at) && RD.slides.get(RD.at).querySelector('img') && RD.slides.get(RD.at).querySelector('img').naturalWidth > 200";
  check("a book opens with its page", await until(seen)); await sleep(400); await shot("reader");
  await swipe(320, 400, 60, 410); check("a swipe to the left turns on", await ev("RD.at === 1"), await ev("RD.at")); await until(seen);
  check("the bars make room", await ev("$('rd').classList.contains('bare')")); await shot("page");
  await swipe(60, 400, 320, 390); check("to the right turns back", await ev("RD.at === 0"), await ev("RD.at"));
  await swipe(200, 400, 150, 402, 5, 90); check("a short slow one does not turn", await ev("RD.at === 0 && !/[1-9]px/.test(RD.slides.get(0).style.transform)"), await ev("RD.slides.get(0).style.transform"));
  await tap(370, 500); check("a tap at the side turns", await ev("RD.at === 1"), await ev("RD.at"));
  await tap(195, 420, 500); check("a tap in the middle brings the bars back", await ev("!$('rd').classList.contains('bare')")); await until(seen);
  await tap(150, 300, 60); await tap(150, 300, 500); check("a double tap looks closer", await ev("RD.z > 2 && RD.at === 1"), await ev("RD.z"));
  await swipe(200, 500, 180, 420); check("and the page can be moved", await ev("RD.at === 1 && RD.z > 2")); await until("RD.slides.get(1).querySelector('img').naturalWidth > 1200", 4000); await shot("zoom");
  await tap(150, 300, 60); await tap(150, 300, 500); check("again: the whole page", await ev("RD.z === 1"));
  await touch("touchStart", [150, 400], [240, 400]); for (let i = 1; i < 7; i++) { await touch("touchMove", [150 - i * 12, 400], [240 + i * 12, 400]); await sleep(16); } await touch("touchEnd"); await sleep(200);
  check("two fingers zoom", await ev("RD.z > 1.8 && RD.at === 1"), await ev("RD.z")); await ev("home(); draw()");
  await size(844, 390); await sleep(400); check("sideways the page is as wide as the screen", await ev("RD.slides.get(1).size[0] === 844 && RD.y > 100"), await ev("JSON.stringify(RD.slides.get(1).size)")); await shot("sideways");
  await swipe(420, 300, 420, 120); check("and moves up and down", await ev("RD.at === 1 && RD.y < room(RD.slides.get(1))[1] - 100")); await size(390, 844); await sleep(400);
  await ev("$('rText').click()"); check("the page as text", await until("document.querySelectorAll('.slide article p').length > 2")); await sleep(300); await shot("text");
  await swipe(60, 400, 320, 405); check("it turns the same way", await ev("RD.at === 0"), await ev("RD.at")); await ev("$('sPlus').click(); $('rNight').click()"); await until("!!RD.slides.get(0).querySelector('article')"); await ev("$('rd').classList.remove('bare')"); await sleep(300); await shot("night");
  await ev("$('rText').click(); $('rNight').click(); $('rFind').click(); $('fq').value = 'Alice'; $('fq').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))");
  check("a word is found in the book", await until("document.querySelectorAll('#list [data-k]').length > 0")); await ev("document.querySelector('#list [data-k]').click()");
  check("and marked on its page", await until("RD.slides.get(RD.at).querySelectorAll('.pg i').length > 0")); await until(seen); await sleep(300); await shot("hit");
  await ev("$('rList').click()"); check("the contents open", await until("!!$('list')")); await sleep(250); await ev("history.back()"); check("back closes them first", await until("$('sheet').classList.contains('hide') && RD.open"));
  await ev("turnTo(0, false); $('slide').value = 1; $('slide').oninput(); $('slide').onchange()"); check("the slider jumps", await ev("RD.at === 1")); await ev("turnTo(RD.pages.length - 1, false)"); await until(seen); await sleep(1300);
  await swipe(320, 400, 60, 400); check("after the last page nothing turns", await ev("RD.at === RD.pages.length - 1"));
  await ev("history.back()"); check("back leads to the library", await until("!RD.open && $('rd').classList.contains('hide')"));
  check("the place is remembered by the computer", await until("!!document.querySelector('.go[data-b]')")); await dark(false); await sleep(300); await shot("continue"); await ev("document.querySelector('.go[data-b]').click()"); check("reading goes on there", await until("RD.open && RD.at === RD.pages.length - 1")); await ev("history.back()"); await until("!RD.open");
  await ev("$('lq').value = 'Rabbit'; paintBooks(); $('deep').click()"); check("words are found in all books", await until("!!document.querySelector('[data-h] mark')")); await sleep(200); await shot("search");
  check("nothing is stored on the phone", await ev("localStorage.length === 0 && sessionStorage.length === 0 && !document.cookie && (typeof caches === 'undefined' || caches.keys().then((k) => k.length === 0))"));
  await ev("$('tRemote').click()"); check("the remote is one tap away", await until("!$('main').classList.contains('hide') && $('lib').classList.contains('hide')")); await shot("remote_light");
  await ev("post('/lib/place', {})"); await fetch(`http://127.0.0.1:${port}/api/remote`, { method: "POST", headers: { "X-JBS": "1", "Content-Type": "application/json" }, body: '{"action":"disconnect"}' });
  check("a disconnected phone sees nothing any more", await until("document.body.classList.contains('locked')"));
  check("no script errors", !errors.length, errors.join(" | ")); ws.close();
}
main().catch((e) => { console.error(e); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log(failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 300); });
