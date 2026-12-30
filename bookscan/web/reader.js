"use strict";
// Reading the finished book: the page pictures with an invisible layer of the recognised words on top, so that text can be
// selected like in any document and copied together with its source.

const READ = { hl: null, hits: [], pages: [], cite: "", at: 0, follow: new URLSearchParams(location.hash.slice(1)).get("follow") === "1", timer: 0, single: localStorage.getItem("readSingle") === "1" };

async function viewRead() {
  const v = $("#v-read"); if (!need()) { v.innerHTML = ""; return; }
  const d = await api(P("read")).catch(() => null);
  if (!d || !d.pages.length) return emptyBook(v, t("Nothing to read before the first pages are processed."));
  READ.pages = d.pages; READ.marks = d.marks || []; await loadFigures(); READ.cite = d.cite; READ.bibtex = d.bibtex; READ.lang = d.lang; READ.pdf = d.pdf; READ.without = new Set(d.pdf_without || []); READ.at = Math.min(READ.at, d.pages.length - 1);
  v.innerHTML = `<div class="row readbar"><button class="b" id="rPrev" aria-label="${esc(t("Previous page"))}">‹</button><button class="b" id="rNext" aria-label="${esc(t("Next page"))}">›</button>
      <label class="row">${esc(t("Go to page"))}<input id="rGo" size="6"></label><span id="rWhere" class="hint"></span>
      <span class="row" style="gap:6px"><input id="rFind" type="search" size="11" placeholder="${esc(t("Find in this book"))}" value="${esc(READ.hl || "")}" aria-label="${esc(t("Find in this book"))}"><button class="b ic sm" id="rHitPrev" aria-label="${esc(t("Previous hit"))}" title="${esc(t("Previous hit"))}">↑</button><button class="b ic sm" id="rHitNext" aria-label="${esc(t("Next hit"))}" title="${esc(t("Next hit"))}">↓</button><span id="rHits" class="hint"></span></span><span class="sp"></span>
      <button class="b" id="rOutline" title="${esc(t("The headings of the book: choose one to go there"))}">${esc(t("Contents"))}</button><button class="b ic" id="rMarks" title="${esc(t("Bookmarks and marks"))}" aria-label="${esc(t("Bookmarks and marks"))}">${ico("ribbon")}</button><button class="b" id="rView"></button><button class="b" id="rLoupe" aria-pressed="false" title="${esc(t("A magnifying glass follows the mouse over the page (key L); on a touch screen press and hold"))}">${esc(t("Magnifier"))}</button><button class="b" id="rSpeak"></button><button class="b pri" id="rCopy">${esc(t("Copy with source"))}</button>
      <details class="rmore"><summary class="b ic" title="${esc(t("More"))}" aria-label="${esc(t("More"))}">⋯</summary><div class="ctx"><button id="rGallery">${esc(t("All pictures"))}</button><button id="rShot">${esc(t("Copy as picture"))}</button><button id="rBib">BibTeX</button><label class="row" title="${esc(t("Jumps to the newest page while you scan"))}"><input type="checkbox" id="rFollow" ${READ.follow ? "checked" : ""}> ${esc(t("Follow the scan"))}</label></div></details></div>
    <div class="spread" id="rPages"><div class="book3" id="rBook"></div><i class="pgrip hidden" id="rGripL"></i><i class="pgrip hidden" id="rGripR"></i><span class="spin hidden" id="rWait" aria-hidden="true"></span></div>`;
  flipReset(); flipHands($("#rPages"));
  $("#rPrev").onclick = () => turn(-1); $("#rNext").onclick = () => turn(1);
  $("#rView").onclick = () => { READ.single = !READ.single; localStorage.setItem("readSingle", READ.single ? "1" : "0"); paintRead(); };
  $("#rCopy").onclick = copyCited;
  v.querySelector(".rmore").onclick = (e) => { if (e.target.closest(".ctx button")) e.currentTarget.open = false; };
  $("#rOutline").onclick = openOutline; $("#rMarks").onclick = openMarks; rmCount();
  $("#rShot").onclick = copyPicture;
  $("#rBib").onclick = async () => { await navigator.clipboard.writeText(READ.bibtex); toast(t("Copied"), "ok"); };
  $("#rLoupe").onclick = () => toggleLoupe();
  $("#rGallery").classList.toggle("hidden", !READ.figList.length); $("#rGallery").onclick = openGallery;
  $("#rSpeak").classList.toggle("hidden", !window.speechSynthesis);
  $("#rSpeak").onclick = () => (SPEAK.on ? hush() : readAloud());
  $("#rGo").onchange = () => {
    const want = $("#rGo").value.trim().toLowerCase(); if (!want) return;
    const i = READ.pages.findIndex((p) => String(p.label || "").toLowerCase() === want);
    if (i < 0) return toast(t("No page with this number"), "bad");
    READ.at = i; paintRead();
  };
  $("#rFind").onkeydown = (e) => { if (e.key === "Enter") e.shiftKey ? stepHit(-1) : findInBook($("#rFind").value.trim()); };
  $("#rHitPrev").onclick = () => stepHit(-1); $("#rHitNext").onclick = () => stepHit(1);
  $("#rFollow").onclick = (e) => { READ.follow = e.target.checked; readOn(); };
  paintRead(); readOn(); toggleLoupe(LOUPE.on);
}
document.addEventListener("pointerdown", (e) => { const m = document.querySelector(".rmore[open]"); if (m && !m.contains(e.target)) m.open = false; });
/** New pages appear while the book is still being scanned: look again every few seconds, without losing the place. */
function readOn() {
  clearTimeout(READ.timer);
  if (S.view !== "read") return;
  READ.timer = setTimeout(async () => {
    const d = S.view === "read" && !document.hidden ? await askQuiet(P("read")) : null;
    if (d && S.view === "read") rmGot(d.marks);                          // marked on the phone meanwhile
    if (d && d.pages.length && d.pages.map((p) => p.key).join() !== READ.pages.map((p) => p.key).join()) {
      const here = READ.pages[READ.at] && READ.pages[READ.at].key;
      READ.pages = d.pages; await loadFigures(); flipReset(); $("#rBook")?.replaceChildren();
      READ.at = READ.follow ? d.pages.length - 1 : Math.max(0, d.pages.findIndex((p) => p.key === here));
      if (!String(window.getSelection())) paintRead();              // never pull the page away under a selection
    }
    readOn();
  }, 5000);
}
/** The pages on screen: one, or the two that face each other (the first page, a cover, stands alone). */
function shown() {
  if (READ.single) return [READ.at];
  const left = READ.at === 0 ? 0 : READ.at - ((READ.at - 1) % 2);
  return left === 0 ? [0] : [left, left + 1].filter((i) => i < READ.pages.length);
}
/** The pages after or before the open ones; null at the end of the book. */
function nextIds(step) {
  const now = shown(), at = step > 0 ? now[now.length - 1] + 1 : now[0] - 1;
  if (at < 0 || at >= READ.pages.length) return null;
  const was = READ.at; READ.at = at; const ids = shown(); READ.at = was;
  return ids;
}
function turn(step) {
  const ids = nextIds(step); if (!ids) return;
  READ.at = ids[0]; paintRead();
}
function readLabels() {
  const ids = shown();
  $("#rSpeak").textContent = SPEAK.on ? t("Stop reading") : t("Read aloud");
  $("#rView").textContent = READ.single ? t("Two pages") : t("One page");
  $("#rWhere").textContent = ids.map((i) => READ.pages[i].label || "-").join(" · ") + `  (${ids[0] + 1}/${READ.pages.length})`;
  $("#rPrev").disabled = !nextIds(-1); $("#rNext").disabled = !nextIds(1);
}
/** Bring the page READ.at onto the screen (flip.js turns to it). */
function paintRead(quick) {
  if (!$("#rBook")) return;
  readLabels(); flipShow(shown(), quick === true);
}
/** The sheet of one page: its picture, the words over it, a button over every picture of the page. */
function makeSheet(pg, i) {
  const sheet = el(`<figure class="sheet" data-key="${esc(pg.key)}" data-label="${esc(pg.label || "")}"><img alt="${esc(t("Page {n}", { n: pg.label || i + 1 }))}" draggable="false"><div class="words"></div></figure>`);
  for (const f of (READ.figs && READ.figs[pg.key]) || []) {                     // the pictures of the page: a click enlarges them
    const [x0, y0, x1, y1] = onScreen(pg.geo, ...f.share), label = f.caption || (f.own ? f.own : kindName(f));
    const b = el(`<button type="button" class="figspot" style="left:${x0 * 100}%;top:${y0 * 100}%;width:${(x1 - x0) * 100}%;height:${(y1 - y0) * 100}%" aria-label="${esc(t("Enlarge: {what}", { what: label }))}" title="${esc(t("Enlarge: {what}", { what: label }))}"></button>`);
    b.onclick = () => openFigure(READ.figList.indexOf(f));
    sheet.appendChild(b);
  }
  rmDraw(sheet);
  return sheet;
}
/** The headings of the book (from the last export): a click turns to the page; the controls correct them (depth, "not a heading"); the next
 * export writes the text and the PDF bookmarks that way. */
