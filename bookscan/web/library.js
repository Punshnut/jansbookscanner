"use strict";
// The shelves: Library (books to read) and Projects (books to work on) share one bar to search, filter, sort and group, and one way to show a book.

const LIB = Object.assign({ state: "all", place: "all", status: "all", sort: "recent", down: false, group: "none", look: "cover", size: 212 }, JSON.parse(localStorage.getItem("libView") || "{}"), { q: "" });
const libSave = () => localStorage.setItem("libView", JSON.stringify({ ...LIB, q: undefined }));
const STATUS = () => [["", t("Not set")], ["unread", t("To read")], ["reading", t("Reading")], ["read", t("Finished")]];
const LIB_STATES = () => [["all", t("All")], ["open", t("In progress")], ["never", t("Not exported yet")], ["behind", t("Export is behind")], ["current", t("Up to date")]];
const LIB_SORTS = () => [["recent", t("Recently used")], ["title", t("Title")], ["author", t("Author")], ["pages", t("Pages")], ["size", t("Size")], ["place", t("Where it is stored")], ["state", t("State")]];
const LIB_GROUPS = () => [["none", t("No grouping")], ["place", t("Where it is stored")], ["series", t("Series")], ["author", t("Author")], ["status", t("Reading status")], ["state", t("State")]];
const STATE_RANK = { empty: 0, never: 1, behind: 2, current: 3 };

// ---- where a book lies, in one or two words
const PLNAME = { by: {}, asked: 0 };
const placeWord = (folder) => PLNAME.by[folder] || folderName(folder || "");
const placeTag = (folder) => `<span class="plc" data-folder="${esc(folder || "")}" title="${esc(folder || "")}">${ico("disk")}<span>${esc(placeWord(folder))}</span></span>`;
/** The names of the disks come after the books (a sleeping disk takes its time) and are put in where they are missing. */
async function namePlaces(then) {
  if (Date.now() - PLNAME.asked > 30000) {
    PLNAME.asked = Date.now(); const list = await askQuiet("places"); if (!list) { PLNAME.asked = 0; return; }
    const twice = (f) => list.filter((x) => placeName(x) === placeName(f)).length > 1, was = JSON.stringify(PLNAME.by);
    PLNAME.by = Object.fromEntries(list.map((f) => [f.path, twice(f) ? f.path.split(/[\\/]/).filter(Boolean).pop() : placeName(f)]));
    if (then && JSON.stringify(PLNAME.by) !== was) then();
  }
  document.querySelectorAll(".plc[data-folder]").forEach((n) => (n.lastElementChild.textContent = placeWord(n.dataset.folder)));
}

// ---- filter, sort, group
function libMatch(b) {
  const s = LIB.state;
  return bookHas(b, LIB.q.trim().toLowerCase()) && (LIB.place === "all" || b._items.some((q) => q.folder === LIB.place)) && (LIB.status === "all" || (b.status || "") === LIB.status)
    && (s === "all" || (s === "open" ? b._st.state === "empty" || b._st.state === "never" || b._st.running : b._st.state === s));
}
function libOrder() {
  const name = (b) => b.title || b.name, title = (a, b) => name(a).localeCompare(name(b), undefined, { numeric: true }), word = (f) => (a, b) => f(a).localeCompare(f(b)) || title(a, b);
  const by = { recent: recentFirst, title, author: word((b) => b.author || "\uffff"), pages: (a, b) => b._pages - a._pages || title(a, b), size: (a, b) => b._size - a._size || title(a, b), place: word((b) => placeWord(b.folder)), state: (a, b) => STATE_RANK[a._st.state] - STATE_RANK[b._st.state] || title(a, b) }[LIB.sort] || recentFirst;
  return LIB.down ? (a, b) => by(b, a) : by;
}
const libGroup = (b) => ({ place: () => placeWord(b.folder), series: () => b.series || t("Without series"), author: () => b.by || b.author || "-", status: () => (STATUS().find(([id]) => id === (b.status || "")) || STATUS()[0])[1], state: () => libState(b)[1] }[LIB.group] || (() => ""))();
/** The state of a book as [kind, words]: the kind gives the colour. */
function libState(b) {
  const st = b._st;
  return st.running ? [st.queued ? "queued" : "run", st.phrase] : st.state === "empty" ? ["new", t("Nothing scanned yet")] : st.state === "never" ? ["warn", t("Not exported yet")] : st.state === "behind" ? ["warn", t("Export is behind")] : ["ok", t("Up to date")];
}

