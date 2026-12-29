"use strict";
// What is still open: over all books (the view "To do"), for the book just opened (a pinned notice), and for the export
// (which changes are not in the files yet).

const CHANGE = () => ({ added: t("new pages"), removed: t("pages taken out"), moved: t("order of the pages"), redact: t("blacked out"), erase: t("erased areas"),
  crop: t("cropped"), picture: t("picture areas"), mode: t("page mode"), ptype: t("page type"), label: t("page number"), stitch: t("stitched"), stitch_into: t("stitched"),
  order: t("reading order"), doc_start: t("start of a document"), cover_side: t("front or back cover"), meta: t("book data"), settings: t("output settings"),
  recolor: t("areas in another colour"), spots: t("spots painted over"), retype: t("words set into the picture"), turn: t("page turned"), tilt: t("page turned"), corners: t("corners of the page"),
  bright: t("brightness and contrast"), contrast: t("brightness and contrast"), blackpt: t("brightness and contrast"), shot: t("another picture of the page"), doc_name: t("data of a document"), doc_type: t("data of a document"),
  text: t("corrected words"), ocr: t("Text recognition"), toc: t("table of contents"), notes: t("notes") });

/** "84-85, 156" */
function ranges(numbers) {
  const out = [];
  numbers.forEach((n) => { const last = out[out.length - 1]; if (last && n === last[1] + 1) last[1] = n; else out.push([n, n]); });
  return out.map(([a, b]) => (a === b ? String(a) : `${a}-${b}`)).join(", ");
}
/** Several settings with one name (brightness, contrast, black point) are one line. */
function sameName(changes) {
  const by = new Map();
  for (const c of changes) { const n = CHANGE()[c.kind] || c.kind, old = by.get(n); by.set(n, old ? { ...old, positions: [...new Set([...old.positions, ...c.positions])].sort((a, b) => a - b) } : c); }
  return [...by.values()];
}
const changeLines = (changes) => sameName(changes).map((c) => `${CHANGE()[c.kind] || c.kind}${c.positions.length ? " (" + t("positions {n}", { n: ranges(c.positions) }) + ")" : ""}`);
function todoText(item) {
  return item.kind === "missing" ? t("Still to scan while the book is here: pages {n}", { n: ranges(item.numbers) }) + (item.numbers.length >= 20 ? " - " + t("a long gap is often a misread page number: try Check and repair") : "")
    : item.kind === "unfinished" ? t("The book is not finished: page {a} of {b}", { a: item.last, b: item.of })
    : item.kind === "unplaced" ? t("{n} captures wait for their place", { n: item.count })
    : item.kind === "quality" ? t("{n} captures have serious findings", { n: item.count })
    : item.kind === "retake" ? t("{n} pages are marked for a retake", { n: item.count })
    : t("The exported files are behind: {what}", { what: changeLines(item.changes).join(" · ") });
}
const TODO_VIEW = { missing: "scan", unfinished: "scan", unplaced: "scan", quality: "issues", retake: "pages", export: "export" };

async function viewTodo() {
  const all = S.view === "overview";                           // "Open in all books" (Queue) or "Still open" in the open book (Book)
  const v = $(all ? "#v-overview" : "#v-todo");
  if (!all && !S.project) { v.innerHTML = `<div class="card empty">${esc(t("Choose a project first"))}</div>`; return; }
  if (!v.dataset.html) v.innerHTML = `<div class="card"><span class="spin"></span></div>`;
  let books = await api("todos").catch(() => []);
  if (!all) books = books.filter((b) => b.project === S.project);
  const behind = books.filter((b) => b.items.some((i) => i.kind === "export"));
  setHtml(v, `<h2>${esc(all ? t("Open in all books") : t("Still open"))}</h2>` + (all && behind.length > 1 ? `<div class="row" style="margin-bottom:10px"><button class="b pri" data-allex="1">${esc(t("Export all {n} books that are behind", { n: behind.length }))}</button><span class="hint">${esc(t("One after the other; you can leave the computer to it."))}</span></div>` : "") + (books.length ? books.map((b) => `<div class="card" style="margin-bottom:12px"><div class="row"><b class="sp">${esc(b.title)}</b>${dueChip(b.return_by)}<button class="b" data-hand="${esc(b.project)}">${esc(t("Before the book goes back"))}</button></div>
    ${b.items.map((i) => `<div class="row todo ${i.level}"><i class="nicon" aria-hidden="true"></i><span class="sp">${esc(todoText(i))}</span><button class="b" data-book="${esc(b.project)}" data-go="${TODO_VIEW[i.kind]}">${esc(t("Show"))}</button></div>${(i.findings || []).map((x) => findingRow(b.project, x)).join("")}`).join("")}</div>`).join("")
    : `<div class="card empty">${esc((all ? t("Nothing is open: every book is complete and its files are up to date.") : t("Nothing is open in this book: it is complete and its files are up to date.")))}</div>`));
  v.onclick = async (e) => {
    if (e.target.closest("[data-allex]")) {                 // the queue runs one job at a time
      for (const b of behind) await api(`projects/${encodeURIComponent(b.project)}/jobs`, "POST", { kind: "export" }).catch(() => {});
      return toast(t("Started"), "ok");
    }
    const act = e.target.closest("[data-fix]"); if (act) return settle(act.closest(".finding"), act.dataset.fix);
    const h = e.target.closest("[data-hand]") || (e.target.closest("[data-due]") && e.target.closest(".row").querySelector("[data-hand]")); if (h) return showHandover(h.dataset.hand); const b = e.target.closest("[data-go]"); if (!b) return; setProject(b.dataset.book); await refreshInfo(); go(b.dataset.go); };
  pickFinding(v.querySelector(".finding.kf") || v.querySelector(".finding"));
}

