"use strict";
// The queue: several books one after another. Left the books to put in, right what to do with them; below the line of
// tasks with the time that is left for all of them together.

const QSTATE = () => ({ running: cap(t("running")), queued: cap(t("waiting in the queue")), interrupted: cap(t("unfinished")), done: cap(t("done")), error: cap(t("error")), cancelled: cap(t("cancelled")) });

/** Seconds left for everything that runs or waits: the running one by its own count, the waiting ones by their estimates. */
function queueLeft(jobs = S.jobs || []) {
  let total = 0, unknown = 0;
  for (const j of jobs) {
    if (j.state === "running") total += j.left_s || (j.est_s || 0);
    else if (j.state === "queued") { if (j.est_s == null) unknown++; else total += j.est_s; }
  }
  return { seconds: total, unknown, count: jobs.filter((j) => j.state === "running" || j.state === "queued").length };
}
/** "3 tasks · about 25 min left · done around 14:35" */
function queueSummary(jobs) {
  const q = queueLeft(jobs); if (!q.count) return "";
  const at = clockAt(Date.now() + q.seconds * 1000);
  return t("{n} in the line", { n: q.count }) + (q.seconds ? " · " + t("about {m} left", { m: mins(q.seconds) }) + " · " + t("done around {c}", { c: at }) : "") + (q.unknown ? " · " + t("{n} without an estimate", { n: q.unknown }) : "");
}

/** The row of one task; waiting ones can be moved up, down or to the front. */
function queueRow(j, waiting) {
  const bars = justDone(j) ? asFull(j) : j;
  const auto = j.state === "queued" && (j.params || {}).auto, state = QSTATE()[j.state] || j.state, say = (j.state === "running" && !j.paused) || auto || (j.cancel && j.state === "running") ? jobSay(j, false) : j.state === "error" ? tsrv(j.error || "") : j.state === "cancelled" && j.ended ? clockAt(j.ended * 1000) : "";
  const pct = j.total ? Math.round((1000 * j.done) / j.total) / 10 : 0;
  const move = auto ? `<button class="b" data-qmove="${j.id}" data-to="first">${esc(t("Start now"))}</button>` : j.state === "queued" ? `<button class="b" data-qmove="${j.id}" data-to="first" title="${esc(t("Run next"))}" aria-label="${esc(t("Run next"))}">⇈</button><button class="b" data-qmove="${j.id}" data-to="up" aria-label="${esc(t("Move up"))}">↑</button><button class="b" data-qmove="${j.id}" data-to="down" aria-label="${esc(t("Move down"))}">↓</button>` : "";
  const act = auto ? `<button class="b" data-cancel="${j.id}" ${j.cancel ? "disabled" : ""}>${esc(t("Cancel"))}</button>` : j.state === "running" || j.state === "queued" ? `<button class="b" data-pause="${j.id}" data-to="${j.paused ? "resume" : "pause"}">${esc(j.paused ? t("Continue") : t("Pause"))}</button><button class="b" data-defer="${j.id}" ${j.cancel ? "disabled" : ""} title="${esc(t("Stop this and put it behind the next task; what is finished is kept"))}">${esc(t("Later"))}</button><button class="b" data-cancel="${j.id}" ${j.cancel ? "disabled" : ""}>${esc(t("Cancel"))}</button>` : "";
  const p = j.params || {}, opts = [p.force ? t("recompute everything") : "", p.redo_ocr ? t("read the text again") : "", p.check && j.kind === "export" ? t("with check") : "", p.trial ? t("Trial: 10 pages") : "", p.copy_to || j.kind === "copy" ? "→ " + folderName(p.copy_to || p.to || "") : "", p.only ? p.only.map((g) => (g === "pdf" ? "PDF" : t("text"))).join(" + ") : ""].filter(Boolean).join(" · ");
  const eta = j.state === "queued" && j.est_s != null ? `≈ ${mins(j.est_s)}` : jobWhen(j);      // (the time is said once: how long, and until when)
  return `<div class="qrow ${bars.finished ? "running" : j.state}" data-job-id="${esc(j.id)}"><span class="qn">${j.state === "queued" ? waiting : j.state === "running" ? (j.paused ? ico("pause") : "▶") : bars.finished ? ico("check") : ""}</span>
    <span class="qt"><span class="qh"><b>${esc(jobKind(j.kind))}</b> ${esc(bookTitle(j.project))}${opts ? ` <em>${esc(opts)}</em>` : ""}</span><small>${auto ? "" : esc(j.paused ? t("Paused") : state)}${say && !auto ? " · " + esc(say) : esc(auto ? say : "")}${eta ? " · " + esc(eta) : ""}</small></span>
    <span class="qa">${move}${act}${j.state === "interrupted" ? `<button class="b pri" data-resume="1" data-one="${j.id}">${esc(t("Continue"))}</button><button class="b" data-dismiss="1" data-one="${j.id}">${esc(t("Forget"))}</button>` : ""}${moreButton()}</span>
    ${bars.state === "running" && bars.total ? `<div class="qbars">${stepBar(bars, bars.finished ? 100 : pct)}${overallBar(bars)}</div>` : ""}</div>`;
}

