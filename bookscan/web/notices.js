"use strict";
// Every message in one place, and none of them moves anything.
//  - new messages float at the bottom right and go by themselves; they end in the history behind the bell
//  - warnings and errors are pinned: on the scan view at the top of the notice column, elsewhere they keep the bell red
//  - banner() (errors that need a decision) floats too and stays until it is answered

const NOTES = [];                       // newest first: {id, msg, kind, at, n, action, seen, pinned}
let noteId = 0;
const FLOAT_MS = { "": 3500, ok: 3500, warn: 6000, bad: 8000 }, KEEP = 60, FLOATING = 3;

function toast(msg, kind = "", action = null, ref = null) {
  const same = NOTES.find((x) => x.msg === msg && x.kind === kind && Date.now() - x.at < 60000);
  const note = same || { id: ++noteId, msg, kind, n: 0, seen: false, book: S.project };
  Object.assign(note, { at: Date.now(), n: note.n + 1, action, ref, seen: false, pinned: kind === "warn" || kind === "bad" });
  if (same) NOTES.splice(NOTES.indexOf(same), 1);
  NOTES.unshift(note); NOTES.length = Math.min(NOTES.length, KEEP);
  if (action) { note.entry = { msg, fn: action.fn }; (S.undo = S.undo || []).push(note.entry); if (S.undo.length > 20) S.undo.shift(); }
  float(note); paintNotes();
}
/** A message that belongs to a condition ("pages are still to be scanned"): one note per key, it floats once when it first appears, follows the
 * condition by itself (new text in place, gone when the condition is gone, also while scanning) and never pops up again and again; a
 * condition that comes back within five minutes returns quietly into the column and the bell. `msg` empty: the condition is over. */
const LIVE_GONE = new Map();
function liveNote(key, msg, kind = "warn", action = null) {
  const note = NOTES.find((x) => x.key === key);
  if (!msg) {
    if (!note) return;
    NOTES.splice(NOTES.indexOf(note), 1); LIVE_GONE.set(key, Date.now());
    document.querySelectorAll(`[data-note="${note.id}"]`).forEach((x) => x.remove());
    if (note.entry) S.undo = (S.undo || []).filter((x) => x !== note.entry);
    paintNotes(); return;
  }
  if (note) {
    const changed = note.msg !== msg;
    note.msg = msg; note.kind = kind;
    if (action && !note.action) note.action = action;
    if (changed) { document.querySelectorAll(`[data-note="${note.id}"] .nmsg`).forEach((x) => (x.textContent = msg)); paintNotes(); }
    return;
  }
  const quiet = Date.now() - (LIVE_GONE.get(key) || 0) < 5 * 60 * 1000;
  toast(msg, kind, action);
  const made = NOTES[0]; made.key = key;
  if (quiet) { document.querySelectorAll(`[data-note="${made.id}"]`).forEach((x) => x.remove()); made.seen = true; paintNotes(); }
}
function noteBody(note) {
  const d = el(`<span class="nmsg">${esc(note.msg)}${note.n > 1 ? ` <small>×${note.n}</small>` : ""}</span>`);
  if (note.ref && typeof peekHtml === "function") d.insertAdjacentHTML("beforeend", " " + peekHtml(note.ref));
  return d;
}
function actionButton(note, done) {
  const b = el(`<button class="tact">${esc(note.action.label)}</button>`);
  b.onclick = async () => { const a = note.action; note.action = null; S.undo = (S.undo || []).filter((x) => x !== note.entry); done(); await a.fn(); paintNotes(); };
  return b;
}
function float(note) {
  const stack = $("#toast");
  stack.querySelectorAll(`[data-note="${note.id}"]`).forEach((x) => x.remove());
  const card = el(`<div class="tcard ${note.kind}" data-note="${note.id}" role="${note.kind === "bad" ? "alert" : "status"}"><i class="nicon" aria-hidden="true"></i></div>`);
  card.append(noteBody(note));
  if (note.action) card.append(actionButton(note, () => card.remove()));
  const leave = () => { if (!card.isConnected) return; card.classList.add("leaving"); setTimeout(() => card.remove(), 450); paintNotes(); };
  let timer = setTimeout(leave, note.action ? 9000 : FLOAT_MS[note.kind] || 3500);
  card.onmouseenter = () => clearTimeout(timer);
  card.onmouseleave = () => (timer = setTimeout(leave, 2500));
  stack.append(card);
  while (stack.children.length > FLOATING) stack.firstElementChild.remove();
}
/** The bell counts what nobody has looked at; pinned warnings stay in the scan column until they are put away. */
function paintNotes() {
  const unread = NOTES.filter((x) => !x.seen), bell = $("#bellBtn");
  if (!bell) return;
  const worst = unread.some((x) => x.kind === "bad") ? "bad" : unread.some((x) => x.kind === "warn") ? "warn" : "";
  bell.querySelector("b").textContent = unread.length || "";
  if (bell.dataset.n !== String(unread.length)) { bell.dataset.n = unread.length; bell.classList.remove("ring"); if (unread.length) { void bell.offsetWidth; bell.classList.add("ring"); } }
  bell.classList.toggle("bad", worst === "bad"); bell.classList.toggle("warn", worst === "warn");
  const pin = $("#pinned");
  if (pin) {
    NOTES.forEach((x) => { if (x.book && x.book !== S.project && x.action) x.action = null; });      // its button would act on the wrong book
    const list = NOTES.filter((x) => x.pinned && (!x.book || x.book === S.project)).slice(0, 5);
    setHtml(pin, list.map((x) => `<div class="adv ${x.kind === "bad" ? "heavy" : ""}" data-pin="${x.id}"><div class="sp">${esc(x.msg)}${x.n > 1 ? ` <small class="hint">×${x.n}</small>` : ""}</div><button class="x" aria-label="${esc(t("Close"))}">×</button></div>`).join(""));
    pin.onclick = (e) => { const c = e.target.closest("[data-pin]"); if (!c || !e.target.closest(".x")) return; const n = NOTES.find((x) => x.id === Number(c.dataset.pin)); if (n) { n.pinned = false; n.seen = true; } paintNotes(); };
  }
  if (!$("#drawer").classList.contains("hidden")) paintDrawer();
}
function paintDrawer() {
  const list = $("#drawerList");
  list.replaceChildren(...NOTES.map((note) => {
    const row = el(`<li class="${note.kind}"><i class="nicon" aria-hidden="true"></i><time>${new Date(note.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time></li>`);
    row.append(noteBody(note));
    if (note.action) row.append(actionButton(note, () => row.remove()));
    return row;
  }));
  if (!NOTES.length) list.innerHTML = `<li class="hint">${esc(t("No messages yet"))}</li>`;
}
function toggleDrawer(open) {
  const d = $("#drawer"), show = open ?? d.classList.contains("hidden");
  d.classList.toggle("hidden", !show); $("#bellBtn").setAttribute("aria-expanded", show);
  if (show) { paintDrawer(); NOTES.forEach((x) => (x.seen = true)); }
  paintNotes();
}
$("#bellBtn").onclick = () => toggleDrawer();
document.addEventListener("pointerdown", (e) => { if (!$("#drawer").classList.contains("hidden") && !e.target.closest("#drawer, #bellBtn, #termNotes")) toggleDrawer(false); });
$("#drawerClose").onclick = () => toggleDrawer(false);
$("#drawerClear").onclick = () => { NOTES.length = 0; toggleDrawer(false); };
document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleDrawer(false); });
