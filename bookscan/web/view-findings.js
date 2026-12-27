"use strict";
// Views: findings, export, library and settings.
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
/** Every chapter held to the same standard: where one stands out (read less surely, off its place, straightened less exactly), it is named, with a way to make those pages again. */
async function paintPrecision() {
  const d = await api(P("precision")).catch(() => null);
  if (!d || !d.blocks || !d.blocks.length) return;
  const why = { read: t("read less surely"), placed: t("type area off its usual place"), straightened: t("straightened less exactly"), findings: t("more findings than elsewhere") };
  const odd = d.blocks.filter((b) => b.flags.length), f1 = (v, k) => (v === null || v === undefined ? "-" : Number(v).toFixed(k));
  const rows = (odd.length ? odd : []).map((b) => `<tr><td><a href="#" data-go="${b.first}">${b.first}-${b.last}</a></td><td>${esc(b.title || "")}</td><td>${b.conf === null ? "-" : Math.round(b.conf * 100) + " %"}</td><td>${f1(b.top_dev_mm, 1)}</td><td>${f1(b.rms, 1)}</td><td>${b.flags.map((x) => esc(why[x])).join(", ")}</td><td><button class="b" data-redo="${b.first}-${b.last}">${esc(t("Make these pages again"))}</button></td></tr>`).join("");
  const box = el(`<div class="card" style="margin-top:14px"><b>${esc(t("Equal precision"))}</b> <span class="chip hl ${odd.length ? "warn" : "ok"}">${esc(odd.length ? t("Stretches that stand out: {n}", { n: odd.length }) : t("every chapter alike"))}</span>
    <div class="hint" style="margin:6px 0">${esc(t("Every chapter is held to the same standard: reading, placement and straightening are compared across the whole book."))}</div>
    ${odd.length ? `<table><tr><th>${esc(t("Pages"))}</th><th>${esc(t("Chapter"))}</th><th>${esc(t("Reading"))}</th><th>${esc(t("Top offset (mm)"))}</th><th>${esc(t("Line residual (px)"))}</th><th>${esc(t("Note"))}</th><th></th></tr>${rows}</table>` : ""}</div>`);
  box.querySelectorAll("[data-go]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); go("pages"); }));
  box.querySelectorAll("[data-redo]").forEach((b) => (b.onclick = async () => { b.disabled = true; try { await api(P("jobs"), "POST", { kind: "process", redo: { pages: b.dataset.redo, from: "geometry" } }); toast(t("The pages are made again - see the queue"), "ok"); } catch { b.disabled = false; } }));
  const ib = $("#ibody"); if (ib) ib.insertAdjacentElement("beforebegin", box);
}
// the findings as an inbox: tick them off, jump to the next open one (N), nothing is lost when you leave the view
const issueId = (i) => i.code + "|" + i.key;
const doneSet = () => new Set(JSON.parse(localStorage.getItem("issues_done:" + S.project) || "[]"));
const isDone = (i) => doneSet().has(issueId(i));
function markDone(list, on = true) { const d = doneSet(); list.forEach((i) => (on ? d.add(issueId(i)) : d.delete(issueId(i)))); localStorage.setItem("issues_done:" + S.project, JSON.stringify([...d])); }
// findings that may have cost something of the book: listed first, and no kind of them can ever be hidden
const LOSS = new Set(["no_page", "gutter_wrong", "object_on_text", "page_missing", "hand_in_picture", "text_lost_at_fold", "text_at_gutter", "cropped", "print_removed", "number_gap", "number_covered", "stitch_failed", "pages_swapped", "edge_print"]);
// kinds the reader has hidden by hand (kept in this browser, for all books)
const quietCodes = () => new Set(JSON.parse(localStorage.getItem("quiet_codes") || "[]"));
function setQuiet(code, on) { const q = quietCodes(); if (on) q.add(code); else q.delete(code); localStorage.setItem("quiet_codes", JSON.stringify([...q])); }
const isQuiet = (i) => !LOSS.has(i.code) && quietCodes().has(i.code);
const needsAttention = (i) => i.severity !== "info" && !isDone(i) && !isQuiet(i);
const openIssues = () => S.issues.filter(needsAttention).sort((a, b) => a.pos - b.pos);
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
  issues.filter(needsAttention).forEach((i) => ((by[i.code] = by[i.code] || []).push(i)));
  const top = Object.values(by).filter((l) => l.length >= 3).sort((a, b) => b.length - a.length).slice(0, 3);
  if (!top.length) return;
  const box = el(`<div class="card" style="margin-top:14px"><b>${esc(t("What keeps coming back"))}</b><ul class="steps" style="margin-top:8px">${top.map((l) => { const x = issueText(l[0]); return `<li><b>${esc(t("{n} pages", { n: l.length }))}</b>: ${esc(x.message.replace(/\d+([.,]\d+)?/g, "…"))}${x.action ? ` <span class="hint">- ${esc(x.action)}</span>` : ""}${LOSS.has(l[0].code) ? "" : ` <button class="b" data-quiet="${esc(l[0].code)}">${esc(t("Do not show this kind any more"))}</button>`}</li>`; }).join("")}</ul></div>`);
  box.onclick = (e) => { const b = e.target.closest("[data-quiet]"); if (b) { setQuiet(b.dataset.quiet, true); badge(); viewIssues(); } };
  const ib = $("#ibody"); if (ib) ib.insertAdjacentElement("beforebegin", box);
}
// a kind that was ticked off five times and is still around: offer once to hide it
function paintOffer(issues) {
  const old = $("#offer"); if (old) old.remove();
  const asked = new Set(JSON.parse(localStorage.getItem("quiet_asked") || "[]")), done = {};
  issues.filter((i) => i.severity !== "info" && !LOSS.has(i.code) && isDone(i)).forEach((i) => (done[i.code] = (done[i.code] || 0) + 1));
  const code = Object.keys(done).find((c) => done[c] >= 5 && !asked.has(c) && !quietCodes().has(c));
  if (!code) return;
  const x = issueText(issues.find((i) => i.code === code));
  const box = el(`<div class="card" id="offer" style="margin-top:14px"><b>${esc(t("You ticked off {n} findings of this kind. Hide it from now on?", { n: done[code] }))}</b><div class="hint">${esc(x.message.replace(/\d+([.,]\d+)?/g, "…"))}</div><div class="row" style="margin-top:8px"><button class="b pri" data-a="yes">${esc(t("Hide"))}</button><button class="b" data-a="no">${esc(t("Keep showing it"))}</button></div></div>`);
  box.onclick = (e) => {
    const a = e.target.closest("[data-a]"); if (!a) return;
    localStorage.setItem("quiet_asked", JSON.stringify([...asked, code]));
    if (a.dataset.a === "yes") { setQuiet(code, true); badge(); viewIssues(); } else box.remove();
  };
  const ib = $("#ibody"); if (ib) ib.insertAdjacentElement("beforebegin", box);
}
// the pages worth a second shot, in book order: one click starts with the first, the Scan view then names the next
async function paintRetakes(issues) {
  const open = issues.filter((i) => needsAttention(i) && (LOSS.has(i.code) || i.code === "soft_shot") && i.code !== "page_missing");
  const pages = [...new Set(open.map((i) => i.pos))].sort((a, b) => a - b);
  if (!pages.length) return;
  let list = []; try { list = await api(P("pages")); } catch { /* the chips then carry the position */ }
  const byPos = Object.fromEntries(list.map((p) => [p.pos, p]));
  // the printed number where it was read surely; a tilde where it is only presumed (inferred or read unsurely)
  const name = (pos) => { const p = byPos[pos], l = p && p.label; return l ? ((p.label_conf === null || p.label_conf === undefined || p.label_conf >= 0.6) ? l : "~" + l) : "#" + pos; };
  const why = (pos) => open.filter((i) => i.pos === pos).map((i) => issueText(i).message).join(" ");
  const folds = open.filter((i) => i.code === "text_lost_at_fold").map((i) => i.pos);
  const chips = (ps) => ps.slice(0, 60).map((pos) => `<button class="chip" data-pv="${pos}" title="${esc(why(pos))}">${esc(name(pos))}</button>`).join(" ") + (ps.length > 60 ? " …" : "");
  const box = el(`<div class="card" style="margin-top:14px"><b>${esc(t("Worth a second shot: {n} pages", { n: pages.length }))}</b>
    <div class="hint" style="margin:4px 0 6px">${esc(t("Scan these again while you still have the book. A number with ~ is presumed, not read surely. Click a page to see it."))}</div>
    ${folds.length ? `<div style="margin:6px 0"><b>${esc(t("The last characters at the fold are too narrow to read"))}</b> (${folds.length}) ${chips(folds)}</div>` : ""}
    <div style="margin:6px 0">${chips(pages.filter((p) => !folds.includes(p)))}</div>
    <div id="pvBox"></div>
    <div class="row" style="margin-top:8px"><button class="b pri" id="rtGo">${esc(t("Retake them one after another"))}</button></div></div>`);
  $("#rtGo", box).onclick = () => { localStorage.setItem("retakes:" + S.project, JSON.stringify(pages)); go("scan"); };
  box.onclick = (e) => {
    const c = e.target.closest("[data-pv]"); if (!c) return;
    const pos = +c.dataset.pv, p = byPos[pos], pv = $("#pvBox", box);
    if (!p) return;
    pv.innerHTML = `<div class="row" style="margin-top:8px;align-items:flex-start;gap:12px"><img src="/api/${P("images/page/" + p.key)}?w=420" style="max-width:300px;border:1px solid var(--line)" alt="">
      <div style="flex:1;min-width:0"><b>${esc(t("Page {n}", { n: name(pos) }))}</b> <span class="hint">#${pos} · ${scanId(p.scan)}</span><div style="margin:6px 0">${esc(why(pos))}</div>
      <button class="b" data-open="${pos}">${esc(t("Open page"))}</button> <button class="b pri" data-rs="${pos}">${esc(t("Rescan"))}</button></div></div>`;
    $("[data-open]", pv).onclick = () => pageDetail(p);
    $("[data-rs]", pv).onclick = () => { S.place = "replace"; go("scan"); setTimeout(() => { $("#placeN").value = pos; paintScan(); toast(t("Replacing page {n}: start the scan", { n: pos })); }, 80); };
  };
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
  paintHealth(); paintEven(); paintPrecision(); paintCommon(issues); paintRetakes(issues); paintOffer(issues);
  const b = $("#ibody");
  if (!issues.length) { b.innerHTML = `<div class="card">${esc(t("No findings (or not checked yet - “Check pages”)."))}</div>`; return; }
  const fl = { sev: "warn", q: "", limit: 150, done: false, rest: false };
  const paintIssues = () => {
  const text = fl.q.toLowerCase();
  const rows = issues.filter((i) => (fl.sev === "all" || (fl.sev === "warn" ? i.severity !== "info" : i.severity === "error")) && (!text || (issueText(i).message + " " + i.pos + " " + (i.label || "")).toLowerCase().includes(text)) && (fl.done || (!isDone(i) && !isQuiet(i))));
  rows.sort((x, y) => LOSS.has(y.code) - LOSS.has(x.code) || x.pos - y.pos);
  const lossRows = rows.filter((i) => LOSS.has(i.code)), folded = !fl.rest && !text && fl.sev === "warn" && lossRows.length > 0 && rows.length > lossRows.length;
  const hidden = [...quietCodes()].filter((c) => issues.some((i) => i.code === c));
  const shown = folded ? lossRows : rows;
  b.innerHTML = `<div class="row" style="margin-bottom:10px"><div class="seg" id="isev"><button data-s="error" class="${fl.sev === "error" ? "on" : ""}">${esc(t("Errors"))}</button><button data-s="warn" class="${fl.sev === "warn" ? "on" : ""}">${esc(t("Errors and warnings"))}</button><button data-s="all" class="${fl.sev === "all" ? "on" : ""}">${esc(t("All"))}</button></div>
    <input id="iq" placeholder="${esc(t("Search findings"))}" value="${esc(fl.q)}"><span class="hint">${esc(t("{a} of {b} findings", { a: Math.min(shown.length, fl.limit), b: rows.length }))}</span>
    <span class="sp"></span><span class="hint">${esc(t("{n} open", { n: openIssues().length }))}</span><button class="b" id="inext">${esc(t("Next problem"))} (N)</button>
    <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="idone" ${fl.done ? "checked" : ""}> ${esc(t("show done"))}</label></div>
  <div class="card"><table><tr><th></th><th>${esc(t("Pos."))}</th><th>${esc(t("Page"))}</th><th>${esc(t("Scan"))}</th><th>${esc(t("Problem"))}</th><th>${esc(t("Suggestion"))}</th><th></th></tr>${shown.slice(0, fl.limit).map((i) => {
    const x = issueText(i);
    return `<tr class="${isDone(i) ? "done" : ""}"><td><span class="sev ${i.severity}"></span></td><td><button type="button" class="b jumpnum" data-jump="${i.pos}" data-jumpscan="${i.capture}" title="${esc(t("Show in the book"))}">${i.pos}</button></td><td>${esc(i.label || "-")}</td><td>${peekHtml({ scan: i.capture }, false)}</td><td>${esc(x.message)}</td><td>${esc(x.action)}</td>
     <td style="white-space:nowrap">${i.files.analysis ? `<a class="b" target="_blank" href="/api/${P("images/analysis/" + i.capture)}">${esc(t("Analysis"))}</a> ` : ""}<a class="b" target="_blank" href="/api/${P("images/raw/" + i.capture)}">${esc(t("Raw"))}</a>
     ${i.severity !== "info" ? ` <button class="b pri" data-rs="${i.pos}">${esc(t("Rescan"))}</button>` : ""} <button class="b" data-dn="${esc(issueId(i))}">${esc(isDone(i) ? t("Reopen") : t("Done"))}</button></td></tr>`; }).join("")}</table>
  ${shown.length > fl.limit ? `<div class="row" style="margin-top:10px"><button class="b" id="imore">${esc(t("Show more"))}</button></div>` : ""}
  ${folded ? `<div class="row" style="margin-top:10px"><button class="b" id="irest">${esc(t("Show {n} further hints", { n: rows.length - lossRows.length }))}</button></div>` : ""}
  ${hidden.length ? `<div class="row" style="margin-top:10px"><span class="hint">${esc(t("{n} kinds of findings are hidden", { n: hidden.length }))}</span><button class="b" id="iunquiet">${esc(t("Show them again"))}</button></div>` : ""}</div>`;
  if ($("#irest")) $("#irest").onclick = () => { fl.rest = true; paintIssues(); };
  if ($("#iunquiet")) $("#iunquiet").onclick = () => { localStorage.removeItem("quiet_codes"); badge(); viewIssues(); };
  $("#isev").onclick = (e) => { const x = e.target.closest("button"); if (x) { fl.sev = x.dataset.s; fl.limit = 150; paintIssues(); } };
  $("#iq").oninput = (e) => { fl.q = e.target.value; fl.limit = 150; const pos = e.target.selectionStart; paintIssues(); const q = $("#iq"); q.focus(); q.setSelectionRange(pos, pos); };
  if ($("#imore")) $("#imore").onclick = () => { fl.limit += 300; paintIssues(); };
  $("#inext").onclick = () => nextProblem(1);
  $("#idone").onchange = (e) => { fl.done = e.target.checked; paintIssues(); };
  };
  paintIssues();
  paintTimeline(v);
  b.addEventListener("click", (e) => { const d = e.target.closest("[data-dn]"); if (!d) return; const it = issues.find((i) => issueId(i) === d.dataset.dn); if (it) { markDone([it], !isDone(it)); paintIssues(); badge(); paintOffer(issues); } });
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
  const MB = { color: 2.9, gray: 2.8, bw: 0.6, clean: 1, compact: 0.15, cbz: 1.5, proof: 1.3 };
  const vars_ = (i.settings.variants || ["color", "gray", "bw"]); const est = i.pages * vars_.reduce((s_, k) => s_ + (MB[k] || 1), 0);
  const open_ = issues.filter(needsAttention).length, fc = i.forecast || {};
  const preview = `<div class="card" style="margin-bottom:14px"><b>${esc(t("Before you start"))}</b><ul class="steps" style="margin-top:8px">
    <li class="yes">${esc(t("{n} pages become {v}", { n: i.pages, v: vars_.join(" + ") }))}${i.settings.ocr === false ? ` - ${esc(t("without text recognition"))}` : ""}</li>
    <li class="yes">${esc(t("About {s} of files, {g} GB free", { s: est >= 1024 ? (est / 1024).toFixed(1) + " GB" : Math.round(est) + " MB", g: fc.free_gb != null ? fc.free_gb : "?" }))}</li>
    <li class="${open_ ? "" : "yes"}">${open_ ? esc(t("{n} findings are still open - check them first (Check view)", { n: open_ })) : esc(t("No open findings"))}</li>
    ${i.size_mb ? `<li class="yes">${esc(t("This book takes {s} on the disk", { s: fmtMB(i.size_mb) }))} · <a href="#" data-gostore>${esc(t("Storage"))}</a></li>` : ""}</ul></div>`;
  const cut = i.export_interrupted ? `<div class="card" role="status" style="margin-bottom:14px">${esc(t("The last export did not finish. Start it again: the finished parts are used, only the rest is computed."))}</div>` : "";
  v.innerHTML = `<div class="row" style="margin-bottom:10px"><button class="b" id="xQueue" title="${esc(t("Several books one after another, with options"))}">${esc(t("Queue"))}</button> <button class="b" id="xRepair" title="${esc(t("Doubles, page numbers and order: what would be changed, and what is sure"))}">${esc(t("Check and repair"))}</button> <button class="b" id="xSurvey" title="${esc(t("Pages photographed more than once: what was kept, calculated into one or put aside"))}">${esc(t("Shots"))}</button>${isBulk() ? ` <button class="b" id="xDocs">${esc(t("Documents"))}</button>` : ""}</div>` + staleCard(i) + cut + finishedCard(i, issues) + preview + `<h2>${esc(t("Export"))}</h2><div class="grid cols2"><div>
   <div class="card"><div class="row" id="xPdf"><span class="hint">${esc(t("Which PDFs:"))}</span>${[["color", t("color")], ["gray", t("gray")], ["bw", t("black and white")], ["clean", t("paper structure removed (much smaller)")], ["compact", t("compact (text as mask, smallest)")]].map(([id, label]) => `<label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" value="${id}" ${vars_.includes(id) ? "checked" : ""}> ${esc(label)}</label>`).join("")}</div>
   <div class="row xbtns" style="margin-top:8px">
     <button class="b" id="xHand">${esc(t("Before the book goes back"))}</button>
     <button class="b" id="xPack" title="${esc(t("Raw pictures, corrections and notes in one file, with checksums"))}">${esc(t("Save project as one file"))}</button>
     <button class="b" data-job="process">${esc(t("Process only"))}</button>
     <button class="b" data-job="export" data-trial="1" title="${esc(t("Ten pages from the body of the book as PDFs, to judge the look in a minute. The files of the whole book stay as they are."))}">${esc(t("Trial: 10 pages"))}</button>
     <button class="b" data-renew="pdf,text"">${esc(t("Renew all files"))}</button>
     <button class="b pri" data-job="export">${esc(t("Create PDFs"))}</button></div>
   <div class="row xopts">
     <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="xOcr" ${i.settings.ocr === false ? "" : "checked"}> OCR (${esc(i.settings.ocr_langs)})</label>
     <label style="flex-direction:row;align-items:center;gap:6px" title="${esc(t("Off: they are shrunk onto the page size of the book"))}"><input type="checkbox" id="xOwn" ${i.settings.own_page_sizes === false ? "" : "checked"}> ${esc(t("Fold-outs and maps keep their own size"))}</label>
     <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="xForce"> ${esc(t("recompute everything"))}</label>
     <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="xVit"> ${esc(t("also a folder to hand on (opens in any browser)"))}</label>
     <label>${esc(t("Only these pages (e.g. 1-100, empty = whole book)"))}<input id="xPages" size="10" placeholder="1-100"></label></div>
     <div id="jobs" style="margin-top:12px"></div></div>
   <div class="row" style="margin-top:8px" id="xMore"><span class="hint">${esc(t("Also write:"))}</span>${[["alto", "METS/ALTO"], ["protocol", t("Processing record")], ["marks", t("Marked passages")], ["timelapse", t("Time-lapse")], ["master", t("Master copy")]].map(([id, label]) => `<label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" value="${id}"> ${esc(label)}</label>`).join("")}</div>
   <div id="marksBox"></div>
   <h3>${esc(t("Files"))}</h3><div class="card" id="files"></div>
   <h3>${esc(t("Chapters"))}</h3><div class="card" id="chBox">…</div>
   <div id="qrWrap" class="hidden"><h3>${esc(t("QR codes in the book"))}</h3><div class="card" id="qrBox"></div></div>
   <h3>${esc(t("Table of contents"))}</h3><div class="card" id="tocBox">…</div></div>
   <div><h3 style="margin-top:0">${esc(t("Metadata (in all PDFs)"))}</h3><div class="card"><div class="set">${["title", "author", "year", "publisher", "isbn", "language", "keywords", "rights"].map((k) => `<label>${esc(t(k))}<input data-md="${k}" value="${esc(md[k] || "")}"><span class="found" data-found="${k}"></span></label>`).join("")}</div>
   <div class="row" style="margin-top:10px"><button class="b" id="mdSave">${esc(t("Save"))}</button></div></div></div></div>`;
  refineExportOptions(v, i);                                          // presets, groups and the search arrange the options
  const chosen = () => [...v.querySelectorAll("#xPdf input:checked, .xpanel [data-slot=extras] input[value]:checked")].map((x) => x.value);
  $("#xPdf").onchange = () => { const ids = [...v.querySelectorAll("#xPdf input:checked")].map((x) => x.value); if (ids.length) api(P(), "PATCH", { settings: { variants: ids } }); };
  v.querySelectorAll("[data-see]").forEach((a) => (a.onclick = async (ev) => { ev.preventDefault(); S.pages = await api(P("pages")); const pg = S.pages[Number(a.dataset.see) - 1]; if (pg) pageDetail(pg); }));
  if ($("#xRead")) $("#xRead").onclick = () => go("read");
  v.querySelectorAll("[data-job]").forEach((b) => (b.onclick = async () => { if (b.dataset.job === "export" && !v.querySelector("#xPdf input:checked")) return toast(t("Choose at least one PDF"), "bad"); const r = await api(P("jobs"), "POST", { variants: chosen(), kind: b.dataset.job, ocr: $("#xOcr").checked, force: $("#xForce").checked, vitrine: $("#xVit").checked, pages: b.dataset.job === "export" && !b.dataset.trial && $("#xPages").value.trim() ? $("#xPages").value.trim() : undefined, trial: b.dataset.trial ? true : undefined }); toast(r.already ? t("This is already running") : t("Started"), "ok"); }));
  $("#xRepair").onclick = openRepair; $("#xSurvey").onclick = openSurvey; if ($("#xDocs")) $("#xDocs").onclick = openDocuments; $("#xQueue").onclick = () => go("queue");
  v.querySelectorAll("[data-gostore]").forEach((a) => (a.onclick = (ev) => { ev.preventDefault(); go("storage"); }));
  $("#xHand").onclick = () => showHandover(S.project);
  $("#xPack").onclick = async () => { $("#xPack").disabled = true; try { const r = await api(P("pack"), "POST", {}); toast(t("Saved") + ": " + r.file, "ok"); } catch (e) { toast(tsrv(e.message), "bad"); } viewExport(); };
  $("#xOwn").onchange = () => api(P(), "PATCH", { settings: { own_page_sizes: $("#xOwn").checked } });
  $("#mdSave").onclick = async () => { const m = {}; v.querySelectorAll("[data-md]").forEach((x) => (m[x.dataset.md] = x.value)); await api(P(), "PATCH", { metadata: m }); await refreshInfo(); v.querySelectorAll("[data-md]").forEach((x) => (x.value = (S.info.metadata || {})[x.dataset.md] || "")); toast(t("Saved"), "ok"); };
  api(P("bibliography")).then((b) => {                  // what the book says about itself: one click takes it over
    askLibrary(v);
    v.querySelectorAll("[data-found]").forEach((box) => {
      const k = box.dataset.found, hits = b.found[k] || [], input = v.querySelector(`[data-md="${k}"]`);
      const paint = () => {
        box.innerHTML = hits.map((h, i) => (h.value === input.value ? `<span class="hint">${esc(t("read from scan {n}", { n: h.scan }))}</span>`
          : `<button type="button" class="b use" data-u="${i}" title="${esc(t("read from scan {n}", { n: h.scan }))}">${esc(t("Use:"))} ${esc(h.value)}</button>`)).join("");
        box.querySelectorAll("[data-u]").forEach((x) => (x.onclick = async (ev) => {
          ev.preventDefault(); const h = hits[+x.dataset.u];
          await api(P(), "PATCH", { metadata: { [k]: h.value }, from: { [k]: h } }); input.value = h.value; paint(); toast(t("Saved"), "ok");
        }));
      };
      input.addEventListener("input", paint); paint();
    });
  }).catch(() => {});
  foldable(v, "export", (card) => !Object.keys(i.files || {}).length && ["files", "chBox", "tocBox"].includes(card.id));   // nothing made yet: the lists below start folded
  const f = $("#files"); const names = Object.keys(i.files || {});
  f.innerHTML = names.length ? names.map((n) => `<div class="row" style="padding:4px 0"><a class="b" target="_blank" href="/api/${P("files/" + encodeURIComponent(n))}">${esc(n)}</a>${(i.stale || []).length && /\.(pdf|epub|cbz|txt|md)$/.test(n) ? `<span class="redo" title="${esc(t("These changes are not in the files yet:") + " " + changeLines(i.stale).join(" · "))}">↻</span>` : ""}<span style="color:var(--dim)">${(i.files[n].size > 1e6 ? (i.files[n].size / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(i.files[n].size / 1e3)) + " KB")}</span></div>`).join("") : esc(t("Nothing exported yet."));
  paintJobs();
  paintToc(); paintChapters(); paintPassages(); paintLinks(); paintCheck(); paintReportPrint(names);
}
/** What the export looks like from outside: the files opened again after writing (page count, metadata, text layer, EPUB container) and, where installed, the independent validators. Printable. */
async function paintCheck() {
  const d = await api(P("selfcheck")).catch(() => null), files = $("#files");
  if (!d || !d.checked || !files || $("#chk")) return;
  const bad = d.problems.some((x) => x.level === "bad"), used = Object.keys(d.validators || {}).filter((k) => d.validators[k]);
  const verdict = d.problems.length ? t("{n} problems found when the files were opened again", { n: d.problems.length }) : t("all {n} files checked, no problems", { n: d.checked });
  const list = d.problems.map((x) => `<li class="${esc(x.level)}"><b>${esc(x.file)}</b>: ${esc(x.text)}</li>`).join("");
  const note = used.length ? t("Independent validators used: {v}", { v: used.join(", ") }) : t("No independent validator is installed (epubcheck for EPUB, veraPDF for PDF/A)");
  const box = el(`<div id="chkW"><h3 id="chkH">${esc(t("Check of the written files"))}</h3><div class="card" id="chk"><span class="chip hl ${bad ? "bad" : d.problems.length ? "warn" : "ok"}">${esc(verdict)}</span>${list ? `<ul class="steps" style="margin-top:8px">${list}</ul>` : ""}<div class="hint" style="margin-top:6px">${esc(note)}</div><div class="row" style="margin-top:8px"><button class="b" id="chkPrint">${esc(t("Print this report"))}</button></div></div></div>`);
  files.after(box);
  $("#chkPrint").onclick = () => {
    const w = window.open("", "_blank"); if (!w) return;
    w.document.write(`<!doctype html><meta charset="utf-8"><title>${esc(t("Check of the written files"))}</title><style>body{font:14px system-ui,sans-serif;margin:24px;color:#111}li{margin:4px 0}h1{font-size:18px}</style><h1>${esc(bookTitle(S.project))} - ${esc(t("Check of the written files"))}</h1><p>${esc(verdict)}</p><ul>${list}</ul><p>${esc(note)}</p>`);
    w.document.close(); w.focus(); w.print();
  };
}
// the passages harvested from the colour marks, each to copy with its page
async function paintPassages() {
  const box = $("#marksBox"); if (!box) return;
  const list = await api(P("marks")).catch(() => []);
  if (!list.length) return;
  box.innerHTML = `<h3>${esc(t("Marked passages"))}</h3><div class="card">${list.map((q, k) => `<div class="row" style="padding:4px 0;align-items:flex-start"><span style="flex:1">${esc(q.text)} <span class="hint">${esc(t("page {n}", { n: q.page }))}</span></span><button class="b" data-q="${k}">${esc(t("Copy"))}</button></div>`).join("")}</div>`;
  box.onclick = (e) => { const b = e.target.closest("[data-q]"); if (b) { const q = list[Number(b.dataset.q)]; navigator.clipboard.writeText(`"${q.text}" (p. ${q.page})`).then(() => toast(t("Copied"), "ok")); } };
}
// after an export: the book itself first (open, read), then at most three places worth a look; the file list follows below
function finishedCard(i, issues) {
  const files = Object.keys(i.files || {});
  const pdf = ["_gray.pdf", "_color.pdf", "_compact.pdf", "_bw.pdf"].map((end) => files.find((n) => n.endsWith(end))).find(Boolean);
  if (!pdf || i.export_interrupted || S.jobs.some((j) => j.project === S.project && j.state === "running")) return "";
  const epub = files.find((n) => n.endsWith(".epub")), href = (n) => "/api/" + P("files/" + encodeURIComponent(n));
  const seen = new Set(), look = issues.filter((x) => needsAttention(x) && LOSS.has(x.code) && !seen.has(x.pos) && seen.add(x.pos)).slice(0, 3);
  return `<div class="card" style="margin-bottom:14px;border-left:5px solid var(--ok)"><div class="big">${esc(t("Your book is ready"))}</div><div class="row" style="margin-top:8px"><a class="b pri" target="_blank" href="${href(pdf)}">${esc(t("Open the PDF"))}</a><button class="b" id="xRead">${esc(t("Read it here"))}</button>${epub ? `<a class="b" href="${href(epub)}">EPUB</a>` : ""}</div>
    ${look.length ? `<div class="hint" style="margin-top:8px">${esc(t("Worth a look:"))} ${look.map((x) => `${peekHtml({ scan: x.capture }, false)}<a href="#" data-see="${x.pos}">${esc(t("page {n}", { n: x.pos }))}</a>`).join(" · ")}</div>` : ""}</div>`;
}
// Chapters of the book as their own PDFs (cut from the finished PDF, named after the table of contents)
/** A long list shows its first rows and a button for the rest: one screen per view (the list of a big book has hundreds of entries). */
function capRows(box, rows, keep) {
  rows = [...rows]; if (rows.length <= keep + 2) return;
  const hide = (on) => rows.forEach((r, i) => { if (i >= keep) r.hidden = on; });
  const b = el(`<button class="b" style="margin-top:6px"></button>`); let open = false;
  const paint = () => { hide(!open); b.textContent = open ? t("Show fewer") : t("Show all {n}", { n: rows.length }); };
  b.onclick = () => { open = !open; paint(); }; paint(); box.append(b);
}
async function paintChapters() {
  const box = $("#chBox"); if (!box) return;
  const list = await api(P("chapters")).catch(() => []);
  if (!list.length) { box.innerHTML = `<span style="color:var(--dim)">${esc(t("No chapters yet - they come from the table of contents (export with OCR first)."))}</span>`; return; }
  box.innerHTML = `<div class="row" style="margin-bottom:8px"><select id="chVar"><option value="gray">${esc(t("gray"))}</option><option value="color">${esc(t("color"))}</option><option value="bw">${esc(t("b/w"))}</option></select>
    <button class="b pri" id="chAll">${esc(t("Cut out all chapters"))}</button></div>
    <table>${list.map((c) => `<tr><td>${esc(c.title)}</td><td class="hint">${esc(t("pages {a}-{b}", { a: c.from, b: c.to }))}${c.label_from ? " · " + esc(t("printed {a}-{b}", { a: c.label_from, b: c.label_to || "?" })) : ""}</td>
      <td><button class="b" data-ch="${c.n}">${esc(t("Cut out"))}</button> <button class="b" data-chredo="${c.n}" title="${esc(t("Forget what was made of the pages of this chapter and make them again from the raw pictures."))}">${esc(t("Make again"))}</button> ${c.files.map((f) => `<a href="/api/${P("files/chapters/" + encodeURIComponent(f))}" target="_blank">${esc(f.split("_").pop().replace(".pdf", ""))}</a>`).join(" ")}</td></tr>`).join("")}</table>`;
  const cut = async (body) => { const r = await api(P("chapters"), "POST", { variant: $("#chVar", box).value, ...body }); toast(t("{n} PDF(s) written to pdf/chapters", { n: r.files.length }), "ok"); paintChapters(); };
  capRows(box, box.querySelectorAll("table tr"), 5);
  $("#chAll", box).onclick = () => cut({ all: true });
  box.querySelectorAll("[data-chredo]").forEach((b) => (b.onclick = async () => { b.disabled = true; try { await api(P("jobs"), "POST", { kind: "process", redo: { chapter: Number(b.dataset.chredo), from: "geometry" } }); toast(t("The chapter is made again"), "ok"); } catch (e) { toast(tsrv(e.message), "bad"); } b.disabled = false; }));
  box.querySelectorAll("[data-ch]").forEach((b) => (b.onclick = () => { const c = list[Number(b.dataset.ch) - 1]; cut({ from: c.from, to: c.to, title: c.title }); }));
}
// Detected table of contents (from the last export): nested list, entries with a target page are clickable
async function paintToc() {
  const box = $("#tocBox"); if (!box) return;
  const d = await api(P("toc")).catch(() => null);
  if (!d) return;
  if (!d.entries.length) { box.innerHTML = `<span style="color:var(--dim)">${esc(t("No table of contents found yet (needs an export with OCR)."))}</span> <button class="b" id="tocEdit">${esc(t("Write one by hand"))}</button>`; $("#tocEdit").onclick = () => editToc(d); return; }
  const ok = d.entries.filter((e) => e.target !== null).length;
  box.innerHTML = `<div class="hint">${esc(t("{n} entries on {p} page(s), {k} linked", { n: d.entries.length, p: d.pages.length, k: ok }))}</div>` + d.entries.map((e) =>
    `<div style="padding:2px 0 2px ${e.level * 18}px">${e.target !== null ? `<a href="#" data-tp="${e.target + 1}">${esc(e.title)}</a>` : `<span style="color:var(--dim)">${esc(e.title)}</span>`} ${e.number ? `<span style="color:var(--dim)">… ${esc(e.number)}</span>` : ""}</div>`).join("");
  box.insertAdjacentHTML("beforeend", `<div class="row" style="margin-top:8px"><button class="b" id="tocEdit">${esc(t("Edit the list"))}</button>${d.edited ? `<button class="b" id="tocReset">${esc(t("Back to the recognised one"))}</button>` : ""}</div>`);
  $("#tocEdit").onclick = () => editToc(d);
  capRows(box, box.querySelectorAll(":scope > div[style*='padding:2px']"), 12);
  if ($("#tocReset")) $("#tocReset").onclick = async () => { await api(P("toc"), "POST", { text: null }); paintToc(); };
  box.onclick = async (ev) => { const a = ev.target.closest("[data-tp]"); if (!a) return; ev.preventDefault(); const pages = await api(P("pages")); S.pages = pages; S.issues = S.issues || []; const pg = pages[Number(a.dataset.tp) - 1]; if (pg) pageDetail(pg); };
}
/** The list as plain text: one entry per line, indented by level. */
function editToc(d) {
  const box = $("#tocBox");
  box.innerHTML = `<div class="hint">${esc(t("One entry per line: title | printed page. Two spaces in front make it a sub-entry."))}</div>
    <textarea id="tocText" rows="16" style="width:100%;font-family:monospace"></textarea><div class="row"><button class="b pri" id="tocSave">${esc(t("Save"))}</button><button class="b" id="tocBack">${esc(t("Back"))}</button></div>`;
  $("#tocText").value = d.entries.map((e) => `${"  ".repeat(e.level)}${e.title} | ${e.number}`).join("\n");
  box.onclick = null;
  $("#tocBack").onclick = paintToc;
  $("#tocSave").onclick = async () => { await api(P("toc"), "POST", { text: $("#tocText").value }); toast(t("Saved - the next processing or export applies it"), "ok"); paintToc(); };
}
const STAGES = {};                        // job id -> where its current step stood when first seen: { stage, at, done }
/** " - about N min left" for the current step of a job, from its own speed; empty until there is enough to judge. */
function timeLeft(x) {
  if (x.state !== "running" || !x.total) return "";
  let s = STAGES[x.id];
  if (!s || s.stage !== x.stage || x.done < s.done) s = STAGES[x.id] = { stage: x.stage, at: Date.now(), done: x.done };
  const made = x.done - s.done, secs = (Date.now() - s.at) / 1000;
  if (made < 2 || secs < 10) return "";
  return " - " + t("about {m} min left", { m: Math.max(1, Math.round((secs / made) * (x.total - x.done) / 60)) });
}
function paintJobs() {
  const running = S.jobs.some((x) => x.project === S.project && x.kind === "export" && (x.state === "running" || x.state === "queued"));
  for (const go_ of document.querySelectorAll('[data-job="export"]')) {         // the trial button and the main one: both rest while an export runs, only the main one says so
    go_.disabled = running; go_.classList.toggle("working", running);
    if (!go_.dataset.trial) go_.textContent = running ? t("Export is running …") : t("Create PDFs");
  }
  const j = $("#jobs"); if (!j) return;
  j.innerHTML = S.jobs.filter((x) => x.state !== "interrupted" && (!S.project || x.project === S.project)).map((x) => {
    const pct = x.total ? Math.round((100 * x.done) / x.total) : x.state === "done" ? 100 : 5;
    const said = x.result && x.kind === "import" ? " - " + t("{n} imported, {m} already in the book", { n: x.result.imported, m: x.result.same_page })
      : x.result && x.kind === "check" ? " - " + t("{n} findings", { n: x.result.issues }) + (x.result.doubles ? " · " + t("{n} pages were captured twice: the better picture was kept, the other is in the trash", { n: x.result.doubles }) : "") + (x.result.repaired ? " · " + t("{n} repaired by themselves (Check and repair can take them back)", { n: x.result.repaired }) : "") : x.result && x.kind === "backup" ? " - " + x.result.file
      : x.result && x.kind === "export" && x.result.blocks_reused > 0 && !x.result.left_out ? " - " + t("{n} of {m} PDF blocks were made again, the rest was kept", { n: x.result.blocks_built, m: x.result.blocks_built + x.result.blocks_reused })
      : x.result && x.kind === "export" && x.result.left_out ? " - " + t("Not in the files, could not be processed: positions {n}", { n: x.result.left_out })
      : x.result && x.kind === "export" && x.result.copy_failed ? " - " + t("could not copy to the second folder: {e}", { e: x.result.copy_failed })
      : x.result && x.kind === "export" && x.result.copied_to ? " - " + t("copied to {p}", { p: x.result.copied_to })
      : x.result && x.kind === "move" ? " - " + x.result.folder : x.result && x.kind === "process" ? " - " + t("{n} pages ready", { n: x.result.pages }) : "";
    const state = x.state === "cancelled" ? t("cancelled - start it again to continue") : x.state === "error" ? t("Error: {e}", { e: tsrv(x.error) }) : x.state === "done" ? t("done") + said : jobSay(x);
    return `<div class="job"><b>${esc(jobKind(x.kind))}</b> · ${esc(state)}${stepBar(x, pct)}${overallBar(x)}${x.state === "running" || x.state === "queued" ? `<div class="row jobact"><button class="b" data-pause="${x.id}" data-to="${x.paused ? "resume" : "pause"}">${esc(x.paused ? t("Continue") : t("Pause"))}</button><button class="b" data-cancel="${x.id}" ${x.cancel ? "disabled" : ""}>${esc(t("Cancel"))}</button>${x.started ? `<span class="hint">${esc(t("running for {m} min", { m: Math.max(1, Math.round((Date.now() / 1000 - x.started) / 60)) }))}</span>` : ""}</div>` : ""}</div>`;
  }).join("") || `<span style="color:var(--dim)">${esc(t("No running task."))}</span>`;
}

