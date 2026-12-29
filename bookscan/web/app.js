"use strict";
// jansbookscanner web UI - plain JS, no dependencies, classic scripts that share one global scope (order: index.html). Everything goes through the JSON API under /api.
// All visible texts go through t() (see i18n.js): English keys, one JSON file per language, live language switch.
const $ = (s, r = document) => r.querySelector(s);
const el = (h) => { const t = document.createElement("template"); t.innerHTML = h.trim(); return t.content.firstChild; };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
/** Small line icons for square buttons (drawn in the text colour); the button itself keeps an aria-label and a title. */
const ICONS = { lock: '<path d="M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3"/>', tag: '<path d="M3 12V4h8l10 10-8 8zM7.5 8.5h.01"/>', trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/>', folder: '<path d="M3 7a1 1 0 0 1 1-1h5l2 2h8a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z"/>',
  undo: '<path d="M9 8L4 13l5 5M4 13h10a6 6 0 0 0 0-12h-2" transform="translate(0 2)"/>', close: '<path d="M6 6l12 12M18 6L6 18"/>', check: '<path d="M5 13l4 4L19 7"/>', pause: '<path d="M8 5v14M16 5v14"/>', play: '<path d="M8 5l11 7-11 7z"/>', link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>', out: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>' };
/** A time of day for a sentence. German says "16:20 Uhr", which needs the 24 hours whatever the browser is set to; every other language follows the browser. */
const clockAt = (ms) => new Date(ms).toLocaleTimeString(document.documentElement.lang === "de" ? "de" : [], { hour: "2-digit", minute: "2-digit" });
const ico = (n) => `<svg class="ico" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[n]}</svg>`;
const S = { project: localStorage.getItem("project") || null, view: "home", scan: { running: false }, jobs: [], pages: [], issues: [],
  info: null, shots: [], place: "append", sel: new Set(), selecting: false, monitor: false, advice: [], spoken: new Set(), bg: null };

// ---------------------------------------------------------------- core helpers
/** Asks again every `ms`, but never before the last answer has come: questions to a server that hangs or is busy must not pile up and then arrive all at once. */
function poll(fn, ms) { let asking = false; return setInterval(async () => { if (asking) return; asking = true; try { await fn(); } finally { asking = false; } }, ms); }
let askedAt = 0;                                         // the last click or key: a question the page asks by itself fails quietly, an answer somebody waits for does not
for (const what of ["click", "keydown"]) document.addEventListener(what, () => (askedAt = Date.now()), true);
let pressed = null;                                      // the button whose click is being handled right now
document.addEventListener("click", (e) => { pressed = e.target.closest ? e.target.closest("button") : null; setTimeout(() => (pressed = null), 0); }, true);
/** The same question asked again while its answer is still on the way is asked only once (at the start several parts of the page want the list of books);
 * after a change nothing that was on the way counts any more. Everybody gets a copy of their own. */
