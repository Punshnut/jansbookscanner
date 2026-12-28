"use strict";
// Tabs and a second pane: several books open at once, each in the view it needs (book 1 in the editor, book 2 in the reader).
// A tab is a book and a view with its place (page, scroll, search); changing tabs swaps what is shown and loses nothing.
// "To the right" puts a second book next to the first in the same window: a small copy of the whole interface in a frame, so it has its
// own book, view and place. The tabs and the second pane belong to the window (sessionStorage): a reload keeps them.

const EMBED = new URLSearchParams(location.search).get("embed") === "1";
if (EMBED) document.documentElement.classList.add("embed");
const TABS = { list: [], active: null, seq: 0, ready: false, groups: [], gseq: 0 };
const GCOLORS = ["var(--blue)", "var(--red)", "var(--green)", "var(--yellow)", "#8a4fc9", "#2a8fa8"]  // the four colour roles first then two extra hues;
const tabKey = "tabs", splitKey = "split";

/* ------------------------------------------------------------ context menu (right click) */
function ctxMenu(items, x, y) {
  closeCtx();
  const m = el(`<div id="ctx" class="ctx" role="menu">${items.map((it, i) => it === "-" ? "<hr>" : `<button type="button" role="menuitem" data-i="${i}" ${it.off ? "disabled" : ""}>${esc(it.label)}${it.key ? `<kbd>${esc(it.key)}</kbd>` : ""}</button>`).join("")}</div>`);
  document.body.append(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.max(4, Math.min(x, innerWidth - r.width - 4)) + "px"; m.style.top = Math.max(4, Math.min(y, innerHeight - r.height - 4)) + "px";
  m.onclick = (e) => { const b = e.target.closest("[data-i]"); if (!b) return; closeCtx(); items[Number(b.dataset.i)].run(); };
  m.querySelector("button:not([disabled])")?.focus();
  m.onkeydown = (e) => {
    const bs = [...m.querySelectorAll("button:not([disabled])")], i = bs.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); bs[(i + 1) % bs.length].focus(); } else if (e.key === "ArrowUp") { e.preventDefault(); bs[(i + bs.length - 1) % bs.length].focus(); } else if (e.key === "Escape") closeCtx();
  };
  setTimeout(() => { document.addEventListener("pointerdown", ctxAway, true); document.addEventListener("scroll", closeCtx, true); }, 0);
}
const ctxAway = (e) => { const m = $("#ctx"); if (m && !m.contains(e.target)) closeCtx(); };
function closeCtx() { const m = $("#ctx"); if (m) m.remove(); document.removeEventListener("pointerdown", ctxAway, true); document.removeEventListener("scroll", closeCtx, true); }

