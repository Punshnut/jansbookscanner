// From an edit to finished files: the bar appears after an edit, names it, renews the files with one button, and says when all is up to date;
// blacking out says that the files went and what the look into the new ones found (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, the project is a small exported TEST book: it gets edited): node tests/ui_renew.mjs <port> <project> [folder for pictures] [language]
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [port, project, out, lang = "en"] = process.argv.slice(2);
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const dbg = 9300 + Math.floor(Math.random() * 500);
const profile = mkdtempSync(join(tmpdir(), "jbs-ui-"));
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `renew_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const until = async (expr, ms = 90000) => { for (const end = Date.now() + ms; Date.now() < end; await sleep(300)) if (await ev(expr)) return true; return false; };
  const bar = "document.querySelector('#renew')", up = `!${bar}.classList.contains('hidden')`;
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=pages` }); await sleep(1500);
  await ev(`localStorage.setItem('lang','${lang}')`); await send("Page.reload"); await sleep(2500);
  if (await ev("RN.data && RN.data.stale.length > 0")) { await ev("api(P('jobs'), 'POST', { kind: 'export' })"); await sleep(1000); await until("!renewing() && !RN.data.stale.length"); await sleep(500); await send("Page.reload"); await sleep(2500); }      // left over from another run
  const was = await ev("api(P('pages')).then((l) => l[1].overrides.bright || 0)"), other = was === 1 ? 2 : 1;
  check("nothing to renew: no bar", !(await ev(up)));

  await ev(`api(P('pages/2/bright'), 'POST', { value: ${other} })`);
  check("after an edit the bar comes by itself", await until(up, 6000));
  check("it names the change and its page", (await ev(`${bar}.textContent.includes(t('brightness and contrast')) && ${bar}.textContent.includes('2')`)), await ev(`${bar}.textContent`));
  await shot("1_edit");
  await ev("go('export')"); await sleep(400); check("the export view has its own card: no bar", !(await ev(up)));
  await ev("go('edit')"); await sleep(2500); check("the bar is in the editor too", await ev(up)); await shot("2_editor");
  await ev("go('pages')"); await sleep(600);
  await ev(`${bar}.querySelector('[data-renew]').click()`); await sleep(1200);
  check("while the files are made the running work takes its place", await ev("document.querySelector('#renew').classList.contains('hidden')"));
  await shot("3_running");
  check("then: all up to date", await until(`${up} && ${bar}.className === 'ok'`), await ev(`${bar}.className + ${bar}.textContent`));
  await shot("4_done");

  await ev("api(P('pages/1/redact'), 'POST', { rect: [0.1, 0.40, 0.9, 0.47] })");
  check("blacking out: the bar says that the files went", await until(`${up} && ${bar}.className === 'bad'`, 6000), await ev(`${bar}.className`));
  await shot("5_redact");
  await ev(`${bar}.querySelector('[data-renew]').click()`);
  check("made again and looked at", await until(`${up} && ${bar}.className === 'ok' && ${bar}.textContent.includes(redactSay(RN.data.redact_check))`), await ev(`${bar}.textContent`));
  await shot("6_proof");
  await send("Emulation.setDeviceMetricsOverride", { width: 400, height: 800, deviceScaleFactor: 1, mobile: true });
  await ev("api(P('pages/2/bright'), 'POST', { value: 0 })"); await until(`${up} && ${bar}.className === 'warn'`, 6000); await sleep(300);
  check("fits a narrow window", await ev("document.querySelector('#renew').scrollWidth <= document.querySelector('#renew').clientWidth + 1")); await shot("7_narrow");
  await ev(`${bar}.querySelector('[data-rn=shut]').click()`); await sleep(200);
  check("put away it stays away until something else changes", !(await ev(up)));
  await ev(`api(P('pages/2/bright'), 'POST', { value: ${other} })`); await sleep(300);      // as exported: the next run finds nothing to renew
  check("no JS errors", !errors.length, errors.join(" | "));
}
main().catch((e) => { console.log("FAIL", e); failures++; }).finally(async () => { chrome.kill(); await sleep(400); rmSync(profile, { recursive: true, force: true }); console.log("Result:", failures ? `${failures} FAILED` : "all ok"); process.exit(failures ? 1 : 0); });
