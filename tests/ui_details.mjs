// The details card (persons, suggestions, further fields, documents) and the folder of a new project (Chrome DevTools protocol, node >= 22).
// Usage (the server must already run, with a test home): node tests/ui_details.mjs <port> <project> <folder for pictures> <language> <path of a second folder>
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `details_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const q = JSON.stringify(project);
  await send("Runtime.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/` }); await sleep(1000);
  await ev(`localStorage.setItem('lang','${lang}'); localStorage.setItem('guided','1')`);
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=export` }); await send("Page.reload"); await sleep(1200); await ev("go('export')");
  const until = async (expr) => { for (let i = 0; i < 50; i++) { if ((await ev(expr)) === true) return true; await sleep(150); } return false; };
  const meta = () => ev(`fetch('/api/projects/' + ${q}).then((r) => r.json()).then((r) => r.metadata)`);
  check("the card offers what the book says", await until("document.querySelectorAll('#mdBox .use').length > 3"));
  await ev("document.querySelector('#mdBox').scrollIntoView()"); await shot("found");
  check("no word that is not in its place: no title from the map", await ev("![...document.querySelectorAll('#mdBox .use')].some((b) => /Merseburg/.test(b.textContent))"));
  await ev("document.querySelector('#mdFill').click()"); await sleep(900);
  let m = await meta();
  check("one click fills the empty fields", m.author === "Eva Adam; Karl Berg; Ute von Cramm; Max Dorn; Ada Ernst" && m.lector === "Paul Fink" && m.year === "2026", JSON.stringify(m));
  check("one row per person", await ev("document.querySelectorAll('#mdBox .dtp').length === 7"), await ev("document.querySelectorAll('#mdBox .dtp').length"));
  check("nothing more to take over", await ev("document.querySelectorAll('#mdBox .use').length === 0"), await ev("document.querySelector('#mdBox').textContent"));
  await shot("filled");
  await ev("document.querySelectorAll('#mdBox [data-rmp]')[1].click(); document.querySelector('#mdPerson').click()");
  await ev("(() => { const r = [...document.querySelectorAll('#mdBox .dtp')].pop(); r.querySelector('input').value = 'Johnson & Johnson'; r.querySelector('select').value = 'editor'; const s = document.querySelector('#mdMore'); s.value = 'note'; s.dispatchEvent(new Event('change', { bubbles: true })); document.querySelector('[data-md=note]').value = 'mine'; document.querySelector('#mdSave').click(); })()"); await sleep(900);
  m = await meta();
  check("persons and further fields are saved", m.author === "Eva Adam; Ute von Cramm; Max Dorn; Ada Ernst" && m.editor === "Johnson & Johnson;" && m.note === "mine", JSON.stringify(m));
  await ev("document.querySelector('#mdBox [data-set=document]').click()"); await sleep(1200);
  check("a document has its own fields", await ev("!!document.querySelector('[data-md=sender]') && !document.querySelector('#bibAsk')")); await shot("document");
  await ev("document.querySelector('#mdBox [data-set=book]').click()"); await sleep(600);
  await ev("go('projects'); document.querySelector('#npToggle') && 1"); await sleep(1200); await ev("document.querySelector('#npToggle').click()"); await sleep(400);
  check("a new project shows where it goes", await until("!!document.querySelector('#npPlace .plbtn')")); await shot("new");
  await ev("document.querySelector('#npPlace .plbtn').click()"); await until("!!document.querySelector('#plPick li[data-i]')");
  await ev(`(() => { const i = document.querySelector('#plPick input'); i.value = ${JSON.stringify(drive)}; i.dispatchEvent(new Event('input', { bubbles: true })); })()`); await sleep(700);
  await ev(`[...document.querySelectorAll('#plPick li[data-i]')].find((l) => l.textContent.includes(${JSON.stringify(drive)})).click()`); await sleep(900); await shot("place");
  const made = await ev(`(async () => { const go0 = go; go = () => {}; document.querySelector('#npName').value = 'Elsewhere'; document.querySelector('#npGo').click(); await new Promise((r) => setTimeout(r, 1200)); go = go0; return (await (await fetch('/api/projects/Elsewhere')).json()).folder; })()`);
  check("the project is made in the chosen folder", made === drive, made);
  check("no errors in the page", errors.length === 0, errors.join(" | "));
}
main().catch((e) => { console.log("FAIL", e.message); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log("Result:", failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 400); });