/* ------------------------------------------------------------ tabs */
function tabNow() { return TABS.list.find((x) => x.id === TABS.active); }
function tabSave() { if (!EMBED) sessionStorage.setItem(tabKey, JSON.stringify({ list: TABS.list, active: TABS.active, seq: TABS.seq, groups: TABS.groups, gseq: TABS.gseq })); }
/** What is open in the active tab, for the day it comes back. */
function tabStore() {
  const tb = tabNow(); if (!tb) return;
  const rd = typeof READ !== "undefined";
  Object.assign(tb, { project: S.project, view: S.view, y: window.scrollY, at: rd ? READ.at : 0, hl: rd ? READ.hl : null, page: S.cur ? S.cur.pos : null });
}
function tabNew(project, view) {
  const tb = { id: ++TABS.seq, project: project || null, view: view || (project ? "pages" : "projects"), y: 0, at: 0, hl: null, page: null };
  TABS.list.push(tb); return tb;
}
const BOOKVIEWS = ["pages", "read", "edit", "issues", "export"];
const viewForNew = () => (BOOKVIEWS.includes(S.view) ? S.view : "pages");
async function tabOpen(id) {
  const tb = TABS.list.find((x) => x.id === id); if (!tb) return;
  if (tb.id !== TABS.active) tabStore();
  closeModal();                                                        // (still the old tab: the page it showed stays remembered)
  TABS.active = tb.id; tabSave();
  if (tb.project !== S.project) { setProject(tb.project); if (tb.project) await refreshInfo(); }
  if (typeof READ !== "undefined") { READ.at = tb.at || 0; READ.hl = tb.hl || null; READ.hits = []; }
  window.__tabSwitch = true; go(tb.view); window.__tabSwitch = false;
  setTimeout(() => window.scrollTo(0, tb.y || 0), 120);
  if (tb.page && tb.project) setTimeout(async () => { try { if (!S.pages.length) S.pages = await api(P("pages")); const pg = S.pages[tb.page - 1]; if (pg && TABS.active === tb.id) pageDetail(pg); } catch {} }, 400);
  tabPaint();
}
async function tabOpenBook(project, view) { tabStore(); const tb = tabNew(project, view || viewForNew()); await tabOpen(tb.id); }
function tabClose(id) {
  const i = TABS.list.findIndex((x) => x.id === id); if (i < 0) return;
  const was = TABS.active === id;
  TABS.list.splice(i, 1);
  if (!TABS.list.length) { const tb = tabNew(null, "projects"); TABS.active = tb.id; was && tabOpen(tb.id); return tabPaint(); }
  if (was) { TABS.active = null; tabOpen(TABS.list[Math.min(i, TABS.list.length - 1)].id); } else { tabSave(); tabPaint(); }
}
function tabTitle(tb) { return tb.project ? bookTitle(tb.project) : t("Start"); }
/* ------------------------------------------------------------ orientation: "jbs > book > view" */
// What is shown and when: the setting "orientation" (short, long, held, held_long, off; global and per book), where: "orientation_place"
// (tabbar or corner). Each pane (the window and the second book) shows its own path.
const ORI = { glob: {} };
async function orientLoad() { try { const r = await api("settings"); ORI.glob = { ...(r.defaults || {}), ...(r.global || {}) }; if (S.project) await refreshInfo(); } catch {} paintCrumb(); }
function orientCfg() {
  const own = (S.project && S.info && S.info.own) || {};                    // set for this book, else for all books, else the default
  return { mode: own.orientation || ORI.glob.orientation || "held", place: own.orientation_place || ORI.glob.orientation_place || "tabbar" };
}
/** The pieces of the path: short is "jbs > book > view"; long adds the whole folder and the group, and the page when one is open. */
function crumbParts(long) {
  const g = GROUPS.find((x) => x[1].includes(S.view)); if (!g) return [];
  const book = S.project ? (long && S.info && S.info.folder ? `${S.info.folder}/${S.project}` : bookTitle(S.project)) : "";
  const page = S.cur && !$("#modal").classList.contains("hidden") ? t("Page {n}", { n: S.cur.label || S.cur.pos }) : "";
  return ["jbs", book, long ? t(g[0]) : "", t(VIEWNAME[S.view]), page].filter(Boolean);
}
function crumbHtml(parts) { return parts.map((c, i) => `<span ${i === parts.length - 1 ? 'aria-current="page"' : ""}>${esc(c)}</span>`).join("<i>›</i>"); }
function paintCrumb() {
  const { mode, place } = orientCfg();
  const long = mode === "long" || mode === "held_long", held = mode === "held" || mode === "held_long", all = crumbParts(long);
  document.title = all.slice(1).reverse().join(" · ") + " · jbs";
  const parts = mode === "off" || (!S.project && !long && !held) ? [] : all;      // without a book the short path only repeats the lit entry of the navigation
  let host = null;
  const corner = $("#corner");
  if (parts.length && place === "corner") { host = corner || el(`<nav id="corner" class="crumb corner" aria-label="${esc(t("You are here"))}"></nav>`); if (!corner) document.body.append(host); }
  else if (corner) corner.remove();
  const bar = $("#tabs .crumb:not(.corner)");
  if (bar && !(parts.length && place === "tabbar")) bar.remove();
  if (parts.length && place === "tabbar") { host = bar || el(`<nav class="crumb" aria-label="${esc(t("You are here"))}"></nav>`); if (!bar && $("#tabs")) $("#tabs").append(host); }
  if (!host) return;
  host.classList.toggle("held", held); host.innerHTML = crumbHtml(parts);
}
/** Ctrl or Option (Alt) held down: the "held" paths show. Both panes know, because they tell each other. */
function modsSet(on, relay = true) {
  document.documentElement.classList.toggle("mods", on);
  if (!relay) return;
  if (EMBED) parent.postMessage({ jbs: "mods", on }, location.origin); else document.querySelectorAll("#panes iframe").forEach((fr) => fr.contentWindow && fr.contentWindow.postMessage({ jbs: "mods", on }, location.origin));
}
for (const type of ["keydown", "keyup"]) document.addEventListener(type, (e) => { if (e.key === "Control" || e.key === "Alt") modsSet(e.ctrlKey || e.altKey); });
window.addEventListener("blur", () => modsSet(false));
window.addEventListener("message", (e) => { if (e.origin === location.origin && e.data && e.data.jbs === "mods") modsSet(!!e.data.on, false); });

