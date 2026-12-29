"use strict";
// The ring around the pointer in the page editor: hold the right button (or Option/Alt, or a finger) and the tools stand in a circle; move onto one, let go.
// The small inner circle chooses what a short right click does from then on. Key W opens it to stay, for the keyboard and for two hands on the table.

const RING = { on: false, mode: "", box: null, cx: 0, cy: 0, pick: null, timer: 0, start: null, last: "mark", mouse: null, ended: 0 };
const RING_R = { dead: 27, mid: 74, out: 134 };
const RING_ICON = {
  menu: '<path d="M5 7h14M5 12h14M5 17h9"/>', last: '<path d="M4 9h13l-3-3M20 15H7l3 3"/>', delete: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>', undo: '<path d="M9 8L4 13l5 5M4 13h10a6 6 0 0 0 0-12h-2" transform="translate(0 2)"/>',
  zoom: '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5M10.5 8v5M8 10.5h5"/>', preview: '<path d="M4 5h16v14H4zM12 5v14"/>', colour: '<circle cx="9" cy="9" r="4.5"/><circle cx="15" cy="15" r="4.5"/>',
};
/** What a short right click can do; the first is what it does until something else is chosen. */
const RING_SECOND = () => [
  { id: "menu", name: t("Menu") }, { id: "last", name: t("Tool used before") }, { id: "undo", name: t("Undo") }, { id: "delete", name: t("Delete what lies there") },
  { id: "preview", name: t("Preview on and off") }, { id: "zoom", name: t("Zoom in and out") }, { id: "pipette", name: t("Pick a colour") }, { id: "colour", name: t("Next highlight colour") }];
const ringSecond = () => { const id = localStorage.getItem("edSecond") || "menu"; return RING_SECOND().find((x) => x.id === id) || RING_SECOND()[0]; };
const ringIcon = (id) => (RING_ICON[id] ? `<g>${RING_ICON[id]}</g>` : `<g>${ED_ICON[id] || ""}</g>`);

