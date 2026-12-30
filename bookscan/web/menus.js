"use strict";
// What the context menus offer, place by place (menu.js shows them). Everything here calls what the views have already: a menu is a second, shorter way,
// never the only one. Whatever takes something away asks first or can be taken back, as it does with its button.

const bookApi = (name, p = "") => `projects/${encodeURIComponent(name)}${p ? "/" + p : ""}`;
const hashOf = (project, view, page) => "#" + new URLSearchParams({ ...(project ? { project } : {}), view, ...(page ? { page } : {}) });
const linkTo = (project, view, page) => location.origin + location.pathname + hashOf(project, view, page);
async function openBook(name, view) { if (name !== S.project) { setProject(name); await refreshInfo(); } go(view); }
/** The three ways to see something beside what is open: a tab, the pane on the right, a window. */
function elsewhereItems(project, view, page) {
  return [
    { label: t("Open in a new tab"), run: () => { if (EMBED) return window.open(linkTo(project, view, page), "_blank", "noopener"); tabStore(); const tb = tabNew(project, view); if (page) tb.page = page; tabOpen(tb.id); } },
    { label: t("Open to the right"), run: () => (EMBED ? parent.postMessage({ jbs: "pane", project, view, page }, location.origin) : paneOpen(project, view, page)) },
    { label: t("Open in a new window"), run: () => window.open(linkTo(project, view, page), "_blank", "noopener") },
  ];
}
const tell = (promise, text) => promise.then((r) => { if (text) toast(text, "ok"); return r; }, (e) => { toast(tsrv(e.message), "bad"); return null; });

/* ------------------------------------------------------------ places: every disk and scan folder jbs knows or finds */
async function placeItems(run, now = null) {
  const { list, found } = await allPlaces(), every = [...(list || []), ...found], twice = (f) => every.filter((x) => placeName(x) === placeName(f)).length > 1;
  const row = (f) => ({ label: placeName(f) + (twice(f) ? " · " + folderName(f.path) : ""), tip: f.path, hint: f.free_gb == null ? t("not connected") : t("{g} GB free", { g: diskGb(f.free_gb) }), off: f.ok === false || f.free_gb == null, on: now === null ? undefined : f.path === now, run: () => run(f.path) });
  return [
    { head: t("Scan folders") }, ...(list || []).map(row), ...(found.length ? [{ head: t("Connected drives") }, ...found.map(row)] : []),
    "-", { label: t("Choose a folder") + " …", run: async () => { const path = await pickPlace({ title: t("Choose a folder") }); if (path) run(path); } }];
}

