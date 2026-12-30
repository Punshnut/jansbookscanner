"use strict";
// What is being worked on, visible everywhere: the bar under the header and a turning ring on the cards concerned.
// Also: the camera preview rests when nobody needs it.

/** What a task is called on the screen: always a proper name with a capital ("Export", "Check"), never the bare word of the program ("export"). */
const cap = (x) => (x ? x[0].toLocaleUpperCase() + x.slice(1) : x);
const jobKind = (k) => ({ export: t("Export"), process: t("Process pages"), check: t("Check"), repair: t("Repair"), import: t("Import"), move: t("Move"), backup: t("Backup"), restore: t("Bring back"), verify: t("Check the backup"), copy: t("Copy files") }[k] || cap(t(k)));
/** One task as a short phrase that says what it does and where it stands: "Export running", "Export next in the queue", "Check in the queue (no. 3)". */
function jobPhrase(j, place) {
  if (j.state === "running" || j.state === "paused" || j.paused) return j.paused ? `${jobKind(j.kind)} · ${t("Paused")}` : t("{k} running", { k: jobKind(j.kind) });
  if (place === 1) return t("{k} next in the queue", { k: jobKind(j.kind) });
  return place ? t("{k} in the queue (no. {n})", { k: jobKind(j.kind), n: place }) : t("{k} in the queue", { k: jobKind(j.kind) });
}
/** The place of a waiting task in the line (1 = next). */
const queuePlace = (j, jobs = S.jobs || []) => jobs.filter((x) => x.state === "queued").sort((a, b) => (a.order ?? 0) - (b.order ?? 0) || a.started - b.started).findIndex((x) => x.id === j.id) + 1;
const liveJobs = () => (S.jobs || []).filter((j) => j.state === "running" || (j.state === "queued" && !(S.view === "scan" && (j.params || {}).auto)));      // (a check that waits for the end of the scan is no news while scanning)
/** A finished export stays where it was for a few seconds with full bars (the queue takes a breath as long, see REST_S in app/server.py), then it goes. */
const REST_S = () => (SKIN.choice === "clean" ? 5 : 10);
const justDone = (j) => j.state === "done" && j.phases > 1 && j.ended && Date.now() / 1000 - j.ended < REST_S();
const asFull = (j) => ({ ...j, state: "running", finished: true, paused: false, cancel: false, done: j.total || 1, total: j.total || 1, phase: (j.stages || [])[j.phases - 1] || j.phase, nth: j.phases, overall: 100, step: 0, left_s: 0, ready: 0 });
/** What the work bar shows: the finished one that still stands there, then what runs and waits. */
const shownJobs = () => [...(S.jobs || []).filter(justDone).map(asFull), ...liveJobs()];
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
  if (j.state !== "running" || j.paused || !j.left_s) return "";
  return j.left_s < 90 ? t("less than a minute left") : t("about {m} left", { m: mins(j.left_s) });
}

/** The kind of work of each stage of an export, in the order of the server (PHASES in core/progress.py): the colour of its part of the bars. */
const PHASE_TONE = ["geo", "geo", "render", "ocr", "text", "text", "pdf", "pdf", "pdf", "text"];
/** The how-manieth step a job is at, in its own order (an export that checks the book first reads before it draws the pages). */
const stepNo = (j) => j.nth || j.phase;
/** What is being done now, as the colour token of the palette (the --p-* colours in style.css). */
function stageTone(j) {
  if (j && j.phase >= 1 && PHASE_TONE[j.phase - 1]) return PHASE_TONE[j.phase - 1];
  const st = String(j && j.stage || "").toLowerCase();
  return /ocr|text recognition|reading/.test(st) ? "ocr" : /render/.test(st) ? "render" : /pdf/.test(st) ? "pdf" : /table|formula|full text|page numbers|extras/.test(st) ? "text" : "geo";
}
/** The colours of a bar are one picture laid over the whole track (stops in shares of the track, so they stay where they are while the bar grows);
 * the fill shows its left part. Blended in OKLab: the colours melt into each other without grey in between. */
