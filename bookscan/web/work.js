"use strict";
// What is being worked on, visible everywhere: the bar under the header and a turning ring on the cards concerned.
// Also: the camera preview rests when nobody needs it.

const liveJobs = () => (S.jobs || []).filter((j) => j.state === "running" || j.state === "queued");
const STAGE = () => ({ geo: t("straightening"), ocr: t("reading text"), render: t("rendering") });

/** Time left for the whole export, from how fast the weighted share has grown since it was first seen (stages that were skipped
 *  as already done do not distort it). "" while there is too little to go by. */
const OVERALL_SEEN = {};
function overallLeft(j) {
  if (j.state !== "running" || !j.phase) return "";
  const now = Date.now(), o = j.overall || 0;
  let s = OVERALL_SEEN[j.id];
  if (!s || o < s.o) s = OVERALL_SEEN[j.id] = { o, at: now };
  const secs = (now - s.at) / 1000, made = o - s.o;
  if (made < 0.4 || secs < 8) return "";
  const left = ((100 - o) / made) * secs;
  return left < 90 ? t("less than a minute left") : t("about {m} min left", { m: Math.round(left / 60) });
}

/** Second bar over the one of the current run: how far the whole export is (finished runs plus the share of this one). */
function overallBar(j) {
  if (!j.phase || j.state !== "running") return "";
  const pct = Math.min(100, Math.round(j.overall || 0));
  return `<div class="bar all" title="${esc(t("Whole export: run {k} of {n}", { k: j.phase, n: j.phases }))} · ${pct} %"><i style="width:${pct}%"></i></div>`;
}