/* ------------------------------------------------------------ tasks */
const JOB_KEEP = ["variants", "ocr", "redo_ocr", "vitrine", "only", "force", "check", "trial", "pages", "copy_to"];
const canAgain = (kind) => ["export", "process", "check", "repair", "backup", "copy"].includes(kind);
/** A task once more, as it was or with something changed (`change`: null takes a wish away). `first`: before everything that waits. */
async function jobAgain(j, change = {}, first = false) {
  const body = { kind: j.kind }, was = j.params || {};
  for (const k of [...JOB_KEEP, ...(j.kind === "copy" ? ["to"] : [])]) if (was[k] != null) body[k] = was[k];
  for (const [k, v] of Object.entries(change)) { if (v == null) delete body[k]; else body[k] = v; }
  try {
    if (j.state === "queued") await api(`jobs/${j.id}/cancel`, "POST", {});                 // still waiting: the changed one takes its place
    const place = j.state === "queued" ? queuePlace(j) : 0, r = await api(bookApi(j.project, "jobs"), "POST", body);
    if (r.already) return toast(t("Already in the line: {n}", { n: bookTitle(j.project) }), "warn");
    if (r.state === "queued" && (first || place === 1)) await api(`jobs/${r.id}/move`, "POST", { to: "first" }).catch(() => {});
    toast(t("Put into the line"), "ok"); if (S.view === "history") go("queue");
  } catch (e) { toast(tsrv(e.message), "bad"); }
}
/** Ways to export: each entry is one change against what the book has set (or against the task `j`), and starts at once. */
function exportItems(name, j = null) {
  const base = j || { project: name, kind: "export", params: {} }, go1 = (change) => () => jobAgain(base, change), chosen = new Set((j && j.params && j.params.variants) || []);
  const kinds = () => [...VARIANT_LABELS().filter(([, l]) => l).map(([id, label]) => ({ label: cap(label), on: chosen.has(id), keep: true, run: () => { chosen.has(id) ? chosen.delete(id) : chosen.add(id); return kinds(); } })),
    "-", { label: t("Start with these"), off: !chosen.size, why: chosen.size ? "" : t("Choose at least one PDF"), run: () => jobAgain(base, { variants: [...chosen], only: null }) }];
  return [
    { label: t("Only the PDFs"), run: go1({ only: ["pdf"], trial: null }) },
    { label: t("Only the text files"), run: go1({ only: ["text"], trial: null }) },
    { label: t("Other PDFs"), sub: kinds },
    { label: t("Trial: 10 pages"), run: go1({ trial: true, only: null, check: null }) },
    "-",
    { label: cap(t("with check")), run: go1({ check: true, trial: null }) },
    { label: cap(t("read the text again")), run: go1({ redo_ocr: true, trial: null }) },
    { label: cap(t("recompute everything")), run: go1({ force: true, trial: null }) },
    "-",
    { label: t("Export and copy to"), sub: () => placeItems((path) => jobAgain(base, { copy_to: path, trial: null })) },
    { label: t("All options…"), run: () => openBook(name, "export") },
  ];
}
/** "PDF · black and white", "EPUB": a finished file without the name of the book. */
function fileLabel(f) {
  const kind = f.split(".").pop().toUpperCase(), own = VARIANT_LABELS().find(([k, l]) => l && new RegExp(`_${k}\\.`).test(f));
  return kind + (own ? " · " + own[1] : /_\w+\.\w+$/.test(f) && kind === "PDF" ? " · " + f.replace(/\.\w+$/, "").split("_").pop() : "");
}
/** A finished PDF opens in the PDF program of the computer: the viewer of a browser stands still over the pages of a whole book. Where there is none, a tab. */
async function openPdf(name, file) {
  toast(t("Opens in the PDF program of this computer"));
  await api(bookApi(name, "reveal"), "POST", { what: "files", file, open: true }).catch(() => fileInTab(name, file));
}
function fileInTab(name, file) { window.open(`/api/${bookApi(name, "files/" + file.split("/").map(encodeURIComponent).join("/"))}`, "_blank", "noopener"); }
document.addEventListener("click", (e) => {
  const a = e.target.closest && e.target.closest("a[href*='/files/']"), m = a && !a.hasAttribute("download") && a.getAttribute("href").match(/^\/api\/projects\/([^/]+)\/files\/(.+\.pdf)$/i);
  if (!m || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey) return;       // (with a key held down: a tab, as the browser does it)
  e.preventDefault(); openPdf(decodeURIComponent(m[1]), decodeURIComponent(m[2]));
});
/** The finished files of a book: look at them, copy them, keep them somewhere else. */
async function finishedItems(name) {
  const info = name === S.project && S.info ? S.info : await api(bookApi(name)), files = Object.keys(info.files || {}), fin = info.finished || {}, look = files.filter((f) => /\.(pdf|epub)$/.test(f)).slice(0, 8);
  const none = !files.length;
  return [
    ...look.map((f) => ({ label: fileLabel(f), tip: f, run: () => (/\.pdf$/.test(f) ? openPdf : fileInTab)(name, f) })),
    "-", { label: t("Show in the file manager"), off: none, run: () => tell(api(bookApi(name, "reveal"), "POST", { what: "files" })) },
    { label: t("Copy to"), off: none, sub: () => placeItems((path) => tell(api(bookApi(name, "jobs"), "POST", { kind: "copy", to: path }), t("Put into the line"))) },
    { label: t("Always keep on"), sub: async () => {
      const at = await askQuiet(bookApi(name, "places")), now = at && at.finished ? at.finished.place : "", set = (path) => tell(api(bookApi(name, "jobs"), "POST", { kind: "move", finished: path }), t("Put into the line"));
      return [{ label: t("With the book"), on: !now, off: !now, run: () => set("") }, ...(await placeItems(set, now))];
    } },
    ...(fin.path ? ["-", { label: t("Copy"), sub: [{ label: t("Folder"), hint: fin.path, run: () => copyText(fin.path) }] }] : []),
  ];
}
/** A task of the queue: running, waiting, unfinished or done. */
function jobItems(j) {
  const live = j.state === "running" || j.state === "queued", auto = j.state === "queued" && (j.params || {}).auto, over = !live && j.state !== "interrupted", go1 = (what, body = {}) => () => api(`jobs/${j.id}/${what}`, "POST", body).then(() => { if (S.view === "queue") paintQueue(); });
  const n = j.state === "queued" ? queuePlace(j) : 0, waiting = (S.jobs || []).filter((x) => x.state === "queued").length, book = j.project, ask = (what) => () => api("jobs/" + what, "POST", { ids: [j.id] }).then(() => { S.jobs = (S.jobs || []).filter((x) => x.id !== j.id); paintWork(); paintQueue(); });
  return { title: `${jobKind(j.kind)} · ${bookTitle(book)}`, items: [
    ...(j.state === "interrupted" ? [{ label: t("Continue"), run: ask("resume") }, { label: t("Forget"), run: ask("dismiss") }] : []),
    ...(auto ? [{ label: t("Start now"), run: go1("move", { to: "first" }) }] : live ? [{ label: j.paused ? t("Continue") : t("Pause"), run: go1(j.paused ? "resume" : "pause") }] : []),
    ...(j.state === "queued" && !auto ? [{ label: t("Run next"), off: n === 1, run: go1("move", { to: "first" }) }, { label: t("Move up"), off: n === 1, run: go1("move", { to: "up" }) }, { label: t("Move down"), off: n >= waiting, run: go1("move", { to: "down" }) }] : []),
    ...(live && !auto ? [{ label: t("Behind the next task"), off: !!j.cancel || waiting < (j.state === "queued" ? 2 : 1), tip: t("Stop this and put it behind the next task; what is finished is kept"), run: go1("defer") }] : []),
    ...(over && canAgain(j.kind) ? [{ label: t("Run again"), run: () => jobAgain(j) }, { label: t("Run next"), tip: t("Put it first in the line"), run: () => jobAgain(j, {}, true) }] : []),
    ...(j.kind === "export" && j.state !== "running" ? [{ label: j.state === "queued" ? t("Change this task") : t("Run again differently"), sub: () => exportItems(book, j) }] : []),
    ...(over && j.kind !== "export" ? [{ label: t("Export"), sub: () => exportItems(book) }] : []),
    "-",
    { label: t("Finished files"), sub: () => finishedItems(book) },
    { label: t("Go to"), sub: bookViewItems(book) },
    { label: t("Move…"), off: live, run: () => moveBook(book) },
    ...(j.error ? ["-", { label: t("Copy the text"), run: () => copyText(tsrv(j.error)) }] : []),
    ...(live ? ["-", { label: t("Cancel"), bad: true, off: !!j.cancel, run: () => api(`jobs/${j.id}/cancel`, "POST", {}).then(() => toast(t("Stopping - what is finished is kept for the next start"))) }] : []),
  ] };
}
const LASTJOBS = { rows: [] };                       // the finished tasks as the queue shows them (they come from another list than those that run)
const jobById = (id) => (S.jobs || []).find((x) => x.id === id) || LASTJOBS.rows.find((x) => x.id === id);
onMenu("[data-job-id]", (n) => { const j = jobById(n.dataset.jobId); return j ? jobItems(j) : null; });
onMenu("#queueLine", () => {
  const live = (S.jobs || []).filter((j) => j.state === "running" || j.state === "queued"), left = leftOver();
  return [...(live.length ? [{ label: live.every((j) => j.paused) ? t("Continue all") : t("Pause all"), run: () => $("#qPauseAll").click() }] : []), ...(left.length ? [{ label: `${t("Unfinished from last time")}: ${t("Continue")}`, run: () => api("jobs/resume", "POST", {}) }] : []),
    { label: t("Add books …"), run: () => go("batch") }, { label: t("All finished"), run: () => go("history") }, "-", ...viewItems()];
});

