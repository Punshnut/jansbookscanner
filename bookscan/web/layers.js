"use strict";
// Everything that was done to the open page of the editor in one list, like the layers of a picture program: areas, notes, black, corrected words, tone and tilt.
// The topmost lies on top. Click selects (Shift: up to here, Ctrl/Cmd: one more), a double click edits, the right button shows a menu, dragging changes the order.

const LY = { pick: new Set(), from: "", edit: "", drag: null, thumb: {} };
const LY_TOP = ["note", "mark", "redact", "retype", "spots", "recolor", "picture", "erase", "corners", "crop", "word", "set"];
const LY_COPY = ["mark", "note", "redact", "erase", "picture", "recolor", "spots"];
Object.assign(ED_ICON, { word: ED_ICON.text, set: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  up: '<path d="M12 19V5M6 11l6-6 6 6"/>', down: '<path d="M12 5v14M6 13l6 6 6-6"/>', copy: '<path d="M8 8h12v12H8zM16 8V4H4v12h4"/>', pen: '<path d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3"/>' });

/** The rows, topmost first: what edAreas() knows, then the words corrected in the text and what holds for the whole page. */
function lyRows() {
  const ov = ED.p.overrides, rows = edAreas().filter((a) => !a.pending), set = new Set((ov.retype || []).map((z) => z.index));
  if (ED.words && ED.words.pos === ED.p.pos) for (const w of ED.words.list) if (w[7] && !set.has(w[0])) rows.push({ kind: "word", space: "page", rect: [w[3], w[4], w[5], w[6]], i: w[0], w, still: true, name: `${w[8]} → ${w[1] || "-"}` });
  if (ED.words && ED.words.pos === ED.p.pos) for (const [i, was, now] of ED.words.fixed || []) if (!set.has(i)) rows.push({ kind: "word", i, w: [i, now, 100, 0, 0, 0, 0, true, was], still: true, name: `${was} → ${now}` });      // the page is being read again
  for (const [k, name] of [["bright", t("Brightness")], ["tilt", t("Tilt")], ["contrast", t("Contrast")], ["blackpt", t("Black point")], ["turn", t("Turn this page")]])
    if (ov[k] !== undefined && (ov[k] || k === "turn")) rows.push({ kind: "set", i: k, still: true, name: `${name} ${k === "turn" ? ov[k] + "°" : (ov[k] > 0 && k !== "blackpt" ? "+" : "") + ov[k]}` });
  return rows.map((a, n) => [a, n]).sort(([a, n], [b, m]) => LY_TOP.indexOf(a.kind) - LY_TOP.indexOf(b.kind) || (a.kind === "word" || a.kind === "set" ? n - m : m - n)).map(([a]) => a);
}
const lyKey = (a) => `${a.kind}:${a.id || a.i}`;
const lyEye = (a) => !!a.space && a.kind !== "word";
const lyPicked = (rows = lyRows()) => rows.filter((a) => LY.pick.has(lyKey(a)));
/** After a correction: what was read before counts no more, nor an answer that is still on its way. */
function edWordsAgain() { ED.words = null; ED.asking = null; }
/** The words of the page are asked for once; the list is shown without them until then. */
async function lyWords() {
  const e = ED; if (e.words && e.words.pos === e.p.pos) return;
  if (!e.asking) {
    const mine = e.asking = api(P(`text/${e.p.pos}/words`)).catch(() => null).then((d) => {
      if (e.asking !== mine) return lyWords();                        // changed in the meantime: asked again
      e.asking = null; e.words = { pos: e.p.pos, list: d && d.ready ? d.words : [], pars: (d && d.pars) || [], fixed: (d && d.fixed) || [] };
    });
  }
  await e.asking;
}
/** A small cut-out of the page where the area lies. */
function lyThumb(a) {
  if (!a.rect || a.kind === "corners") return `<span class="ly-th none"></span>`;
  const img = $("#edImg"), tall = img && img.naturalWidth ? img.naturalHeight / img.naturalWidth : 1.4, [x0, y0, x1, y1] = a.rect, w = 46, h = 26;
  const wide = Math.min(520, Math.max(w, Math.min(w / Math.max(0.01, x1 - x0), h / Math.max(0.005, (y1 - y0) * tall)))), at = (c, full, box) => Math.min(0, Math.max(box - full, box / 2 - c * full));
  const src = (space) => `url('${esc(`/api/${P("images/" + space + "/" + ED.p.key)}?w=700${ED.rev ? "&v=" + ED.rev : ""}`)}')`;      // the page as it is straightened stands in while the finished one is missing
  return `<span class="ly-th" style="background-image:${a.space === "page" ? "" : src("render") + ","}${src("page")};background-size:${wide.toFixed(1)}px auto;background-position:${at((x0 + x1) / 2, wide, w).toFixed(1)}px ${at((y0 + y1) / 2, wide * tall, h).toFixed(1)}px"></span>`;
}
function lyPaint() {
  const box = $("#edList"); if (!box) return;
  if (!(ED.words && ED.words.pos === ED.p.pos)) lyWords().then(() => { if (ED && ED.words) lyPaint(); });
  if (box.querySelector(".ly-in") && LY.edit) return;                                   // somebody is typing in it
  const rows = lyRows(), hid = ED.hid || new Set();
  if (!LY.keep) { const on = new Set(ED.multi || []); if (ED.sel != null && ED.shown[ED.sel]) on.add(edKey(ED.shown[ED.sel])); if (on.size) LY.pick = on; }       // chosen on the page itself
  LY.pick = new Set(lyPicked(rows).map(lyKey));
  const top = box.scrollTop;
  box.innerHTML = rows.map((a, n) => { const k = lyKey(a), on = LY.pick.has(k); return `<div class="ed-item${on ? " on" : ""}${hid.has(k) ? " off" : ""}" role="option" id="ly${n}" data-k="${esc(k)}" aria-selected="${on}" ${ED_ORDERED.includes(a.kind) && !a.final ? 'draggable="true"' : ""} title="${esc(a.name)}">
    ${lyEye(a) ? `<button type="button" tabindex="-1" class="b ic sm eye" data-eye="1" aria-pressed="${!hid.has(k)}" aria-label="${esc(t("Show or hide"))}" title="${esc(t("Show or hide"))}">${edIcon("eye")}</button>` : `<span class="eye"></span>`}
    ${a.space ? lyThumb(a) : `<span class="ly-th none"></span>`}<i class="ly-k k-${a.kind} ${a.colour ? "c-" + a.colour : ""}" ${a.kind === "recolor" ? `style="color:${esc(a.color)}"` : ""}>${edIcon(a.kind)}</i><span class="nm">${esc(a.name)}</span>${a.final ? ico("lock") : ""}</div>`; }).join("") || `<div class="hint">${esc(t("Nothing marked on this page yet."))}</div>`;
  box.scrollTop = top; lyBar(rows);
}
/** The line with the title and the buttons below the list follow what is selected. */
function lyBar(rows = lyRows()) {
  const sel = lyPicked(rows), one = sel.length === 1 ? sel[0] : null, free = sel.filter((a) => !a.final), same = one ? rows.filter((a) => a.kind === one.kind).length : 0, sort = one && !one.final && ED_ORDERED.includes(one.kind);
  $("#edLyN").textContent = sel.length > 1 ? t("{n} selected", { n: sel.length }) : rows.length || "";
  const off = { up: !sort || one.i >= same - 1, down: !sort || one.i <= 0, copy: !free.some((a) => LY_COPY.includes(a.kind)), pen: !(one && lyCanEdit(one)), del: !free.length };
  document.querySelectorAll("#edLyBar [data-ly]").forEach((b) => (b.disabled = !!off[b.dataset.ly]));
  $("#edLyBar").classList.toggle("hidden", !rows.length);
}
/** Selects rows and shows them on the page: with the tool they belong to, so they can be moved there at once. `at` is the row that was clicked. */
function lySelect(keys, at) {
  LY.pick = new Set(keys); const a = at && lyRows().find((x) => lyKey(x) === at); if (at) LY.from = at;
  if (a && a.space) {
    const tool = a.kind === "word" ? "text" : ED_TOOLS().some((x) => x.id === a.kind) ? a.kind : edSpace() === a.space && ED.tool !== "text" ? ED.tool : "mark";
    if (ED.tool !== tool) { RING.last = ED.tool; ED.tool = tool; }
    ED.preview = 0; ED.pending = null; if (ED.hid) ED.hid.delete(at);
  }
  ED.sel = null; ED.multi = LY.pick.size > 1 ? new Set(LY.pick) : null;
  LY.keep = true; edPaint();
  if (LY.pick.size === 1 && a && a.space) { const n = ED.shown.findIndex((x) => edKey(x) === at); if (n >= 0) { ED.sel = n; edLayerMark(n); } }
  LY.keep = false; lyShow(a);
}
function edLayerMark(n) { document.querySelectorAll("#edLayer .z").forEach((z) => z.classList.toggle("sel", +z.dataset.n === n)); }
/** The row and, on an enlarged page, the place come into view. */
function lyShow(a) {
  const box = $("#edList"), row = box.querySelector(".ed-item.on:last-of-type") && box.querySelector(`[data-k="${CSS.escape(LY.from)}"]`);
  if (row) { const r = row.getBoundingClientRect(), b = box.getBoundingClientRect(); if (r.top < b.top) box.scrollTop -= b.top - r.top; else if (r.bottom > b.bottom) box.scrollTop += r.bottom - b.bottom; box.setAttribute("aria-activedescendant", row.id); }
  const stage = $("#ed .ed-stage"), paper = $("#edPaper").getBoundingClientRect(), s = stage.getBoundingClientRect(); if (!a || !a.rect || !stage.classList.contains("zoomed")) return;
  stage.scrollLeft += paper.left + ((a.rect[0] + a.rect[2]) / 2) * paper.width - s.left - s.width / 2; stage.scrollTop += paper.top + ((a.rect[1] + a.rect[3]) / 2) * paper.height - s.top - s.height / 2;
}
/** Something that takes several steps is taken back with one. */
async function lyOnce(fn) {
  if (LY.busy) return; LY.busy = true; const at = ED.undo.length;
  try { await fn(); } catch (e) { toast(tsrv(e.message), "bad"); }
  finally { LY.busy = false; const steps = ED.undo.splice(at); if (steps.length) ED.undo.push(async () => { for (const s of steps.reverse()) await s(); }); edPaint(); }
}
async function lyDelete(list) {
  const old = list.filter((a) => !a.final).sort((a, b) => (b.i ?? 0) > (a.i ?? 0) ? 1 : -1); if (!old.length) return;
  await lyOnce(async () => {
    LY.pick = new Set(); ED.sel = null; ED.multi = null;
    for (const a of old) {
      if (a.kind === "word") {
        const pos = ED.p.pos, say = (text) => api(P(`text/${pos}/word`), "POST", { index: a.w[0], original: a.w[8], text }), was = a.w[1];
        await say(a.w[8]); edWordsAgain(); ED.undo.push(async () => { await say(was); edWordsAgain(); });
      } else if (a.kind === "set") {
        const was = ED.p.overrides[a.i]; await edZone(a.i, { value: a.i === "turn" ? "auto" : 0 }); if (a.i === "turn") ED.redacted = true; ED.undo.push(() => edZone(a.i, { value: was }));
      } else await edDelete(a);
    }
  });
  toast(t("{n} deleted", { n: old.length }), "", { label: t("Undo"), fn: edUndo });
}
/** A second one a little lower and to the right; the copies are selected afterwards. */
async function lyCopy(list) {
  const from = list.filter((a) => LY_COPY.includes(a.kind) && !a.final).sort((a, b) => (a.i ?? 0) - (b.i ?? 0)), made = []; if (!from.length) return;
  await lyOnce(async () => {
    for (const a of from) {
      const dx = a.rect[2] + 0.02 <= 1 ? 0.02 : -Math.min(0.02, a.rect[0]), dy = a.rect[3] + 0.02 <= 1 ? 0.02 : -Math.min(0.02, a.rect[1]), rect = [a.rect[0] + dx, a.rect[1] + dy, a.rect[2] + dx, a.rect[3] + dy];
      if (a.id) { const n = await noteAdd({ ...edNoteBody(ED.notes.find((q) => q.id === a.id)), rect }); made.push(`${a.kind}:${n.id}`); ED.undo.push(() => noteDrop(n.id)); }
      else { await edZone(a.kind, { ...rcExtra(a), rect, ...(a.pts ? { pts: a.pts.map((q) => [q[0] + dx, q[1] + dy]) } : {}) }); const i = zones(a.kind).length - 1; made.push(`${a.kind}:${i}`); ED.undo.push(() => edZone(a.kind, { remove: i })); }
    }
  });
  if (made.length) lySelect(made, made[made.length - 1]);
}
async function lyTo(a, to) {
  const n = zones(a.kind).length; to = Math.max(0, Math.min(n - 1, to)); if (to === a.i || a.final) return;
  try { await edZone("layer", { kind: a.kind, i: a.i, to }); ED.undo.push(() => edZone("layer", { kind: a.kind, i: to, to: a.i })); lySelect([`${a.kind}:${to}`], `${a.kind}:${to}`); } catch (e) { toast(tsrv(e.message), "bad"); }
}
const lyCanEdit = (a) => !!a.id || ["word", "retype", "recolor", "set"].includes(a.kind);
/** Edits one row: words and notes in the row itself, a colour with the colour field, a value with its slider. */
async function lyEdit(a) {
  if (!lyCanEdit(a)) return;
  if (a.kind === "set") { const r = document.querySelector(`[data-sl="${a.i}"]`); if (r) { r.focus(); r.scrollIntoView({ block: "nearest" }); } else $("#edTurn").focus(); return; }
  const key = lyKey(a); if (!LY.pick.has(key) || LY.pick.size > 1) lySelect([key], key);
  const row = $("#edList").querySelector(`[data-k="${CSS.escape(key)}"]`), nm = row && row.querySelector(".nm"); if (!nm) return;
  if (a.kind === "recolor") {
    const c = el(`<input type="color" value="${esc(a.color)}" class="ly-c">`); nm.append(c);
    c.onchange = async () => { try { await edSwap("recolor", a.i, { rect: a.rect, ...rcExtra(a), color: c.value }, { rect: a.rect, ...rcExtra(a) }); } catch (e) { toast(tsrv(e.message), "bad"); } };
    c.click(); return;
  }
  const note = a.id && ED.notes.find((n) => n.id === a.id), was = a.id ? note.text || "" : a.kind === "word" ? a.w[1] : a.text;
  const inp = el(`<input class="ly-in" value="${esc(was)}" aria-label="${esc(a.id ? t("Your note") : t("Text"))}" placeholder="${esc(a.id ? t("Your note") : "")}">`);
  LY.edit = key; row.draggable = false; nm.replaceWith(inp); inp.focus(); inp.select();
  let done = false;
  const end = async (save) => {
    if (done) return; done = true; const text = inp.value.trim(); LY.edit = ""; inp.remove();
    try {
      if (!save || text === was || (!text && !a.id)) return;
      if (a.id) return await edNoteAgain(a, { text });
      if (a.kind === "retype") { const pos = a.index, say = (x) => edZone("retype", { index: pos, text: x, mode: a.mode }); await say(text); edWordsAgain(); ED.undo.push(async () => { await say(was); edWordsAgain(); }); return; }
      if (/\s/.test(text)) return void toast(t("Keep the number of words in the line"), "bad");
      const pos = ED.p.pos, say = (x) => api(P(`text/${pos}/word`), "POST", { index: a.w[0], original: a.w[8], text: x }); await say(text); edWordsAgain(); ED.undo.push(async () => { await say(was); edWordsAgain(); });
    } catch (e) { toast(tsrv(e.message), "bad"); } finally { edPaint(); $("#edList").focus({ preventScroll: true }); }
  };
  inp.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") end(true); else if (e.key === "Escape") end(false); }; inp.onblur = () => end(true);
}
function lyHide(list) { ED.hid = ED.hid || new Set(); const all = list.every((a) => ED.hid.has(lyKey(a))); list.forEach((a) => (all ? ED.hid.delete(lyKey(a)) : ED.hid.add(lyKey(a)))); LY.keep = true; edPaint(); LY.keep = false; }
/** What the menu offers for one or several rows, and for an area on the page itself. */
function lyItems(sel) {
  const one = sel.length === 1 ? sel[0] : null, free = sel.filter((a) => !a.final), a = sel[0], rows = lyRows(), n = zones(a.kind).length, sort = one && ED_ORDERED.includes(a.kind) && !a.final && n > 1, notes = sel.every((x) => x.id), rec = sel.every((x) => x.kind === "recolor");
  return [
    ...(one && lyCanEdit(a) ? [{ label: a.id && !(ED.notes.find((q) => q.id === a.id) || {}).text ? t("Add note") : t("Edit"), key: "⏎", run: () => lyEdit(a) }] : []),
    ...(free.some((x) => LY_COPY.includes(x.kind)) ? [{ label: t("Duplicate"), key: "D", run: () => lyCopy(sel) }] : []),
    ...(notes ? [{ label: t("Colour"), sub: ED_COLOURS.map((c) => ({ label: cap(COLOURNAME()[c]), on: sel.every((x) => x.colour === c), run: () => lyOnce(async () => { for (const x of sel) await edRecolourNote(x, c); }) })) }] : []),
    ...(rec ? [{ label: t("Colour"), sub: RC_COLOURS.map((c) => ({ label: c, icon: `<svg viewBox="0 0 24 24" width="14" height="14"><circle cx="12" cy="12" r="9" fill="${c}"/></svg>`, on: sel.every((x) => x.color === c), run: () => lyOnce(async () => { for (const x of sel) await edSwap("recolor", x.i, { rect: x.rect, ...rcExtra(x), color: c }, { rect: x.rect, ...rcExtra(x) }); }) })) }] : []),
    ...(sort ? ["-", { label: t("Bring to front"), off: a.i >= n - 1, run: () => lyTo(a, n - 1) }, { label: t("Bring forward"), off: a.i >= n - 1, run: () => lyTo(a, a.i + 1) }, { label: t("Send back"), off: a.i <= 0, run: () => lyTo(a, a.i - 1) }, { label: t("Send to back"), off: a.i <= 0, run: () => lyTo(a, 0) }, "-"] : []),
    ...(sel.some(lyEye) ? [{ label: t("Show or hide"), run: () => lyHide(sel.filter(lyEye)) }] : []),
    ...(one && rows.filter((x) => x.kind === a.kind).length > 1 ? [{ label: t("Select all of this kind"), run: () => lySelect(rows.filter((x) => x.kind === a.kind).map(lyKey), lyKey(a)) }] : []),
    ...(one && a.kind === "redact" ? [{ label: t("Black out for good …"), off: !!a.final, run: () => finalBurn(ED.p.pos) }] : []),
    { label: t("Delete"), key: "Del", bad: true, off: !free.length, why: free.length ? "" : t("Blacked out for good"), run: () => lyDelete(sel) }, "-"];
}
const lyBox = () => `<section class="ed-ly" aria-label="${esc(t("Changes on this page"))}"><div class="ly-h"><b>${esc(t("Changes on this page"))}</b><span id="edLyN" aria-live="polite"></span></div>
  <div class="ed-list" id="edList" role="listbox" tabindex="0" aria-multiselectable="true" aria-label="${esc(t("Changes on this page"))}"></div>
  <div class="ly-bar hidden" id="edLyBar">${[["pen", t("Edit"), "⏎"], ["copy", t("Duplicate"), "D"], ["up", t("Bring forward"), ""], ["down", t("Send back"), ""], ["del", t("Delete"), "Del"]].map(([k, n, key]) => `<button type="button" class="b ic sm" data-ly="${k}" title="${esc(n)}${key ? ` (${key})` : ""}" aria-label="${esc(n)}">${k === "del" ? ico("trash") : edIcon(k)}</button>`).join("")}</div></section>`;
