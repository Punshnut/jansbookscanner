"use strict";
// "The same in the whole book": after blacking out (or for a typed name or address) the other places that read or look the same, shown beside the
// original with a tick. Text is looked for at once, a picture (stamp, sticker, sign) when asked for: that takes many times longer.
const smRubs = () => !!ED && ED.tool === "erase";          // with the eraser in hand the places are erased instead of blacked out
let SM = null;                                   // the running or last search: {book, key, r (what the server says), timer}

const smBox = () => `<details class="ed-fr hidden" id="edSm" open><summary>${esc(t("The same in the whole book"))}</summary>
  <div class="ed-frb"><div id="edSmN" aria-live="polite"></div>
    <textarea id="edSmText" rows="2" spellcheck="false" placeholder="${esc(t("Name, address or sentence (several: one per line)"))}"></textarea>
    <button class="b" id="edSmGo">${esc(t("Find in this book"))}</button></div></details>`;

function smWire() {
  const text = $("#edSmText");
  text.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) $("#edSmGo").click(); };
  $("#edSmGo").onclick = () => { if (text.value.trim()) smBegin({ text: text.value }, true).catch(() => {}); };
  smPaint();
}
/** Starts a search. For an area this has to come before it is blacked out: afterwards nobody can read it any more. */
async function smBegin(what, open = false) {
  if (SM) clearTimeout(SM.timer);
  const mine = SM = { book: S.project, key: ED && ED.p.key, open, r: null, timer: 0, rub: smRubs() };
  let r;
  try { r = await api(P("same"), "POST", what); } catch (e) { if (SM === mine) SM = null; smPaint(); throw e; }
  if (SM !== mine) return;
  mine.r = r; smPaint(); smFollow(mine);
}
/** An area that was just marked: quietly, for an area without words or drawing there is nothing to look for. */
async function smArea(rect) {
  if (SM) clearTimeout(SM.timer);
  const mine = SM = { book: S.project, key: ED.p.key, open: false, r: null, timer: 0, rub: smRubs() };
  try {
    const a = await fetch("/api/" + P("same"), { method: "POST", headers: { "X-JBS": "1", "Content-Type": "application/json" }, body: JSON.stringify({ key: ED.p.key, rect, ...(mine.rub ? { space: "render" } : {}) }) });
    if (SM !== mine) return;
    if (!a.ok) SM = null; else { mine.r = await a.json(); smFollow(mine); }
  } catch { if (SM === mine) SM = null; }
  smPaint();
}
function smFollow(mine) {
  if (mine.r.state !== "running") return smDone(mine);
  mine.timer = setTimeout(async () => {
    if (SM !== mine || S.project !== mine.book) return;
    try { mine.r = await api(P("same/" + mine.r.id)); } catch { if (SM === mine) SM = null; return smPaint(); }
    if (SM === mine) { smPaint(); smFollow(mine); }
  }, 500);
}
function smDone(mine) {
  smPaint();
  if (mine.open && smLeft().length && S.view === "edit" && $("#modal").classList.contains("hidden")) smShow();
}
const smLeft = () => (SM && SM.r ? SM.r.hits.filter((h) => !h.black) : []);
function smPaint() {
  const box = $("#edSmN"); if (!box) return;
  if (!SM || SM.book !== S.project || !SM.r || SM.rub !== smRubs()) { box.innerHTML = ""; return; }
  const r = SM.r, left = smLeft(), sure = left.filter((h) => h.sure).length;
  if (r.state === "running") { box.innerHTML = `<div class="hint">${esc(t("Looking through the book …"))} ${r.done}/${r.total}</div><div class="bar"><i style="width:${Math.round((100 * r.done) / Math.max(1, r.total))}%"></i></div>`; return; }
  const say = r.state === "failed" ? t("The search did not work: try it again") : !left.length ? r.words || r.pictures ? t("Nothing else like it in the book") : "" : [sure ? t("The same: {n}", { n: sure }) : "", left.length - sure ? t("Similar: {n}", { n: left.length - sure }) : ""].filter(Boolean).join(", ");
  box.innerHTML = `${say ? `<div class="sm-say">${esc(say)}</div>` : ""}${r.unread ? `<div class="hint">${esc(t("Pages without text yet, not looked through: {n}", { n: r.unread }))}</div>` : ""}
    <div class="row">${left.length ? `<button class="b pri" id="edSmShow">${esc(t("Compare"))}</button>` : ""}${r.picture && !r.pictures ? `<button class="b" id="edSmPic" title="${esc(t("Stamps, stickers, signs: takes up to a minute"))}">${edIcon("picture")} ${esc(t("Find the picture too"))}</button>` : ""}</div>`;
  if ($("#edSmShow")) $("#edSmShow").onclick = smShow;
  if ($("#edSmPic")) $("#edSmPic").onclick = async () => { const mine = SM; try { mine.r = await api(P(`same/${mine.r.id}/look`), "POST", {}); mine.open = true; smPaint(); smFollow(mine); } catch { /* the message is shown */ } };
}
/** The comparing window: the original on top, below it the places in groups; what is the same is ticked, what is only similar is not. */
function smShow() {
  const mine = SM, r = mine.r, left = smLeft(), src = (n) => `/api/${P(`same/${r.id}/picture`)}${n === null ? "" : "?n=" + n}`;
  const page = (h) => t("Page {n}", { n: h.pos }) + (h.label ? " " + t("(printed {l})", { l: h.label }) : "");
  const card = (h) => `<label class="sm-hit"><img loading="lazy" alt="" src="${src(h.n)}"><span><input type="checkbox" data-sm="${h.n}" ${h.sure ? "checked" : ""}> ${esc(page(h))}<b class="sp"></b><button class="b ic sm" type="button" data-smgo="${h.pos}" title="${esc(t("Open this page"))}" aria-label="${esc(t("Open this page"))}">›</button></span></label>`;
  const group = (name, list, shut) => list.length ? `<details class="sm-group" ${shut ? "" : "open"}><summary><b>${esc(name)}</b> <span class="chip">${list.length}</span> <button class="b sm" type="button" data-small>${esc(t("All"))}</button><button class="b sm" type="button" data-smnone>${esc(t("None"))}</button></summary><div class="sm-grid">${list.map(card).join("")}</div></details>` : "";
  const same = left.filter((h) => h.sure), like = left.filter((h) => !h.sure && h.how !== "part"), part = left.filter((h) => h.how === "part" && !h.sure);
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("The same in the whole book"))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <div class="sm-from">${r.area ? `<img alt="" src="${src(null)}">` : ""}${r.text ? `<q>${esc(r.text)}</q>` : ""}</div>
    ${group(t("The same"), same, false)}${group(t("Similar: please look"), like, false)}${group(t("Only a single line of it"), part, true)}
    <div class="sm-foot row"><span class="hint">${esc(mine.rub ? t("What is ticked is erased in the finished pages. It can be taken back.") : t("What is ticked is blacked out at once, in every file. It can be taken back."))}</span><span class="sp"></span><button class="b" onclick="closeModal()">${esc(t("Cancel"))}</button><button class="b pri" id="smGo"></button></div>`);
  const ticks = () => [...document.querySelectorAll("#modalBody [data-sm]")], on = () => ticks().filter((x) => x.checked).map((x) => +x.dataset.sm);
  const count = () => { const n = on().length; $("#smGo").textContent = mine.rub ? t("Erase: {n}", { n }) : t("Black out: {n}", { n }); $("#smGo").disabled = !n; };
  ticks().forEach((x) => (x.onchange = count)); count();
  document.querySelectorAll("#modalBody [data-smgo]").forEach((b) => (b.onclick = (e) => { e.preventDefault(); const p = S.pages[+b.dataset.smgo - 1]; closeModal(); if (p) { edLeave(); openEditor(p); } }));
  document.querySelectorAll("#modalBody [data-small],#modalBody [data-smnone]").forEach((b) => (b.onclick = (e) => { e.preventDefault(); b.closest("details").querySelectorAll("[data-sm]").forEach((x) => (x.checked = b.hasAttribute("data-small"))); count(); }));
  $("#smGo").onclick = async () => {
    const n = on(); $("#smGo").disabled = true;
    let done; try { done = await api(P(`same/${r.id}/apply`), "POST", mine.rub ? { n, as: "erase" } : { n }); } catch { return count(); }
    closeModal();
    const again = async () => { mine.r = await api(P("same/" + r.id)); await smFresh(mine); };
    await again().catch(() => {});
    toast(mine.rub ? t("Erased: {n} (pages: {m})", { n: done.places, m: done.pages }) : t("Blacked out: {n} (pages: {m})", { n: done.places, m: done.pages }), "ok", { label: t("Undo"), fn: async () => { await api(P(`same/${r.id}/undo`), "POST", {}); await again(); } });
  };
}
/** The open page and the strip show at once what is black now; the pages are made anew when the editor is left. */
async function smFresh(mine) {
  if (S.project !== mine.book) return;
  S.pages = await api(P("pages"));
  if (mine.rub) { const own = ED && S.pages.find((x) => x.key === ED.p.key); if (own) { ED.p = own; edPaint(); } smPaint(); return; }
  if (!ED || S.view !== "edit") { api(P("jobs"), "POST", { kind: "process" }).catch(() => {}); return; }
  const now = S.pages.find((x) => x.key === ED.p.key); if (now) ED.p = now;
  ED.redacted = true; ED.rev = Date.now(); edPaint(); smPaint();
}