/* ------------------------------------------------------------ books */
const bookViewItems = (name) => ["pages", "read", "edit", "issues", "export", "scan"].map((v) => ({ label: t(VIEWNAME[v]), on: S.project === name && S.view === v ? true : undefined, run: () => openBook(name, v) }));
function bookItems(name) {
  const view = BOOKVIEWS.includes(S.view) ? S.view : "pages", api1 = (body) => api(bookApi(name), "PATCH", { metadata: body }), again = () => ({ home: viewHome, library: viewLibrary, projects: viewProjects, storage: viewStorage })[S.view]?.();
  const task = (body) => () => tell(api(bookApi(name, "jobs"), "POST", body), t("Put into the line"));
  return { title: bookTitle(name), items: [
    { label: t("Open"), run: () => openBook(name, view === "pages" && S.view === "scan" ? "scan" : view) },
    { label: t("Go to"), sub: () => bookViewItems(name) },
    ...elsewhereItems(name, view), "-",
    { label: t("Create PDFs"), run: () => jobAgain({ project: name, kind: "export", params: {} }) },
    { label: t("Export differently"), sub: () => exportItems(name) },
    { label: t("Finished files"), sub: () => finishedItems(name) },
    { label: t("More tasks"), sub: () => [{ label: t("Process only"), run: task({ kind: "process" }) }, { label: t("Check"), run: task({ kind: "check" }) }, { label: t("Repair what is sure"), run: task({ kind: "repair" }) }, { label: t("Back up now"), run: task({ kind: "backup" }) }] },
    { label: t("Before the book goes back") + " …", run: () => showHandover(name) }, "-",
    { label: t("Reading status"), sub: async () => { const p = (await api("projects")).find((x) => x.name === name) || {}; return STATUS().map(([id, label]) => ({ label, on: (p.status || "") === id, run: () => api1({ status: id }).then(again) })); } },
    { label: t("Series and tags"), run: async () => {
      const p = (await api("projects")).find((x) => x.name === name) || {}, series = prompt(t("Series"), p.series || ""); if (series === null) return;
      const tags = prompt(t("Tags, separated by commas"), p.keywords || ""); if (tags === null) return;
      await api1({ series: series.trim(), keywords: tags.trim() }); again();
    } },
    { label: t("Add another scan"), sub: () => [{ label: t("Another scan with the camera"), run: () => addScan("scan", name) }, { label: t("Another scan from photos or a PDF"), run: () => addScan("import", name) }] },
    { label: t("Settings"), run: () => { localStorage.setItem("setScope", "book"); openBook(name, "settings"); } }, "-",
    { label: t("Show in the file manager"), run: () => tell(api(bookApi(name, "reveal"), "POST", { what: "book" })) },
    { label: t("Copy"), sub: async () => { const at = await askQuiet(bookApi(name, "places")); return [{ label: t("Title"), run: () => copyText(bookTitle(name)) }, { label: t("Folder"), off: !at, run: () => copyText(at.book.path) }, { label: t("Link"), run: () => copyText(linkTo(name, view)) }]; } },
    { label: t("Move…"), run: () => moveBook(name) },
    { label: t("Put into the bin"), bad: true, run: async () => { if (await binBook(name, bookTitle(name))) again(); } },
  ] };
}
onMenu("[data-proj]", (n) => (n.dataset.proj ? bookItems(n.dataset.proj) : null));
onMenu(".sbook[data-book]", (n) => { const it = bookItems(n.dataset.book); return { title: it.title, items: [...menuControls(n.querySelector(".srow2.head")).filter((x) => x.label !== t("Move…")), "-", ...it.items] }; });
onMenu("#scanSw", () => scanItems());