async function openOutline(keepScroll) {
  const rows = await api(P("outline")).catch(() => []);
  if (!rows.length) return toast(t("No headings yet: they are found by the next export."), "warn");
  const edited = rows.some((r) => r.dropped || r.level !== r.original);
  const html = `<div class="outline" role="dialog" aria-label="${esc(t("Contents"))}"><div class="row"><h3 style="margin:0">${esc(t("Contents"))}</h3><span class="sp"></span>${edited ? `<button class="b sm" id="olReset">${esc(t("Back to what was found"))}</button>` : ""}</div>
    <div class="hint" style="margin:6px 0 8px">${esc(t("Wrong depth or no heading at all? Correct it here; the next export writes the text and the PDF bookmarks that way."))}</div>
    <div class="row olnew"><input id="olText" placeholder="${esc(t("A line that is a heading, as the text has it"))}"><select id="olLevel" aria-label="${esc(t("Level"))}">${[1, 2, 3].map((n) => `<option value="${n}">${n}</option>`).join("")}</select><button class="b sm" id="olAdd">${esc(t("Add heading"))}</button></div>
    <div class="ol">${rows.map((r, i) => `<div class="olrow ${r.dropped ? "gone" : ""}" style="padding-inline-start:${(r.level - 1) * 18 + 8}px"><button type="button" class="olgo" data-go="${i}">${esc(r.text)}<small>${esc(r.label || "")}</small></button>
      <span class="olc">${r.dropped ? `<button type="button" class="b ic sm" data-do="restore" data-i="${i}" title="${esc(t("It is a heading after all"))}" aria-label="${esc(t("It is a heading after all"))}">${ico("undo")}</button>`
        : `<button type="button" class="b ic sm" data-do="up" data-i="${i}" ${r.level <= 1 ? "disabled" : ""} title="${esc(t("Higher level"))}" aria-label="${esc(t("Higher level"))}">‹</button><button type="button" class="b ic sm" data-do="down" data-i="${i}" ${r.level >= 5 ? "disabled" : ""} title="${esc(t("Lower level"))}" aria-label="${esc(t("Lower level"))}">›</button><button type="button" class="b ic sm" data-do="drop" data-i="${i}" title="${esc(t("This is no heading"))}" aria-label="${esc(t("This is no heading"))}">${ico("trash")}</button>`}</span></div>`).join("")}</div></div>`;
  const top = keepScroll && $("#modalBody .ol") ? $("#modalBody .ol").scrollTop : 0;
  openModal(html); $("#modalBody").classList.add("wide");
  const list = $("#modalBody .ol"); list.scrollTop = top;
  list.onclick = async (e) => {
    const go_ = e.target.closest("[data-go]");
    if (go_) { const r = rows[Number(go_.dataset.go)], at = READ.pages.findIndex((p) => p.pos === r.pos); closeModal(); if (at >= 0) { READ.at = at; paintRead(); window.scrollTo(0, 0); } return; }
    const b = e.target.closest("[data-do]"); if (!b) return;
    const r = rows[Number(b.dataset.i)], act = b.dataset.do;
    const body = act === "drop" ? { action: "drop", text: r.text } : act === "restore" ? { action: "restore", text: r.text } : { action: "level", text: r.text, level: r.level + (act === "down" ? 1 : -1) };
    await api(P("headings"), "POST", body); openOutline(true);
  };
  $("#olAdd").onclick = async () => { const txt = $("#olText").value.trim(); if (!txt) return; await api(P("headings"), "POST", { action: "add", text: txt, level: Number($("#olLevel").value) }); toast(t("Saved. The next export writes it as a heading."), "ok"); $("#olText").value = ""; };
  const rs = $("#olReset"); if (rs) rs.onclick = async () => { await api(P("headings"), "POST", { action: "reset" }); openOutline(true); };
}
/** Search in the open book: the hits are marked on the pages and the arrows jump from page to page (Enter again: next). */
async function findInBook(q) {
  if (q.length < 2) { READ.hl = null; READ.hits = []; $("#rHits").textContent = ""; return paintRead(); }
  if (q === READ.hl && READ.hits.length) return stepHit(1);
  const rows = await api(P("find") + "?q=" + encodeURIComponent(q)).catch(() => []);
  READ.hl = q; READ.hits = rows.map((r) => READ.pages.findIndex((p) => p.pos === r.pos)).filter((i) => i >= 0);
  $("#rHits").textContent = READ.hits.length ? t("{n} pages contain it", { n: READ.hits.length }) : t("No hits");
  const from = shown()[0], first = READ.hits.find((i) => i >= from);
  if (READ.hits.length) READ.at = first ?? READ.hits[0];
  paintRead();
}
function stepHit(d) {
  if (!READ.hits || !READ.hits.length) return;
  const now = shown(), cur = d > 0 ? now[now.length - 1] : now[0];
  const next = d > 0 ? READ.hits.find((i) => i > cur) ?? READ.hits[0] : [...READ.hits].reverse().find((i) => i < cur) ?? READ.hits[READ.hits.length - 1];
  READ.at = next; paintRead();
}
async function markHits(sheet, pg) {
  if (!READ.hl) return;
  const r = await api(P("hits") + "?key=" + encodeURIComponent(pg.key) + "&q=" + encodeURIComponent(READ.hl)).catch(() => ({ boxes: [] }));
  if (!sheet.isConnected) return;
  for (const b of r.boxes) {
    const [a0, b0, a1, b1] = onScreen(sheet.dataset.flat ? null : pg.geo, ...b);
    sheet.insertAdjacentHTML("beforeend", `<i class="hit" style="left:${a0 * 100}%;top:${b0 * 100}%;width:${(a1 - a0) * 100}%;height:${(b1 - b0) * 100}%"></i>`);
  }
}
/** Each word as transparent text where it is printed; the size follows the picture, the width is stretched to fit. */
async function layWords(sheet, pg) {
  const d = await api(P(`text/${pg.pos}/words`)).catch(() => null);
  if (!d || !d.words.length || !sheet.isConnected) return;
  const layer = sheet.querySelector(".words"), W = sheet.clientWidth;
  layer.replaceChildren(...d.words.map((w) => {
    const s = document.createElement("span");
    s.textContent = w[1]; s.dataset.i = w[0];
    const [a0, b0, a1, b1] = onScreen(sheet.dataset.flat ? null : pg.geo, w[3], w[4], w[5], w[6]);                 // the words are placed on the straightened page, the picture shows the rendering
    Object.assign(s.style, { left: `${a0 * 100}%`, top: `${b0 * 100}%`, fontSize: `${(b1 - b0) * 100}cqh` });                      // in shares of the sheet: a resized window needs no new measuring
    s.dataset.w = (a1 - a0) * W;
    return s;
  }));
  const all = [...layer.querySelectorAll("span")], wide = all.map((s) => s.offsetWidth);        // measure all, then write all
  all.forEach((s, i) => { if (wide[i]) s.style.transform = `scaleX(${Number(s.dataset.w) / wide[i]})`; s.append(" "); });         // the space belongs to the word: between placed words it would be lost when copying
}
/** A place given in shares of the straightened page, as shares of the page picture on screen (the rendering has the page set into the canvas of the book). */
const onScreen = (geo, x0, y0, x1, y1) => { const g = geo || [1, 1, 0, 0]; return [g[2] + x0 * g[0], g[3] + y0 * g[1], g[2] + x1 * g[0], g[3] + y1 * g[1]]; };
const sourceOf = (label) => (label ? READ.cite.replace("{p}", label) : READ.cite.replace(/\s*(S\.|p\.) \{p\}\./, ""));
/** The part of the page around the selected lines as a picture, with a margin and the source written underneath. */
async function copyPicture() {
  const sel = window.getSelection(), node = sel && sel.anchorNode;
  const sheet = node && (node.nodeType === 1 ? node : node.parentElement)?.closest(".sheet");
  if (!sheet || !String(sel).trim()) return toast(t("Select some text on a page first"), "bad");
  const img = sheet.querySelector("img"), box = sel.getRangeAt(0).getBoundingClientRect(), on = img.getBoundingClientRect();
  const k = img.naturalWidth / on.width, pad = 0.012 * img.naturalHeight;
  const y0 = Math.max(0, (box.top - on.top) * k - pad), y1 = Math.min(img.naturalHeight, (box.bottom - on.top) * k + pad);
  const x0 = 0.04 * img.naturalWidth, width = img.naturalWidth - 2 * x0, size = Math.max(14, Math.round(img.naturalWidth / 55));
  const out = document.createElement("canvas"), g = out.getContext("2d");
  out.width = width; out.height = y1 - y0 + size * 2.4;
  g.fillStyle = "#fff"; g.fillRect(0, 0, out.width, out.height);
  g.drawImage(img, x0, y0, width, y1 - y0, 0, 0, width, y1 - y0);
  g.fillStyle = "#333"; g.font = `italic ${size}px serif`; g.textBaseline = "middle";
  g.fillText(sourceOf(sheet.dataset.label), size * 0.5, y1 - y0 + size * 1.2, width - size);
  // the promise goes into the clipboard item itself: Safari only allows the write while the click is still fresh
  await navigator.clipboard.write([new ClipboardItem({ "image/png": new Promise((done) => out.toBlob(done, "image/png")) })]);
  toast(t("Copied with source"), "ok");
}
/** Quotation marks as the language of the book has them. */
const quoteMarks = () => ({ de: ["„", "“"], fr: ["« ", " »"], es: ["«", "»"] }[(READ.lang || "").slice(0, 2)] || ["“", "”"]);
/** The selected text, without the line breaks of the print, followed by where it is from; with a link that opens the finished PDF at this page
 * (in a text program the source itself is the link, in plain text it stands below). */