function tabPaint() {
  const box = $("#tabs"); if (!box || EMBED) return;
  const n = TABS.list.length;
  const gOf = (tb) => TABS.groups.find((g) => g.id === tb.gid);
  box.innerHTML = TABS.list.map((tb, i) => { const g = gOf(tb), first = g && (i === 0 || TABS.list[i - 1].gid !== tb.gid);
    const folded = g && g.collapsed && tb.id !== TABS.active;                    // a folded group shows only its chip (and the tab that is open)
    const count = g ? TABS.list.filter((q) => q.gid === g.id).length : 0;
    return (first ? `<button type="button" class="grp ${g.collapsed ? "folded" : ""}" data-g="${g.id}" style="--g:${g.color}" title="${esc(t("Group"))}: ${esc(g.name)}">${esc(g.name)}${g.collapsed ? ` (${count})` : ""}</button>` : "")

    + (folded ? "" : `<div class="tab ${tb.id === TABS.active ? "on" : ""} ${g ? "grouped" : ""}" ${g ? `style="--g:${g.color}"` : ""} data-id="${tb.id}" draggable="true" role="tab" aria-selected="${tb.id === TABS.active}" tabindex="0" title="${esc(tabTitle(tb) + " · " + t(VIEWNAME[tb.view] || tb.view))}">
      <span class="tt">${esc(tabTitle(tb))}</span><small>${esc(t(VIEWNAME[tb.view] || tb.view))}</small>
      ${n > 1 ? `<button type="button" class="tx" data-close="${tb.id}" aria-label="${esc(t("Close tab"))}" title="${esc(t("Close tab"))}">${ico("close")}</button>` : ""}</div>`); }).join("")
    + `<button type="button" class="tplus" id="tabPlus" aria-label="${esc(t("Open another book in a new tab"))}" title="${esc(t("Open another book in a new tab"))}">+</button>`
;
  box.setAttribute("role", "tablist"); box.setAttribute("aria-label", t("Open books"));
  paintCrumb();
}
/** The menu "+": every book, with a search line; Enter takes the first one. */
async function tabMenu(anchor, onPick) {
  const old = $("#tabMenu"); if (old) { old.remove(); return; }
  const list = await api("projects").catch(() => []);
  const m = el(`<div id="tabMenu" class="tabmenu" role="dialog" aria-label="${esc(t("Open another book in a new tab"))}"><input type="search" id="tabFind" autocomplete="off" spellcheck="false" placeholder="${esc(t("Search books …"))}" aria-label="${esc(t("Search books …"))}"><div class="tlist" role="listbox"></div></div>`);
  anchor.after(m);
  const inp = m.querySelector("input"), box = m.querySelector(".tlist");
  let hot = 0, shown = [];
  const draw = () => {
    const q = inp.value.trim().toLowerCase();
    shown = [{ name: "", title: t("Projects"), pages: null }, ...list].filter((p) => !q || (p.title || niceName(p.name)).toLowerCase().includes(q) || p.name.toLowerCase().includes(q));
    hot = Math.min(hot, Math.max(0, shown.length - 1));
    box.innerHTML = shown.map((p, i) => `<button type="button" role="option" class="${i === hot ? "hot" : ""}" data-p="${esc(p.name)}">${esc(p.title || niceName(p.name))}${p.pages != null ? `<small>${esc(t("{n} pages", { n: p.pages }))}</small>` : ""}</button>`).join("") || `<div class="hint">${esc(t("Nothing found"))}</div>`;
  };
  const close = () => { m.remove(); document.removeEventListener("pointerdown", off, true); };
  const off = (e) => { if (!m.contains(e.target) && e.target !== anchor) close(); };
  const pick = (name) => { close(); (onPick || ((p) => tabOpenBook(p || null, p ? undefined : "projects")))(name); };
  inp.oninput = () => { hot = 0; draw(); };
  inp.onkeydown = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); hot = Math.min(shown.length - 1, hot + 1); draw(); } else if (e.key === "ArrowUp") { e.preventDefault(); hot = Math.max(0, hot - 1); draw(); }
    else if (e.key === "Enter" && shown[hot]) pick(shown[hot].name); else if (e.key === "Escape") close();
  };
  m.onclick = (e) => { const b = e.target.closest("[data-p]"); if (b) pick(b.dataset.p); };
  draw(); inp.focus(); setTimeout(() => document.addEventListener("pointerdown", off, true), 0);
}