/* ------------------------------------------------------------ pages */
async function pagesFresh(pages) { S.pages = pages && pages.length ? pages : await api(P("pages")); if (S.view === "pages") viewPages(); else if (S.view === "edit" && ED) { const now = S.pages.find((x) => x.key === ED.p.key); if (now) { ED.p = now; edStrip(); } else if (S.pages.length) openEditor(S.pages[Math.min(ED.p.pos, S.pages.length) - 1]); } }
async function deletePage(p) {
  await api(P(`pages/${p.pos}/delete`), "POST", {}); await pagesFresh();
  toast(t("Page moved to the trash"), "", { label: t("Undo"), fn: async () => { await api(P("restore"), "POST", { scan: p.scan, part: p.part }); pagesFresh(); } });
}
async function movePageTo(p, after) {
  await api(P(`pages/${p.pos}/move`), "POST", { after }); await pagesFresh();
  const now = S.pages.find((x) => x.key === p.key);
  toast(t("Page moved"), "", { label: t("Undo"), fn: async () => { await api(P(`pages/${now ? now.pos : after + 1}/move`), "POST", { after: p.pos - 1 }); pagesFresh(); } });
}
const placeShot = (how, pos, text) => { closeModal(); S.place = how; go("scan"); setTimeout(() => { $("#placeN").value = pos; paintScan(); toast(text); }, 80); };
/** One page, wherever it is shown: the grid, the page window, the strips, the reader. */
function pageItems(p, short = false) {
  const book = S.project, put = (what, body, text = t("Saved - takes effect on the next export")) => () => tell(api(P(`pages/${p.pos}/${what}`), "POST", body), text).then((r) => pagesFresh(r && r.pages)), last = S.pages.length, ov = p.overrides || {};
  const mark = (value) => async () => { const r = await api(P(`pages/${p.pos}/mark`), "POST", { value }); pagesFresh(r.pages); };
  const text = async () => { const d = await api(P(`text/${p.pos}/words`)); copyText(d.words.map((w) => w[1]).join(" ").replace(/-\s+(?=\p{Ll})/gu, "")); };
  return { title: t("Page {n}", { n: p.pos }) + (p.label ? " " + t("(printed {l})", { l: p.label }) : ""), items: [
    ...(short ? [] : [{ label: t("Open page"), key: "Enter", run: () => pageDetail(p) }]),
    ...(S.view === "edit" ? [] : [{ label: t("Edit page"), run: () => { closeModal(); openEditor(p); } }]),
    ...(S.view === "read" ? [] : [{ label: t("Read"), run: async () => { closeModal(); READ.at = Math.max(0, p.pos - 1); go("read"); } }]),
    { label: t("Open elsewhere"), sub: () => elsewhereItems(book, "pages", p.pos) },
    { label: t("Pictures"), sub: () => [["page", t("Page (dewarped)"), p.key], ["render", t("Output (color)"), p.key], ["raw", t("Raw image"), p.scan], ["analysis", t("Analysis"), p.scan]].map(([k, label, id]) => ({ label, run: () => window.open(`/api/${P(`images/${k}/${id}`)}`, "_blank", "noopener") })) }, "-",
    { label: t("Sort"), sub: () => [{ label: t("Keep"), key: "P", on: ov.mark === "keep", run: mark("keep") }, { label: t("Retake"), key: "X", on: ov.mark === "retake", run: mark("retake") }, { label: t("Clear"), key: "U", off: !ov.mark, run: mark("none") }] },
    { label: t("Mode"), sub: () => Object.entries(MODE_LABELS()).map(([id, label]) => ({ label: cap(label), on: (p.mode || "auto") === id, run: put("mode", { mode: id }) })) },
    { label: t("Type"), sub: () => Object.entries(PAGE_TYPES()).map(([id, label]) => ({ label: cap(label), on: (ov.ptype || "auto") === id, run: put("type", { type: id }) })) },
    { label: t("Turn this page"), sub: () => [["auto", cap(t("automatic"))], [0, "0°"], [90, "90°"], [180, "180°"], [270, "270°"]].map(([v, label]) => ({ label, on: (ov.turn ?? "auto") === v, run: put("turn", { value: v }) })) },
    { label: t("Printed page number"), hint: p.label || "", run: async () => { const v = prompt(t("Printed page number"), ov.label || p.label || ""); if (v !== null) put("label", { label: v.trim() })(); } },
    { label: t("A new document begins with this page"), on: !!ov.doc_start, run: put("docstart", { value: !ov.doc_start }) }, "-",
    { label: t("Move"), sub: () => [{ label: t("To the front"), off: p.pos === 1, run: () => movePageTo(p, 0) }, { label: t("One page forward"), off: p.pos === 1, run: () => movePageTo(p, p.pos - 2) }, { label: t("One page back"), off: p.pos === last, run: () => movePageTo(p, p.pos) }, { label: t("To the end"), off: p.pos === last, run: () => movePageTo(p, last - 1) },
      { label: t("Move to position") + "…", run: () => { const n = Number(prompt(t("Move to position"), p.pos)); if (n >= 1 && n <= last && n !== p.pos) movePageTo(p, n - 1); } }] },
    { label: t("Scan"), sub: () => [{ label: t("Rescan"), run: () => placeShot("replace", p.pos, t("Replacing page {n}: start the scan", { n: p.pos })) }, { label: t("Insert pages after this"), run: () => placeShot("after", p.pos, t("New pages go after position {n}: start the scan", { n: p.pos })) }] },
    { label: t("Make this page again"), tip: t("Forget what was made of this page and make it again from the raw picture: straightening, rendering and text. Nothing else changes."), run: () => tell(api(P("jobs"), "POST", { kind: "process", redo: { pages: String(p.pos), from: "geometry" } }), t("The page is made again")) }, "-",
    { label: t("Copy"), sub: () => [{ label: t("Text"), run: text }, { label: t("Link"), run: () => copyText(linkTo(book, "pages", p.pos)) }] },
    { label: t("Delete"), bad: true, run: () => { closeModal(); deletePage(p); } },
  ] };
}
/** Several pages that were selected in the grid. */
function pagesItems(list) {
  const each = (what, body) => async () => { for (const pos of list) await api(P(`pages/${pos}/${what}`), "POST", body).catch(() => null); toast(t("Saved - takes effect on the next export"), "ok"); pagesFresh(); };
  return { title: t("{n} pages selected", { n: list.length }), items: [
    { label: t("Sort"), sub: () => [["keep", t("Keep")], ["retake", t("Retake")], ["none", t("Clear")]].map(([value, label]) => ({ label, run: each("mark", { value }) })) },
    { label: t("Mode"), sub: () => Object.entries(MODE_LABELS()).map(([mode, label]) => ({ label: cap(label), run: each("mode", { mode }) })) },
    { label: t("Type"), sub: () => Object.entries(PAGE_TYPES()).map(([type, label]) => ({ label: cap(label), run: each("type", { type }) })) },
    { label: t("Make these pages again"), run: () => tell(api(P("jobs"), "POST", { kind: "process", redo: { pages: list.join(","), from: "geometry" } }), t("Put into the line")) },
    { label: t("Stitch into one image"), run: () => $("#stitchBtn").click() }, "-",
    { label: t("Clear the selection"), run: () => { S.sel.clear(); viewPages(); } },
    { label: t("Delete"), bad: true, run: async () => {
      if (!(await askConfirm({ title: t("Delete {n} pages?", { n: list.length }), text: t("They go to the trash of the book and can be taken back."), yes: t("Delete"), danger: true }))) return;
      const gone = list.map((n) => S.pages[n - 1]).filter(Boolean);
      for (const p of [...gone].sort((a, b) => b.pos - a.pos)) await api(P(`pages/${p.pos}/delete`), "POST", {});
      S.sel.clear(); await pagesFresh();
      toast(t("{n} pages moved to the trash", { n: gone.length }), "", { label: t("Undo"), fn: async () => { for (const p of [...gone].sort((a, b) => a.pos - b.pos)) await api(P("restore"), "POST", { scan: p.scan, part: p.part }); pagesFresh(); } });
    } },
  ] };
}
const pageBy = (f) => (S.pages || []).find(f);
onMenu(".pg[data-pos]", (n) => { const pos = Number(n.dataset.pos), p = pageBy((x) => x.pos === pos); return S.selecting && S.sel.size > 1 && S.sel.has(pos) ? pagesItems([...S.sel].sort((a, b) => a - b)) : p ? pageItems(p) : null; });
onMenu("#edStrip [data-k]", (n) => { const p = pageBy((x) => x.key === n.dataset.k); return p ? pageItems(p) : null; });
onMenu("#dStrip button[data-pos]", (n) => { const p = pageBy((x) => x.pos === Number(n.dataset.pos)); return p ? pageItems(p) : null; });
onMenu("#dView img, #dView .hl", (n) => { const img = n.tagName === "IMG" ? n : null; return S.cur ? { title: pageItems(S.cur).title, items: [...(img ? pictureItems(img) : []), "-", { label: t("Display"), sub: () => menuControls($("#dSeg")) }, ...pageItems(S.cur, true).items] } : null; });
onMenu("#modalBody #dStrip, #modalBody #dSeg", () => (S.cur ? pageItems(S.cur, true) : null));
// the captures beside the camera
onMenu("#strip .cap[data-scan]", (n) => {
  const id = Number(n.dataset.scan), mine = STRIP.pages[id] || [];
  return { title: t("Capture {n}", { n: scanId(id) }), items: [{ label: t("Show larger"), run: () => openCapture(id) }, { label: t("Raw image"), run: () => window.open(`/api/${P("images/raw/" + id)}`, "_blank", "noopener") }, "-",
    ...mine.map((q) => ({ label: q.label ? t("Page {n}", { n: q.label }) : t("Position {n}", { n: q.pos }), sub: async () => { S.pages = await api(P("pages")); const p = pageBy((x) => x.key === q.key); return p ? pageItems(p).items : []; } })), "-",
    ...(mine.length ? [{ label: t("Retake"), run: () => retake(mine[0].pos) }] : [])] };
});

