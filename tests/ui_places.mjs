// Finished files on another disk and moving a book, by the storage view (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home): node tests/ui_places.mjs <port> <project> [folder for pictures] [language] [path of a second drive]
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `places_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const q = JSON.stringify(project), jobs = async () => { for (let i = 0; i < 90; i++) { await sleep(500); if (await ev("fetch('/api/jobs').then((r) => r.json()).then((l) => l.every((j) => !['queued','running'].includes(j.state)))")) return; } };
  const pick = (sel, value) => ev(`(() => { const s = document.querySelector('${sel}'); s.value = ${JSON.stringify(value)}; s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/` }); await sleep(1500);
  await ev(`localStorage.setItem('lang','${lang}')`); await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=storage` }); await send("Page.reload"); await sleep(1500); await ev("go('storage')"); await sleep(1500);
  check("the storage view shows a bar for the disk and the two choices", await ev("document.querySelectorAll('.diskrow').length >= 1 && document.querySelectorAll('#places [data-pl]').length === 2"));
  await shot("storage_" + lang);
  if (drive) {
    await pick('#places [data-pl=finished]', drive); await sleep(1500);
    check("the drive is on the list and takes the finished files", await ev(`fetch('/api/places').then((r) => r.json()).then((l) => l.some((f) => f.path === ${JSON.stringify(drive)} && f.finished))`));
    await ev(`api('projects/' + ${q} + '/jobs', 'POST', { kind: 'export', variants: ['bw'] })`); await jobs();
    const info = `fetch('/api/projects/' + ${q}).then((r) => r.json())`;
    check("the export lies on the drive and is served from there", await ev(`${info}.then(async (i) => i.finished.path.startsWith(${JSON.stringify(drive)}) && Object.keys(i.files).length > 3 && (await fetch('/api/projects/' + ${q} + '/files/' + Object.keys(i.files).find((n) => n.endsWith('.pdf')))).ok)`), await ev(`${info}.then((i) => JSON.stringify([i.finished, Object.keys(i.files)]))`));
    await ev("go('export')"); await sleep(1800); await shot("export_" + lang);
    await ev("document.querySelectorAll('#toast > *').forEach((x) => x.remove()); go('storage')"); await sleep(1500); await ev(`document.querySelector('[data-smove]').click()`); await sleep(900);
    check("nothing chosen: nothing to do", await ev("document.querySelector('#mvGo').disabled"));
    await pick('#mvBook', drive); await sleep(200); await shot("move_" + lang);
    await ev("document.querySelector('#mvGo').click()"); await jobs(); await sleep(800);
    check("the book lies on the drive, the finished files still there", await ev(`${info}.then((i) => i.folder.endsWith(${JSON.stringify(drive)}) && Object.keys(i.files).length > 3)`), await ev(`${info}.then((i) => i.folder)`));
    await ev("viewStorage()"); await sleep(1500); await shot("moved_" + lang);
    await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 1000, deviceScaleFactor: 2, mobile: true }); await sleep(600); await shot("phone"); await send("Emulation.clearDeviceMetricsOverride");
    await ev(`document.querySelector('[data-smove]').click()`); await sleep(900);
    await ev("document.querySelector('#mvBook').selectedIndex = 0; document.querySelector('#mvFiles').selectedIndex = 0; document.querySelector('#mvBook').onchange()"); await ev("document.querySelector('#mvGo').click()"); await jobs();
    check("and everything comes back", await ev(`${info}.then((i) => !i.folder.startsWith(${JSON.stringify(drive)}) && !i.finished.own && Object.keys(i.files).length > 3)`), await ev(`fetch('/api/jobs').then((r) => r.text())`));
  }
  check("no script error", !errors.length, errors.join(" | "));
}
main().catch((e) => { console.log("FAIL", e.message); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log("Result:", failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 400); });