/* ------------------------------------------------------------ more books next to this one (up to three) */
const PANE = { w: Number(localStorage.getItem("paneW")) || 46, link: false, list: [], seq: 0 };       // w: percent of the window for the first pane
const MAXPANES = 3;
function paneUrl(project, view, page) { const h = new URLSearchParams(); if (project) h.set("project", project); h.set("view", view || "pages"); if (page) h.set("page", page); return `${location.pathname}?embed=1#${h}`; }
function panesWidth() { document.documentElement.style.setProperty("--pane", Math.min(70, PANE.w + (PANE.list.length - 1) * 14) + "vw"); }
function paneTitle(p) { return p.project ? bookTitle(p.project) : t("Start"); }
function paneOpen(project, view, page) {
  if (innerWidth < 900) return window.open(location.pathname + "#" + new URLSearchParams({ ...(project ? { project } : {}), view: view || "pages", ...(page ? { page } : {}) }), "_blank", "noopener");
  if (PANE.list.length >= MAXPANES) return toast(t("At most {n} books next to this one", { n: MAXPANES }), "warn");
  let box = $("#panes");
  if (!box) {
    box = el(`<aside id="panes" aria-label="${esc(t("More books"))}"><div class="pdrag" id="paneDrag" role="separator" aria-orientation="vertical" aria-label="${esc(t("Resize"))}" tabindex="0"></div></aside>`);
    document.body.append(box);
    const drag = $("#paneDrag");
    drag.onpointerdown = (e) => { drag.setPointerCapture(e.pointerId); document.body.classList.add("dragging"); drag.onpointermove = (ev) => { PANE.w = Math.max(25, Math.min(75, 100 - (ev.clientX / innerWidth) * 100 - (PANE.list.length - 1) * 14)); panesWidth(); }; drag.onpointerup = () => { drag.onpointermove = null; document.body.classList.remove("dragging"); localStorage.setItem("paneW", String(Math.round(PANE.w))); }; };
    drag.onkeydown = (e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { PANE.w = Math.max(25, Math.min(75, PANE.w + (e.key === "ArrowLeft" ? 3 : -3))); panesWidth(); localStorage.setItem("paneW", String(PANE.w)); } };
  }
  const p = { id: ++PANE.seq, project: project || null, view: view || "pages" };
  PANE.list.push(p);
  const pane = el(`<section class="pane" data-id="${p.id}" aria-label="${esc(t("Second book"))}"><div class="pbar"><b class="ptitle"></b><span class="sp"></span>
      <button type="button" class="b ic sm plink" aria-pressed="${PANE.link}" title="${esc(t("Turn pages together"))}: ${esc(t("Both books turn pages together while you read"))}" aria-label="${esc(t("Turn pages together"))}">${ico("link")}</button>
      <button type="button" class="b ic sm ptab" title="${esc(t("Move to a tab"))}" aria-label="${esc(t("Move to a tab"))}">${ico("out")}</button>
      <button type="button" class="b ic sm px" title="${esc(t("Close the second book"))}" aria-label="${esc(t("Close the second book"))}">${ico("close")}</button></div><iframe title="${esc(t("Second book"))}"></iframe></section>`);
  pane.querySelector(".ptitle").textContent = paneTitle(p);
  pane.querySelector(".px").onclick = () => paneClose(p.id);
  pane.querySelector(".ptab").onclick = () => { const q = paneState(p); paneClose(p.id); tabOpenBook(q.project, q.view); };
  pane.querySelector(".plink").onclick = () => { PANE.link = !PANE.link; document.querySelectorAll(".plink").forEach((b) => { b.setAttribute("aria-pressed", String(PANE.link)); b.classList.toggle("pri", PANE.link); }); };
  pane.querySelector("iframe").src = paneUrl(project, view, page);
  box.append(pane);
  document.body.classList.add("split"); panesWidth(); panesSave();
}
function paneFrame(p) { const e = document.querySelector(`#panes .pane[data-id="${p.id}"] iframe`); return e; }
function paneState(p) {
  const fr = paneFrame(p); if (!fr) return p;
  try { const h = new URLSearchParams(fr.contentWindow.location.hash.slice(1)); return { ...p, project: h.get("project") || null, view: h.get("view") || "pages" }; } catch { return p; }
}
function paneClose(id) {
  PANE.list = PANE.list.filter((p) => p.id !== id);
  const pane = document.querySelector(`#panes .pane[data-id="${id}"]`); if (pane) pane.remove();
  if (!PANE.list.length) { const b = $("#panes"); if (b) b.remove(); document.body.classList.remove("split"); } else panesWidth();
  panesSave();
}
function panesSave() { if (PANE.list.length) sessionStorage.setItem(splitKey, JSON.stringify(PANE.list.map(paneState))); else sessionStorage.removeItem(splitKey); }
setInterval(() => { if (!PANE.list.length) return; PANE.list = PANE.list.map(paneState); panesSave(); PANE.list.forEach((p) => { const tt = document.querySelector(`#panes .pane[data-id="${p.id}"] .ptitle`); if (tt) tt.textContent = paneTitle(p); }); }, 2000);