const ASKING = new Map();
function api(path, method = "GET", body) {
  if (method !== "GET") { ASKING.clear(); return apiAsk(path, method, body).finally(() => ASKING.clear()); }
  let a = ASKING.get(path);
  if (!a) { a = { n: 0, answer: apiAsk(path, method) }; ASKING.set(path, a); const gone = () => { if (ASKING.get(path) === a) ASKING.delete(path); }; a.answer.then(gone, gone); }
  return a.n++ ? a.answer.then((j) => structuredClone(j)) : a.answer;
}
async function apiAsk(path, method, body) {
  const button = method === "GET" ? null : pressed;
  if (button) button.classList.add("loading");
  let r;
  try {
    r = await fetch("/api/" + path, { method, headers: { "X-JBS": "1", ...(body ? { "Content-Type": "application/json" } : {}) }, body: body ? JSON.stringify(body) : undefined });
  } catch (e) {
    if (method !== "GET") toast(t("Connection lost …"), "bad");
    throw e;
  } finally { if (button) button.classList.remove("loading"); }
  const j = await r.json().catch(() => ({}));
  if (r.ok && method !== "GET" && typeof renewSoon === "function" && /^projects\/[^/]+\/(pages|text|notes|headings|tables|formulas|toc|restore|repair|bin)\b/.test(path)) renewSoon();      // an edit: what the files lack is asked again
  if (!r.ok) { if (method !== "GET" || Date.now() - askedAt < 3000) toast(plainError(j.error || r.statusText), "bad", null, null, "read"); throw new Error(j.error || r.statusText); }
  return j;
}
/** A question the page asks by itself every few seconds: no answer (the book was moved, the server is busy) is no news for the person in front of it. */
async function askQuiet(path) { try { const r = await fetch("/api/" + path); return r.ok ? await r.json() : null; } catch { return null; } }
/** Writes markup only when it differs: repainting the same thing must not reload pictures, lose the focus or scroll. */
function setHtml(box, html) {
  if (!box || box.dataset.html === html) return false;
  const old = [...box.querySelectorAll(".bar>i, .wmini>i")].map((i) => { const w = i.parentElement.getBoundingClientRect().width; return w ? (100 * i.getBoundingClientRect().width / w).toFixed(2) + "%" : i.style.width; });        // the bars are drawn again with every repaint: they start where they were drawn just now, also in the middle of a fill
  box.innerHTML = html; box.dataset.html = html;
  if (old.length) [...box.querySelectorAll(".bar>i, .wmini>i")].forEach((i, k) => {
    const to = i.style.width, from = old[k];
    if (from && to && parseFloat(to) > parseFloat(from) && parseFloat(to) - parseFloat(from) < 30) {   // going back (emptied, restarted) is not animated: the bar jumps at once
      if (i.closest(".qbars") && i.animate) i.animate([{ width: from, "--w": Math.max(1, parseFloat(from)) }, { width: to, "--w": Math.max(1, parseFloat(to)) }], { duration: 1800, easing: "steps(10)" });      // the queue bars: an animation of their own, no CSS transition to be lost with a repaint; in steps, a smooth one would keep the graphics chip busy
      else { const w1 = i.style.getPropertyValue("--w"); i.style.width = from; if (w1) i.style.setProperty("--w", Math.max(1, parseFloat(from))); i.getBoundingClientRect(); i.style.width = to; if (w1) i.style.setProperty("--w", w1); } }
  });
  const now = (performance.now() / 1000).toFixed(2);
  box.querySelectorAll(".qbars .bar>i, .wrow .bar>i, .job .bar>i, #work .wmini>i, .progress>i, #work .wring-svg").forEach((i) => i.style.setProperty("--now", now));      // the markup is made anew with every repaint: the animations take up where the clock is (each one by its own period, see style.css), so nothing jumps
  return true;
}
const mins = (s) => (s < 90 ? t("less than a minute") : s >= 3600 ? `${Math.floor(Math.round(s / 60) / 60)} h ${Math.round(s / 60) % 60} min` : `${Math.round(s / 60)} min`);        // (also used by the work bar: it must not depend on the queue script)
function banner(html) { const b = $("#banner"); if (!html) { b.classList.add("hidden"); return; } b.innerHTML = html; b.classList.remove("hidden"); }
const P = (p = "") => `projects/${encodeURIComponent(S.project)}${p ? "/" + p : ""}`;
const need = () => { if (!S.project) { toast(t("Choose a project first"), "bad"); go("projects"); return false; } return true; };
const scanId = (n) => "s" + String(n).padStart(6, "0");
/** The cover as a picture tag: the straightened page, never the raw capture; without one (not processed yet) the tag removes itself. */
const coverImg = (p, w = 360) => (p.front_key ? `<img loading="lazy" alt="" src="/api/projects/${encodeURIComponent(p.name)}/images/page/${encodeURIComponent(p.front_key)}?w=${w}" onerror="this.remove()">` : "");
/** The title of a book as people know it (not the folder name with its underscores); until the list is there, the folder name with spaces. */
const niceName = (n) => String(n || "").replace(/_/g, " ");
const bookTitle = (name) => ((S.titles && S.titles[name]) || niceName(name)) + (S.scanTag && S.scanTag[name] ? " · " + S.scanTag[name] : "");
/** The label of a scan as people read it: "Scan 2" the program made up is translated, a name somebody gave stays. */
const scanLabel = (label, n) => { const m = /^Scan (\d+)$/.exec(label || ""); return m ? t("Scan {n}", { n: m[1] }) : label || t("Scan {n}", { n }); };
/** The projects of a list as books: the scans that belong together (same group) in one entry, oldest first. */
function groupBooks(list) {
  const g = new Map();
  for (const p of list) { const k = p.group || p.name; if (!g.has(k)) g.set(k, []); g.get(k).push(p); }
  return [...g.values()].map((items) => { items.sort((a, b) => (a.created || "").localeCompare(b.created || "") || a.name.localeCompare(b.name)); items.forEach((p, i) => { p._label = scanLabel(p.scan_label, i + 1); }); return items; });
}
async function fillProjSel() {
  const list = await api("projects");
  S.titles = Object.fromEntries(list.map((p) => [p.name, p.title || niceName(p.name)]));
  S.scanTag = {};
  for (const items of groupBooks(list)) if (items.length > 1) items.forEach((p) => (S.scanTag[p.name] = p._label));
  if (typeof tabPaint === "function") tabPaint();                      // the tabs show the titles
  if (typeof retellNews === "function") retellNews();                 // so do the messages
}
/** Another book: everything on screen that belongs to the one before goes, so that no message, gap or undo reaches across. */
let shownProject = null;
function forgetProject() {
  Object.assign(S, { info: null, issues: [], pages: [], shown: null, cur: null, advice: [], shots: [], doneSummary: null, place: "append", nextKind: "page", shownPages: undefined, undo: [], sel: new Set() });
  clearTimeout(GAP.timer); GAP.data = { gaps: [], captures: [] };
  for (const id of ["#gapCard", "#refCard", "#retakeCard", "#doneCard", "#advice", "#pfCard", "#coach"]) { const box = $(id); if (box) { box.innerHTML = ""; delete box.dataset.html; delete box.dataset.list; } }
  banner(""); renderStrip(); paintNotes();
}
function setProject(name) { if (name !== shownProject) { shownProject = name; forgetProject(); } S.project = name; localStorage.setItem("project", name || ""); fillProjSel().catch(() => {}); setHash({ page: null }); if (typeof paintDisk === "function") paintDisk(); }
async function refreshInfo() {
  const book = S.project; if (!book) return;
  const info = await api(P()).catch(() => null);
  if (book !== S.project) return;                        // the answer for a book that is not shown any more
  if (!info && S.info) return;                            // a slow or lost answer must not take the settings away (without them a capture made no sound)
  S.info = info; paintScan(); tellOpen();
  if (typeof paintScanSwitch === "function") paintScanSwitch();
}
function badge() { const n = S.issues.filter(needsAttention).length; document.querySelectorAll(".issueBadge").forEach((b) => { b.textContent = n; b.classList.toggle("hidden", !n); }); }
/** Headings followed by a card can be folded away; what was folded stays folded. */
function foldable(view, id, shutAtFirst) {
  view.querySelectorAll("h3").forEach((h, n) => {
    const card = h.nextElementSibling;
    if (!card || !card.classList.contains("card") || h.dataset.fold) return;
    const key = `fold:${id}:${n}`;
    const set = (shut) => { card.classList.toggle("shut", shut); h.classList.toggle("shut", shut); h.setAttribute("aria-expanded", String(!shut)); };
    h.dataset.fold = key; h.tabIndex = 0; h.setAttribute("role", "button"); set(localStorage.getItem(key) === null ? !!(shutAtFirst && shutAtFirst(card)) : localStorage.getItem(key) === "1");
    h.onclick = () => { const shut = !card.classList.contains("shut"); localStorage.setItem(key, shut ? "1" : "0"); set(shut); };
    h.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); h.onclick(); } };
  });
}
let modalFrom = null;                                 // what had the focus before the window opened: it gets it back
function openModal(html) {
  if ($("#modal").classList.contains("hidden")) modalFrom = document.activeElement;
  $("#modalBody").innerHTML = html; $("#modal").classList.remove("hidden");
  const b = $("#modalBody"); b.tabIndex = -1;
  if (!b.contains(document.activeElement)) (b.querySelector("input:not([type=hidden]),select,textarea,button,a[href]") || b).focus({ preventScroll: true });
}
function closeModal() {
  $("#modal").classList.add("hidden"); $("#modalBody").classList.remove("wide"); setHash({ page: null });
  if (modalFrom && modalFrom.isConnected) modalFrom.focus({ preventScroll: true });
  modalFrom = null;
}
// Tab stays inside the open window
document.addEventListener("keydown", (e) => {
  const m = $("#modal"); if (e.key !== "Tab" || m.classList.contains("hidden")) return;
  const f = [...m.querySelectorAll("a[href],button:not([disabled]),input:not([type=hidden]):not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex='-1'])")].filter((x) => x.offsetParent);
  if (!f.length) { e.preventDefault(); return; }
  const a = document.activeElement;
  if (!m.contains(a)) { e.preventDefault(); f[0].focus(); }
  else if (e.shiftKey && (a === f[0] || a === $("#modalBody"))) { e.preventDefault(); f[f.length - 1].focus(); }
  else if (!e.shiftKey && a === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
});
// the address always says where you are (project, view, page): copy it, bookmark it, or follow a link from a report
/**
 * Mirror project, view and page into the URL hash (replaceState), so a reload restores the place.
 */
function setHash(change = {}) {
  const h = new URLSearchParams(location.hash.slice(1));
  const want = { project: S.project, view: S.view, ...change };
  for (const [k, v] of Object.entries(want)) { if (v) h.set(k, v); else h.delete(k); }
  history.replaceState(null, "", "#" + h.toString());
}
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });

