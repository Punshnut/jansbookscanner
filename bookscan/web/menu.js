"use strict";
// Context menus: one menu for the whole program, opened by a right click, a long press (touch), Shift+F10 or the menu key, and by a button "⋯".
// What a menu offers is said in menus.js (`onMenu(selector, build)`); this file only shows it.
//
// An item: "-" a line, {head} a heading, {label, run} a command. Further: icon, key (shortcut, only shown), hint (small text at the end), on (true/false: a tick),
// off (not possible now), why (the reason, as its tooltip), bad (deletes something), keep (the menu stays open), sub (a list, or a function that gives one, also later).

const MENU = { stack: [], from: null, at: 0, timer: 0, by: "" };
const MENUS = [];
/** What a right click on `selector` offers. `build(element, event)` gives the items, or nothing: then the next element outwards is asked. */
function onMenu(selector, build) { MENUS.push([selector, build]); }

/** Lines at the ends and double ones go, and whatever is not there (false, null). */
function menuTidy(items) {
  const out = [];
  for (const it of (items || []).filter(Boolean)) if (it !== "-" || (out.length && out[out.length - 1] !== "-")) out.push(it);
  while (out[out.length - 1] === "-") out.pop();
  return out;
}
function menuHtml(items) {
  const ticks = items.some((it) => it.on !== undefined), icons = items.some((it) => it.icon);
  return items.map((it, i) => it === "-" ? `<hr role="separator">` : it.head ? `<div class="cthead" role="presentation">${esc(it.head)}</div>`
    : `<button type="button" role="${it.on === undefined ? "menuitem" : "menuitemcheckbox"}" ${it.on === undefined ? "" : `aria-checked="${!!it.on}"`} ${it.sub ? 'aria-haspopup="menu" aria-expanded="false"' : ""} data-i="${i}" class="${it.bad ? "bad" : ""}" ${it.off ? 'aria-disabled="true"' : ""} ${it.why || it.tip ? `title="${esc(it.why || it.tip)}"` : ""}>${ticks || icons ? `<i class="cti" aria-hidden="true">${it.on ? ico("check") : it.icon || ""}</i>` : ""}<span>${esc(it.label)}</span>${it.hint ? `<small>${esc(it.hint)}</small>` : ""}${it.key ? `<kbd>${esc(it.key)}</kbd>` : ""}${it.sub ? `<b class="ctsub" aria-hidden="true">›</b>` : ""}</button>`).join("");
}
const menuSmall = () => innerWidth < 560;