function ringOpen(x, y, mode) {
  if (RING.on || !$("#ed")) return;
  clearTimeout(RING.timer); closeCtx(false);
  const R = RING_R.out + 6, tools = edToolsOrdered(), second = RING_SECOND(), now2 = ringSecond().id;
  RING.cx = Math.max(R, Math.min(x, innerWidth - R)); RING.cy = Math.max(R, Math.min(y, innerHeight - R - 58)); Object.assign(RING, { on: true, mode, pick: null, start: [x, y] });
  const at = (r, a) => `${(Math.sin(a) * r).toFixed(1)} ${(-Math.cos(a) * r).toFixed(1)}`;
  const part = (n, i, r0, r1) => { const w = (2 * Math.PI) / n, g0 = 1.5 / r0, g1 = 1.5 / r1, a = i * w - w / 2, b = a + w; return `M${at(r0, a + g0)}L${at(r1, a + g1)}A${r1} ${r1} 0 0 1 ${at(r1, b - g1)}L${at(r0, b - g0)}A${r0} ${r0} 0 0 0 ${at(r0, a + g0)}Z`; };
  const seg = (list, r0, r1, ring, size, on) => list.map((x, i) => { const a = (i * 2 * Math.PI) / list.length, r = (r0 + r1) / 2, px = Math.sin(a) * r - size / 2, py = -Math.cos(a) * r - size / 2;
    return `<g class="rs ${ring} ${x.id === on ? "now" : ""}" data-r="${ring}" data-i="${i}"><path class="rp" d="${part(list.length, i, r0, r1)}"/><svg x="${px.toFixed(1)}" y="${py.toFixed(1)}" width="${size}" height="${size}" viewBox="0 0 24 24">${ringIcon(x.id)}</svg></g>`; }).join("");
  RING.tools = tools; RING.second = second;
  RING.box = el(`<div class="ring" role="dialog" aria-label="${esc(t("The tools around the pointer"))}" style="left:${RING.cx}px;top:${RING.cy}px"><svg class="rsvg" viewBox="${-R} ${-R} ${2 * R} ${2 * R}" width="${2 * R}" height="${2 * R}" aria-hidden="true">${seg(tools, RING_R.mid + 2, RING_R.out, "tool", 22, ED.tool)}${seg(second, RING_R.dead, RING_R.mid - 1, "second", 17, now2)}<circle class="rc" r="${RING_R.dead - 3}"/></svg><div class="rl" role="status"></div></div>`);
  document.body.append(RING.box); ringSay();
}
function ringSay() {
  const p = RING.pick, x = p && (p.ring === "tool" ? RING.tools : RING.second)[p.i];
  RING.box.querySelectorAll(".rs").forEach((g) => g.classList.toggle("on", !!p && g.dataset.r === p.ring && Number(g.dataset.i) === p.i));
  RING.box.querySelector(".rl").innerHTML = !x ? `<span>${esc(t("Outside: tools. Inside: what a right click does."))}</span>` : p.ring === "tool" ? `<b>${esc(x.name)}</b> <kbd>${esc(x.key)}</kbd><span>${esc(x.hint)}</span>` : `<b>${esc(RING.mode === "touch" ? x.name : t("Right click: {what}", { what: x.name }))}</b>`;
}
/** Which part lies in the direction of the pointer; far outside still counts, so a quick flick is enough. */
function ringAim(x, y) {
  const dx = x - RING.cx, dy = y - RING.cy, d = Math.hypot(dx, dy); let pick = null;
  if (d > RING_R.dead && !(RING.start && Math.hypot(x - RING.start[0], y - RING.start[1]) < 9)) {
    const list = d < RING_R.mid ? RING.second : RING.tools, w = (2 * Math.PI) / list.length;
    pick = { ring: d < RING_R.mid ? "second" : "tool", i: Math.round((Math.atan2(dx, -dy) + 2 * Math.PI) / w) % list.length };
  }
  if (JSON.stringify(pick) !== JSON.stringify(RING.pick)) { RING.pick = pick; ringSay(); }
}
function ringClose() {
  clearTimeout(RING.timer); if (!RING.on) return;
  RING.on = false; RING.ended = Date.now(); const b = RING.box; RING.box = null;
  b.classList.add("bye"); setTimeout(() => b.remove(), matchMedia("(prefers-reduced-motion:reduce)").matches ? 0 : 130);
}
function ringTake() {
  const p = RING.pick, touch = RING.mode === "touch" || RING.touch, at = RING.start; if (!p) return ringClose();
  const x = (p.ring === "tool" ? RING.tools : RING.second)[p.i]; ringClose();
  if (p.ring === "tool") return edTool(x.id);
  if (touch) return ringDo(x.id, at[0], at[1]);                      // a finger has no second button: it is done at once
  localStorage.setItem("edSecond", x.id); ringLine();
}
/** The area under a point of the screen, the topmost first. */
function edAreaAt(x, y) {
  const r = $("#edImg").getBoundingClientRect(), u = (x - r.left) / r.width, v = (y - r.top) / r.height; if (ED.preview) return null;
  return [...(ED.shown || [])].reverse().find((a) => !a.pending && a.kind !== "corners" && u >= a.rect[0] - 0.004 && u <= a.rect[2] + 0.004 && v >= a.rect[1] - 0.004 && v <= a.rect[3] + 0.004 && !(a.kind === "crop" && ED.shown.length > 1)) || null;
}
async function ringDo(id, x, y, target = null) {
  const a = edAreaAt(x, y);
  try {
    if (id === "menu") { const m = edMenuItems(a, target); return ctxMenu(m.items, x, y, m.title); }
    if (id === "last") return edTool(RING.last);
    if (id === "undo") return await edUndo();
    if (id === "delete") return a && !a.final ? await edDelete(a) : toast(t("Nothing here"));
    if (id === "preview") { if (!ED.preview) return await edPreview(); ED.preview = 0; return edPaint(); }
    if (id === "zoom") return edZoomTo($("#ed .ed-stage").classList.contains("zoomed") ? 100 : 220, x, y);
    if (id === "pipette") { const c = ED.sample && ED.sample(x, y); if (!c) return; ED.rc.from = c; if (ED.rc.mode !== "swap") ED.rc.color = c; return edTool("recolor"); }
    if (id === "colour") { if (a && a.id) return await edRecolourNote(a, ED_COLOURS[(ED_COLOURS.indexOf(a.colour) + 1) % ED_COLOURS.length]); ED.colour = ED_COLOURS[(ED_COLOURS.indexOf(ED.colour) + 1) % ED_COLOURS.length]; return edTool("mark"); }
  } catch (e) { toast(tsrv(e.message), "bad"); }
}
/** A highlight or note anew with another colour or text; one step of "undo". */
async function edNoteAgain(a, change) {
  const was = edNoteBody(ED.notes.find((n) => n.id === a.id)), n = await noteAdd({ ...was, ...change }); await noteDrop(a.id);
  ED.undo.push(async () => { await noteAdd(was); await noteDrop(n.id); }); edPaint();
}
const edRecolourNote = (a, color) => edNoteAgain(a, { color });
const COLOURNAME = () => ({ yellow: t("yellow"), green: t("green"), blue: t("blue"), pink: t("pink") });
/** The menu of the page in the editor: first the area or word under the pointer, then the page. */
function edMenuItems(a, target) {
  const w = target && target.closest && target.closest(".w"), items = [], key = a && edKey(a), all = edAreas().filter((x) => !x.pending), same = a ? all.filter((x) => x.kind === a.kind) : [];
  if (w) items.push({ label: t("Edit this word"), run: () => edWordEdit(w) }, { label: t("Edit the whole line"), run: () => edLineEdit(w) }, { label: t("Edit the whole paragraph"), run: () => edParEdit(w) }, "-");
  if (a) items.push(
    ...(a.id ? [{ label: t("Colour"), sub: ED_COLOURS.map((c) => ({ label: cap(COLOURNAME()[c]), on: a.colour === c, run: () => edRecolourNote(a, c) })) }, { label: a.kind === "note" ? t("Your note") : t("Add note"), run: () => { const n = ED.notes.find((q) => q.id === a.id), text = prompt(t("Your note"), n.text || ""); if (text !== null) return edNoteAgain(a, { text: text.trim() }); } }] : []),
    ...(ED_ORDERED.includes(a.kind) && !a.final && same.length > 1 ? [{ label: t("Bring forward"), off: a.i >= same.length - 1, run: () => edMove(a, 1) }, { label: t("Send back"), off: a.i <= 0, run: () => edMove(a, -1) }] : []),
    { label: t("Show or hide"), run: () => { ED.hid = ED.hid || new Set(); ED.hid.add(key); edPaint(); } },
    ...(a.kind === "redact" ? [{ label: t("Black out for good …"), off: !!a.final, run: () => finalBurn(ED.p.pos) }] : []),
    { label: t("Delete"), key: "Del", bad: true, off: !!a.final, why: a.final ? t("Blacked out for good") : "", run: () => edDelete(a) }, "-");
  items.push(
    { label: ED.preview ? t("Back to editing") : t("Make preview"), key: "G", run: () => (ED.preview ? ringDo("preview") : edPreview()) },
    { label: t("Undo the last change"), key: "Ctrl Z", off: !ED.undo.length, run: edUndo },
    { label: t("Tool"), sub: edToolsOrdered().map((x) => ({ label: x.name, key: x.key, on: ED.tool === x.id, run: () => edTool(x.id) })) },
    { label: t("Right click"), sub: RING_SECOND().map((x) => ({ label: x.name, on: ringSecond().id === x.id, run: () => { localStorage.setItem("edSecond", x.id); ringLine(); } })) },
    ...(ED.hid && ED.hid.size ? [{ label: t("Show everything again"), run: () => { ED.hid = null; edPaint(); } }] : []),
    { label: t("Zoom"), on: $("#ed .ed-stage").classList.contains("zoomed"), key: "Z", run: edZoom }, "-",
    { label: t("Approve and next"), key: "⏎", run: edApprove }, { label: t("Previous page"), key: "←", off: ED.p.pos === 1, run: () => edGo(-1) }, { label: t("Next page"), key: "→", off: ED.p.pos === S.pages.length, run: () => edGo(1) },
    { label: t("This page"), sub: () => pageItems(ED.p).items }, { label: t("Pictures"), sub: () => pictureItems($("#edImg")) });
  return { title: a ? a.name.length > 40 ? a.name.slice(0, 39) + "…" : a.name : t("Page {n}", { n: ED.p.pos }), items };
}
/** The line under the tools that says what the right button does; a click on it opens the ring. */
function ringLine() { const b = $("#ed2nd"); if (b) b.innerHTML = `${esc(t("Right click: {what}", { what: ringSecond().name }))} <kbd>W</kbd>`; }