const waves = (stops) => `--waves:linear-gradient(in oklab 90deg,${stops.map(([p, c]) => `${c} ${Math.max(0, Math.min(100, p)).toFixed(1)}%`).join(",")});--c0:${stops[0][1]}`;
const tone = (tn) => `var(--p-${tn})`;
/** The stages of a job in the order it goes through them, each with its place on the whole bar: [{k: number from 0, from, to, tone}], in percent. The server deals out the
 * places (shares in core/progress.py): half by time, half evenly to the kinds of work, so that no border crowds at the end. Stages without work have none. */
function stageParts(j) {
  const w = (j.weights || []).map(Number), sum = w.reduce((a, b) => a + b, 0), order = (j.stages && j.stages.length ? j.stages : w.map((_, i) => i + 1)).map((n) => n - 1);
  let c = 0;
  return sum ? order.filter((k) => w[k] > 0).map((k) => { const from = c; c += 100 * w[k] / sum; return { k, from, to: c, tone: PHASE_TONE[k] || "geo" }; }) : [];
}
/** Each stage runs through a few colours, so that the first half is as lively as the end: blue, sky, mint and green early, then cyan, violet, rose and amber. */
const PHASE_SEQ = [["geo", "sky", "mint"], ["mint", "green"], ["green", "mint", "render"], ["render", "geo", "ocr"], ["ocr", "text"], ["text"], ["text", "pdf"], ["pdf"], ["pdf"], ["text"]];
const seqOf = (k, fallback) => PHASE_SEQ[k] || [fallback];
/** The stops of the whole bar of an export as [place on the track, colour name]: the same colours the bar is drawn with (see overallWaves). */
function overallStops(j) {
  const stops = stageParts(j).flatMap((p) => { const seq = seqOf(p.k, p.tone); return seq.map((tn, i) => [p.from + (p.to - p.from) * (i + 0.5) / seq.length, tn]); });
  return stops.length ? stops : [[0, stageTone(j)]];
}
/** The whole export: the colours of each stage at even places inside its share of the track (the shares are the weights the server works out). A stage that
 * is done keeps its colours; the bar needs no memory, so it looks the same after a reload. */
function overallWaves(j) {
  const stops = overallStops(j).map(([p, tn]) => [p, tone(tn)]);
  return waves(stops.length > 1 ? stops : [[0, stops[0][1]], [100, stops[0][1]]]);
}
/** The step that is running: the last colour of the stage before at the start, then the colours of this stage one after the other over the whole bar. */
function stepWaves(j, pct) {
  const k = (j.phase || 1) - 1, seq = seqOf(k, stageTone(j));
  const parts = stageParts(j), at = parts.findIndex((p) => p.k === k), before = at > 0 ? seqOf(parts[at - 1].k, parts[at - 1].tone) : null, prev = before && before[before.length - 1];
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
  const pct = Math.round(10 * bgPct(bg)) / 10, tn = { geo: "geo", ocr: "ocr", render: "render" }[bg.stage] || "geo";
  return `<div class="bar all"><i style="width:${pct}%;--w:${Math.max(1, pct)};--busy:${Math.min(2, Math.max(1, ((bg.active || []).length + 1) / 2))};${historyWaves("bg:" + bg.project + (bg.pages ? ":pages" : ""), pct, tn)}"></i></div>`;
}
/** What is drawn of them: [start, end] in percent of the kind of work that runs, and the borders between the kinds of work (the three PDFs are one part). */
function stageSpans(j) {
  const kinds = [];
  for (const p of stageParts(j)) { const last = kinds[kinds.length - 1]; if (last && last.tone === p.tone && !(p.k === 9 || last.ks.includes(9))) { last.to = p.to; last.ks.push(p.k); } else kinds.push({ from: p.from, to: p.to, tone: p.tone, ks: [p.k] }); }
  const now = kinds.find((x) => x.ks.includes(j.phase - 1));
  return { here: now ? [now.from, now.to] : null, borders: kinds.slice(1).map((x) => x.from) };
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
  const pct = Math.min(100, Math.round(jobOverall(j) * 10) / 10), sp = stageSpans(j);
  const here = sp.here ? `--here:linear-gradient(90deg,transparent ${sp.here[0].toFixed(2)}%,var(--p-field) ${sp.here[0].toFixed(2)}% ${sp.here[1].toFixed(2)}%,transparent ${sp.here[1].toFixed(2)}%);` : "";
  const ticks = sp.borders.length ? `--ticks:${hairs(sp.borders, "var(--p-tick)")};` : "";
  return `<div class="bar all ${j.paused ? "paused" : ""} ${pct < 1.5 && !j.paused ? "starting" : ""} ${pct >= 100 ? "full" : ""} ${j.finished ? "finished" : ""}" style="${here}${ticks}" title="${esc(t("Whole export: step {d} of {n}", { d: stepNo(j), n: j.phases }))} · ${pct} %"><i style="width:${pct}%;--w:${Math.max(1, pct)};${overallWaves(j)}"></i></div>`;
}