/* ------------------------------------------------------------ right-click menus */
function bookMenu(name, x, y) {
  const view = BOOKVIEWS.includes(S.view) ? S.view : "pages";
  ctxMenu([
    { label: t("Open"), run: async () => { setProject(name); await refreshInfo(); go(view === "pages" && S.view === "scan" ? "scan" : view); } },
    { label: t("Open in a new tab"), run: () => tabOpenBook(name, view) },
    { label: t("Open to the right"), run: () => paneOpen(name, view) },
    { label: t("Open in a new window"), run: () => window.open(location.pathname + "#" + new URLSearchParams({ project: name, view }), "_blank", "noopener") },
    { label: t("Add another scan"), run: () => addScan("scan", name) },
    "-", { label: t("Put into the bin"), run: async () => { if (await binBook(name, bookTitle(name))) { if (S.view === "projects") viewProjects(); if (S.view === "library") viewLibrary(); } } },
  ], x, y);
}
function groupTidy() {                                                    // the tabs of a group stand next to each other; empty groups go
  const out = [], done = new Set();
  for (const tb of TABS.list) { if (done.has(tb.id)) continue; out.push(tb); done.add(tb.id); if (tb.gid) TABS.list.filter((q) => q.gid === tb.gid && !done.has(q.id)).forEach((q) => { out.push(q); done.add(q.id); }); }
  TABS.list = out; TABS.groups = TABS.groups.filter((g) => TABS.list.some((q) => q.gid === g.id));
}
function groupNew(tb) {
  const name = prompt(t("Name of the group"), t("Group {n}", { n: TABS.gseq + 1 })); if (name === null) return;
  const g = { id: ++TABS.gseq, name: name.trim() || t("Group {n}", { n: TABS.gseq }), color: GCOLORS[TABS.groups.length % GCOLORS.length] };
  TABS.groups.push(g); tb.gid = g.id; groupTidy(); tabSave(); tabPaint();
}
function groupMenu(gid, x, y) {
  const g = TABS.groups.find((q) => q.id === gid); if (!g) return;
  ctxMenu([
    { label: t("Rename group …"), run: () => { const n = prompt(t("Name of the group"), g.name); if (n && n.trim()) { g.name = n.trim(); tabSave(); tabPaint(); } } },
    { label: g.collapsed ? t("Unfold group") : t("Fold group"), run: () => { g.collapsed = !g.collapsed; tabSave(); tabPaint(); } },
    { label: t("Next colour"), run: () => { g.color = GCOLORS[(GCOLORS.indexOf(g.color) + 1) % GCOLORS.length]; tabSave(); tabPaint(); } },
    { label: t("Ungroup"), run: () => { TABS.list.forEach((q) => { if (q.gid === gid) delete q.gid; }); groupTidy(); tabSave(); tabPaint(); } },
    "-", { label: t("Close group"), off: TABS.list.every((q) => q.gid === gid), run: () => { const ids = TABS.list.filter((q) => q.gid === gid).map((q) => q.id); ids.forEach((i) => tabClose(i)); } },
  ], x, y);
}
function tabContext(id, x, y) {
  const tb = TABS.list.find((q) => q.id === id); if (!tb) return;
  ctxMenu([
    { label: t("Open to the right"), run: () => { tabStore(); paneOpen(tb.project, tb.view); } },
    { label: t("Open in a new window"), run: () => { tabStore(); window.open(location.pathname + "#" + new URLSearchParams({ ...(tb.project ? { project: tb.project } : {}), view: tb.view }), "_blank", "noopener"); } },
    { label: t("Duplicate tab"), run: () => { tabStore(); const c = tabNew(tb.project, tb.view); c.at = tb.at; c.page = tb.page; tabOpen(c.id); } },
    "-", { label: t("New group …"), run: () => groupNew(tb) },
    ...TABS.groups.filter((g) => g.id !== tb.gid).map((g) => ({ label: t("Add to {g}", { g: g.name }), run: () => { tb.gid = g.id; groupTidy(); tabSave(); tabPaint(); } })),
    ...(tb.gid ? [{ label: t("Remove from group"), run: () => { delete tb.gid; groupTidy(); tabSave(); tabPaint(); } }] : []),
    "-", { label: t("Close tab"), off: TABS.list.length < 2, run: () => tabClose(id) },
    { label: t("Close other tabs"), off: TABS.list.length < 2, run: () => { TABS.list = TABS.list.filter((q) => q.id === id); tabOpen(id); } },
  ], x, y);
}
function pageMenu(pos, x, y) {
  const book = S.project, link = () => `${location.origin}${location.pathname}#${new URLSearchParams({ project: book, view: "pages", page: pos })}`;
  ctxMenu([
    { label: t("Open page"), run: () => { const pgs = S.pages[pos - 1]; if (pgs) pageDetail(pgs); } },
    { label: t("Open in a new tab"), run: () => { if (EMBED) return window.open(link(), "_blank", "noopener"); tabStore(); const tb = tabNew(book, "pages"); tb.page = pos; tabOpen(tb.id); } },
    { label: t("Open to the right"), run: () => (EMBED ? parent.postMessage({ jbs: "pane", project: book, view: "pages", page: pos }, location.origin) : paneOpen(book, "pages", pos)) },
    { label: t("Open in a new window"), run: () => window.open(link(), "_blank", "noopener") },
    "-", { label: t("Copy link to this page"), run: () => navigator.clipboard.writeText(link()).then(() => toast(t("Copied"), "ok")) },
  ], x, y);
}
window.addEventListener("message", (e) => { if (!EMBED && e.origin === location.origin && e.data && e.data.jbs === "pane") paneOpen(e.data.project, e.data.view, e.data.page); });
document.addEventListener("contextmenu", (e) => {
  if (EMBED && !e.target.closest("[data-proj], .pg[data-pos], .sheet[data-key]")) return;
  const tab = e.target.closest(".tab"); if (tab && !EMBED) { e.preventDefault(); return tabContext(Number(tab.dataset.id), e.clientX, e.clientY); }
  const pg = e.target.closest(".pg[data-pos]"); if (pg && S.project) { e.preventDefault(); return pageMenu(Number(pg.dataset.pos), e.clientX, e.clientY); }
  const sheet = e.target.closest(".sheet[data-key]");
  if (sheet && S.project && typeof READ !== "undefined") { const pg = READ.pages.find((q) => q.key === sheet.dataset.key); if (pg) { e.preventDefault(); return pageMenu(pg.pos, e.clientX, e.clientY); } }
  const card = e.target.closest("[data-proj]"); if (card && card.dataset.proj && !e.target.closest("input,textarea,select")) { e.preventDefault(); bookMenu(card.dataset.proj, e.clientX, e.clientY); }
});

