"use strict";
// jansbookscanner web UI - plain JS, no dependencies. Everything goes through the JSON API under /api.
// All visible texts go through t() (see i18n.js): English keys, one JSON file per language, live language switch.
const $ = (s, r = document) => r.querySelector(s);
const el = (h) => { const t = document.createElement("template"); t.innerHTML = h.trim(); return t.content.firstChild; };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const S = { project: localStorage.getItem("project") || null, view: "home", scan: { running: false }, jobs: [], pages: [], issues: [],
  info: null, shots: [], place: "append", sel: new Set(), selecting: false, monitor: false, advice: [], spoken: new Set(), bg: null };

// ---------------------------------------------------------------- core helpers
async function api(path, method = "GET", body) {
  const r = await fetch("/api/" + path, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { toast(tsrv(j.error || r.statusText), "bad"); throw new Error(j.error || r.statusText); }
  return j;
}
/**
 * Transient notification. With `action` it gets a button and is pushed onto the undo stack (Ctrl/Cmd+Z).
 */
function toast(msg, kind = "", action = null) {
  const n = $("#toast"); n.textContent = msg; n.className = "toast " + kind;
  if (action) {
    const entry = { msg, fn: action.fn }; (S.undo = S.undo || []).push(entry); if (S.undo.length > 20) S.undo.shift();       // Ctrl/Cmd+Z runs the latest
    const b = document.createElement("button"); b.className = "tact"; b.textContent = action.label;
    b.onclick = async () => { n.classList.add("hidden"); S.undo = (S.undo || []).filter((x) => x !== entry); await action.fn(); }; n.append(b);
  }
  clearTimeout(toast.t); toast.t = setTimeout(() => n.classList.add("hidden"), action ? 9000 : kind === "bad" ? 7000 : 3500);
}
function banner(html) { const b = $("#banner"); if (!html) { b.classList.add("hidden"); return; } b.innerHTML = html; b.classList.remove("hidden"); }
const P = (p = "") => `projects/${encodeURIComponent(S.project)}${p ? "/" + p : ""}`;
const need = () => { if (!S.project) { toast(t("Choose a project first"), "bad"); go("projects"); return false; } return true; };
const scanId = (n) => "s" + String(n).padStart(6, "0");
async function fillProjSel() {
  const list = await api("projects"); const sel = $("#projSel");
  sel.innerHTML = `<option value="">${esc(t("- choose project -"))}</option>` + list.map((p) => `<option value="${esc(p.name)}" ${p.name === S.project ? "selected" : ""}>${esc(p.title || p.name)} (${p.pages})</option>`).join("");
  sel.onchange = async () => { if (sel.value) { setProject(sel.value); await refreshInfo(); go(S.view === "projects" || S.view === "home" ? "scan" : S.view); } };
}
function setProject(name) { S.project = name; localStorage.setItem("project", name || ""); fillProjSel().catch(() => {}); setHash({ page: null }); }
async function refreshInfo() { if (!S.project) return; try { S.info = await api(P()); } catch { S.info = null; } paintScan(); }
function badge() { const n = S.issues.filter((i) => i.severity !== "info" && !isDone(i)).length; document.querySelectorAll(".issueBadge").forEach((b) => { b.textContent = n; b.classList.toggle("hidden", !n); }); }
function openModal(html) { $("#modalBody").innerHTML = html; $("#modal").classList.remove("hidden"); }
function closeModal() { $("#modal").classList.add("hidden"); setHash({ page: null }); }
// the address always says where you are (project, view, page): copy it, bookmark it, or follow a link from a report
/**
 * Mirror project, view and page into the URL hash (replaceState), so a reload restores the place.
 */
function setHash(change = {}) {
  const h = new URLSearchParams(location.hash.slice(1));
  const want = { project: S.project, view: S.view, ...change };
  for (const [k, v] of Object.entries(want)) { if (v) h.set(k, v); else h.delete(k); }
  history.replaceState(null, "", "#" + h.toString());
}
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });

// ---------------------------------------------------------------- navigation
const VIEWS = () => ({ home: viewHome, projects: viewProjects, scan: viewScan, import: viewImport, pages: viewPages, issues: viewIssues, export: viewExport, library: viewLibrary, settings: viewSettings });
// two levels: a few main groups, the views of the active group as a second row
const GROUPS = [["Start", ["home", "projects", "library"]], ["Scan", ["scan", "import"]], ["Book", ["pages", "issues", "export"]], ["Settings", ["settings"]]];
const VIEWNAME = { home: "Start", projects: "Projects", library: "Library", scan: "Scan", import: "Import", pages: "Pages", issues: "Check", export: "Export", settings: "Settings" };
function paintNav(v) {
  const g = GROUPS.find((x) => x[1].includes(v)) || GROUPS[0];
  const bad = (id) => (id === "issues" ? ` <span class="badge issueBadge hidden"></span>` : "");
  $("#nav").setAttribute("aria-label", t("Main navigation")); $("#subnav").setAttribute("aria-label", t("Sections"));
  $("#nav").innerHTML = GROUPS.map(([name, views]) => `<button ${name === g[0] ? 'aria-current="page"' : ""} data-v="${views[0] === "home" ? "home" : views.includes(S.view) ? S.view : views[0]}" class="${name === g[0] ? "on" : ""}">${esc(t(name))}${name === "Book" ? bad("issues") : ""}</button>`).join("");
  $("#subnav").innerHTML = g[1].length > 1 ? g[1].map((id) => `<button ${id === v ? 'aria-current="page"' : ""} data-v="${id}" class="${id === v ? "on" : ""}">${esc(t(VIEWNAME[id]))}${bad(id)}</button>`).join("") : "";
  $("#subnav").classList.toggle("hidden", g[1].length < 2);
  badge();
}
function go(v) {
  S.view = v;
  setHash({ page: null });
  paintNav(v);
  document.querySelectorAll(".view").forEach((s) => s.classList.toggle("on", s.id === "v-" + v));
  VIEWS()[v]();
  if (v !== "scan") stopPreview();
}
for (const id of ["#nav", "#subnav"]) $(id).addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) go(b.dataset.v); });

// ---------------------------------------------------------------- import of existing pictures
async function viewImport() {
  const v = $("#v-import"); if (!need()) { v.innerHTML = ""; return; }
  const st = { files: [], paths: [], plan: null };
  v.innerHTML = `<h2>${esc(t("Import"))}</h2><p class="hint">${esc(t("Bring in photos, scans and PDFs you already have - they are treated like scanned pages."))}</p>
  <div class="grid cols2"><div class="card"><h3 style="margin-top:0">1 · ${esc(t("Pictures"))}</h3>
    <div class="row"><button class="b" id="iPick">${esc(t("Choose pictures"))}</button><button class="b" id="iDir">${esc(t("Choose a folder"))}</button></div>
    <input type="file" id="iFiles" multiple accept="image/*,.heic,.heif,.tif,.tiff,.pdf" class="hidden"><input type="file" id="iFolder" webkitdirectory class="hidden">
    <div class="row" style="margin-top:16px"><label style="flex:1">${esc(t("or a folder on this computer"))}<input id="iPath" placeholder="~/Pictures/book"></label></div>
    <div id="iSel" class="hint" style="margin-top:8px"></div></div>
  <div class="card"><h3 style="margin-top:0">2 · ${esc(t("Options"))}</h3><div class="row">
    <label>${esc(t("Layout"))}<select id="iLay"><option value="auto">${esc(t("Automatic (wide = double page)"))}</option><option value="double">${esc(t("Double pages"))}</option><option value="single">${esc(t("Single pages"))}</option></select></label>
    <label>${esc(t("Order"))}<select id="iOrd"><option value="name">${esc(t("by file name"))}</option><option value="date">${esc(t("by date"))}</option></select></label>
    <label>${esc(t("Insert after page (empty = at the end)"))}<input id="iAfter" size="6" inputmode="numeric"></label></div>
    <label class="chk"><input type="checkbox" id="iCover"> ${esc(t("The first picture is the front cover"))}</label>
    <label class="chk"><input type="checkbox" id="iSkip" checked> ${esc(t("Skip pictures of a page that is already in the book"))}</label>
    <div class="row" style="margin-top:16px"><button class="b pri" id="iLook">${esc(t("Look at the files"))}</button></div></div></div>
  <div id="iPlan"></div><div id="jobs" style="margin-top:16px"></div>`;
  const sel = () => { $("#iSel", v).textContent = st.files.length ? t("{n} pictures chosen", { n: st.files.length }) : ""; };
  $("#iPick", v).onclick = () => $("#iFiles", v).click();
  $("#iDir", v).onclick = () => $("#iFolder", v).click();
  for (const id of ["#iFiles", "#iFolder"]) $(id, v).onchange = (e) => { st.files = [...e.target.files].filter((f) => /\.(jpe?g|png|tiff?|bmp|webp)$/i.test(f.name)); sel(); st.plan = null; $("#iPlan", v).innerHTML = ""; };
  const opts = () => ({ layout: $("#iLay", v).value, order: $("#iOrd", v).value });
  $("#iLook", v).onclick = async () => {
    try {
      let paths = $("#iPath", v).value.trim() ? [$("#iPath", v).value.trim()] : [];
      if (st.files.length) { const dir = await uploadAll(v, st); paths.push(dir); }
      if (!paths.length) return toast(t("Choose pictures or a folder first"), "bad");
      st.paths = paths; st.plan = await api(P("import/plan"), "POST", { paths, ...opts() });
      paintPlan(v, st, opts);
    } catch (e) { toast(t("Error: {e}", { e: e.message }), "bad"); }
  };
}
/**
 * Upload the chosen files one by one into a server-side batch folder; returns its path for the import job.
 */
async function uploadAll(v, st) {
  const batch = "b" + Date.now(); let n = 0, dir = "";
  for (const f of st.files) {
    $("#iSel", v).textContent = t("Sending {i} of {n} …", { i: ++n, n: st.files.length });
    const r = await fetch(`/api/${P("import/upload")}?name=${encodeURIComponent(f.name)}&batch=${batch}&mtime=${f.lastModified}`, { method: "POST", body: f });
    const j = await r.json(); if (!r.ok) throw new Error(j.error || r.status); dir = j.path;
  }
  $("#iSel", v).textContent = t("{n} pictures chosen", { n: st.files.length });
  st.files = []; return dir;
}
function paintPlan(v, st, opts) {
  const pl = st.plan, c = pl.counts, heicMissing = !pl.heic && pl.items.some((i) => /\.hei[cf]/i.test(i.name)), label = { new: t("ready"), imported: t("already imported"), copy: t("same file twice"), unreadable: t("not readable"), small: t("too small") };
  const box = $("#iPlan", v);
  box.innerHTML = `<h3>3 · ${esc(t("Import"))}</h3><div class="card"><p>${esc(t("{n} pictures, {p} pages will be added", { n: c.new || 0, p: pl.pages }))}
    ${Object.keys(c).filter((k) => k !== "new").map((k) => ` · ${esc(label[k] || k)}: ${c[k]}`).join("")}</p>
    ${heicMissing ? `<p class="hint">${esc(t("HEIC pictures need the extra package pillow-heif (see the wiki)"))}</p>` : ""}<div class="row"><button class="b pri" id="iGo" ${pl.pages ? "" : "disabled"}>${esc(t("Import {p} pages", { p: pl.pages }))}</button></div>
    <div class="tablewrap" style="margin-top:16px;max-height:340px;overflow:auto"><table><tr><th></th><th>${esc(t("File"))}</th><th>${esc(t("Layout"))}</th><th></th></tr>
    ${pl.items.slice(0, 300).map((i) => `<tr><td>${i.status === "unreadable" ? "" : `<img loading="lazy" width="44" src="/api/${P("import/thumb")}?file=${encodeURIComponent(i.file)}" alt="">`}</td><td>${esc(i.name)}</td><td>${i.layout ? esc(i.layout === "double" ? t("Double pages") : t("Single pages")) : ""}</td><td>${esc(label[i.status] || i.status)}</td></tr>`).join("")}</table></div></div>`;
  $("#iGo", v).onclick = async () => {
    const after = $("#iAfter", v).value.trim();
    await api(P("jobs"), "POST", { kind: "import", paths: st.paths, ...opts(), skip_same: $("#iSkip", v).checked, first_cover: $("#iCover", v).checked, after: after === "" ? null : Number(after) });
    toast(t("Import running …")); box.innerHTML = "";
  };
}

// ---------------------------------------------------------------- start screen
const NEWS = ["Profiles for reading, research, archive and small files (Settings)", "Health card of the copy in the Check view and the report", "Moving or trashing a page can be undone",
  "Print your own calibration mat: jbs mat", "Report a problem with one click, without sending the book", "Import existing photos as pages (Scan > Import)", "Two-column pages are read in the right order", "Saved pages are announced with their quality and a request to turn the page",
  "Pages are recognised by content - paging back creates no duplicates"];
