// The list of everything done to a page in the editor (layers.js): selecting on both sides, several at once, menu, duplicate, order, edit, delete, undo.
// Usage (the server must already run, the sample book is exported): node tests/ui_layers.mjs <port> <project> [picture folder] [language]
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
  const shot = async (n) => { if (out) writeFileSync(join(out, `layers_${n}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64")); };
  const mouse = (type, x, y, buttons = 1) => send("Input.dispatchMouseEvent", { type, x, y, button: "left", buttons, clickCount: 1 });
  const drag = async (a, b) => { await mouse("mouseMoved", ...a, 0); await mouse("mousePressed", ...a); for (let i = 1; i <= 5; i++) await mouse("mouseMoved", a[0] + ((b[0] - a[0]) * i) / 5, a[1] + ((b[1] - a[1]) * i) / 5); await mouse("mouseReleased", ...b, 0); await sleep(200); };
  await send("Runtime.enable"); await send("Page.enable");
  const key = async (k, mod = 0) => { for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: k, code: k.length === 1 ? "Key" + k.toUpperCase() : k, windowsVirtualKeyCode: { Delete: 46, Enter: 13, ArrowDown: 40, ArrowUp: 38, Escape: 27 }[k] || k.toUpperCase().charCodeAt(0), modifiers: mod, ...(type === "keyDown" && k.length === 1 && !mod ? { text: k } : k === "Enter" && type === "keyDown" ? { text: "\r" } : {}) }); };
  const row = (n) => ev(`(() => { const r = document.querySelectorAll('#edList .ed-item')[${n}]; if (!r) return null; r.scrollIntoView({ block: 'nearest' }); const b = r.querySelector('.nm').getBoundingClientRect(); return [b.left + 20, b.top + b.height / 2]; })()`);
  const click = async (n, mod = 0, button = "left") => { const [x, y] = await row(n); for (const type of ["mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, x, y, button, buttons: button === "left" ? 1 : 2, clickCount: 1, modifiers: mod }); await sleep(120); };
  const kinds = () => ev("lyRows().map(lyKey).join(' ')"), on = () => ev("[...document.querySelectorAll('#edList .ed-item.on')].map((r) => r.dataset.k).join(' ')");
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/#project=${project}&view=edit&page=3` }); await until("typeof S !== 'undefined' && S.project && document.readyState === 'complete'"); await sleep(500);
  await ev(`useLang('${lang}').then(applyLanguage)`); await ev(`S.project = '${project}'; S.editPage = { key: '' }; go('edit')`);
  check("the editor opens with an empty list", await until("ED && ED.words && ED.words.list.length && document.querySelector('#edList .hint')"));
  await sleep(400); await until("ED && ED.words && ED.words.list.length");                      // (the page opens twice here, by its address and by go(): the second one asks for its words again)
  check("a word is corrected", await ev(`(async () => { const w = ED.words.list.find((x) => /^[a-z]{5,}$/i.test(x[1])); window.W = w[0]; await api(P('text/' + ED.p.pos + '/word'), 'POST', { index: w[0], original: w[8], text: 'Corrected' }); edWordsAgain(); edPaint(); return true; })().catch((e) => String(e))`));
  await until("lyRows().length === 1"); await ev("lySelect([lyKey(lyRows()[0])], lyKey(lyRows()[0]))"); check("a corrected word shows on the page", await until("document.querySelector('#edLayer .w.sel')")); await shot("word");
  await ev(`(async () => { await edZone('erase', { rect: [.1, .1, .3, .2] }); await edZone('erase', { rect: [.5, .1, .7, .2] }); await edZone('erase', { rect: [.1, .8, .3, .9] }); await edZone('redact', { rect: [.2, .4, .6, .44] });
    await edZone('recolor', { rect: [.1, .5, .8, .6], mode: 'ink', color: '#c0392b' }); await edZone('bright', { value: 1 }); await edNote([.2, .25, .7, .28], ''); await edNote([.2, .3, .7, .33], 'look here');
    edWordsAgain(); ED.undo = []; edTool('mark'); })()`);
  check("everything is in the list, the topmost first", await until("document.querySelectorAll('#edList .ed-item').length === 9") && /^(note|mark):\S+ (note|mark):\S+ redact:0 recolor:0 erase:2 erase:1 erase:0 word:\d+ set:bright$/.test(await kinds()), await kinds()); await sleep(400); await shot("list");
  await click(5); check("a click selects it on the page too", (await on()) === "erase:1" && await ev("ED.tool === 'erase' && document.querySelectorAll('#edLayer .z.sel').length === 1 && ED.shown[ED.sel].i === 1"), await on());
  await click(4, 8); check("Shift takes the rows between", (await on()) === "erase:2 erase:1", await on());
  await click(2, 4); check("Cmd adds one more, also of another kind", (await on()) === "redact:0 erase:2 erase:1", await on()); await shot("several");
  await click(6); await key("d"); check("D duplicates and selects the copy", await until("(ED.p.overrides.erase || []).length === 4 && !LY.busy") && await until("[...LY.pick].join() === 'erase:3'"), await ev("JSON.stringify([S.view, ED && ED.p.pos, document.activeElement.id, LY.pick.size, LY.busy, ED && ED.p.overrides.erase, document.querySelectorAll('#edList .ed-item').length])") + errors.join());
  await click(3 + 1, 0, "right"); check("the right button opens the menu", await until("document.querySelector('#ctx')")); await shot("menu");
  await ev("[...document.querySelectorAll('#ctx [data-i]')].find((b) => b.textContent.includes(t('Send to back'))).click()"); check("to the back: the order changes", await until("LY.pick.has('erase:0') && Math.abs(ED.p.overrides.erase[0][0] - .12) < 1e-6"), await ev("JSON.stringify(ED.p.overrides.erase)"));
  await ev("edUndo()"); check("and undo brings it back", await until("Math.abs(ED.p.overrides.erase[3][0] - .12) < 1e-6"));
  await ev("document.querySelector('#edList [data-k=\"erase:3\"]').click(); lyTo(lyPicked()[0], 1)"); await until("LY.pick.has('erase:1')"); await ev("edPlace(lyPicked()[0], [.4, .4, .5, .5])"); check("moving on the page keeps the place in the order", await until("ED.p.overrides.erase.length === 4 && ED.p.overrides.erase[1][0] === .4 && ED.undo.length"), await ev("JSON.stringify(ED.p.overrides.erase)"));
  await click(0); await key("Enter"); check("Enter edits the note in the row", await until("document.querySelector('.ly-in')")); await send("Input.insertText", { text: "new words" }); await key("Enter"); check("the new text is kept", await until("ED.notes.some((n) => n.text === 'new words') && ED.notes.length === 2"), await ev("JSON.stringify(ED.notes)"));
  await ev("lyEdit(lyRows().find((a) => a.kind === 'word'))"); await until("document.querySelector('.ly-in')"); await send("Input.insertText", { text: "Again" }); await key("Enter"); check("and can be corrected again", await until("ED.words && lyRows().some((a) => a.kind === 'word' && a.i === W && a.name.endsWith('Again'))"));
  const before = await kinds(); await ev("document.querySelector('#edList').focus()"); await key("a", 2); const all = await on(); await key("Delete");
  check("Ctrl+A and Delete clear the page", all.split(" ").length === 10 && await until("!LY.busy && ED.words && !lyRows().length"), all + " | " + await kinds()); await shot("empty");
  await ev("edUndo()"); check("one undo brings everything back in the same order", await until("ED.words && lyRows().length === 10") && (await kinds()).replace(/(note|mark):\S+/g, "$1") === before.replace(/(note|mark):\S+/g, "$1"), before + " | " + await kinds());
  await ev("document.querySelector('#edList [data-k=\"redact:0\"] [data-eye]').click()"); check("the eye hides one", await ev("ED.hid.has('redact:0') && document.querySelector('#edList [data-k=\"redact:0\"]').classList.contains('off')"));
  check("nothing sticks out of the list", await ev("(() => { const l = document.querySelector('.ed-ly'); return l.scrollWidth <= l.clientWidth + 1 && document.querySelector('#edList').scrollWidth <= document.querySelector('#edList').clientWidth + 1; })()"));
  await ev("ED.redacted = false; openEditor(S.pages[1])"); await until("ED && ED.p.pos === 2 && ED.words && ED.words.list.length"); await ev("edTool('text')"); await until("document.querySelectorAll('#edLayer .w').length > 50");
  await ev("window.N = ED.words.list.find((w) => /^[a-z]{6,}$/i.test(w[1]))[0]; edWordEdit(document.querySelector('#edLayer .w[data-i=\"' + N + '\"]'))"); await send("Input.insertText", { text: "Typed" }); await key("Enter");
  check("a word corrected on the page itself with Enter is kept", await until("ED.words && (ED.words.list.find((w) => w[0] === N) || [])[1] === 'Typed'"));
  check("no script errors", !errors.length, errors.join(" | ")); ws.close();
}
main().catch((e) => { console.error(e); failures++; }).finally(() => { chrome.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch {} console.log(failures ? `${failures} failures` : "all ok"); process.exit(failures ? 1 : 0); }, 300); });
