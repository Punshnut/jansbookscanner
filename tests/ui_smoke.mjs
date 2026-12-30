// UI smoke test through the Chrome DevTools protocol (node >= 22 has a global WebSocket).
// Usage (the server must already run, and the project must be processed: its straightened pages are looked at): node tests/ui_smoke.mjs <port> <project>
// Loads the UI, walks through all views, switches the language live and fails on JS errors or untranslated texts.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

// Drives a headless Chrome directly over its debugging port, so no npm packages are needed.
const [port, project] = process.argv.slice(2);
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const dbg = 9300 + Math.floor(Math.random() * 500);
const profile = mkdtempSync(join(tmpdir(), "jbs-ui-"));
const chrome = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${dbg}`, `--user-data-dir=${profile}`, "--no-first-run", "--window-size=1400,1000", "about:blank"], { stdio: "ignore" });
for (const s of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(s, () => { chrome.kill(); process.exit(1); });      // stopped from outside: the browser must not stay behind
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const check = (name, ok, detail = "") => { console.log(ok ? "OK  " : "FAIL", name, ok ? "" : `-> ${detail}`.slice(0, 300)); if (!ok) failures++; };

async function main() {
  let targets;
  for (let i = 0; i < 50; i++) { try { targets = await (await fetch(`http://127.0.0.1:${dbg}/json`)).json(); if (targets.length) break; } catch {} await sleep(200); }
  const page = targets.find((t) => t.type === "page");
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0; const pending = new Map(); const errors = [];
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); }
    if (d.method === "Runtime.exceptionThrown") errors.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text);
    if (d.method === "Runtime.consoleAPICalled" && d.params.type === "error") errors.push(d.params.args.map((a) => a.value || a.description).join(" "));
  };
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true }); return r.result?.result?.value; };
  await send("Runtime.enable"); await send("Page.enable");
  await send("Emulation.setLocaleOverride", { locale: "en-US" }).catch(() => {});

  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${encodeURIComponent(project)}&view=scan` });
  // the label of the "Pages" tab; the second navigation row only shows the views of the active group, so go there if needed
  const pagesLabel = "(() => { const b = document.querySelector('#subnav button[data-v=pages]'); return b ? b.textContent : t('Pages'); })()";
  await sleep(2500);
  // start from English whatever the language of this machine is
  await ev("localStorage.setItem('lang','en')"); await send("Page.reload"); await sleep(2500);
  check("page loads, nav translated (EN)", (await ev(pagesLabel)) === "Pages");
  check("only the language in use is fetched, not all of them", (await ev("Object.keys(TABLES).length")) === 0, String(await ev("Object.keys(TABLES)")));

  const views = ["projects", "scan", "pages", "read", "issues", "export", "library", "settings"];
  for (const v of views) {
    await ev(`go('${v}')`); await sleep(900);
    const html = await ev(`document.querySelector('#v-${v}').innerHTML.length`);
    check(`view ${v} renders (EN)`, html > 100, html);
  }
  // the tests switch through the picker itself, like a user
  await ev("window.pickLanguage=(c)=>{if(document.querySelector('#langPop').classList.contains('hidden'))document.querySelector('#langBtn').click();document.querySelector(`#langPop li[data-code=${c}]`).click()}");
  await ev("document.querySelector('#langBtn').click()");
  const names = await ev("document.querySelector('#langPop ul').innerText");
  check("picker lists all languages by their own names", ["Deutsch", "English", "Español", "Irish", "Français", "Italiano", "Nederlands", "Português (Portugal)", "Português (Brasil)", "Español (México)", "Polski", "Čeština", "Svenska", "Dansk", "Suomi", "Magyar", "Română", "Türkçe"].every((n) => names.includes(n)), names);
  await ev("const q=document.querySelector('#langPop input');q.value='espanol';q.dispatchEvent(new Event('input'))");
  check("picker search ignores accents", (await ev("[...document.querySelectorAll('#langPop li')].filter((l) => l.dataset.code.startsWith('es')).length")) === (await ev("document.querySelectorAll('#langPop li').length")) && (await ev("document.querySelectorAll('#langPop li').length")) >= 1);
  await ev("document.querySelector('#langBtn').click()");
  for (const [c, word] of [["es", "Páginas"], ["ga", "Leathanaigh"], ["en", "Pages"]]) {
    await ev(`window.pickLanguage('${c}')`); await sleep(500);
    check(`switches to ${c}`, (await ev(pagesLabel)) === word);
  }
  for (const [c, word] of [["fr", "Réglages"], ["it", "Impostazioni"], ["nl", "Instellingen"], ["pt-PT", "Definições"], ["pt-BR", "Configurações"], ["es-MX", "Ajustes"], ["pl", "Ustawienia"], ["cs", "Nastavení"], ["sv", "Inställningar"], ["da", "Indstillinger"], ["fi", "Asetukset"], ["hu", "Beállítások"], ["ro", "Setări"], ["tr", "Ayarlar"], ["ru", "Настройки"], ["uk", "Налаштування"], ["el", "Ρυθμίσεις"], ["bg", "Настройки"]]) {
    await ev(`window.pickLanguage('${c}')`); await sleep(600);
    check(`switches to ${c} (fetched when chosen)`, (await ev("t('Settings')")) === word && (await ev("document.documentElement.lang")) === c, await ev("t('Settings')"));
  }
  await ev("window.pickLanguage('en')"); await sleep(400);
  // live language switch: re-render without reload
  for (const v of views) {
    await ev(`go('${v}')`); await sleep(500);
    await ev("window.pickLanguage('de')"); await sleep(1200);
    const nav = await ev(pagesLabel);
    const body = await ev(`document.querySelector('#v-${v}').innerText`);
    check(`${v}: switched to German live`, nav === "Seiten" && !/\b(Continue scanning|Create and start|Start scan|Select|Raw image|Save|Search the full text)\b/.test(body), body.slice(0, 120));
    await ev("window.pickLanguage('en')"); await sleep(600);
    check(`${v}: back to English`, (await ev(pagesLabel)) === "Pages");
  }
  // page detail modal + compare + language inside the modal
  await ev("go('pages')"); await sleep(1200);
  const n = await ev("document.querySelectorAll('#pgrid .pg').length");
  if (n > 0) {
    await ev("document.querySelector('#pgrid .pg').click()"); await sleep(800);
    check("page detail opens", !(await ev("document.querySelector('#modal').classList.contains('hidden')")));
    await ev("document.querySelector('#dSeg button[data-k=compare]').click()"); await sleep(500);
    check("compare: camera picture beside the finished page", (await ev("!!document.querySelector('#cmpRaw')")) === true);
    // mark an area: drag over the output picture, the marking is stored and drawn
    await ev("document.querySelector('#dEdit').click()"); await sleep(1500);
    await ev("(()=>{const l=document.querySelector('#edPaper'),r=document.querySelector('#edImg').getBoundingClientRect();l.setPointerCapture=()=>{};const f=(n,x,y)=>l['on'+n]({preventDefault(){},pointerId:1,clientX:r.left+r.width*x,clientY:r.top+r.height*y});f('pointerdown',0.2,0.2);f('pointermove',0.5,0.3);f('pointerup',0.5,0.3)})()"); await sleep(1000);
    check("a marked area is stored and drawn", (await ev("document.querySelectorAll('#edLayer i.mark').length")) === 1);
    await ev("document.querySelector('#edInfo').click()"); await sleep(600);
    await ev("window.pickLanguage('de')"); await sleep(800);
    const mtxt = await ev("document.querySelector('#modalBody').innerText");
    check("modal re-rendered in German", mtxt.toLowerCase().includes("aktionen"), `${mtxt.slice(0, 100)} hidden=${await ev("document.querySelector('#modal').classList.contains('hidden')")}`);
    await ev("closeModal()");
  } else console.log("SKIP page detail (no pages)");
  // layout stability: the preview must not grow while thumbnails pile up in the strip (regression: the grid column stretched)
  await ev("go('scan')"); await sleep(700);
  // a book with pages opened for scanning shows the screen to continue, and the earlier captures stand in the strip
  const hasPages = await ev("!!(S.info && S.info.pages)");
  if (hasPages) {
    const card = await ev("(()=>{const c=document.querySelector('#resumeCard');return c&&!c.classList.contains('hidden')&&c.textContent.length>20})()");
    check("the screen to continue scanning opens for a book with pages", card === true, String(card));
    const old_ = await ev("document.querySelectorAll('#strip .cap.old').length");
    check("the strip shows the last captures of earlier sessions", old_ > 0, String(old_));
    await ev("document.querySelector('#rClose').click()"); await sleep(200);
    check("the screen can be closed and called again by the button", await ev("document.querySelector('#resumeCard').classList.contains('hidden')") && (await ev("document.querySelector('#bResume').click(); !document.querySelector('#resumeCard').classList.contains('hidden')")), "");
    await ev("document.querySelector('#rClose').click()");
  }
  const w0 = await ev("Math.round(document.querySelector('.preview').getBoundingClientRect().width)");
  await ev("S.shots=Array.from({length:40},(_, i)=>1);renderStrip()"); await sleep(900);
  const w1 = await ev("Math.round(document.querySelector('.preview').getBoundingClientRect().width)");
  const pageW = await ev("document.documentElement.scrollWidth <= window.innerWidth + 1");
  check("preview keeps its size when many captures were taken", w0 === w1 && pageW, `${w0} -> ${w1}, no horizontal overflow: ${pageW}`);
  await ev("S.shots=[];renderStrip()");
  // second-capture request for maps/posters (state injected like an SSE update), in both languages
  await ev("window.pickLanguage('en')"); await sleep(500);
  await ev("go('scan')"); await sleep(700);
  await ev("S.scan={running:true,pages:3,mode:'auto',state:'wait_turn',status:'x',shift_pending:{scan:1,part:'L'},light:null,motion:0,layout:'double'};paintScan()");
  let hero = await ev("document.querySelector('#hero').innerText");
  check("shift request shown (EN) with skip button", hero.includes("Map / poster detected") && hero.includes("Skip"), hero);
  // the SSE stream keeps overwriting S.scan with the real (idle) state, so inject again right after the switch
  await ev("window.pickLanguage('de')"); await sleep(900);
  await ev("S.scan={running:true,pages:3,mode:'auto',state:'wait_turn',status:'x',shift_pending:{scan:1,part:'L'},light:null,motion:0,layout:'double'};paintScan()");
  hero = await ev("document.querySelector('#hero').innerText");
  check("shift request shown (DE) with skip button", hero.includes("Karte / Poster erkannt") && hero.includes("Überspringen"), hero);
  await ev("S.scan={running:false}"); await ev("window.pickLanguage('en')"); await sleep(400);
  // status ring while settling, "once more" after a capture, straightened pages of that capture
  await ev("go('scan')"); await sleep(600);
  await ev("S.scan={running:true,state:'settling',status:'Hold still …',pages:2,settle_s:1,last_keys:[],motion:0,mode:'auto'};paintScan()");
  check("a ring fills while the picture settles", !!(await ev("document.querySelector('#hero .ring')")));
  check("the ring stands beside the text, not on it", await ev("(()=>{const r=document.querySelector('#hero .ring'),t=document.querySelector('#hero .txt');return !r||r.getBoundingClientRect().right<=t.getBoundingClientRect().left})()"));
  // the event stream overwrites S.scan with the real state twice a second, so the state is set again before each look
  const saved = "S.scan={running:true,project:S.project,state:'wait_turn',status:'Saved page 1',pages:2,last_keys:['s000001_L','s000001_R'],motion:0,mode:'auto'};paintScan();";
  check("'once more' is offered after a capture", await ev(`(()=>{${saved}return !!document.querySelector('#hero [data-do=retake]')})()`));
  const flats = await ev(`(()=>{${saved}return [...document.querySelectorAll('#flat img[src]')].map((i)=>i.getAttribute('src'))})()`);
  const codes = [];
  for (const src of flats) codes.push(await ev(`(()=>{const x=new XMLHttpRequest();x.open('GET',${JSON.stringify(src)},false);x.send();return x.status})()`));
  check("the straightened pages of the capture are shown", codes.length >= 2 && codes.every((c) => c === 200), codes.join());
  await ev("S.scan={running:false};paintScan()");
  // new project: the plain choice between book and document drives the profile
  await ev("go('projects')"); await sleep(900);
  await ev("document.querySelector('#npTiles [data-k=document]').click()");
  check("choosing Document selects the document profile", (await ev("document.querySelector('#npProf').value")) === "document");
  await ev("document.querySelector('#npTiles [data-k=book]').click()");
  check("choosing Book selects the book profile", (await ev("document.querySelector('#npProf').value")) === "book");
  // page window: strip of neighbours; test picture of the set-up
  await ev("go('pages')"); await sleep(1200);
  await ev("document.querySelector('#pgrid .pg').click()"); await sleep(900);
  check("the page window shows its neighbours", (await ev("document.querySelectorAll('#dStrip button').length")) > 1);
  await ev("closeModal()");
  await ev("go('scan')"); await sleep(700);
  await ev("document.querySelector('#bTest').click()"); await sleep(6000);
  check("the set-up test opens with a detail picture", !!(await ev("document.querySelector('#modalBody img.big')")));
  await ev("closeModal()");
  // monitor
  await ev("S.monitor=true;paintMonitor()"); await sleep(300);
  check("monitor opens", !!(await ev("document.querySelector('#monitor')")));
  await ev("S.monitor=false;paintMonitor()");
  check("no JavaScript errors", errors.length === 0, errors.join(" | "));
  ws.close();
}
try { await main(); } catch (e) { console.log("FAIL exception", e); failures++; } finally { chrome.kill(); await sleep(300); try { rmSync(profile, { recursive: true, force: true }); } catch {} }
console.log("Result:", failures ? `${failures} failures` : "all ok");
process.exit(failures ? 1 : 0);