// first steps: four things, ticked off by what the program can see; hidden for good with one click
function startCard(list) {
  if (localStorage.getItem("gs_hide")) return "";
  const steps = [[HEALTH && HEALTH.tools && HEALTH.tools.tesseract, "The system is ready (text recognition found)"], [list.length > 0, "Create a project"],
    [list.some((p) => p.pages > 0), "Scan or import the first pages"], [list.some((p) => p.exported), "Export the book as PDF"]];
  const done = steps.filter((x) => x[0]).length;
  if (done === steps.length) return "";
  return `<h3>${esc(t("First steps"))} <span class="hint">${esc(t("{a} of {b} done", { a: done, b: steps.length }))}</span></h3><div class="card"><ul class="steps">${steps.map(([ok, txt]) => `<li class="${ok ? "yes" : ""}">${esc(t(txt))}</li>`).join("")}</ul><button class="b" id="gsSample">${esc(t("Try it with a sample book"))}</button> <a href="#" id="gsHide">${esc(t("Hide"))}</a></div>`;
}
async function viewHome() {
  const v = $("#v-home");
  let list = []; try { list = await api("projects"); } catch {}
  list = list.slice().sort((a, b) => String(b.last || "").localeCompare(String(a.last || "")));
  const cur = list.find((p) => p.name === S.project) || list[0];
  const thumb = (p) => (p.last_scan ? `<img src="/api/projects/${encodeURIComponent(p.name)}/images/thumb/${p.last_scan}" alt="">` : '<img alt="">');
  v.innerHTML = `<div class="home">
    <div class="hero"><div><div class="eyebrow">jansbookscanner</div><div class="big">jbs</div></div><p>${esc(t(HEALTH ? HEALTH.motto : "Keep the book whole. Find every word."))}</p>
      <div class="acts">${cur ? `<button class="b pri" id="hCont">${esc(t("Continue with {name}", { name: cur.title || cur.name }))}</button>` : ""}
      <button class="b ${cur ? "" : "pri"}" id="hNew">${esc(t("New project"))}</button></div></div>
    <div class="homecols"><div><h3>${esc(t("Recent projects"))}</h3>
      ${list.length ? `<div class="recent">${list.slice(0, 6).map((p, i) => `<div class="card proj rc" data-i="${i}">${thumb(p)}<div><b>${esc(p.title || p.name)}</b>
        <div class="m">${esc(t("{n} pages · {c} captures", { n: p.pages, c: p.captures }))}<br>${esc(t("last"))} ${esc(p.last || "-")}</div></div></div>`).join("")}</div>
        ${list.length > 6 ? `<p><a href="#" id="hAll">${esc(t("All projects"))}</a></p>` : ""}` : `<div class="card empty">${esc(t("Nothing scanned yet - create your first book"))}</div>`}</div>
      <div>${startCard(list)}<h3>${esc(t("What's new"))}</h3><ul class="news">${NEWS.slice(0, 6).map((n) => `<li>${esc(t(n))}</li>`).join("")}</ul></div></div></div>`;
  const open = async (p, view) => { setProject(p.name); await refreshInfo(); go(view); };
  if (cur) $("#hCont", v).onclick = () => open(cur, "scan");
  $("#hNew", v).onclick = () => go("projects");
  v.querySelectorAll(".rc").forEach((c) => (c.onclick = () => open(list[+c.dataset.i], "scan")));
  const gs = $("#gsSample", v); if (gs) gs.onclick = async () => {
    gs.disabled = true; toast(t("Preparing the sample book …"));
    const r = await api("sample", "POST", {}); setProject(r.name); await refreshInfo(); toast(t("The sample book is ready - open Export to see what comes out"), "ok"); go("pages");
  };
  const gh = $("#gsHide", v); if (gh) gh.onclick = (e) => { e.preventDefault(); localStorage.setItem("gs_hide", "1"); viewHome(); };
  const all = $("#hAll", v); if (all) all.onclick = (e) => { e.preventDefault(); go("projects"); };
}

// ---------------------------------------------------------------- projects
async function viewProjects() {
  const v = $("#v-projects");
  const list = await api("projects");
  const mats = (await api("profiles?lang=" + (typeof LANG !== "undefined" ? LANG : "en")).catch(() => [])).filter((x) => x.group === "material");
  v.innerHTML = `<h2>${esc(list.length ? t("Projects") : t("Welcome - let's create your first book"))}</h2>
  ${list.length ? `<div class="grid cols3" id="plist"></div><h3>${esc(t("New project"))}</h3>` : `<p class="hint">${esc(t("A project is one book. All captures, pages and PDFs live in one folder under ~/Scans."))}</p>`}
  <div class="card"><div class="row">
    <label>${esc(t("Title / name"))}<input id="npName" placeholder="${esc(t("e.g. The Peasants' War"))}" size="28"></label>
    <label>${esc(t("Material"))}<select id="npProf">${mats.map((x) => `<option value="${esc(x.name)}" title="${esc(x.description)}">${esc(x.title)}</option>`).join("")}</select></label>
    <label>${esc(t("Author"))}<input id="npAuthor" size="18"></label><label>${esc(t("Year"))}<input id="npYear" size="6"></label>
    <button class="b pri" id="npGo" style="align-self:flex-end">${esc(t("Create and start"))}</button></div></div>`;
  const pl = $("#plist", v);
  (list || []).forEach((p) => {
    const c = el(`<div class="card proj"><div class="pcard">${p.last_scan ? `<img src="/api/projects/${encodeURIComponent(p.name)}/images/thumb/${p.last_scan}">` : '<img alt="">'}
      <div><b>${esc(p.title || p.name)}</b><div class="m">${esc(t("{n} pages · {c} captures", { n: p.pages, c: p.captures }))}<br>${esc(p.layout === "double" ? t("double page") : t("single page"))} · ${esc(t("last"))} ${esc(p.last || "-")}</div>
      <div class="acts"><button class="b pri" data-a="scan">${esc(t("Continue scanning"))}</button><button class="b" data-a="pages">${esc(t("Pages"))}</button><button class="b" data-a="export">${esc(t("Export"))}</button></div></div></div></div>`);
    c.onclick = async (e) => { const a = e.target.closest("[data-a]"); setProject(p.name); await refreshInfo(); go(a ? a.dataset.a : "scan"); };
    if (p.name === S.project) c.style.borderColor = "var(--acc)";
    pl.append(c);
  });
  $("#npGo", v).onclick = async () => {
    const name = $("#npName", v).value.trim(); if (!name) return toast(t("Please enter a name"), "bad");
    const r = await api("projects", "POST", { name, profile: $("#npProf", v).value, author: $("#npAuthor", v).value, year: $("#npYear", v).value, title: name });
    setProject(r.name); await refreshInfo(); toast(t("Project created - put the book under the scanner and start"), "ok"); go("scan");
  };
}

// ---------------------------------------------------------------- scanning
function startPreview() { const i = $("#pv"); if (i && !i.dataset.on) { i.src = "/api/camera/stream?" + Date.now(); i.dataset.on = 1; $("#pvph").textContent = t("Camera starting …"); } }
function stopPreview() { const i = $("#pv"); if (i) { i.removeAttribute("src"); delete i.dataset.on; } }

// ready to scan? only shown while something needs attention (or on request), so it does not get in the way during a scan
async function paintPreflight(force) {
  const box = $("#pfCard"); if (!box || !S.project) return;
  const d = await api(P("preflight")).catch(() => null); if (!d) return;
  if (d.overall === "ok" && !force) { box.innerHTML = ""; return; }
  const mark = { ok: "ok", warn: "check", bad: "problem" };
  box.innerHTML = `<div class="card" style="margin-bottom:12px"><div class="row"><b>${esc(t("Ready to scan?"))}</b><span class="sp"></span><a href="#" id="pfHide">${esc(t("Hide"))}</a></div>
    <ul class="steps">${d.items.map((i) => `<li class="${i.level === "ok" ? "yes" : ""}"><span class="chip hl ${i.level}">${esc(t(mark[i.level]))}</span> ${esc(i.text)}${i.fix && i.level !== "ok" ? ` <span class="hint">- ${esc(i.fix)}</span>` : ""}${i.key === "length" && i.level !== "ok" ? ` <input id="pfLen" type="number" min="1" max="5000" placeholder="${esc(t("pages"))}" style="width:90px"> <button class="b" id="pfLenGo">${esc(t("Save"))}</button>` : ""}</li>`).join("")}</ul></div>`;
  if ($("#pfLenGo")) $("#pfLenGo").onclick = async () => {
    const n = Number($("#pfLen").value); if (!(n >= 1)) return toast(t("Enter the number of pages"), "bad");
    await api(P(), "PATCH", { settings: { expected_pages: n } }); toast(t("Saved"), "ok"); await refreshInfo(); paintPreflight(true);
  };
  $("#pfHide").onclick = (e) => { e.preventDefault(); box.innerHTML = ""; };
}
// the scan coach: one quiet line, only when there is something worth saying (pace, a break, the lamp, halfway marks)
const COACH = {
  light_darker: "The light is about {n} darker than before - check the lamp", light_brighter: "The light is about {n} brighter than before - check the lamp",
  break: "You have been scanning for {n} minutes - a short break is good for hands and eyes", slower: "{pages_h} pages an hour: {n} % slower than your usual pace",
  faster: "{pages_h} pages an hour: {n} % faster than your usual pace", gap: "The page numbers jump from {a} to {b} - was a page skipped?", mark: "{n} % of the book is done ({pages} of {of} pages)",
};
async function paintCoach() {
  const box = $("#coach"); if (!box || !S.project) { clearInterval(S.coachT); return; }
  const h = await api(P("coach")).catch(() => ({}));
  box.textContent = h && h.key && COACH[h.key] ? t(COACH[h.key], h) : "";
  clearInterval(S.coachT); S.coachT = setInterval(() => { if (S.view !== "scan") return clearInterval(S.coachT); paintCoach(); }, 20000);
}
/**
 * Build the scan view: preview, overlay toggles and controls. Live values are filled in later by paintScan().
 */