/* ------------------------------------------------------------ pictures, links, files */
function pictureItems(img) {
  const src = img.currentSrc || img.src, full = src.replace(/([?&])w=\d+&?/, "$1").replace(/[?&]$/, "");
  return [
    { label: t("Open in a new tab"), run: () => window.open(full, "_blank", "noopener") },
    { label: t("Copy the picture"), off: !window.ClipboardItem, run: async () => {
      const png = fetch(src).then((r) => r.blob()).then(createImageBitmap).then((b) => new Promise((done) => { const c = document.createElement("canvas"); c.width = b.width; c.height = b.height; c.getContext("2d").drawImage(b, 0, 0); c.toBlob(done, "image/png"); }));
      await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]); toast(t("Copied"), "ok");
    } },
    { label: t("Download"), run: () => { const a = document.createElement("a"); a.href = full; a.download = ""; document.body.append(a); a.click(); a.remove(); } },
  ];
}
onMenu("#bigPages img, .big, #figImg", (n) => (n.tagName === "IMG" ? pictureItems(n) : null));
onMenu("#files a[href*='/files/']", (n) => {
  const file = decodeURIComponent(n.getAttribute("href").split("/files/")[1]), id = (VARIANT_LABELS().find(([k]) => new RegExp(`_${k}\\.`).test(file)) || [])[0];
  return { title: file, items: [
    { label: t("Open"), run: () => n.click() }, /\.pdf$/.test(file) && { label: t("Open in the browser"), run: () => fileInTab(S.project, file) }, { label: t("Download"), run: () => { const a = document.createElement("a"); a.href = n.href; a.download = file; document.body.append(a); a.click(); a.remove(); } },
    { label: t("Show in the file manager"), run: () => tell(api(P("reveal"), "POST", { what: "files", file })) }, "-",
    ...(id ? [{ label: t("Make only this one again"), run: () => jobAgain({ project: S.project, kind: "export", params: {} }, { variants: [id], only: ["pdf"] }) }] : []),
    { label: t("Export differently"), sub: () => exportItems(S.project) }, "-",
    { label: t("Finished files"), sub: () => finishedItems(S.project) }, { label: t("Copy"), sub: [{ label: t("Name"), run: () => copyText(file) }, { label: t("Link"), run: () => copyText(n.href) }] }] };
});
onMenu("#files", () => finishedMenuHere());
function finishedMenuHere() { return S.project ? { title: t("Finished files"), items: [{ label: t("Finished files"), sub: () => finishedItems(S.project) }, { label: t("Export differently"), sub: () => exportItems(S.project) }] } : null; }