// ---- several books at once, and filters kept under a name
const PICK = { on: false, names: new Set(), last: "" };
const libViews = (list) => { if (list) localStorage.setItem("libViews", JSON.stringify(list)); return JSON.parse(localStorage.getItem("libViews") || "[]"); };
const VIEWKEYS = ["place", "state", "status", "sort", "down", "group"], viewNow = () => Object.fromEntries(VIEWKEYS.map((k) => [k, LIB[k]]));
function viewsMenu(at, change) {
  const list = libViews(), r = at.getBoundingClientRect(), same = (v) => VIEWKEYS.every((k) => v[k] === LIB[k]) && (v.q || "") === LIB.q;
  ctxMenu([...list.map((v) => ({ label: v.name, on: same(v), run: () => change({ ...Object.fromEntries(VIEWKEYS.map((k) => [k, v[k]])), q: v.q || "" }) })), ...(list.length ? ["-"] : []),
    { label: t("Save this view") + " …", run: async () => { const name = ((await askText(t("Name of the view"))) || "").trim().slice(0, 40); if (name) { libViews([...libViews().filter((v) => v.name !== name), { name, ...viewNow(), q: LIB.q }]); toast(t("Saved") + ": " + name, "ok"); } } },
    { label: t("Delete"), off: !list.length, sub: () => list.map((v) => ({ label: v.name, bad: true, run: () => libViews(libViews().filter((x) => x.name !== v.name)) })) }], r.left, r.bottom + 4, t("Saved views"));
}
const pickBar = () => `<div class="libbar lpick" role="group" aria-label="${esc(t("Mark several books"))}"><span class="lbl"><button class="b ic" data-pick="shut" title="${esc(t("Close"))}" aria-label="${esc(t("Close"))}">×</button><b id="pickN" aria-live="polite"></b><button class="b" data-pick="all">${esc(t("All"))}</button></span>
  <span class="lbr"><button class="b pri" data-pick="export">${esc(t("Create PDFs"))}</button><button class="b" data-pick="series">${esc(t("Series and tags"))}</button><button class="b" data-pick="status">${esc(t("Reading status"))}</button><button class="b" data-pick="move">${esc(t("Move…"))}</button></span></div>`;
/** The task for all marked books. True: something was changed, the shelf is read anew. */
async function pickRun(what, books, at) {
  const scans = books.flatMap((b) => b._items), job = async (list, body) => { let k = 0; for (const q of list) { try { await api(bookApi(q.name, "jobs"), "POST", body); k++; } catch { /* told by api() */ } } return k; };
  if (what === "export") { const n = await job(scans.filter((q) => q.pages), { kind: "export" }); toast(t("{n} exports are queued - see the queue", { n }), "ok"); return true; }
  if (what === "series") return askSeries(books.map((b) => b.name));
  if (what === "status") { const r = at.getBoundingClientRect(); return new Promise((done) => ctxMenu(STATUS().map(([id, label]) => ({ label, run: async () => { for (const b of books) await api(bookApi(b.name), "PATCH", { metadata: { status: id } }); done(true); } })), r.left, r.bottom + 4, t("Reading status"))); }
  const path = await pickPlace({ title: t("Move…") }); if (!path) return false;
  const go = scans.filter((q) => q.folder !== path), name = placeName((await askQuiet("places/suggest") || []).find((f) => f.path === path) || { name: path }); if (!go.length) return false;
  if (!(await askConfirm({ title: t("Move {n} books to “{name}”?", { n: go.length, name }), text: t("Every file is copied and compared, only then the original is deleted. The book can be used again when that is done."), yes: t("Move") })) || !(await knowPlace(path))) return false;
  toast(t("{n} books are being moved - see the queue", { n: await job(go, { kind: "move", to: path }) }), "ok"); return true;
}