/** The work in the background (reading and rendering of new captures) is part of the line too, below the tasks. */
function bgRow() {
  const bg = typeof bgActive === "function" ? bgActive() || bgHeld() : null; if (!bg) return "";
  return `<div class="qrow ${bg.user_paused ? "queued" : "running"}"><span class="qn">${bg.user_paused ? "" : '<span class="spin"></span>'}</span><span class="qt"><span class="qh"><b>${esc(t("Background"))}</b> ${esc(bookTitle(bg.project))}</span><small>${bgSay(bg)}</small></span><span class="qa">${bgSwitch(bg)}</span>
    <div class="qbars">${bgBar(bg)}</div></div>`;
}

/** The line itself, redrawn every second while the tab is open. */
function paintQueue() {
  const box = $("#queueLine"); if (!box) return;
  const rank = { running: 0, queued: 1, interrupted: 2 };
  const jobs = (S.jobs || []).filter((j) => ["running", "queued"].includes(j.state) || leftOver().includes(j) || (j.ended && Date.now() / 1000 - j.ended < 60))
    .sort((a, b) => (justDone(a) ? -1 : rank[a.state] ?? 3) - (justDone(b) ? -1 : rank[b.state] ?? 3) || (a.order ?? 0) - (b.order ?? 0) || a.started - b.started);
  const bg = bgActive() || bgHeld(), then = bg && bgThenCheck(bg); if (then) jobs.splice(jobs.indexOf(then), 1);      // said in the line of the background
  let waiting = 0;
  const left = jobs.filter((j) => j.state === "interrupted").length > 1;          // a single one has its buttons in its own line
  setHtml(box, `<div class="row qhead"><span class="hint">${esc(queueSummary(jobs) || (bgRow() ? "" : t("Nothing is waiting")))}</span><span class="sp"></span>${left ? `<span class="hint">${esc(t("Unfinished from last time"))}</span><button class="b pri" data-resume="1">${esc(t("Continue"))}</button><button class="b" data-dismiss="1">${esc(t("Forget"))}</button>` : ""}</div>${jobs.map((j) => queueRow(j, j.state === "queued" ? ++waiting : 0)).join("")}${bgRow()}`);
}