/* ------------------------------------------------------------ findings */
onMenu(".finding[data-pos]", (n) => {
  const book = n.dataset.book, pos = Number(n.dataset.pos);
  return { title: `${bookTitle(book)} · ${t("Position {n}", { n: pos })}`, items: [{ label: t("Look"), key: "Enter", run: () => settle(n, "look") }, { label: t("Edit page"), run: async () => { setProject(book); await refreshInfo(); S.pages = await api(P("pages")); openEditor(S.pages[pos - 1]); } }, ...elsewhereItems(book, "pages", pos), "-",
    { label: t("Retake"), key: "R", run: () => settle(n, "retake") }, { label: t("It is fine"), key: "O", run: () => settle(n, "fine") }, "-", { label: t("Copy the text"), run: () => copyText([...n.querySelectorAll(".sp > *")].map((x) => x.textContent.trim()).join("\n")) }] };
});
onMenu("#v-issues tr", (n) => {
  const j = n.querySelector("[data-jump]"), d = n.querySelector("[data-dn]"); if (!j || !d) return null;
  const pos = Number(j.dataset.jump), i = S.issues.find((x) => issueId(x) === d.dataset.dn), same = i ? S.issues.filter((x) => x.code === i.code) : [], page = async (then) => { S.pages = await api(P("pages")); const p = S.pages[pos - 1]; if (p) then(p); };
  return { title: t("Position {n}", { n: pos }), items: [{ label: t("Open page"), run: () => page(pageDetail) }, { label: t("Edit page"), run: () => page(openEditor) }, { label: t("Show in the book"), run: () => j.click() }, ...menuControls(n.lastElementChild), "-",
    ...(same.length > 1 ? [{ label: t("All {n} of this kind: done", { n: same.length }), run: () => { markDone(same); badge(); viewIssues(); } }] : []),
    ...(i && !LOSS.has(i.code) ? [{ label: t("Do not show this kind again"), run: () => { setQuiet(i.code, true); badge(); viewIssues(); } }] : []),
    { label: t("Copy the text"), run: () => { const x = issueText(i || {}); copyText(`${t("Position {n}", { n: pos })}: ${x.message} ${x.action}`); } }] };
});

