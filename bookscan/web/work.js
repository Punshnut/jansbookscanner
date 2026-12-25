"use strict";
// What is being worked on, visible everywhere: the bar under the header and a turning ring on the cards concerned.
// Also: the camera preview rests when nobody needs it.

const liveJobs = () => (S.jobs || []).filter((j) => j.state === "running" || j.state === "queued");
const STAGE = () => ({ geo: t("straightening"), ocr: t("reading text"), render: t("rendering") });

/** The progress of a job in percent, also between two reports of a slow stage: the bar creeps on by the share of a unit that the measured pace says has passed (never
 * to the next unit before it is reported), so that it does not stand still while one page takes a minute. */
function jobOverall(j) {
  const base = j.overall || 0;
  if (j.state !== "running" || j.paused || !j.step || !j.unit_s || !j.at) return base;
  return Math.min(100, base + j.step * Math.min(0.9, Math.max(0, Date.now() / 1000 - j.at) / j.unit_s));
}
/** Time left for the whole export, as the server works it out from what each stage took here before and takes now. */
function overallLeft(j) {
  if (j.state !== "running" || !j.phase || j.paused || !j.left_s) return "";
  return j.left_s < 90 ? t("less than a minute left") : t("about {m} min left", { m: Math.round(j.left_s / 60) });
}

/** The kind of work of each stage of an export, in the order of the server (PHASES in core/progress.py): the colour of its part of the bars. */
const PHASE_TONE = ["geo", "geo", "render", "ocr", "text", "text", "pdf", "pdf", "pdf", "text"];
/** What is being done now, as the colour token of the palette (the --p-* colours in style.css). */
function stageTone(j) {
  if (j && j.phase >= 1 && PHASE_TONE[j.phase - 1]) return PHASE_TONE[j.phase - 1];
  const st = String(j && j.stage || "").toLowerCase();
  return /ocr|text recognition|reading/.test(st) ? "ocr" : /render/.test(st) ? "render" : /pdf/.test(st) ? "pdf" : /table|formula|full text|page numbers|extras/.test(st) ? "text" : "geo";
}
/** The colours of a bar are one picture laid over the whole track (stops in shares of the track, so they stay where they are while the bar grows);
 * the fill shows its left part. Blended in OKLab: the colours melt into each other without grey in between. */
const waves = (stops) => `--waves:linear-gradient(in oklab 90deg,${stops.map(([p, c]) => `${c} ${Math.max(0, Math.min(100, p)).toFixed(1)}%`).join(",")})`;
const tone = (tn) => `var(--p-${tn})`;
/** The whole bar is drawn on purpose with a changed scale: the first half is shorter, the middle a little shorter, the last steps are drawn out. It looks better
 * (the beautiful end gets room) and it is nearer to the time, since the steps near the end often hang a little. Pieces of straight lines through these points. */
const SHOWN = [[0, 0], [50, 28], [75, 48], [100, 100]];
function barScale(p) {
  p = Math.max(0, Math.min(100, p));
  for (let i = 1; i < SHOWN.length; i++) if (p <= SHOWN[i][0]) { const [a, b] = SHOWN[i - 1], [c, d] = SHOWN[i]; return b + (d - b) * (p - a) / (c - a); }
  return 100;
}
/** Each stage runs through a few colours, so that the first half is as lively as the end: blue, sky, mint and green early, then cyan, violet, rose and amber. */
const PHASE_SEQ = [["geo", "sky", "mint"], ["mint", "green"], ["green", "mint", "render"], ["render", "geo", "ocr"], ["ocr", "text"], ["text"], ["text", "pdf"], ["pdf"], ["pdf"], ["text"]];
const seqOf = (k, fallback) => PHASE_SEQ[k] || [fallback];
/** The whole export: the colours of each stage at even places inside its share of the track (the shares are the weights the server works out). A stage that
 * is done keeps its colours; the bar needs no memory, so it looks the same after a reload. */
