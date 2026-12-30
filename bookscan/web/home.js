"use strict";
// Start: shelf and projects in one view. Every book is a card with its cover and what is to do with it; the filters and the
// grouping answer "what was I at", "what is behind" and "where is that book" without a second list.

const HOME = Object.assign({ q: "", filter: "all", sort: "recent", group: "none", look: "cover" }, JSON.parse(localStorage.getItem("homeView") || "{}"));
const homeSave = () => localStorage.setItem("homeView", JSON.stringify({ filter: HOME.filter, sort: HOME.sort, group: HOME.group, look: HOME.look }));

/** The state of a book for the filters: the worst of its scans (never exported < behind < up to date), and whether a task runs. */
function homeState(items, cand, jobs) {
  const rank = { never: 0, behind: 1, current: 2 };
  let state = "current";
  for (const q of items) { const c = cand[q.name]; const s = c ? c.state : q.exported ? "current" : "never"; if (rank[s] < rank[state]) state = s; }
  if (!items.some((q) => q.pages > 0)) state = "empty";
  const mine = jobs.filter((j) => (j.state === "running" || j.state === "queued") && items.some((q) => q.name === j.project));
  const lead = mine.find((j) => j.state === "running") || mine[0];
  return { state, running: !!lead, phrase: lead ? jobPhrase(lead, lead.state === "queued" ? queuePlace(lead, jobs) : 0) : "", queued: !!lead && lead.state === "queued" };
}

const HOME_FILTERS = () => [["all", t("All")], ["open", t("In progress")], ["never", t("Not exported yet")], ["behind", t("Export is behind")], ["current", t("Up to date")], ["unread", t("To read")], ["reading", t("Reading")]];
const HOME_SORTS = () => [["recent", t("Recently used")], ["title", t("Title")], ["author", t("Author")], ["size", t("Size")], ["pages", t("Pages")]];
const HOME_GROUPS = () => [["none", t("No grouping")], ["series", t("Series")], ["folder", t("Folder")], ["status", t("Reading status")]];

function homeMatch(b, f) {
  const q = HOME.q.trim().toLowerCase();
  if (q && ![b.title, b.subtitle, b.name, b.author, b.series, b.keywords, b.year].join(" ").toLowerCase().includes(q)) return false;
  if (f === "all") return true;
  if (f === "open") return b._st.state === "empty" || b._st.state === "never" || b._st.running;
  if (f === "unread" || f === "reading") return b.status === f;
  return b._st.state === f;
}
const soon = (b) => { const d = dueOf(b); return d && dueDays(d) <= 14 ? 1000 - dueDays(d) : 0; };          // a book that goes back soon stands first
const homeSorter = () => ({
  recent: (a, b) => (soon(b) - soon(a)) || String(b._last).localeCompare(String(a._last)),
  title: (a, b) => (a.title || a.name).localeCompare(b.title || b.name),
  author: (a, b) => (a.author || "~").localeCompare(b.author || "~") || (a.title || "").localeCompare(b.title || ""),
  size: (a, b) => (b._size || 0) - (a._size || 0),
  pages: (a, b) => (b._pages || 0) - (a._pages || 0),
}[HOME.sort]);
function homeGroupOf(b) {
  if (HOME.group === "series") return b.series || t("Without series");
  if (HOME.group === "folder") return (b.folder || "").split(/[\\/]/).filter(Boolean).slice(-1)[0] || "-";
  if (HOME.group === "status") return (STATUS().find(([id]) => id === (b.status || "")) || ["", t("Not set")])[1];
  return "";
}