/** Called for every opened page: the right and the middle button, and a resting finger, on the stage. */
function ringWire() {
  const stage = $("#ed .ed-stage"), paper = $("#edPaper"), mac = /Mac/.test(navigator.platform || "");
  ringLine(); $("#ed2nd").onclick = (e) => { const r = stage.getBoundingClientRect(); RING.touch = e.pointerType === "touch"; ringOpen(r.left + r.width / 2, r.top + r.height / 2, "stay"); };
  stage.addEventListener("contextmenu", (e) => { if (!e.shiftKey) e.preventDefault(); });
  stage.addEventListener("pointermove", (e) => { RING.mouse = e.pointerType === "mouse" ? [e.clientX, e.clientY] : null; }, { passive: true });
  stage.addEventListener("pointerleave", () => { RING.mouse = null; });
  stage.addEventListener("pointerdown", (e) => {
    if (RING.on || (e.target.closest && e.target.closest("input,textarea"))) return;
    const eat = () => { e.preventDefault(); e.stopPropagation(); };
    if (e.button === 1) { eat(); paper.setPointerCapture(e.pointerId); return edPan(e); }
    const second = e.button === 2 || (mac && e.button === 0 && e.ctrlKey), finger = e.pointerType === "touch" && e.isPrimary && paper.contains(e.target) && !e.target.closest(".w,.ch");
    if ((second && e.shiftKey) || !(second || finger)) return;
    const x = e.clientX, y = e.clientY, target = e.target, id = e.pointerId; if (second) eat();
    const over = () => { clearTimeout(RING.timer); for (const [k, f] of [["pointermove", move], ["pointerup", up], ["pointercancel", stop], ["pointerdown", other]]) window.removeEventListener(k, f, true); };
    const open = () => { if (finger) { paper.onpointermove = paper.onpointerup = null; edPaint(); if (navigator.vibrate) navigator.vibrate(10); } RING.touch = finger; ringOpen(x, y, finger ? "touch" : "hold"); };
    const move = (m) => { if (m.pointerId !== id) return; if (RING.on) { m.preventDefault(); m.stopPropagation(); return ringAim(m.clientX, m.clientY); } if (Math.hypot(m.clientX - x, m.clientY - y) > (finger ? 9 : 7)) { if (finger) return over(); open(); ringAim(m.clientX, m.clientY); } };
    const up = (u) => { if (u.pointerId !== id) return; over(); if (!RING.on) return second ? void ringDo(ringSecond().id, x, y, target) : undefined; u.stopPropagation(); if (RING.pick) ringTake(); else RING.mode = "stay"; };      // let go in the middle: it stays, to be clicked
    const stop = () => { over(); ringClose(); }, other = (o) => { if (o.pointerId !== id) stop(); };
    window.addEventListener("pointermove", move, true); window.addEventListener("pointerup", up, true); window.addEventListener("pointercancel", stop, true); setTimeout(() => { if (RING.timer) window.addEventListener("pointerdown", other, true); }, 0);
    RING.timer = setTimeout(open, finger ? 480 : 230);
  }, true);
}
// while it stays open: move to aim, click to take, click in the middle or press Escape to close
document.addEventListener("pointermove", (e) => { if (RING.on && (RING.mode === "stay" || RING.mode === "key")) ringAim(e.clientX, e.clientY); }, true);
document.addEventListener("pointerdown", (e) => {
  clearTimeout(RING.alt); if (!RING.on || !(RING.mode === "stay" || RING.mode === "key")) return;
  RING.start = [RING.start[0], RING.start[1]]; const from = RING.start; RING.start = null; ringAim(e.clientX, e.clientY); RING.start = from;
  const through = RING.mode === "key" && !RING.pick;                   // Option + click where the pointer stands keeps its old meaning (paragraph, pipette)
  if (!through) { e.preventDefault(); e.stopImmediatePropagation(); }
  ringTake();
}, true);
document.addEventListener("contextmenu", (e) => { if (RING.on || Date.now() - RING.ended < 350) { e.preventDefault(); e.stopImmediatePropagation(); } }, true);
document.addEventListener("keydown", (e) => {
  if (e.key !== "Alt") return clearTimeout(RING.alt);
  if (e.repeat || RING.on || S.view !== "edit" || !RING.mouse || MENU.stack.length || !$("#modal").classList.contains("hidden")) return;
  RING.alt = setTimeout(() => { if (RING.mouse) { RING.touch = false; ringOpen(RING.mouse[0], RING.mouse[1], "key"); } }, 380);
}, true);
document.addEventListener("keyup", (e) => { if (e.key !== "Alt") return; clearTimeout(RING.alt); if (RING.on && RING.mode === "key") { e.preventDefault(); ringTake(); } }, true);
window.addEventListener("blur", () => { clearTimeout(RING.alt); ringClose(); });
/** The keys while the ring is open (asked first by the editor): true when the key was for the ring. */
function ringKeys(e) {
  if (!RING.on) {
    if (e.key.toLowerCase() !== "w" || e.ctrlKey || e.metaKey || e.altKey || typable(document.activeElement)) return false;
    const r = $("#ed .ed-stage").getBoundingClientRect(), at = RING.mouse || [r.left + r.width / 2, r.top + r.height / 2]; RING.touch = false; e.preventDefault(); ringOpen(at[0], at[1], "stay"); return true;
  }
  if (e.key === "Alt") return false;
  const p = RING.pick, ring = p ? p.ring : "tool", n = (ring === "tool" ? RING.tools : RING.second).length, step = { ArrowRight: 1, ArrowLeft: -1 }[e.key], tool = edToolsOrdered().find((x) => x.key === e.key.toUpperCase());
  e.preventDefault();
  if (step) RING.pick = p ? { ring, i: (p.i + step + n) % n } : { ring: "tool", i: 0 };
  else if (e.key === "ArrowUp" || e.key === "ArrowDown") { const to = e.key === "ArrowUp" ? "tool" : "second", m = (to === "tool" ? RING.tools : RING.second).length; RING.pick = { ring: to, i: p && p.ring !== to ? Math.round((p.i / n) * m) % m : p ? p.i : 0 }; }
  else if (e.key === "Enter" || e.key === " ") { ringTake(); return true; }
  else if (tool) { ringClose(); edTool(tool.id); return true; }
  else { ringClose(); return true; }
  ringSay(); return true;
}
onMenu("#edPaper, #ed .ed-stage", () => { const m = edMenuItems(null, null); return m; });
onMenu("#edList .ed-item", (n) => { const a = edAreas().filter((x) => !x.pending)[[...n.parentElement.children].indexOf(n)]; return a ? edMenuItems(a, null) : null; });
onMenu("#ed .ed-tools [data-tool]", (n) => { const x = ED_TOOLS().find((q) => q.id === n.dataset.tool); return { title: x.name, items: [{ label: x.name, key: x.key, run: () => edTool(x.id) }, "-", { label: t("Right click"), sub: RING_SECOND().map((y) => ({ label: y.name, on: ringSecond().id === y.id, run: () => { localStorage.setItem("edSecond", y.id); ringLine(); } })) }] }; });
onMenu("#ed .ed-sl label", (n) => { const r = n.querySelector("[data-sl]"); return { title: n.querySelector("span").textContent, items: [{ label: t("Back to the default"), off: Number(r.value) === 0, run: () => r.ondblclick() }] }; });