function viewScan() {
  const v = $("#v-scan");
  if (!S.project) { v.innerHTML = `<div class="card empty"><div class="big">${esc(t("No project chosen yet"))}</div>${esc(t("Choose a project above or create a new one."))}<br><br><button class="b pri" onclick="go('projects')">${esc(t("To the projects"))}</button></div>`; return; }
  v.innerHTML = `<div id="pfCard"></div><div id="coach" class="hint" aria-live="polite" style="min-height:1.4em"></div><div id="tips"></div><div id="suggest"></div><div id="advice"></div><div id="hero" class="hero idle"></div>
  <div class="grid cols2">
  <div>
    <div class="preview"><img id="pv" alt=""><div class="ph" id="pvph">${esc(t("Preview off"))}</div><div class="caption" id="caption"></div></div>
    <div class="ovl" style="margin-top:10px">
      <span class="legend"><i style="background:#eef5fa;box-shadow:inset 0 0 0 1px #8a8f99"></i>${esc(t("Book"))} <i style="background:#e8b64f"></i>${esc(t("Object"))} <i style="background:#8fb0f2"></i>${esc(t("Gutter"))}</span>
      <label><input type="checkbox" data-ov="book" checked> ${esc(t("Book"))}</label><label><input type="checkbox" data-ov="objects" checked> ${esc(t("Objects"))}</label><label><input type="checkbox" data-ov="spine" checked> ${esc(t("Gutter"))}</label>
      <div class="seg" id="ovStyle" title="${esc(t("Look of the live overlay"))}"><button data-os="calm">${esc(t("Calm"))}</button><button data-os="hud">HUD</button><button data-os="minimal">${esc(t("Minimal"))}</button></div>
      <span class="sp"></span><span id="ovInfo"></span><button class="b" id="pvBtn">${esc(t("Preview on/off"))}</button></div>
    <h3>${esc(t("Latest captures"))}</h3><div class="strip" id="strip"></div>
  </div>
  <div>
  <div class="card">
    <div class="count" id="cnt">-<small>${esc(t("pages"))}</small></div>
    <div class="light" style="margin-top:8px"><div class="lamp" id="lamp"></div><div><div id="lightTxt">${esc(t("Light: -"))}</div><div class="hints" id="hints"></div></div></div>
    <div class="bar" style="margin:10px 0"><i id="mot"></i></div>
    <div class="row">
      <button class="b pri" id="bStart" style="font-size:17px;padding:12px 22px">${esc(t("Start scan"))}</button>
      <button class="b bad hidden" id="bStop">${esc(t("Stop"))}</button>
      <button class="b hidden" id="bPause">${esc(t("Pause"))}</button>
      <button class="b" id="bMonitor" title="${esc(t("Full-screen monitor, readable from afar"))}">${esc(t("Monitor"))}</button>
      <button class="b" id="bMute" title="${esc(t("No sound and no speech at all"))}"></button>
    </div>
    <div class="row" style="margin-top:8px"><span class="hint" id="fcInfo"></span><span class="hint" id="bgInfo"></span><button class="b" id="bgPause" style="padding:3px 12px;font-size:12.5px"></button></div>
    <div class="row" style="margin-top:10px">
      <div class="seg" id="modeSeg" title="${esc(t("Auto: page turns are detected · Manual: only on button/space bar"))}"><button data-m="auto">${esc(t("Auto"))}</button><button data-m="manual">${esc(t("Manual"))}</button></div>
      <button class="b" id="bShot" disabled>${esc(t("Capture"))} <kbd>␣</kbd></button>
      <button class="b" id="bUndo" disabled>${esc(t("Undo"))}</button>
    </div>
    <div class="row" style="margin-top:8px"><div class="seg" id="kindSeg" title="${esc(t("Cover: closed book, one capture · Glossy: shiny pages and posters"))}"><button data-kd="page">${esc(t("Page"))}</button><button data-kd="glossy">${esc(t("Glossy page"))}</button><button data-kd="cover">${esc(t("Book cover"))}</button><button data-kd="spine">${esc(t("Book spine"))}</button></div></div>
    <div class="hint" style="margin-top:8px">${t("<b>Auto:</b> turn the page and hold still - the capture happens by itself. <b>Manual:</b> space bar or button.")}</div>
  </div>
  <div class="card" style="margin-top:14px" id="whereCard">
    <b>${esc(t("Where does it continue?"))}</b>
    <div class="pcard" style="margin-top:8px"><img id="lastImg" alt=""><div><div id="lastTxt" class="hint"></div>
      <div class="seg" id="placeSeg" style="margin-top:8px"><button data-p="append">${esc(t("Append at the end"))}</button><button data-p="after">${esc(t("Insert after …"))}</button><button data-p="replace">${esc(t("Replace page"))}</button></div>
      <div class="row" style="margin-top:8px"><label id="placeWrap" class="hidden">${esc(t("Page (position)"))}<input id="placeN" size="6" type="number" min="0"></label></div></div></div>
  </div>
  <div class="card hidden" style="margin-top:14px" id="doneCard"></div>
  </div></div>`;
  $("#pvBtn").onclick = () => ($("#pv").dataset.on ? stopPreview() : startPreview());
  paintPreflight(false); paintCoach();
  $("#pv").onerror = () => { delete $("#pv").dataset.on; $("#pvph").textContent = t("Camera not reachable - is the scanner plugged in?"); };
  $("#pv").onload = () => ($("#pvph").textContent = "");
  const setOvStyle = (st) => { localStorage.setItem("ovStyle", st); document.querySelectorAll("#ovStyle button").forEach((b) => b.classList.toggle("on", b.dataset.os === st)); api("camera/overlay", "POST", { style: st }).catch(() => {}); };
  $("#ovStyle").onclick = (e) => { const b = e.target.closest("button"); if (b) setOvStyle(b.dataset.os); };
  setOvStyle(localStorage.getItem("ovStyle") || "calm");
  v.querySelectorAll("[data-ov]").forEach((c) => (c.onchange = () => api("camera/overlay", "POST", { [c.dataset.ov]: c.checked })));
  $("#bStart").onclick = startScan;
  refreshAdvice();
  $("#bgPause").onclick = async () => { S.bg = await api("background", "POST", { paused: !(S.bg && S.bg.user_paused) }); paintScan(); };
  $("#bMute").onclick = async () => { await api(P(), "PATCH", { settings: { mute: !muted() } }); await refreshInfo(); };
  $("#bStop").onclick = () => api("scan/stop", "POST").then(() => toast(t("Scan is stopping …")));
  $("#bPause").onclick = () => api(S.scan.paused ? "scan/resume" : "scan/pause", "POST");
  $("#bShot").onclick = () => api("scan/trigger", "POST");
  $("#bUndo").onclick = () => api("scan/undo", "POST");
  $("#bMonitor").onclick = () => { S.monitor = true; paintMonitor(); };
  $("#kindSeg").onclick = (e) => { const b = e.target.closest("button"); if (b) { if (!S.scan.running) toast(t("Start the scan first")); else api("scan/kind", "POST", { kind: b.dataset.kd }); } };
  $("#modeSeg").onclick = (e) => { const b = e.target.closest("button"); if (b) setMode(b.dataset.m); };
  $("#placeSeg").onclick = (e) => { const b = e.target.closest("button"); if (b) { S.place = b.dataset.p; paintScan(); } };
  startPreview(); paintScan(); renderStrip(); pollOverlay();
}
async function pollOverlay() {
  if (S.view !== "scan") return;
  try { const o = await api("camera/overlay"); const n = o.objects; if ($("#ovInfo")) $("#ovInfo").textContent = n ? t("{n} object(s) ({pct} %)", { n, pct: Math.round((o.object_frac || 0) * 100) }) : ""; } catch {}
  setTimeout(pollOverlay, 2500);
}
async function setMode(m) {
  if (S.scan.running) await api("scan/mode", "POST", { mode: m });
  else { if (!need()) return; await api(P(), "PATCH", { settings: { mode: m } }); S.info.settings.mode = m; paintScan(); }
}
async function startScan() {
  if (!need()) return;
  const mode = (S.info && S.info.settings.mode) || "auto", n = $("#placeN").value.trim();
  const body = { project: S.project, mode };
  if (S.place === "after") { if (n === "") return toast(t("Please say after which page to insert"), "bad"); body.after = Number(n); }
  if (S.place === "replace") { if (n === "") return toast(t("Please say which page to replace"), "bad"); body.replace = Number(n); }
  banner(""); $("#bStart").disabled = true;
  try { await api("scan/start", "POST", body); S.shots = []; startPreview(); toast(t("Scan running - turn the page now"), "ok"); }
  catch (e) { banner(`<b>${esc(t("Scan could not start:"))}</b> ${esc(tsrv(e.message))} <span class="sp"></span><button class="b" onclick="banner('')">OK</button>`); }
  finally { $("#bStart").disabled = false; }
}
// Big status field: [css class, icon, headline, sub text]
function heroState() {
  const s = S.scan, run = !!s.running;
  if (!S.project) return ["idle", "", t("Choose a project"), ""];
  if (s.error && !run) return ["bad", "", t("Problem"), tsrv(s.error)];
  if (!run) { const n = S.info ? S.info.pages : 0; return ["idle", "", n ? t("Ready to continue scanning") : t("Ready to scan"), t("Put the book under the scanner, check the light (traffic light on the right), then press.")]; }
  if (s.paused) return ["wait", "", t("Paused"), t("Press “Resume” to continue.")];
  if (s.shift_pending && s.shift_pending.kind === "cone") return ["wait", "", t("Reflections detected"), tsrv(s.status)];
  if (s.shift_pending && s.shift_pending.kind === "spine") return ["wait", "", t("Book spine"), tsrv(s.status)];
  if (s.shift_pending && s.shift_pending.kind === "glare") return ["wait", "", t("Reflections detected"), t("Move or turn the book a little and capture again - until every spot has been seen without glare.") + "  " + t("(shot {n}, {pct} % still glaring)", { n: s.shift_pending.shots, pct: (s.shift_pending.left * 100).toFixed(1) })];
  if (s.shift_pending) return ["wait", "", t("Map / poster detected"), t("Please shift the book a little (about a third) and capture again - both captures are stitched into one image.")];
  if (S.flash && Date.now() - S.flash < 1500) return ["ok", "", tsrv(s.status), t("Now turn the page.")];
  if (s.mode === "manual") return ["turn", "", t("Capture with the space bar"), t("Turn the page, then press the space bar or the button.")];
  return ({
    wait_turn: ["turn", "", t("Turn the page"), t("Then hold still briefly - it is captured automatically.")],
    moving: ["turn", "", t("Turning the page …"), ""], settling: ["wait", "", t("Hold still …"), t("Almost there.")], burst: ["wait", "", t("Capturing …"), ""],
  })[s.state] || ["turn", "", tsrv(s.status), ""];
}
let SAID = "";
function sayInstruction() {                       // spoken guidance: the user looks at the book, not at the screen
  const s = S.scan, st = (S.info || {}).settings || {};
  const text = s.shift_pending && s.status && !muted() ? tsrv(s.status) : "";
  if (text && text !== SAID && (st.speech || (st.sound && ["spine", "cone"].includes(s.shift_pending.kind))) && "speechSynthesis" in window) { const u = new SpeechSynthesisUtterance(text); u.lang = speechLang(); speechSynthesis.speak(u); }
  SAID = text;
}
function paintCaption() {                    // plain words over the live view: what happened and what to do next
  const c = $("#caption"); if (!c) return;
  const s = S.scan, txt = s.running && s.status ? tsrv(s.status) : "";
  const ok = /^Saved|already saved/.test(s.status || ""), ask = /hand|fills the frame|No book|Motion|Hold still/i.test(s.status || "");
  c.textContent = txt; c.className = "caption" + (txt ? " on" : "") + (ok ? " ok" : ask ? " ask" : "");
}
function paintTips() {                     // shown once: how to hold the book gently (dismissed for good with one click)
  const box = $("#tips"); if (!box) return;
  if (localStorage.getItem("tipsSeen")) { box.innerHTML = ""; return; }
  box.innerHTML = `<div class="advice"><div class="adv" style="border-left-color:var(--acc);background:var(--hturn)"><div class="sp"><b>${esc(t("Before you start: be gentle with the book"))}</b>
    <div class="hint">${esc(t("Let the pages curve, do not press the spine flat. Hold a page at its outer edge or use a soft weight, no clamps on old books. Lift pages at the outer corner. More tips are in the wiki."))}</div></div>
    <div class="acts"><button class="b pri" id="tipsOk">${esc(t("Got it"))}</button></div></div></div>`;
  $("#tipsOk").onclick = () => { localStorage.setItem("tipsSeen", "1"); paintTips(); };
}
function paintSuggest() {                  // the program thinks the last capture is a standing spine: one click decides
  const box = $("#suggest"); if (!box) return;
  const sg = S.scan.suggest;
  box.innerHTML = sg ? `<div class="advice"><div class="adv heavy" style="border-left-color:var(--acc);background:var(--hturn)"><div class="sp"><b>${esc(t("This looks like a standing book spine"))}</b>
    <div class="hint">${esc(t("It was saved as a normal page. Capture it as the spine instead?"))}</div></div>
    <div class="acts"><button class="b pri" id="sgYes">${esc(t("Yes, as spine"))}</button><button class="b" id="sgNo">${esc(t("No, it is a page"))}</button></div></div></div>` : "";
  if (sg) { $("#sgYes").onclick = () => api("scan/suggest", "POST", { accept: true }); $("#sgNo").onclick = () => api("scan/suggest", "POST", { accept: false }); }
}
/**
 * Re-render the live parts of the scan view from S.scan. Called on every state event of the engine.
 */
function paintScan() {
  sayInstruction();
  paintMonitor();
  if (S.view !== "scan" || !$("#hero")) return;
  paintTips(); paintSuggest(); paintCaption();
  const s = S.scan, run = !!s.running;
  const [cls, , big, sub] = heroState();
  $("#hero").className = "hero " + cls; $("#hero").innerHTML = `<div><div class="big">${esc(big)}</div><div class="sub">${esc(sub)}</div></div>`;
  if (s.shift_pending) { const b = el(`<button class="b" style="margin-top:6px">${esc(s.shift_pending.kind !== undefined ? t("Finish now") : t("Skip (only one capture)"))}</button>`); b.onclick = () => api("scan/skip_shift", "POST"); $("#hero").lastElementChild.append(b); }
  const nPages = run ? s.pages : (S.info ? S.info.pages : "-"), exp = ((S.info || {}).settings || {}).expected_pages || 0;
  let cntTxt = exp ? t("of {n} pages", { n: exp }) : t("pages");
  if (exp && run && s.rate_per_min && typeof nPages === "number" && nPages < exp) cntTxt += " · " + t("about {m} min left", { m: Math.max(1, Math.round((exp - nPages) / (s.rate_per_min * (s.layout === "double" ? 2 : 1)))) });
  $("#cnt").innerHTML = `${nPages}<small>${esc(cntTxt)}</small>`;
  $("#bMute").textContent = muted() ? t("Sound off") : t("Sound on"); $("#bMute").classList.toggle("on", muted());
  const fc = (S.info || {}).forecast;
  $("#fcInfo").textContent = !fc ? "" : !fc.enough ? t("Disk space is tight: {n} pages still need about {g} GB, {f} GB are free", { n: fc.pages_left, g: fc.need_gb, f: fc.free_gb })
    : fc.next_label && !run ? t("Next printed page number to expect: {n}", { n: fc.next_label }) + " · " + t("room for about {n} more pages", { n: fc.room_pages }) : "";
  $("#fcInfo").style.color = fc && !fc.enough ? "var(--bad)" : ""; $("#fcInfo").style.marginRight = "12px";
  const bg = S.bg, bgOff = ((S.info || {}).settings || {}).background === "off";
  $("#bgPause").classList.toggle("hidden", bgOff); $("#bgPause").textContent = bg && bg.user_paused ? t("Resume background work") : t("Pause background work");
  $("#bgInfo").textContent = bg && bg.user_paused ? t("Background work is paused") : bgOff ? t("Background work is off") : !bg || !bg.total ? "" : bg.paused ? t("Background work waits while capturing") :
    bg.waiting + bg.running ? t("Background: {d} of {n} tasks done", { d: bg.done, n: bg.total }) : t("Background: everything computed so far is ready");
  const mode = run ? s.mode : (S.info ? S.info.settings.mode : "auto");
  document.querySelectorAll("#modeSeg button").forEach((b) => b.classList.toggle("on", b.dataset.m === mode));
  document.querySelectorAll("#kindSeg button").forEach((b) => b.classList.toggle("on", b.dataset.kd === (run ? s.kind : "page")));
  $("#bStart").classList.toggle("hidden", run); $("#bStop").classList.toggle("hidden", !run); $("#bPause").classList.toggle("hidden", !run);
  $("#bPause").textContent = s.paused ? "" + t("Resume") : "" + t("Pause"); $("#bShot").disabled = !run; $("#bUndo").disabled = !run;
  const L = s.light;
  $("#lamp").className = "lamp " + (L ? (L.hints && L.hints.length && L.level === "green" ? "yellow" : L.level) : "");
  $("#lightTxt").textContent = L ? tsrv(L.text) + "  " + t("(brightness {b})", { b: L.brightness }) : t("Light: measured as soon as the camera runs");
  $("#hints").textContent = L ? L.hints.filter((h) => !/^(Switch|Raise|Lower) the lamp/.test(h)).map(tsrv).join("  ·  ") : "";
  $("#mot").style.width = Math.min(100, (s.motion || 0) * 8) + "%";
  document.querySelectorAll("#placeSeg button").forEach((b) => { b.classList.toggle("on", b.dataset.p === S.place); b.disabled = run; });
  $("#placeWrap").classList.toggle("hidden", S.place === "append"); $("#placeN").disabled = run;
  const i = S.info;
  if (i && i.last_scan) { $("#lastImg").src = `/api/${P("images/thumb/" + i.last_scan)}`; $("#lastImg").style.visibility = "visible"; } else if ($("#lastImg")) $("#lastImg").style.visibility = "hidden";
  const where = S.place === "append" ? t("Turn to the spot in the book that comes next.") : S.place === "after" ? t("New pages go after the given position.") : t("The capture of the given page is retaken (the old one stays in the archive).");
  $("#lastTxt").innerHTML = i && i.pages ? `${t("Last scanned: <b>page {n}</b>", { n: i.pages })}${i.last_label ? ` ${esc(t("(printed {l})", { l: i.last_label }))}` : ""}.<br>${esc(where)}` : esc(t("No captures yet - put the book down and start."));
  const d = $("#doneCard");
  if (!run && S.doneSummary) {
    d.classList.remove("hidden");
    d.innerHTML = `${t("<b>Scan finished</b> - {n} captures.", { n: S.doneSummary.captures })}<div class="row" style="margin-top:8px"><button class="b pri" id="dChk">${esc(t("Check now"))}</button><button class="b" id="dPg">${esc(t("View pages"))}</button><button class="b" id="dEx">${esc(t("To the export"))}</button></div>`;
    $("#dChk").onclick = async () => { await api(P("jobs"), "POST", { kind: "check" }); toast(t("Check running …")); go("issues"); };
    $("#dPg").onclick = () => go("pages"); $("#dEx").onclick = () => go("export");
  } else d.classList.add("hidden");
}
// Full-screen monitor: huge page counter + traffic light + status, readable from across the room
/**
 * Full-screen readout (page count, state, lamp) that can be read from the scanning position.
 */
function paintMonitor() {
  let m = $("#monitor");
  if (!S.monitor) { if (m) m.remove(); return; }
  if (!m) { m = el('<div id="monitor" class="monitor"></div>'); m.onclick = () => { S.monitor = false; paintMonitor(); }; document.body.append(m); }
  const s = S.scan, L = s.light, [cls, , big, sub] = heroState();
  const lvl = L ? (L.hints && L.hints.length && L.level === "green" ? "yellow" : L.level) : "";
  m.className = "monitor " + cls;
  m.innerHTML = `<div class="mcount">${s.running ? s.pages : (S.info ? S.info.pages : "-")}</div><div class="mlabel">${esc(t("pages"))}</div>
    <div class="mstat">${esc(big)}</div><div class="msub">${esc(sub)}</div><div class="lamp ${lvl}" style="width:54px;height:54px;margin-top:20px"></div>
    <div class="msub" style="margin-top:30px">${esc(t("Click or press Esc to close"))}</div>`;
}
function renderStrip() {
  const st = $("#strip"); if (!st) return; st.innerHTML = "";
  if (!S.shots.length) { st.innerHTML = `<span class="hint">${esc(t("The captures of this session appear here."))}</span>`; return; }
  S.shots.slice(-14).reverse().forEach((id) => st.append(el(`<img src="/api/${P("images/thumb/" + id)}" title="Scan ${scanId(id)}">`)));
}

// ---------------------------------------------------------------- pages
const SEV_RANK = { error: 3, warn: 2, info: 1 };
/**
 * Page overview: thumbnails with findings, filters and selection mode for stitching fold-outs.
 */