/* ------------------------------------------------------------ start and keeping the tab up to date */
function tabInit() {
  if (TABS.ready || EMBED) return; TABS.ready = true;
  let saved = null; try { saved = JSON.parse(sessionStorage.getItem(tabKey) || "null"); } catch {}
  if (saved && saved.list && saved.list.length && saved.list.some((x) => x.id === saved.active)) Object.assign(TABS, saved);
  else { const tb = tabNew(S.project, S.view); TABS.active = tb.id; }
  tabStore(); tabSave(); tabPaint();
  const box = $("#tabs");
  box.addEventListener("click", (e) => {
    if (e.target.closest("#tabPlus")) return tabMenu(e.target.closest("#tabPlus"));
    const gb = e.target.closest(".grp"); if (gb) return groupMenu(Number(gb.dataset.g), e.clientX, e.clientY + 8);
    const c = e.target.closest("[data-close]"); if (c) return tabClose(Number(c.dataset.close));
    const tab = e.target.closest(".tab"); if (tab) tabOpen(Number(tab.dataset.id));
  });
  box.addEventListener("auxclick", (e) => { const tab = e.target.closest(".tab"); if (tab && e.button === 1 && TABS.list.length > 1) { e.preventDefault(); tabClose(Number(tab.dataset.id)); } });
  box.addEventListener("keydown", (e) => { const tab = e.target.closest(".tab"); if (tab && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); tabOpen(Number(tab.dataset.id)); } });
  let drag = null;                                                      // drag a tab to another place in the row
  box.addEventListener("dragstart", (e) => { const tab = e.target.closest(".tab"); if (tab) { drag = Number(tab.dataset.id); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", String(drag)); } });
  box.addEventListener("dragover", (e) => { if (drag !== null && e.target.closest(".tab")) { e.preventDefault(); e.dataTransfer.dropEffect = "move"; } });
  box.addEventListener("drop", (e) => {
    const over = e.target.closest(".tab"); if (drag === null || !over) return; e.preventDefault();
    const from = TABS.list.findIndex((x) => x.id === drag), to = TABS.list.findIndex((x) => x.id === Number(over.dataset.id));
    if (from >= 0 && to >= 0 && from !== to) { const moved = TABS.list.splice(from, 1)[0]; TABS.list.splice(to, 0, moved); if (e.shiftKey) { const tgt = TABS.list.find((x) => x.id === Number(over.dataset.id)); if (tgt && tgt.gid) moved.gid = tgt.gid; } groupTidy(); tabSave(); tabPaint(); }
    drag = null;
  });
  box.addEventListener("dragend", () => { drag = null; });
  try { const sp = JSON.parse(sessionStorage.getItem(splitKey) || "null"); (Array.isArray(sp) ? sp : sp ? [sp] : []).forEach((q) => paneOpen(q.project, q.view)); } catch {}
}
const goInTab = window.go;
setTimeout(orientLoad, 600);
window.go = function (v) {
  const left = window.__prevView; window.__prevView = v;
  goInTab(v);
  if (left === "settings" && v !== "settings") orientLoad();                         // a changed setting shows at once
  if (EMBED) { paintCrumb(); return; }
  if (!TABS.ready) tabInit(); else if (!window.__tabSwitch) { tabStore(); tabSave(); tabPaint(); }
};
const setProjectInTab = window.setProject;
window.setProject = function (name) { setProjectInTab(name); if (TABS.ready && !window.__tabSwitch) { const tb = tabNow(); if (tb && tb.project !== name) { tb.project = name; tabPaint(); tabSave(); } } };
const pageDetailInTab = window.pageDetail;
window.pageDetail = function (...a) { const r = pageDetailInTab(...a); setTimeout(() => { if (TABS.ready) { tabStore(); tabSave(); tabPaint(); } else if (EMBED) paintCrumb(); }, 200); return r; };
const closeModalInTab = window.closeModal;
window.closeModal = function (...a) { const r = closeModalInTab(...a); if (TABS.ready) { tabStore(); tabSave(); tabPaint(); } else if (EMBED) paintCrumb(); return r; };
document.addEventListener("keydown", (e) => {
  if (EMBED || !e.altKey || e.ctrlKey || e.metaKey || !TABS.ready || !$("#modal").classList.contains("hidden")) return;
  if (["INPUT", "SELECT", "TEXTAREA"].includes((document.activeElement || {}).tagName)) return;
  const i = TABS.list.findIndex((x) => x.id === TABS.active);
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); const n = TABS.list.length; tabOpen(TABS.list[(i + (e.key === "ArrowRight" ? 1 : n - 1)) % n].id); }
  else if (/^[1-9]$/.test(e.key) && TABS.list[Number(e.key) - 1]) { e.preventDefault(); tabOpen(TABS.list[Number(e.key) - 1].id); }
  else if (e.key === "t" || e.key === "T") { e.preventDefault(); $("#tabPlus").click(); }
});
window.addEventListener("beforeunload", () => { if (TABS.ready) { tabStore(); tabSave(); } });