/** What work that starts by itself is waiting for. */
function autoSay(j) {
  if (j.waits_for === "scan") return t("waits until the scan has ended");
  if (j.waits_for === "switch") return t("waits: computing in the background is switched off");
  return j.starts_at ? t("starts by itself at {c} if nothing is scanned until then", { c: clockAt(j.starts_at * 1000) }) : t("starts by itself some minutes after the scan");
}
/** One sentence for every place that shows a job: "step 2 of 5 · PDF color · 12/252 · about 4 min left". */
function jobSay(j, withTime = true) {
  if (j.state === "queued" && j.waits_for === "drive" && !j.cancel) return t("waits for the drive {d}, then goes on by itself", { d: j.drive });
  if (j.state === "queued") return (j.params || {}).auto ? autoSay(j) : cap(t("waiting in the queue"));
  if (j.finished) return cap(t("done"));
  if (j.cancel) return t("stopping …");
  if (j.paused) return t("Paused");
  const parts = [];
  if (j.phase && j.phases > 1) parts.push(t("step {d} of {n}", { d: stepNo(j), n: j.phases }));
  parts.push(tsrv(j.stage));
  if (j.total) parts.push(`${j.done}/${j.total}` + (j.ready ? ` (${t("{n} already done", { n: j.ready })})` : ""));      // the count is what is left to do: without this it looks as if pages were missing
  const left = overallLeft(j) || (typeof timeLeft === "function" ? timeLeft(j).replace(/^ - /, "") : "");
  if (left && withTime) parts.push(left);
  return parts.join(" · ");
}
/** The time part of a job on its own: "about 2 min left · done around 17:24" (the floating bar sets it right-aligned above the bars). */
function jobWhen(j) {
  if (j.state !== "running" || j.paused || j.cancel || j.finished) return "";
  const left = overallLeft(j) || (typeof timeLeft === "function" ? timeLeft(j).replace(/^ - /, "") : "");
  return [left, j.left_s ? t("done around {c}", { c: endAt(j.left_s) }) : ""].filter(Boolean).join(" · ");
}

/** One row of the floating bar, always the same grid: icon | title ........ buttons / hint / bars. */
function workRow({ cls = "", spin = false, title, hint = "", when = "", bars = "", actions = "", tip = "" }) {
  return `<div class="wrow ${cls}"><span class="wi">${spin ? '<span class="spin"></span>' : ""}</span><span class="wt">${title}</span><span class="wa">${actions}</span>${hint ? `<span class="wh" ${tip ? `title="${esc(tip)}"` : ""}>${hint}</span>` : ""}${when ? `<span class="ww">${when}</span>` : ""}${bars ? `<span class="wb">${bars}</span>` : ""}</div>`;
}

// ---------------------------------------------------------------- the floating bar: moved, resized on every edge and corner (desktop), folded to a pill that docks on any edge
// size and place are kept; the content follows the width of the bar (container queries in style.css): full rows, rows without the details, and in the
// narrowest form one ring per task with a short name. Folded, only the newest task shows as a ring.
const WP = (() => { try { return JSON.parse(localStorage.getItem("workPos")) || {}; } catch { return {}; } })();
const saveWP = () => { try { localStorage.setItem("workPos", JSON.stringify(WP)); } catch { /* not kept: it only moves back */ } };
const deskBar = () => matchMedia("(min-width: 900px) and (hover: hover) and (pointer: fine)").matches;
const clampN = (n, lo, hi) => Math.min(Math.max(n, lo), Math.max(lo, hi));
const WORK_MIN_W = 120, WORK_MIN_H = 64;
const viewBox = (() => { let p = null; return () => { if (!p || !p.isConnected) { p = document.createElement("i"); p.setAttribute("aria-hidden", "true"); p.style.cssText = "position:fixed;inset:0;visibility:hidden;pointer-events:none"; document.body.append(p); } return p.getBoundingClientRect(); }; })();
const VW = () => viewBox().width, VH = () => viewBox().height;       // the area a fixed element can use: the window without its scrollbars (measured by a fixed probe)