function overallWaves(j) {
  const w = (j.weights || []).map(Number), sum = w.reduce((a, b) => a + b, 0);
  if (!sum) return waves([[0, tone(stageTone(j))], [100, tone(stageTone(j))]]);
  const stops = []; let c = 0;
  w.forEach((x, k) => { if (x > 0) { const seq = seqOf(k, PHASE_TONE[k] || "geo"); seq.forEach((tn, i) => stops.push([barScale(100 * (c + x * (i + 0.5) / seq.length) / sum), tone(tn)])); } c += x; });
  return waves(stops.length > 1 ? stops : [[0, stops[0][1]], [100, stops[0][1]]]);
}
/** The step that is running: the last colour of the stage before at the start, then the colours of this stage one after the other over the whole bar. */
function stepWaves(j, pct) {
  const w = (j.weights || []).map(Number), k = (j.phase || 1) - 1, seq = seqOf(k, stageTone(j));
  let prev = null;
  for (let i = k - 1; i >= 0; i--) if (w[i] > 0 || !w.length) { const s = seqOf(i, PHASE_TONE[i]); prev = s[s.length - 1]; break; }
  const stops = seq.map((tn, i) => [Math.max(14, 100 * (i + 1) / seq.length * 0.9), tone(tn)]);
  if (prev && prev !== seq[0]) stops.unshift([0, tone(prev)]);
  return waves(stops.length > 1 ? stops : [[0, stops[0][1]], [100, stops[0][1]]]);
}
/** A bar that knows no stages (the background, the folded bar): it remembers how far it was and what it did, and shows the colours of the kinds of
 * work in the parts where they happened. */
const WAVES = new Map();
function historyWaves(key, pct, tn) {
  const h = WAVES.get(key) || [], last = h[h.length - 1];
  if (last && pct < last.p - 1) h.length = 0;                      // it started again
  if (!h.length || Math.abs(pct - h[h.length - 1].p) >= 0.8 || h[h.length - 1].tone !== tn) h.push({ p: pct, tone: tn });
  if (h.length > 300) h.splice(1, 1);
  WAVES.set(key, h); if (WAVES.size > 80) WAVES.delete(WAVES.keys().next().value);
  const runs = [];
  h.forEach((e, i) => { const prev = runs[runs.length - 1]; if (prev && prev.tone === e.tone) prev.p1 = e.p; else runs.push({ tone: e.tone, p0: i ? h[i - 1].p : 0, p1: e.p }); });
  const stops = runs.map((r) => [(r.p0 + r.p1) / 2, tone(r.tone)]);
  let at = -1; stops.forEach((s) => { s[0] = Math.max(s[0], at); at = s[0]; });
  return waves(stops.length > 1 ? stops : [[0, tone(tn)], [100, tone(tn)]]);
}
/** The bar of the work in the background: thick, segments by what it did (straightening, reading, rendering), the same colours and light as the others. */
function bgBar(bg) {
  const pct = Math.round((1000 * bg.done) / Math.max(1, bg.total)) / 10, tn = { geo: "geo", ocr: "ocr", render: "render" }[bg.stage] || "geo";
  return `<div class="bar all"><i style="width:${pct}%;--w:${Math.max(1, pct)};--busy:${Math.min(2, Math.max(1, ((bg.active || []).length + 1) / 2))};${historyWaves("bg:" + bg.project, pct, tn)}"></i></div>`;
}
/** The stages of an export as parts of the track: [start, end] in percent for the stage that runs and the borders between all stages that are part of it. */
function stageSpans(j) {
  const w = (j.weights || []).map(Number), sum = w.reduce((a, b) => a + b, 0);
  if (!sum) return { here: null, borders: [] };
  let c = 0, here = null; const borders = [];
  w.forEach((x, k) => { if (x > 0) { if (k + 1 === j.phase) here = [barScale(100 * c / sum), barScale(100 * (c + x) / sum)]; c += x; if (c < sum - 0.01) borders.push(barScale(100 * c / sum)); } });
  return { here, borders };
}
const hairs = (ps, c) => `linear-gradient(90deg,${ps.map((p) => `transparent calc(${p.toFixed(2)}% - .07%),${c} calc(${p.toFixed(2)}% - .07%),${c} calc(${p.toFixed(2)}% + .07%),transparent calc(${p.toFixed(2)}% + .07%)`).join(",")})`;      // ONE picture (shares of the track, as fine on the fill as beside it)
/** The thin bar of the step that is running. At the very start it breathes (a light runs over the empty track), so it is never a dead line. */
function stepBar(j, pct) {
  return `<div class="bar ${j.paused ? "paused" : ""} ${pct < 1.5 && !j.paused ? "starting" : ""} ${pct >= 100 ? "full" : ""}"><i style="width:${pct}%;--w:${Math.max(1, pct)};${stepWaves(j, pct)}"></i></div>`;
}
/** Second bar under the one of the current step: how far the whole export is. The borders between its stages are drawn as fine lines, the stage that runs
 * has a light field on the track (you see how much of it is still to come),  */