async function viewPages() {
  const v = $("#v-pages"); if (!need()) { v.innerHTML = ""; return; }
  const [pages, issues] = await Promise.all([api(P("pages")), api(P("issues"))]);
  S.pages = pages; S.issues = issues; badge();
  const sev = {}; issues.forEach((i) => { if (!sev[i.pos] || SEV_RANK[i.severity] > SEV_RANK[sev[i.pos]]) sev[i.pos] = i.severity; });
  if (!pages.length) { v.innerHTML = `<div class="card empty"><div class="big">${esc(t("No pages yet"))}</div>${esc(t("Scan the first pages - they appear here."))}<br><br><button class="b pri" onclick="go('scan')">${esc(t("To scanning"))}</button></div>`; return; }
  v.innerHTML = `<div class="row"><h2 style="margin:0">${esc(t("Pages ({n})", { n: pages.length }))}</h2><span class="sp"></span>
    <button class="b ${S.selecting ? "pri" : ""}" id="selBtn" title="${esc(t("Select pages to stitch several captures of a map/poster into one image"))}">${esc(t("Select"))}</button>
    <button class="b pri" id="stitchBtn" ${S.selecting ? "" : 'style="display:none"'}>${esc(t("Stitch into one image"))} (<span id="selN">0</span>)</button>
    <div class="seg" id="fltSeg"><button data-f="all" class="on">${esc(t("All"))}</button><button data-f="bad">${esc(t("Flagged"))} (${Object.keys(sev).length})</button><button data-f="retake">${esc(t("Retake"))} (${pages.filter((p) => p.overrides.mark === "retake").length})</button></div>
    <label style="flex-direction:row;align-items:center;gap:6px">${esc(t("Find in this book"))}<input id="findQ" size="18" placeholder="${esc(t("word or phrase"))}"></label>
    <label style="flex-direction:row;align-items:center;gap:6px">${esc(t("Go to page"))}<input id="goPg" type="number" min="1" max="${pages.length}" style="width:80px"></label>
    <div class="seg" id="imgSeg"><button data-k="thumb" class="on">${esc(t("Raw image"))}</button><button data-k="page">${esc(t("Page"))}</button></div></div>
    <div id="findRes"></div>
    <div class="hint" style="margin-top:6px">${esc(t("Tip: drag a page onto another one to move it."))}</div>
    <div class="grid pages" id="pgrid" style="margin-top:10px"></div>`;
  $("#findQ").onkeydown = async (e) => {
    if (e.key !== "Enter") return;
    const q = e.target.value.trim(); S.hl = q.length >= 2 ? q : null;
    if (!S.hl) { $("#findRes").innerHTML = ""; return; }
    const rows = await api(P("find") + "?q=" + encodeURIComponent(q)).catch(() => []);
    $("#findRes").innerHTML = `<div class="card" style="margin-top:10px">${rows.length ? `<div class="hint">${esc(t("{n} pages contain it", { n: rows.length }))}</div><div class="row" style="gap:6px;margin-top:6px">${rows.slice(0, 80).map((r) => `<button class="b" data-fp="${r.pos}">${esc(t("Page {n}", { n: r.pos }))}${r.label ? " (" + esc(r.label) + ")" : ""} ×${r.count}</button>`).join("")}</div>` : esc(t("Nothing found (the text comes from the last export with OCR)."))}</div>`;
    $("#findRes").querySelectorAll("[data-fp]").forEach((b) => (b.onclick = () => { const pg = S.pages[Number(b.dataset.fp) - 1]; if (pg) pageDetail(pg, "render"); }));
  };
  let kind = "thumb", flt = "all";
  const updSel = () => { $("#selN").textContent = S.sel.size; $("#stitchBtn").disabled = S.sel.size < 2; };
  const CHUNK = 150; let rendered = 0, io = null;      // long books: cards are added in blocks while scrolling
  const draw = (upto = CHUNK) => {
    const g = $("#pgrid"); g.innerHTML = ""; rendered = 0;
    S.shown = pages.filter((p) => flt === "all" || (flt === "retake" ? p.overrides.mark === "retake" : sev[p.pos]));
    more(upto);
  };
  const more = (upto) => {
    const g = $("#pgrid"); if (io) io.disconnect(); g.querySelectorAll(".sentinel").forEach((x) => x.remove());
    S.shown.slice(rendered, upto).forEach((p) => {
      const src = kind === "thumb" ? `/api/${P("images/thumb/" + p.key)}` : `/api/${P("images/page/" + p.key)}?w=320`;
      const mark = p.overrides.mark === "retake" ? t("retake") : p.overrides.mark === "keep" ? t("keep") : p.overrides.stitch || p.overrides.stitch_into ? t("stitched") : p.mode === "fullbleed" ? t("full page") : p.mode === "spread" ? t("double") : "";
      const c = el(`<div class="pg ${S.sel.has(p.pos) ? "sel" : ""}" draggable="${S.selecting ? "false" : "true"}"><img loading="lazy" src="${src}" onerror="this.style.opacity=.2"><div class="t"><b>${p.pos}</b><span>${p.label ? esc(t("p. {l}", { l: p.label })) + (p.label_conf < 0.6 ? "?" : "") : "-"}</span><span style="color:var(--dim)">${esc(p.part === "L" ? t("left") : p.part === "R" ? t("right") : p.part)}${p.type ? " · " + esc(p.type) : ""} ${mark}</span></div>${sev[p.pos] ? `<span class="dot ${sev[p.pos]}"></span>` : ""}</div>`);
      c.onclick = () => { if (S.selecting) { S.sel.has(p.pos) ? S.sel.delete(p.pos) : S.sel.add(p.pos); c.classList.toggle("sel"); updSel(); } else pageDetail(p); };
      c.ondragstart = (e) => e.dataTransfer.setData("text/plain", String(p.pos));
      c.ondragover = (e) => { e.preventDefault(); c.classList.add("drop"); };
      c.ondragleave = () => c.classList.remove("drop");
      c.ondrop = async (e) => {
        e.preventDefault(); c.classList.remove("drop");
        const from = Number(e.dataTransfer.getData("text/plain")); if (!from || from === p.pos) return;
        // "after" counts positions without the moved page: place it right before the drop target
        await api(P(`pages/${from}/move`), "POST", { after: p.pos - 1 - (from < p.pos ? 1 : 0) });
        toast(t("Page {a} moved before page {b}", { a: from, b: p.pos }), "ok"); viewPages();
      };
      g.append(c);
    });
    rendered = Math.min(upto, S.shown.length);
    if (rendered < S.shown.length) {
      const sn = el(`<div class="sentinel hint" style="grid-column:1/-1;text-align:center">${esc(t("{a} of {b} pages shown - scroll for more", { a: rendered, b: S.shown.length }))}</div>`); g.append(sn);
      io = new IntersectionObserver((en) => { if (en.some((x) => x.isIntersecting)) more(rendered + CHUNK); }, { rootMargin: "600px" }); io.observe(sn);
    }
    updSel();
  };
  $("#imgSeg").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; kind = b.dataset.k; document.querySelectorAll("#imgSeg button").forEach((x) => x.classList.toggle("on", x === b)); draw(); };
  $("#fltSeg").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; flt = b.dataset.f; document.querySelectorAll("#fltSeg button").forEach((x) => x.classList.toggle("on", x === b)); draw(); };
  $("#goPg").onchange = () => {
    const n = Number($("#goPg").value); if (!n || n < 1) return;
    flt = "all"; document.querySelectorAll("#fltSeg button").forEach((x) => x.classList.toggle("on", x.dataset.f === "all")); draw(n + CHUNK);
    const at = [...$("#pgrid").children].find((c) => c.querySelector && c.querySelector("b") && Number(c.querySelector("b").textContent) === n);
    if (at) { at.scrollIntoView({ block: "center" }); at.classList.add("flash"); }
  };
  $("#selBtn").onclick = () => { S.selecting = !S.selecting; S.sel.clear(); viewPages(); };
  $("#stitchBtn").onclick = async () => {
    const pos = [...S.sel].sort((a, b) => a - b); if (pos.length < 2) return;
    await api(P(`pages/${pos[0]}/stitch`), "POST", { positions: pos.slice(1) });
    S.selecting = false; S.sel.clear(); toast(t("Stitched - takes effect on the next export"), "ok"); viewPages();
  };
  draw();
}
const MODE_LABELS = () => ({ spine: t("Book spine"), glossy: t("Glossy page"), cover: t("Book cover"), auto: t("automatic"), normal: t("normal page"), fullbleed: t("Full page / poster"), spread: t("Double page (one image)") });
// sorting through a book: P keep, X retake, U clear; after each mark the next page opens (like culling photos)
async function markPage(p, value) {
  const r = await api(P(`pages/${p.pos}/mark`), "POST", { value });
  S.pages = r.pages; const now = S.pages[p.pos - 1]; if (now) S.cur = now;
  const list = S.shown && S.shown.length ? S.shown : S.pages, k = list.findIndex((x) => x.pos === p.pos) + 1;
  if (list[k]) pageDetail(S.pages[list[k].pos - 1], S.hl ? "render" : undefined); else { closeModal(); if (S.view === "pages") viewPages(); }
}
// two captures of the same page side by side: keep one, the other goes to the trash (and can be taken back)
function duplicateCompare(p, otherScan) {
  const q = S.pages.find((x) => x.scan === Number(otherScan) && x.part === p.part) || S.pages.find((x) => x.scan === Number(otherScan));
  if (!q) { toast(t("The other capture is not in the book any more"), "bad"); return; }
  const side = (pg) => `<div style="flex:1;min-width:0"><div class="row"><b>${esc(t("Page {n}", { n: pg.pos }))} · ${scanId(pg.scan)}</b><span class="sp"></span><button class="b pri" data-keep="${pg.pos}">${esc(t("Keep this one"))}</button></div><img class="big" src="/api/${P("images/page/" + pg.key)}?w=900"></div>`;
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Same page twice"))}</h2><span class="sp"></span><button class="b" id="dupBack">${esc(t("Back"))}</button></div><div class="row" style="gap:10px;align-items:flex-start;margin-top:10px">${side(p)}${side(q)}</div>`);
  $("#dupBack").onclick = () => pageDetail(p);
  document.querySelectorAll("#modalBody [data-keep]").forEach((b) => (b.onclick = async () => {
    const drop = Number(b.dataset.keep) === p.pos ? q : p;
    await api(P(`pages/${drop.pos}/delete`), "POST", { whole_capture: true });
    closeModal(); viewPages();
    toast(t("Page moved to the trash"), "", { label: t("Undo"), fn: async () => { await api(P("restore"), "POST", { scan: drop.scan }); viewPages(); } });
  }));
}
// correct the recognised text by hand: click a word on the page, type, Enter. Doubtful words are outlined; kept in the project,
// applied on the next export (the text layer of the PDFs, the full text and the EPUB follow)
async function textView(p) {
  const box = $("#dView");
  box.innerHTML = `<div class="hint">${esc(t("Loading the text …"))}</div>`;
  const d = await api(P(`text/${p.pos}/words`)).catch(() => null);
  if (!d || !d.ready) { box.innerHTML = `<div class="card">${esc(t("The text of this page has not been read yet - export the book first."))}</div>`; return; }
  box.innerHTML = `<div class="row" style="margin-bottom:6px"><span class="hint">${esc(t("Click a word to correct it. Outlined: the recognition was unsure. Green: corrected by you."))}</span><span class="sp"></span><button class="b" id="tSecond">${esc(t("Second opinion"))}</button></div>
    <div class="txt"><img class="big" src="/api/${P("images/page/" + p.key)}?w=1400"><div class="tw"></div></div>`;
  const layer = box.querySelector(".tw");
  const alt = {};                          // second opinion: word index -> the other reading
  const paint = () => { layer.innerHTML = d.words.map((w, n) => `<i data-n="${n}" class="${w[7] ? "fix" : alt[w[0]] ? "alt" : w[2] < 80 ? "doubt" : ""}" title="${esc(alt[w[0]] ? w[1] + " / " + alt[w[0]] : w[1])}" style="left:${w[3] * 100}%;top:${w[4] * 100}%;width:${(w[5] - w[3]) * 100}%;height:${(w[6] - w[4]) * 100}%"></i>`).join(""); };
  paint();
  $("#tSecond").onclick = async () => {
    const b = $("#tSecond"); b.disabled = true; b.textContent = t("Reading again …");
    const r = await api(P(`text/${p.pos}/second`)).catch(() => null);
    b.disabled = false; b.textContent = t("Second opinion");
    if (!r || !r.ready) return toast(t("No second reading possible - export the book first"), "bad");
    r.diff.forEach((x) => (alt[x[0]] = x[2])); paint();
    toast(r.diff.length ? t("{n} words read differently the second time (purple)", { n: r.diff.length }) : t("Both readings agree"), "ok");
  };
  layer.onclick = (e) => {
    const el_ = e.target.closest("i"); if (!el_) return; const w = d.words[+el_.dataset.n];
    layer.querySelectorAll("input,label.nm,button.sg").forEach((x) => x.remove());
    const inp = document.createElement("input"); inp.value = w[1]; inp.className = "wi";
    inp.style.cssText = `left:${w[3] * 100}%;top:${Math.min(w[6] * 100, 96)}%;min-width:${Math.max((w[5] - w[3]) * 100, 8)}%`;
    const nm = el(`<label class="nm" style="left:${w[3] * 100}%;top:calc(${Math.min(w[6] * 100, 96)}% + 30px)"><input type="checkbox"> ${esc(t("a name: leave it alone from now on"))}</label>`);
    layer.append(inp, nm); inp.focus(); inp.select();
    if (alt[w[0]]) { const sg = el(`<button class="b sg" style="left:${w[3] * 100}%;top:calc(${Math.min(w[6] * 100, 96)}% + 54px)">${esc(t("Other reading"))}: ${esc(alt[w[0]])}</button>`); sg.onclick = (ev) => { ev.stopPropagation(); inp.value = alt[w[0]]; inp.focus(); }; layer.append(sg); }
    const stop = (ev) => ev.stopPropagation();
    inp.onclick = stop; nm.onclick = stop;
    inp.onkeydown = async (ev) => {
      ev.stopPropagation();
      if (ev.key === "Escape") { inp.remove(); nm.remove(); return; }
      if (ev.key !== "Enter") return;
      const text = inp.value.trim(); if (!text || /\s/.test(text)) { toast(t("One word, no spaces"), "bad"); return; }
      await api(P(`text/${p.pos}/word`), "POST", { index: w[0], original: w[8], text, name: nm.querySelector("input").checked });
      w[1] = text; w[7] = text !== w[8]; w[2] = 100; paint(); toast(t("Saved - takes effect on the next export"), "ok");
    };
  };
}
/**
 * Modal for one page: image variants, findings and all per-page actions, with previous/next navigation.
 */
