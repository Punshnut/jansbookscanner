"use strict";
// Filling gaps: the card that says which pages are missing, starts the scan for them and shows where each one went.

const GAP = { data: { gaps: [], captures: [] }, timer: 0 };

/** "84-85", "170" */
const gapName = (numbers) => (numbers.length > 1 ? `${numbers[0]}-${numbers[numbers.length - 1]}` : String(numbers[0] ?? ""));

async function refreshGaps() {
  if (!S.project) return;
  const book = S.project; let data; try { data = await api(P("gaps")); } catch { return; }
  if (book !== S.project) return;
  GAP.data = data;
  paintGaps();
  if (S.doneSummary && S.view === "scan") paintScan();
  clearTimeout(GAP.timer);                                  // as long as page numbers are still being read, look again
  if (GAP.data.captures.some((c) => c.state === "reading")) GAP.timer = setTimeout(refreshGaps, 3000);
}
function startFill() {
  if (S.scan.running) return toast(t("Stop the scan first, then add the missing pages"), "bad");
  S.place = "fill";
  if (S.view !== "scan") go("scan");
  setTimeout(() => { startScan(); refreshGaps(); }, 80);
}
/** The two pages a gap lies between, so that one can see it is the right spot. */
const gapEdges = (g) => `<span class="edges"><img src="/api/${P("images/thumb/" + g.after_key)}" alt="${g.after_number}"><i>…</i><img src="/api/${P("images/thumb/" + g.before_key)}" alt="${g.before_number}"></span>`;

function paintGaps() {
  const box = $("#gapCard"); if (!box) return;
  const { gaps, captures } = GAP.data;
  const wanted = GAP.data.wanted || [];
  box.classList.toggle("hidden", !S.info || !S.info.pages);
  if (box.contains(document.activeElement) && document.activeElement.tagName === "INPUT") return;       // do not wipe what is being typed
  const run = !!S.scan.running, filling = run && S.place === "fill";
  const missing = gaps.reduce((n, g) => n + g.numbers.length, 0);
  const head = missing ? t("{n} pages are missing", { n: missing }) : captures.length ? t("All gaps are filled") : t("No gaps in the page numbers");
  const rows = gaps.map((g) => `<div class="gap">${gapEdges(g)}<b>${esc(t("Page {n}", { n: gapName(g.numbers) }))}</b></div>` + (g.bin ? `<div class="capshot"><img src="/api/${P("images/thumb/" + g.bin.scan)}" alt=""><div><b>${esc(t("Page {n} lies in the bin", { n: gapName(g.bin.numbers) }))}</b>
    <div class="row"><button class="b pri" data-out="${g.bin.scan}">${esc(t("Take out"))}</button></div></div></div>` : "")).join("");
  const state = (c) => c.state === "placed" ? `<b class="okc">✓ ${esc(t("Page {n}: put in its place", { n: gapName(c.numbers) }))}</b>`
    : c.state === "duplicate" ? `<b>${esc(t("Page {n} is already in the book", { n: gapName(c.numbers) }))}</b>`
    : c.state === "reading" ? `<span class="hint">${esc(t("Reading the page number …"))}</span>`
    : `<b>${esc(c.numbers.length ? t("Read page {n}, which is not missing. Where does it belong?", { n: gapName(c.numbers) }) : t("No page number found. Where does it belong?"))}</b>`;
  const choose = (c) => c.state === "placed" ? "" : `<div class="row">${gaps.map((g) => `<button class="b" data-cap="${c.capture}" data-after="${g.after}">${esc(gapName(g.numbers))}</button>`).join("")}<button class="b" data-cap="${c.capture}">${esc(t("Leave at the end"))}</button>${c.state === "duplicate" ? `<button class="b" data-drop="${c.pos}">${esc(t("Remove it"))}</button>` : ""}
    <input size="8" placeholder="${esc(t("page no."))}" aria-label="${esc(t("Printed page number"))}" data-num="${c.capture}"><button class="b" data-put="${c.capture}">${esc(t("Sort in"))}</button></div>`;
  const shots = captures.slice(-6).reverse().map((c) => `<div class="capshot"><img src="/api/${P("images/thumb/" + c.key)}" alt=""><div>${state(c)}${choose(c)}</div></div>`).join("");
  setHtml(box, `<b>${esc(head)}</b>
    ${missing ? `<div class="hint">${esc(filling ? t("Turn to any of these pages: each one finds its place by its page number.") : t("Scan them in any order, they are sorted in by their page numbers."))}</div>` : ""}
    <div class="gaps">${rows}</div>
    ${missing && !run ? `<div class="row"><button class="b pri" data-fill="1">${esc(t("Scan the missing pages"))}</button></div>` : ""}
    ${shots}
    ${GAP.data.binned && !run ? `<div class="row"><button class="b" data-bin="1">${esc(t("In the bin: {name}", { name: GAP.data.binned }))}</button></div>` : ""}
    ${(() => { const row = `<div class="row" style="margin-top:8px"><label>${esc(t("Printed page numbers you know are missing"))}<input id="gapWanted" size="18" placeholder="84-85, 156" value="${esc(wanted.join(", "))}"></label><button class="b" data-want="1">${esc(t("Save"))}</button></div>`;
      return missing || captures.length || wanted.length ? row : `<details class="gapmore"><summary class="hint">${esc(t("Name pages that are missing"))}</summary>${row}</details>`; })()}`);
  box.onclick = async (ev) => {
    const b = ev.target.closest("button"); if (!b) return;
    if (b.dataset.fill) return startFill();
    if (b.dataset.bin) return showBinned();
    try {
      if (b.dataset.want) GAP.data = await api(P("gaps/wanted"), "POST", { pages: $("#gapWanted").value });
      else if (b.dataset.out) { GAP.data = await api(P("trash"), "POST", { take: Number(b.dataset.out) }); toast(t("Taken into the book"), "ok"); await refreshInfo(); }
      else if (b.dataset.put) GAP.data = await api(P("gaps"), "POST", { capture: Number(b.dataset.put), numbers: box.querySelector(`[data-num="${b.dataset.put}"]`).value });
      else if (b.dataset.drop) { await api(P(`pages/${b.dataset.drop}/delete`), "POST", { whole_capture: true }); await refreshInfo(); }
      else GAP.data = await api(P("gaps"), "POST", { capture: Number(b.dataset.cap), after: b.dataset.after ? Number(b.dataset.after) : null });
      document.activeElement.blur();
    } catch (e) { toast(tsrv(e.message), "bad"); }
    refreshGaps();
  };
}