/** The menu at a place of the window. `title` stands above it: what the menu is about. */
function ctxMenu(items, x, y, title = "") {
  const back = MENU.stack.length ? MENU.from : document.activeElement;
  closeCtx(); items = menuTidy(items); if (!items.length) return;
  MENU.from = back; MENU.at = Date.now();
  menuLevel(items, title, { x, y });
  document.addEventListener("pointerdown", ctxAway, true); document.addEventListener("scroll", ctxScroll, true);
  window.addEventListener("resize", closeCtx); window.addEventListener("blur", closeCtx); window.addEventListener("hashchange", closeCtx);
}
function menuLevel(items, title, at, opener = null) {
  const m = el(`<div class="ctx ctxm" ${MENU.stack.length ? "" : 'id="ctx"'} role="menu" tabindex="-1" aria-label="${esc(title || t("Menu"))}"></div>`), level = { box: m, items, title, opener };
  MENU.stack.push(level); document.body.append(m); menuFill(level);
  m.style.maxHeight = innerHeight - 8 + "px";
  const r = m.getBoundingClientRect(), o = opener && opener.getBoundingClientRect(), p = o && MENU.stack[MENU.stack.length - 2].box.getBoundingClientRect(), rtl = document.documentElement.dir === "rtl";
  let left = o ? (rtl ? p.left - r.width + 3 : p.right - 3) : rtl ? at.x - r.width : at.x, top = o ? o.top - 5 : at.y;
  if (o && left + r.width > innerWidth - 4) left = p.left - r.width + 3;
  if (o && left < 4) left = p.right - 3;
  if (!o && top + r.height > innerHeight - 4 && at.y > innerHeight / 2) top = Math.max(4, at.y - r.height);
  m.style.left = Math.max(4, Math.min(left, innerWidth - r.width - 4)) + "px"; m.style.top = Math.max(4, Math.min(top, innerHeight - r.height - 4)) + "px";
  m.onclick = (e) => { const b = e.target.closest("[data-back],[data-i]"); if (!b) return; if (b.dataset.back) return menuBack(); menuTake(level, b); };
  m.oncontextmenu = (e) => e.preventDefault();
  m.onpointerover = (e) => {
    if (e.pointerType !== "mouse" || menuSmall()) return;
    const b = e.target.closest("[data-i]"); clearTimeout(MENU.timer); if (!b) return;
    b.focus({ preventScroll: true });
    MENU.timer = setTimeout(() => { if (level.items[b.dataset.i].sub) menuOpen(level, b); else menuCut(level); }, 140);
  };
  if (!opener) m.focus({ preventScroll: true });
}
function menuFill(level) {
  const back = level.up ? `<button type="button" class="ctback" data-back="1"><i class="cti" aria-hidden="true">‹</i><span>${esc(level.title)}</span></button><hr>` : level.title ? `<div class="cttitle">${esc(level.title)}</div>` : "";
  level.box.innerHTML = back + menuHtml(level.items);
}
/** Everything opened from this level closes. */
function menuCut(level) {
  const n = MENU.stack.indexOf(level); if (n < 0) return;
  for (const l of MENU.stack.splice(n + 1)) { l.box.remove(); if (l.opener) l.opener.setAttribute("aria-expanded", "false"); }
}
async function menuOpen(level, b, focus = false) {
  const it = level.items[b.dataset.i], open = MENU.stack[MENU.stack.indexOf(level) + 1];
  if (it.off || !it.sub) return;
  if (open && open.opener === b) { if (focus) menuFirst(open); return; }
  menuCut(level); b.setAttribute("aria-expanded", "true"); const asked = (MENU.asked = (MENU.asked || 0) + 1);
  let list = typeof it.sub === "function" ? it.sub() : it.sub;
  if (list && list.then) {                                          // it has to be asked for: the arrow turns until it is there
    b.classList.add("wait"); list = await list.catch(() => null); b.classList.remove("wait");
    if (asked !== MENU.asked || !b.isConnected) return;
  }
  list = menuTidy(list); if (!list.length) list = [{ label: t("Nothing here"), off: true }];
  if (menuSmall()) {                                                // no room beside it: the same menu shows the next level, with a way back
    level.up = { items: level.items, title: level.title, up: level.up }; level.items = list; level.title = it.label; menuFill(level); menuPlace(level); if (focus) menuFirst(level); return;
  }
  menuLevel(list, it.label, null, b); if (focus) menuFirst(MENU.stack[MENU.stack.length - 1]);
}
function menuPlace(level) { const r = level.box.getBoundingClientRect(); level.box.style.left = Math.max(4, Math.min(r.left, innerWidth - r.width - 4)) + "px"; level.box.style.top = Math.max(4, Math.min(r.top, innerHeight - r.height - 4)) + "px"; }
function menuFirst(level) { const b = level.box.querySelector("[data-i]:not([aria-disabled])") || level.box.querySelector("button"); if (b) b.focus({ preventScroll: true }); }
function menuBack() {
  const level = MENU.stack[MENU.stack.length - 1];
  if (level.up) { const u = level.up; Object.assign(level, { items: u.items, title: u.title, up: u.up }); menuFill(level); menuPlace(level); return menuFirst(level); }
  if (MENU.stack.length > 1) { const o = level.opener; menuCut(MENU.stack[MENU.stack.length - 2]); o.focus({ preventScroll: true }); }
}
function menuTake(level, b) {
  const it = level.items[b.dataset.i]; if (!it || it.off) return;
  if (it.sub) return menuOpen(level, b, true);
  if (it.keep) { const i = b.dataset.i, now = it.run(); if (now) level.items = menuTidy(now); menuFill(level); const same = level.box.querySelector(`[data-i="${i}"]`); if (same) same.focus({ preventScroll: true }); return; }
  closeCtx(); Promise.resolve().then(() => it.run()).catch((e) => toast(tsrv((e && e.message) || String(e)), "bad"));
}
const ctxAway = (e) => { if (!MENU.stack.some((l) => l.box.contains(e.target))) closeCtx(false); };
const ctxScroll = (e) => { if (!(e.target.closest && e.target.closest(".ctxm"))) closeCtx(false); };
function closeCtx(back = true) {
  if (!MENU.stack.length) return;
  clearTimeout(MENU.timer); MENU.asked = (MENU.asked || 0) + 1;
  for (const l of MENU.stack.splice(0)) l.box.remove();
  document.removeEventListener("pointerdown", ctxAway, true); document.removeEventListener("scroll", ctxScroll, true);
  window.removeEventListener("resize", closeCtx); window.removeEventListener("blur", closeCtx); window.removeEventListener("hashchange", closeCtx);
  if (back === true && MENU.from && MENU.from.isConnected && MENU.from !== document.body) MENU.from.focus({ preventScroll: true });
}
/** While a menu is open the keys belong to it: arrows, Enter, Escape, and the first letters of an entry. */
function ctxKeys(e) {
  if (!MENU.stack.length || e.ctrlKey || e.metaKey || e.altKey) return;
  const level = MENU.stack.find((l) => l.box.contains(document.activeElement)) || MENU.stack[MENU.stack.length - 1], bs = [...level.box.querySelectorAll("button:not([aria-disabled])")], i = bs.indexOf(document.activeElement);
  const rtl = document.documentElement.dir === "rtl", into = rtl ? "ArrowLeft" : "ArrowRight", out = rtl ? "ArrowRight" : "ArrowLeft";
  const to = (n) => bs.length && bs[(n + bs.length) % bs.length].focus();
  e.stopImmediatePropagation();
  if (e.key === "ArrowDown") to(i + 1); else if (e.key === "ArrowUp") to(i < 0 ? -1 : i - 1); else if (e.key === "Home") to(0); else if (e.key === "End") to(-1);
  else if (e.key === into) { if (i >= 0 && level.items[bs[i].dataset.i]?.sub) menuOpen(level, bs[i], true); }
  else if (e.key === out) menuBack();
  else if (e.key === "Escape") MENU.stack.length > 1 || level.up ? menuBack() : closeCtx();
  else if (e.key === "Enter" || e.key === " ") { if (i >= 0) bs[i].click(); }
  else if (e.key === "Tab") closeCtx();
  else if (e.key.length === 1) { const k = e.key.toLocaleLowerCase(), hit = [...bs.slice(i + 1), ...bs.slice(0, i + 1)].find((b) => (b.querySelector("span")?.textContent || "").trim().toLocaleLowerCase().startsWith(k)); if (hit) hit.focus(); }
  else return;
  e.preventDefault();
}
document.addEventListener("keydown", ctxKeys, true);                 // (from the start: this file comes before the editor, whose own keys must wait)