function pageDetail(p, view) {
  S.cur = p; setHash({ page: p.pos });
  const iss = S.issues.filter((i) => i.pos === p.pos);
  const headPos = p.overrides.stitch_into ? (S.pages.find((x) => x.key === p.overrides.stitch_into) || {}).pos : p.overrides.stitch ? p.pos : null;
  openModal(`<div class="row"><button class="b" id="dPrev">‹</button><button class="b" id="dNext">›</button><h2 style="margin:0">${esc(t("Page {n}", { n: p.pos }))}${p.label ? " " + esc(t("(printed {l})", { l: p.label })) : ""} · ${scanId(p.scan)} ${esc(p.part)}</h2><span class="sp"></span><button class="b" onclick="closeModal()">${esc(t("Close"))}</button></div>
  <div class="seg" id="dSeg" style="margin:10px 0"><button data-k="page" class="on">${esc(t("Page (dewarped)"))}</button><button data-k="render">${esc(t("Output (color)"))}</button><button data-k="raw">${esc(t("Raw image"))}</button><button data-k="analysis">${esc(t("Analysis"))}</button><button data-k="compare">${esc(t("Compare"))}</button><button data-k="text">${esc(t("Text"))}</button></div>
  <div id="dView"><img class="big" id="dImg" src="/api/${P("images/page/" + p.key)}?w=1400"></div>
  ${iss.length ? `<h3>${esc(t("Findings"))}</h3>${iss.map((i) => { const x = issueText(i); return `<div><span class="sev ${i.severity}"></span> ${esc(x.message)} <span style="color:var(--dim)">${esc(x.action)}</span></div>`; }).join("")}${iss.some((i) => i.code === "duplicate_image" && i.params && i.params.other) ? `<div style="margin-top:8px"><button class="b pri" id="dDup">${esc(t("Compare with the duplicate"))}</button></div>` : ""}` : ""}
  <h3>${esc(t("Actions"))}</h3><div class="row">
    <label>${esc(t("Printed page number"))}<input id="dLab" value="${esc(p.overrides.label || "")}" size="8" placeholder="auto"></label>
    <label title="${esc(t("normal: text page · full page: full-bleed/poster, no border cleanup · double page: picture across both pages, not split at the gutter"))}">${esc(t("Mode"))}<select id="dMode">${["auto", "normal", "fullbleed", "spread", "glossy", "cover", "spine"].map((m) => `<option value="${m}" ${(p.mode || "auto") === m ? "selected" : ""}>${esc(MODE_LABELS()[m])}</option>`).join("")}</select></label>
    <label>${esc(t("Type"))}<select id="dTyp">${["auto", "text", "mixed", "image", "chapter", "blank", "toc"].map((m) => `<option ${((p.overrides.ptype || "auto") === m) ? "selected" : ""}>${m}</option>`).join("")}</select></label>
    <button class="b" id="dSave">${esc(t("Apply"))}</button>
    <label>${esc(t("Take mode and type over to"))}<select id="dScope"><option value="following">${esc(t("this and all following pages"))}</option><option value="every_other">${esc(t("every other page from here"))}</option><option value="same_side">${esc(t("the same side from here on"))}</option><option value="all">${esc(t("all pages"))}</option></select></label>
    <button class="b" id="dApplyTo">${esc(t("Apply to these"))}</button>
    <label>${esc(t("Move to position"))}<input id="dMove" size="5"></label><button class="b" id="dMoveGo">${esc(t("Move"))}</button><span class="sp"></span>
    ${headPos ? `<button class="b" id="dUnstitch">${esc(t("Undo stitching"))}</button>` : ""}
    <button class="b pri" id="dRescan">${esc(t("Rescan"))}</button><button class="b bad" id="dDel">${esc(t("Delete"))}</button></div>
    <h3>${esc(t("Notes"))}</h3><div id="dNotes"></div>
    <div class="row" style="margin-bottom:6px;gap:6px"><button class="b" id="dMark">${esc(t("Mark an area"))}</button><span class="hint">${esc(t("Drag over the output picture; the text below goes with the marking."))}</span></div>
    <div class="row" style="gap:6px;align-items:flex-start"><textarea id="dNoteQ" rows="2" placeholder="${esc(t("Quote from the page (optional)"))}" style="flex:1"></textarea><textarea id="dNoteT" rows="2" placeholder="${esc(t("Your note"))}" style="flex:1"></textarea><button class="b pri" id="dNoteAdd">${esc(t("Add note"))}</button></div>
    <div class="row" style="margin-top:8px;gap:6px"><span class="hint">${esc(t("Sort"))}:</span><button class="b" data-mk="keep">${esc(t("Keep"))} (P)</button><button class="b" data-mk="retake">${esc(t("Retake"))} (X)</button><button class="b" data-mk="none">${esc(t("Clear"))} (U)</button>
      <span class="hint">${p.overrides.mark === "retake" ? esc(t("marked: retake")) : p.overrides.mark === "keep" ? esc(t("marked: keep")) : ""}</span></div>`);
  if ($("#dDup")) $("#dDup").onclick = () => duplicateCompare(p, iss.find((i) => i.code === "duplicate_image").params.other);
  document.querySelectorAll("#modalBody [data-mk]").forEach((b) => (b.onclick = () => markPage(p, b.dataset.mk)));
  const paintNotes = async () => {
    const all = await api(P("notes")).catch(() => []); const mine = all.filter((n) => n.key === p.key);
    $("#dNotes").innerHTML = mine.map((n) => `<div class="card" style="margin-bottom:6px">${n.quote ? `<i>“${esc(n.quote)}”</i><br>` : ""}${esc(n.text || t("marked area"))} <span class="hint">${esc(n.time)}</span> <button class="b" data-nd="${n.id}">${esc(t("Delete"))}</button></div>`).join("");
    $("#dNotes").querySelectorAll("[data-nd]").forEach((b) => (b.onclick = async () => { await api(P("notes/" + b.dataset.nd), "DELETE"); paintNotes(); }));
    S.marks = mine; paintMarks();
  };
  paintNotes();
  $("#dMark").onclick = () => {
    const out = document.querySelector('#dSeg [data-k="render"]'); if (!out.classList.contains("on")) out.click();
    markArea(async (rect) => {
      await api(P("notes"), "POST", { key: p.key, text: $("#dNoteT").value.trim(), quote: $("#dNoteQ").value.trim(), rect });
      $("#dNoteT").value = ""; $("#dNoteQ").value = ""; paintNotes(); toast(t("Marking saved - it goes into the next export"), "ok");
    });
  };
  $("#dNoteAdd").onclick = async () => {
    const text = $("#dNoteT").value.trim(); if (!text) return toast(t("Write a note first"), "bad");
    await api(P("notes"), "POST", { key: p.key, text, quote: $("#dNoteQ").value.trim() });
    $("#dNoteT").value = ""; $("#dNoteQ").value = ""; paintNotes(); toast(t("Note saved - it goes into the next export (notes and cards)"), "ok");
  };
  const nav = (d) => { const list = S.shown && S.shown.length ? S.shown : S.pages; const k = list.findIndex((x) => x.pos === p.pos) + d; if (list[k]) pageDetail(list[k], S.hl ? "render" : undefined); };
  $("#dPrev").onclick = () => nav(-1); $("#dNext").onclick = () => nav(1);
  $("#dSeg").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    document.querySelectorAll("#dSeg button").forEach((x) => x.classList.toggle("on", x === b));
    const k = b.dataset.k;
    if (k === "compare") return compareView(p);
    if (k === "text") return textView(p);
    const id = k === "raw" || k === "analysis" ? p.scan : p.key;
    $("#dView").innerHTML = `<img class="big" id="dImg" src="/api/${P("images/" + k + "/" + id)}?w=1400">`;
    if (k === "render") { showHits(p); paintMarks(); }
  };
  if (view === "render") { const b = document.querySelector('#dSeg [data-k="render"]'); if (b) b.click(); }
  $("#dApplyTo").onclick = async () => {              // the first double page right, then the rest of the book the same way - any page can still differ
    if ($("#dMode").value !== (p.mode || "auto")) await api(P(`pages/${p.pos}/mode`), "POST", { mode: $("#dMode").value });
    await api(P(`pages/${p.pos}/type`), "POST", { type: $("#dTyp").value });
    const r = await api(P(`pages/${p.pos}/apply`), "POST", { scope: $("#dScope").value, fields: ["mode", "type"] });
    S.pages = r.pages; toast(t("{n} pages changed - takes effect on the next export", { n: r.changed.length }), "ok"); closeModal(); viewPages();
  };
  $("#dSave").onclick = async () => {
    await api(P(`pages/${p.pos}/label`), "POST", { label: $("#dLab").value });
    await api(P(`pages/${p.pos}/type`), "POST", { type: $("#dTyp").value });
    if ($("#dMode").value !== (p.mode || "auto")) await api(P(`pages/${p.pos}/mode`), "POST", { mode: $("#dMode").value });
    toast(t("Saved - takes effect on the next export"), "ok"); closeModal(); viewPages();
  };
  $("#dMoveGo").onclick = async () => {
    await api(P(`pages/${p.pos}/move`), "POST", { after: Number($("#dMove").value) }); closeModal(); viewPages();
    const to = Number($("#dMove").value);                       // undo: back to where it was
    toast(t("Page moved"), "", { label: t("Undo"), fn: async () => { await api(P(`pages/${to + 1}/move`), "POST", { after: p.pos - 1 }); viewPages(); } });
  };
  $("#dDel").onclick = async () => {                           // no question: it goes to the trash and can be taken back
    await api(P(`pages/${p.pos}/delete`), "POST", {}); closeModal(); viewPages();
    toast(t("Page moved to the trash"), "", { label: t("Undo"), fn: async () => { await api(P("restore"), "POST", { scan: p.scan, part: p.part }); viewPages(); } });
  };
  $("#dRescan").onclick = () => { closeModal(); S.place = "replace"; go("scan"); setTimeout(() => { $("#placeN").value = p.pos; paintScan(); toast(t("Replacing page {n}: start the scan", { n: p.pos })); }, 80); };
  if (headPos) $("#dUnstitch").onclick = async () => { await api(P(`pages/${headPos}/stitch`), "POST", { clear: true }); toast(t("Stitching undone"), "ok"); closeModal(); viewPages(); };
}
// The found word on the page picture: boxes in shares of the page, laid over the output picture
async function showHits(p) {
  if (!S.hl) return;
  const r = await api(P("hits") + "?key=" + encodeURIComponent(p.key) + "&q=" + encodeURIComponent(S.hl)).catch(() => ({ boxes: [] }));
  const v = $("#dView"); if (!v || !r.boxes.length) return;
  v.style.position = "relative";
  v.insertAdjacentHTML("beforeend", r.boxes.map((b) => `<i class="hit" style="left:${b[0] * 100}%;top:${b[1] * 100}%;width:${(b[2] - b[0]) * 100}%;height:${(b[3] - b[1]) * 100}%"></i>`).join(""));
}
/** Lay the marked areas of the open page over the output picture (not over the other picture variants). */
function paintMarks() {
  const v = $("#dView"); if (!v) return;
  v.querySelectorAll("i.mark").forEach((x) => x.remove());
  if (!document.querySelector('#dSeg [data-k="render"].on')) return;
  v.style.position = "relative";
  v.insertAdjacentHTML("beforeend", (S.marks || []).filter((n) => n.rect).map((n) => `<i class="mark" title="${esc(n.text)}" style="left:${n.rect[0] * 100}%;top:${n.rect[1] * 100}%;width:${(n.rect[2] - n.rect[0]) * 100}%;height:${(n.rect[3] - n.rect[1]) * 100}%"></i>`).join(""));
}
/** Let the user drag one rectangle over the picture; `done` gets it as shares of the picture [x0, y0, x1, y1]. */
function markArea(done) {
  const v = $("#dView"); if (!v) return;
  v.style.position = "relative";
  const layer = el('<div class="marking"></div>'); v.append(layer);
  const at = (e) => { const r = layer.getBoundingClientRect(); return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]; };
  layer.onpointerdown = (e) => {
    e.preventDefault(); layer.setPointerCapture(e.pointerId);
    const from = at(e), box = el('<i class="mark"></i>'); layer.append(box);
    const span = (to) => [Math.min(from[0], to[0]), Math.min(from[1], to[1]), Math.max(from[0], to[0]), Math.max(from[1], to[1])];
    layer.onpointermove = (m) => { const [a, b, c, d] = span(at(m)); box.style.cssText = `left:${a * 100}%;top:${b * 100}%;width:${(c - a) * 100}%;height:${(d - b) * 100}%`; };
    layer.onpointerup = async (u) => {
      const rect = span(at(u)); layer.remove();
      if (rect[2] - rect[0] > 0.01 && rect[3] - rect[1] > 0.01) await done(rect);
    };
  };
}
// Before/after comparison: raw image below, processed page above, a slider reveals one or the other
function compareView(p) {
  $("#dView").innerHTML = `<div class="cmp"><img class="big" src="/api/${P("images/raw/" + p.scan)}?w=1400"><img class="big top" id="cmpTop" src="/api/${P("images/page/" + p.key)}?w=1400"></div>
    <input type="range" min="0" max="100" value="50" id="cmpR" style="width:100%;margin-top:8px"><div class="row hint"><span>${esc(t("Raw image"))}</span><span class="sp"></span><span>${esc(t("Page"))}</span></div>`;
  const upd = () => { $("#cmpTop").style.clipPath = `inset(0 0 0 ${$("#cmpR").value}%)`; };
  $("#cmpR").oninput = upd; upd();
}
window.closeModal = closeModal; window.go = go; window.banner = banner;

