// Backups in the settings: choosing the folder, backing up, the check, bringing a state back, a drive that is away (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home): node tests/ui_backup.mjs <port> <project> <folder for pictures> <language> <path of an empty folder for the backups>
import { spawn } from "node:child_process";
import { mkdtempSync, renameSync, rmSync, writeFileSync } from "node:fs";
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
  const shot = async (n) => { await ev("document.querySelector('#setBackup h3')?.scrollIntoView({ block: 'center' })"); if (out) writeFileSync(join(out, `backup_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const q = JSON.stringify(project);
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/` }); await sleep(1200);
  await ev(`localStorage.setItem('lang','${lang}'); localStorage.setItem('setScope','all'); localStorage.setItem('setLevel','all'); localStorage.setItem('setCur','')`); await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=settings` }); await send("Page.reload"); await sleep(1500);
  const api = (path) => ev(`fetch('/api/${path}').then((r) => r.json())`), until = async (e, n = 60) => { for (let i = 0; i < n; i++) { if (await ev(e)) return true; await sleep(400); } return false; };
  const type = (text) => ev(`(() => { const i = document.querySelector('#plPick input'); i.value = ${JSON.stringify(text)}; i.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  const view = async (scope) => { await ev(`(async () => { localStorage.setItem('setScope','${scope}'); go('settings'); await viewSettings(); const s = document.querySelector('[data-row=backup_dir]').closest('.sxg'); document.querySelector('[data-go="' + s.id + '"]').click(); })()`); await sleep(900); };
  for (let i = 0; i < 40 && !(await ev("!!document.querySelector('[data-row=backup_dir]')")); i++) await sleep(200);
  await view("all"); check("without a folder there is only the setting", await ev("!document.querySelector('#setBackup').children.length")); await shot("none_" + lang);
  await ev("document.querySelector('[data-folder=backup_dir]').click()"); await sleep(600); check("'off' is offered", await ev("!!document.querySelector('#plPick li[data-i]')"));
  await type(drive); await sleep(700); await shot("pick_" + lang); await ev("document.querySelector('#plPick input').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))"); await sleep(1500);
  check("the folder is set for all books", (await api("settings")).global.backup_dir === drive); await view("all"); await shot("all_" + lang);
  await ev("document.querySelector('[data-bkall]').click()"); check("every book is backed up", await until("fetch('/api/backup').then((r) => r.json()).then((d) => d.books.every((b) => b.states === 1 && !b.due))"), JSON.stringify(await api("backup")));
  await view("book"); check("the state is listed", await ev("document.querySelectorAll('[data-bkback]').length === 1")); await shot("book_" + lang);
  await until("!!document.querySelector('[data-bkcheck]:not([disabled])')"); await ev("document.querySelector('[data-bkcheck]').click()"); check("the check reads it", await until(`fetch('/api/jobs').then((r) => r.json()).then((l) => l.some((j) => j.kind === 'verify' && j.state === 'done' && j.result.files > 3 && !j.result.bad.length))`)); await sleep(800); await view("book");
  await ev("document.querySelector('[data-bkback]').click()"); await sleep(400); await shot("bring_" + lang); check("nothing is preselected that replaces the book", await ev("document.querySelector('#modalBody .pri').dataset.bkgo === '0'"));
  await ev("document.querySelector('[data-bkgo=\"0\"]').click()"); check("it comes back as a further book", await until(`fetch('/api/projects').then((r) => r.json()).then((l) => l.filter((p) => p.name.startsWith(${q})).length === 2)`), JSON.stringify((await api("projects")).map((p) => p.name)));
  renameSync(drive, drive + "_away"); await view("book");
  check("drive away: said, states still shown, buttons off", await ev("!!document.querySelector('#setBackup .from.warn') && document.querySelectorAll('[data-bkback]').length === 1 && document.querySelector('[data-bknow]').disabled")); await shot("away_" + lang);
  renameSync(drive + "_away", drive); await view("book"); check("and back again", await ev("!document.querySelector('[data-bknow]').disabled"));
  await ev("THEME.set('light')"); await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 1000, deviceScaleFactor: 2, mobile: true }); await sleep(600);
  check("nothing sticks out on a phone", await ev("document.documentElement.scrollWidth <= innerWidth + 1")); await shot("phone"); await send("Emulation.clearDeviceMetricsOverride"); await ev("THEME.set('dark')");
  check("no script error", !errors.length, errors.join(" | "));
}
main().catch((e) => { console.log("FAIL", e.message); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log("Result:", failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 400); });
