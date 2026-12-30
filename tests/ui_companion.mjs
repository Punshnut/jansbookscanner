// The remote of the Companion on many screens (nothing scrolls, nothing is cut off, the picture has room), the last capture held with a finger, bookmarks and marked words.
// Usage (the server must already run, the sample book is exported): node tests/ui_companion.mjs <port> <project> [picture folder] [language]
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `comp_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const touch = (type, ...pts) => send("Input.dispatchTouchEvent", { type, touchPoints: pts.map(([x, y], i) => ({ x, y, id: i })) });
  const swipe = async (x0, y0, x1, y1, steps = 6, wait = 16) => { await touch("touchStart", [x0, y0]); for (let i = 1; i <= steps; i++) { await touch("touchMove", [x0 + ((x1 - x0) * i) / steps, y0 + ((y1 - y0) * i) / steps]); await sleep(wait); } await touch("touchEnd"); await sleep(380); };
  const tap = async (x, y, wait = 380) => { await touch("touchStart", [x, y]); await touch("touchEnd"); await sleep(wait); };
  const size = (width, height) => send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 2, mobile: true });
  const dark = (on) => send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: on ? "dark" : "light" }] });
  await send("Runtime.enable"); await send("Page.enable"); await send("Log.enable"); await size(390, 844); await send("Emulation.setTouchEmulationEnabled", { enabled: true }); await dark(true);
  await send("Page.navigate", { url: `http://127.0.0.1:${r.port}/` });
  await until("document.body && document.body.classList.contains('locked')"); await shot("login");
  await ev(`$('pin').value = '${r.pin}'; $('go').click()`); await until("!$('main').classList.contains('hide')");
  let keys; for (let i = 0; i < 20 && !keys; i++) keys = await ev(`ask('book?b=${project}').then((d) => d.pages.map((p) => p.key)).catch(() => null)`) || await sleep(300);
  // the states of the scan are painted by hand: there is no camera here
  await ev(`poll = async () => {}; const FAKE = (o) => paint({ layout: 'scan', running: true, computer: true, lang: '${lang}', project: '${project}', pages: 94, captures: 47, mode: 'auto', status: 'Turn the page', hints: [], level: 'green', calm: { m: 1, on: 6, off: 1.8 }, last: 2, shot: { id: 2, pages: [{ key: '${keys[1]}', label: '12', made: 1 }, { key: '${keys[2]}', label: '13', made: 1 }] }, ...o }); 1`);
  const STATES = { scan: "FAKE({})", turn: "FAKE({ shift: true, paused: true, hints: ['Move the book slightly to the left / top'], status: 'Hold still, the picture is still settling', level: 'warn' })", idle: "FAKE({ running: false, layout: 'scan_idle', last: null, shot: null })", other: "FAKE({ running: false, layout: 'other', view: 'export', last: null, shot: null, calm: null, job: { pct: 40 } })", read: "FAKE({ running: false, layout: 'read', view: 'read', last: null, calm: null, reader: { at: 65, total: 302, label: '66' } })", pages: "FAKE({ running: false, layout: 'pages', view: 'pages', last: null, calm: null })" };
  const SIZES = [[320, 508], [360, 640], [375, 553], [390, 664], [393, 760], [430, 800], [412, 915], [844, 340], [667, 331], [932, 390], [768, 954], [820, 1106], [1180, 750], [1024, 698]];
  const WRONG = `(() => { const bad = [], vis = (b) => b.offsetParent && getComputedStyle(b).visibility !== 'hidden', bs = [...document.querySelectorAll('body > header button, #main button, #nav button')].filter(vis), R = bs.map((b) => b.getBoundingClientRect());
    if (document.documentElement.scrollHeight > innerHeight + 1 || document.documentElement.scrollWidth > innerWidth + 1) bad.push('page scrolls');
    for (const q of ['#main', '#ctl', '#info']) { const e = document.querySelector(q); if (vis(e) && e.scrollHeight > e.clientHeight + 1) bad.push(q + ' too full ' + e.scrollHeight + '/' + e.clientHeight); }
    bs.forEach((b, i) => { const r = R[i], n = b.id || b.textContent; if (r.left < -1 || r.top < -1 || r.right > innerWidth + 1 || r.bottom > innerHeight + 1) bad.push(n + ' outside'); if (b.scrollWidth > b.clientWidth + 1 || b.scrollHeight > b.clientHeight + 1) bad.push(n + ' cut ' + b.textContent); if (r.height < 28 || r.width < 40) bad.push(n + ' small');
      for (let k = 0; k < i; k++) { const o = R[k]; if (Math.min(r.right, o.right) - Math.max(r.left, o.left) > 1 && Math.min(r.bottom, o.bottom) - Math.max(r.top, o.top) > 1) bad.push(n + ' over ' + (bs[k].id || bs[k].textContent)); } });
    return bad.join('; '); })()`;
  const LANGS = lang === "en" ? ["en", "de", "el", "fi", "ga"] : [lang], rooms = [];
  for (const big of [false, true]) {
    await ev(`RD.look.big_s = RD.look.big_l = ${big}; looks()`); const wrong = [];
    for (const [w, h] of SIZES) {
      await size(w, h);
      for (const code of LANGS) for (const [k, how] of Object.entries(STATES)) {
        await ev(how.replace("FAKE({", `FAKE({ lang: '${code}',`)); for (const flip of big && k === "scan" ? [false, true] : [false]) { await ev(`$('lay-scan').classList.toggle('flip', ${flip})`); const bad = await ev(WRONG); if (bad) wrong.push(`${w}x${h} ${code} ${k}: ${bad}`); }
        await ev("$('lay-scan').classList.remove('flip')"); if (k === "scan" && code === LANGS[0]) rooms.push([big ? "large" : "normal", w, h, await ev("Math.round($('shot').getBoundingClientRect().height)")]);
      }
    }
    check(`${big ? "large buttons" : "the normal look"}: nothing scrolls, is cut off or covered (${SIZES.length} screens, ${LANGS.length} languages)`, !wrong.length, wrong.length + " | " + wrong.slice(0, 40).join("\n"));
    for (const [w, h, n] of [[390, 664, "phone"], [844, 340, "sideways"], [820, 1106, "tablet"], [1180, 750, "tablet_wide"], [375, 553, "small"]]) { await size(w, h); for (const k of n === "phone" ? Object.keys(STATES) : ["scan", "read"]) { await ev(STATES[k]); await sleep(k === "scan" ? 350 : 150); await shot(`${big ? "large" : "normal"}_${n}_${k}`); } }
  }
  check("the last capture has room on every phone in the normal look", rooms.every(([b, w, h, r]) => b === "large" || r >= (h > w ? 100 : 150)), JSON.stringify(rooms)); if (out) console.log("     picture heights:", rooms.map((r) => r.join(" ")).join(", "));
  await size(390, 664); await ev("RD.look.big_s = RD.look.big_l = false; looks(); FAKE({})"); await until("[...document.querySelectorAll('#flats img')].length === 2 && [...document.querySelectorAll('#flats img')].every((i) => i.naturalWidth > 100)");
  const mid = await ev("(() => { const r = $('shot').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()");
  check("the photo is shown by itself", await ev("$('shot').dataset.v === 'photo'")); await touch("touchStart", mid); await sleep(330);
  check("held: the straightened pages, both sides", await ev("$('shot').dataset.v === 'flat'")); await shot("held"); await touch("touchMove", [mid[0] + 30, mid[1] + 10]); check("a finger that trembles does not matter", await ev("$('shot').dataset.v === 'flat'")); await touch("touchEnd"); await sleep(60);
  check("let go: the photo again", await ev("$('shot').dataset.v === 'photo'")); await ev("$('kind').children[1].click()"); check("or the pages by themselves", await ev("$('shot').dataset.v === 'flat'"));
  await ev("FAKE({ last: 3, shot: { id: 3, pages: [{ key: 'x', label: '', made: 0 }] } })"); check("not straightened yet: the photo meanwhile", await ev("$('shot').dataset.v === 'photo'")); await sleep(300);
  await send("Page.reload"); await until("typeof RD !== 'undefined' && RD.look.flat === true"); check("the choice is kept by the computer", await ev("RD.look.flat === true && !RD.look.big_s")); await ev("poll = async () => {}; $('kind').children[0].click()");

  // the reader
  const inked = "RD.slides.get(RD.at).querySelectorAll('.mk[data-id]').length", ready = "RD.slides.get(RD.at) && RD.slides.get(RD.at).querySelector('img') && RD.slides.get(RD.at).querySelector('img').naturalWidth > 200";
  await ev(`tab('lib'); openBook('${project}', 1)`); await until(ready); await sleep(300); await ev("$('rMark').click()"); check("the ribbon marks the page", await until("$('rMark').classList.contains('on') && !!RD.slides.get(1).querySelector('.rib')")); await shot("ribbon");
  const spot = (i, f = 0.5) => ev(`(async () => { const w = (await wordsOf(RD.pages[RD.at]))[${i}], g = RD.pages[RD.at].geo || [1, 1, 0, 0], r = RD.slides.get(RD.at).querySelector('.pg').getBoundingClientRect(); return [r.left + r.width * (g[2] + g[0] * (w[1] + (w[3] - w[1]) * ${f})), r.top + r.height * (g[3] + g[1] * (w[2] + w[4]) / 2)]; })()`);
  const a = await spot(30), b = await spot(44); await touch("touchStart", a); await sleep(620); for (let i = 1; i <= 6; i++) { await touch("touchMove", [a[0] + ((b[0] - a[0]) * i) / 6, a[1] + ((b[1] - a[1]) * i) / 6]); await sleep(20); } await shot("marking"); await touch("touchEnd");
  check("a finger that rests and moves on marks the words between", await until(inked + " > 0 && !$('mkb').classList.contains('hide')") && await ev("(async () => { const w = await wordsOf(RD.pages[1]), m = RD.marks.find((x) => x.kind === 'text'); return RD.at === 1 && m.from === 30 && m.to === 44 && m.text.startsWith(w[30][0]); })()"), await ev("JSON.stringify(RD.marks)"));
  await ev("$('mkC').querySelector('.blue').click()"); await until("RD.marks.some((m) => m.color === 'blue')"); await sleep(150); await shot("marked"); await ev("$('mkN').value = 'look this up'; $('mkN').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))");
  check("with a colour and a note", await until("RD.marks.some((m) => m.color === 'blue' && m.note === 'look this up') && $('mkb').classList.contains('hide')"), await ev("JSON.stringify(RD.marks)"));
  await tap(...(await spot(33))); check("a tap on it opens it again", await ev("!$('mkb').classList.contains('hide') && $('mkN').value === 'look this up' && RD.at === 1")); await tap(195, 520); check("a tap beside it closes it", await ev("$('mkb').classList.contains('hide')"));
  await ev("$('rText').click()"); check("the same words are marked in the text", await until("document.querySelectorAll('.slide article span.blue').length >= 13"), await ev("document.querySelectorAll('.slide article span.blue').length")); await sleep(300); await shot("marked_text");
  const t0 = await ev("(() => { const s = [...RD.slides.get(1).querySelectorAll('article span')], i = s.findIndex((x) => x.classList.contains('blue')) - 9, c = (x) => { const r = x.getBoundingClientRect(); return [r.left + 8, r.top + r.height / 2]; }; return [c(s[i]), c(s[i + 3])]; })()");
  await touch("touchStart", t0[0]); await sleep(620); await touch("touchMove", t0[1]); await sleep(40); await touch("touchEnd"); check("and words can be marked there too", await until("RD.marks.filter((m) => m.kind === 'text').length === 2"), JSON.stringify(t0)); await ev("markBar(); $('rText').click()"); await until(ready); check("they are in the picture as well", await until(inked + " >= 2"));
  await ev("turnTo(4, false); $('rList').click()"); await until("!!$('lsT')"); await ev("$('lsT').children[1].click()"); check("the list has them all in the order of the book", await until("document.querySelectorAll('.mrow').length === 3")); await sleep(250); await shot("list");
  await ev("document.querySelectorAll('.mrow [data-x]')[2].click()"); check("one is taken away", await until("RD.marks.length === 2 && !!document.querySelector('.mrow.gone')")); await ev("document.querySelectorAll('.mrow [data-x]')[2].click()"); check("and brought back", await until("RD.marks.length === 3 && !document.querySelector('.mrow.gone')"));
  await ev("document.querySelectorAll('.mrow [data-i]')[1].click()"); check("a row leads to its page", await until("RD.at === 1 && $('sheet').classList.contains('hide')")); check("the slider shows where they are", await ev("$('ticks').children.length === 1"));
  await ev("$('where').click()"); const last = await ev("RD.pages.length - 1"), label = await ev(`RD.pages[${last}].label || String(${last} + 1)`); await ev(`$('gq').value = '${label}'; $('gq').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))`); check("a page number leads to the page", await until(`RD.at === ${last}`), `${label} -> ${await ev("RD.at")}`);
  await ev("$('rAa').click()"); await sleep(200); await shot("aa"); const list = await (await fetch(`http://127.0.0.1:${port}/api/projects/${project}/reading`)).json(); check("the computer has the same list", list.marks.length === 3 && list.marks.some((m) => m.note === "look this up"));
  check("no script errors", !errors.length, errors.join(" | ")); ws.close();
}
main().catch((e) => { console.error(e); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log(failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 300); });
