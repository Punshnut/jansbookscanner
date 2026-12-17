"use strict";
// What is still open: over all books (the view "To do"), for the book just opened (a pinned notice), and for the export
// (which changes are not in the files yet).

const CHANGE = () => ({ added: t("new pages"), removed: t("pages taken out"), moved: t("order of the pages"), redact: t("blacked out"), erase: t("erased areas"),
  crop: t("cropped"), picture: t("picture areas"), mode: t("page mode"), ptype: t("page type"), label: t("page number"), stitch: t("stitched"), stitch_into: t("stitched"),
  order: t("reading order"), doc_start: t("start of a document"), cover_side: t("front or back cover"), meta: t("book data"), settings: t("output settings"),
  text: t("corrected words"), toc: t("table of contents"), notes: t("notes") });

/** "84-85, 156" */
function ranges(numbers) {
  const out = [];
  numbers.forEach((n) => { const last = out[out.length - 1]; if (last && n === last[1] + 1) last[1] = n; else out.push([n, n]); });
  return out.map(([a, b]) => (a === b ? String(a) : `${a}-${b}`)).join(", ");
}
const changeLines = (changes) => changes.map((c) => `${CHANGE()[c.kind] || c.kind}${c.positions.length ? " (" + t("positions {n}", { n: ranges(c.positions) }) + ")" : ""}`);
function todoText(item) {
  return item.kind === "missing" ? t("Still to scan while the book is here: pages {n}", { n: ranges(item.numbers) })
    : item.kind === "unfinished" ? t("The book is not finished: page {a} of {b}", { a: item.last, b: item.of })
    : item.kind === "unplaced" ? t("{n} captures wait for their place", { n: item.count })
    : item.kind === "quality" ? t("{n} captures have serious findings", { n: item.count })
    : item.kind === "retake" ? t("{n} pages are marked for a retake", { n: item.count })
    : t("The exported files are behind: {what}", { what: changeLines(item.changes).join(" · ") });
}
const TODO_VIEW = { missing: "scan", unfinished: "scan", unplaced: "scan", quality: "issues", retake: "pages", export: "export" };

async function viewTodo() {
  const v = $("#v-todo");
  if (!v.dataset.html) v.innerHTML = `<div class="card"><span class="spin"></span></div>`;
  const books = await api("todos").catch(() => []);
  setHtml(v, `<h2>${esc(t("To do"))}</h2>` + (books.length ? books.map((b) => `<div class="card" style="margin-bottom:12px"><b>${esc(b.title)}</b>
    ${b.items.map((i) => `<div class="row todo ${i.level}"><i class="nicon" aria-hidden="true"></i><span class="sp">${esc(todoText(i))}</span><button class="b" data-book="${esc(b.project)}" data-go="${TODO_VIEW[i.kind]}">${esc(t("Show"))}</button></div>`).join("")}</div>`).join("")
    : `<div class="card empty">${esc(t("Nothing is open: every book is complete and its files are up to date."))}</div>`));
  v.onclick = async (e) => { const b = e.target.closest("[data-go]"); if (!b) return; setProject(b.dataset.book); await refreshInfo(); go(b.dataset.go); };
}

/** The number beside "To do": books with something that cannot wait (asked at most every half minute). */
async function countOpen() {
  const paint = () => document.querySelectorAll(".todoBadge").forEach((x) => { x.textContent = countOpen.n || ""; x.classList.toggle("hidden", !countOpen.n); });
  if (Date.now() - (countOpen.at || 0) > 30000) {
    countOpen.at = Date.now();
    const books = await api("todos").catch(() => []);
    countOpen.n = books.filter((b) => b.items.some((i) => i.level === "bad")).length;
  }
  paint();
}

/** Once per book and visit: the pages that must be scanned before the book goes back. */
const TOLD = new Set();
function tellOpen() {
  const info = S.info; if (!info) return;
  const first = (info.todo || []).find((i) => i.kind === "missing" || i.kind === "unfinished");
  document.querySelectorAll(".exportBadge").forEach((x) => x.classList.toggle("hidden", !(info.stale || []).length));
  if (!first || TOLD.has(S.project + todoText(first))) return;
  TOLD.add(S.project + todoText(first));
  toast(todoText(first), "warn", { label: t("Show"), fn: () => go("scan") });
}

/** The card on top of the export view. */
function staleCard(info) {
  const c = info.stale || [];
  if (!c.length) return "";
  return `<div class="card stale" role="status"><span class="redo" aria-hidden="true">↻</span><div><b>${esc(t("A new export is needed"))}</b>
    <div class="hint">${esc(t("These changes are not in the files yet:"))}</div><ul>${changeLines(c).map((l) => `<li>${esc(l)}</li>`).join("")}</ul></div></div>`;
}