// ---------------------------------------------------------------- settle a finding right in the list
function findingRow(book, x) {
  const msg = issueText(x), where = x.label ? pageName(x.label) : t("Position {n}", { n: x.pos });
  return `<div class="finding" tabindex="0" data-book="${esc(book)}" data-pos="${x.pos}" data-scan="${x.scan}">
    <img loading="lazy" alt="" src="/api/projects/${encodeURIComponent(book)}/images/thumb/${x.scan}">
    <div class="sp"><b>${esc(where)}</b><div>${esc(msg.message)}</div><div class="hint">${esc(msg.action)}</div></div>
    <div class="acts"><button class="b" data-fix="look">${esc(t("Look"))} <kbd>Enter</kbd></button><button class="b" data-fix="retake">${esc(t("Retake"))} <kbd>R</kbd></button><button class="b" data-fix="fine">${esc(t("It is fine"))} <kbd>O</kbd></button></div></div>`;
}
function pickFinding(row) {
  if (!row) return;
  document.querySelectorAll(".finding.kf").forEach((x) => x.classList.remove("kf"));
  row.classList.add("kf"); row.focus({ preventScroll: true }); row.scrollIntoView({ block: "nearest" });
}
/** look: the page window (erase, crop, compare); retake: the scan view set up to replace it; fine: put away. */
async function settle(row, what) {
  const book = row.dataset.book, pos = Number(row.dataset.pos), scan = Number(row.dataset.scan);
  if (what === "fine") {
    const next = row.nextElementSibling && row.nextElementSibling.classList.contains("finding") ? row.nextElementSibling : row.previousElementSibling;
    await api(`projects/${encodeURIComponent(book)}/advice/scan/dismiss`, "POST", { scan });
    row.remove(); countOpen.at = 0; countOpen();
    if (next && next.classList.contains("finding")) pickFinding(next); else viewTodo();
    return;
  }
  setProject(book); await refreshInfo();
  if (what === "retake") { go("scan"); setTimeout(() => retake(pos), 200); return; }
  S.pages = await api(P("pages")); S.issues = S.issues || [];
  const pg = S.pages[pos - 1]; if (pg) pageDetail(pg);
}
document.addEventListener("keydown", (e) => {
  if ((S.view !== "todo" && S.view !== "overview") || !$("#modal").classList.contains("hidden") || e.ctrlKey || e.metaKey || e.altKey) return;
  const rows = [...document.querySelectorAll(".finding")], at = rows.findIndex((x) => x.classList.contains("kf"));
  if (!rows.length || (e.target.closest && e.target.closest("button") && e.key === "Enter")) return;
  const k = e.key.toLowerCase();
  if (k === "arrowdown" || k === "arrowup") { e.preventDefault(); pickFinding(rows[Math.max(0, Math.min(rows.length - 1, at + (k === "arrowdown" ? 1 : -1)))]); }
  else if (at >= 0 && (k === "enter" || k === "r" || k === "o")) { e.preventDefault(); settle(rows[at], k === "enter" ? "look" : k === "r" ? "retake" : "fine"); }
});

/** The number beside "To do": books with something that cannot wait (asked at most every half minute). */
async function countOpen() {
  const paint = () => document.querySelectorAll(".todoBadge").forEach((x) => { x.textContent = countOpen.n || ""; x.classList.toggle("hidden", !countOpen.n); });
  if (Date.now() - (countOpen.at || 0) > 30000) {
    countOpen.at = Date.now();
    const books = await api("todos").catch(() => []);
    countOpen.n = books.filter((b) => b.items.some((i) => i.level === "bad")).length;
    countOpen.book = books;
  }
  paint();
  const mine = (countOpen.book || []).find((b) => b.project === S.project), nm = mine ? mine.items.filter((i) => i.level === "bad").length : 0;
  document.querySelectorAll(".bookTodoBadge").forEach((x) => { x.textContent = nm || ""; x.classList.toggle("hidden", !nm); });
}