/** The captures in the bin of this book: every one can come back (into its gap, or to the place it had). */
async function showBinned() {
  const list = await api(P("trash")).catch(() => []);
  if (!list.length) return closeModal();
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("In the bin: {name}", { name: list.length }))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <div class="refused">${list.map((e) => `<figure><img loading="lazy" alt="" src="/api/${P("images/thumb/" + e.id)}?w=600"><figcaption>${esc(t("Capture {n}", { n: e.id }))}
      <span class="row"><button class="b pri" data-out="${e.id}">${esc(t("Take out"))}</button></span></figcaption></figure>`).join("")}</div>`);
  $("#modalBody").querySelectorAll("[data-out]").forEach((b) => (b.onclick = async () => {
    b.disabled = true;
    try { GAP.data = await api(P("trash"), "POST", { take: Number(b.dataset.out) }); toast(t("Taken into the book"), "ok"); } catch (e) { toast(tsrv(e.message), "bad"); }
    await refreshInfo(); paintGaps(); showBinned();
  }));
}

// pictures the automatic mode did not take: they can be looked at, and taken over after all
const REASONS = () => ({ "a hand covers the text or lies far on the page in every frame": t("a hand was on the page"),
  "same page as the last capture (nothing was turned)": t("looked like the page before"), "the picture hardly differs from the last capture": t("looked like the page before"),
  "the book touches three picture borders (lifted or too close)": t("the book was too close"), "the page is already in the book and the new shot is not better": t("already in the book") });
async function refreshRefused() {
  if (!S.project || !$("#refCard")) return;
  const book = S.project, list = await api(P("refused")).catch(() => []);
  if (book !== S.project || !$("#refCard")) return;
  const box = $("#refCard");
  box.classList.toggle("hidden", !list.length);
  if (!list.length) { box.innerHTML = ""; return; }
  box.innerHTML = `<b>${esc(t("Not taken: {n}", { n: list.length }))}</b> <button class="b" id="refShow">${esc(t("Look"))}</button>`;
  $("#refShow").onclick = () => showRefused(list);
}
function showRefused(list) {
  if (!list.length) { closeModal(); return refreshRefused(); }
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Not taken: {n}", { n: list.length }))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <div class="refused">${list.map((e) => `<figure><img loading="lazy" alt="" src="/api/${P("refused/" + e.file)}?w=600"><figcaption>${esc(REASONS()[e.reason] || e.reason)}
      <span class="row"><button class="b pri" data-take="${e.file}">${esc(t("Take it"))}</button><button class="b ic" data-drop="${e.file}" title="${esc(t("Delete"))}" aria-label="${esc(t("Delete"))}">${ico("trash")}</button></span></figcaption></figure>`).join("")}</div>`);
  $("#modalBody").querySelectorAll("[data-take],[data-drop]").forEach((b) => (b.onclick = async () => {
    const left = await api(P("refused"), "POST", { file: b.dataset.take || b.dataset.drop, action: b.dataset.take ? "take" : "drop" });
    if (b.dataset.take) { toast(t("Taken into the book"), "ok"); refreshInfo(); }
    showRefused(left);
  }));
}
