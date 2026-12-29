"use strict";
// Where books and their finished files are stored (card in the storage view and in the settings), moving a book to another disk, and the guided first start.

const placeName = (f) => f.name || t("This computer");
/** A folder in a few words: the drive, or for a folder on the inside disk its own name. */
const folderName = (path) => (path.match(/^\/(?:Volumes|media\/[^/]+|run\/media\/[^/]+|mnt)\/([^/]+)/) || [])[1] || path.split(/[\\/]/).filter(Boolean).pop() || path;
/** The folders and connected drives as options of a list; two folders on one disk are told apart by their path. */
function placeOptions(list, chosen) {
  const twice = (f) => list.filter((x) => placeName(x) === placeName(f)).length > 1;
  return list.map((f) => `<option value="${esc(f.path)}" title="${esc(f.path)}" ${f.path === chosen ? "selected" : ""} ${f.ok === false && f.path !== chosen ? "disabled" : ""}>${esc(placeName(f) + (twice(f) ? " · " + f.path : "") + " · " + (f.free_gb == null ? t("not connected") : t("{g} GB free", { g: diskGb(f.free_gb) })))}</option>`).join("");
}
/** The folders of the list and, behind them, the connected drives that are not on it yet. */
async function allPlaces() {
  const [list, found] = await Promise.all([api("places").catch(() => null), askQuiet("places/found")]);
  return { list, found: found || [] };
}
/** Chooses a folder like a command: a field to search or to type a path in, below it the known folders and drives. Gives the path, "" for "with the book"
 * (only offered with `none`), null when nothing was chosen. */
function pickPlace({ title, now = "", none = false, use = "" }) {
  return new Promise((resolve) => {
    const back = document.activeElement, noneName = typeof none === "string" ? none : t("With the book"); let rows = [], cur = 0, asked = 0;
    const WHY = { list: t("used by jbs"), drive: t("connected drive"), used: t("from another setting"), folder: "" };
    const box = el(`<div class="modal" id="plPick" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="palbox"><div class="pltitle">${esc(title)}</div>
      <input class="palq" role="combobox" aria-expanded="true" aria-controls="plRows" aria-autocomplete="list" autocomplete="off" spellcheck="false" placeholder="${esc(t("Search a folder or type a path"))}"><ul class="pallist" id="plRows" role="listbox"></ul></div></div>`);
    const q = box.querySelector("input"), ul = box.querySelector("ul");
    const done = (v) => { box.remove(); if (back && document.contains(back)) back.focus({ preventScroll: true }); resolve(v); };
    const paint = () => {
      cur = Math.max(0, Math.min(cur, rows.length - 1));
      ul.innerHTML = rows.map((r, i) => `<li role="option" id="plr${i}" data-i="${i}" aria-selected="${i === cur}" class="${i === cur ? "on" : ""}"><span class="plw"><b>${esc(r.none ? noneName : r.why === "folder" ? r.path.split(/[\\/]/).filter(Boolean).pop() || r.path : placeName(r))}${r.path === now ? ` <small>${esc(t("now"))}</small>` : ""}</b>${r.none ? "" : `<small>${esc(r.path)}</small>`}</span>
        <small>${esc(r.none ? "" : r.ok === false ? t("not connected") : [WHY[r.why], r.free_gb == null ? "" : t("{g} GB free", { g: diskGb(r.free_gb) })].filter(Boolean).join(" · "))}</small></li>`).join("") || `<li class="none">${esc(t("No match"))}</li>`;
      q.setAttribute("aria-activedescendant", rows.length ? "plr" + cur : ""); const on = ul.querySelector(".on"); if (on) on.scrollIntoView({ block: "nearest" });
    };
    const look = async () => {
      const n = ++asked, text = q.value.trim(), all = (await askQuiet(`places/suggest?use=${use}&q=${encodeURIComponent(text)}`)) || []; if (n !== asked || !box.isConnected) return;
      const path = /^([/~]|[A-Za-z]:)/.test(text), low = text.toLowerCase();
      rows = all.filter((r) => (path ? r.why === "folder" || r.path.toLowerCase().startsWith(low) : (placeName(r) + " " + r.path).toLowerCase().includes(low)));
      if (none && (!text || noneName.toLowerCase().includes(low))) rows.unshift({ none: true, path: "" });
      paint();
    };
    const take = (r) => { if (r && r.ok !== false) done(r.path); };
    q.oninput = () => { cur = 0; look(); };
    q.onkeydown = (e) => {
      const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (step) { e.preventDefault(); cur += step; paint(); }
      else if (e.key === "Enter") { e.preventDefault(); take(rows[cur]); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(null); }
      else if (e.key === "Tab") { e.preventDefault(); const r = rows[cur]; if (r && r.why === "folder") { q.value = r.path + "/"; cur = 0; look(); } }      // on into this folder
    };
    ul.onclick = (e) => { const li = e.target.closest("[data-i]"); if (li) take(rows[+li.dataset.i]); };
    box.addEventListener("mousedown", (e) => { if (e.target === box) done(null); });
    document.body.append(box); q.focus(); look();
  });
}
/** A folder that is not on the list yet is put there first (a drive that was found gets its folder "Scans"). */
async function knowPlace(path) {
  if (!path) return true;
  const { list, found } = await allPlaces(); if (!list) return false;
  if (list.some((f) => f.path === path)) return true;
  return !!(await api("places", "POST", { action: found.some((f) => f.path === path) ? "use" : "add", path }).catch(() => null));
}