/** The pages that must be scanned before the book goes back: one note that follows the book (see liveNote), gone when they are in. */
function tellOpen() {
  const info = S.info; if (!info) return;
  const first = (info.todo || []).find((i) => i.kind === "missing" || i.kind === "unfinished");
  document.querySelectorAll(".exportBadge").forEach((x) => x.classList.toggle("hidden", !(info.stale || []).length));
  renewSoon(0);
  liveNote("todo:" + S.project, first ? todoText(first) : "", "warn", first ? { label: t("Show"), fn: () => go("scan") } : null);
}

/** The card on top of the export view. */
/** The buttons that renew what is out of date: everything, or only the PDFs, or only the text files. */
function renewButtons(by) {
  const pdf = (by.pdf || []).length > 0, text = (by.text || []).length > 0;
  if (!pdf && !text) return "";
  const one = pdf !== text;                                         // only one group is behind: that one is the quick way
  return `<div class="row renew">${one ? `<button class="b pri" data-renew="${pdf ? "pdf" : "text"}">${esc(pdf ? t("Renew the PDFs only") : t("Renew full text, contents and EPUB only"))}</button>` : ""}
    <button class="b ${one ? "" : "pri"}" data-renew="pdf,text">${esc(one ? t("Renew everything") : t("Renew all files"))}</button></div>`;
}
function staleCard(info) {
  const c = info.stale || [];
  if (!c.length) return "";
  const by = info.stale_by || {}, behind = ["pdf", "text"].filter((g) => (by[g] || []).length).map((g) => (g === "pdf" ? t("PDFs") : t("text files")));
  return `<div class="card stale" role="status"><span class="redo" aria-hidden="true">↻</span><div><b>${esc(t("A new export is needed"))}${behind.length ? ": " + esc(behind.join(" + ")) : ""}</b>
    <div class="hint">${esc(t("These changes are not in the files yet:"))}</div><ul>${changeLines(c).map((l) => `<li>${esc(l)}</li>`).join("")}</ul>${renewButtons(by)}</div></div>`;
}
document.addEventListener("click", async (e) => {                   // start an export of just these groups
  const b = e.target.closest("[data-renew]"); if (!b || !need()) return;
  b.disabled = true;
  try { await api(P("jobs"), "POST", { kind: "export", only: b.dataset.renew.split(","), ...(b.dataset.check ? { check: true } : {}) }); if (b.dataset.stay) renewStarted(); else if (S.view !== "export") go("export"); } catch (err) { toast(tsrv(err.message), "bad"); b.disabled = false; }
});

// ---------------------------------------------------------------- before the book goes back
const HANDOVER = () => ({
  complete: (i) => (i.ok ? t("No pages are missing") : [t("Pages missing: {n}", { n: ranges(i.numbers) }), i.binned.length ? t("In the bin, no new scan needed: {n}", { n: ranges(i.binned) }) : ""].filter(Boolean).join(" · ")),
  end: (i) => (i.ok ? t("The end of the book is there") : t("The end is missing: page {a} of {b}", { a: i.last, b: i.of })),
  front_cover: () => t("Front cover"), back_cover: () => t("Back cover"), spine: () => t("Spine"),
  imprint: () => t("Page with ISBN or copyright line"),
  placed: (i) => (i.ok ? t("Every capture has its place") : t("{n} captures wait for their place", { n: i.count })),
  retakes: (i) => (i.ok ? t("No retakes left") : t("{n} pages are marked for a retake", { n: i.count })),
  findings: (i) => (i.ok ? t("No serious findings left") : t("{n} captures have serious findings", { n: i.count })),
  exported: (i) => (i.ok ? t("The exported files are current") : t("Not exported yet, or changed since")),
});
/** How many days are left until the book goes back ("2027-01-31"), and how that is said. */
const dueDays = (day) => Math.round((new Date(day + "T12:00") - new Date(new Date().setHours(12, 0, 0, 0))) / 864e5);
function dueText(day) { const n = dueDays(day); return n < 0 ? t("Should be back since {d}", { d: dueDate(day) }) : n === 0 ? t("Goes back today") : n === 1 ? t("Goes back tomorrow") : t("Goes back in {n} days", { n }); }
const dueDate = (day) => new Date(day + "T12:00").toLocaleDateString(LANG, { day: "numeric", month: "short", year: "numeric" });
const dueTone = (day) => (dueDays(day) <= 1 ? "bad" : dueDays(day) <= 7 ? "warn" : "ok");
const dueChip = (day) => (day ? `<button type="button" class="chip due ${dueTone(day)}" data-due title="${esc(dueDate(day))}">${esc(dueText(day))}</button>` : "");

