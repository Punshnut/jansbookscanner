// UI check of the enlarged pictures in the reader (real Chrome over the debugging port, no packages).
// Setup: JBS_HOME=$(mktemp -d) python tests/ui_figures_setup.py; JBS_HOME=... jbs start --port 8790 --no-browser; node tests/ui_figures.mjs 8790 Fig
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const [port, project] = process.argv.slice(2);
const dbg = 9700 + Math.floor(Math.random() * 200);
const chrome = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", `--remote-debugging-port=${dbg}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), "jbs-f-"))}`, "--no-first-run", "--window-size=1400,1000", "about:blank"], { stdio: "ignore" });
for (const s of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(s, () => { chrome.kill(); process.exit(1); });      // stopped from outside: the browser must not stay behind
process.on("exit", () => chrome.kill());                        // also when the test itself breaks off
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let fails = 0; const check = (n, ok, d = "") => { console.log(ok ? "OK  " : "FAIL", n, ok ? "" : "-> " + d); if (!ok) fails++; };
let targets; for (let i = 0; i < 50; i++) { try { targets = await (await fetch(`http://127.0.0.1:${dbg}/json`)).json(); if (targets.length) break; } catch {} await sleep(200); }
const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl); await new Promise((r) => (ws.onopen = r));
let id = 0; const pend = new Map(); const errors = [];
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && pend.has(d.id)) { pend.get(d.id)(d); pend.delete(d.id); } if (d.method === "Runtime.exceptionThrown") errors.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text); };
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (e) => (await send("Runtime.evaluate", { expression: e, awaitPromise: true, returnByValue: true })).result?.result?.value;
await send("Runtime.enable"); await send("Page.enable");
await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${project}&view=read` }); await sleep(3000);
await ev("go('read')"); await sleep(2500);
// the figure is on the second page of the book; turn to the page that has it
const has = await ev("document.querySelectorAll('.figspot').length");
if (!has) { await ev("READ.at=READ.pages.findIndex(p=>p.key===READ.figList[0].page);paintRead();"); await sleep(1200); }
check("a hotspot over the picture", (await ev("document.querySelectorAll('.figspot').length")) >= 1);
await ev("document.querySelector('.figspot').click()"); await sleep(900);
check("the picture opens enlarged", (await ev("!document.querySelector('#figBox').classList.contains('hidden')")) === true);
check("title and caption", (await ev("document.querySelector('#figTitle').textContent")).includes("Abb. 1") && (await ev("document.querySelector('#figCap').textContent")).includes("A diagram"));
const k0 = await ev("FIG.k"); check("fitted to the stage", k0 > 0.2, k0);
await ev("document.querySelector('#figIn').click()"); const k1 = await ev("FIG.k"); check("zoom in", k1 > k0 * 1.3, `${k0} ${k1}`);
await ev("document.querySelector('#fig1').click()"); check("1:1", Math.abs((await ev("FIG.k")) - 1) < 0.01);
await ev("document.querySelector('#figFit').click()"); check("fit again", Math.abs((await ev("FIG.k")) - k0) < 0.01);
await ev("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))"); await sleep(200);
check("Escape closes", (await ev("document.querySelector('#figBox').classList.contains('hidden')")) === true);
await ev("document.querySelector('#rGallery').click()"); await sleep(600);
check("the gallery lists the picture", (await ev("document.querySelectorAll('#galGrid .galitem').length")) === 2);
await ev("document.querySelector('#galGrid .galitem').click()"); await sleep(500);
check("a click in the gallery enlarges it", (await ev("!document.querySelector('#figBox').classList.contains('hidden')")) === true);
await ev("document.querySelector('#galBox').classList.add('hidden');closeFigure()");
await ev("document.querySelector('#rLoupe').click()"); await sleep(200);
const box = JSON.parse(await ev("JSON.stringify((()=>{const r=document.querySelector('.sheet:not(.off) img').getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})())"));
await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: box.x, y: box.y }); await sleep(900);
check("the magnifier shows over the page", (await ev("!!document.querySelector('.loupe-glass') && !document.querySelector('.loupe-glass').classList.contains('hidden')")) === true);
check("with the page in a larger size", (await ev("document.querySelector('.loupe-glass').style.backgroundSize")).length > 4);
await ev("document.querySelector('#rLoupe').click()"); await sleep(200);
check("off again", (await ev("document.querySelector('.loupe-glass').classList.contains('hidden')")) === true);
await ev("openFigure(READ.figList.findIndex(f=>f.kind==='table'))"); await sleep(700);
check("a table offers CSV and correcting", (await ev("!document.querySelector('#figCsv').classList.contains('hidden') && !document.querySelector('#figEdit').classList.contains('hidden')")) === true);
await ev("document.querySelector('#figEdit').click()"); await sleep(300);
check("the grid of cells", (await ev("document.querySelectorAll('#figEditor input').length")) === 4);
await ev("const i=document.querySelector('#figEditor input[data-r=\"1\"][data-c=\"1\"]');i.value='22';i.dispatchEvent(new Event('input'))");
await ev("document.querySelector('#teSave').click()"); await sleep(800);
check("saved: the editor closes and the table holds the change", (await ev("!document.querySelector('#figEditor') && READ.figList.find(f=>f.kind==='table').rows[1][1]")) === "22");
check("no script errors", errors.length === 0, errors.join(" | "));
chrome.kill(); process.exit(fails ? 1 : 0);