/* ------------------------------------------------------------ what lies under the pointer */
const typable = (n) => !!n.closest("input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=range]):not([type=color]),textarea,[contenteditable=true]");
/** The items for an element: the innermost place that has something to say, outwards. Gives {items, title} or null. */
function menuFor(target, e) {
  for (let n = target; n && n.nodeType === 1; n = n.parentElement) for (const [sel, build] of MENUS) {
    if (!n.matches(sel)) continue;
    const got = build(n, e || {}); if (got === false) return null;
    const items = menuTidy(Array.isArray(got) ? got : got && got.items); if (items.length) return { items, title: (got && got.title) || "" };
  }
  return null;
}
function menuAt(target, x, y, e) { const m = menuFor(target, e); if (m) ctxMenu(m.items, x, y, m.title); return !!m; }
document.addEventListener("contextmenu", (e) => {
  const n = e.target.nodeType === 1 ? e.target : e.target.parentElement;
  if (!n || e.defaultPrevented || e.shiftKey || typable(n) || n.closest("#termPanel,.ctxm,.extask")) return;              // Shift keeps the menu of the browser; so does every field to type in
  if (MENU.stack.length && Date.now() - MENU.at < 800) return void e.preventDefault();                                   // the long press has opened it already
  const sel = window.getSelection && String(getSelection()).trim();
  if (sel && !n.closest(".sheet") && getSelection().containsNode(n, true)) return;                                        // marked text: copy, look up, translate are the browser's
  if (menuAt(n, e.clientX, e.clientY, e)) e.preventDefault();
});
document.addEventListener("keydown", (e) => {                       // from the keyboard: at the place that has the focus
  if (!(e.key === "ContextMenu" || (e.shiftKey && e.key === "F10")) || MENU.stack.length) return;
  const a = document.activeElement && document.activeElement !== document.body ? document.activeElement : $(".view.on") || document.body; if (typable(a)) return;
  const r = a.getBoundingClientRect(), whole = r.height > innerHeight / 2;
  if (menuAt(a, whole ? innerWidth / 2 - 110 : r.left + Math.min(24, r.width / 2), whole ? innerHeight / 3 : r.bottom, e)) { e.preventDefault(); e.stopImmediatePropagation(); menuFirst(MENU.stack[0]); }
}, true);
document.addEventListener("click", (e) => {                         // the button "⋯": the menu of the row it stands in
  const b = e.target.closest("[data-more]"); if (!b) return;
  e.stopPropagation(); const r = b.getBoundingClientRect(); menuAt(b.parentElement, r.left, r.bottom + 4, e);
}, true);
const moreButton = () => `<button type="button" class="b ic more" data-more aria-haspopup="menu" aria-label="${esc(t("More"))}" title="${esc(t("More"))}">⋯</button>`;
// a finger that rests opens the menu too; whatever the click after it would do does not happen
(() => {
  let hold = 0, x = 0, y = 0, open = false;
  const stop = () => clearTimeout(hold);
  document.addEventListener("pointerdown", (e) => {
    stop(); open = false; if (e.pointerType !== "touch" || !e.isPrimary) return;
    const n = e.target; x = e.clientX; y = e.clientY; if (!n.closest || typable(n) || n.closest("#edPaper,#termPanel,.ctxm,.sheet,#work .whead,canvas,video,input")) return;
    hold = setTimeout(() => { open = menuAt(n, x, y, e); if (open && navigator.vibrate) navigator.vibrate(10); }, 520);
  }, true);
  document.addEventListener("pointermove", (e) => { if (Math.hypot(e.clientX - x, e.clientY - y) > 9) stop(); }, true);
  for (const k of ["pointerup", "pointercancel", "scroll"]) document.addEventListener(k, stop, true);
  document.addEventListener("click", (e) => { if (open) { open = false; if (!e.target.closest(".ctxm")) { e.preventDefault(); e.stopImmediatePropagation(); } } }, true);
})();