function lyWire() {
  const box = $("#edList"), rowOf = (e) => e.target.closest(".ed-item"), byKey = (k) => lyRows().find((a) => lyKey(a) === k);
  LY.pick = new Set(); LY.edit = "";
  box.onclick = (e) => {
    const row = rowOf(e); if (!row || e.target.closest(".ly-in,.ly-c")) return; const k = row.dataset.k;
    if (e.target.closest("[data-eye]")) { const sel = LY.pick.has(k) ? lyPicked() : [byKey(k)]; return lyHide(sel.filter(lyEye)); }
    if (e.shiftKey && LY.from) { const ks = lyRows().map(lyKey), a = ks.indexOf(LY.from), b = ks.indexOf(k), from = LY.from; if (a >= 0) { lySelect(ks.slice(Math.min(a, b), Math.max(a, b) + 1), k); LY.from = from; return; } }
    if (e.ctrlKey || e.metaKey) { const s = new Set(LY.pick); s.has(k) ? s.delete(k) : s.add(k); return lySelect(s, k); }
    lySelect([k], k);
  };
  box.ondblclick = (e) => { const row = rowOf(e); if (row && !e.target.closest("[data-eye],.ly-in")) lyEdit(byKey(row.dataset.k)); };
  box.ondragstart = (e) => { const row = rowOf(e), a = row && byKey(row.dataset.k); if (!a) return; LY.drag = a; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", a.name); };
  const clear = () => box.querySelectorAll(".over").forEach((x) => x.classList.remove("over", "under"));
  const goal = (e) => { const row = rowOf(e), a = row && byKey(row.dataset.k); if (!a || !LY.drag || a.kind !== LY.drag.kind || a.final) return null; const r = row.getBoundingClientRect(); return { row, a, under: e.clientY > r.top + r.height / 2 }; };
  box.ondragover = (e) => { const g = goal(e); clear(); if (!g) return; e.preventDefault(); g.row.classList.add("over"); g.row.classList.toggle("under", g.under); };
  box.ondragleave = clear; box.ondragend = () => { LY.drag = null; clear(); };
  box.ondrop = (e) => { const g = goal(e), a = LY.drag; clear(); LY.drag = null; if (!g) return; e.preventDefault(); let to = g.a.i + (g.under ? 0 : 1); if (to > a.i) to--; lyTo(a, to); };      // the list runs from the top down, the numbers from the bottom up
  $("#edLyBar").onclick = (e) => { const b = e.target.closest("[data-ly]"); if (b) lyDo(b.dataset.ly); };
}
function lyDo(what) {
  const sel = lyPicked(); if (!sel.length) return;
  if (what === "del") lyDelete(sel); else if (what === "copy") lyCopy(sel); else if (what === "pen") lyEdit(sel[0]); else if (what === "up" || what === "down") lyTo(sel[0], sel[0].i + (what === "up" ? 1 : -1));
}
/** The keys while the list has the focus (asked by the editor before its own): true when the key was for the list. */
function lyKeys(e) {
  if (!document.activeElement || !document.activeElement.closest(".ed-ly") || document.activeElement.matches("input")) return false;
  const rows = lyRows(), ks = rows.map(lyKey), at = ks.indexOf(LY.from), step = { ArrowUp: -1, ArrowDown: 1 }[e.key], cmd = e.ctrlKey || e.metaKey; let done = true;
  if (cmd && e.key.toLowerCase() === "a") lySelect(ks, ks[0]);
  else if (cmd || e.altKey) return false;
  else if ((step || e.key === "Home" || e.key === "End") && ks.length) { const to = e.key === "Home" ? 0 : e.key === "End" ? ks.length - 1 : at < 0 || !LY.pick.size ? (step > 0 ? 0 : ks.length - 1) : Math.max(0, Math.min(ks.length - 1, at + step)); lySelect(e.shiftKey ? [...LY.pick, ks[to]] : [ks[to]], ks[to]); }
  else if ((e.key === "Enter" || e.key === "F2") && document.activeElement.id === "edList" && LY.pick.size) { const s = lyPicked(rows); if (s.length === 1) lyEdit(s[0]); }
  else if ((e.key === "Delete" || e.key === "Backspace") && LY.pick.size) lyDo("del");
  else if (e.key.toLowerCase() === "d" && LY.pick.size) lyDo("copy");
  else if (e.key === "Escape" && LY.pick.size) { LY.pick = new Set(); ED.sel = null; ED.multi = null; edPaint(); }
  else done = false;
  if (done) { e.preventDefault(); const l = $("#edList"); if (l && !LY.edit) l.focus({ preventScroll: true }); }
  return done;
}
onMenu("#edList .ed-item", (n) => {
  const k = n.dataset.k; if (!LY.pick.has(k)) lySelect([k], k);
  const sel = lyPicked(); if (!sel.length) return null;
  return { title: sel.length > 1 ? t("{n} selected", { n: sel.length }) : sel[0].name.length > 40 ? sel[0].name.slice(0, 39) + "…" : sel[0].name, items: [...lyItems(sel), { label: t("Undo the last change"), key: "Ctrl Z", off: !ED.undo.length, run: edUndo }] };
});
