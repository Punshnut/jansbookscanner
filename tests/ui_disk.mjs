// The free space at the top right: always there, follows the view, lists every disk of the settings on pointing at it (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home): node tests/ui_disk.mjs <port> <project> [folder for pictures] [language]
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `disk_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const mouse = async (x, y) => send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y, pointerType: "mouse" });
  const point = async () => { const [x, y] = await ev("(() => { const r = document.querySelector('#disk').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()"); await mouse(x, y); await sleep(500); };
  const open = "!document.querySelector('#diskPop').classList.contains('hidden')", chip = "document.querySelector('#disk')";
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/` }); await sleep(1500);
  await ev(`localStorage.setItem('lang','${lang}')`); await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=home` }); await send("Page.reload"); await sleep(2500);
  check("the free space is there without a book", await ev(`DISK.key === '' && !${chip}.classList.contains('hidden') && /\\d/.test(${chip}.textContent)`), await ev(`${chip}.outerHTML`));
  await ev("go('pages')"); await sleep(800);
  check("a book view asks for the disk of the book", await ev(`DISK.key === ${JSON.stringify(project)} && DISK.list.some((v) => v.here)`), await ev("JSON.stringify(DISK)"));
  await point();
  check("pointing at it lists every disk", await ev(`${open} && document.querySelectorAll('#diskPop .vol').length === DISK.list.length`));
  await shot("book_" + lang);
  await mouse(300, 600); await sleep(500); check("it closes when the pointer leaves", !(await ev(open)));
  await ev("DISK.list.find((v) => v.here).free_gb = 6.4; showDisk()"); check("little space: yellow", await ev(`${chip}.className === 'chip warn'`)); await point(); await shot("low");
  await ev("DISK.list.find((v) => v.here).free_gb = 3.1; showDisk()"); check("very little: red", await ev(`${chip}.className === 'chip rec'`)); await mouse(300, 600);
  await ev("THEME.set('dark'); DISK.at = 0; go('export')"); await sleep(900); await point(); await shot("dark");
  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 800, deviceScaleFactor: 2, mobile: true }); await sleep(400);
  await ev(`${chip}.dispatchEvent(new PointerEvent('pointerdown', { pointerType: 'touch', bubbles: true })); ${chip}.click()`); await sleep(400);
  check("a tap opens the list, inside the screen", await ev(`${open} && (() => { const r = document.querySelector('#diskPop').getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; })()`)); await shot("phone");
  await ev("window.askQuiet = async () => null; DISK.at = 0; paintDisk()"); await sleep(300);
  check("a server without the list: the space of the Scans folder", await ev(`/\\d/.test(${chip}.textContent)`), await ev(`${chip}.textContent`));
  check("no script error", !errors.length, errors.join(" | "));
}
main().catch((e) => { console.log("FAIL", e.message); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log("Result:", failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 400); });