let QCAND = [];
/** Queue > Line: what runs and what waits, with the time left; adding books and the finished work are one click away. */
async function viewQueue() {
  const v = $("#v-queue");
  if (!v.dataset.built) {
    v.dataset.built = 1;
    v.innerHTML = `<div class="row"><h2 style="margin:0">${esc(t("Queue"))}</h2><span class="sp"></span><button class="b" id="qPauseAll"></button><button class="b pri" id="qAdd">${esc(t("Add books …"))}</button></div>
      <div class="card" id="queueLine" style="margin:12px 0"></div><div id="qRecent"></div>`;
    $("#qAdd").onclick = () => go("batch");
    $("#qPauseAll").onclick = async () => {
      const live = (S.jobs || []).filter((j) => j.state === "running" || j.state === "queued"), pause = !live.every((j) => j.paused);
      for (const j of live) if (!!j.paused !== pause) await api(`jobs/${j.id}/${pause ? "pause" : "resume"}`, "POST").catch(() => {});
    };
  }
  paintQueue();
  paintQueueRecent();
}
/** Pause or continue all at once: the label follows what the jobs do. */
function paintQueueHead() {
  const b = $("#qPauseAll"); if (!b) return;
  const live = (S.jobs || []).filter((j) => j.state === "running" || j.state === "queued");
  b.classList.toggle("hidden", !live.length);
  b.textContent = live.length && live.every((j) => j.paused) ? t("Continue all") : t("Pause all");
}
/** The last few finished tasks below the line (the whole list: Queue > Done). */
async function paintQueueRecent() {
  const box = $("#qRecent"); if (!box) return;
  LASTJOBS.rows = await api("jobs/history").catch(() => []);
  const rows = LASTJOBS.rows.slice(0, 4);
  setHtml(box, rows.length ? `<div class="row" style="align-items:center;margin-bottom:6px"><b>${esc(t("Done"))}</b><span class="sp"></span><button class="b sm" data-go="history">${esc(t("All finished"))}</button></div><div class="card qhist">${rows.map(historyRow).join("")}</div>` : "");
  box.onclick = historyClick;
}
/** The buttons of the finished tasks, on the queue page and in the whole list. */
async function historyClick(e) {
  const g = e.target.closest("[data-go]"), again = e.target.closest("[data-again]"), open = e.target.closest("[data-open]");
  if (g) return go(g.dataset.go);
  if (again) { const j = LASTJOBS.rows.find((x) => x.id === again.dataset.again); if (j) { again.disabled = true; await jobAgain(j, {}, !!again.dataset.first); again.disabled = false; } }
  if (open) { setProject(open.dataset.open); await refreshInfo(); go(open.dataset.to); }
}
/** One finished task: what, which book, how it ended, how long it took. */
function historyRow(j) {
  const secs = Math.round(j.worked || 0), took = secs >= 60 ? `${Math.floor(secs / 60)} min ${secs % 60} s` : `${secs} s`;
  const at = j.ended ? new Date(j.ended * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
  const m = j.summary, p = j.params || {};
  const res = j.state === "error" ? tsrv(j.error || "") : j.state === "cancelled" ? t("cancelled") : m ? t("{pages} pages, {files} files ({mb} MB)", { pages: m.pages, files: m.files, mb: m.mb }) + (m.problems ? " · " + t("{n} problems found when the files were opened again", { n: m.problems }) : "") : "";
  const opts = [p.force ? t("recompute everything") : "", p.redo_ocr ? t("read the text again") : "", p.check && j.kind === "export" ? t("with check") : "", p.trial ? t("Trial: 10 pages") : "", p.copy_to || j.kind === "copy" ? "→ " + folderName(p.copy_to || p.to || "") : "", p.only ? p.only.map((g) => (g === "pdf" ? "PDF" : t("text"))).join(" + ") : ""].filter(Boolean).join(" · ");
  const kind = j.state === "error" || (m && m.problems) ? "bad" : j.state === "cancelled" ? "warn" : "ok";
  return `<div class="qrow done ${kind}" data-job-id="${esc(j.id)}"><span class="qn"><i class="nicon" aria-hidden="true"></i></span><span class="qt"><span class="qh"><b>${esc(jobKind(j.kind))}</b> ${esc(bookTitle(j.project))}${opts ? ` <em>${esc(opts)}</em>` : ""}</span><small>${esc([at, secs ? took : "", res].filter(Boolean).join(" · "))}</small></span>
    <span class="qa">${canAgain(j.kind) ? `<button class="b" data-again="${esc(j.id)}">${esc(t("Run again"))}</button><button class="b" data-again="${esc(j.id)}" data-first="1" title="${esc(t("Put it first in the line"))}">${esc(t("Run next"))}</button>` : ""}<button class="b" data-open="${esc(j.project)}" data-to="${j.kind === "check" ? "issues" : ["export", "copy"].includes(j.kind) ? "export" : "pages"}">${esc(t("Show"))}</button>${moreButton()}</span></div>`;
}
/** Queue > Done: everything that ran since jbs started, newest first, with a way to run it again. */
async function viewHistory() {
  const v = $("#v-history");
  if (!v.dataset.html) v.innerHTML = `<div class="card"><span class="spin"></span></div>`;
  const rows = LASTJOBS.rows = await api("jobs/history").catch(() => []);
  setHtml(v, `<h2>${esc(t("Done"))}</h2>` + (rows.length ? `<div class="card qhist">${rows.map(historyRow).join("")}</div><p class="hint">${esc(t("The list starts again when jbs is restarted."))}</p>` : `<div class="card empty">${esc(t("Nothing finished yet"))}</div>`));
  v.onclick = historyClick;
}
/** Queue > Batch: choose books and what to do with them, then put them into the line. */
async function viewBatch() {
  const v = $("#v-batch");
  if (!v.dataset.built) {
    v.dataset.built = 1;
    v.innerHTML = `<h2>${esc(t("Batch"))}</h2><div class="grid cols2 qgrid"><div class="card" id="qBooks"><span class="spin"></span></div><div class="card" id="qOpts"></div></div><div class="card qpanel hidden" id="qPanel"></div>`;
  }
  try { QCAND = await api("jobs/candidates"); } catch (e) { $("#qBooks").innerHTML = `<p class="bad">${esc(tsrv(e.message))}</p>`; return; }
  paintQueueForm();
}
/** The number on the Queue tab: tasks that run or wait. */
function paintQueueBadge() {
  const n = queueLeft().count;
  document.querySelectorAll(".queueBadge").forEach((x) => { x.textContent = n || ""; x.classList.toggle("hidden", !n); });
}

/** The books to choose from and the options for the whole batch. */
function paintQueueForm() {
  const keep = new Set([...document.querySelectorAll("#qBooks input[data-book]:checked")].map((x) => x.dataset.book)), first = !document.querySelector("#qBooks input[data-book]");
  const NAME = () => ({ never: t("never exported"), behind: t("files are behind"), current: t("up to date") });
  const GROUP = (g) => (g === "pdf" ? "PDF" : t("text"));
  const o = QOPT;
  $("#qBooks").innerHTML = QCAND.length ? `<div class="row"><b>${esc(t("Books"))}</b><span class="sp"></span><button class="b" data-ab="need">${esc(t("All that need it"))}</button><button class="b" data-ab="all">${esc(t("All"))}</button><button class="b" data-ab="none">${esc(t("None"))}</button></div>
    <div class="rlist qlist">${QCAND.map((b) => `<label class="rrow"><input type="checkbox" data-book="${esc(b.name)}" ${(first ? false : keep.has(b.name)) ? "checked" : ""}><span class="rt"><b>${esc(b.title)}</b><small>${esc(t("{n} pages", { n: b.pages }))} · ${esc(NAME()[b.state])}${b.behind.length ? ": " + esc(b.behind.map(GROUP).join(" + ")) : ""}</small></span><em class="qest" data-est="${esc(b.name)}"></em></label>`).join("")}</div>`
    : `<div class="empty">${esc(t("There are no books with pages yet."))}</div>`;
  $("#qOpts").innerHTML = `<b>${esc(t("What to do"))}</b>
    <div class="seg" id="qKind" style="margin:8px 0">${[["export", t("Create PDFs")], ["process", t("Process only")], ["check", t("Check")], ["repair", t("Repair what is sure")]].map(([id, l]) => `<button data-k="${id}" class="${o.kind === id ? "on" : ""}">${esc(l)}</button>`).join("")}</div>
    <div class="qopts" id="qRenew">
      <div class="seg" id="qScope" title="${esc(t("a book that is behind renews only its PDFs or only its text files where that is enough"))}"><button data-p="part" class="${o.part ? "on" : ""}">${esc(t("only what is out of date"))}</button><button data-p="all" class="${o.part ? "" : "on"}">${esc(t("Renew all files"))}</button></div>
      <label class="chk"><input type="checkbox" id="qRedo" ${o.redo ? "checked" : ""}> ${esc(t("read the text again"))}<small class="hint">${esc(t("after changing the languages: every page is read again"))}</small></label>
    </div>
    <div class="row qgo"><button class="b pri" id="qGo">${esc(t("Put into the queue"))}</button><span class="hint" id="qSum"></span></div>`;
  // the options of the export view, the same panel: what is not touched stays "as set in each book" (a dash); what is touched is written into every ticked book
  const panelBox = $("#qPanel");
  panelBox.innerHTML = `<div id="qRows">${xPdfRow(o.draft, true, "q")}${xOptsRow(o.draft, true, false, "q")}${xMoreRow(o.draft, true, "q")}</div>`;
  refineExportOptions(panelBox, { settings: o.draft }, {
    neutral: true, prefix: "q", preset: o.preset,
    save: (patch) => { for (const [k, v] of Object.entries(patch)) { if (v === undefined) delete o.draft[k]; else o.draft[k] = v; } o.preset = "custom"; return Promise.resolve(); },
    repaint: () => paintQueueForm(),
    onPreset: (id, settings) => { o.preset = id; o.draft = settings ? { ...settings } : {}; paintQueueForm(); },
  });
  panelBox.onchange = (e) => {                                   // what the panel does not know by name: the PDFs, the extra files, the two switches
    const x = e.target; if (x.dataset.k) return;
    if (x.id === "qOcr") o.draft.ocr = x.checked; else if (x.id === "qOwn") o.draft.own_page_sizes = x.checked; else if (x.id === "qEmpty") o.draft.skip_empty_pages = x.checked;
    else if (x.type === "checkbox" && x.value) {
      const ids = [...panelBox.querySelectorAll("#qPdf input:checked, [data-slot=extras] input[value]:checked")].map((c) => c.value);
      if (ids.length) o.draft.variants = ids; else delete o.draft.variants;
    } else return;
    o.preset = "custom"; paintQueueForm();
  };
  const reflect = () => {
    o.kind = $("#qKind .on").dataset.k; o.part = $("#qScope .on").dataset.p === "part"; o.redo = $("#qRedo").checked;
    document.querySelectorAll("#qScope button").forEach((x) => (x.disabled = o.kind !== "export")); $("#qRedo").disabled = o.kind !== "export"; $("#qPanel").classList.toggle("hidden", o.kind !== "export");
    let total = 0, n = 0;
    document.querySelectorAll("#qBooks input[data-book]").forEach((x) => {
      const b = QCAND.find((c) => c.name === x.dataset.book), est = o.redo ? b.est_full_s : b.est_s;
      document.querySelector(`[data-est="${CSS.escape(b.name)}"]`).textContent = est != null && o.kind !== "check" ? `≈ ${mins(est)}` : "";
      if (x.checked) { n++; total += est || 0; }
    });
    $("#qSum").textContent = n ? t("{n} books", { n }) + (total ? " · " + t("about {m}", { m: mins(total) }) : "") : t("Tick at least one book on the left");
    if (!$("#qGo").dataset.busy) $("#qGo").disabled = !n;                          // nothing ticked: the button says so by being off
  };
  document.querySelectorAll("#qBooks [data-ab]").forEach((b) => (b.onclick = () => { document.querySelectorAll("#qBooks input[data-book]").forEach((x) => (x.checked = b.dataset.ab === "all" ? true : b.dataset.ab === "none" ? false : QCAND.find((l) => l.name === x.dataset.book).state !== "current")); reflect(); }));
  $("#qBooks").onchange = reflect; $("#qOpts").onchange = reflect;
  $("#qScope").onclick = (e) => { const b = e.target.closest("button"); if (!b || b.disabled) return; document.querySelectorAll("#qScope button").forEach((x) => x.classList.toggle("on", x === b)); reflect(); };
  $("#qKind").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; document.querySelectorAll("#qKind button").forEach((x) => x.classList.toggle("on", x === b)); reflect(); };
  $("#qGo").onclick = async () => {
    reflect();
    const chosen = [...document.querySelectorAll("#qBooks input[data-book]:checked")].map((x) => QCAND.find((l) => l.name === x.dataset.book)); if (!chosen.length) return toast(t("Choose at least one book"), "warn");
    $("#qGo").disabled = true; $("#qGo").dataset.busy = 1;
    let added = 0, already = 0;
    try {
      for (const b of chosen) {                                                       // one by one: the line keeps the order of the list
        const body = { kind: o.kind, projects: [b.name] };
        if (o.kind === "export" && Object.keys(o.draft).length) await api(`projects/${encodeURIComponent(b.name)}`, "PATCH", { settings: o.draft });      // what was chosen goes into the book, as in its own export view
        if (o.kind === "export") {
          if (o.redo) body.redo_ocr = true;
          if (o.part && b.state === "behind" && b.behind.length < 2) body.only = b.behind;
        }
        const r = await api("jobs/batch", "POST", body);
        if (r && r[0] && r[0].already) already++; else added++;
      }
      if (added) toast(t("Added to the line: {n}", { n: added }), "ok");
      if (already) toast(t("Already in the line: {n}", { n: already }), "warn");
      if (added) { delete $("#qGo").dataset.busy; go("queue"); return; }                  // the line itself is the next thing to look at
    } catch (e) { toast(tsrv(e.message), "bad"); }
    delete $("#qGo").dataset.busy; reflect(); paintQueue();
  };
  reflect();
}
const QOPT = { preset: "", draft: {}, kind: "export", part: true, redo: false };

document.addEventListener("click", async (e) => {                // move a waiting task
  const b = e.target.closest("[data-qmove]"); if (!b) return;
  try { await api(`jobs/${b.dataset.qmove}/move`, "POST", { to: b.dataset.to }); } catch (err) { toast(tsrv(err.message), "bad"); }
});
document.addEventListener("click", (e) => { const g = e.target.closest("#queueLine [data-go]"); if (g) go(g.dataset.go); });
setInterval(() => { if (S.view === "queue") { paintQueue(); paintQueueHead(); } }, 1000);