/** What can be done about a line that is still open: the way straight there. */
const HANDFIX = () => ({
  complete: (i) => [i.numbers.length ? ["fill", t("Scan the missing pages")] : null, i.binned.length ? ["bin", t("Take out")] : null],
  end: () => [["scan", t("Continue scanning")]], front_cover: () => [["cover", t("Scan")]], back_cover: () => [["cover", t("Scan")]], spine: () => [["spine", t("Scan")]],
  placed: () => [["scan", t("Show")]], retakes: () => [["retakes", t("Show")]], exported: () => [["export", t("Export")]],
});
async function handFix(name, what) {
  if (S.scan.running && ["fill", "cover", "spine"].includes(what)) return toast(t("Stop the scan first, then add the missing pages"), "bad");
  closeModal(); if (name !== S.project) setProject(name); await refreshInfo();
  if (what === "fill") return startFill();
  if (what === "bin") return showBinned();
  if (what === "retakes") { S.wantFilter = "retake"; return go("pages"); }
  if (what === "cover" || what === "spine") { S.nextKind = what; S.place = "append"; }
  go(what === "export" ? "export" : "scan");
}
/** What is still open as plain lines, for a slip of paper or a message. */
const handText = (title, list) => [title, ...list.filter((i) => !i.ok).flatMap((i) => [`- ${HANDOVER()[i.key](i)}`, ...(i.findings || []).map((x) => `  - ${x.label ? pageName(x.label) : t("Position {n}", { n: x.pos })}: ${issueText(x).message}`)])].join("\n");
async function showHandover(name) {
  const [list, info] = await Promise.all([api(`projects/${encodeURIComponent(name)}/handover`), api(`projects/${encodeURIComponent(name)}`)]), day = info.settings.return_by || "", part = info.settings.scan_range || "";
  const open_ = list.filter((i) => !i.ok && i.must).length;
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Before the book goes back"))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <p class="handsay ${open_ ? "badc" : "okc"}">${esc(open_ === 1 ? t("Not yet: one thing needs the book") : open_ ? t("Not yet: {n} things need the book", { n: open_ }) : t("You can give the book back"))}</p>
    <div class="row handplan"><label>${esc(t("Goes back on"))}<input type="date" id="hoDay" value="${esc(day)}"></label>${day ? dueChip(day) : ""}
      <label title="${esc(t("Pages outside are never reported as missing"))}">${esc(t("Only these pages"))}<input id="hoPart" size="14" value="${esc(part)}" placeholder="${esc(t("whole book"))}"></label><span class="sp"></span>
      ${list.some((i) => !i.ok) ? `<button type="button" class="b" id="hoCopy">${esc(t("Copy the list"))}</button>` : ""}</div>
    ${list.map((i) => `<div class="row todo ${i.ok ? "ok" : i.must ? "bad" : "warn"}"><i class="nicon" aria-hidden="true"></i><span class="sp">${esc(HANDOVER()[i.key](i))}</span>${!i.ok && !i.must ? `<span class="hint">${esc(t("can wait"))}</span>` : ""}${i.ok || !HANDFIX()[i.key] ? "" : HANDFIX()[i.key](i).filter(Boolean).map(([k, label]) => `<button type="button" class="b sm" data-hfix="${k}">${esc(label)}</button>`).join("")}</div>${(i.findings || []).map((x) => findingRow(name, x)).join("")}`).join("")}`);
  const day_ = $("#hoDay");
  const keep = async (settings) => { try { await api(`projects/${encodeURIComponent(name)}`, "PATCH", { settings }); } catch { return; /* the message is shown */ } if (name === S.project) refreshInfo().then(refreshGaps); if (S.view === "home") viewHome(); countOpen.at = 0; countOpen(); if (day_.isConnected && !$("#modal").classList.contains("hidden")) showHandover(name); };
  $("#hoDay").onchange = (e) => { if (!e.target.value || e.target.value >= "2000") keep({ return_by: e.target.value }); };
  $("#hoPart").onchange = (e) => keep({ scan_range: e.target.value.trim() });
  if ($("#hoCopy")) $("#hoCopy").onclick = () => copyText(handText(info.title || niceName(name), list));
  $("#modalBody").querySelectorAll("[data-hfix]").forEach((b) => (b.onclick = () => handFix(name, b.dataset.hfix)));
  $("#modalBody").querySelectorAll("[data-fix]").forEach((b) => (b.onclick = async () => {              // each finding with its picture: look, take again, or it is fine
    const row = b.closest(".finding");
    if (b.dataset.fix === "fine") { await api(`projects/${encodeURIComponent(name)}/advice/scan/dismiss`, "POST", { scan: Number(row.dataset.scan) }); return showHandover(name); }
    closeModal(); settle(row, b.dataset.fix);
  }));
}