function overallBar(j) {
  if (!j.phase || j.state !== "running") return "";
  const real = Math.min(100, Math.round(jobOverall(j) * 10) / 10), pct = Math.round(barScale(real) * 10) / 10, sp = stageSpans(j);
  const here = sp.here ? `--here:linear-gradient(90deg,transparent ${sp.here[0].toFixed(2)}%,var(--p-field) ${sp.here[0].toFixed(2)}% ${sp.here[1].toFixed(2)}%,transparent ${sp.here[1].toFixed(2)}%);` : "";
  const ticks = sp.borders.length ? `--ticks:${hairs(sp.borders, "var(--p-tick)")};` : "";
  return `<div class="bar all ${j.paused ? "paused" : ""} ${real < 1.5 && !j.paused ? "starting" : ""} ${real >= 100 ? "full" : ""}" style="${here}${ticks}" title="${esc(t("Whole export: step {d} of {n}", { d: j.phase, n: j.phases }))} · ${real} %"><i style="width:${pct}%;--w:${Math.max(1, pct)};${overallWaves(j)}"></i></div>`;
}

/** One sentence for every place that shows a job: "step 2 of 5 · PDF color · 12/252 · about 4 min left". */
function jobSay(j, withTime = true) {
  if (j.state === "queued") return t("waiting");
  if (j.cancel) return t("stopping …");
  if (j.paused) return t("Paused");
  const parts = [];
  if (j.phase && j.phases > 1) parts.push(t("step {d} of {n}", { d: j.phase, n: j.phases }));
  parts.push(tsrv(j.stage));
  if (j.total) parts.push(`${j.done}/${j.total}`);
  const left = overallLeft(j) || (typeof timeLeft === "function" ? timeLeft(j).replace(/^ - /, "") : "");
  if (left && withTime) parts.push(left);
  return parts.join(" · ");
}
/** The time part of a job on its own: "about 2 min left · done around 17:24" (the floating bar sets it right-aligned above the bars). */
function jobWhen(j) {
  if (j.state !== "running" || j.paused || j.cancel) return "";
  const left = overallLeft(j) || (typeof timeLeft === "function" ? timeLeft(j).replace(/^ - /, "") : "");
  return [left, j.left_s ? t("done around {c}", { c: endAt(j.left_s) }) : ""].filter(Boolean).join(" · ");
}

/** One row of the floating bar, always the same grid: icon | title ........ buttons / hint / bars. */
function workRow({ cls = "", spin = false, title, hint = "", when = "", bars = "", actions = "", tip = "" }) {
  return `<div class="wrow ${cls}"><span class="wi">${spin ? '<span class="spin"></span>' : ""}</span><span class="wt">${title}</span><span class="wa">${actions}</span>${hint ? `<span class="wh" ${tip ? `title="${esc(tip)}"` : ""}>${hint}</span>` : ""}${when ? `<span class="ww">${when}</span>` : ""}${bars ? `<span class="wb">${bars}</span>` : ""}</div>`;
}

// ---------------------------------------------------------------- the floating bar can be moved (desktop) and folded to a slim strip at the bottom edge
const WP = (() => { try { return JSON.parse(localStorage.getItem("workPos")) || {}; } catch { return {}; } })();
const saveWP = () => { try { localStorage.setItem("workPos", JSON.stringify(WP)); } catch { /* not kept: it only moves back */ } };
const deskBar = () => matchMedia("(min-width: 900px) and (hover: hover) and (pointer: fine)").matches;
const clampN = (n, lo, hi) => Math.min(Math.max(n, lo), Math.max(lo, hi));

