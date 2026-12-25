"use strict";
// Messages that name a page or a capture: a small picture of it (click: large, with the pages and the raw shot), and "Show in the book", which
// jumps to that page in the page overview and offers a way back to where you came from (the scan view, for instance).

const PEEK = { back: null, pill: null };

/** A reference to a capture (and, if known, its position in the book) as HTML: mini picture + jump button. Works in any place that is set with innerHTML. */
function peekHtml(ref, withJump = true) {
  if (!ref || !(ref.scan || ref.pos)) return "";
  const img = ref.scan ? `<button type="button" class="peek" data-peek="${Number(ref.scan)}" title="${esc(t("Click to see the pictures large"))}"><img alt="" src="/api/${P("images/thumb/" + Number(ref.scan))}"></button>` : "";
  const jump = withJump ? `<button type="button" class="tact jump" data-jump="${ref.pos ? Number(ref.pos) : ""}" data-jumpscan="${ref.scan ? Number(ref.scan) : ""}">${esc(t("Show in the book"))}</button>` : "";
  return `<span class="peekref">${img}${jump}</span>`;
}
/** Jump to a page in the page overview; the way back is a small button at the bottom left. */
async function jumpToPage(pos, scan) {
  if (!S.project) return;
  if (!pos && scan) { try { const pg = (await api(P("pages"))).find((x) => x.scan === Number(scan)); pos = pg && pg.pos; } catch { /* no list */ } }
  if (!pos) return toast(t("This page is not in the book (any more)"), "warn");
  const from = S.view !== "pages" ? S.view : null;
  closeModal();
  go("pages");
  for (let i = 0; i < 60 && !$("#goPg"); i++) await new Promise((r) => setTimeout(r, 100));         // the overview is built after its list has come
  const box = $("#goPg"); if (!box) return;
  box.value = String(pos); box.onchange();
  if (from) peekPill(from);
}
function peekPill(view) {
  peekDrop();
  const name = (document.querySelector(`#nav button[data-v="${view}"]`) || {}).textContent || t("Back");
  const b = el(`<button type="button" class="peekback" id="peekBack">‹ ${esc(t("Back to {view}", { view: name }))}</button>`);
  b.onclick = () => { peekDrop(); go(view); };
  document.body.append(b); PEEK.pill = b; PEEK.back = view;
}
function peekDrop() { if (PEEK.pill) PEEK.pill.remove(); PEEK.pill = null; PEEK.back = null; }
/** (called by go) a view other than the page overview, reached by hand, ends the offer to go back. */
function peekGo(v) { if (PEEK.pill && v !== "pages") peekDrop(); }
document.addEventListener("click", (e) => {
  const p = e.target.closest && e.target.closest("[data-peek]"), j = e.target.closest && e.target.closest("[data-jump]");
  if (p) { e.preventDefault(); e.stopPropagation(); openCapture(Number(p.dataset.peek)); }
  else if (j) { e.preventDefault(); e.stopPropagation(); jumpToPage(Number(j.dataset.jump) || 0, Number(j.dataset.jumpscan) || 0); }
}, true);