async function copyCited(withLink) {
  const sel = window.getSelection(), node = sel && sel.anchorNode;
  const sheet = node && (node.nodeType === 1 ? node : node.parentElement)?.closest(".sheet");
  const text = String(sel || "").replace(/-\s+(?=\p{Ll})/gu, "").replace(/\s+/g, " ").trim();
  if (!sheet || !text) return toast(t("Select some text on a page first"), "bad");
  const source = sourceOf(sheet.dataset.label), [open, close] = quoteMarks(), said = `${open}${text}${close} (`;
  const page = READ.pages.filter((q) => !READ.without.has(q.key)).findIndex((q) => q.key === sheet.dataset.key) + 1, link = withLink === true && READ.pdf && page ? `${READ.pdf}#page=${page}` : "";
  if (!link) await navigator.clipboard.writeText(`${said}${source})`);
  else await navigator.clipboard.write([new ClipboardItem({ "text/plain": new Blob([`${said}${source})\n${link}`], { type: "text/plain" }), "text/html": new Blob([`<p>${esc(said)}<a href="${esc(link)}">${esc(source)}</a>)</p>`], { type: "text/html" }) })]);
  toast(t("Copied with source"), "ok");
}
// reading aloud with the voice of the system (nothing leaves the computer): the pages on screen, then on to the next
const SPEAK = { on: false };
function hush() { SPEAK.on = false; window.speechSynthesis && speechSynthesis.cancel(); paintRead(); }
async function readAloud() {
  SPEAK.on = true; paintRead();
  const ids = shown();
  const parts = await Promise.all(ids.map((i) => api(P(`text/${READ.pages[i].pos}/words`)).catch(() => null)));
  const text = parts.map((d) => (d ? d.words.map((w) => w[1]).join(" ") : "")).join(" ").replace(/-\s+(?=\p{Ll})/gu, "").trim();
  const done = () => {
    if (!SPEAK.on) return;
    if (ids[ids.length - 1] >= READ.pages.length - 1 || S.view !== "read") return hush();
    turn(1); readAloud();
  };
  if (!text) return done();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = READ.lang; u.onend = done;
  speechSynthesis.cancel(); speechSynthesis.speak(u);
}
document.addEventListener("keydown", (e) => {
  if (S.view !== "read" || /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === "ArrowRight") turn(1); else if (e.key === "ArrowLeft") turn(-1); else return;
  e.preventDefault();
});