/** The clock time that is `seconds` from now. */
const endAt = (seconds) => new Date(Date.now() + seconds * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

/** What the slim strip says: the running task, how far it is, how long the whole line still takes. */
function miniSay() {
  const jobs = liveJobs(), lead = jobs.find((j) => j.state === "running") || jobs[0], bg = S.bg || {};
  if (!lead) return bg.total ? `<span class="spin"></span><b>${esc(t("Background"))}</b> ${Math.round((100 * bg.done) / bg.total)} %` : "";
  const pct = Math.round(jobOverall(lead) || (lead.total ? (100 * lead.done) / lead.total : 0)), q = typeof queueLeft === "function" ? queueLeft() : { seconds: 0, count: jobs.length };
  return `<span class="spin"></span><b>${esc(t(lead.kind))}</b> ${esc(bookTitle(lead.project))} <span class="wp">${pct} %</span>${q.seconds ? ` · ${esc(t("{m} left", { m: mins(q.seconds) }))} · ${esc(t("done around {c}", { c: endAt(q.seconds) }))}` : ""}${q.count > 1 ? ` · +${q.count - 1}` : ""}`;
}
function workHead() {
  const open = !WP.collapsed;
  return `<div class="whead"><span class="wgrip" aria-hidden="true">⋮⋮</span><span class="wsum">${open ? esc(t("In progress")) : miniSay()}</span>
    <button type="button" class="wcol" aria-expanded="${open}" title="${esc(open ? t("Fold up") : t("Unfold"))}" aria-label="${esc(open ? t("Fold up") : t("Unfold"))}">${open ? "▾" : "▴"}</button></div>`;
}
function workMini() {
  const lead = liveJobs().find((j) => j.state === "running") || liveJobs()[0], bg = S.bg || {};
  const pct = lead ? Math.round(10 * (jobOverall(lead) || (lead.total ? (100 * lead.done) / lead.total : 0))) / 10 : bg.total ? Math.round((1000 * bg.done) / bg.total) / 10 : 0;
  const w = lead && lead.weights ? Math.round(barScale(pct) * 10) / 10 : pct;               // (as in the whole bar: the same drawn scale)
  return `<div class="wmini"><i style="width:${w}%;--w:${Math.max(1, w)};${lead && lead.weights ? overallWaves(lead) : historyWaves("mini", pct, lead ? stageTone(lead) : "geo")}"></i></div>`;
}
/** Puts the bar where it belongs: unfolded wherever it was dragged, folded at the bottom edge (only along it). */
function placeWork() {
  const bar = $("#work"); if (!bar || bar.classList.contains("hidden")) return;
  bar.classList.toggle("col", !!WP.collapsed); bar.classList.toggle("movable", deskBar());
  if (!deskBar()) { bar.style.left = bar.style.top = bar.style.bottom = ""; return; }
  const w = bar.offsetWidth, h = bar.offsetHeight;
  if (WP.collapsed) { bar.style.left = clampN(WP.cx ?? 18, 0, innerWidth - w) + "px"; bar.style.top = "auto"; bar.style.bottom = "0"; }
  else if (WP.x != null) { bar.style.left = clampN(WP.x, 0, innerWidth - w) + "px"; bar.style.top = clampN(WP.y, 0, innerHeight - h) + "px"; bar.style.bottom = "auto"; }
  else { bar.style.left = bar.style.top = bar.style.bottom = ""; }
}
addEventListener("resize", () => placeWork());
document.addEventListener("pointerdown", (e) => {
  const bar = $("#work"), head = e.target.closest("#work .whead"); if (!bar || !head || e.target.closest(".wcol") || !deskBar() || e.button) return;
  const r = bar.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top;
  bar.setPointerCapture(e.pointerId); bar.classList.add("drag");
  const move = (ev) => {
    const w = bar.offsetWidth, h = bar.offsetHeight, x = clampN(ev.clientX - dx, 0, innerWidth - w);
    if (WP.collapsed) WP.cx = x; else { WP.x = x; WP.y = clampN(ev.clientY - dy, 0, innerHeight - h); }
    placeWork();
  };
  const up = () => { bar.classList.remove("drag"); bar.removeEventListener("pointermove", move); bar.removeEventListener("pointerup", up); bar.removeEventListener("pointercancel", up); saveWP(); };
  bar.addEventListener("pointermove", move); bar.addEventListener("pointerup", up); bar.addEventListener("pointercancel", up);
});
document.addEventListener("click", (e) => {
  if (!e.target.closest("#work .wcol")) return;
  const bar = $("#work"), r = bar.getBoundingClientRect();
  if (!WP.collapsed) WP.cx = clampN(r.left, 0, innerWidth - 200);          // folded: it stays where it is along the bottom edge
  WP.collapsed = !WP.collapsed; saveWP(); paintWork();
});

/** The reading and rendering in the background, when it is at work (shown in the bar and in the queue tab). */
function bgActive() {
  const bg = S.bg;
  return bg && !bg.user_paused && bg.total && ((bg.active || []).length || bg.stage === "render" || bg.waiting) ? bg : null;
}
function bgSay(bg) { return `${esc(STAGE()[bg.stage] || t("waiting"))} · ${esc(t("step {d} of {n}", { d: bg.done, n: bg.total }))}${bg.battery ? " · " + esc(t("on battery, slower")) : ""}`; }

function paintWork() {
  const bar = $("#work"); if (!bar) return;
  const rows = liveJobs().map((j) => {
    const pct = j.total ? Math.round((1000 * j.done) / j.total) / 10 : 0, eta = j.state === "queued" && j.est_s != null ? ` · ≈ ${mins(j.est_s)}` : "";
    return workRow({ spin: true, title: `<b>${esc(t(j.kind))}</b> ${esc(bookTitle(j.project))}`, hint: esc(jobSay(j, false) + eta), when: esc(jobWhen(j)),
      bars: `${stepBar(j, pct)}${overallBar(j)}`,
      actions: `<button class="b" data-pause="${j.id}" data-to="${j.paused ? "resume" : "pause"}">${esc(j.paused ? t("Continue") : t("Pause"))}</button><button class="b" data-cancel="${j.id}" ${j.cancel ? "disabled" : ""}>${esc(t("Cancel"))}</button>` });
  });
  if (typeof queueLeft === "function" && queueLeft().count > 1) rows.push(workRow({ cls: "qsum", title: `<b>${esc(t("Queue"))}</b>`, hint: esc(queueSummary()) }));      // the times of all of them added up
  const left = (S.jobs || []).filter((j) => j.state === "interrupted");
  if (left.length) {                                  // what was not finished when jbs ended: nothing runs until the user says so
    rows.unshift(workRow({ cls: "left", title: `<b>${esc(t("Unfinished from last time"))}</b>`, hint: esc(left.map((j) => `${t(j.kind)} ${bookTitle(j.project)}`).join(" · ")),
      actions: `<button class="b pri" data-resume="1">${esc(t("Continue"))}</button><button class="b" data-dismiss="1">${esc(t("Forget"))}</button>` }));
  }
  const bgr = bgActive();
  if (bgr) rows.push(workRow({ spin: true, title: `<b>${esc(t("Background"))}</b> ${esc(bookTitle(bgr.project))}`, hint: bgSay(bgr),
    tip: t("Straightening and reading count as one step each per capture. Only what is new or was changed is computed."), bars: bgBar(bgr) }));
  const here = S.view === "queue";                           // the queue tab shows all of this itself: the bar would only cover it
  setHtml(bar, here || !rows.length ? "" : workHead() + `<div class="wrows">${rows.join("")}</div>` + workMini());
  placeWork();
  bar.classList.toggle("hidden", here || !rows.length);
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
  const rs = e.target.closest("[data-resume],[data-dismiss]");
  if (rs) {
    rs.disabled = true;
    try { await api(rs.dataset.resume ? "jobs/resume" : "jobs/dismiss", "POST", {}); } catch (err) { toast(tsrv(err.message), "bad"); }
    S.jobs = (S.jobs || []).filter((j) => j.state !== "interrupted"); paintWork(); return;
  }
  const p = e.target.closest("[data-pause]");
  if (p) { await api(`jobs/${p.dataset.pause}/${p.dataset.to}`, "POST", {}).catch(() => {}); return; }
  const b = e.target.closest("[data-cancel]"); if (!b) return;
  b.disabled = true;
  const job = await api(`jobs/${b.dataset.cancel}/cancel`, "POST", {}).catch(() => null);
  if (job && job.id && job.state !== "running" && job.state !== "queued") { S.jobs = (S.jobs || []).map((j) => (j.id === job.id ? job : j)); paintWork(); if (typeof paintJobs === "function") paintJobs(); }     // it had ended already: show that at once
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