function paintWork() {
  const bar = $("#work"); if (!bar) return;
  const rows = liveJobs().map((j) => {
    const pct = j.total ? Math.round((100 * j.done) / j.total) : 0;
    return `<div class="wrow"><span class="spin"></span><b>${esc(t(j.kind))}</b> <span>${esc(j.project)}</span>
      <span class="hint">${j.phase && j.state === "running" ? esc(t("run {k} of {n}", { k: j.phase, n: j.phases })) + ` (${Math.round(j.overall || 0)} %) · ` : ""}${esc(j.cancel ? t("stopping …") : j.state === "queued" ? t("waiting") : tsrv(j.stage))} ${j.total ? `${j.done}/${j.total}` : ""}${overallLeft(j) ? " · " + esc(t("whole export")) + ": " + esc(overallLeft(j)) : ""}</span>
      ${overallBar(j)}<div class="bar"><i style="width:${pct}%"></i></div><button class="b" data-cancel="${j.id}" ${j.cancel ? "disabled" : ""}>${esc(t("Cancel"))}</button></div>`;
  });
  const bg = S.bg;
  if (bg && !bg.user_paused && bg.total && ((bg.active || []).length || bg.stage === "render" || bg.waiting)) {
    rows.push(`<div class="wrow"><span class="spin"></span><b>${esc(t("Background"))}</b> <span>${esc(bg.project || "")}</span>
      <span class="hint" title="${esc(t("Straightening and reading count as one step each per capture. Only what is new or was changed is computed."))}">${esc(STAGE()[bg.stage] || t("waiting"))} · ${esc(t("step {d} of {n}", { d: bg.done, n: bg.total }))}${bg.battery ? " · " + esc(t("on battery, slower")) : ""}</span><div class="bar"><i style="width:${Math.round((100 * bg.done) / bg.total)}%"></i></div></div>`);
  }
  setHtml(bar, rows.join(""));
  bar.classList.toggle("hidden", !rows.length);
  document.documentElement.style.setProperty("--work", rows.length ? bar.offsetHeight + 8 + "px" : "0px");
  paintRings();
}
/** A ring on every card that is being computed: a page (by its capture), a book (by its name). */
function paintRings() {
  const bg = S.bg || {}, jobs = liveJobs();
  const active = new Set(bg.project === S.project ? bg.active || [] : []), queued = new Set(bg.project === S.project ? bg.queued || [] : []);
  const job = jobs.find((j) => j.project === S.project && j.state === "running" && j.total);
  document.querySelectorAll("#pgrid .pg").forEach((c) => {
    const scan = Number(c.dataset.scan), pos = Number(c.dataset.pos);
    const busy = active.has(scan) || (!!job && pos > job.done && pos <= job.done + 4);
    c.classList.toggle("busy", busy);
    // the disc stays on every picture while the export runs and fills with the runs it has been through; only the turning ring says "this one is being worked on now"
    if (job && job.phase) {
      const w = job.weights || [], before = w.slice(0, job.phase - 1).reduce((x, y) => x + y, 0), f = Math.round(before + (pos <= job.done ? w[job.phase - 1] || 0 : 0));
      c.style.setProperty("--run", f); c.dataset.run = `${job.phase}/${job.phases}`;
    } else { c.style.removeProperty("--run"); delete c.dataset.run; }
    c.classList.toggle("queued", !busy && (queued.has(scan) || (!!job && pos > job.done)));
  });
  document.querySelectorAll("[data-proj]").forEach((c) => {
    const j = jobs.find((x) => x.project === c.dataset.proj), b = bg.project === c.dataset.proj && bg.waiting + bg.running > 0 && bg.total;
    const pct = j ? (j.total ? (100 * j.done) / j.total : 3) : b ? (100 * bg.done) / bg.total : null;
    let ring = c.querySelector(":scope > .donut");
    if (pct === null) { if (ring) ring.remove(); return; }
    if (!ring) c.append((ring = el('<span class="donut" role="progressbar"></span>')));
    ring.style.setProperty("--p", Math.round(pct));
    ring.title = `${j ? t(j.kind) : t("Background")} ${Math.round(pct)} %`;
    ring.dataset.pct = Math.round(pct) + " %";
  });
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-cancel]"); if (!b) return;
  b.disabled = true;
  await api(`jobs/${b.dataset.cancel}/cancel`, "POST", {}).catch(() => {});
  toast(t("Stopping - what is finished is kept for the next start"));
});
/** The chip in the header: what jbs is doing at this moment, in a picture and two words. */
function paintActivity() {
  const c = $("#act"); if (!c) return;
  const s = S.scan, bg = S.bg || {}, job = liveJobs()[0];
  let mode = "", text = t("Ready");
  if (s.running && s.paused) [mode, text] = ["wait", t("Paused")];
  else if (s.running && s.shift_pending) [mode, text] = ["wait", t("Needs you")];
  else if (s.running) [mode, text] = ({ moving: ["turn", t("Page turning")], settling: ["hold", t("Hold still")], burst: ["shot", t("Capturing")] })[s.state] || ["watch", t("Watching")];
  else if (job) [mode, text] = ["think", t(job.kind)];
  else if ((bg.active || []).length || bg.stage === "render") [mode, text] = ["think", STAGE()[bg.stage] || t("Working")];
  c.className = "chip act " + mode;
  c.lastElementChild.textContent = text; c.title = text;
}
document.addEventListener("load", (e) => { if (e.target.tagName === "IMG") e.target.classList.add("loaded"); }, true);
setInterval(() => { paintWork(); paintActivity(); }, 500);

// ---------------------------------------------------------------- the camera rests
const restMs = () => { const m = ((S.info || {}).settings || {}).preview_rest_min; return (m === undefined ? 5 : m) * 60000; };
let lastTouch = Date.now();
["pointerdown", "keydown"].forEach((k) => document.addEventListener(k, () => (lastTouch = Date.now()), true));
document.addEventListener("visibilitychange", () => {
  if (document.hidden) stopPreview();
  else if (S.view === "scan") { lastTouch = Date.now(); startPreview(); }
});
setInterval(() => {                                   // nobody scans and nobody touched the page for a while: let the camera go
  if (S.view !== "scan" || S.scan.running || !restMs() || Date.now() - lastTouch < restMs() || !$("#pv") || !$("#pv").dataset.on) return;
  stopPreview(); $("#pvph").textContent = t("Preview paused to rest the camera - \"Preview on/off\" brings it back");
}, 10000);
