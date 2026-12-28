"use strict";
// Every message in one place, and none of them moves anything.
//  - a word about what was just done floats at the bottom right and goes; what happened by itself also ends in the list behind the bell (news.js)
//  - warnings and errors are pinned: on the scan view at the top of the notice column, elsewhere they keep the bell red
//  - banner() (errors that need a decision) floats too and stays until it is answered

const NOTES = [];                       // newest first: {id, msg, kind, at, n, action, seen, pinned}
let noteId = 0;
const FLOAT_MS = { "": 3500, ok: 3500, warn: 6000, bad: 8000 }, KEEP = 60, FLOATING = 3;

/** A short word about what was just done or asked: it floats and goes. The list behind the bell takes only what is worth coming back to: an offer to
 * undo, something to look at (`ref`), a condition (liveNote), an error of the server (`keep`: "read" = without ringing). What happened by itself
 * (a finished export, a full disk) comes from the server, see news.js. */
function toast(msg, kind = "", action = null, ref = null, keep = "") {
  const same = NOTES.find((x) => !x.srv && x.msg === msg && x.kind === kind && Date.now() - x.at < 60000);
  const note = same || { id: ++noteId, msg, kind, n: 0, seen: false, book: S.project };
  const ring = keep === "new" || (kind === "bad" && !!ref);
  Object.assign(note, { at: Date.now(), n: note.n + 1, action, ref, seen: !ring, pinned: ring && (kind === "warn" || kind === "bad") });
  if (same) NOTES.splice(NOTES.indexOf(same), 1);
  if (action || ref || keep) { NOTES.unshift(note); while (NOTES.length > KEEP) NOTES.pop(); }
  if (action) { note.entry = { msg, fn: action.fn }; (S.undo = S.undo || []).push(note.entry); if (S.undo.length > 20) S.undo.shift(); }
  float(note); paintNotes();
  return note;
}
/** A message that belongs to a condition ("pages are still to be scanned"): one note per key, it floats once when it first appears, follows the
 * condition by itself (new text in place, gone when the condition is gone, also while scanning) and never pops up again and again; a
 * condition that comes back within five minutes returns quietly into the column and the bell. `msg` empty: the condition is over. */
