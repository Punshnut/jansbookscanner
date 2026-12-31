// The sound of a capture: one output for the whole page, woken by a click, still there after hundreds of captures and after a break (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home): node tests/ui_sound.mjs <port> <project> [folder for pictures] [language]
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `sound_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.addScriptToEvaluateOnNewDocument", { source: "window.MADE = 0; const A = AudioContext; window.AudioContext = class extends A { constructor() { super(); window.MADE++; } };" });
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=home` }); await sleep(1500);
  await ev(`localStorage.setItem('lang','${lang}')`); await send("Page.reload"); await sleep(2500);
  await ev("feedback()"); await sleep(2800);
  check("silent browser: said once on the page", await ev("SOUND.told && document.body.textContent.includes(t('The browser keeps the sound silent. Click once anywhere on this page.'))"));
  check("and it stays written while it is silent", await ev("!!document.querySelector('#sndGone')"));
  for (const type of ["mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, x: 640, y: 600, button: "left", clickCount: 1 });
  await sleep(500); check("a click wakes it", await ev("SOUND.ctx.state === 'running'"), await ev("SOUND.ctx.state"));
  check("with the sound back the note goes", await ev("!document.querySelector('#sndGone')"));
  const made = await ev("MADE");
  await ev("(async () => { for (let i = 0; i < 400; i++) await tones([[0, 0.01]], 880, 0.001); })()");
  check("400 captures use the same output", (await ev("MADE")) === made && (await ev("SOUND.ctx.state === 'running'")), `${made} -> ${await ev("MADE")}`);
  await ev("SOUND.ctx.suspend()"); await ev("tones([[0, 0.01]], 880, 0.001)"); await sleep(500);
  check("after a break it wakes by itself", await ev("SOUND.ctx.state === 'running'"));
  await ev("SOUND.ctx.close()"); await ev("tones([[0, 0.01]], 880, 0.001)"); await sleep(500);
  check("an output that was taken away is made again", await ev("SOUND.ctx.state === 'running'"));
  await ev("(async () => { const real = window.api; window.api = async () => { throw new Error('slow'); }; await refreshInfo(); window.api = real; })()");
  check("a lost answer keeps the settings (and with them the sound)", await ev("!!(S.info && S.info.settings.sound)"));
  check("no script error", !errors.length, errors.join(" | "));
}
main().catch((e) => { console.log("FAIL", e.message); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log("Result:", failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 400); });