const dueOf = (b) => b._items.map((q) => q.return_by || "").filter(Boolean).sort()[0] || "";
/** The day the book goes back, and what has to be scanned until then (as far as it is known already). */
function dueLine(b) {
  const day = dueOf(b); if (!day) return "";
  const open = (countOpen.book || []).filter((x) => b._items.some((q) => q.name === x.project)).flatMap((x) => x.items), gone = open.filter((i) => i.kind === "missing").reduce((n, i) => n + i.numbers.length, 0);
  return `<span class="duel">${dueChip(day)}${gone ? `<span class="hint">${esc(t("{n} pages are missing", { n: gone }))}</span>` : ""}</span>`;
}
function homeCard(b, save) {
  const st = b._st;
  const badge = st.running ? [st.queued ? "queued" : "run", st.phrase] : st.state === "empty" ? ["new", t("Nothing scanned yet")] : st.state === "never" ? ["warn", t("Not exported yet")] : st.state === "behind" ? ["warn", t("Export is behind")] : ["ok", t("Up to date")];
  const many = b._items.length > 1;
  const c = el(`<article class="hbook" data-proj="${esc(b.name)}">
    <button class="hcover" data-a="${st.state === "empty" ? "scan" : "read"}" aria-label="${esc(b.title || niceName(b.name))}">${coverImg(b, 520) || '<span class="nocover"></span>'}<span class="hbadge ${badge[0]}">${esc(badge[1])}</span></button>
    <div class="hbody"><b class="htitle">${esc(b.title || niceName(b.name))}</b>${dueLine(b)}
      <span class="hint">${esc([b.by, b.year].filter(Boolean).join(", ") || "\u00a0")}${b.series ? ` · ${esc(b.series)}` : ""}</span>
      <span class="hint hmeta">${esc(t("{n} pages", { n: b._pages }))}${b._size ? ` · <span class="sz">${fmtMB(b._size)}</span>` : ""}${b._last ? ` · ${esc(b._last)}` : ""}</span>
      ${many ? `<span class="chips" role="group" aria-label="${esc(t("Scans of this book"))}">${b._items.map((q) => `<button class="b sm" data-open="${esc(q.name)}" title="${esc(t("{n} pages", { n: q.pages }))}">${esc(q._label)}</button>`).join("")}</span>` : ""}
      <span class="hacts"><button class="b sm pri" data-a="scan">${esc(many ? t("Add another scan") : st.state === "empty" ? t("Scan") : t("Continue scanning"))}</button><button class="b sm" data-a="pages">${esc(t("Pages"))}</button><button class="b sm" data-a="read">${esc(t("Read"))}</button><button class="b sm" data-a="export">${esc(t("Export"))}</button>
        <button class="b sm ic" data-a="edit" title="${esc(t("Series and tags"))}" aria-label="${esc(t("Series and tags"))}">${ico("tag")}</button><button class="b sm ic" data-a="move" title="${esc(t("Move…"))}" aria-label="${esc(t("Move…"))}">${ico("folder")}</button>${many ? "" : `<button class="b sm ic" data-a="bin" title="${esc(t("Put into the bin"))}" aria-label="${esc(t("Put into the bin"))}">${ico("trash")}</button>`}</span>
      <select class="hstat" aria-label="${esc(t("Reading status"))}">${STATUS().map(([id, label]) => `<option value="${id}" ${id === (b.status || "") ? "selected" : ""}>${esc(label)}</option>`).join("")}</select></div></article>`);
  if (b._items.some((q) => q.name === S.project)) c.classList.add("here");
  const open = async (name, view) => { setProject(name); await refreshInfo(); go(view); };
  c.onclick = async (e) => {
    if (e.target.closest("[data-due]")) return showHandover((b._items.find((q) => q.return_by) || b).name);
    const o = e.target.closest("[data-open]"); if (o) return open(o.dataset.open, "pages");
    const a = e.target.closest("[data-a]"); if (!a) return;
    const k = a.dataset.a;
    if (k === "scan" && many) return addScan("scan", b.name);
    if (k === "edit") {
      const series = prompt(t("Series"), b.series || ""); if (series === null) return;
      const tags = prompt(t("Tags, separated by commas"), b.keywords || ""); if (tags === null) return;
      await save(b, { series: series.trim(), keywords: tags.trim() }); return viewHome();
    }
    if (k === "move") return moveBook(b.name);
    if (k === "bin") { if (await binBook(b.name, b.title)) viewHome(); return; }
    open(b.name, k);
  };
  c.querySelector("select").onchange = (e) => save(b, { status: e.target.value }).then(() => { b.status = e.target.value; });
  return c;
}

