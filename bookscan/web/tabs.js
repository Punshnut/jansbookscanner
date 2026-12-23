"use strict";
// Tabs: several books (or the same book in another view) open at once, in this window. A tab is a book and a view with its place
// (page, scroll, search); changing tabs swaps what is shown, nothing is lost. For two books side by side, a tab opens in its own window.
// The tabs of a window live in sessionStorage, so a reload keeps them and a second window starts with its own.

const TABS = { list: [], active: null, seq: 0, ready: false };
const tabKey = "tabs";

function tabNow() { return TABS.list.find((x) => x.id === TABS.active); }
function tabSave() { sessionStorage.setItem(tabKey, JSON.stringify({ list: TABS.list, active: TABS.active, seq: TABS.seq })); }
/** What is open in the active tab, for the day it comes back. */
function tabStore() {
  const tb = tabNow(); if (!tb) return;
  Object.assign(tb, { project: S.project, view: S.view, y: window.scrollY, at: typeof READ !== "undefined" ? READ.at : 0, hl: typeof READ !== "undefined" ? READ.hl : null,
    page: S.cur ? S.cur.pos : null });
}
function tabNew(project, view) {
  const tb = { id: ++TABS.seq, project: project || null, view: view || (project ? "pages" : "home"), y: 0, at: 0, hl: null, page: null };
  TABS.list.push(tb); return tb;
}
async function tabOpen(id) {
  const tb = TABS.list.find((x) => x.id === id); if (!tb) return;
  if (tb.id !== TABS.active) tabStore();
  TABS.active = tb.id; tabSave();
  closeModal();
  if (tb.project !== S.project) { setProject(tb.project); if (tb.project) await refreshInfo(); }
  if (typeof READ !== "undefined") { READ.at = tb.at || 0; READ.hl = tb.hl || null; READ.hits = []; }
  window.__tabSwitch = true; go(tb.view); window.__tabSwitch = false;
  setTimeout(() => window.scrollTo(0, tb.y || 0), 120);
  if (tb.page && tb.project) setTimeout(async () => { try { if (!S.pages.length) S.pages = await api(P("pages")); const pg = S.pages[tb.page - 1]; if (pg && TABS.active === tb.id) pageDetail(pg); } catch {} }, 400);
  tabPaint();
}
function tabClose(id) {
  const i = TABS.list.findIndex((x) => x.id === id); if (i < 0) return;
  const was = TABS.active === id;
  TABS.list.splice(i, 1);
  if (!TABS.list.length) { const tb = tabNew(null, "home"); TABS.active = tb.id; was && tabOpen(tb.id); return tabPaint(); }
  if (was) { TABS.active = null; tabOpen(TABS.list[Math.min(i, TABS.list.length - 1)].id); } else { tabSave(); tabPaint(); }
}
function tabTitle(tb) { return tb.project ? bookTitle(tb.project) : t("Start"); }
function tabPaint() {
  const box = $("#tabs"); if (!box) return;
  const n = TABS.list.length;
  box.innerHTML = TABS.list.map((tb) => `<div class="tab ${tb.id === TABS.active ? "on" : ""}" data-id="${tb.id}" role="tab" aria-selected="${tb.id === TABS.active}" tabindex="0" title="${esc(tabTitle(tb) + " · " + t(VIEWNAME[tb.view] || tb.view))}">
      <span class="tt">${esc(tabTitle(tb))}</span><small>${esc(t(VIEWNAME[tb.view] || tb.view))}</small>
      <button type="button" class="tx" data-win="${tb.id}" aria-label="${esc(t("Open in a new window"))}" title="${esc(t("Open in a new window"))}">${ico("out")}</button>
      ${n > 1 ? `<button type="button" class="tx" data-close="${tb.id}" aria-label="${esc(t("Close tab"))}" title="${esc(t("Close tab"))}">${ico("close")}</button>` : ""}</div>`).join("")
    + `<button type="button" class="tplus" id="tabPlus" aria-label="${esc(t("Open another book in a new tab"))}" title="${esc(t("Open another book in a new tab"))}">+</button>`;
  box.setAttribute("role", "tablist"); box.setAttribute("aria-label", t("Open books"));
}
async function tabMenu(anchor) {
  const old = $("#tabMenu"); if (old) { old.remove(); return; }
  const list = await api("projects").catch(() => []);
  const m = el(`<div id="tabMenu" class="tabmenu" role="menu"><div class="hint">${esc(t("Open another book in a new tab"))}</div>${list.map((p) => `<button type="button" role="menuitem" data-p="${esc(p.name)}">${esc(p.title || niceName(p.name))}<small>${esc(t("{n} pages", { n: p.pages }))}</small></button>`).join("") || `<div class="hint">${esc(t("No projects yet"))}</div>`}</div>`);
  anchor.after(m);
  const off = (e) => { if (!m.contains(e.target)) { m.remove(); document.removeEventListener("click", off, true); } };
  setTimeout(() => document.addEventListener("click", off, true), 0);
  m.onclick = async (e) => { const b = e.target.closest("[data-p]"); if (!b) return; m.remove(); document.removeEventListener("click", off, true); tabStore(); const tb = tabNew(b.dataset.p, TABS.list.length && S.project ? (["pages", "read", "issues", "export"].includes(S.view) ? S.view : "pages") : "pages"); await tabOpen(tb.id); };
}
function tabInit() {
  if (TABS.ready) return; TABS.ready = true;
  let saved = null; try { saved = JSON.parse(sessionStorage.getItem(tabKey) || "null"); } catch {}
  if (saved && saved.list && saved.list.length && saved.list.some((x) => x.id === saved.active)) Object.assign(TABS, saved);
  else { const tb = tabNew(S.project, S.view); TABS.active = tb.id; }
  tabStore(); tabSave(); tabPaint();
  const box = $("#tabs");
  box.addEventListener("click", (e) => {
    if (e.target.closest("#tabPlus")) return tabMenu(e.target.closest("#tabPlus"));
    const c = e.target.closest("[data-close]"); if (c) return tabClose(Number(c.dataset.close));
    const w = e.target.closest("[data-win]");
    if (w) { const tb = TABS.list.find((x) => x.id === Number(w.dataset.win)); tabStore(); const h = new URLSearchParams(); if (tb.project) h.set("project", tb.project); h.set("view", tb.view); window.open(location.pathname + "#" + h, "_blank", "noopener"); return; }
    const tab = e.target.closest(".tab"); if (tab) tabOpen(Number(tab.dataset.id));
  });
  box.addEventListener("auxclick", (e) => { const tab = e.target.closest(".tab"); if (tab && e.button === 1 && TABS.list.length > 1) { e.preventDefault(); tabClose(Number(tab.dataset.id)); } });
  box.addEventListener("keydown", (e) => { const tab = e.target.closest(".tab"); if (tab && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); tabOpen(Number(tab.dataset.id)); } });
}
/** The place of the active tab follows what happens in it: another book chosen, another view opened. */
const goInTab = window.go;
window.go = function (v) {
  goInTab(v);
  if (!TABS.ready) tabInit(); else if (!window.__tabSwitch) { tabStore(); tabSave(); tabPaint(); }
};
const setProjectInTab = window.setProject;
window.setProject = function (name) { setProjectInTab(name); if (TABS.ready && !window.__tabSwitch) { const tb = tabNow(); if (tb && tb.project !== name) { tb.project = name; tabPaint(); tabSave(); } } };
document.addEventListener("keydown", (e) => {
  if (!e.altKey || e.ctrlKey || e.metaKey || !TABS.ready || !$("#modal").classList.contains("hidden")) return;
  if (["INPUT", "SELECT", "TEXTAREA"].includes((document.activeElement || {}).tagName)) return;
  const i = TABS.list.findIndex((x) => x.id === TABS.active);
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); const n = TABS.list.length; tabOpen(TABS.list[(i + (e.key === "ArrowRight" ? 1 : n - 1)) % n].id); }
  else if (/^[1-9]$/.test(e.key) && TABS.list[Number(e.key) - 1]) { e.preventDefault(); tabOpen(TABS.list[Number(e.key) - 1].id); }
});
window.addEventListener("beforeunload", () => { if (TABS.ready) { tabStore(); tabSave(); } });