// ---- the bar: every list says what it is about; what is narrowed down is marked
function libBar(work, books) {
  const pick = (k, label, list, off = "all") => `<select data-lib="${k}" class="${LIB[k] !== off ? "set" : ""}" aria-label="${esc(label)}" title="${esc(label)}">${list.map(([id, text]) => `<option value="${esc(id)}" ${LIB[k] === id ? "selected" : ""}>${esc(id === "all" ? `${label}: ${t("All")}` : text)}</option>`).join("")}</select>`;
  const count = {}; books.forEach((b) => new Set(b._items.map((q) => q.folder)).forEach((f) => (count[f] = (count[f] || 0) + 1)));
  const places = Object.keys(count).sort((a, b) => placeWord(a).localeCompare(placeWord(b))); if (LIB.place !== "all" && !count[LIB.place]) LIB.place = "all";
  return `<div class="libbar"><span class="lbl"><input id="shFind" type="search" value="${esc(LIB.q)}" placeholder="${esc(t("Title, author, series or tag"))}" aria-label="${esc(t("Title, author, series or tag"))}">
    ${work ? "" : `<button class="b ic" id="qGo" title="${esc(t("Search the full text of all exported books …"))}" aria-label="${esc(t("Search the full text of all exported books …"))}">${ico("find")}</button>`}
    ${pick("place", t("Where it is stored"), [["all"], ...places.map((f) => [f, `${placeWord(f)} (${count[f]})`])])}${pick("state", t("State"), LIB_STATES())}${work ? "" : pick("status", t("Reading status"), [["all"], ...STATUS()])}</span>
    <span class="lbr"><span class="hint" id="libN" aria-live="polite"></span><span class="libsort">${pick("sort", t("Sort"), LIB_SORTS(), "recent")}<button class="b ic" id="libDown" aria-pressed="${LIB.down}" title="${esc(t("Reverse order"))}" aria-label="${esc(t("Reverse order"))}">${ico(LIB.down ? "up" : "down")}</button></span>
    ${pick("group", t("Group"), LIB_GROUPS(), "none")}
    <button class="b ic" id="libViews" aria-haspopup="menu" title="${esc(t("Saved views"))}" aria-label="${esc(t("Saved views"))}">${ico("mark")}</button><button class="b ic" id="libPick" title="${esc(t("Mark several books"))}" aria-label="${esc(t("Mark several books"))}">${ico("check")}</button>
    <input type="range" id="libSize" class="${LIB.look === "list" ? "off" : ""}" min="130" max="420" step="2" value="${LIB.size}" title="${esc(t("Size of the pictures"))}" aria-label="${esc(t("Size of the pictures"))}">
    <span class="seg" id="libLook" role="group" aria-label="${esc(t("View"))}"><button data-look="cover" class="${LIB.look === "cover" ? "on" : ""}" title="${esc(t("Pictures"))}" aria-label="${esc(t("Pictures"))}">${ico("pages")}</button><button data-look="list" class="${LIB.look === "list" ? "on" : ""}" title="${esc(t("List"))}" aria-label="${esc(t("List"))}">${ico("list")}</button></span>
    ${work ? `<button class="b pri" id="npToggle" aria-expanded="false">+ ${esc(t("New project"))}</button>` : `<a class="b ic" target="_blank" href="/api/labels" title="${esc(t("Print shelf labels"))}" aria-label="${esc(t("Print shelf labels"))}">${ico("tag")}</a>`}</span></div>`;
}