/** The clock time that is `seconds` from now. */
const endAt = (seconds) => clockAt(Date.now() + seconds * 1000);

/** The colour the bar of this task has just been drawn in at its end: the colour of a ring that shows the same progress. */
function leadTone(j) {
  const at = Math.min(100, jobOverall(j) || (j.total ? (100 * j.done) / j.total : 0)), stops = overallStops(j);
  let tn = stops[0][1];
  for (const [p, c] of stops) if (p <= at + 0.01) tn = c;
  return tn;
}
/** The colour the thin bar of the running step is drawn in at its end (the colours of the step one after the other over its length). */
function stepTone(j) {
  const f = j.total ? Math.min(1, Math.max(0, j.done / j.total)) : 0, seq = seqOf((j.phase || 1) - 1, stageTone(j));
  return seq[Math.min(seq.length - 1, Math.floor(f * seq.length))];
}
/** One task for the ring forms. The number in the middle is how far the whole task is (like the lower, thick bar); the arc is how far the step is that runs now
 * (like the upper, thin bar), in the colour that bar has at its end. The same for the running ones, the waiting ones and the work in the background. */
function workItems() {
  const items = shownJobs().map((j) => {
    const all = Math.round(j.state === "queued" ? 0 : jobOverall(j) || (j.total ? (100 * j.done) / j.total : 0)), step = j.state === "queued" || !j.total ? 0 : Math.round((100 * j.done) / j.total);
    return { id: j.id, pct: all, step, tone: j.state === "queued" ? "base" : stepTone(j), state: j.paused ? "paused" : j.state, kind: jobKind(j.kind), book: bookTitle(j.project), left: overallLeft(j),
      what: j.phase && j.phases > 1 ? t("step {d} of {n}", { d: stepNo(j), n: j.phases }) + (j.total ? ` · ${j.done}/${j.total}` : "") : "" };
  });
  const bg = bgActive();
  if (bg) { const p = Math.round(bgPct(bg)); items.push({ id: "bg", pct: p, step: p, tone: { geo: "geo", ocr: "ocr", render: "render" }[bg.stage] || "geo", state: "running", kind: t("Background"), book: bookTitle(bg.project), left: "", what: "" }); }
  return items;
}
const short = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
/** A ring: a flat track and a coloured arc from the top, the share in the middle. */
function ringSvg(it, size) {
  const c = `var(--p-${it.tone === "base" ? "base" : it.tone})`;
  return `<svg class="wring-svg" viewBox="0 0 36 36" width="${size}" height="${size}" style="--c:${c}" aria-hidden="true"><circle class="rt" cx="18" cy="18" r="15.5" pathLength="100"/><circle class="rf" cx="18" cy="18" r="15.5" pathLength="100" stroke-dasharray="${Math.max(it.state === "queued" ? 0 : 1.5, it.step)} 100"/></svg>`;
}
/** What a ring says, in words: the number is the whole task, the arc the step. */
const ringTip = (it) => `${it.kind} ${it.book}\n${t("Whole task")}: ${it.pct} %${it.what ? `\n${t("Current step")}: ${it.step} % (${it.what})` : ""}${it.left ? "\n" + it.left : ""}`;
/** The narrowest form of the bar: one ring per task, a short name below. */
function workRings(items) {
  return `<div class="wrings">${items.map((it) => `<div class="wring ${it.state}" title="${esc(ringTip(it))}">${ringSvg(it, 40)}<b>${it.state === "queued" ? "…" : it.pct}</b><span class="rl">${esc(short(it.kind, 8))}</span><span class="rb">${esc(short(it.book, 12))}</span></div>`).join("")}</div>`;
}
/** The folded form: the newest task as a ring with its name, and how many more wait. */
function workPill(items) {
  const lead = items.find((i) => i.state === "running" || i.state === "paused") || items[0]; if (!lead) return "";
  return `<div class="wpill" role="button" tabindex="0" aria-label="${esc(t("Unfold"))}" title="${esc(ringTip(lead))}"><span class="wgrip" aria-hidden="true">⋮⋮</span><span class="wpr ${lead.state}">${ringSvg(lead, 30)}<b>${lead.pct}</b></span><span class="wpl"><b>${esc(lead.kind)}</b> ${esc(short(lead.book, 22))}</span>${items.length > 1 ? `<span class="wpn">+${items.length - 1}</span>` : ""}</div>`;
}
const WZ = ["n", "e", "s", "w", "ne", "se", "sw", "nw"];
function workHead() {
  return `<div class="whead"><span class="wgrip" aria-hidden="true">⋮⋮</span><span class="wsum">${esc(t("In progress"))}</span>
    <button type="button" class="wcol" aria-expanded="true" title="${esc(t("Fold up"))}" aria-label="${esc(t("Fold up"))}">▾</button></div>`;
}
/** Puts the bar where it belongs: unfolded wherever it was dragged and as large as it was made; folded docked at an edge, free along it. */
function placeWork() {
  const bar = $("#work"); if (!bar || bar.classList.contains("hidden")) return;
  const ask = leftOver().length > 0, col = folded();
  bar.classList.toggle("col", col); bar.classList.toggle("asks", ask); bar.classList.toggle("movable", deskBar()); bar.classList.toggle("sized", !col && !ask && !!WP.h);
  bar.dataset.edge = col ? WP.edge || "bottom" : "";
  const reset = () => { for (const k of ["left", "top", "right", "bottom", "width", "height"]) bar.style[k] = ""; };
  if (!deskBar()) { reset(); return; }
  const vw = VW(), vh = VH();
  if (col) {
    reset();
    const w = bar.offsetWidth, h = bar.offsetHeight, edge = WP.edge || "bottom", along = WP.along ?? WP.cx ?? 18;
    bar.style.left = bar.style.top = bar.style.right = bar.style.bottom = "auto";             // (the stylesheet has a left and a bottom of its own: every side is said)
    if (edge === "bottom" || edge === "top") { bar.style.left = clampN(along, 0, vw - w) + "px"; bar.style[edge] = "0"; }
    else { bar.style.top = clampN(along, 0, vh - h) + "px"; bar.style[edge] = "0"; }
    return;
  }
  const w = clampN(ask ? Math.max(WP.w ?? 0, 440) : WP.w ?? Math.min(440, vw - 36), WORK_MIN_W, vw - 16);
  bar.style.width = w + "px"; bar.style.height = WP.h && !ask ? clampN(WP.h, WORK_MIN_H, vh - 16) + "px" : "";
  const h = bar.offsetHeight;
  if (WP.from) {                                              // just unfolded from a docked pill: it opens beside it, on the same edge
    const { edge, along } = WP.from; delete WP.from;
    WP.x = edge === "left" ? 8 : edge === "right" ? vw - w - 8 : along; WP.y = edge === "top" ? 8 : edge === "bottom" ? vh - h - 8 : along;
  }
  if (WP.x != null) { bar.style.left = clampN(WP.x, 0, vw - w) + "px"; bar.style.top = clampN(WP.y ?? 0, 0, vh - h) + "px"; bar.style.bottom = bar.style.right = "auto"; }
  else { bar.style.left = bar.style.top = bar.style.bottom = bar.style.right = ""; }
}
addEventListener("resize", () => placeWork());