// ---------------------------------------------------------------- navigation
const VIEWS = () => ({ home: viewHome, todo: viewTodo, overview: viewTodo, batch: viewBatch, history: viewHistory, projects: viewProjects, scan: viewScan, import: viewImport, pages: viewPages, read: viewRead, edit: viewEdit, issues: viewIssues, export: viewExport, library: viewLibrary, storage: viewStorage, queue: viewQueue, bin: viewBin, settings: viewSettings });
// two levels: a few main groups, the views of the active group as a second row
// by what it is about: books as objects (Start), getting pages in (Scan), working on the open book (Book, with what is still open in it), the work that runs and waits across books (Queue), setup
const GROUPS = [["Start", ["home", "projects", "library", "bin"]], ["Scan", ["scan", "import"]], ["Book", ["pages", "read", "edit", "issues", "todo", "export"]], ["Queue", ["queue", "batch", "history", "overview"]], ["Settings", ["settings", "storage"]]];
const VIEWNAME = { home: "Start", todo: "Still open", overview: "Open in all books", batch: "Batch", history: "Done", projects: "Projects", library: "Library", scan: "Scan", import: "Import", pages: "Pages", read: "Read", edit: "Editor", issues: "Check", export: "Export", storage: "Storage", queue: "Line", bin: "Bin", settings: "Settings" };
function paintNav(v) {
  const g = GROUPS.find((x) => x[1].includes(v)) || GROUPS[0];
  const bad = (id) => (id === "issues" ? ` <span class="badge issueBadge hidden"></span>` : id === "todo" ? ` <span class="badge bookTodoBadge hidden"></span>` : id === "overview" ? ` <span class="badge todoBadge hidden"></span>` : id === "queue" ? ` <span class="badge queueBadge hidden"></span>` : id === "export" ? ` <span class="redo exportBadge hidden" title="${esc(t("A new export is needed"))}">↻</span>` : "");
  $("#nav").setAttribute("aria-label", t("Main navigation")); $("#subnav").setAttribute("aria-label", t("Sections"));
  $("#nav").innerHTML = GROUPS.map(([name, views]) => `<button ${name === g[0] ? 'aria-current="page"' : ""} data-v="${views[0] === "home" ? "home" : views.includes(S.view) ? S.view : views[0]}" class="${name === g[0] ? "on" : ""}">${esc(t(name))}${name === "Book" ? bad("issues") : name === "Queue" ? bad("queue") : ""}</button>`).join("");
  $("#subnav").innerHTML = g[1].length > 1 ? g[1].map((id) => `<button ${id === v ? 'aria-current="page"' : ""} data-v="${id}" class="${id === v ? "on" : ""}">${esc(t(VIEWNAME[id]))}${bad(id)}</button>`).join("") : "";
  $("#subnav").classList.toggle("hidden", g[1].length < 2);
  if (S.project && S.issuesOf !== S.project) {           // the number of findings belongs to the open book and is there in every view, not only after Pages or Check
    const book = S.issuesOf = S.project; S.issues = [];
    askQuiet(P("issues")).then((list) => { if (list && book === S.project) { S.issues = list; badge(); } else if (!list) S.issuesOf = null; });
  }
  badge(); tellOpen(); countOpen(); if (typeof paintQueueBadge === "function") paintQueueBadge();
  if (typeof paintScanSwitch === "function") paintScanSwitch();
}
function go(v) {
  if (typeof peekGo === "function") peekGo(v);
  if (S.view === "edit" && v !== "edit" && typeof edLeave === "function") edLeave();      // what was blacked out is made final before the editor is left
  if (typeof flowTo === "function") flowTo(S.view, v);
  S.view = v;
  document.body.classList.toggle("v-scan", v === "scan");
  document.body.classList.toggle("v-edit", v === "edit");
  document.body.classList.toggle("v-pages", v === "pages");
  setHash({ page: null });
  paintNav(v);
  document.querySelectorAll(".view").forEach((s) => s.classList.toggle("on", s.id === "v-" + v));
  if (v !== "scan") stopPreview();
  VIEWS()[v]();
  if (typeof paintRenew === "function") paintRenew();
  if (typeof paintDisk === "function") paintDisk();
}
{ const brand = $(".brand"); brand.setAttribute("role", "link"); brand.tabIndex = 0; brand.style.cursor = "pointer";       // the logo is the way home
  brand.addEventListener("click", () => go("home")); brand.addEventListener("keydown", (e) => { if (e.key === "Enter") go("home"); }); }
