"use strict";
// Reading the finished book: the page pictures with an invisible layer of the recognised words on top, so that text can be
// selected like in any document and copied together with its source.

const READ = { pages: [], cite: "", at: 0, follow: new URLSearchParams(location.hash.slice(1)).get("follow") === "1", timer: 0, single: localStorage.getItem("readSingle") === "1" };

async function viewRead() {
  const v = $("#v-read"); if (!need()) { v.innerHTML = ""; return; }
  const d = await api(P("read")).catch(() => null);
  if (!d || !d.pages.length) return emptyBook(v, t("Nothing to read before the first pages are processed."));
  READ.pages = d.pages; READ.cite = d.cite; READ.bibtex = d.bibtex; READ.lang = d.lang; READ.at = Math.min(READ.at, d.pages.length - 1);
  v.innerHTML = `<div class="row readbar"><button class="b" id="rPrev" aria-label="${esc(t("Previous page"))}">‹</button><button class="b" id="rNext" aria-label="${esc(t("Next page"))}">›</button>
      <label class="row">${esc(t("Go to page"))}<input id="rGo" size="6"></label><span id="rWhere" class="hint"></span><span class="sp"></span>
      <label class="row" title="${esc(t("Jumps to the newest page while you scan"))}"><input type="checkbox" id="rFollow" ${READ.follow ? "checked" : ""}> ${esc(t("Follow the scan"))}</label>
      <button class="b" id="rView"></button><button class="b" id="rSpeak"></button><button class="b" id="rShot">${esc(t("Copy as picture"))}</button><button class="b" id="rBib">BibTeX</button><button class="b pri" id="rCopy">${esc(t("Copy with source"))}</button></div>
    <div class="spread" id="rPages"></div>`;
  $("#rPrev").onclick = () => turn(-1); $("#rNext").onclick = () => turn(1);
  $("#rView").onclick = () => { READ.single = !READ.single; localStorage.setItem("readSingle", READ.single ? "1" : "0"); paintRead(); };
  $("#rCopy").onclick = copyCited;
  $("#rShot").onclick = copyPicture;
  $("#rBib").onclick = async () => { await navigator.clipboard.writeText(READ.bibtex); toast(t("Copied"), "ok"); };
  $("#rSpeak").classList.toggle("hidden", !window.speechSynthesis);
  $("#rSpeak").onclick = () => (SPEAK.on ? hush() : readAloud());
  $("#rGo").onchange = () => {
    const want = $("#rGo").value.trim().toLowerCase(); if (!want) return;
    const i = READ.pages.findIndex((p) => String(p.label || "").toLowerCase() === want);
    if (i < 0) return toast(t("No page with this number"), "bad");
    READ.at = i; paintRead();
  };
  $("#rFollow").onclick = (e) => { READ.follow = e.target.checked; readOn(); };
  paintRead(); readOn();
}
/** New pages appear while the book is still being scanned: look again every few seconds, without losing the place. */
function readOn() {
  clearTimeout(READ.timer);
  if (S.view !== "read") return;
  READ.timer = setTimeout(async () => {
    const d = S.view === "read" && !document.hidden ? await api(P("read")).catch(() => null) : null;
    if (d && d.pages.length && d.pages.map((p) => p.key).join() !== READ.pages.map((p) => p.key).join()) {
      const here = READ.pages[READ.at] && READ.pages[READ.at].key;
      READ.pages = d.pages;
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
function turn(step) {
  const now = shown();
  READ.at = Math.max(0, Math.min(READ.pages.length - 1, step > 0 ? now[now.length - 1] + 1 : now[0] - 1));
  paintRead();
}
function paintRead() {
  const box = $("#rPages"); if (!box) return;
  const ids = shown();
  $("#rSpeak").textContent = SPEAK.on ? t("Stop reading") : t("Read aloud");
  $("#rView").textContent = READ.single ? t("Two pages") : t("One page");
  $("#rWhere").textContent = ids.map((i) => READ.pages[i].label || "-").join(" · ") + `  (${ids[0] + 1}/${READ.pages.length})`;
  box.replaceChildren(...ids.map((i) => {
    const pg = READ.pages[i];
    const sheet = el(`<figure class="sheet" data-label="${esc(pg.label || "")}"><img alt="${esc(t("Page {n}", { n: pg.label || i + 1 }))}" src="/api/${P("images/render/" + pg.key)}?w=1200"><div class="words"></div></figure>`);
    const img = sheet.querySelector("img");
    img.onerror = () => { img.onerror = null; img.src = `/api/${P("images/page/" + pg.key)}?w=1200`; };
    img.onload = () => layWords(sheet, pg);
    return sheet;
  }));
}
/** Each word as transparent text where it is printed; the size follows the picture, the width is stretched to fit. */
async function layWords(sheet, pg) {
  const d = await api(P(`text/${pg.pos}/words`)).catch(() => null);
  if (!d || !d.words.length || !sheet.isConnected) return;
  const layer = sheet.querySelector(".words"), W = sheet.clientWidth, H = sheet.clientHeight;
  layer.replaceChildren(...d.words.flatMap((w) => {
    const s = document.createElement("span");
    s.textContent = w[1];
    Object.assign(s.style, { left: `${w[3] * 100}%`, top: `${w[4] * 100}%`, fontSize: `${(w[6] - w[4]) * H}px` });
    s.dataset.w = (w[5] - w[3]) * W;
    return [s, document.createTextNode(" ")];
  }));
  layer.querySelectorAll("span").forEach((s) => { if (s.offsetWidth) s.style.transform = `scaleX(${Number(s.dataset.w) / s.offsetWidth})`; });
}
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
/** The selected text, without the line breaks of the print, followed by where it is from. */
async function copyCited() {
  const sel = window.getSelection(), node = sel && sel.anchorNode;
  const sheet = node && (node.nodeType === 1 ? node : node.parentElement)?.closest(".sheet");
  const text = String(sel || "").replace(/-\s+(?=\p{Ll})/gu, "").replace(/\s+/g, " ").trim();
  if (!sheet || !text) return toast(t("Select some text on a page first"), "bad");
  await navigator.clipboard.writeText(`„${text}“ (${sourceOf(sheet.dataset.label)})`);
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