/* ------------------------------------------------------------ reader */
onMenu(".sheet[data-key]", (n, e) => {
  const at = READ.pages.findIndex((q) => q.key === n.dataset.key), pg = READ.pages[at]; if (!pg) return null;
  const chosen = String(getSelection() || "").replace(/\s+/g, " ").trim(), fig = e.target && e.target.closest && e.target.closest(".figspot"), short1 = chosen.length > 24 ? chosen.slice(0, 23) + "…" : chosen;
  return { title: pg.label ? t("Page {n}", { n: pg.label }) : t("Position {n}", { n: pg.pos }), items: [
    ...(fig ? [{ label: t("Show larger"), run: () => fig.click() }, "-"] : []),
    ...(chosen ? [{ label: t("Copy with source"), run: () => copyCited() }, { label: t("Copy with source and link"), off: !READ.pdf, tip: t("The link opens the finished PDF at this page"), run: () => copyCited(true) }, { label: t("Copy the text"), run: () => copyText(chosen) }, { label: t("Copy as picture"), run: copyPicture }, { label: t("Find “{x}” in this book", { x: short1 }), run: () => { $("#rFind").value = chosen; findInBook(chosen); } }, "-"] : []),
    { label: SPEAK.on ? t("Stop reading") : t("Read aloud"), off: !window.speechSynthesis, run: () => { if (SPEAK.on) return hush(); READ.at = at; paintRead(); readAloud(); } },
    { label: t("Magnifier"), key: "L", on: LOUPE.on, run: () => toggleLoupe() }, { label: t("Two pages"), on: !READ.single, run: () => $("#rView").click() },
    { label: rmOf(pg.key, "page").length ? t("Remove the bookmark") : t("Bookmark this page"), key: "B", run: () => rmPage(pg.key) }, { label: t("Bookmarks and marks"), run: openMarks },
    { label: t("Contents"), run: openOutline }, ...(READ.figList.length ? [{ label: t("All pictures"), run: () => openGallery() }] : []), "-",
    { label: t("Copy the citation"), run: () => copyText(sourceOf(pg.label)) }, { label: "BibTeX", run: () => copyText(READ.bibtex) },
    { label: t("This page"), sub: async () => { S.pages = await api(P("pages")); const p = pageBy((x) => x.key === pg.key); return p ? pageItems(p).items : []; } }] };
});