// ---- the places as settings: for all books, and for this one. Each is {book, work, finished: {place, mb, away}}
const PLSET = { place_book: "book", place_work: "work", place_finished: "finished" }, PLMOVE = new Set();
async function placeSettings(book) {
  const [list, own] = await Promise.all([askQuiet("places"), book ? askQuiet(`projects/${encodeURIComponent(book)}/places`) : null]);
  const at = (use) => ({ place: ((list || []).find((f) => f[use]) || { path: "" }).path });
  return { list: list || [], all: { book: at("default"), work: at("work"), finished: at("finished") }, own };
}
const placeButton = (k, name, x, list) => {
  const f = list.find((r) => r.path === x.place) || { path: x.place, name: x.place ? (x.place.match(/^\/(?:Volumes|media\/[^/]+|run\/media\/[^/]+|mnt)\/([^/]+)/) || [])[1] || "" : "" }, busy = PLMOVE.has(S.project + k);
  return `<button type="button" class="plbtn" data-place="${k}" ${busy ? "disabled" : ""} title="${esc(x.place || t("With the book"))}" aria-label="${esc(name)}">${busy ? `<span class="spin"></span>` : ico("folder")}<span>${esc(x.place ? placeName(f) : t("With the book"))}</span><i></i></button>${x.away ? `<span class="chip hl warn">${esc(t("not connected"))}</span>` : ""}`;
};
/** Chosen in the settings. For all books it is only noted (each book follows with its next export); for one book its files move now, after a question. */
async function choosePlace(k, book, sets, path) {
  const use = PLSET[k], now = book ? sets.own[use] : sets.all[use];
  if (path === undefined) path = await pickPlace({ title: { book: book ? t("This book") : t("New books"), work: t("Work files"), finished: t("Finished files") }[use], now: now.place, none: use !== "book" });
  if (path === null || path === now.place) return false;
  if (!book) return !!(await api("places", "POST", { action: use === "book" ? "default" : use, path: (await knowPlace(path)) ? path : "?" }).catch(() => null));
  const name = path ? placeName((await askQuiet("places/suggest") || []).find((f) => f.path === path) || { name: path }) : t("With the book");
  const lost = now.away && use === "work";
  if (!(await askConfirm({ title: t("Move {s} to “{name}”?", { s: fmtMB(now.mb), name }), text: lost ? t("The disk with the work files is not connected. The book starts with empty work files, the next export makes them again.") : t("Every file is copied and compared, only then the original is deleted. The book can be used again when that is done."), yes: t("Move") }))) return false;
  if (!(await knowPlace(path))) return false;
  const job = await api(`projects/${encodeURIComponent(book)}/jobs`, "POST", { kind: "move", [use === "book" ? "to" : use]: path }).catch(() => null); if (!job) return false;
  PLMOVE.add(book + k);
  (async () => {                                                                   // the row turns until the files are there
    for (;;) { await new Promise((r) => setTimeout(r, 1000)); const j = ((await askQuiet("jobs")) || []).find((x) => x.id === job.id); if (!j || !["queued", "running"].includes(j.state)) break; }
    PLMOVE.delete(book + k); DISK.at = 0; paintDisk(); if (S.view === "settings") viewSettings();
  })();
  return true;
}
async function paintPlaces(box, choices = true) {
  const { list, found } = await allPlaces(); if (!list || !box.isConnected) return;
  const note = { "not connected": t("not connected"), "not writable": t("not writable"), "network drive": t("network drive - the database is safer on a local disk"), "FAT disk": t("FAT disk - files over 4 GB do not fit") };
  const every = [...list, ...found], books = (list.find((f) => f.default) || {}).path, files = (list.find((f) => f.finished) || {}).path || "";
  const bench = (list.find((f) => f.work) || {}).path || "";
  setHtml(box, `${choices ? `<b>${esc(t("Where books are stored"))}</b>` : `<div class="sxl">${tuneRow()}</div><h3>${esc(t("Known folders"))}</h3>`}
    ${choices ? `<div class="row plpick"><label>${esc(t("New books"))}<select data-pl="default">${placeOptions(every, books)}</select></label>
      <label>${esc(t("Finished files"))}<select data-pl="finished"><option value="">${esc(t("With the book"))}</option>${placeOptions(every, files)}</select></label>
      <label>${esc(t("Work files"))}<select data-pl="work"><option value="">${esc(t("With the book"))}</option>${placeOptions(every, bench)}</select></label></div>
    <p class="hint">${esc(t("Finished files and work files that are already there move along with the next export of their book."))}</p>` : ""}
    <div class="sxl">${choices ? tuneRow() : ""}${list.map((f) => `<div class="sr"><div class="srt"><div class="srn">${esc(placeName(f))}${f.warn ? ` <span class="chip hl warn">${esc(note[f.warn] || f.warn)}</span>` : ""}</div><div class="srd">${esc(t("{n} books", { n: f.projects }))}${f.free_gb != null ? " · " + esc(t("{g} GB free", { g: diskGb(f.free_gb) })) : ""}</div><span class="srp" title="${esc(f.path)}">${esc(f.path)}</span></div>
      <div class="src">${f.main ? "" : `<button class="b" data-rm="${esc(f.path)}">${esc(t("Take off the list"))}</button>`}</div></div>`).join("")}
    ${found.map((f) => `<div class="sr"><div class="srt"><div class="srn">${esc(f.name)}</div><div class="srd">${esc(t("connected drive"))} · ${esc(t("{g} GB free", { g: diskGb(f.free_gb) }))}</div></div><div class="src"><button class="b" data-use="${esc(f.path)}" title="${esc(f.path)}">${esc(t("Add folder"))}</button></div></div>`).join("")}
    <div class="sr"><div class="srt"><div class="srn">${esc(t("Add folder"))}</div></div><div class="src"><button class="b" data-pladdgo>${esc(t("Choose a folder"))}</button></div></div></div>`);
  const post = async (body) => { await api("places", "POST", body).catch(() => {}); delete box.dataset.html; DISK.at = 0; paintDisk(); paintPlaces(box, choices); };
  box.onchange = (e) => { const s = e.target.closest("[data-pl]"); if (s) post({ action: s.dataset.pl, path: s.value }); };
  box.onclick = async (e) => {
    if (e.target.closest("[data-tune]")) return tuneDisks();
    if (e.target.closest("[data-pladdgo]")) { const path = await pickPlace({ title: t("Add folder"), now: "" }); if (path && (await knowPlace(path))) post({ action: "seen" }); return; }
    const use = e.target.closest("[data-use]"); if (use) return post({ action: "use", path: use.dataset.use });
    const rm = e.target.closest("[data-rm]"); if (rm) post({ action: "remove", path: rm.dataset.rm });
  };
}
/** Choose where a book and where its finished files go; the originals go only after every file of the copy was compared. */
async function moveBook(name) {
  const [{ list, found }, size] = await Promise.all([allPlaces(), api(`projects/${encodeURIComponent(name)}/storage`).catch(() => null)]);
  if (!list || !size) return;
  const fin = size.finished, inside = (size.parts.find((x) => x.name === "pdf") || { mb: 0 }).mb, files = fin ? fin.mb : inside, book = size.total_mb - inside - (size.work ? size.work.mb : 0);
  const every = [...list, ...found], from = size.folder, at = fin ? fin.place : "";
  if (at && !every.some((f) => f.path === at)) every.push({ path: at, name: fin.disk, ok: !fin.away, free_gb: null });
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Move “{name}”", { name: bookTitle(name) }))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <div class="mvpick"><label>${esc(t("Photos and work files ({s})", { s: fmtMB(book) }))}<select id="mvBook">${placeOptions(every, from)}</select></label>
      <label>${esc(t("Finished files ({s})", { s: fmtMB(files) }))}<select id="mvFiles" ${fin && fin.away ? "disabled" : ""}><option value="">${esc(t("With the book"))}</option>${placeOptions(every, at)}</select></label></div>
    <p class="hint">${esc(every.length > 1 ? t("The book is copied, every file is compared, and only then the original is deleted.") : t("No other disk is connected. A folder can be added under Storage."))}</p>
    <div class="row"><span class="warnt" id="mvWarn" role="status"></span><span class="sp"></span><button class="b pri" id="mvGo">${esc(t("Move"))}</button></div>`);
  const look = () => {
    const to = $("#mvBook").value, out = $("#mvFiles").value, need = {};
    const add = (path, mb) => { const f = every.find((x) => x.path === path); if (f && f.free_gb != null) need[placeName(f)] = { gb: ((need[placeName(f)] || {}).gb || 0) + mb / 954, free: f.free_gb }; };
    if (to !== from) add(to, book); if ((out || to) !== (at || from)) add(out || to, files);
    const tight = Object.entries(need).find(([, x]) => x.gb * 1.05 > x.free);
    $("#mvWarn").textContent = tight ? t("Not enough room on {name}", { name: tight[0] }) : "";
    $("#mvGo").disabled = !!tight || (to === from && out === at);
  };
  $("#mvBook").onchange = $("#mvFiles").onchange = look; look();
  $("#mvGo").onclick = async () => {
    const to = $("#mvBook").value, out = $("#mvFiles").value, body = { kind: "move" };
    if (to !== from) body.to = to; if (out !== at) body.finished = out;
    $("#mvGo").disabled = true;
    try { await api(`projects/${encodeURIComponent(name)}/jobs`, "POST", body); } catch { $("#mvGo").disabled = false; return; }
    closeModal(); toast(t("Started"), "ok");
  };
}

// ---------------------------------------------------------------- the first start, step by step
async function guidedStart(step = 0, state = {}) {
  const head = (n, title) => `<div class="row"><span class="hint">${n}/3</span><h2 style="margin:0">${esc(title)}</h2><span class="sp"></span><button class="x" id="gdSkip" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>`;
  if (step === 0) {
    const cams = await api("cameras").catch(() => []);
    openModal(`${head(1, t("Which camera looks at the book?"))}<div class="row" style="margin-top:12px"><select id="gdCam">${cams.map((c) => `<option>${esc(c)}</option>`).join("")}</select></div>
      ${cams.length ? "" : `<p class="hint">${esc(t("No camera found: plug the scanner in and open this again."))}</p>`}
      <p class="hint">${esc(t("Put a dark mat under the book and the lamp over it."))}</p><button class="b pri" id="gdNext">${esc(t("Next"))}</button>`);
    $("#gdNext").onclick = () => guidedStart(1, { camera: $("#gdCam").value });
  } else if (step === 1) {
    openModal(`${head(2, t("Name your first book"))}<div class="row" style="margin-top:12px"><label>${esc(t("Title / name"))}<input id="gdName" size="30"></label><button class="b pri" id="gdNext">${esc(t("Create and start"))}</button></div>`);
    $("#gdNext").onclick = async () => {
      const name = $("#gdName").value.trim(); if (!name) return toast(t("Please enter a name"), "bad");
      const r = await api("projects", "POST", { name, title: name, profile: "book" });
      setProject(r.name);
      if (state.camera) await api(P(), "PATCH", { settings: { camera_name: state.camera } });
      await refreshInfo(); guidedStart(2, state);
    };
  } else {
    openModal(`${head(3, t("One test picture"))}<p>${esc(t("Lay the book open under the camera. The test says what to change before the first page."))}</p>
      <div class="row"><button class="b pri" id="gdTest">${esc(t("Test the set-up"))}</button><button class="b" id="gdScan">${esc(t("To scanning"))}</button></div>`);
    $("#gdTest").onclick = () => { closeModal(); go("scan"); setTimeout(testSetup, 300); };
    $("#gdScan").onclick = () => { closeModal(); go("scan"); };
  }
  $("#gdSkip").onclick = () => { localStorage.setItem("guided", "1"); closeModal(); };
}