const LIVE_GONE = new Map(), DISMISSED = new Set();        // DISMISSED: a note the user took away by hand does not come back while its condition lasts
function liveNote(key, msg, kind = "warn", action = null) {
  const note = NOTES.find((x) => x.key === key);
  if (!msg) {
    DISMISSED.delete(key);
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
  if (DISMISSED.has(key)) return;
  let told = {}; try { told = JSON.parse(localStorage.getItem("liveTold") || "{}"); } catch { /* no storage: told once per page */ }
  const quiet = told[key] === msg || Date.now() - (LIVE_GONE.get(key) || 0) < 5 * 60 * 1000;          // this browser has said exactly this before (another page, a reload)
  delete told[key]; told[key] = msg;
  try { localStorage.setItem("liveTold", JSON.stringify(Object.fromEntries(Object.entries(told).slice(-50)))); } catch { /* no storage */ }
  const made = toast(msg, kind, action, null, "new"); made.key = key;
  if (quiet) { document.querySelectorAll(`[data-note="${made.id}"]`).forEach((x) => x.remove()); made.seen = true; paintNotes(); }
}
function noteBody(note) {
  const d = el(`<span class="nmsg">${note.head ? `<b class="nhead">${esc(note.head)}</b>` : ""}${esc(note.msg)}${note.n > 1 ? ` <small>×${note.n}</small>` : ""}</span>`);
  if (note.ref && typeof peekHtml === "function") d.insertAdjacentHTML("beforeend", " " + peekHtml(note.ref));
  return d;
}
function actionButton(note, done) {
  const b = el(`<button class="tact">${esc(note.action.label)}</button>`);
  b.onclick = async () => { const a = note.action; if (note.srv) { toggleDrawer(false); if (!note.seen) { note.seen = true; readNews(); } } else note.action = null; S.undo = (S.undo || []).filter((x) => x !== note.entry); done(); await a.fn(); paintNotes(); };
  return b;
}
function float(note) {
  const stack = $("#toast");
  const band = document.body.classList.contains("v-scan") && document.querySelector("#v-scan .herobar, #v-scan .hero");       // on the scan view the messages float under the status band
  if (band) stack.style.setProperty("--hero-b", Math.max(0, Math.round(band.getBoundingClientRect().bottom - (parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--hdr")) || 0))) + "px");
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
    NOTES.forEach((x) => { if (!x.srv && x.book && x.book !== S.project && x.action) x.action = null; });      // its button would act on the wrong book
    const list = NOTES.filter((x) => x.pinned && (!x.book || x.book === S.project)).slice(0, 5);
    setHtml(pin, list.map((x) => `<div class="adv ${x.kind === "bad" ? "heavy" : ""}" data-pin="${x.id}"><div class="sp">${esc(x.msg)}${x.n > 1 ? ` <small class="hint">×${x.n}</small>` : ""}</div><button class="x" aria-label="${esc(t("Close"))}">×</button></div>`).join(""));
    pin.onclick = (e) => { const c = e.target.closest("[data-pin]"); if (!c || !e.target.closest(".x")) return; const n = NOTES.find((x) => x.id === Number(c.dataset.pin)); if (n) { n.pinned = false; n.seen = true; } paintNotes(); };
  }
  if (!$("#drawer").classList.contains("hidden")) paintDrawer();
}
const TRASH = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12h10l1-12M9 7V4h6v3"/></svg>';
/** Takes one message away for good. The row shrinks and fades first, so it is clear where it went. */
function dropNote(note, row) {
  const gone = () => {
    const i = NOTES.indexOf(note); if (i >= 0) NOTES.splice(i, 1);
    if (note.srv) dropNews([note]); else if (note.key) DISMISSED.add(note.key);
    if (note.entry) S.undo = (S.undo || []).filter((x) => x !== note.entry);
    document.querySelectorAll(`#toast [data-note="${note.id}"]`).forEach((x) => x.remove());
    paintNotes();
  };
  if (row && row.isConnected && !matchMedia("(prefers-reduced-motion: reduce)").matches) { row.style.maxHeight = row.offsetHeight + "px"; void row.offsetHeight; row.classList.add("gone"); setTimeout(gone, 240); } else gone();
}
/** Today the time, before that the day as well. */
function noteTime(at) {
  const d = new Date(at), time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === new Date().toDateString() ? time : `${d.toLocaleDateString([], { day: "numeric", month: "numeric" })}<br>${time}`;
}
function paintDrawer() {
  const list = $("#drawerList");
  list.replaceChildren(...NOTES.map((note) => {
    const row = el(`<li class="${note.kind}${note.seen ? "" : " fresh"}"><i class="nicon" aria-hidden="true"></i><time>${noteTime(note.at)}</time></li>`);
    row.append(noteBody(note));
    if (note.action) row.append(actionButton(note, () => row.remove()));
    const del = el(`<button class="x del" aria-label="${esc(t("Remove this message"))}" title="${esc(t("Remove this message"))}">${TRASH}</button>`);
    del.onclick = () => dropNote(note, row);
    row.append(del);
    return row;
  }));
  if (!NOTES.length) list.innerHTML = `<li class="hint">${esc(t("No messages yet"))}</li>`;
}
function toggleDrawer(open) {
  const d = $("#drawer"), show = open ?? d.classList.contains("hidden");
  d.classList.toggle("hidden", !show); $("#bellBtn").setAttribute("aria-expanded", show);
  if (show) { paintDrawer(); NOTES.forEach((x) => (x.seen = true)); readNews(); }
  paintNotes();
}
$("#bellBtn").onclick = () => toggleDrawer();
document.addEventListener("pointerdown", (e) => { if (!$("#drawer").classList.contains("hidden") && !e.target.closest("#drawer, #bellBtn, #termNotes")) toggleDrawer(false); });
$("#drawerClose").onclick = () => toggleDrawer(false);
$("#drawerClear").onclick = () => {          // everything goes in one wave, top to bottom, then the list says it is empty
  const rows = [...document.querySelectorAll("#drawerList li:not(.hint)")], all = NOTES.slice();
  const done = () => { dropNews(all.filter((n) => n.srv)); all.forEach((n) => { if (n.key && !n.srv) DISMISSED.add(n.key); if (n.entry) S.undo = (S.undo || []).filter((x) => x !== n.entry); }); NOTES.length = 0; document.querySelectorAll("#toast .tcard").forEach((x) => x.remove()); paintNotes(); };
  if (!rows.length || matchMedia("(prefers-reduced-motion: reduce)").matches) return done();
  rows.forEach((r, i) => { r.style.maxHeight = r.offsetHeight + "px"; setTimeout(() => r.classList.add("gone"), Math.min(i, 8) * 40); });
  setTimeout(done, 300 + Math.min(rows.length, 8) * 40);
};
document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleDrawer(false); });
