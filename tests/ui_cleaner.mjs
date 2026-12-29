// Free up space: what is chosen, what it gives, single things spared, a book kept, and that exactly the chosen things go (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home): node tests/ui_cleaner.mjs <port> <project> [folder for pictures] [language] [a book whose raw pictures may go]
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [port, project, out, lang = "en", victim] = process.argv.slice(2);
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `cleaner_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const q = JSON.stringify(project), cells = `CLN.plan.books.find((b) => b.name === ${q}).cells`;
  const tick = (sel) => ev(`(() => { document.querySelector(${JSON.stringify("#cleaner ")} + ${JSON.stringify(sel)}).click(); return true; })()`);
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/` }); await sleep(1200);
  await ev(`localStorage.setItem('lang','${lang}')`); await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=home` }); await send("Page.reload"); await sleep(1500); await ev("go('storage')");
  for (let i = 0; i < 60 && !(await ev("!!document.querySelector('#cleaner .clfoot')")); i++) await sleep(300);
  check("the tool stands in the storage view, quick things chosen", await ev("[...CLN.kinds].join() === 'small,temp,pdfparts' && document.querySelectorAll('#cleaner .clbook').length === CLN.plan.books.length"));
  await ev("document.querySelector('#cleaner').scrollIntoView()"); await sleep(300); await shot("quick_" + lang);
  await tick("[data-set=more]"); await sleep(200); await shot("more_" + lang);
  check("the sum is that of the chosen cells", await ev("(() => { let n = 0; for (const b of CLN.plan.books) for (const k of ['small','temp','pdfparts','reads','render']) n += b.kept || b.busy ? 0 : (b.cells[k] || { mb: 0 }).mb; return Math.abs(clnSum().mb - n - CLN.plan.leftovers.reduce((s, l) => s + l.mb, 0)) < 0.01; })()"));
  if (await ev("document.querySelector('#cleaner [data-every]').checked")) await tick("[data-every]");
  check("no book, nothing to do", await ev("document.querySelector('#cleaner [data-left]') !== null || document.querySelector('#cleaner [data-go]').disabled"));
  await tick(`[data-b=${q}]`); await tick(`[data-open=${q}]`); await sleep(200);
  await tick(`[data-c=${JSON.stringify(project + "|render")}]`); await sleep(200);
  check("one thing of one book is spared", await ev(`clnSum().books.length === 1 && !clnSum().books[0][1].includes('render')`));
  await tick(`[data-c=${JSON.stringify(project + "|processed")}]`); await sleep(200);
  check("one thing more, for this book only", await ev(`clnSum().books.length === 1 && clnSum().books[0][1].includes('processed')`), await ev("JSON.stringify(clnSum().books.map((b) => [b[0].name, b[1]]))"));
  await shot("cells_" + lang);
  await tick(`[data-keep=${q}]`); await sleep(500);
  check("a kept book takes no part", await ev("clnSum().books.length === 0")); await tick(`[data-keep=${q}]`); await sleep(500);
  const was = await ev(`JSON.stringify(${cells})`);
  await tick("[data-go]"); await sleep(400); await shot("ask_" + lang); await ev("(document.querySelector('#askYes').click(), true)");
  for (let i = 0; i < 40 && (await ev(`!!${cells}.processed`)); i++) await sleep(250); await sleep(800);
  check("exactly the chosen things went", await ev(`!${cells}.processed && !!${cells}.render`), was + (await ev(`JSON.stringify(${cells})`)));
  await ev("THEME.set('light')"); await sleep(400); await ev("document.querySelector('#cleaner').scrollIntoView()"); await shot("light");
  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 1100, deviceScaleFactor: 2, mobile: true }); await sleep(500); await ev("document.querySelector('#cleaner').scrollIntoView()"); await sleep(200);
  check("nothing sticks out on a phone", await ev("document.documentElement.scrollWidth <= innerWidth + 1"), await ev("String(document.documentElement.scrollWidth)")); await shot("phone");
  await send("Emulation.clearDeviceMetricsOverride"); await ev("THEME.set('dark')"); await sleep(400);
  if (victim) {                                                                    // the raw pictures of a book made for this
    const v = JSON.stringify(victim), rawmb = `fetch('/api/cleanup/plan').then((r) => r.json()).then((p) => p.books.find((b) => b.name === ${v}).raw)`;
    await tick("[data-raw]"); await sleep(400);
    check("no book is chosen beforehand", await ev("!document.querySelector('[data-rb]:checked') && document.querySelector('[data-rnext]').disabled")); await shot("raw1_" + lang);
    await ev(`document.querySelector('[data-rb=${v}]').click()`); for (let i = 0; i < 40 && (await ev("document.querySelector('[data-rnext]').disabled")); i++) await sleep(250); await shot("raw2_" + lang);
    check("the finished files can be looked through", await ev("document.querySelectorAll('.rawlook a[href]').length > 0"));
    await ev("document.querySelector('[data-rnext]').click()"); await sleep(300);
    check("the second question waits for every point", await ev("document.querySelector('[data-rdel]').disabled && document.querySelectorAll('[data-rc]').length === 4"));
    await ev("[...document.querySelectorAll('[data-rc]')].slice(1).forEach((x) => x.click())"); check("three of four are not enough", await ev("document.querySelector('[data-rdel]').disabled")); await shot("raw3_" + lang);
    await ev("document.querySelector('[data-rc]').click()"); await ev("document.querySelector('[data-rdel]').click()"); for (let i = 0; i < 40 && !(await ev(`${rawmb}.then((r) => !!r.gone)`)); i++) await sleep(300);
    check("then they are gone, the finished files stay", await ev(`${rawmb}.then((r) => r.mb === 0 && !!r.gone)`) && await ev(`fetch('/api/projects/' + ${v}).then((r) => r.json()).then((i) => Object.keys(i.files).some((n) => n.endsWith('.pdf')))`));
    check("no export starts any more", await ev(`fetch('/api/projects/' + ${v} + '/jobs', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-JBS': '1' }, body: '{"kind":"export"}' }).then((r) => !r.ok)`)); await sleep(900); await shot("raw4_" + lang);
  }
  check("no script error", !errors.length, errors.join(" | "));
}
main().catch((e) => { console.log("FAIL", e.message); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log("Result:", failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 400); });
