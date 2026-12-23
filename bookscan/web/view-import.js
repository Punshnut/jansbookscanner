"use strict";
// Views: import of existing pictures, start screen and projects.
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
  const coverOf = (p) => p.front || p.last_scan;                     // the front cover, else the first page; never just the last shot
  const thumb = (p) => (coverOf(p) ? `<img src="/api/projects/${encodeURIComponent(p.name)}/images/thumb/${coverOf(p)}" alt="">` : '<img alt="">');
  v.innerHTML = `<div class="home">
    <div class="hero"><div><div class="eyebrow">jansbookscanner</div><div class="big">jbs</div></div><p>${esc(t(HEALTH ? HEALTH.motto : "Your books, searchable. On your machine."))}</p>
      <div class="acts">${cur ? `<button class="b pri" id="hCont">${esc(t("Continue with {name}", { name: cur.title || niceName(cur.name) }))}</button>` : ""}
      <button class="b ${cur ? "" : "pri"}" id="hNew">${esc(t("New project"))}</button></div></div>
    <div class="homecols"><div><h3>${esc(t("Recent projects"))}</h3>
      ${list.length ? `<div class="recent">${list.slice(0, 6).map((p, i) => `<div class="card proj rc" data-i="${i}" data-proj="${esc(p.name)}">${thumb(p)}<div><b>${esc(p.title || niceName(p.name))}</b>
        <div class="m">${multi ? esc(t("{n} scans of this book", { n: items.length })) : esc(t("{n} pages · {c} captures", { n: p.pages, c: p.captures }))}<br>${esc(t("last"))} ${esc(p.last || "-")}${p.size_mb ? ` · <span class="sz" title="${esc(t("Space on the disk"))}">${fmtMB(p.size_mb)}</span>` : ""}</div></div></div>`).join("")}</div>
        ${list.length > 6 ? `<p><a href="#" id="hAll">${esc(t("All projects"))}</a></p>` : ""}` : `<div class="card empty">${esc(t("Nothing scanned yet - create your first book"))}</div>`}</div>
      <div>${startCard(list)}<h3>${esc(t("What's new"))}</h3><ul class="news">${NEWS.slice(0, 6).map((n) => `<li>${esc(t(n))}</li>`).join("")}</ul></div></div></div>`;
  const open = async (p, view) => { setProject(p.name); await refreshInfo(); go(view); };
  if (cur) $("#hCont", v).onclick = () => open(cur, "scan");
  $("#hNew", v).onclick = () => { S.newProject = true; go("projects"); };
  v.querySelectorAll(".rc").forEach((c) => (c.onclick = () => open(list[+c.dataset.i], "scan")));
  const gs = $("#gsSample", v); if (gs) gs.onclick = async () => {
    gs.disabled = true; toast(t("Preparing the sample book …"));
    const r = await api("sample", "POST", {}); setProject(r.name); await refreshInfo(); toast(t("The sample book is ready - open Export to see what comes out"), "ok"); go("pages");
  };
  const gh = $("#gsHide", v); if (gh) gh.onclick = (e) => { e.preventDefault(); localStorage.setItem("gs_hide", "1"); viewHome(); };
  const all = $("#hAll", v); if (all) all.onclick = (e) => { e.preventDefault(); go("projects"); };
}