/* ------------------------------------------------------------ settings, messages, tabs, navigation */
onMenu(".sr[data-row]", (n) => {
  const k = n.dataset.row, box = n.querySelector("[data-k]"), bookLevel = $("#setScope .on")?.dataset.sc === "book", name = n.querySelector(".srn")?.firstChild?.textContent.trim() || k, val = box && (box.type === "checkbox" ? box.checked : box.type === "number" ? Number(box.value) : box.dataset.b ? box.value === "true" : box.value);
  const own = menuControls(n).filter((x) => x.label && x.label !== t("Take back")), back = n.querySelector("[data-reset],[data-plreset]");
  return { title: name, items: [...own.filter((x) => !(back && x.label === (back.getAttribute("aria-label") || back.title))), "-",
    ...(back ? [{ label: t("Take back"), off: !n.classList.contains("changed"), run: () => back.click() }] : []),
    ...(bookLevel && box ? [{ label: t("Same for all books"), run: async () => { await api("settings", "PATCH", { settings: { [k]: val } }); toast(t("Saved"), "ok"); viewSettings(); } }] : []),
    ...(box ? [{ label: t("Copy the value"), run: () => copyText(String(val)) }] : []),
    ...(n.dataset.local || k.startsWith("place_") ? [] : [{ label: t("Copy for the command line"), hint: k, run: () => copyText(`jbs set ${bookLevel && S.project ? `"${S.project}"` : "all"} ${k} ${val === undefined ? "" : /\s/.test(String(val)) ? `"${val}"` : val}`.trim()) }])] };
});
onMenu("#drawerList li, #toast .tcard", (n) => {
  const it = menuControls(n), del = n.querySelector(".del"), text = [...n.querySelectorAll(":scope > :not(time):not(button):not(i)")].map((x) => x.textContent.trim()).filter(Boolean).join(" ") || n.textContent.trim();
  return [...it.filter((x) => !del || x.label !== del.title), "-", { label: t("Copy the text"), run: () => copyText(text) }, ...(del ? [{ label: t("Remove this message"), run: () => del.click() }, { label: t("Remove all messages"), run: () => $("#drawerClear").click() }] : [])];
});
onMenu("#tabs .tab", (n) => (EMBED ? null : tabItems(Number(n.dataset.id))));
onMenu("#tabs .grp", (n) => groupItems(Number(n.dataset.g)));
onMenu("#tabs", () => [{ label: t("Open another book in a new tab"), run: () => $("#tabPlus").click() }]);
onMenu("#nav button[data-v], #subnav button[data-v]", (n) => { const v = n.dataset.v, own = BOOKVIEWS.includes(v) || v === "scan" ? S.project : S.project || null; return { title: n.textContent.trim(), items: [{ label: t("Open"), run: () => go(v) }, ...elsewhereItems(own, v)] }; });
onMenu("#work .wrow, #work", (n) => {
  const b = n.querySelector("[data-cancel],[data-pause]"), j = n.id === "work" ? null : b && jobById(b.dataset.cancel || b.dataset.pause);
  const own = [{ label: t("Queue"), run: () => go("queue") }, { label: folded() ? t("Unfold") : t("Fold up"), run: () => (folded() ? unfoldWork() : foldWork()) }, { label: t("Back to its place"), run: () => { for (const k of Object.keys(WP)) if (k !== "collapsed") delete WP[k]; saveWP(); paintWork(); } }];
  if (!j) return n.id === "work" ? own : null;
  const it = jobItems(j); return { title: it.title, items: [...it.items, "-", ...own] };
});
onMenu("#disk, #diskPop", () => [{ label: t("Storage"), run: () => go("storage") }, { label: t("Optimise performance"), run: () => tuneDisks() }]);

/* ------------------------------------------------------------ whatever has buttons, and the empty space of a view */
onMenu(".sr, .srow2, .clrow, .rrow, .remdev, .binhead, .qrow, .notices > .card, .job, .scanrow, .rawbook, .stub, .plpick", (n) => { const it = menuControls(n); return it.length ? it : null; });
onMenu("#modalBody", (n) => { const it = menuControls(n, 14); return [...it, "-", { label: t("Close"), key: "Esc", run: () => closeModal() }]; });
/** The buttons at the top of the view, as commands. */
const VIEWBAR = { pages: "#v-pages .stickytools", issues: "#v-issues > .row", export: "#v-export .xbtns", queue: "#v-queue > .row", bin: "#v-bin .binhead", read: "#v-read .readbar", edit: "#v-edit .ed-head", scan: "#v-scan .toolbar" };
function viewItems() {
  const u = (S.undo || [])[(S.undo || []).length - 1], own = BOOKVIEWS.includes(S.view) || S.view === "scan";
  return [
    ...(u ? [{ label: `${t("Undo")}: ${u.msg.length > 40 ? u.msg.slice(0, 39) + "…" : u.msg}`, key: "Ctrl Z", run: () => { S.undo.splice(S.undo.indexOf(u), 1); u.fn(); toast(t("Undone: {what}", { what: u.msg }), "ok"); } }] : []),
    { label: t("Go to"), sub: () => GROUPS.map(([name, views]) => ({ label: t(name), sub: views.map((v) => ({ label: t(VIEWNAME[v]), on: v === S.view, run: () => go(v) })) })) },
    { label: t("Open elsewhere"), sub: () => elsewhereItems(own || S.project ? S.project : null, S.view) },
    { label: t("Reload"), run: () => go(S.view) }, "-",
    { label: t("Command palette"), key: "Ctrl K", run: () => document.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ctrlKey: true, bubbles: true })) },
    { label: t("Keyboard shortcuts"), key: "?", run: () => { if (document.activeElement) document.activeElement.blur(); document.dispatchEvent(new KeyboardEvent("keydown", { key: "?", bubbles: true })); } },
    { label: t("Settings"), run: () => go("settings") }];
}
onMenu(".view.on, main, body", () => {
  if (!S.view || $("#modal") && !$("#modal").classList.contains("hidden")) return null;
  const bar = VIEWBAR[S.view] && $(VIEWBAR[S.view]), book = BOOKVIEWS.includes(S.view) && S.project;
  return { title: t(VIEWNAME[S.view] || "Start"), items: [...(bar ? menuControls(bar, 12) : []), ...(S.view === "home" || S.view === "projects" ? [{ label: t("New project"), run: () => { S.newProject = true; go("projects"); } }] : []), "-", ...(book ? [{ label: bookTitle(book), sub: () => bookItems(book).items }] : []), ...viewItems()] };
});