/** Moving by the head (unfolded) or by the pill (folded; a short touch unfolds it, a long drag lets it dock at the nearest edge). Resizing by the edges and corners. */
document.addEventListener("pointerdown", (e) => {
  const bar = $("#work"); if (!bar || !deskBar() || e.button) return;
  const zone = e.target.closest("#work .wz"), head = e.target.closest("#work .whead"), pill = e.target.closest("#work .wpill");
  if (!zone && !(head && !e.target.closest(".wcol")) && !pill) return;
  e.preventDefault();
  const r = bar.getBoundingClientRect(), sx = e.clientX, sy = e.clientY, dx = sx - r.left, dy = sy - r.top;
  bar.setPointerCapture(e.pointerId); bar.classList.add("drag");
  let moved = false;
  const move = (ev) => {
    if (!moved && Math.hypot(ev.clientX - sx, ev.clientY - sy) < 4) return;
    moved = true;
    const vw = VW(), vh = VH();
    if (zone) {                                               // resize: the edge under the pointer follows it, the opposite one stays
      const d = zone.dataset.z; let x0 = r.left, y0 = r.top, x1 = r.right, y1 = r.bottom;
      if (d.includes("w")) x0 = clampN(ev.clientX, 0, x1 - WORK_MIN_W); if (d.includes("e")) x1 = clampN(ev.clientX, x0 + WORK_MIN_W, vw);
      if (d.includes("n")) y0 = clampN(ev.clientY, 0, y1 - WORK_MIN_H); if (d.includes("s")) y1 = clampN(ev.clientY, y0 + WORK_MIN_H, vh);
      WP.x = x0; WP.y = y0; WP.w = x1 - x0; if (d.includes("n") || d.includes("s")) WP.h = y1 - y0;      // only a pull on the top or bottom fixes the height: a pull on the sides keeps it free, so nothing has to scroll as the content changes
    } else if (folded()) {                                 // free while dragged, docked when let go
      bar.style.left = clampN(ev.clientX - dx, 0, vw - bar.offsetWidth) + "px"; bar.style.top = clampN(ev.clientY - dy, 0, vh - bar.offsetHeight) + "px"; bar.style.bottom = bar.style.right = "auto";
      return;
    } else { WP.x = clampN(ev.clientX - dx, 0, vw - bar.offsetWidth); WP.y = clampN(ev.clientY - dy, 0, vh - bar.offsetHeight); }
    placeWork();
  };
  const up = () => {
    bar.classList.remove("drag"); bar.removeEventListener("pointermove", move); bar.removeEventListener("pointerup", up); bar.removeEventListener("pointercancel", up);
    if (!zone && folded()) {
      if (!moved) { unfoldWork(); return; }
      const b = bar.getBoundingClientRect(), vw = VW(), vh = VH();
      const near = { left: b.left, right: vw - b.right, top: b.top, bottom: vh - b.bottom };
      WP.edge = Object.keys(near).sort((p, q) => near[p] - near[q])[0];
      WP.along = WP.edge === "left" || WP.edge === "right" ? b.top : b.left;
      placeWork();
    }
    saveWP();
  };
  bar.addEventListener("pointermove", move); bar.addEventListener("pointerup", up); bar.addEventListener("pointercancel", up);
});
function unfoldWork() {
  WP.from = { edge: WP.edge || "bottom", along: WP.along ?? 18 }; WP.collapsed = false; saveWP(); paintWork();
}
function foldWork() {
  const r = $("#work").getBoundingClientRect(), vw = VW(), vh = VH(), near = { left: r.left, right: vw - r.right, top: r.top, bottom: vh - r.bottom };
  WP.edge = Object.keys(near).sort((p, q) => near[p] - near[q])[0];
  WP.along = WP.edge === "left" || WP.edge === "right" ? r.top : r.left;
  WP.collapsed = true; saveWP(); paintWork();
}
document.addEventListener("click", (e) => { if (e.target.closest("#work .wcol")) foldWork(); });
document.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.closest && e.target.closest("#work .wpill")) { e.preventDefault(); unfoldWork(); } });