/* ------------------------------------------------------------ the controls of a row as a menu */
/** Every button, switch and list that is in a row, as items: what can be clicked there can be chosen in its menu. */
function menuControls(row, most = 16) {
  const out = [], seen = new Set();
  const name = (n) => { const c = n.cloneNode(true); c.querySelectorAll("kbd,svg,small,.spin,.badge").forEach((x) => x.remove()); const text = c.textContent.replace(/\s+/g, " ").trim(); return text.length > 1 && !/^[‹›↑↓⇈×▸▾…⋯+?]+$/.test(text) ? text : n.getAttribute("aria-label") || n.title || text; };
  for (const n of row.querySelectorAll("button,a[href],select,input[type=checkbox]")) {
    if (out.length >= most) break;
    if (!n.offsetParent && n.type !== "checkbox" || n.closest(".ctxm,.src button.hidden,.x") || n.matches("[data-more],.x,.stog,[role=option]")) continue;
    if (n.type === "checkbox" && !(n.parentElement && n.parentElement.offsetParent)) continue;
    let label, item;
    if (n.tagName === "SELECT") { label = n.getAttribute("aria-label") || (n.closest("label")?.firstChild?.textContent || "").trim() || n.closest("[data-row]")?.querySelector(".srn")?.firstChild?.textContent || "…"; item = { sub: [...n.options].map((o) => ({ label: o.textContent, on: o.selected, off: o.disabled, run: () => { n.value = o.value; n.dispatchEvent(new Event("change", { bubbles: true })); } })) }; }
    else if (n.tagName === "INPUT") { label = n.getAttribute("aria-label") || (n.closest("label")?.textContent || "").replace(/\s+/g, " ").trim(); item = { on: n.checked, run: () => n.click() }; }
    else { label = name(n); item = { bad: n.classList.contains("bad"), key: n.querySelector("kbd")?.textContent, run: () => n.click() }; if (n.closest(".seg")) item.on = n.classList.contains("on"); else if (n.hasAttribute("aria-pressed")) item.on = n.getAttribute("aria-pressed") === "true"; }
    if (!label || label.length > 90 || seen.has(label)) continue;
    seen.add(label); out.push({ label, off: n.disabled, ...item });
  }
  return out;
}
const copyText = (text) => navigator.clipboard.writeText(text).then(() => toast(t("Copied"), "ok"), () => toast(t("Copying was not allowed by the browser"), "bad"));
