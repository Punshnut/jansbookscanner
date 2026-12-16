"use strict";
// Filling gaps: the card that says which pages are missing, starts the scan for them and shows where each one went.

const GAP = { data: { gaps: [], captures: [] }, timer: 0 };

/** "84-85", "170" */
const gapName = (numbers) => (numbers.length > 1 ? `${numbers[0]}-${numbers[numbers.length - 1]}` : String(numbers[0] ?? ""));

async function refreshGaps() {
  if (!S.project) return;
  try { GAP.data = await api(P("gaps")); } catch { return; }
  paintGaps();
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
  box.classList.toggle("hidden", !gaps.length && !captures.length);
  if (!gaps.length && !captures.length) { box.innerHTML = ""; return; }
  const run = !!S.scan.running, filling = run && S.place === "fill";
  const missing = gaps.reduce((n, g) => n + g.numbers.length, 0);
  const head = missing ? t("{n} pages are missing", { n: missing }) : t("All gaps are filled");
  const rows = gaps.map((g) => `<div class="gap">${gapEdges(g)}<b>${esc(t("Page {n}", { n: gapName(g.numbers) }))}</b></div>`).join("");
  const state = (c) => c.state === "placed" ? `<b class="okc">✓ ${esc(t("Page {n}: put in its place", { n: gapName(c.numbers) }))}</b>`
    : c.state === "reading" ? `<span class="hint">${esc(t("Reading the page number …"))}</span>`
    : `<b>${esc(c.numbers.length ? t("Read page {n}, which is not missing. Where does it belong?", { n: gapName(c.numbers) }) : t("No page number found. Where does it belong?"))}</b>`;
  const choose = (c) => c.state === "placed" ? "" : `<div class="row">${gaps.map((g) => `<button class="b" data-cap="${c.capture}" data-after="${g.after}">${esc(gapName(g.numbers))}</button>`).join("")}<button class="b" data-cap="${c.capture}">${esc(t("Leave at the end"))}</button></div>`;
  const shots = captures.slice(-6).reverse().map((c) => `<div class="shot"><img src="/api/${P("images/thumb/" + c.key)}" alt=""><div>${state(c)}${choose(c)}</div></div>`).join("");
  box.innerHTML = `<b>${esc(head)}</b>
    ${missing ? `<div class="hint">${esc(filling ? t("Turn to any of these pages: each one finds its place by its page number.") : t("Scan them in any order, they are sorted in by their page numbers."))}</div>` : ""}
    <div class="gaps">${rows}</div>
    ${missing && !run ? `<div class="row"><button class="b pri" data-fill="1">${esc(t("Scan the missing pages"))}</button></div>` : ""}
    ${shots}`;
  box.onclick = async (ev) => {
    const b = ev.target.closest("button"); if (!b) return;
    if (b.dataset.fill) return startFill();
    try {
      GAP.data = await api(P("gaps"), "POST", { capture: Number(b.dataset.cap), after: b.dataset.after ? Number(b.dataset.after) : null });
    } catch (e) { toast(tsrv(e.message), "bad"); }
    refreshGaps();
  };
}
