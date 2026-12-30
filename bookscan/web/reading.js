"use strict";
// Bookmarks and marked words in the reader: kept with the book, the same ones the Companion on the phone shows. The ribbon at the top of a page marks the page,
// selected words get a colour from the little bar beside the selection; a click on marked words opens the same bar with a note.

const RM = { bar: null, id: "", colour: localStorage.getItem("readColour") || "yellow", pick: null };
ICONS.ribbon = '<path d="M7 4h10v16l-5-4-5 4z"/>';
const rmOf = (key, kind) => (READ.marks || []).filter((m) => m.key === key && (!kind || m.kind === kind));

/** Tells the server and shows the new list. */
async function rmDo(body) { const r = await api(P("reading"), "POST", body); rmGot(r.marks); return r.id; }
function rmGot(marks) {
  if (!marks || JSON.stringify(marks) === JSON.stringify(READ.marks)) return;
  READ.marks = marks; document.querySelectorAll("#rBook .sheet").forEach(rmDraw); rmCount();
}
function rmCount() { const b = $("#rMarks"); if (b) b.classList.toggle("has", !!(READ.marks || []).length); }
/** The ribbon and the coloured words of one sheet. */
function rmDraw(sheet) {
  const pg = READ.pages.find((p) => p.key === sheet.dataset.key), on = pg && rmOf(pg.key, "page")[0]; if (!pg) return;
  sheet.querySelectorAll(".rmark").forEach((x) => x.remove());
  let b = sheet.querySelector(".ribbon");
  if (!b) { b = el(`<button type="button" class="ribbon"></button>`); b.onclick = () => rmPage(pg.key); sheet.append(b); }
  const say = on ? t("Remove the bookmark") : t("Bookmark this page");
  b.classList.toggle("on", !!on); b.setAttribute("aria-pressed", !!on); b.setAttribute("aria-label", say); b.title = say + " (B)";
  const layer = sheet.querySelector(".words");
  for (const m of rmOf(pg.key, "text")) for (const x of m.boxes || []) {
    const [a0, b0, a1, b1] = onScreen(sheet.dataset.flat ? null : pg.geo, ...x);
    layer.before(el(`<i class="rmark ${esc(m.color)} ${m.note ? "noted" : ""}" data-id="${esc(m.id)}" style="left:${a0 * 100}%;top:${b0 * 100}%;width:${(a1 - a0) * 100}%;height:${(b1 - b0) * 100}%"></i>`));
  }
}
async function rmPage(key) {
  const had = rmOf(key, "page")[0];
  if (had) rmRemove(had); else await rmDo({ action: "add", kind: "page", key });
}
async function rmRemove(m) {
  rmClose(true); await rmDo({ action: "remove", id: m.id });
  toast(m.kind === "page" ? t("Bookmark removed") : t("Mark removed"), "", { label: t("Undo"), fn: () => rmDo({ action: "restore", id: m.id }) });
}
/** The words that are selected on one page: {key, from, to} by their numbers. */
function rmPicked() {
  const sel = getSelection(); if (!sel || sel.isCollapsed || !sel.rangeCount || S.view !== "read") return null;
  const r = sel.getRangeAt(0), at = (n) => (n.nodeType === 1 ? n : n.parentElement)?.closest?.("#rBook .sheet"), sheet = at(r.startContainer) || at(r.endContainer); if (!sheet) return null;
  const all = [...sheet.querySelectorAll(".words span")].filter((s) => { if (!r.intersectsNode(s)) return false; const t1 = s.firstChild, e = document.createRange(); e.selectNodeContents(t1 || s); return r.compareBoundaryPoints(Range.END_TO_START, e) < 0 && r.compareBoundaryPoints(Range.START_TO_END, e) > 0; });
  return all.length ? { key: sheet.dataset.key, from: Number(all[0].dataset.i), to: Number(all[all.length - 1].dataset.i), box: r.getBoundingClientRect() } : null;
}
function rmBar(box, m) {
  rmClose(); RM.id = m ? m.id : "";
  RM.bar = el(`<div class="rmbar" role="toolbar" aria-label="${esc(t("Highlight"))}">${ED_COLOURS.map((c) => `<button type="button" class="sw ${c} ${m && m.color === c ? "on" : ""}" data-c="${c}" title="${esc(COLOURNAME()[c])}" aria-label="${esc(COLOURNAME()[c])}"></button>`).join("")}${m
    ? `<input maxlength="500" placeholder="${esc(t("Note on this passage"))}" aria-label="${esc(t("Note on this passage"))}" value="${esc(m.note || "")}"><button type="button" class="b ic sm" data-del="1" title="${esc(t("Delete"))}" aria-label="${esc(t("Delete"))}">${ico("trash")}</button>` : ""}</div>`);
  document.body.append(RM.bar);
  const w = RM.bar.offsetWidth, h = RM.bar.offsetHeight, y = box.bottom + 8 + h < innerHeight ? box.bottom + 8 : Math.max(8, box.top - h - 8);
  RM.bar.style.left = `${Math.min(innerWidth - w - 8, Math.max(8, box.left + box.width / 2 - w / 2))}px`; RM.bar.style.top = `${y}px`;
  RM.bar.onpointerdown = (e) => { if (e.target.tagName !== "INPUT") e.preventDefault(); };                    // the selection stays while a colour is chosen
  RM.bar.onclick = async (e) => {
    const c = e.target.closest("[data-c]"); if (e.target.closest("[data-del]")) return rmRemove(m); if (!c) return;
    RM.colour = c.dataset.c; localStorage.setItem("readColour", RM.colour);
    if (m) { await rmDo({ action: "set", id: m.id, color: RM.colour }); RM.bar && RM.bar.querySelectorAll(".sw").forEach((x) => x.classList.toggle("on", x === c)); return; }
    const p = RM.pick; if (!p) return; const id = await rmDo({ action: "add", key: p.key, from: p.from, to: p.to, color: RM.colour });
    getSelection().removeAllRanges(); const now = READ.marks.find((x) => x.id === id); if (now) rmBar(box, now);
  };
  const note = RM.bar.querySelector("input"); if (note) note.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter" || e.key === "Escape") rmClose(e.key === "Escape"); };
}
/** Closes the bar; a note that was typed is kept. */
function rmClose(drop) {
  const bar = RM.bar, m = (READ.marks || []).find((x) => x.id === RM.id), note = bar && bar.querySelector("input"); RM.bar = null; RM.id = ""; if (bar) bar.remove();
  if (!drop && m && note && note.value.trim() !== (m.note || "")) rmDo({ action: "set", id: m.id, note: note.value });
}
document.addEventListener("pointerup", (e) => {
  if (S.view !== "read" || (RM.bar && RM.bar.contains(e.target))) return;
  setTimeout(() => {
    RM.pick = rmPicked(); if (RM.pick) return rmBar(RM.pick.box);
    if (e.button || !e.target.closest || !e.target.closest("#rBook .words")) return;
    const hit = [...document.querySelectorAll("#rBook .sheet:not(.off) .rmark")].find((x) => { const r = x.getBoundingClientRect(); return e.clientX >= r.left - 2 && e.clientX <= r.right + 2 && e.clientY >= r.top - 2 && e.clientY <= r.bottom + 2; });
    if (hit) rmBar(hit.getBoundingClientRect(), READ.marks.find((m) => m.id === hit.dataset.id));
  }, 0);
});
document.addEventListener("pointerdown", (e) => { if (RM.bar && !RM.bar.contains(e.target)) rmClose(); }, true);
addEventListener("resize", () => rmClose());
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && RM.bar) return rmClose();
  if (S.view !== "read" || !/^b$/i.test(e.key) || e.ctrlKey || e.metaKey || e.altKey || /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName) || !$("#modal").classList.contains("hidden")) return;
  const under = document.querySelector("#rBook .sheet:not(.off):hover"), keys = shown().map((i) => READ.pages[i].key); e.preventDefault(); rmPage(under && keys.includes(under.dataset.key) ? under.dataset.key : keys[0]);
});
/** All of them in the order of the book; a click turns to the place. */
function openMarks() {
  const rows = READ.marks || [];
  openModal(`<div class="outline" role="dialog" aria-label="${esc(t("Bookmarks and marks"))}"><h3 style="margin:0 0 10px">${esc(t("Bookmarks and marks"))}</h3>${rows.length ? "" : `<div class="hint">${esc(t("Nothing marked yet. The ribbon at the top of a page marks the page; select words on a page to give them a colour."))}</div>`}
    <div class="ol">${rows.map((m, i) => `<div class="olrow"><button type="button" class="olgo rmgo" data-go="${i}">${m.kind === "page" ? `<span class="rmr">${ico("ribbon")}</span>` : `<i class="sw ${esc(m.color)}"></i>`}<span class="rmt"><span>${esc(m.text || t("Bookmark this page"))}</span>${m.note ? `<em>${esc(m.note)}</em>` : ""}</span><small>${esc(m.label || READ.pages.findIndex((p) => p.key === m.key) + 1)}</small></button>
      <button type="button" class="b ic sm" data-del="${i}" title="${esc(t("Delete"))}" aria-label="${esc(t("Delete"))}">${ico("trash")}</button></div>`).join("")}</div></div>`);
  $("#modalBody").classList.add("wide");
  $("#modalBody .ol").onclick = async (e) => {
    const go_ = e.target.closest("[data-go]"), del = e.target.closest("[data-del]");
    if (del) { await rmRemove(rows[Number(del.dataset.del)]); return openMarks(); }
    if (go_) { const at = READ.pages.findIndex((p) => p.key === rows[Number(go_.dataset.go)].key); closeModal(); if (at >= 0) { READ.at = at; paintRead(); scrollTo(0, 0); } }
  };
}
