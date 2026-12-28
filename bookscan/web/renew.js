"use strict";
// The bar that leads from an edit to finished files: what is not in them yet, one button that makes only that anew, the progress (the floating bar
// of the running work takes its place), and at the end the word that everything is up to date.

const RN = { data: null, book: "", timer: 0, waits: false, done: 0, shut: "", open: false };
const RN_VIEWS = ["pages", "read", "edit", "issues"];                 // the export view has its card, the scan view its own work

/** Asked again shortly after an edit; several edits in a row ask once. */
function renewSoon(ms = 700) { clearTimeout(RN.timer); RN.timer = setTimeout(renewLoad, ms); }
async function renewLoad() {
  const book = S.project; if (!book || (S.scan || {}).running) return;
  const r = await fetch("/api/" + P("renew"), { headers: { "X-JBS": "1" } }).then((x) => (x.ok ? x.json() : null)).catch(() => null);
  if (!r || book !== S.project) return;
  const behind = r.stale.length > 0;
  if (RN.waits && !behind && !renewing()) { RN.waits = false; RN.done = Date.now(); setTimeout(paintRenew, 12500); }
  if (behind) RN.done = 0;
  RN.data = r; RN.book = book;
  if (S.view === "scan") paintAfterScan();
  document.querySelectorAll(".exportBadge").forEach((x) => x.classList.toggle("hidden", !behind));
  paintRenew();
}
const renewing = () => (S.jobs || []).some((j) => j.project === S.project && j.kind === "export" && (j.state === "running" || j.state === "queued"));
function renewStarted() { RN.waits = true; paintRenew(); }

/** New captures nobody has looked at as a whole yet: the files are made after the check. */
const unchecked = (r) => !!(r && r.check && !r.check.done);

function paintRenew() {
  const bar = $("#renew"); if (!bar) return;
  const r = RN.book === S.project ? RN.data : null, lines = r ? changeLines(r.stale) : [], mark = r ? JSON.stringify(r.stale) : "";
  const fresh = RN.done && Date.now() - RN.done < 12000;
  const show = r && RN_VIEWS.includes(S.view) && !(S.scan || {}).running && !renewing() && (fresh || (lines.length && RN.shut !== mark));
  bar.classList.toggle("hidden", !show);
  requestAnimationFrame(() => document.documentElement.style.setProperty("--renew", show ? bar.offsetHeight + 8 + "px" : "0px"));      // messages in a narrow window stand above it
  if (!show) return void setHtml(bar, "");
  const close = `<button class="x" data-rn="shut" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button>`;
  if (!lines.length) {
    const c = r.redact_check, doubt = c && c.doubt.length;
    bar.className = doubt ? "warn" : "ok";
    return void setHtml(bar, `<span class="rn-t"><b>${esc(t("All files are up to date"))}</b>${c ? `<span class="hint">${esc(redactSay(c))}</span>` : ""}</span><button class="b" data-rn="files">${esc(t("Show"))}</button>${close}`);
  }
  const groups = ["pdf", "text"].filter((g) => (r.stale_by[g] || []).length).join(",");
  bar.className = r.cleared ? "bad" : "warn";
  setHtml(bar, `<button class="rn-t ${RN.open ? "open" : ""}" data-rn="more" aria-expanded="${RN.open}"><b>${esc(r.cleared ? t("Blacked out: the finished files showed it and were removed") : t("Not in the files yet"))}</b><span class="hint">${esc(lines.join(" · "))}${r.est_s ? ` <span class="rn-s">≈ ${esc(mins(r.est_s))}</span>` : ""}</span></button>
    <button class="b pri" data-renew="${groups}" data-stay="1"${unchecked(r) ? ` data-check="1"` : ""}>${esc(unchecked(r) ? t("Check and make the files") : r.cleared ? t("Make the files again") : t("Renew the files"))}</button>${close}`);
}
/** What the look into the new files found out about the blacked-out areas. */
function redactSay(c) {
  const at = [...new Set(c.doubt.map((d) => d.pos))].filter(Boolean);
  return !c.doubt.length ? t("Blacked out: {n} areas looked at in every new PDF, black and without text", { n: c.areas })
    : at.length ? t("Blacked out: please look at positions {n}, it could not be confirmed there", { n: ranges(at) }) : t("Blacked out: a new PDF could not be opened for the check");
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-rn]"); if (!b) return;
  if (b.dataset.rn === "shut") { RN.shut = JSON.stringify((RN.data || {}).stale || []); RN.done = 0; }
  else if (b.dataset.rn === "more") RN.open = !RN.open;
  else if (b.dataset.rn === "files") { RN.done = 0; closeModal(); return go("export"); }
  paintRenew();
});