// ---------------------------------------------------------------- projects
// small line drawings for the material tiles
function tileIcon(name) {
  const d = { book: "M4 8q10-4 20 0q10-4 20 0v30q-10-4-20 0q-10-4-20 0zM24 8v30", magazine: "M10 6h28v36H10zM15 12h18v10H15zM15 27h8M15 32h8M27 27h6M27 32h6", notebook: "M12 6h26v36H12zM8 12h8M8 20h8M8 28h8M8 36h8M20 16h12M20 24h12",
    sheet: "M12 4h18l8 8v32H12zM30 4v8h8M18 22h14M18 29h14M18 36h9", album: "M6 9h36v30H6zM11 14h11v9H11zM26 24h11v10H26z", comic: "M9 6h30v36H9zM9 20h30M24 20v22M9 31h15", oldprint: "M10 8h28v34H10zM16 8v34M22 17h10M22 24h10M22 31h6", document: "M10 6h28v36H10zM16 15h16M16 22h16M16 29h10M28 36h6" }[name] || "M10 8h28v32H10z";
  return `<svg viewBox="0 0 48 48" width="40" height="40" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="${d}"/></svg>`;
}
async function viewProjects() {
  const v = $("#v-projects");
  const list = await api("projects");
  const mats = (await api("profiles?lang=" + (typeof LANG !== "undefined" ? LANG : "en")).catch(() => [])).filter((x) => x.group === "material");
  v.innerHTML = `<div class="row" style="align-items:center"><h2>${esc(list.length ? t("Projects") : t("Welcome - let's create your first book"))}</h2><span class="sp"></span>
    ${list.length ? `<button class="b pri" id="npToggle" aria-expanded="false">+ ${esc(t("New project"))}</button>` : ""}</div>
  ${list.length ? "" : `<p class="hint">${esc(t("A project is one book. All captures, pages and PDFs live in one folder under ~/Scans."))}</p>`}
  <div id="npBox" class="${list.length ? "hidden" : ""}" style="margin-bottom:16px">
  <div class="card">
    <b>${esc(t("What do you put under the camera?"))}</b>
    <div class="tiles" id="npTiles">${mats.map((x) => `<button type="button" class="tile" data-k="${esc(x.name)}">${tileIcon(x.name)}<b>${esc(x.title)}</b><span>${esc(x.description)}</span></button>`).join("")}</div>
    <div class="row">
    <label>${esc(t("Title / name"))}<input id="npName" placeholder="${esc(t("e.g. The Peasants' War"))}" size="28"></label>
    <label class="hidden"><select id="npProf">${mats.map((x) => `<option value="${esc(x.name)}" title="${esc(x.description)}">${esc(x.title)}</option>`).join("")}</select></label>
    ${list.length ? `<label title="${esc(t("The settings of an earlier book (light, layout, languages, output) are taken over; title, author and year are not."))}">${esc(t("Settings like"))}<select id="npLike"><option value="">${esc(t("(from the material above)"))}</option>${list.map((x) => `<option value="${esc(x.name)}">${esc(x.title || x.name)}</option>`).join("")}</select></label>` : ""}
    <label>${esc(t("Author"))}<input id="npAuthor" size="18"></label><label>${esc(t("Year"))}<input id="npYear" size="6"></label>
    <button class="b pri" id="npGo" style="align-self:flex-end">${esc(t("Create and start"))}</button><button class="b" id="npGuide" style="align-self:flex-end">${esc(t("Guided start"))}</button></div></div>
  </div>
  ${list.length ? `<div class="grid cols3" id="plist"></div>` : ""}
  <div class="card" id="places" style="margin-top:14px"></div>`;
  const openNew = (on) => { $("#npBox", v).classList.toggle("hidden", !on); const b = $("#npToggle", v); if (b) b.setAttribute("aria-expanded", on); if (on) $("#npName", v).focus(); };
  if (list.length) $("#npToggle", v).onclick = () => openNew($("#npBox", v).classList.contains("hidden"));
  if (S.newProject) { S.newProject = false; openNew(true); }
  paintPlaces($("#places", v));
  $("#npGuide", v).onclick = () => guidedStart();
  if (!list.length && !localStorage.getItem("guided")) guidedStart();
  const pick = (name) => { $("#npProf", v).value = name; v.querySelectorAll("#npTiles .tile").forEach((b) => { b.classList.toggle("on", b.dataset.k === name); b.setAttribute("aria-pressed", b.dataset.k === name); }); };
  pick("book");
  $("#npTiles", v).onclick = (e) => { const b = e.target.closest(".tile"); if (b) pick(b.dataset.k); };
  const pl = $("#plist", v);
  groupBooks(list || []).forEach((items) => {
    const p = items[0], multi = items.length > 1 || p.multi_scan;
    const c = el(`<div class="card proj" data-proj="${esc(p.name)}"><div class="pcard">${p.front || p.last_scan ? `<img src="/api/projects/${encodeURIComponent(p.name)}/images/thumb/${p.front || p.last_scan}">` : '<img alt="">'}
      <div><b>${esc(p.title || niceName(p.name))}</b><div class="m">${esc(t("{n} pages · {c} captures", { n: p.pages, c: p.captures }))}<br>${esc(p.layout === "double" ? t("double page") : t("single page"))} · ${esc(t("last"))} ${esc(p.last || "-")}${p.size_mb ? ` · <span class="sz" title="${esc(t("Space on the disk"))}">${fmtMB(p.size_mb)}</span>` : ""}</div></div></div>
      ${multi ? scanRowsHtml(items) + `<div class="acts"><button class="b" data-a="addscan">+ ${esc(t("Add another scan"))}</button><button class="b" data-a="exportall" title="${esc(t("Queue an export of every scan of this book"))}">${esc(t("Export all scans"))}</button><button class="b ic" data-a="move" title="${esc(t("Move…"))}" aria-label="${esc(t("Move…"))}">${ico("folder")}</button></div>` : `<div class="acts"><button class="b pri" data-a="scan">${esc(t("Continue scanning"))}</button><button class="b" data-a="pages">${esc(t("Pages"))}</button><button class="b" data-a="export">${esc(t("Export"))}</button><button class="b ic" data-a="bin" title="${esc(t("Put into the bin"))}" aria-label="${esc(t("Put into the bin"))}">${ico("trash")}</button><button class="b ic" data-a="move" title="${esc(t("Move…") + (p.folder ? " · " + p.folder : ""))}" aria-label="${esc(t("Move…"))}">${ico("folder")}</button></div>`}</div>`);
    c.onclick = async (e) => {
      const a = e.target.closest("[data-a]"), name = (a && a.dataset.p) || p.name, item = items.find((q) => q.name === name) || p;
      if (a && a.dataset.a === "addscan") return addScan("scan", p.name);
      if (a && a.dataset.a === "exportall") {
        let n = 0; for (const q of items) { try { await api(`projects/${encodeURIComponent(q.name)}/jobs`, "POST", { kind: "export" }); n++; } catch {} }
        return toast(t("{n} exports are queued - see the queue", { n }), "ok");
      }
      if (a && a.dataset.a === "move") return moveBook(item.name, item.folder);
      if (a && a.dataset.a === "bin") { if (await binBook(item.name, item.title)) viewProjects(); return; }
      setProject(name); await refreshInfo(); go(a ? a.dataset.a : "scan");
    };
    if (items.some((q) => q.name === S.project)) c.style.borderColor = "var(--acc)";
    pl.append(c);
  });
  $("#npName", v).onkeydown = (e) => { if (e.key === "Enter") $("#npGo", v).click(); };
  $("#npGo", v).onclick = async () => {
    const name = $("#npName", v).value.trim(); if (!name) return toast(t("Please enter a name"), "bad");
    const r = await api("projects", "POST", { name, profile: $("#npProf", v).value, like: $("#npLike", v) ? $("#npLike", v).value : "", author: $("#npAuthor", v).value, year: $("#npYear", v).value, title: name });
    setProject(r.name); await refreshInfo(); toast(t("Project created - put the book under the scanner and start"), "ok"); go("scan");
  };
}