// ---- the pictures of the book, enlarged: wheel or pinch to zoom, drag to move, double click for full size, arrows for the next picture
const kindName = (f) => (f.kind === "table" ? t("Table {n}", { n: f.number }) : f.kind === "formula" ? t("Formula {n}", { n: f.number }) : t("Picture {n}", { n: f.number }));
async function loadFigures() {
  const d = await api(P("figures")).catch(() => ({ figures: [] }));
  const order = new Map((READ.pages || []).map((p, i) => [p.key, i]));
  READ.figList = d.figures.slice().sort((a, b) => (order.get(a.page) ?? 1e9) - (order.get(b.page) ?? 1e9) || a.share[1] - b.share[1]); READ.figs = {};
  for (const f of READ.figList) (READ.figs[f.page] = READ.figs[f.page] || []).push(f);
}
const FIG = { i: -1, k: 1, x: 0, y: 0, pts: new Map(), pinch: 0 };
function openFigure(i) {
  const f = READ.figList[i]; if (!f) return;
  FIG.i = i;
  let box = $("#figBox");
  if (!box) {
    box = el(`<div id="figBox" class="figbox" role="dialog" aria-modal="true"><div class="figbar"><b id="figTitle"></b><span class="sp"></span>
      <button class="b" id="figPrev" aria-label="${esc(t("Previous picture"))}">‹</button><button class="b" id="figNext" aria-label="${esc(t("Next picture"))}">›</button>
      <button class="b" id="figOut" aria-label="${esc(t("Zoom out"))}">−</button><button class="b" id="figIn" aria-label="${esc(t("Zoom in"))}">+</button>
      <button class="b" id="figFit">${esc(t("Fit"))}</button><button class="b" id="fig1">1:1</button><button class="b hidden" id="figEdit">${esc(t("Correct the table"))}</button><a class="b hidden" id="figCsv" download>CSV</a><button class="b hidden" id="figFix">${esc(t("Correct the formula"))}</button><button class="b hidden" id="figTex">${esc(t("Copy LaTeX"))}</button><button class="b" id="figPage">${esc(t("Go to the page"))}</button><button class="x" id="figClose" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
      <div class="figstage" id="figStage"><img id="figImg" alt="" draggable="false"></div><div class="figcap" id="figCap"></div></div>`);
    document.body.appendChild(box);
    $("#figClose").onclick = closeFigure; $("#figPrev").onclick = () => stepFigure(-1); $("#figNext").onclick = () => stepFigure(1);
    $("#figIn").onclick = () => zoomFigure(1.4); $("#figOut").onclick = () => zoomFigure(1 / 1.4); $("#figFit").onclick = fitFigure; $("#fig1").onclick = () => fullFigure();
    $("#figPage").onclick = () => { const f2 = READ.figList[FIG.i], at = READ.pages.findIndex((p) => p.key === f2.page); closeFigure(); if (at >= 0) { READ.at = at; paintRead(); } };
    const stage = $("#figStage");
    stage.addEventListener("wheel", (e) => { e.preventDefault(); zoomFigure(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0018)), e.clientX, e.clientY); }, { passive: false });
    stage.addEventListener("dblclick", (e) => { const full = Math.abs(FIG.k - naturalScale()) < 0.02; if (full) fitFigure(); else fullFigure(e.clientX, e.clientY); });
    stage.addEventListener("pointerdown", (e) => { stage.setPointerCapture(e.pointerId); FIG.pts.set(e.pointerId, [e.clientX, e.clientY]); FIG.pinch = 0; stage.classList.add("grab"); });
    stage.addEventListener("pointermove", (e) => {
      if (!FIG.pts.has(e.pointerId)) return;
      const old = FIG.pts.get(e.pointerId); FIG.pts.set(e.pointerId, [e.clientX, e.clientY]);
      if (FIG.pts.size === 2) {                                                       // two fingers: pinch
        const [a, b] = [...FIG.pts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
        if (FIG.pinch) zoomFigure(d / FIG.pinch, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
        FIG.pinch = d;
      } else { FIG.x += e.clientX - old[0]; FIG.y += e.clientY - old[1]; placeFigure(); }
    });
    const up = (e) => { FIG.pts.delete(e.pointerId); FIG.pinch = 0; if (!FIG.pts.size) stage.classList.remove("grab"); };
    stage.addEventListener("pointerup", up); stage.addEventListener("pointercancel", up);
    window.addEventListener("resize", () => { if ($("#figBox")) fitFigure(); });
  }
  box.classList.remove("hidden");
  const img = $("#figImg"); img.onload = fitFigure;
  img.src = `/api/${P(f.src)}`;
  const lab = (READ.pages.find((p) => p.key === f.page) || {}).label;
  $("#figTitle").textContent = (f.own || kindName(f)) + (lab ? " · " + t("page {n}", { n: lab }) : "") + `  (${i + 1}/${READ.figList.length})`;
  $("#figCap").textContent = f.caption || "";
  $("#figCsv").classList.toggle("hidden", f.kind !== "table");
  if (f.kind === "table") $("#figCsv").href = `/api/${P(`science/table/${f.number}.csv`)}`;
  $("#figEdit").classList.toggle("hidden", !(f.kind === "table" && f.rows));
  $("#figEdit").onclick = () => editTable(f);
  $("#figFix").classList.toggle("hidden", f.kind !== "formula");
  $("#figFix").onclick = () => editFormula(f);
  $("#figTex").classList.toggle("hidden", !(f.kind === "formula" && f.latex));
  $("#figTex").onclick = async () => { await navigator.clipboard.writeText(f.latex); toast(t("Copied"), "ok"); };
  $("#figPrev").disabled = i <= 0; $("#figNext").disabled = i >= READ.figList.length - 1;
  $("#figClose").focus();
}
function closeFigure() { const b = $("#figBox"); if (b) b.classList.add("hidden"); FIG.i = -1; }
function stepFigure(d) { const i = FIG.i + d; if (i >= 0 && i < READ.figList.length) openFigure(i); }
function naturalScale() { return 1; }
function placeFigure() { const img = $("#figImg"); img.style.transform = `translate(${FIG.x}px, ${FIG.y}px) scale(${FIG.k})`; }
function fitFigure() {
  const img = $("#figImg"), st = $("#figStage"); if (!img.naturalWidth) return;
  FIG.k = Math.min(st.clientWidth / img.naturalWidth, st.clientHeight / img.naturalHeight, 1.6);
  FIG.x = (st.clientWidth - img.naturalWidth * FIG.k) / 2; FIG.y = (st.clientHeight - img.naturalHeight * FIG.k) / 2; placeFigure();
}
function zoomFigure(factor, cx, cy) {
  const st = $("#figStage"), r = st.getBoundingClientRect(); cx = cx == null ? r.left + r.width / 2 : cx; cy = cy == null ? r.top + r.height / 2 : cy;
  const k = Math.max(0.05, Math.min(12, FIG.k * factor)), real = k / FIG.k;
  FIG.x = cx - r.left - (cx - r.left - FIG.x) * real; FIG.y = cy - r.top - (cy - r.top - FIG.y) * real; FIG.k = k; placeFigure();
}
function fullFigure(cx, cy) { zoomFigure(1 / FIG.k, cx, cy); }
document.addEventListener("keydown", (e) => {
  if (FIG.i < 0 || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === "Escape") closeFigure(); else if (e.key === "ArrowRight") stepFigure(1); else if (e.key === "ArrowLeft") stepFigure(-1);
  else if (e.key === "+" || e.key === "=") zoomFigure(1.4); else if (e.key === "-") zoomFigure(1 / 1.4); else if (e.key === "0") fitFigure(); else return;
  e.preventDefault(); e.stopPropagation();
}, true);