// ---------------------------------------------------------------- library (search over all projects)
async function viewLibrary() {
  const v = $("#v-library");
  v.innerHTML = `<h2>${esc(t("Library"))}</h2><div id="shelf"></div><div class="card"><div class="row"><input id="qBox" placeholder="${esc(t("Search the full text of all exported books …"))}" size="46"><button class="b pri" id="qGo">${esc(t("Search"))}</button></div></div><div id="qRes" style="margin-top:14px"></div>`;
  paintShelf();
  const run = async () => {
    const q = $("#qBox").value.trim(); if (q.length < 2) return toast(t("Please enter at least 2 characters"), "bad");
    const hits = await api("search?q=" + encodeURIComponent(q));
    const hl = (s) => esc(s).replace(new RegExp(esc(q).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"), (m) => `<mark>${m}</mark>`);
    $("#qRes").innerHTML = hits.length ? hits.map((h, k) => `<div class="card" style="margin-bottom:8px"><div class="row"><b>${esc(h.project)}</b><span class="hint">${esc(h.page === "note" ? t("Notes") : t("page {n}", { n: h.page }))}</span><span class="sp"></span>${h.cite ? `<button class="b" data-cite="${k}">${esc(t("Copy with source"))}</button>` : ""}</div><div style="margin:6px 0">${hl(h.snippet)}</div>${h.page !== "note" && k < 20 ? `<img alt="" loading="lazy" style="max-width:100%" onerror="this.remove()" src="/api/projects/${encodeURIComponent(h.project)}/hit?n=${h.index}&q=${encodeURIComponent(q)}">` : ""}</div>`).join("") : `<div class="card">${esc(t("No hits. (Only exported projects are searchable.)"))}</div>`;
    $("#qRes").onclick = (e) => { const b = e.target.closest("[data-cite]"); if (b) { const h = hits[Number(b.dataset.cite)]; navigator.clipboard.writeText(`"…${h.snippet.trim()}…" ${h.cite}`).then(() => toast(t("Copied"), "ok")); } };
  };
  $("#qGo").onclick = run; $("#qBox").onkeydown = (e) => { if (e.key === "Enter") run(); };
}

// the shelf: every book with its cover; series, tags and whether it has been read
const STATUS = () => [["", t("Not set")], ["unread", t("To read")], ["reading", t("Reading")], ["read", t("Finished")]];
async function paintShelf() {
  const box = $("#shelf"); if (!box) return;
  const all = await api("projects").catch(() => []);
  const books = groupBooks(all).map((items) => ({ ...items[0], _items: items }));             // the scans of one book are one entry
  if (!books.length) { box.innerHTML = ""; return; }
  box.innerHTML = `<div class="row" style="margin-bottom:10px"><input id="shFind" type="search" size="30" placeholder="${esc(t("Title, author, series or tag"))}">
      <select id="shStatus"><option value="all">${esc(t("Everything"))}</option>${STATUS().slice(1).map(([id, label]) => `<option value="${id}">${esc(label)}</option>`).join("")}</select><a class="b" target="_blank" href="/api/labels">${esc(t("Print shelf labels"))}</a></div>
    <div class="shelf"></div>`;
  const draw = () => {
    const q = $("#shFind").value.trim().toLowerCase(), st = $("#shStatus").value;
    const shown = books.filter((b) => (st === "all" || b.status === st) && (!q || [b.title, b.name, b.author, b.series, b.keywords].join(" ").toLowerCase().includes(q)))
      .sort((a, b) => (a.series || a.title || a.name).localeCompare(b.series || b.title || b.name) || (a.title || "").localeCompare(b.title || ""));
    box.querySelector(".shelf").replaceChildren(...shown.map((b) => {
      const card = el(`<figure class="book" data-proj="${esc(b.name)}" tabindex="0" role="button">${coverImg(b, 300) || '<div class="nocover"></div>'}
        <figcaption><b>${esc(b.title || niceName(b.name))}</b><span class="hint">${esc([b.author, b.year].filter(Boolean).join(", "))}</span>${b.series ? `<span class="hint">${esc(b.series)}</span>` : ""}${b.size_mb ? `<span class="hint sz" title="${esc(t("Space on the disk"))}">${fmtMB(b.size_mb)}</span>` : ""}
        <select aria-label="${esc(t("Reading status"))}">${STATUS().map(([id, label]) => `<option value="${id}" ${id === b.status ? "selected" : ""}>${esc(label)}</option>`).join("")}</select>
        <span class="row" style="gap:6px"><button class="b" data-a="edit">${esc(t("Series and tags"))}</button>${b._items.length > 1 ? "" : `<button class="b ic sm" data-a="bin" title="${esc(t("Put into the bin"))}" aria-label="${esc(t("Put into the bin"))}">${ico("trash")}</button>`}</span>
        ${b._items.length > 1 ? `<span class="chips" role="group" aria-label="${esc(t("Scans of this book"))}">${b._items.map((q) => `<button class="b sm" data-open="${esc(q.name)}" title="${esc(t("{n} pages", { n: q.pages }))}">${esc(q._label)}</button>`).join("")}</span>` : ""}</figcaption></figure>`);
      card.querySelectorAll("[data-open]").forEach((x) => (x.onclick = async () => { setProject(x.dataset.open); await refreshInfo(); go("pages"); }));
      const save = (metadata) => api(`projects/${encodeURIComponent(b.name)}`, "PATCH", { metadata });
      card.querySelector("select").onchange = async (e) => { b.status = e.target.value; await save({ status: b.status }); };
      const bin = card.querySelector("[data-a=bin]"); if (bin) bin.onclick = async () => { if (await binBook(b.name, b.title)) paintShelf(); };
      card.querySelector("[data-a=edit]").onclick = async () => {
        const series = prompt(t("Series"), b.series); if (series === null) return;
        const tags = prompt(t("Tags, separated by commas"), b.keywords); if (tags === null) return;
        b.series = series.trim(); b.keywords = tags.trim(); await save({ series: b.series, keywords: b.keywords }); draw();
      };
      card.querySelector("img, .nocover").onclick = async () => { setProject(b.name); await refreshInfo(); go("read"); };
      return card;
    }));
  };
  $("#shFind").oninput = draw; $("#shStatus").onchange = draw; draw();
}
/** Only on this button does the ISBN leave the computer: the library's answer is offered beside what the book says. */
function askLibrary(v) {
  const isbn = v.querySelector('[data-md="isbn"]'), save = v.querySelector("#mdSave");
  if (!isbn || $("#bibAsk")) return;
  save.insertAdjacentHTML("afterend", `<button type="button" class="b" id="bibAsk" title="${esc(t("Sends only the ISBN to the German National Library"))}">${esc(t("Look up ISBN online"))}</button><div id="bibGot" style="width:100%"></div>`);
  $("#bibAsk").onclick = async () => {
    if (!isbn.value.trim()) return toast(t("Enter or take over an ISBN first"), "bad");
    const book = S.project;
    const r = await api(P("bibliography/online"), "POST", { isbn: isbn.value }).catch(() => null);
    if (!r || book !== S.project || !$("#bibGot")) return;
    const hits = Object.entries(r.found);
    $("#bibGot").innerHTML = hits.length ? hits.map(([k, val]) => `<div class="row"><span class="hint">${esc(r.source)} · ${esc(t(k))}</span><button type="button" class="b" data-k="${k}">${esc(t("Use:"))} ${esc(val)}</button></div>`).join("")
      : `<div class="hint">${esc(t("The library does not know this ISBN"))}</div>`;
    $("#bibGot").querySelectorAll("[data-k]").forEach((b) => (b.onclick = async () => {
      const k = b.dataset.k, val = r.found[k];
      await api(P(), "PATCH", { metadata: { [k]: val } }); v.querySelector(`[data-md="${k}"]`).value = val; b.disabled = true; toast(t("Saved"), "ok");
    }));
  };
}

// QR codes of the book: a list; a click asks first whether to go there. Only a further click asks the page itself (once), only then a request leaves.
async function paintLinks() {
  const box = $("#qrBox"); if (!box) return;
  const d = await api(P("links")).catch(() => ({ links: [] }));
  $("#qrWrap").classList.toggle("hidden", !d.links.length);
  if (!d.links.length) return;
  box.innerHTML = `<table>${d.links.map((l, i) => `<tr><td class="hint">${esc(t("page {n}", { n: l.page }))}</td><td><a href="#" data-qr="${i}">${esc(l.text)}</a></td><td class="hint">${l.check ? esc(l.check.status + (l.check.title ? " · " + l.check.title : "")) : ""}</td></tr>`).join("")}</table>
    <p class="hint">${esc(t("The program has not visited any of these addresses. A click asks you first."))}</p>`;
  box.querySelectorAll("[data-qr]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); askLink(d.links[Number(a.dataset.qr)], paintLinks); }));
}
function askLink(l, done) {
  const text = l.text.trim();
  const host = l.web ? (() => { try { return new URL(text).hostname; } catch { return ""; } })() : "";
  const safeHref = /^(https?:|mailto:|tel:)/i.test(text) ? text : "";
  openModal(`<div class="ask" role="alertdialog" aria-labelledby="qlT"><h3 id="qlT" style="margin-top:0">${esc(safeHref ? t("Go to this address?") : t("QR code"))}</h3>
    <p style="word-break:break-all"><b>${esc(text)}</b></p>
    ${host ? `<p class="hint">${esc(t("The address belongs to the book, not to jbs. You would leave to {host}.", { host }))}</p>` : ""}
    <div id="qlInfo" class="hint" style="min-height:1.4em"></div>
    <div class="row" style="justify-content:flex-end;gap:8px;flex-wrap:wrap"><button class="b" id="qlNo">${esc(t("Cancel"))}</button>
      ${l.web ? `<button class="b" id="qlInfoBtn" title="${esc(t("jbs asks the page once: is it there, and what is it called? Only an ordinary request goes out, nothing of the book."))}">${esc(t("Info about the page"))}</button>` : ""}
      ${safeHref ? `<a class="b pri" id="qlGo" data-noask="1" href="${esc(safeHref)}" target="_blank" rel="noopener noreferrer">${esc(t("Open in a new tab"))}</a>` : `<button class="b" id="qlCopy">${esc(t("Copy"))}</button>`}</div></div>`);
  $("#qlNo").onclick = () => { closeModal(); done && done(); };
  if ($("#qlGo")) $("#qlGo").onclick = () => setTimeout(() => closeModal(), 50);
  if ($("#qlCopy")) $("#qlCopy").onclick = () => { navigator.clipboard && navigator.clipboard.writeText(text); toast(t("Copied"), "ok"); };
  if ($("#qlInfoBtn")) $("#qlInfoBtn").onclick = async () => {
    const b = $("#qlInfoBtn"); b.disabled = true; $("#qlInfo").textContent = t("Asking the page …");
    try {
      const r = await api(P("links/check"), "POST", { address: text }); const c = (r.links.find((x) => x.text.trim() === text) || {}).check || {};
      const word = c.status === "200" ? t("The page is there") : c.status === "refused" ? t("Not asked: it lies in your own network") : c.status === "no answer" ? t("No answer") : t("Answer {code}", { code: c.status });
      $("#qlInfo").textContent = word + (c.title && c.status !== "refused" ? " · " + c.title : "") + (c.at ? " · " + c.at : "");
    } catch (e) { $("#qlInfo").textContent = tsrv(e.message); b.disabled = false; }
  };
}