/* ------------------------------------------------------------ pages turned together (reading books side by side) */
// The panes are pages of the interface; they talk by messages. Each reader that moves tells the others the printed page number it shows;
// the others go to the same number (or the nearest lower one), and only without numbers to the same place by count.
let lastAt = -1;
function readerAt() { return typeof READ !== "undefined" && S.view === "read" && READ.pages.length ? READ.at : null; }
function readerGo(at, label) {
  let i = -1;
  if (label) {
    const want = String(label).toLowerCase();
    i = READ.pages.findIndex((p) => String(p.label || "").toLowerCase() === want);
    const n = Number(want);
    if (i < 0 && Number.isFinite(n)) {                                         // no such number in this book: the nearest page before it
      let best = -1;
      READ.pages.forEach((p, k) => { const m = Number(p.label); if (Number.isFinite(m) && p.label !== "" && m <= n && (best < 0 || m >= Number(READ.pages[best].label))) best = k; });
      i = best;
    }
  }
  if (i < 0) i = Math.max(0, Math.min(READ.pages.length - 1, at));
  if (i === READ.at) return;
  READ.at = i; lastAt = i; paintRead();
}
window.addEventListener("message", (e) => {
  if (e.origin !== location.origin || !e.data || !e.data.jbs) return;
  if (readerAt() === null) return;
  if (e.data.jbs === "set-at") readerGo(e.data.at, e.data.label);
  if (e.data.jbs === "read-at" && PANE.link) {                                  // from a pane: follow, and tell the other panes
    readerGo(e.data.at, e.data.label);
    document.querySelectorAll("#panes iframe").forEach((fr) => { if (fr.contentWindow !== e.source) fr.contentWindow.postMessage({ jbs: "set-at", at: e.data.at, label: e.data.label }, location.origin); });
  }
});
setInterval(() => {
  const at = readerAt(); if (at === null || at === lastAt) return;
  lastAt = at;
  const msg = { at, label: (READ.pages[at] && READ.pages[at].label) || "" };
  if (EMBED) parent.postMessage({ jbs: "read-at", ...msg }, location.origin);
  else if (PANE.link) document.querySelectorAll("#panes iframe").forEach((fr) => fr.contentWindow && fr.contentWindow.postMessage({ jbs: "set-at", ...msg }, location.origin));
}, 350);