// ---- all pictures, tables and formulas of the book as a grid; a click enlarges one
function openGallery(kind) {
  kind = typeof kind === "string" ? kind : "all";
  let box = $("#galBox");
  if (!box) { box = el(`<div id="galBox" class="figbox" role="dialog" aria-modal="true"><div class="figbar"><b>${esc(t("All pictures"))}</b><span class="sp"></span><div class="seg" id="galKind"></div><button class="x" id="galClose" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div><div class="galgrid" id="galGrid"></div></div>`); document.body.appendChild(box); $("#galClose").onclick = () => box.classList.add("hidden"); }
  box.classList.remove("hidden");
  const kinds = [["all", t("All")], ["figure", t("Pictures")], ["table", t("Tables")], ["formula", t("Formulas")]].filter(([k]) => k === "all" || READ.figList.some((f) => f.kind === k));
  $("#galKind").innerHTML = kinds.map(([k, label]) => `<button data-k="${k}" class="${k === kind ? "on" : ""}">${esc(label)}</button>`).join("");
  $("#galKind").onclick = (e) => { const b = e.target.closest("[data-k]"); if (b) openGallery(b.dataset.k); };
  $("#galGrid").innerHTML = READ.figList.map((f, i) => [f, i]).filter(([f]) => kind === "all" || f.kind === kind).map(([f, i]) => {
    const lab = (READ.pages.find((p) => p.key === f.page) || {}).label;
    return `<button type="button" class="galitem" data-i="${i}" title="${esc(f.caption || kindName(f))}"><img loading="lazy" alt="" src="/api/${P(`images/crop/${f.page}?w=360&b=${f.share.join(",")}`)}"><span>${esc(f.own || kindName(f))}${lab ? " · " + esc(t("page {n}", { n: lab })) : ""}</span></button>`;
  }).join("");
  $("#galGrid").onclick = (e) => { const b = e.target.closest("[data-i]"); if (b) openFigure(Number(b.dataset.i)); };
  $("#galClose").focus();
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && FIG.i < 0 && $("#galBox") && !$("#galBox").classList.contains("hidden")) $("#galBox").classList.add("hidden"); });