/** The reading and rendering in the background, when it is at work (shown in the bar and in the queue tab). */
function bgActive() {
  const bg = S.bg;
  return bg && !bg.user_paused && bg.total && ((bg.active || []).length || bg.stage === "render" || bg.waiting > (bg.later || 0)) ? bg : null;
}
/** Held by hand while there is something left to do: it keeps its line (with the button that lets it go on), or the switch could only be found on the scan view. */
function bgHeld() { const bg = S.bg; return bg && bg.user_paused && bg.total && (bg.waiting || 0) + (bg.running || 0) > 0 ? bg : null; }
/** The check that starts by itself after the background is through with the same book: one work for whoever looks on, so one line. */
const bgThenCheck = (bg) => (S.jobs || []).find((j) => j.kind === "check" && j.state === "queued" && (j.params || {}).auto && j.project === bg.project);
const bgSwitch = (bg) => { const say = bg.user_paused ? t("Continue") : t("Pause"); return `<button class="b ic sm" data-bgpause="${bg.user_paused ? "" : 1}" title="${esc(say)}" aria-label="${esc(say)}">${ico(bg.user_paused ? "play" : "pause")}</button>`; };
/** Rendering is one task for the whole book: there the pages count, not the tasks (it stood at "94 of 95" for minutes). */
const bgPct = (bg) => (bg.pages ? (100 * bg.pages[0]) / Math.max(1, bg.pages[1]) : (100 * bg.done) / Math.max(1, bg.total));
function bgSay(bg) { return `${esc(bg.user_paused ? t("Paused") : STAGE()[bg.stage] || t("waiting"))} · ${bg.pages ? `${bg.pages[0]}/${bg.pages[1]} ${esc(t("pages"))}` : esc(t("step {d} of {n}", { d: bg.done, n: bg.total }))}${bg.battery ? " · " + esc(t("on battery, slower")) : ""}${bgThenCheck(bg) ? " · " + esc(t("then the check of the book")) : ""}`; }

