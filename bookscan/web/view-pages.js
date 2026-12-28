"use strict";
// View: page overview and the page dialog.
// ---------------------------------------------------------------- pages
/** Three kinds of page number: printed and read, counted from the neighbours (none on the page), or none at all. */
const OUTER = () => ({ front: t("Front cover"), back: t("Back cover"), spine: t("Spine"), flap_front: t("Front flap"), flap_back: t("Back flap"), foldout: t("Fold-out") });
/** Where a finding is: "Page 12", or the part of the cover in the language of the interface (the book itself keeps the English word). */
const pageName = (label) => ({ Cover: t("Front cover"), Back: t("Back cover"), Spine: t("Spine") })[label] || t("Page {n}", { n: label });
/**
 * The printed page number of a page as a badge on its picture, coloured by how sure the book is:
 * blue = read from the print, blue with a ring = set by hand, yellow = counted from the pages around it (? = a guess), grey = none.
 */
const HAND_NOTE = 0.003;                      // from this share of the page on, "a hand or clamp at the edge was removed" is said
/** A small note on the picture: what the raw picture shows at the edge is gone from the page. */
const handNote = (p) => (p.hand >= HAND_NOTE ? `<span class="hn" title="${esc(t("A hand at the edge was removed from this page. The raw picture still shows it."))}">${esc(t("hand removed"))}</span>` : "");
function labelBadge(p, tiny = false) {
  const hand = p.overrides && p.overrides.label, label = hand || p.label, conf = p.label_conf;
  let cls, text, why;
  if (p.outer) { cls = "none"; text = OUTER()[p.outer]; why = t("Not a numbered page"); }
  else if (!label) { cls = "none"; text = "-"; why = t("No page number found"); }
  else if (hand) { cls = "hand"; text = label; why = t("Page number set by hand"); }
  else if (!/^\d+$/.test(label)) { cls = "sure"; text = label; why = t("Printed page number"); }
  else if (conf == null || conf >= 0.95) { cls = "sure"; text = label; why = t("Printed page number"); }
  else if (conf >= 0.6) { cls = "counted"; text = label; why = t("Not printed on the page: counted from the pages around it"); }
  else { cls = "guess"; text = label + "?"; why = t("A guess: counted from the pages around it, not read"); }
  return `<span class="lb ${cls}${tiny ? " tiny" : ""}" title="${esc(why)}">${esc(text)}</span>`;
}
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
  v.innerHTML = `<div class="row stickytools"><h2 style="margin:0">${esc(t("Pages ({n})", { n: pages.length }))}</h2><span class="sp"></span>
    <button class="b ${S.selecting ? "pri" : ""}" id="selBtn" title="${esc(t("Select pages to stitch several captures of a map/poster into one image"))}">${esc(t("Select"))}</button>
    <button class="b" id="riskBtn" title="${esc(t("Only the pages where something was done or may be wrong, raw picture beside the result"))}">${esc(t("Check risky pages"))} (${riskyPages(pages, issues).length})</button>
    <button class="b" id="repairBtn" title="${esc(t("Doubles, page numbers and order: what would be changed, and what is sure"))}">${esc(t("Check and repair"))}</button>
    <button class="b" id="sortBtn" title="${esc(t("Puts the pages into the order of their printed page numbers; nothing is processed again"))}">${esc(t("Sort by page numbers"))}</button>
    <button class="b" id="signBtn" title="${esc(t("Writes down who checked the book, when, and what is still open"))}">${esc(t("Sign off"))} (${pages.filter((p) => p.overrides.mark === "keep").length}/${pages.length})</button>
    <button class="b pri" id="stitchBtn" ${S.selecting ? "" : 'style="display:none"'}>${esc(t("Stitch into one image"))} (<span id="selN">0</span>)</button>
    <div class="seg" id="fltSeg"><button data-f="all" class="on">${esc(t("All"))}</button><button data-f="bad">${esc(t("Flagged"))} (${Object.keys(sev).length})</button><button data-f="retake">${esc(t("Retake"))} (${pages.filter((p) => p.overrides.mark === "retake").length})</button></div>
    <label style="flex-direction:row;align-items:center;gap:6px">${esc(t("Find in this book"))}<input id="findQ" size="18" placeholder="${esc(t("word or phrase"))}"></label>
    <label style="flex-direction:row;align-items:center;gap:6px">${esc(t("Go to position"))}<input id="goPg" type="number" min="1" max="${pages.length}" style="width:80px"></label>
    <div class="seg" id="sizeSeg" role="group" aria-label="${esc(t("Size of the pictures"))}">${[["s", "S", t("Small: many per row")], ["m", "M", t("Medium")], ["l", "L", t("Large: few per row")]].map(([id, l, tip]) => `<button data-sz="${id}" title="${esc(tip)}" class="${(localStorage.getItem("pgSize") || "m") === id ? "on" : ""}">${l}</button>`).join("")}</div>
    <div class="seg" id="imgSeg"><button data-k="thumb" class="on">${esc(t("Raw image"))}</button><button data-k="page">${esc(t("Page"))}</button></div></div>
    <div id="findRes"></div>
    <div class="hint" style="margin-top:6px"><span id="rawHint"></span>${esc(t("Tip: drag a page onto another one to move it."))}</div><div class="hint legend"><span class="lb inline sure">12</span> ${esc(t("read from the print"))} <span class="lb inline hand">12</span> ${esc(t("set by hand"))} <span class="lb inline counted">12</span> ${esc(t("counted from the neighbours"))} <span class="lb inline guess">12?</span> ${esc(t("a guess"))} <span class="lb inline none">-</span> ${esc(t("none"))} · #12 ${esc(t("place in the book"))}</div>
    <div class="grid pages" id="pgrid" data-size="${localStorage.getItem("pgSize") || "m"}" style="margin-top:10px"></div>`;
  fitPane($("#pgrid"));
  $("#riskBtn").onclick = () => reviewRisks(riskyPages(pages, issues), issues, 0);
  $("#repairBtn").onclick = openRepair;
  $("#sortBtn").onclick = async () => {
    try {
      const r = await api(P("pages/sort"), "POST", { apply: false });
      if (!r.enough) return toast(t("Too few page numbers are known to sort by them; export first"), "warn");
      if (!r.moved) return toast(t("The pages are already in the order of their page numbers"), "ok");
      if (!confirm(t("{n} captures move to the place of their page number. Sort now?", { n: r.moved }))) return;
      await api(P("pages/sort"), "POST", { apply: true }); viewPages();
    } catch (e) { toast(tsrv(e.message), "bad"); }
  };
  $("#signBtn").onclick = async () => {
    const name = prompt(t("Your name for the sign-off"), localStorage.getItem("signName") || ""); if (!name || !name.trim()) return;
    localStorage.setItem("signName", name.trim());
    try { const r = await api(P("acceptance"), "POST", { name }); toast(t("Saved") + ": " + r.file, "ok"); } catch (e) { toast(tsrv(e.message), "bad"); }
  };
  $("#findQ").onkeydown = async (e) => {
    if (e.key !== "Enter") return;
    const q = e.target.value.trim(); S.hl = q.length >= 2 ? q : null;
    if (!S.hl) { $("#findRes").innerHTML = ""; return; }
    const rows = await api(P("find") + "?q=" + encodeURIComponent(q)).catch(() => []);
    $("#findRes").innerHTML = `<div class="card" style="margin-top:10px">${rows.length ? `<div class="hint">${esc(t("{n} pages contain it", { n: rows.length }))}</div><div class="row" style="gap:6px;margin-top:6px">${rows.slice(0, 80).map((r) => `<button class="b" data-fp="${r.pos}">${esc(t("Page {n}", { n: r.pos }))}${r.label ? " (" + esc(r.label) + ")" : ""}${r.count ? " ×" + r.count : ""}${r.tables ? " · " + esc(t("Tables")) : ""}${r.formulas ? " · " + esc(t("Formulas")) : ""}</button>`).join("")}</div>` : esc(t("Nothing found (the text comes from the last export with OCR)."))}</div>`;
    $("#findRes").querySelectorAll("[data-fp]").forEach((b) => (b.onclick = () => { const pg = S.pages[Number(b.dataset.fp) - 1]; if (pg) pageDetail(pg, "render"); }));
  };
  let kind = "thumb", flt = "all";
  const updSel = () => { $("#selN").textContent = S.sel.size; $("#stitchBtn").disabled = S.sel.size < 2; };
  const CHUNK = 150; let rendered = 0, io = null;      // long books: cards are added in blocks while scrolling
  const rawHint = () => { $("#rawHint").textContent = kind === "thumb" ? t("Raw image: as photographed. Hands, clamps and the mat at the edge are removed in the page.") + " " : ""; };
  /** Redraw the grid but stay where you were: the page that was at the top of the screen is at the top again (raw image or page, same place). */
  const keepPlace = (redraw) => {
    const top = 70, cards = [...document.querySelectorAll("#pgrid .pg")];
    const at = cards.find((c) => c.getBoundingClientRect().bottom > top);
    const pos = at && at.dataset.pos, offset = at ? at.getBoundingClientRect().top : 0;
    redraw();
    const back = () => { const c = pos && document.querySelector(`#pgrid .pg[data-pos="${pos}"]`); if (c) scrollBy(0, c.getBoundingClientRect().top - offset); };
    back(); requestAnimationFrame(back); setTimeout(back, 350);          // the pictures load and change the heights a little
  };
  const draw = (upto = CHUNK) => {
    rawHint();
    const g = $("#pgrid"); g.innerHTML = ""; rendered = 0;
    S.shown = pages.filter((p) => flt === "all" || (flt === "retake" ? p.overrides.mark === "retake" : sev[p.pos]));
    more(upto);
  };
  const more = (upto) => {
    const g = $("#pgrid"); if (io) io.disconnect(); g.querySelectorAll(".sentinel").forEach((x) => x.remove());
    S.shown.slice(rendered, upto).forEach((p) => {
      const src = kind === "thumb" ? `/api/${P("images/thumb/" + p.key)}` : `/api/${P("images/page/" + p.key)}?w=${{ s: 240, m: 320, l: 520 }[$("#pgrid").dataset.size] || 320}`;
      const mark = p.overrides.mark === "retake" ? t("retake") : p.overrides.mark === "keep" ? t("keep") : p.overrides.stitch || p.overrides.stitch_into ? t("stitched") : p.mode === "fullbleed" ? t("full page") : p.mode === "spread" ? t("double") : "";
      const c = el(`<div class="pg ${S.sel.has(p.pos) ? "sel" : ""}" data-scan="${p.scan}" data-pos="${p.pos}" draggable="${S.selecting ? "false" : "true"}"><div class="imgw"><img loading="lazy" decoding="async" src="${src}" onerror="this.style.opacity=.2">${handNote(p)}${labelBadge(p)}</div><div class="t"><span class="pos" title="${esc(t("Position in this book (not the printed number)"))} - ${esc(t("capture {n}", { n: p.scan }))}">#${p.pos}</span><span style="color:var(--dim)">${esc(p.part === "L" ? t("left") : p.part === "R" ? t("right") : p.part)}${p.type && p.type !== "text" ? " · " + esc(PAGE_TYPES()[p.type] || p.type) : ""} ${mark}</span></div>${sev[p.pos] ? `<span class="dot ${sev[p.pos]}"></span>` : ""}</div>`);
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
  $("#sizeSeg").onclick = (e) => {                      // more or fewer pictures per row
    const b = e.target.closest("button"); if (!b) return;
    keepPlace(() => {
      localStorage.setItem("pgSize", b.dataset.sz); $("#pgrid").dataset.size = b.dataset.sz;
      document.querySelectorAll("#sizeSeg button").forEach((x) => x.classList.toggle("on", x === b));
      if (kind !== "thumb") draw(rendered);                  // the page pictures come in a size to fit
    });
  };
  $("#imgSeg").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; kind = b.dataset.k; document.querySelectorAll("#imgSeg button").forEach((x) => x.classList.toggle("on", x === b)); keepPlace(() => draw(Math.max(rendered, CHUNK))); };
  $("#fltSeg").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; flt = b.dataset.f; document.querySelectorAll("#fltSeg button").forEach((x) => x.classList.toggle("on", x === b)); draw(); };
  $("#goPg").onchange = () => {
    const n = Number($("#goPg").value); if (!n || n < 1) return;
    flt = "all"; document.querySelectorAll("#fltSeg button").forEach((x) => x.classList.toggle("on", x.dataset.f === "all")); draw(n + CHUNK);
    const at = [...$("#pgrid").children].find((c) => c.querySelector && Number(c.dataset && c.dataset.pos) === n);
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
const PAGE_TYPES = () => ({ auto: t("automatic"), text: t("Text"), mixed: t("Text and picture"), image: t("Picture page"), chapter: t("Start of a chapter"), blank: t("Blank page"), toc: t("Table of contents") });
const MODE_LABELS = () => ({ flap: t("Flap with text"), foldout: t("Fold-out"), spine: t("Book spine"), glossy: t("Glossy page"), cover: t("Book cover"), auto: t("automatic"), normal: t("normal page"), fullbleed: t("Full page / poster"), spread: t("Double page (one image)") });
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
  showHits(p, box.querySelector(".txt"));            // the word searched for stands marked in the text view too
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
  openModal(`<div class="row"><button class="b" id="dPrev">‹</button><button class="b" id="dNext">›</button><h2 style="margin:0">${esc(t("Page {n}", { n: p.pos }))}${p.outer ? " (" + esc(OUTER()[p.outer]) + ")" : p.label ? " " + esc(t("(printed {l})", { l: p.label })) : ""} · ${scanId(p.scan)} ${esc(p.part)}</h2><span class="sp"></span><button class="b pri" id="dEdit">${esc(t("Edit page"))} <kbd>M</kbd></button><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
  <div class="dstrip" id="dStrip"></div>
  <div class="seg" id="dSeg" style="margin:10px 0"><button data-k="page" class="on">${esc(t("Page (dewarped)"))}</button><button data-k="render">${esc(t("Output (color)"))}</button><button data-k="raw">${esc(t("Raw image"))}</button><button data-k="analysis">${esc(t("Analysis"))}</button><button data-k="compare">${esc(t("Compare"))}</button><button data-k="changes">${esc(t("Changes"))}</button><button data-k="regions">${esc(t("Regions"))}</button><button data-k="text">${esc(t("Text"))}</button></div>
  <div id="dView"><img class="big" id="dImg" src="/api/${P("images/page/" + p.key)}?w=1400"></div>
  ${p.hand >= HAND_NOTE ? `<div class="hint">${esc(t("A hand at the edge was removed from this page. The raw picture still shows it."))}</div>` : ""}
  ${iss.length ? `<h3>${esc(t("Findings"))}</h3>${iss.map((i) => { const x = issueText(i); return `<div><span class="sev ${i.severity}"></span> ${esc(x.message)} <span style="color:var(--dim)">${esc(x.action)}</span></div>`; }).join("")}${iss.some((i) => i.code === "duplicate_image" && i.params && i.params.other) ? `<div style="margin-top:8px"><button class="b pri" id="dDup">${esc(t("Compare with the duplicate"))}</button></div>` : ""}` : ""}
  <div id="dShots"></div>
  <h3>${esc(t("Actions"))}</h3><div class="row">
    <label>${esc(t("Printed page number"))}<input id="dLab" value="${esc(p.overrides.label || "")}" size="8" placeholder="${esc(t("auto"))}"></label>
    <label title="${esc(t("normal: text page · full page: full-bleed/poster, no border cleanup · double page: picture across both pages, not split at the gutter"))}">${esc(t("Mode"))}<select id="dMode">${["auto", "normal", "fullbleed", "spread", "glossy", "cover", "spine", "flap", "foldout"].map((m) => `<option value="${m}" ${(p.mode || "auto") === m ? "selected" : ""}>${esc(MODE_LABELS()[m])}</option>`).join("")}</select></label>
    <label>${esc(t("Type"))}<select id="dTyp">${["auto", "text", "mixed", "image", "chapter", "blank", "toc"].map((m) => `<option value="${m}" ${(p.overrides.ptype || "auto") === m ? "selected" : ""}>${esc(PAGE_TYPES()[m])}</option>`).join("")}</select></label>
    <button class="b" id="dSave">${esc(t("Apply"))}</button>
    ${p.outer && !["spine", "foldout"].includes(p.outer) ? `<label>${esc(p.mode === "flap" ? t("Front or back flap") : t("Front or back cover"))}<select id="dSide"><option value="front" ${p.outer.endsWith("front") ? "selected" : ""}>${esc(p.mode === "flap" ? t("Front flap") : t("Front cover"))}</option><option value="back" ${p.outer.endsWith("back") ? "selected" : ""}>${esc(p.mode === "flap" ? t("Back flap") : t("Back cover"))}</option></select></label>` : ""}
    <label>${esc(t("Take mode and type over to"))}<select id="dScope"><option value="following">${esc(t("this and all following pages"))}</option><option value="every_other">${esc(t("every other page from here"))}</option><option value="same_side">${esc(t("the same side from here on"))}</option><option value="all">${esc(t("all pages"))}</option></select></label>
    <button class="b" id="dApplyTo">${esc(t("Apply to these"))}</button>
    <label>${esc(t("Move to position"))}<input id="dMove" size="5"></label><button class="b" id="dMoveGo">${esc(t("Move"))}</button><span class="sp"></span>
    ${headPos ? `<button class="b" id="dUnstitch">${esc(t("Undo stitching"))}</button>` : ""}
    <button class="b" id="dInsert">${esc(t("Insert pages after this"))}</button><button class="b" id="dRedo" title="${esc(t("Forget what was made of this page and make it again from the raw picture: straightening, rendering and text. Nothing else changes."))}">${esc(t("Make this page again"))}</button><button class="b pri" id="dRescan">${esc(t("Rescan"))}</button><button class="b bad ic" id="dDel" title="${esc(t("Delete"))}" aria-label="${esc(t("Delete"))}">${ico("trash")}</button></div>
    <h3>${esc(t("Notes"))}</h3><div id="dNotes"></div>
    <div class="row" style="margin-bottom:6px;gap:6px"><button class="b" id="dMark">${esc(t("Mark an area"))}</button><button class="b" id="dErase" title="${esc(t("Drag over what should not be in the finished page; the raw picture stays"))}">${esc(t("Erase an area"))}</button><button class="b" id="dPicture" title="${esc(t("This area is a picture: it keeps its tones in black and white"))}">${esc(t("Picture area"))}</button><button class="b" id="dCrop" title="${esc(t("Everything outside this area becomes plain paper"))}">${esc(t("Keep only this"))}</button><button class="b" id="dUnerase">${esc(t("Remove the zones"))}</button><button class="b bad" id="dRedact" title="${esc(t("Black, and gone from every export: picture and text"))}">${esc(t("Black out"))}</button><button class="b" id="dUnredact">${esc(t("Remove blackouts"))}</button><span class="hint">${esc(t("Drag over the output picture; the text below goes with the marking."))}</span></div>
    <div class="row" style="gap:6px;align-items:flex-start"><textarea id="dNoteQ" rows="2" placeholder="${esc(t("Quote from the page (optional)"))}" style="flex:1"></textarea><textarea id="dNoteT" rows="2" placeholder="${esc(t("Your note"))}" style="flex:1"></textarea><button class="b pri" id="dNoteAdd">${esc(t("Add note"))}</button></div>
    <div class="row" style="margin-top:8px"><label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="dDoc" ${p.overrides.doc_start ? "checked" : ""}> ${esc(t("A new document begins with this page"))}</label></div>
    <div class="row" style="margin-top:8px;gap:6px"><span class="hint">${esc(t("Sort"))}:</span><button class="b" data-mk="keep">${esc(t("Keep"))} (P)</button><button class="b" data-mk="retake">${esc(t("Retake"))} (X)</button><button class="b" data-mk="none">${esc(t("Clear"))} (U)</button>
      <span class="hint">${p.overrides.mark === "retake" ? esc(t("marked: retake")) : p.overrides.mark === "keep" ? esc(t("marked: keep")) : ""}</span></div>`);
  $("#dEdit").onclick = () => { closeModal(); openEditor(p); };
  paintShots(p);
  if ($("#dDup")) $("#dDup").onclick = () => duplicateCompare(p, iss.find((i) => i.code === "duplicate_image").params.other);
  if ($("#dSide")) $("#dSide").onchange = async () => { await api(P(`pages/${p.pos}/side`), "POST", { value: $("#dSide").value }); closeModal(); toast(t("Saved"), "ok"); if (S.view === "pages") viewPages(); };
  document.querySelectorAll("#modalBody [data-mk]").forEach((b) => (b.onclick = () => markPage(p, b.dataset.mk)));
  $("#dDoc").onchange = async () => { await api(P(`pages/${p.pos}/docstart`), "POST", { value: $("#dDoc").checked }); p.overrides.doc_start = $("#dDoc").checked; toast(t("Saved - takes effect on the next export"), "ok"); };
  const paintNotes = async () => {
    const all = await api(P("notes")).catch(() => []); const mine = all.filter((n) => n.key === p.key);
    $("#dNotes").innerHTML = mine.map((n) => `<div class="card" style="margin-bottom:6px">${n.quote ? `<i>“${esc(n.quote)}”</i><br>` : ""}${esc(n.text || t("marked area"))} <span class="hint">${esc(n.time)}</span> <button class="b ic sm" data-nd="${n.id}" title="${esc(t("Delete"))}" aria-label="${esc(t("Delete"))}">${ico("trash")}</button></div>`).join("");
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
  const zone = async (kind, rect) => { await api(P(`pages/${p.pos}/${kind}`), "POST", { rect }); };
  const saved = () => toast(t("Saved - the next processing or export applies it"), "ok");
  [["#dErase", "erase"], ["#dPicture", "picture"], ["#dCrop", "crop"]].forEach(([id, kind]) => ($(id).onclick = () => {
    const out = document.querySelector('#dSeg [data-k="render"]'); if (!out.classList.contains("on")) out.click();
    markArea(async (rect) => { await zone(kind, rect); saved(); });
  }));
  // drawn on the dewarped page: it is blacked out there, so that pictures and text of every export are made without it
  const remake = () => api(P("jobs"), "POST", { kind: "process" }).catch(() => {});
  $("#dRedact").onclick = () => {
    const flat = document.querySelector('#dSeg [data-k="page"]'); if (!flat.classList.contains("on")) flat.click();
    markArea(async (rect) => { await zone("redact", rect); remake(); toast(t("Blacked out - export again: earlier export files are replaced; the raw picture stays in the project"), "ok"); });
  };
  if ((p.overrides.redact || []).length) $("#dUnredact").insertAdjacentHTML("afterend", `<button class="b bad" id="dBurn">${esc(t("Black out for good …"))}</button>`);
  if ($("#dBurn")) $("#dBurn").onclick = () => finalBurn(p.pos);
  $("#dUnredact").onclick = async () => { await zone("redact", null); remake(); saved(); };
  $("#dUnerase").onclick = async () => { for (const kind of ["erase", "picture", "crop"]) await zone(kind, null); saved(); };
  $("#dNoteAdd").onclick = async () => {
    const text = $("#dNoteT").value.trim(); if (!text) return toast(t("Write a note first"), "bad");
    await api(P("notes"), "POST", { key: p.key, text, quote: $("#dNoteQ").value.trim() });
    $("#dNoteT").value = ""; $("#dNoteQ").value = ""; paintNotes(); toast(t("Note saved - it goes into the next export (notes and cards)"), "ok");
  };
  const nav = (d) => { const list = S.shown && S.shown.length ? S.shown : S.pages; const k = list.findIndex((x) => x.pos === p.pos) + d; if (list[k]) pageDetail(list[k], S.hl ? "render" : undefined); };
  $("#dPrev").onclick = () => nav(-1); $("#dNext").onclick = () => nav(1);
  paintStrip(p);
  api(P("scans/pairs") + "?key=" + encodeURIComponent(p.key)).then((pairs) => {      // the same page in another scan of the book: a view beside it
    if (!pairs || !pairs.length || !$("#dSeg")) return;
    $("#dSeg").insertAdjacentHTML("beforeend", `<button data-k="scans">${esc(t("Scans side by side"))}</button>`);
    $("#dSeg").dataset.pairs = JSON.stringify(pairs);
  }).catch(() => {});
  $("#dSeg").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    document.querySelectorAll("#dSeg button").forEach((x) => x.classList.toggle("on", x === b));
    const k = b.dataset.k;
    if (k === "compare") return compareView(p);
    if (k === "scans") return scansView(p, JSON.parse($("#dSeg").dataset.pairs || "[]"));
    if (k === "text") return textView(p);
    if (k === "regions") return regionsView(p);
    const id = k === "raw" || k === "analysis" ? p.scan : p.key;
    $("#dView").innerHTML = `<img class="big" id="dImg" src="/api/${P("images/" + k + "/" + id)}?w=1400">`;
    if (k === "changes") {
      $("#dView").insertAdjacentHTML("beforeend", `<div class="hint">${esc(t("Tinted: what was filled in by imitating the paper. Everything else is the camera picture."))}</div>`);
      $("#dImg").onerror = () => { $("#dView").innerHTML = `<div class="hint">${esc(t("Process the page again to see what was changed."))}</div>`; };
    }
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
  $("#dInsert").onclick = () => { closeModal(); S.place = "after"; go("scan"); setTimeout(() => { $("#placeN").value = p.pos; paintScan(); toast(t("New pages go after position {n}: start the scan", { n: p.pos })); }, 80); };
  $("#dRedo").onclick = async () => { $("#dRedo").disabled = true; try { await api(P("jobs"), "POST", { kind: "process", redo: { pages: String(p.pos), from: "geometry" } }); toast(t("The page is made again"), "ok"); } catch (e) { toast(tsrv(e.message), "bad"); } $("#dRedo").disabled = false; };
  $("#dRescan").onclick = () => { closeModal(); S.place = "replace"; go("scan"); setTimeout(() => { $("#placeN").value = p.pos; paintScan(); toast(t("Replacing page {n}: start the scan", { n: p.pos })); }, 80); };
  if (headPos) $("#dUnstitch").onclick = async () => { await api(P(`pages/${headPos}/stitch`), "POST", { clear: true }); toast(t("Stitching undone"), "ok"); closeModal(); viewPages(); };
}
/** The neighbours of the open page as small pictures; the open one is marked, a click goes there. */
function paintStrip(p) {
  const at = S.pages.findIndex((x) => x.pos === p.pos), from = Math.max(0, Math.min(at - 4, S.pages.length - 9));
  const box = $("#dStrip");
  box.replaceChildren(...S.pages.slice(from, from + 9).map((x) => {
    const b = el(`<button type="button" class="${x.pos === p.pos ? "on" : ""}" title="${esc(t("Page {n}", { n: x.pos }))}"${x.pos === p.pos ? ' aria-current="true"' : ""}><img loading="lazy" alt="" src="/api/${P("images/thumb/" + x.key)}">${labelBadge(x, true)}<small>#${x.pos}</small></button>`);
    b.onclick = () => pageDetail(x, S.hl ? "render" : undefined);
    return b;
  }));
}
// The found word on the page picture: boxes in shares of the page, laid over the output picture
async function showHits(p, into) {
  if (!S.hl) return;
  const r = await api(P("hits") + "?key=" + encodeURIComponent(p.key) + "&q=" + encodeURIComponent(S.hl)).catch(() => ({ boxes: [] }));
  const v = into || $("#dView"); if (!v || !r.boxes.length) return;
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
/** This page and the same page of the other scans of the book side by side (what is hidden or blurred in one is often clear in the other). */
function scansView(p, pairs) {
  const known = (S.info && S.info.scans) || [];
  const name = (n) => { const i = known.findIndex((m) => m.name === n); return i < 0 ? n : scanLabel(known[i].label, i + 1); };
  const pic = (project, key, label) => `<figure class="scanpane"><img class="big" src="/api/projects/${encodeURIComponent(project)}/images/page/${encodeURIComponent(key)}?w=900" alt=""><figcaption class="hint">${esc(label)}</figcaption></figure>`;
  $("#dView").innerHTML = `<div class="hint">${esc(t("The same page in the other scans of this book."))}</div><div class="scanrow">${pic(S.project, p.key, name(S.project))}${pairs.map((x) => pic(x.name, x.key, name(x.name))).join("")}</div>`;
}
function compareView(p) {
  // the same page in the same geometry twice: without the paper clean-up below, with the chosen level above; the line moves over matching places
  const cur = (S.info && S.info.settings && S.info.settings.paper_clean) || "light";
  let level = cur === "off" ? "light" : cur;
  const img = (lv, cls, id) => `<img class="big ${cls}" id="${id}" src="/api/${P("images/paper/" + p.key)}?level=${lv}&w=1400">`;
  const names = { light: t("Gentle"), normal: t("Normal"), strong: t("Strong") };
  $("#dView").innerHTML = `<div class="seg" id="cmpLv" style="margin-bottom:8px">${Object.keys(names).map((k) => `<button data-k="${k}"${k === level ? ' class="on"' : ""}>${esc(names[k])}</button>`).join("")}</div>
    <div class="cmp">${img("off", "", "cmpBase")}${img(level, "top", "cmpTop")}</div>
    <input type="range" min="0" max="100" value="50" id="cmpR" style="width:100%;margin-top:8px"><div class="row hint"><span>${esc(t("Paper clean-up"))}: ${esc(t("Off"))}</span><span class="sp"></span><span id="cmpName">${esc(t("Paper clean-up"))}: ${esc(names[level])}</span></div>`;
  const upd = () => { $("#cmpTop").style.clipPath = `inset(0 0 0 ${$("#cmpR").value}%)`; };
  $("#cmpR").oninput = upd; upd();
  $("#cmpLv").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    level = b.dataset.k;
    document.querySelectorAll("#cmpLv button").forEach((x) => x.classList.toggle("on", x === b));
    $("#cmpTop").src = `/api/${P("images/paper/" + p.key)}?level=${level}&w=1400`; $("#cmpName").textContent = `${t("Paper clean-up")}: ${names[level]}`;
  };
}
window.closeModal = closeModal; window.go = go; window.banner = banner;

// the few pages worth a second look: print gone, much filled in or cut, or the split doubtful - raw picture beside the result
const RISKY = new Set(["print_removed", "large_removal", "object_on_text", "cropped", "gutter_wrong", "maybe_cover", "gutter_tight", "text_lost_at_fold", "few_lines", "size_deviates", "hand_in_picture", "no_page"]);
/** Worst first: errors before warnings, lost print before everything; pages already ticked off are left out. */
const riskyPages = (pages, issues) => {
  const weight = new Map();
  issues.filter((i) => RISKY.has(i.code) && !isDone(i)).forEach((i) => {
    const w = i.code === "print_removed" ? 3 : i.severity === "error" ? 2 : 1;
    weight.set(i.pos, Math.max(weight.get(i.pos) || 0, w));
  });
  return pages.filter((p) => weight.has(p.pos) && !p.overrides.mark).sort((a, b) => weight.get(b.pos) - weight.get(a.pos) || a.pos - b.pos);
};
function reviewRisks(list, issues, at) {
  const p = list[at];
  if (!p) { closeModal(); toast(t("All risky pages are checked"), "ok"); return viewPages(); }
  const why = issues.filter((i) => i.pos === p.pos && RISKY.has(i.code)).map((i) => `<div><span class="sev ${i.severity}"></span> ${esc(issueText(i).message)}</div>`).join("");
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Page {n}", { n: p.pos }))} <span class="hint">${at + 1}/${list.length}</span></h2><span class="sp"></span><button class="x" id="rkClose" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>${why}
    <div class="pair"><figure><img alt="" src="/api/${P("images/raw/" + p.scan)}?w=1200"><figcaption>${esc(t("Raw image"))}</figcaption></figure>
      <figure><img alt="" src="/api/${P("images/page/" + p.key)}?w=900"><figcaption>${esc(t("Result"))}</figcaption></figure></div>
    <div class="row"><button class="b pri" id="rkOk">${esc(t("Fine"))} <kbd>J</kbd></button><button class="b" id="rkRetake">${esc(t("Retake"))} <kbd>N</kbd></button><button class="b" id="rkSkip">${esc(t("Skip"))}</button></div>`);
  const judge = async (value) => { await api(P(`pages/${p.pos}/mark`), "POST", { value }); reviewRisks(list, issues, at + 1); };
  $("#rkOk").onclick = () => judge("keep"); $("#rkRetake").onclick = () => judge("retake"); $("#rkSkip").onclick = () => reviewRisks(list, issues, at + 1);
  $("#rkClose").onclick = () => { closeModal(); viewPages(); };
}
document.addEventListener("keydown", (e) => {
  if (!$("#rkOk") || $("#modal").classList.contains("hidden") || e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k === "j" || k === "y") $("#rkOk").click(); else if (k === "n") $("#rkRetake").click(); else return;
  e.preventDefault(); e.stopImmediatePropagation();
}, true);

// the parts of a page as the text is put together from them: paragraphs with their reading order, heads, footnotes
async function regionsView(p) {
  const view = $("#dView");
  const d = await api(P(`text/${p.pos}/regions`)).catch(() => null);
  if (!d || !d.ready) { view.innerHTML = `<div class="hint">${esc(t("This page has no recognised text yet (export with OCR first)."))}</div>`; return; }
  const body = d.regions.filter((r) => r.kind === "body").length;
  let order = d.order.length ? d.order.filter((i) => i < body) : [...Array(body).keys()], picking = null;
  const names = { running: t("Head or foot line"), footnote: t("Footnote") };
  const draw = () => {
    const nr = (r) => (r.kind !== "body" ? names[r.kind] : String((picking || order).indexOf(r.n) + 1 || "?"));
    view.innerHTML = `<div class="row" style="margin-bottom:6px"><button class="b" id="rgSet">${esc(picking ? t("Click the paragraphs in reading order") : t("Set the reading order"))}</button>${d.order.length ? `<button class="b" id="rgReset">${esc(t("Back to the recognised one"))}</button>` : ""}</div>
      <div class="regions"><img class="big" alt="" src="/api/${P("images/page/" + p.key)}?w=1400">${d.regions.map((r) => `<i class="rg ${r.kind}" data-n="${r.n ?? ""}" title="${esc(r.text)}" style="left:${r.box[0] * 100}%;top:${r.box[1] * 100}%;width:${(r.box[2] - r.box[0]) * 100}%;height:${(r.box[3] - r.box[1]) * 100}%"><b>${esc(nr(r))}</b></i>`).join("")}</div>`;
    $("#rgSet").onclick = () => { picking = picking ? null : []; draw(); };
    if ($("#rgReset")) $("#rgReset").onclick = async () => { await api(P(`pages/${p.pos}/order`), "POST", { order: [] }); regionsView(p); };
    view.querySelectorAll(".rg.body").forEach((box) => (box.onclick = async () => {
      const n = Number(box.dataset.n);
      if (!picking || picking.includes(n)) return;
      picking.push(n);
      if (picking.length === body) { order = picking; picking = null; await api(P(`pages/${p.pos}/order`), "POST", { order }); toast(t("Saved - the next processing or export applies it"), "ok"); return regionsView(p); }
      draw();
    }));
  };
  draw();
}
/** The second and third best picture of a burst: look, and take one instead. */
async function paintShots(p) {
  const names = await api(P(`pages/${p.pos}/shots`)).catch(() => []), box = $("#dShots");
  if (!box || !names.length) return;
  box.innerHTML = `<h3>${esc(t("Other shots of this capture"))}</h3><div class="row">${names.map((n) => `<figure style="margin:0"><img alt="" style="width:220px" src="/api/${P(`pages/${p.pos}/shots`)}?name=${n}&w=600&v=${Date.now()}"><figcaption><button class="b" data-shot="${n}">${esc(t("Use this one"))}</button></figcaption></figure>`).join("")}</div>`;
  box.querySelectorAll("[data-shot]").forEach((b) => (b.onclick = async () => {
    await api(P(`pages/${p.pos}/shots`), "POST", { name: b.dataset.shot });
    api(P("jobs"), "POST", { kind: "process" }).catch(() => {});
    toast(t("Taken: the page is made anew"), "ok"); closeModal(); viewPages();
  }));
}