// ---- the magnifier: a round glass over the page, the page picture in a larger size inside it
const LOUPE = { on: localStorage.getItem("readLoupe") === "1", zoom: 2.6, size: 230, big: new Map(), glass: null, hold: 0 };
function toggleLoupe(on) {
  LOUPE.on = on == null ? !LOUPE.on : on; localStorage.setItem("readLoupe", LOUPE.on ? "1" : "0");
  const b = $("#rLoupe"); if (b) { b.classList.toggle("pri", LOUPE.on); b.setAttribute("aria-pressed", LOUPE.on); }
  if (!LOUPE.on && LOUPE.glass) LOUPE.glass.classList.add("hidden");
  const box = $("#rPages"); if (box) box.classList.toggle("loupe", LOUPE.on);
}
function loupeAt(sheet, x, y) {
  const img = sheet.querySelector("img"); if (!img || !img.complete) return;
  const r = img.getBoundingClientRect(); if (x < r.left || x > r.right || y < r.top || y > r.bottom) { if (LOUPE.glass) LOUPE.glass.classList.add("hidden"); return; }
  const key = sheet.dataset.key;
  if (!LOUPE.big.has(key)) { const im = new Image(); im.src = `/api/${P("images/" + (sheet.dataset.flat ? "page" : "render") + "/" + key)}?w=${Math.min(3200, Math.round(r.width * LOUPE.zoom * (window.devicePixelRatio || 1)))}`; LOUPE.big.set(key, im.src); if (LOUPE.big.size > 12) LOUPE.big.delete(LOUPE.big.keys().next().value); }
  if (!LOUPE.glass) { LOUPE.glass = el(`<div class="loupe-glass hidden" aria-hidden="true"></div>`); document.body.appendChild(LOUPE.glass); }
  const g = LOUPE.glass, S_ = LOUPE.size, z = LOUPE.zoom, fx = (x - r.left) / r.width, fy = (y - r.top) / r.height;
  Object.assign(g.style, { width: `${S_}px`, height: `${S_}px`, left: `${x - S_ / 2}px`, top: `${y - S_ / 2}px`, backgroundImage: `url("${LOUPE.big.get(key)}")`,
    backgroundSize: `${r.width * z}px ${r.height * z}px`, backgroundPosition: `${S_ / 2 - fx * r.width * z}px ${S_ / 2 - fy * r.height * z}px` });
  g.classList.remove("hidden");
}
document.addEventListener("pointermove", (e) => {
  if (!LOUPE.on || S.view !== "read" || (e.pointerType !== "mouse" && !LOUPE.hold)) return;
  const sheet = document.elementFromPoint(e.clientX, e.clientY)?.closest?.(".sheet");
  if (sheet) loupeAt(sheet, e.clientX, e.clientY); else if (LOUPE.glass) LOUPE.glass.classList.add("hidden");
});
document.addEventListener("pointerdown", (e) => {            // a finger: press and hold brings the glass, lifting it takes it away
  if (!LOUPE.on || e.pointerType === "mouse") return;
  LOUPE.hold = setTimeout(() => { LOUPE.hold = -1; const sheet = document.elementFromPoint(e.clientX, e.clientY)?.closest?.(".sheet"); if (sheet) loupeAt(sheet, e.clientX, e.clientY); }, 350);
});
const loupeLift = () => { clearTimeout(LOUPE.hold); LOUPE.hold = 0; if (LOUPE.glass) LOUPE.glass.classList.add("hidden"); };
document.addEventListener("pointerup", loupeLift); document.addEventListener("pointercancel", loupeLift);
document.addEventListener("keydown", (e) => { if (S.view === "read" && (e.key === "l" || e.key === "L") && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName) && !e.ctrlKey && !e.metaKey && !e.altKey) { toggleLoupe(); e.preventDefault(); } });