/** The other books: one line each, the cover as a small thumbnail; a click opens the book, the buttons come on hover. */
function homeRow(b) {
  const st = b._st;
  const badge = st.running ? st.phrase : st.state === "empty" ? t("Nothing scanned yet") : st.state === "never" ? t("Not exported yet") : st.state === "behind" ? t("Export is behind") : t("Up to date");
  const c = el(`<div class="hrow" data-proj="${esc(b.name)}"><button class="hthumb" data-a="${st.state === "empty" ? "scan" : "read"}" aria-label="${esc(b.title || niceName(b.name))}">${coverImg(b, 120)}</button>
    <b class="htitle">${esc(b.title || niceName(b.name))}</b><span class="hint hauth">${esc([b.by, b.year].filter(Boolean).join(", "))}</span><span class="hint hst ${st.state}">${dueOf(b) ? dueChip(dueOf(b)) : esc(badge)}</span><span class="hint">${esc(t("{n} pages", { n: b._pages }))}</span>
    <span class="hacts"><button class="b sm" data-a="scan">${esc(t("Scan"))}</button><button class="b sm" data-a="pages">${esc(t("Pages"))}</button><button class="b sm" data-a="read">${esc(t("Read"))}</button><button class="b sm" data-a="export">${esc(t("Export"))}</button></span></div>`);
  c.onclick = async (e) => { if (e.target.closest("[data-due]")) return showHandover((b._items.find((q) => q.return_by) || b).name); const a = e.target.closest("[data-a]"); const k = a ? a.dataset.a : "pages"; if (k === "scan" && b._items.length > 1) return addScan("scan", b.name); setProject(b.name); await refreshInfo(); go(k); };
  return c;
}
async function viewHome() {
  const v = $("#v-home");
  const lacks = api("jobs/candidates").catch(() => []);               // what the files of every book lack: may take a moment, the shelf does not wait for it
  const all = await api("projects").catch(() => []);
  let cands = await Promise.race([lacks, new Promise((r) => setTimeout(() => r(null), 120))]);
  const early = !cands; if (early) cands = HOME.cands || [];
  const cand = Object.fromEntries(cands.map((c) => [c.name, c])), jobs = S.jobs || [];
  const books = groupBooks(all).map((items) => {
    const p = items[0], b = { ...p, _items: items };
    b._st = homeState(items, cand, jobs); b._pages = items.reduce((n, q) => n + (q.pages || 0), 0); b._size = items.reduce((n, q) => n + (q.size_mb || 0), 0);
    b._last = items.map((q) => q.last || "").sort().slice(-1)[0] || "";
    return b;
  });
  const cur = books.find((b) => b._items.some((q) => q.name === S.project)) || [...books].sort((a, b) => String(b._last).localeCompare(String(a._last)))[0];
  const save = (b, metadata) => api(`projects/${encodeURIComponent(b.name)}`, "PATCH", { metadata }).then(() => Object.assign(b, metadata));
  v.innerHTML = `<div class="home calm">
    <section class="hstart"><svg class="wm wm-big" role="img" aria-label="jbs"><use href="#wm-jbs"/></svg><p>${esc(t(HEALTH ? HEALTH.motto : "Your books, searchable. On your machine."))}</p>
      ${books.length ? `<input id="hFind" type="search" value="${esc(HOME.q)}" placeholder="${esc(t("Title, author, series or tag"))}" aria-label="${esc(t("Title, author, series or tag"))}">` : ""}
      <div class="acts">${cur ? `<button class="b pri" id="hCont">${esc(t("Continue with {name}", { name: cur.title || niceName(cur.name) }))}</button>` : ""}
      <button class="b ${cur ? "" : "pri"}" id="hNew">${esc(t("New project"))}</button></div>
      ${books.length ? `<a class="hdown" href="#books" id="hDown" aria-label="${esc(t("Your books"))}">${esc(t("Your books"))} <span aria-hidden="true">↓</span></a>` : ""}</section>
    ${books.length ? `<section id="books" class="hbooks"><div class="hhead"><h3>${esc(t("Recent"))}</h3></div><div class="hgrid hrecent" id="hRecent"></div>
      <div class="hhead"><h3>${esc(t("All books"))}</h3><span class="hint" id="hCount"></span><span class="sp"></span><a href="#" id="hProj">${esc(t("Projects"))}</a><a href="#" id="hLib">${esc(t("Library"))}</a></div><div id="hRows" class="hrows"></div></section>` : ""}
    ${startCard(all)}
    <section class="hnew"><details><summary>${esc(t("New in {v}", { v: (HEALTH && HEALTH.version) || $("#ver").textContent || "" }))}</summary><ul class="news">${NEWS.slice(0, 9).map((n) => `<li>${esc(t(n))}</li>`).join("")}</ul></details></section></div>`;
  const open = async (b, view) => { setProject(b.name); await refreshInfo(); go(view); };
  if (cur) $("#hCont", v).onclick = () => open(cur._items.find((q) => q.name === S.project) || cur._items[cur._items.length - 1], "scan");
  $("#hNew", v).onclick = () => { S.newProject = true; go("projects"); };
  const gs = $("#gsSample", v); if (gs) gs.onclick = async () => {
    gs.disabled = true; toast(t("Preparing the sample book …"));
    const r = await api("sample", "POST", {}); setProject(r.name); await refreshInfo(); toast(t("The sample book is ready - open Export to see what comes out"), "ok"); go("pages");
  };
  const gh = $("#gsHide", v); if (gh) gh.onclick = (e) => { e.preventDefault(); localStorage.setItem("gs_hide", "1"); viewHome(); };
  if (!books.length) return;
  const draw = () => {
    const shown = books.filter((b) => homeMatch(b, "all")).sort(homeSorter());
    const searching = !!HOME.q.trim(), top = searching ? [] : shown.slice(0, 3), rest = searching ? shown : shown.slice(3);
    $("#hRecent").replaceChildren(...top.map((b) => homeCard(b, save)));
    $("#hRecent").previousElementSibling.classList.toggle("hidden", !top.length);
    $("#hRows").replaceChildren(...(rest.length || top.length ? rest.map((b) => homeRow(b)) : [el(`<div class="empty">${esc(t("No book matches"))}</div>`)]));
    $("#hCount").textContent = t("{n} of {m} books", { n: shown.length, m: books.length });
  };
  $("#hFind").oninput = (e) => { HOME.q = e.target.value; draw(); };
  $("#hFind").onkeydown = (e) => { if (e.key === "Enter") $("#books").scrollIntoView({ behavior: "smooth" }); };
  $("#hDown").onclick = (e) => { e.preventDefault(); $("#books").scrollIntoView({ behavior: "smooth" }); };
  $("#hProj").onclick = (e) => { e.preventDefault(); go("projects"); };
  $("#hLib").onclick = (e) => { e.preventDefault(); go("library"); };
  draw();
  const here = $("#hRows");                                             // what comes later is put in place, as long as this shelf is still the one on the screen
  lacks.then((list) => {
    HOME.cands = list; if (!early || !here.isConnected) return;
    const by = Object.fromEntries(list.map((c) => [c.name, c]));
    books.forEach((b) => (b._st = homeState(b._items, by, S.jobs || []))); draw();
  });
  if (all.some((q) => q.size_mb == null)) setTimeout(async () => {
    const now = await api("projects").catch(() => []); if (!here.isConnected) return;
    const mb = Object.fromEntries(now.map((q) => [q.name, q.size_mb || 0]));
    books.forEach((b) => (b._size = b._items.reduce((n, q) => n + (mb[q.name] || 0), 0))); draw();
  }, 1500);
}