// ---------------------------------------------------------------- findings
async function paintTimeline(box) {         // what the scan did: captures, refusals with the reason, second-shot procedures
  const rows = await api(P("timeline")).catch(() => []);
  if (!rows.length) return;
  const mmss = (x) => `${Math.floor(x / 60)}:${String(Math.round(x % 60)).padStart(2, "0")}`;
  const label = (r) => r.kind === "saved" ? t("Captured") : r.kind === "refused" ? tsrv(r.text) : r.kind === "decision" ? r.text : r.kind.replace(/_/g, " ");
  const detail = (r) => r.kind === "saved" ? (() => { try { const d = JSON.parse(r.text); return t("Scan {n}", { n: d.scan }) + " · " + d.pages + " " + t("pages"); } catch { return ""; } })() : r.kind === "refused" || r.kind === "decision" ? "" : r.text;
  box.insertAdjacentHTML("beforeend", `<details class="card" style="margin-top:14px"><summary><b>${esc(t("Session timeline"))}</b> <span class="hint">${esc(t("What the scan did: captures, refusals with the reason, second shots."))}</span></summary>
    <table style="margin-top:8px"><tr><th>${esc(t("Time"))}</th><th>${esc(t("What"))}</th><th></th></tr>${rows.map((r) => `<tr><td>${mmss(r.t)}${r.until > r.t ? " - " + mmss(r.until) : ""}</td><td>${esc(label(r))}${r.n > 1 ? ` <span class="hint">× ${r.n}</span>` : ""}</td><td class="hint">${esc(detail(r))}</td></tr>`).join("")}</table></details>`);
}
// How even the copy is: paper brightness of every capture as a line, the ones that stand out marked
async function paintEven() {
  const d = await api(P("evenness")).catch(() => null);
  const pts = d ? d.captures.filter((c) => c.brightness) : [];
  if (!d || !d.summary || pts.length < 5) return;
  const W = 600, H = 56, lo = Math.min(...pts.map((c) => c.brightness), d.summary.brightness - 20), hi = Math.max(...pts.map((c) => c.brightness), d.summary.brightness + 20);
  const x = (i) => (i / (pts.length - 1)) * W, y = (v) => H - ((v - lo) / (hi - lo)) * H;
  const line = pts.map((c, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(c.brightness).toFixed(1)}`).join("");
  const dots = pts.map((c, i) => (Math.abs(c.brightness - d.summary.brightness) > 18 ? `<circle cx="${x(i).toFixed(1)}" cy="${y(c.brightness).toFixed(1)}" r="3" fill="var(--warn)"/>` : "")).join("");
  const box = el(`<div class="card" style="margin-top:14px"><b>${esc(t("Evenness of the copy"))}</b> <span class="hint">${esc(t("Paper brightness of every capture; marked: clearly different, {n} of {m}", { n: d.summary.outliers, m: d.summary.n }))}</span>
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" style="width:100%;height:64px;margin-top:8px"><path d="${line}" fill="none" stroke="var(--acc)" stroke-width="1.5" vector-effect="non-scaling-stroke"/>${dots}</svg></div>`);
  const ib = $("#ibody"); if (ib) ib.insertAdjacentElement("beforebegin", box);
}
async function paintHealth() {
  const d = await api(P("health")).catch(() => null);
  if (!d || d.overall === "none") return;
  const name = { complete: "Complete", order: "In order", sharp: "Sharp", even: "Even", readable: "Readable", clean: "Clean" };
  const mark = { ok: "ok", warn: "check", bad: "problem", none: "not measured" };
  const chips = d.rows.map((r) => `<span class="chip hl ${r.level}" title="${esc(r.value === null ? "" : String(r.value) + (r.key === "readable" ? " %" : ""))}">${esc(t(name[r.key]))}: ${esc(t(mark[r.level]))}</span>`).join(" ");
  const box = el(`<div class="card" style="margin-top:14px"><b>${esc(t("Health of this copy"))}</b> <span class="chip hl ${d.overall}">${esc(t(mark[d.overall]))}</span><div class="row" style="margin-top:8px;gap:6px;flex-wrap:wrap">${chips}</div></div>`);
  const ib = $("#ibody"); if (ib) ib.insertAdjacentElement("beforebegin", box);
}
// the findings as an inbox: tick them off, jump to the next open one (N), nothing is lost when you leave the view
const issueId = (i) => i.code + "|" + i.key;
const doneSet = () => new Set(JSON.parse(localStorage.getItem("issues_done:" + S.project) || "[]"));
const isDone = (i) => doneSet().has(issueId(i));
function markDone(list, on = true) { const d = doneSet(); list.forEach((i) => (on ? d.add(issueId(i)) : d.delete(issueId(i)))); localStorage.setItem("issues_done:" + S.project, JSON.stringify([...d])); }
const openIssues = () => S.issues.filter((i) => i.severity !== "info" && !isDone(i)).sort((a, b) => a.pos - b.pos);
async function nextProblem(dir = 1) {
  const list = openIssues(); if (!list.length) { toast(t("Nothing open - all findings are done"), "ok"); return; }
  const here = S.cur && !$("#modal").classList.contains("hidden") ? S.cur.pos : S.lastProblem || 0;
  const k = dir > 0 ? list.find((i) => i.pos > here) || list[0] : [...list].reverse().find((i) => i.pos < here) || list[list.length - 1];
  S.pages = await api(P("pages")); const pg = S.pages[k.pos - 1]; S.lastProblem = k.pos;
  if (pg) pageDetail(pg);
}
// what keeps coming back: the findings that occur on several pages, with the suggestion - fix the cause once instead of page by page
function paintCommon(issues) {
  const by = {};
  issues.filter((i) => i.severity !== "info" && !isDone(i)).forEach((i) => ((by[i.code] = by[i.code] || []).push(i)));
  const top = Object.values(by).filter((l) => l.length >= 3).sort((a, b) => b.length - a.length).slice(0, 3);
  if (!top.length) return;
  const box = el(`<div class="card" style="margin-top:14px"><b>${esc(t("What keeps coming back"))}</b><ul class="steps" style="margin-top:8px">${top.map((l) => { const x = issueText(l[0]); return `<li><b>${esc(t("{n} pages", { n: l.length }))}</b>: ${esc(x.message.replace(/\d+([.,]\d+)?/g, "…"))}${x.action ? ` <span class="hint">- ${esc(x.action)}</span>` : ""}</li>`; }).join("")}</ul></div>`);
  const ib = $("#ibody"); if (ib) ib.insertAdjacentElement("beforebegin", box);
}
/**
 * Check view: health card, evenness, recurring problems and the filterable list of findings.
 */
async function viewIssues() {
  const v = $("#v-issues"); if (!need()) { v.innerHTML = ""; return; }
  const issues = await api(P("issues")); S.issues = issues; badge();
  if (!(S.info && S.info.pages)) { await refreshInfo(); if (!(S.info && S.info.pages)) return emptyBook(v, t("The check looks at scanned pages - there are none yet.")); }
  v.innerHTML = `<div class="row"><h2 style="margin:0">${esc(t("Check"))}</h2><span class="sp"></span><button class="b pri" id="chk">${esc(t("Check pages"))}</button></div><div id="ibody" style="margin-top:14px"></div>`;
  $("#chk").onclick = async () => { await api(P("jobs"), "POST", { kind: "check" }); toast(t("Check running …")); };
  paintHealth(); paintEven(); paintCommon(issues);
  const b = $("#ibody");
  if (!issues.length) { b.innerHTML = `<div class="card">${esc(t("No findings (or not checked yet - “Check pages”)."))}</div>`; return; }
  const fl = { sev: "warn", q: "", limit: 150, done: false };
  const paintIssues = () => {
  const text = fl.q.toLowerCase();
  const rows = issues.filter((i) => (fl.sev === "all" || (fl.sev === "warn" ? i.severity !== "info" : i.severity === "error")) && (!text || (issueText(i).message + " " + i.pos + " " + (i.label || "")).toLowerCase().includes(text)) && (fl.done || !isDone(i)));
  b.innerHTML = `<div class="row" style="margin-bottom:10px"><div class="seg" id="isev"><button data-s="error" class="${fl.sev === "error" ? "on" : ""}">${esc(t("Errors"))}</button><button data-s="warn" class="${fl.sev === "warn" ? "on" : ""}">${esc(t("Errors and warnings"))}</button><button data-s="all" class="${fl.sev === "all" ? "on" : ""}">${esc(t("All"))}</button></div>
    <input id="iq" placeholder="${esc(t("Search findings"))}" value="${esc(fl.q)}"><span class="hint">${esc(t("{a} of {b} findings", { a: Math.min(rows.length, fl.limit), b: rows.length }))}</span>
    <span class="sp"></span><span class="hint">${esc(t("{n} open", { n: openIssues().length }))}</span><button class="b" id="inext">${esc(t("Next problem"))} (N)</button>
    <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="idone" ${fl.done ? "checked" : ""}> ${esc(t("show done"))}</label></div>
  <div class="card"><table><tr><th></th><th>${esc(t("Pos."))}</th><th>${esc(t("Page"))}</th><th>Scan</th><th>${esc(t("Problem"))}</th><th>${esc(t("Suggestion"))}</th><th></th></tr>${rows.slice(0, fl.limit).map((i) => {
    const x = issueText(i);
    return `<tr class="${isDone(i) ? "done" : ""}"><td><span class="sev ${i.severity}"></span></td><td>${i.pos}</td><td>${esc(i.label || "-")}</td><td>${scanId(i.capture)}</td><td>${esc(x.message)}</td><td>${esc(x.action)}</td>
     <td style="white-space:nowrap">${i.files.analysis ? `<a class="b" target="_blank" href="/api/${P("images/analysis/" + i.capture)}">${esc(t("Analysis"))}</a> ` : ""}<a class="b" target="_blank" href="/api/${P("images/raw/" + i.capture)}">${esc(t("Raw"))}</a>
     ${i.severity !== "info" ? ` <button class="b pri" data-rs="${i.pos}">${esc(t("Rescan"))}</button>` : ""} <button class="b" data-dn="${esc(issueId(i))}">${esc(isDone(i) ? t("Reopen") : t("Done"))}</button></td></tr>`; }).join("")}</table>
  ${rows.length > fl.limit ? `<div class="row" style="margin-top:10px"><button class="b" id="imore">${esc(t("Show more"))}</button></div>` : ""}</div>`;
  $("#isev").onclick = (e) => { const x = e.target.closest("button"); if (x) { fl.sev = x.dataset.s; fl.limit = 150; paintIssues(); } };
  $("#iq").oninput = (e) => { fl.q = e.target.value; fl.limit = 150; const pos = e.target.selectionStart; paintIssues(); const q = $("#iq"); q.focus(); q.setSelectionRange(pos, pos); };
  if ($("#imore")) $("#imore").onclick = () => { fl.limit += 300; paintIssues(); };
  $("#inext").onclick = () => nextProblem(1);
  $("#idone").onchange = (e) => { fl.done = e.target.checked; paintIssues(); };
  };
  paintIssues();
  paintTimeline(v);
  b.addEventListener("click", (e) => { const d = e.target.closest("[data-dn]"); if (!d) return; const it = issues.find((i) => issueId(i) === d.dataset.dn); if (it) { markDone([it], !isDone(it)); paintIssues(); badge(); } });
  b.onclick = (e) => { const r = e.target.closest("[data-rs]"); if (r) { S.place = "replace"; go("scan"); setTimeout(() => { $("#placeN").value = r.dataset.rs; paintScan(); toast(t("Replacing page {n}: start the scan", { n: r.dataset.rs })); }, 80); } };
}

// ---------------------------------------------------------------- export
// a view that needs pages, with none yet: say what is missing, why, and the one thing to do
function emptyBook(v, why) {
  v.innerHTML = `<div class="card empty"><div class="big">${esc(t("No pages yet"))}</div>${esc(why)}<br><br><button class="b pri" onclick="go('scan')">${esc(t("Scan"))}</button> <button class="b" onclick="go('import')">${esc(t("Import"))}</button></div>`;
}
async function viewExport() {
  const v = $("#v-export"); if (!need()) { v.innerHTML = ""; return; }
  await refreshInfo(); const i = S.info, md = i.metadata || {};
  if (!i.pages) return emptyBook(v, t("There is nothing to export before the first pages are scanned or imported."));
  const issues = await api(P("issues")).catch(() => []); S.issues = issues;
  const MB = { color: 1.5, gray: 1.2, bw: 0.3, compact: 0.15, cbz: 1.5, proof: 1.3 };
  const vars_ = (i.settings.variants || ["color", "gray", "bw"]); const est = i.pages * vars_.reduce((s_, k) => s_ + (MB[k] || 1), 0);
  const open_ = issues.filter((x) => x.severity !== "info" && !isDone(x)).length, fc = i.forecast || {};
  const preview = `<div class="card" style="margin-bottom:14px"><b>${esc(t("Before you start"))}</b><ul class="steps" style="margin-top:8px">
    <li class="yes">${esc(t("{n} pages become {v}", { n: i.pages, v: vars_.join(" + ") }))}${i.settings.ocr === false ? ` - ${esc(t("without text recognition"))}` : ""}</li>
    <li class="yes">${esc(t("About {s} of files, {g} GB free", { s: est >= 1024 ? (est / 1024).toFixed(1) + " GB" : Math.round(est) + " MB", g: fc.free_gb != null ? fc.free_gb : "?" }))}</li>
    <li class="${open_ ? "" : "yes"}">${open_ ? esc(t("{n} findings are still open - check them first (Check view)", { n: open_ })) : esc(t("No open findings"))}</li></ul></div>`;
  v.innerHTML = preview + `<h2>${esc(t("Export"))}</h2><div class="grid cols2"><div>
   <div class="card"><div class="row">
     <button class="b" data-job="process">${esc(t("Process only"))}</button>
     <button class="b pri" data-job="export">${esc(t("Create PDFs (color · gray · b/w)"))}</button>
     <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="xOcr" ${i.settings.ocr === false ? "" : "checked"}> OCR (${esc(i.settings.ocr_langs)})</label>
     <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="xForce"> ${esc(t("recompute everything"))}</label>
     <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="xVit"> ${esc(t("also a folder to hand on (opens in any browser)"))}</label>
     <label>${esc(t("Only these pages (e.g. 1-100, empty = whole book)"))}<input id="xPages" size="10" placeholder="1-100"></label></div>
     <div id="jobs" style="margin-top:12px"></div></div>
   <h3>${esc(t("Files"))}</h3><div class="card" id="files"></div>
   <h3>${esc(t("Chapters"))}</h3><div class="card" id="chBox">…</div>
   <h3>${esc(t("Table of contents"))}</h3><div class="card" id="tocBox">…</div></div>
   <div><h3 style="margin-top:0">${esc(t("Metadata (in all PDFs)"))}</h3><div class="card"><div class="set">${["title", "author", "year", "publisher", "isbn", "language", "keywords", "rights"].map((k) => `<label>${esc(t(k))}<input data-md="${k}" value="${esc(md[k] || "")}"></label>`).join("")}</div>
   <div class="row" style="margin-top:10px"><button class="b" id="mdSave">${esc(t("Save"))}</button></div></div></div></div>`;
  v.querySelectorAll("[data-job]").forEach((b) => (b.onclick = async () => { await api(P("jobs"), "POST", { kind: b.dataset.job, ocr: $("#xOcr").checked, force: $("#xForce").checked, vitrine: $("#xVit").checked, pages: b.dataset.job === "export" && $("#xPages").value.trim() ? $("#xPages").value.trim() : undefined }); toast(t("Started"), "ok"); }));
  $("#mdSave").onclick = async () => { const m = {}; v.querySelectorAll("[data-md]").forEach((x) => (m[x.dataset.md] = x.value)); await api(P(), "PATCH", { metadata: m }); toast(t("Saved"), "ok"); };
  const f = $("#files"); const names = Object.keys(i.files || {});
  f.innerHTML = names.length ? names.map((n) => `<div class="row" style="padding:4px 0"><a class="b" target="_blank" href="/api/${P("files/" + encodeURIComponent(n))}">${esc(n)}</a><span style="color:var(--dim)">${(i.files[n].size > 1e6 ? (i.files[n].size / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(i.files[n].size / 1e3)) + " KB")}</span></div>`).join("") : esc(t("Nothing exported yet."));
  paintJobs();
  paintToc(); paintChapters();
}
// Chapters of the book as their own PDFs (cut from the finished PDF, named after the table of contents)
async function paintChapters() {
  const box = $("#chBox"); if (!box) return;
  const list = await api(P("chapters")).catch(() => []);
  if (!list.length) { box.innerHTML = `<span style="color:var(--dim)">${esc(t("No chapters yet - they come from the table of contents (export with OCR first)."))}</span>`; return; }
  box.innerHTML = `<div class="row" style="margin-bottom:8px"><select id="chVar"><option value="gray">${esc(t("gray"))}</option><option value="color">${esc(t("color"))}</option><option value="bw">${esc(t("b/w"))}</option></select>
    <button class="b pri" id="chAll">${esc(t("Cut out all chapters"))}</button></div>
    <table>${list.map((c) => `<tr><td>${esc(c.title)}</td><td class="hint">${esc(t("pages {a}-{b}", { a: c.from, b: c.to }))}${c.label_from ? " · " + esc(t("printed {a}-{b}", { a: c.label_from, b: c.label_to || "?" })) : ""}</td>
      <td><button class="b" data-ch="${c.n}">${esc(t("Cut out"))}</button> ${c.files.map((f) => `<a href="/api/${P("files/chapters/" + encodeURIComponent(f))}" target="_blank">${esc(f.split("_").pop().replace(".pdf", ""))}</a>`).join(" ")}</td></tr>`).join("")}</table>`;
  const cut = async (body) => { const r = await api(P("chapters"), "POST", { variant: $("#chVar", box).value, ...body }); toast(t("{n} PDF(s) written to pdf/chapters", { n: r.files.length }), "ok"); paintChapters(); };
  $("#chAll", box).onclick = () => cut({ all: true });
  box.querySelectorAll("[data-ch]").forEach((b) => (b.onclick = () => { const c = list[Number(b.dataset.ch) - 1]; cut({ from: c.from, to: c.to, title: c.title }); }));
}
// Detected table of contents (from the last export): nested list, entries with a target page are clickable
async function paintToc() {
  const box = $("#tocBox"); if (!box) return;
  const d = await api(P("toc")).catch(() => null);
  if (!d || !d.entries.length) { box.innerHTML = `<span style="color:var(--dim)">${esc(t("No table of contents found yet (needs an export with OCR)."))}</span>`; return; }
  const ok = d.entries.filter((e) => e.target !== null).length;
  box.innerHTML = `<div class="hint">${esc(t("{n} entries on {p} page(s), {k} linked", { n: d.entries.length, p: d.pages.length, k: ok }))}</div>` + d.entries.map((e) =>
    `<div style="padding:2px 0 2px ${e.level * 18}px">${e.target !== null ? `<a href="#" data-tp="${e.target + 1}">${esc(e.title)}</a>` : `<span style="color:var(--dim)">${esc(e.title)}</span>`} ${e.number ? `<span style="color:var(--dim)">… ${esc(e.number)}</span>` : ""}</div>`).join("");
  box.onclick = async (ev) => { const a = ev.target.closest("[data-tp]"); if (!a) return; ev.preventDefault(); const pages = await api(P("pages")); S.pages = pages; S.issues = S.issues || []; const pg = pages[Number(a.dataset.tp) - 1]; if (pg) pageDetail(pg); };
}
function paintJobs() {
  const j = $("#jobs"); if (!j) return;
  j.innerHTML = S.jobs.filter((x) => !S.project || x.project === S.project).map((x) => {
    const pct = x.total ? Math.round((100 * x.done) / x.total) : x.state === "done" ? 100 : 5;
    const state = x.state === "error" ? t("Error: {e}", { e: tsrv(x.error) }) : x.state === "done" ? t("done") : tsrv(x.stage);
    return `<div class="job"><b>${esc(t(x.kind))}</b> · ${esc(state)} ${x.total ? `(${x.done}/${x.total})` : ""}<div class="bar"><i style="width:${pct}%"></i></div></div>`;
  }).join("") || `<span style="color:var(--dim)">${esc(t("No running task."))}</span>`;
}

// ---------------------------------------------------------------- library (search over all projects)
async function viewLibrary() {
  const v = $("#v-library");
  v.innerHTML = `<h2>${esc(t("Library"))}</h2><div class="card"><div class="row"><input id="qBox" placeholder="${esc(t("Search the full text of all exported books …"))}" size="46"><button class="b pri" id="qGo">${esc(t("Search"))}</button></div></div><div id="qRes" style="margin-top:14px"></div>`;
  const run = async () => {
    const q = $("#qBox").value.trim(); if (q.length < 2) return toast(t("Please enter at least 2 characters"), "bad");
    const hits = await api("search?q=" + encodeURIComponent(q));
    const hl = (s) => esc(s).replace(new RegExp(esc(q).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"), (m) => `<mark>${m}</mark>`);
    $("#qRes").innerHTML = hits.length ? `<div class="card"><table><tr><th>${esc(t("Project"))}</th><th>${esc(t("Page"))}</th><th>${esc(t("Context"))}</th></tr>${hits.map((h) => `<tr><td>${esc(h.project)}</td><td>${esc(h.page === "note" ? t("Notes") : h.page)}</td><td>${hl(h.snippet)}</td></tr>`).join("")}</table></div>` : `<div class="card">${esc(t("No hits. (Only exported projects are searchable.)"))}</div>`;
  };
  $("#qGo").onclick = run; $("#qBox").onkeydown = (e) => { if (e.key === "Enter") run(); };
}

// ---------------------------------------------------------------- settings
const SETDEF = () => [
  [t("Capture"), [["mode", t("Default mode"), ["auto", "manual"]], ["layout", t("Layout"), ["double", "single"]], ["auto_shots", t("Captures per page (best counts)"), 1], ["settle_s", t("Calm time before capture (s)"), 0.1], ["motion_on", t("Motion above"), 0.5], ["motion_off", t("Calm below"), 0.1], ["jpeg_quality", t("JPEG quality (raw)"), 1], ["expected_pages", t("Book length (pages, 0 = unknown)"), 1], ["shift_second_shot", t("Maps/posters: ask for a second, shifted capture"), "bool"], ["knock_trigger", t("Capture on a knock on the table (microphone)"), "bool"], ["knock_ratio", t("Knock sensitivity (lower = more sensitive)"), 0.5], ["auto_check_after_scan", t("Check automatically when a scan ends"), "bool"], ["page_identity", t("Recognise pages by their content (no duplicates, a better shot replaces an older one)"), "bool"], ["sound", t("Sound"), "bool"], ["speech", t("Speech output"), "bool"], ["mute", t("Mute everything (no sound, no speech)"), "bool"]]],
  [t("Computer"), [["background", t("Work while scanning (check = geometry, text and early findings)"), ["check", "off"]], ["power_save", t("Power saving mode (fewer worker processes, for slow computers and batteries)"), "bool"], ["workers", t("Worker processes (0 = automatic)"), 1]]],
  [t("Output"), [["out_dpi", t("Color/gray dpi"), 50], ["bw_dpi", t("B/w dpi"), 50], ["denoise", t("Denoising (0 = off)"), 1], ["sharpen", t("Sharpening"), 0.1], ["crop_to", t("Page edges: text = type area stays put, paper = follow the paper"), ["text", "paper"]], ["bw_method", t("Black and white: method"), ["adaptive", "sauvola", "wolf", "otsu"]], ["jpeg_out", t("JPEG quality in PDF"), 1], ["paper_texture", t("Imitate paper texture"), "bool"], ["keep_paper_tone", t("Keep paper tone"), "bool"]]],
  [t("Text"), [["notes_in_pdf", t("Notes and markings in the PDFs"), "bool"], ["ocr", t("Read the text on export (OCR)"), "bool"], ["reading_direction", t("Reading direction (ltr = left to right)"), ["ltr", "rtl"]], ["ocr_langs", t("OCR languages"), ["deu+eng", "deu", "eng", "eng+deu"]], ["pdf_chunk", t("PDF block size (pages)"), 10]]],
];
/**
 * Settings view, generated from the SETDEF() table, plus profile selection.
 */
async function viewSettings() {
  const v = $("#v-settings"); if (!need()) { v.innerHTML = ""; return; }
  await refreshInfo(); const st = S.info.settings;
  const profs = await api("profiles?lang=" + (typeof LANG !== "undefined" ? LANG : "en")).catch(() => []);
  const profCard = profs.length ? `<h3>${esc(t("Profile"))}</h3><div class="card"><div class="row"><select id="profSel">${["material", "quality"].map((g) => `<optgroup label="${esc(t(g === "material" ? "Material" : "Quality"))}">${profs.filter((x) => x.group === g).map((x) => `<option value="${esc(x.name)}">${esc(x.title)}</option>`).join("")}</optgroup>`).join("")}</select><button class="b" id="profGo">${esc(t("Apply"))}</button></div><div class="hint" id="profHint"></div></div>` : "";
  v.innerHTML = `<h2>${esc(t("Settings"))} · ${esc(S.project)}</h2>` + profCard + SETDEF().map(([g, items]) => `<h3>${esc(g)}</h3><div class="card"><div class="set">${items.map(([k, label, ty]) => {
    const val = st[k];
    const inp = Array.isArray(ty) ? `<select data-k="${k}">${ty.map((o) => `<option ${o === val ? "selected" : ""}>${o}</option>`).join("")}</select>` :
      ty === "bool" ? `<select data-k="${k}" data-b="1"><option value="true" ${val ? "selected" : ""}>${esc(t("on"))}</option><option value="false" ${!val ? "selected" : ""}>${esc(t("off"))}</option></select>` :
      `<input data-k="${k}" type="number" step="${ty}" value="${val}">`;
    return `<label>${esc(label)}${inp}</label>`; }).join("")}</div></div>`).join("") + `<div class="row" style="margin-top:14px"><button class="b pri" id="sSave">${esc(t("Save"))}</button><span style="color:var(--dim)">${esc(t("Changes to the output take effect on the next export."))}</span></div>`;
  if (profs.length) {
    const hint = () => { const x = profs.find((q) => q.name === $("#profSel").value); $("#profHint").textContent = x ? x.description : ""; };
    $("#profSel").onchange = hint; hint();
    $("#profGo").onclick = async () => { const r = await api(P("profile"), "POST", { name: $("#profSel").value }); toast(r.changed._skipped ? t("Profile applied; the page layout stays, the book is already scanned") : t("Profile applied"), "ok"); viewSettings(); };
  }
  // camera: the devices the computer offers (the name is what the project remembers)
  api("cameras").then((names) => {
    const box = v.querySelector('[data-k="mode"]'); if (!box || !names.length) return;
    const cur = st.camera_name, all = names.includes(cur) ? names : [cur, ...names];
    const card = box.closest(".card");
    card.insertAdjacentHTML("beforeend", `<div class="set" style="margin-top:12px"><label>${esc(t("Camera"))}<select data-k="camera_name">${all.map((n) => `<option ${n === cur ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></label>
      <label>${esc(t("Camera resolution (width, 0 = the largest the camera offers)"))}<input data-k="width" type="number" step="1" value="${st.width}"></label>
      <label>${esc(t("Camera resolution (height, 0 = the largest the camera offers)"))}<input data-k="height" type="number" step="1" value="${st.height}"></label></div>
      <div class="hint">${esc(t("A changed camera is used from the next scan start."))}</div>`);
  }).catch(() => {});
  $("#sSave").onclick = async () => {
    const s = {}; v.querySelectorAll("[data-k]").forEach((x) => { s[x.dataset.k] = x.dataset.b ? x.value === "true" : x.type === "number" ? Number(x.value) : x.value; });
    await api(P(), "PATCH", { settings: s }); toast(t("Saved"), "ok"); refreshInfo();
  };
}

// ---------------------------------------------------------------- live events (SSE)
/**
 * Subscribe to the server event stream; this is the single source of live updates for the whole UI.
 */
function connect() {
  const es = new EventSource("/api/events");
  es.addEventListener("state", (e) => {
    const s = JSON.parse(e.data), was = S.scan.running; S.scan = s;
    paintChip();
    if (!was && s.running) S.doneSummary = null;
    if (was && !s.running) { S.doneSummary = { captures: s.captures }; refreshInfo().then(paintScan); if (S.view === "pages") viewPages(); if (s.error) banner(`<b>${esc(t("Scan error:"))}</b> ${esc(tsrv(s.error))} <span class="sp"></span><button class="b" onclick="banner('');go('scan')">OK</button>`); }
    paintScan();
  });
  es.addEventListener("scan", (e) => {
    const ev = JSON.parse(e.data);
    if (ev.kind === "saved") { feedback(); setTimeout(refreshAdvice, 6000); S.shots.push(ev.scan); S.flash = Date.now(); renderStrip(); refreshInfo(); if ($("#hero")) { $("#hero").classList.add("flash"); setTimeout(() => $("#hero") && $("#hero").classList.remove("flash"), 900); } if (ev.hints && ev.hints.length) toast(ev.hints.map(tsrv).join(" · ")); }
    if (ev.kind === "undone") { S.shots = S.shots.filter((x) => x !== ev.scan); renderStrip(); }
    if (ev.kind === "error") toast(tsrv(ev.message), "bad");
    if (ev.kind === "light") toast(tsrv(ev.text));
  });
  es.addEventListener("bg", (e) => { S.bg = JSON.parse(e.data); if (S.view === "scan") paintScan(); });
  es.addEventListener("jobs", (e) => {
    const prev = S.jobs.map((j) => j.id + j.state).join(); S.jobs = JSON.parse(e.data); paintJobs();
    S.jobs.filter((j) => j.state === "done" || j.state === "error").forEach((j) => {
      if (!prev.includes(j.id + j.state)) { toast(j.state === "done" ? t("{k} finished", { k: t(j.kind) }) : t("Error: {e}", { e: tsrv(j.error) }), j.state === "done" ? "ok" : "bad"); refreshInfo(); if (S.view === "issues") viewIssues(); if (S.view === "export") viewExport(); }
    });
  });
  es.onerror = () => { $("#scanChip").textContent = t("Connection lost …"); };
}

// ---------------------------------------------------------------- early findings: "please retake"
const muted = () => !!((S.info || {}).settings || {}).mute;
async function refreshAdvice() {
  if (!S.project || S.view !== "scan") return;
  try { S.advice = await api(P("advice")); } catch { return; }
  paintAdvice(); speakAdvice();
}
function adviceGroups() {
  const g = new Map();
  S.advice.forEach((a) => { if (!g.has(a.scan)) g.set(a.scan, { scan: a.scan, pos: a.pos, label: a.label, items: [] }); g.get(a.scan).items.push(a); if (a.label) g.get(a.scan).label = a.label; });
  return [...g.values()].sort((x, y) => Math.max(...y.items.map((i) => +i.heavy)) - Math.max(...x.items.map((i) => +i.heavy)) || y.scan - x.scan);
}
function paintAdvice() {
  const box = $("#advice"); if (!box) return;
  const gs = adviceGroups().slice(0, 3);
  box.innerHTML = gs.length ? `<div class="advice">${gs.map((g) => `<div class="adv ${g.items.some((i) => i.heavy) ? "heavy" : ""}">
    <img src="/api/${P("images/thumb/" + g.scan)}" alt="">
    <div class="sp"><b>${esc(t("Page {n}", { n: g.pos }))}${g.label ? ` <span class="hint">${esc(t("(probably page {l})", { l: g.label }))}</span>` : ""}</b>
      ${[...new Map(g.items.map((i) => [i.code, i])).values()].slice(0, 2).map((i) => { const x = issueText(i); return `<div>${esc(x.message)} <span class="hint">${esc(x.action)}</span></div>`; }).join("")}</div>
    <div class="acts">${g.items.some((i) => i.code === "page_missing") ? `<button class="b pri" data-add="${g.pos}">${esc(t("Add the missing pages"))}</button>` : `<button class="b pri" data-rt="${g.pos}">${esc(t("Retake"))}</button>`}<button class="b" data-ok="${g.scan}">${esc(t("It is fine"))}</button></div></div>`).join("")}
    ${adviceGroups().length > 3 ? `<div class="hint">${esc(t("{n} more findings in the check", { n: adviceGroups().length - 3 }))}</div>` : ""}</div>` : "";
  box.querySelectorAll("[data-rt]").forEach((b) => (b.onclick = () => retake(Number(b.dataset.rt))));
  box.querySelectorAll("[data-add]").forEach((b) => (b.onclick = () => addAfter(Number(b.dataset.add) - 1)));
  box.querySelectorAll("[data-ok]").forEach((b) => (b.onclick = async () => { S.advice = await api(P("advice/scan/dismiss"), "POST", { scan: Number(b.dataset.ok) }); paintAdvice(); }));
}
async function addAfter(pos) {              // pages are missing before this one: new captures go right after the page before it
  if (S.scan.running) { toast(t("Stop the scan first, then add the missing pages"), "bad"); return; }
  S.place = "after"; paintScan(); $("#placeN").value = Math.max(0, pos); toast(t("Turn to the missing pages and start the scan"), "ok");
}
async function retake(pos) {
  if (S.scan.running) { try { await api("scan/replace", "POST", { position: pos }); toast(t("Lay the page as before - the next capture replaces it"), "ok"); } catch (e) { toast(tsrv(e.message), "bad"); } return; }
  S.place = "replace"; paintScan(); $("#placeN").value = pos; startScan();
}
function speakAdvice() {              // only serious findings are announced; the rest stays in the bar
  const st = (S.info || {}).settings || {};
  if (muted() || !(st.sound || st.speech) || !S.scan.running) { S.advice.forEach((a) => S.spoken.add(a.id)); return; }
  S.advice.filter((a) => a.heavy && !S.spoken.has(a.id)).slice(0, 1).forEach((a) => {
    S.spoken.add(a.id);
    if ("speechSynthesis" in window) { const u = new SpeechSynthesisUtterance(t("Page {n}: please retake", { n: a.pos })); u.lang = speechLang(); speechSynthesis.speak(u); }
  });
}
setInterval(refreshAdvice, 4000);
// Audible feedback in the browser: a short beep and/or speech output (settings "sound" and "speech")
function feedback() {
  const st = (S.info && S.info.settings) || {};
  if (muted()) return;
  if (st.sound) { try { const a = new (window.AudioContext || window.webkitAudioContext)(), o = a.createOscillator(), g = a.createGain(); o.frequency.value = 880; g.gain.value = 0.08; o.connect(g); g.connect(a.destination); o.start(); o.stop(a.currentTime + 0.09); } catch {} }
  if (st.speech && "speechSynthesis" in window) { const u = new SpeechSynthesisUtterance(t("Page {n}", { n: S.scan.pages })); u.lang = speechLang(); speechSynthesis.speak(u); }
}
function paintChip() {
  const c = $("#scanChip"), s = S.scan;
  c.className = "chip " + (s.running ? "rec" : "dim"); c.textContent = s.running ? t("Scan running · {n} pages", { n: s.pages }) : t("Scan off");
}
document.addEventListener("keydown", (e) => {
  if (S.monitor && e.key === "Escape") { S.monitor = false; paintMonitor(); return; }
  if (!$("#modal").classList.contains("hidden")) { if (e.key === "Escape") closeModal(); if (e.key === "ArrowLeft") $("#dPrev") && $("#dPrev").click(); if (e.key === "ArrowRight") $("#dNext") && $("#dNext").click(); if (!["n", "N", "d", "D", "p", "P", "x", "X", "u", "U", "e", "E", "r", "R", "c", "C", "t", "T", "a", "A"].includes(e.key)) return; }
  const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName);
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === "z" && !typing && S.undo && S.undo.length) {
    e.preventDefault(); const u = S.undo.pop(); u.fn(); toast(t("Undone: {what}", { what: u.msg }), "ok"); return;
  }
  const modalOpen = !$("#modal").classList.contains("hidden");
  if (!typing && !modalOpen && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "l" || e.key === "L") && S.view !== "scan") { document.body.classList.toggle("calm"); toast(document.body.classList.contains("calm") ? t("Calm view: press L to bring the bars back") : t("Bars shown"), "ok"); return; }
  if (!typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
    if (modalOpen) {                                   // in the page window: letters choose the picture (like loupe, compare ...)
      const km = { e: "page", r: "raw", c: "compare", t: "text", a: "analysis" }[e.key.toLowerCase()];
      const b = km && document.querySelector(`#dSeg [data-k="${km}"]`);
      if (b) { e.preventDefault(); b.click(); return; }
    } else if (S.view === "pages" && $("#pgrid")) {      // in the grid: arrows move, Enter opens
      const cards = [...document.querySelectorAll("#pgrid .pg")];
      if (cards.length && ["ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp", "Home", "End", "Enter"].includes(e.key)) {
        e.preventDefault();
        let i = cards.findIndex((c) => c.classList.contains("kf"));
        if (e.key === "Enter") { if (i >= 0) cards[i].click(); return; }
        const cols = Math.max(1, cards.filter((c) => c.offsetTop === cards[0].offsetTop).length);
        const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: cols, ArrowUp: -cols }[e.key];
        i = e.key === "Home" ? 0 : e.key === "End" ? cards.length - 1 : i < 0 ? 0 : Math.max(0, Math.min(cards.length - 1, i + step));
        cards.forEach((c) => c.classList.remove("kf")); cards[i].classList.add("kf"); cards[i].scrollIntoView({ block: "nearest" });
        return;
      }
    }
  }
  if (!typing && (S.view === "issues" || !$("#modal").classList.contains("hidden")) && !e.ctrlKey && !e.metaKey && (e.key === "n" || e.key === "N")) { e.preventDefault(); nextProblem(e.shiftKey ? -1 : 1); return; }
  if (!typing && S.cur && !$("#modal").classList.contains("hidden") && !e.ctrlKey && !e.metaKey && ["p", "P", "x", "X", "u", "U"].includes(e.key) && S.view === "pages") { e.preventDefault(); markPage(S.cur, { p: "keep", x: "retake", u: "none" }[e.key.toLowerCase()]); return; }
  if (!typing && S.cur && !$("#modal").classList.contains("hidden") && (e.key === "d" || e.key === "D") && !e.ctrlKey && !e.metaKey) { const here = S.issues.filter((i) => i.pos === S.cur.pos); if (here.length) { markDone(here); toast(t("Marked as done"), "ok"); badge(); nextProblem(1); } return; }
  if (S.view !== "scan" || typing || !S.scan.running) return;
  if (e.code === "Space") { e.preventDefault(); api("scan/trigger", "POST"); }
  else if (e.key === "p" || e.key === "P") api(S.scan.paused ? "scan/resume" : "scan/pause", "POST");
  else if (e.key === "m" || e.key === "M") setMode(S.scan.mode === "auto" ? "manual" : "auto");
  else if (e.key === "u" || e.key === "U") api("scan/undo", "POST");
});

// ---------------------------------------------------------------- language switch: re-render everything in place
async function applyLanguage() {
  applyStaticI18n();
  paintChip(); paintSys(); paintNav(S.view);
  await fillProjSel().catch(() => {});
  if (S.view) VIEWS()[S.view]();          // re-render the open view (keeps project, scan state, preview stream)
  if (S.view === "scan") { renderStrip(); }
  if (!$("#modal").classList.contains("hidden") && S.cur) pageDetail(S.cur);
  paintMonitor();
}
let HEALTH = null;
function paintSys() {
  const h = HEALTH, c = $("#sys"); if (!h) return;
  const ok = h.tools.tesseract && h.ocr_langs.includes("deu") && h.ocr_langs.includes("eng");
  c.textContent = ok ? t("ready · {g} GB free", { g: h.free_gb }) : t("Tool missing"); c.className = "chip " + (ok ? "ok" : "dim");
  $("#motto").textContent = t(h.motto);
}
async function paintUpdate(ask) {
  let u; try { u = await api("update", ask ? "POST" : "GET"); } catch { return; }
  $("#ver").textContent = u.current;
  const c = $("#updChip");
  c.classList.toggle("hidden", !u.newer); if (u.newer) { c.textContent = t("Update available: {v} - download", { v: u.latest }); c.href = u.url; }
  if (u.checking) setTimeout(() => paintUpdate(false), 1500);
  else if (ask) toast(!u.enabled ? t("The update check is switched off") : u.error ? t("Could not reach GitHub") : u.newer ? t("Update available: {v} - download", { v: u.latest }) : t("You have the latest version"), u.newer ? "ok" : "");
}
$("#repProb").onclick = async (e) => {
  e.preventDefault();
  let path = "";
  try { path = (await api("report" + (S.project ? "?project=" + encodeURIComponent(S.project) : ""), "POST")).path; } catch {}
  const body = `**What happened?**\n\n\n**Version:** ${$("#ver").textContent}\n**System:** ${navigator.platform}\n\n(Attach the diagnostic package${path ? ": " + path : ""})`;
  toast(path ? t("Diagnostic package written: {p}", { p: path }) : t("Could not write the diagnostic package"));
  window.open("https://github.com/Punshnut/jansbookscanner/issues/new?body=" + encodeURIComponent(body), "_blank", "noopener");
};
$("#chkUpd").onclick = (e) => { e.preventDefault(); paintUpdate(true); };
(async function init() {
  await initLanguages(); languagePicker(applyLanguage); applyStaticI18n();
  try { HEALTH = await api("health"); paintSys(); } catch {}
  paintUpdate(false);
  const hp = new URLSearchParams(location.hash.slice(1)); if (hp.get("project")) S.project = hp.get("project");
  paintChip(); connect(); await fillProjSel().catch(() => {}); if (S.project) { setProject(S.project); await refreshInfo(); }
  go(hp.get("view") || "home");
  if (hp.get("page") && S.project) {               // a link to one page: open it
    try { S.pages = await api(P("pages")); S.issues = S.issues || []; const pg = S.pages[Number(hp.get("page")) - 1]; if (pg) pageDetail(pg); } catch {}
  }
})();


// ---------------------------------------------------------------- menu (top right): things you need now and then, out of the way
(function () {
  const btn = $("#menuBtn"), pop = $("#menuPop");
  const items = () => [[t("Free up space"), freeSpace], [t("Keyboard shortcuts"), () => document.dispatchEvent(new KeyboardEvent("keydown", { key: "?" }))],
    [t("Report a problem"), () => $("#repProb").click()], [t("Check for updates"), () => $("#chkUpd").click()]];
  const close = () => { pop.classList.add("hidden"); btn.setAttribute("aria-expanded", "false"); };
  btn.onclick = (e) => {
    e.stopPropagation();
    if (!pop.classList.contains("hidden")) return close();
    pop.innerHTML = items().map(([label], i) => `<button role="menuitem" data-i="${i}">${esc(label)}</button>`).join("");
    pop.classList.remove("hidden"); btn.setAttribute("aria-expanded", "true");
    pop.querySelectorAll("button").forEach((b) => (b.onclick = () => { close(); items()[+b.dataset.i][1](); }));
  };
  document.addEventListener("click", (e) => { if (!pop.contains(e.target)) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
})();
async function freeSpace() {
  const d = await api("cleanup").catch(() => null); if (!d) return toast(t("Could not read the folders"), "bad");
  const mb = (x) => (x >= 1024 ? (x / 1024).toFixed(1) + " GB" : Math.round(x) + " MB");
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Free up space"))}</h2><span class="sp"></span><button class="b" onclick="closeModal()">${esc(t("Close"))}</button></div>
    <p class="hint">${esc(t("{g} GB free. Temporary files and caches are made again when needed; your raw pictures, pages, corrections, notes and finished files are never touched. Temporary files are also cleaned up automatically after an export.", { g: d.free_gb }))}</p>
    <table class="clean"><tr><th>${esc(t("Project"))}</th><th class="n">${esc(t("Raw pictures"))}</th><th class="n">${esc(t("Temporary files"))}</th><th class="n">${esc(t("+ page renderings"))}</th><th class="n">${esc(t("Everything that can be rebuilt"))}</th><th></th></tr>
    ${d.projects.map((p) => `<tr><td>${esc(p.name)}</td><td class="n">${mb(p.raw_mb)}</td><td class="n">${mb(p.light)}</td><td class="n">${mb(p.medium)}</td><td class="n">${mb(p.all)}</td>
      <td style="white-space:nowrap"><button class="b" data-p="${esc(p.name)}" data-l="light">${esc(t("Clear temporary files"))}</button> <button class="b" data-p="${esc(p.name)}" data-l="all">${esc(t("Clear everything"))}</button></td></tr>`).join("") || `<tr><td colspan="6">${esc(t("No projects yet"))}</td></tr>`}</table>`);
  document.querySelectorAll("#modalBody button[data-l]").forEach((b) => (b.onclick = async () => {
    if (b.dataset.l === "all" && !confirm(t("Remove everything that can be rebuilt? The next export will take much longer (the pages are straightened and read again)."))) return;
    try {
      const r = await api(`projects/${encodeURIComponent(b.dataset.p)}/cleanup`, "POST", { level: b.dataset.l });
      toast(t("Freed {n}", { n: mb(r.freed_mb) }), "ok"); freeSpace();
    } catch (e) { toast(String(e.message || e), "bad"); }
  }));
}