for (const id of ["#nav", "#subnav"]) $(id).addEventListener("click", (e) => { const b = e.target.closest("button"); if (b && b.dataset.v) go(b.dataset.v); });

// Turning rings restart whenever a panel is painted anew (the bar repaints every second): pin every turn to the page clock, so a repainted ring carries on where the old one was
{
  let queued = false;
  const lock = () => {
    queued = false;
    for (const a of document.getAnimations()) if (a.animationName === "turn" && a.startTime !== 0 && a.playState === "running") a.startTime = 0;
  };
  new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(lock); } }).observe(document.body, { childList: true, subtree: true });
}

// a pane that fills the screen below its own top edge and scrolls inside (desktop, tablet and laptop sizes); the frame around it stays put
function fitPane(el) {
  if (!el) return;
  const fit = () => {
    if (!el.isConnected) return window.removeEventListener("resize", fit);
    if (!matchMedia("(min-width:900px) and (min-height:560px)").matches) { el.style.maxHeight = ""; el.classList.remove("pane"); return; }
    const top = el.getBoundingClientRect().top + window.scrollY - window.scrollY;     // distance from the top of the window
    el.classList.add("pane"); el.style.maxHeight = Math.max(240, Math.round(innerHeight - top - 14)) + "px";
  };
  fit(); window.addEventListener("resize", fit); requestAnimationFrame(fit); setTimeout(fit, 400);
}