/** What was not finished when jbs ended is offered in a quiet moment: while other work runs or waits it would only stand in the way, and it comes back when the line is empty. */
const leftOver = () => ((S.jobs || []).some((j) => j.state === "running" || (j.state === "queued" && !(j.params || {}).auto)) ? [] : (S.jobs || []).filter((j) => j.state === "interrupted"));
/** Folded, and nothing asks for an answer: the folded forms know running work only, and which form a browser shows is its own memory - the question what to do with
 * unfinished work was missing in every browser where the bar happened to be folded or very narrow. */
const folded = () => !!WP.collapsed && !leftOver().length;
function paintWork() {
  const bar = $("#work"); if (!bar) return;
  const bgr = bgActive() || bgHeld(), then = bgr && bgThenCheck(bgr);
  const rows = shownJobs().filter((j) => j !== then).map((j) => {
    const pct = j.total ? Math.round((1000 * j.done) / j.total) / 10 : 0, eta = j.state === "queued" && j.est_s != null ? ` · ≈ ${mins(j.est_s)}` : "";
    return workRow({ spin: j.state === "running" && !j.finished && !j.paused, title: `<b>${esc(jobKind(j.kind))}</b> ${esc(bookTitle(j.project))}`, hint: esc(jobSay(j, false) + eta), when: esc(jobWhen(j)),
      bars: j.state === "queued" ? "" : `${stepBar(j, pct)}${overallBar(j)}`,
      actions: j.finished ? "" : `<button class="b ic sm" data-pause="${j.id}" data-to="${j.paused ? "resume" : "pause"}" title="${esc(j.paused ? t("Continue") : t("Pause"))}" aria-label="${esc(j.paused ? t("Continue") : t("Pause"))}">${ico(j.paused ? "play" : "pause")}</button><button class="b ic sm" data-cancel="${j.id}" ${j.cancel ? "disabled" : ""} title="${esc(t("Cancel"))}" aria-label="${esc(t("Cancel"))}">${ico("close")}</button>` });
  });
  if (typeof queueLeft === "function" && queueLeft().count > 1) rows.push(workRow({ cls: "qsum", title: `<b>${esc(t("Queue"))}</b>`, hint: esc(queueSummary()) }));      // the times of all of them added up
  const left = leftOver();
  if (left.length) {                                  // what was not finished when jbs ended: nothing runs until the user says so
    rows.unshift(workRow({ cls: "left", title: `<b>${esc(t("Unfinished from last time"))}</b>`, hint: esc(left.map((j) => `${jobKind(j.kind)} ${bookTitle(j.project)}`).join(" · ")),
      actions: `<button class="b pri" data-resume="1">${esc(t("Continue"))}</button><button class="b" data-dismiss="1">${esc(t("Forget"))}</button>` }));
  }
  if (bgr) rows.push(workRow({ spin: !bgr.user_paused, actions: bgSwitch(bgr), title: `<b>${esc(t("Background"))}</b> ${esc(bookTitle(bgr.project))}`, hint: bgSay(bgr),
    tip: t("Straightening and reading count as one step each per capture. Only what is new or was changed is computed."), bars: bgBar(bgr) }));
  const alone = S.view === "scan" && !liveJobs().length;      // on the scan view only for a task somebody started: the header says that the reading goes on, the queue and every other view offer what was left unfinished
  const here = S.view === "queue" || alone;                  // the queue tab shows all of this itself: the bar would only cover it
  const items = workItems();
  const body = folded() ? workPill(items) : workHead() + `<div class="wrows">${rows.join("")}</div>` + workRings(items) + WZ.map((z) => `<i class="wz" data-z="${z}" aria-hidden="true"></i>`).join("");
  setHtml(bar, here || !rows.length ? "" : body);
  placeWork();
  bar.classList.toggle("hidden", here || !rows.length);
  const r = bar.getBoundingClientRect(), low = !bar.classList.contains("hidden") && r.bottom > VH() - 40;       // only a bar at the bottom edge takes room from the views (and lifts the messages)
  document.documentElement.style.setProperty("--work", low ? Math.round(VH() - r.top) + 8 + "px" : "0px");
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
      const now = stageParts(job).find((x) => x.k === job.phase - 1), f = now ? Math.round(pos <= job.done ? now.to : now.from) : Math.round(jobOverall(job));
      c.style.setProperty("--run", f); c.dataset.run = `${stepNo(job)}/${job.phases}`;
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
    ring.title = `${j ? jobPhrase(j, j.state === "queued" ? queuePlace(j) : 0) : t("Background")} · ${Math.round(pct)} %`;
    ring.dataset.pct = Math.round(pct) + " %";
  });
}
document.addEventListener("click", async (e) => {
  const rs = e.target.closest("[data-resume],[data-dismiss]");
  if (rs) {
    rs.disabled = true; const one = rs.dataset.one;
    try { await api(rs.dataset.resume ? "jobs/resume" : "jobs/dismiss", "POST", one ? { ids: [one] } : {}); } catch (err) { toast(tsrv(err.message), "bad"); }
    S.jobs = (S.jobs || []).filter((j) => j.state !== "interrupted" || (one && j.id !== one)); paintWork(); if (typeof paintQueue === "function") paintQueue(); return;
  }
  const p = e.target.closest("[data-pause]");
  if (p) { await api(`jobs/${p.dataset.pause}/${p.dataset.to}`, "POST", {}).catch(() => {}); return; }
  const hold = e.target.closest("[data-bgpause]");
  if (hold) { try { S.bg = await api("background", "POST", { paused: !!hold.dataset.bgpause }); } catch (err) { toast(tsrv(err.message), "bad"); } paintWork(); if (typeof paintQueue === "function") paintQueue(); return; }
  const later = e.target.closest("[data-defer]");
  if (later) { later.disabled = true; try { await api(`jobs/${later.dataset.defer}/defer`, "POST", {}); toast(t("Stopped and put behind the next task - what is finished is kept"), "ok"); } catch (err) { toast(tsrv(err.message), "bad"); later.disabled = false; } return; }
  const b = e.target.closest("[data-cancel]"); if (!b) return;
  b.disabled = true;
  const job = await api(`jobs/${b.dataset.cancel}/cancel`, "POST", {}).catch(() => null);
  if (job && job.id && job.state !== "running" && job.state !== "queued") { S.jobs = (S.jobs || []).map((j) => (j.id === job.id ? job : j)); paintWork(); if (typeof paintJobs === "function") paintJobs(); }     // it had ended already: show that at once
  toast(t("Stopping - what is finished is kept for the next start"));
});
/** The chip in the header: what jbs is doing at this moment, in a picture and two words. Nothing to do, nothing shown.
 *  Away from the scan view a running scan says so with its pages: the camera is on, wherever one looks. */
function paintActivity() {
  const c = $("#act"); if (!c) return;
  const s = S.scan, bg = S.bg || {}, job = liveJobs()[0];
  let mode = "", text = t("Ready");
  if (s.running && s.paused) [mode, text] = ["wait", t("Paused")];
  else if (s.running && s.shift_pending) [mode, text] = ["wait", t("Needs you")];
  else if (s.running) [mode, text] = ({ moving: ["turn", t("Page turning")], settling: ["hold", t("Hold still")], burst: ["shot", t("Capturing")] })[s.state] || ["watch", t("Watching")];
  if (s.running && mode !== "wait" && S.view !== "scan") text = t("Scan running · {n} pages", { n: s.pages });
  else if (job) [mode, text] = ["think", jobPhrase(job, job.state === "queued" ? queuePlace(job) : 0)];
  else if ((bg.active || []).length || bg.stage === "render") [mode, text] = ["think", cap(STAGE()[bg.stage] || t("Working"))];
  c.className = "chip act " + (mode || "hidden");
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
  stopPreview(); $("#pvph").classList.add("rest"); $("#pvph").textContent = t("The camera rests - click here to go on");
}, 10000);