// ---- one book
/** The pictures come in three widths, sharp also on a fine screen: moving the slider does not fetch them anew at every step. */
const coverWidth = () => (LIB.size * Math.min(2, devicePixelRatio || 1) <= 300 ? 360 : LIB.size * Math.min(2, devicePixelRatio || 1) <= 480 ? 520 : 900);
const libBtn = (a, icon, label, more = "") => `<button class="b ic ${more}" data-a="${a}" title="${esc(label)}" aria-label="${esc(label)}">${ico(icon)}</button>`;
function libBook(b, work) {
  const [kind, words] = libState(b), title = b.title || niceName(b.name), many = b._items.length > 1, first = b._st.state === "empty" ? "scan" : work ? "pages" : "read", due = dueOf(b), list = LIB.look === "list";
  const people = [b.by, b.year].filter(Boolean).join(", "), reading = b.status ? STATUS().find(([id]) => id === b.status)[1] : "";
  const facts = [t("{n} pages", { n: b._pages }), b._size ? fmtMB(b._size) : ""], scans = many ? `<button class="chip lscans" data-a="scans" title="${esc(t("Scans of this book"))}">${ico("camera")}${b._items.length}</button>` : "";
  const acts = `<span class="lacts">${work ? `<button class="b pri" data-a="scan">${ico("camera")}<span>${esc(t("Scan"))}</span></button>` : libBtn("read", "read", t("Read"))}${libBtn("pages", "pages", t("Pages"))}${libBtn("export", "out", t("Export"))}${work ? "" : libBtn("status", "mark", t("Reading status") + (reading ? ": " + reading : ""), b.status ? "set" : "")}${libBtn("files", "folder", t("Show in the file manager"))}${moreButton()}</span>`;
  const state = due ? dueChip(due) : `<span class="lst ${kind}" title="${esc(words)}"><i aria-hidden="true"></i><span>${esc(words)}</span></span>`, cover = `<button class="lcover" data-a="${first}" aria-label="${esc(title)}">${coverImg(b, list ? 120 : coverWidth())}</button>`;
  return `<article class="lbook ${PICK.names.has(b.name) ? "picked" : ""} ${b._items.some((q) => q.name === S.project) ? "here" : ""}" data-proj="${esc(b.name)}">${cover}` + (list
    ? `<span class="lt"><b title="${esc(title)}">${esc(title)}</b><span class="hint">${esc(people) || "&nbsp;"}</span></span>${state}${placeTag(b.folder)}<span class="num">${b._pages}</span><span class="num">${b._size ? fmtMB(b._size) : ""}</span><span class="hint ld">${esc((b._last || "").slice(0, 10))}</span><span class="lsc">${scans}</span>${acts}</article>`
    : `<span class="lt"><b title="${esc(title)}">${esc(title)}</b></span><span class="hint l1">${esc(people) || "&nbsp;"}</span><span class="hint l1">${esc(facts.filter(Boolean).join(" · "))}${scans}</span><span class="l2">${state}${placeTag(b.folder)}</span>${acts}</article>`);
}

