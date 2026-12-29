"use strict";
// After the scan: what happens now, in three lines (scan, check, files), each with its state, and one button for all that is left.

/** The task of the open book that does the check or makes the files, running before waiting. */
function planJob(kinds) {
  const mine = (S.jobs || []).filter((j) => j.project === S.project && kinds.includes(j.kind) && !j.cancel);
  return mine.find((j) => j.state === "running") || mine.find((j) => j.state === "queued");
}

function paintAfterScan() {
  const d = $("#doneCard"); if (!d) return;
  const r = RN.book === S.project ? RN.data : null, chk = planJob(["check"]), exp = planJob(["export"]), sum = S.doneSummary;
  const show = !(S.scan || {}).running && S.info && S.info.pages && (sum || chk || exp);
  d.classList.toggle("hidden", !show);
  if (!show) return void setHtml(d, "");
  const missing = GAP.data.gaps.reduce((n, g) => n + g.numbers.length, 0), looked = r && r.check, behind = r && r.stale.length;
  const pace = sum && sum.minutes >= 0.5 ? t("{m} min, {r} captures per minute", { m: Math.round(sum.minutes), r: (sum.captures / sum.minutes).toFixed(1) }) : "";
  const line = (done, name, facts) => `<li class="${done ? "yes" : ""}"><b>${esc(name)}</b><br>${esc(facts.filter(Boolean).join(" · "))}</li>`;
  const checked = looked && looked.done && !chk;
  const rows = [
    line(true, t("Scan"), [t("{n} pages", { n: S.info.pages }), sum && sum.captures ? pace : "", missing ? t("{n} pages are missing", { n: missing }) : t("No gaps in the page numbers"), (S.info.todo || []).some((i) => i.kind === "unfinished") && S.info.last_label ? t("Lay the book open after printed page {l}.", { l: S.info.last_label }) : ""]),
    line(checked, t("Check"), [chk ? jobSay(chk) : checked ? (looked.findings ? t("{n} findings to look at", { n: looked.findings }) : t("No findings")) : exp && (exp.params || {}).check ? t("with the files") : t("not checked since the last capture")]),
    line(r && !behind && !exp, t("Files"), [exp ? jobSay(exp) : !r ? "…" : behind ? t("Not in the files yet") + ": " + changeLines(r.stale).join(", ") : t("All files are up to date"), !exp && behind && r.est_s ? `≈ ${mins(r.est_s)}` : ""])];
  const auto = chk && chk.state === "queued" && (chk.params || {}).auto, free = !exp && (!chk || auto);
  const groups = behind ? ["pdf", "text"].filter((g) => (r.stale_by[g] || []).length).join(",") : "";
  const make = free && behind ? `<button class="b pri" data-renew="${groups}" data-stay="1"${checked ? "" : ` data-check="1"`}>${esc(checked ? t("Renew the files") : t("Check and make the files"))}</button>` : "";
  const only = free && !checked ? `<button class="b" data-plan="check">${esc(make ? t("Only check") : t("Check now"))}</button>` : "";
  setHtml(d, `<b>${esc(t("What happens now"))}</b><ul class="steps" style="margin-top:8px">${rows.join("")}</ul>${make && !checked ? `<p class="hint">${esc(t("The check comes first, then the files are made. What is finished already is kept."))}</p>` : ""}
    <div class="row" style="margin-top:8px">${make}${only}<button class="b" data-plan="${checked && looked.findings ? "issues" : "pages"}">${esc(checked && looked.findings ? t("Show the findings") : t("View pages"))}</button></div>`);
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-plan]"); if (!b) return;
  if (b.dataset.plan !== "check") return go(b.dataset.plan);
  b.disabled = true;
  try { await api(P("jobs"), "POST", { kind: "check" }); toast(t("Check running …")); } catch (err) { toast(tsrv(err.message), "bad"); b.disabled = false; }
});
setInterval(() => { if (S.view === "scan" && !(S.scan || {}).running) paintAfterScan(); }, 1000);