// ---- a table as a grid of cells to correct; kept with the book and put on the table at every export
function editFormula(f) {
  const box = $("#figEditor") || el(`<div id="figEditor" class="figeditor"></div>`);
  $("#figBox").appendChild(box);
  box.innerHTML = `<div class="row" style="gap:8px;margin-bottom:8px"><b>${esc(t("Correct the formula"))}</b><span class="hint">${esc(t("LaTeX typed here is kept and put on this formula at every export. Empty: back to what was read."))}</span><span class="sp"></span>
    <button class="b" id="feCancel">${esc(t("Cancel"))}</button><button class="b pri" id="feSave">${esc(t("Save"))}</button></div>
    <textarea id="feText" rows="4" spellcheck="false" style="width:100%;font-family:var(--mono,monospace)">${esc(f.latex || "")}</textarea>`;
  $("#feCancel", box).onclick = () => box.remove();
  $("#feSave", box).onclick = async () => {
    try { const r = await api(P("formulas/edit"), "POST", { page: f.page, share: f.share, latex: $("#feText", box).value }); f.latex = r.latex; box.remove(); $("#figTex").classList.toggle("hidden", !f.latex); toast(t("Saved. The files are made anew with the next export."), "ok"); }
    catch (e) { toast(tsrv(e.message), "bad"); }
  };
  $("#feText", box).focus();
}
function editTable(f) {
  const rows = f.rows.map((r) => r.slice());
  const box = $("#figEditor") || el(`<div id="figEditor" class="figeditor"></div>`);
  $("#figBox").appendChild(box);
  const draw = () => {
    box.innerHTML = `<div class="row" style="gap:8px;margin-bottom:8px"><b>${esc(t("Correct the table"))}</b><span class="hint">${esc(t("Changes are kept and put on this table at every export."))}</span><span class="sp"></span>
      <button class="b" id="teRow">${esc(t("Add row"))}</button><button class="b" id="teCol">${esc(t("Add column"))}</button><button class="b" id="teCancel">${esc(t("Cancel"))}</button><button class="b pri" id="teSave">${esc(t("Save"))}</button></div>
      <div class="tescroll"><table>${rows.map((r, i) => `<tr>${r.map((c, j) => `<td><input data-r="${i}" data-c="${j}" value="${esc(c)}"></td>`).join("")}<td><button class="b ic sm" data-del="${i}" aria-label="${esc(t("Delete row"))}" title="${esc(t("Delete row"))}">${ico("close")}</button></td></tr>`).join("")}</table></div>`;
    box.querySelectorAll("input").forEach((x) => (x.oninput = () => { rows[Number(x.dataset.r)][Number(x.dataset.c)] = x.value; }));
    box.querySelectorAll("[data-del]").forEach((b) => (b.onclick = () => { if (rows.length > 1) { rows.splice(Number(b.dataset.del), 1); draw(); } }));
    $("#teRow", box).onclick = () => { rows.push(rows[0].map(() => "")); draw(); };
    $("#teCol", box).onclick = () => { rows.forEach((r) => r.push("")); draw(); };
    $("#teCancel", box).onclick = () => box.remove();
    $("#teSave", box).onclick = async () => {
      try { const r = await api(P("tables/edit"), "POST", { page: f.page, share: f.share, rows }); f.rows = r.rows; box.remove(); toast(t("Saved. The files are made anew with the next export."), "ok"); }
      catch (e) { toast(tsrv(e.message), "bad"); }
    };
  };
  draw();
}