/** The books of a disk that is not connected: pale, with the name of the disk, nothing to press. */
function awayShelf(list) {
  const q = LIB.q.trim().toLowerCase(), some = list.filter((b) => bookHas(b, q) && (LIB.place === "all" || b.folder === LIB.place) && LIB.state === "all" && (LIB.status === "all" || (b.status || "") === LIB.status)); if (!some.length) return "";
  return `<h3 class="lgroup">${esc(t("not connected"))} <span class="hint">${some.length}</span></h3><div class="lgrid away ${LIB.look}">${some.map((b) => `<article class="lbook" title="${esc(t("The disk with this book is not connected"))}: ${esc(b.folder)}"><span class="lcover"></span><span class="lt"><b>${esc(b.title || niceName(b.name))}</b>${LIB.look === "list" ? `<span class="hint">${esc(b.by || b.author || "") || "&nbsp;"}</span></span><span></span>` : `</span><span class="hint l1">${esc(b.by || b.author || "") || "&nbsp;"}</span><span class="hint l1">${esc(t("{n} pages", { n: b.pages || 0 }))}</span><span class="l2">`}${placeTag(b.folder)}${LIB.look === "list" ? `<span class="num">${b.pages || 0}</span><span class="num">${b.size_mb ? fmtMB(b.size_mb) : ""}</span>` : "</span>"}</article>`).join("")}</div>`;
}
/** A shelf in `v`: the bar and the books below it. `head` stands above the books (the form for a new project), `tools` wires what else is in the bar. */
async function shelfView(v, work, head = "", tools = null) {
  const old = $(".libbody", v), y = old ? old.scrollTop : 0, lacks = api("jobs/candidates").catch(() => []), all = await api("projects").catch(() => []);
  const quick = await Promise.race([lacks, new Promise((r) => setTimeout(() => r(null), 150))]); let books = shelfBooks(all, quick || HOME.cands || []), away = [];
  if (!$(".lpick", v)) { PICK.on = false; PICK.names.clear(); }                        // a repaint (a task has ended) keeps what is marked
  v.innerHTML = `<div class="libtop">${PICK.on ? pickBar() : libBar(work, books)}</div><div class="libbody">${head}<div id="qRes"></div><div class="libshelf"></div></div>`;
  const body = $(".libbody", v), draw = () => {
    const shown = books.filter(libMatch).sort(libOrder()), groups = new Map(); shown.forEach((b) => { const g = libGroup(b); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(b); });
    const col = (k, label, num) => `<button data-col="${k}" class="${num ? "num" : ""} ${LIB.sort === k ? "on" : ""}">${esc(label)}${LIB.sort === k ? ico(LIB.down ? "up" : "down") : ""}</button>`;
    const heads = LIB.look === "list" ? `<div class="lbook lhead"><span></span>${col("title", t("Title"))}${col("state", t("State"))}${col("place", t("Where it is stored"))}${col("pages", t("Pages"), 1)}${col("size", t("Size"), 1)}${col("recent", t("last"))}<span></span><span></span></div>` : "";
    setHtml($(".libshelf", v), shown.length ? heads + [...groups].sort(([a], [b]) => (LIB.group === "none" ? 0 : a.localeCompare(b))).map(([g, list]) => `${LIB.group === "none" ? "" : `<h3 class="lgroup">${esc(g)} <span class="hint">${list.length}</span></h3>`}<div class="lgrid ${LIB.look} ${work ? "work" : ""}">${list.map((b) => libBook(b, work)).join("")}</div>`).join("") : `<div class="empty">${esc(books.length ? t("No book matches") : t("Nothing scanned yet"))}</div>`);
    const pale = awayShelf(away); if (pale) $(".libshelf", v).insertAdjacentHTML("beforeend", pale);
    if ($("#libN", v)) $("#libN", v).textContent = t("{n} of {m} books", { n: shown.length, m: books.length });
    $(".libshelf", v).classList.toggle("picking", PICK.on); if (PICK.on) paintPick();
  };
  const cards = () => [...v.querySelectorAll(".lbook[data-proj]")], paintPick = () => {
    cards().forEach((c) => { const on = PICK.names.has(c.dataset.proj); c.classList.toggle("picked", on); c.setAttribute("aria-selected", on); });
    $("#pickN", v).textContent = t("{n} selected", { n: PICK.names.size }); v.querySelectorAll(".lpick .lbr .b").forEach((b) => (b.disabled = !PICK.names.size));
  };
  const picking = (on) => { const top = $(".libtop", v); top.style.minHeight = on ? top.offsetHeight + "px" : ""; PICK.on = on; PICK.names.clear(); PICK.last = ""; rebar(); };
  const pickOne = (name, range) => {
    const names = cards().map((c) => c.dataset.proj), a = names.indexOf(PICK.last), z = names.indexOf(name);
    if (range && a >= 0) names.slice(Math.min(a, z), Math.max(a, z) + 1).forEach((n) => PICK.names.add(n)); else if (!PICK.names.delete(name)) PICK.names.add(name);
    PICK.last = name; paintPick();
  };
  const rebar = () => { const at = document.activeElement, id = at && at.closest(".libbar") && (at.dataset.lib ? `[data-lib=${at.dataset.lib}]` : at.id ? "#" + at.id : ""); $(".libtop", v).innerHTML = PICK.on ? pickBar() : libBar(work, books); wire(); draw(); if (id && $(id, v)) $(id, v).focus(); };
  const change = (what) => { Object.assign(LIB, what); libSave(); rebar(); };
  const wire = () => {
    $(".libshelf", v).style.setProperty("--cw", LIB.size + "px");
    if (PICK.on) return void ($(".lpick", v).onclick = async (e) => {
      const n = e.target.closest("[data-pick]"); if (!n) return; const what = n.dataset.pick;
      if (what === "shut") return picking(false);
      if (what === "all") { const names = cards().map((c) => c.dataset.proj), full = names.every((x) => PICK.names.has(x)); names.forEach((x) => (full ? PICK.names.delete(x) : PICK.names.add(x))); return paintPick(); }
      if (await pickRun(what, books.filter((b) => PICK.names.has(b.name)), n) && mine.isConnected) { picking(false); (work ? viewProjects : viewLibrary)(); }
    });
    $("#libPick", v).onclick = () => picking(true); $("#libViews", v).onclick = () => viewsMenu($("#libViews", v), change);
    $("#shFind", v).oninput = (e) => { LIB.q = e.target.value; if (!LIB.q) $("#qRes", v).innerHTML = ""; draw(); };
    v.querySelectorAll("[data-lib]").forEach((s) => (s.onchange = () => change({ [s.dataset.lib]: s.value, ...(s.dataset.lib === "sort" ? { down: false } : {}) })));
    $("#libDown", v).onclick = () => change({ down: !LIB.down });
    const size = $("#libSize", v);
    size.oninput = () => { LIB.size = Number(size.value); $(".libshelf", v).style.setProperty("--cw", LIB.size + "px"); };
    size.onchange = () => { libSave(); draw(); }; size.ondblclick = () => { size.value = 212; size.oninput(); size.onchange(); };
    $("#libLook", v).onclick = (e) => { const b = e.target.closest("button"); if (b) change({ look: b.dataset.look }); };
    if (!work) { $("#qGo", v).onclick = () => searchBooks($("#qRes", v), body); $("#shFind", v).onkeydown = (e) => { if (e.key === "Enter") searchBooks($("#qRes", v), body); }; }
    if (tools) tools();
  };
  body.onclick = (e) => {
    const col = e.target.closest("[data-col]"); if (col) return change(LIB.sort === col.dataset.col ? { down: !LIB.down } : { sort: col.dataset.col, down: false });
    const card = e.target.closest(".lbook[data-proj]"); if (!card) return;
    if (PICK.on || e.metaKey || e.ctrlKey) { e.preventDefault(); if (!PICK.on) picking(true); return pickOne(card.dataset.proj, e.shiftKey); }
    const b = books.find((x) => x.name === card.dataset.proj); if (b) libAct(b, e, work, work ? viewProjects : viewLibrary);
  };
  wire(); draw(); fitPane(body); body.scrollTop = y; namePlaces(rebar);
  const mine = $(".libshelf", v);
  body.onkeydown = (e) => { if (e.key === "Escape" && PICK.on) { e.stopPropagation(); picking(false); } };
  askQuiet("away").then((list) => { if (list && list.length && mine.isConnected) { away = list; draw(); } });
  lacks.then((list) => { HOME.cands = list; if (!quick && mine.isConnected) { books = shelfBooks(all, list); draw(); } });
  if (all.some((q) => q.size_mb == null)) setTimeout(async () => { const now = await askQuiet("projects"); if (now && mine.isConnected) { books = shelfBooks(now, HOME.cands || []); draw(); } }, 1500);
}
async function libAct(b, e, work, again) {
  if (e.target.closest("[data-due]")) return showHandover((b._items.find((q) => q.return_by) || b).name);
  const n = e.target.closest("[data-a]"), a = n ? n.dataset.a : work ? "pages" : "read", at = n && n.getBoundingClientRect(), menu = (items) => ctxMenu(items, at.left, at.bottom + 4, b.title || niceName(b.name));
  if (a === "status") return menu(STATUS().map(([id, label]) => ({ label, on: (b.status || "") === id, run: () => api(bookApi(b.name), "PATCH", { metadata: { status: id } }).then(again) })));
  if (a === "scans") return menu([...b._items.map((q) => ({ label: q._label, hint: t("{n} pages", { n: q.pages }), sub: () => [...bookViewItems(q.name), "-", { label: t("Put into the bin"), bad: true, run: async () => { if (await binBook(q.name, q.title)) again(); } }] })),
    "-", { label: t("Add another scan"), run: () => addScan("scan", b.name) }, { label: t("Export all scans"), run: async () => { let k = 0; for (const q of b._items) { try { await api(bookApi(q.name, "jobs"), "POST", { kind: "export" }); k++; } catch { /* told by api() */ } } toast(t("{n} exports are queued - see the queue", { n: k }), "ok"); } }]);
  if (a === "files") return tell(api(bookApi(b.name, "reveal"), "POST", { what: "book" }));
  if (a === "scan" && b._items.length > 1) return addScan("scan", b.name);
  openBook(b.name, a);
}
/** The words in the text of every exported book; the books themselves stay below. */
async function searchBooks(box, body) {
  const q = LIB.q.trim(); if (q.length < 2) { $("#shFind").focus(); return toast(t("Please enter at least 2 characters"), "bad"); }
  const hits = await api("search?q=" + encodeURIComponent(q)), hl = (s) => esc(s).replace(new RegExp(esc(q).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"), (m) => `<mark>${m}</mark>`);
  box.innerHTML = `<div class="card lhits"><div class="row"><b>${esc(t("Search"))}: ${esc(q)}</b><span class="hint">${hits.length}</span><span class="sp"></span><button class="x" id="qShut" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>${hits.map((h, k) => `<div class="lhit"><div class="row">${h.page === "note" ? `<b>${esc(bookTitle(h.project))}</b>` : `<button class="b sm" data-hit="${k}" title="${esc(t("Open this page"))}">${esc(bookTitle(h.project))}</button>`}<span class="hint">${esc(h.page === "note" ? t("Notes") : t("page {n}", { n: h.page }))}</span><span class="sp"></span>${h.cite ? `<button class="b sm" data-cite="${k}">${esc(t("Copy with source"))}</button>` : ""}</div><div>${hl(h.snippet)}</div>${h.page !== "note" && k < 20 ? `<img alt="" loading="lazy" onerror="this.remove()" src="/api/projects/${encodeURIComponent(h.project)}/hit?n=${h.index}&q=${encodeURIComponent(q)}">` : ""}</div>`).join("") || `<div class="hint">${esc(t("No hits. (Only exported projects are searchable.)"))}</div>`}</div>`;
  body.scrollTop = 0;
  box.onclick = async (e) => {
    e.stopPropagation(); if (e.target.closest("#qShut")) return void (box.innerHTML = "");
    const o = e.target.closest("[data-hit]"); if (o) { const h = hits[Number(o.dataset.hit)]; setProject(h.project); await refreshInfo(); READ.at = h.index; READ.hl = q; return go("read"); }
    const c = e.target.closest("[data-cite]"); if (c) { const h = hits[Number(c.dataset.cite)]; copyText(`"…${h.snippet.trim()}…" ${h.cite}`); }
  };
}
const viewLibrary = () => shelfView($("#v-library"), false);
