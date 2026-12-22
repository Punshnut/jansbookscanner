"use strict";
// Check and repair: small repairers say what they would change; the sure ones are done by themselves ("auto"), the
// rest is asked. Afterwards it says what is out of date and offers an export of just that.

/** One finding as a row: tick, what, why, how sure. */
const repairRow = (f) => `<label class="rrow ${f.certain ? "sure" : ""}"><input type="checkbox" data-id="${esc(f.id)}" ${f.certain ? "checked" : ""}>
  <span class="rt"><b>${esc(t(f.title, f.params))}</b><small>${esc(t(f.detail, f.params))}</small></span>
  <em>${esc(f.certain ? t("sure") : t("please check"))}</em></label>`;

const OUTPUT_NAME = () => ({ PDF: "PDF", EPUB: "EPUB", text: t("full text"), contents: t("table of contents"), "page labels": t("page labels") });

/** The panel: looks first (changes nothing), then applies what is ticked. */
async function openRepair() {
  if (!need()) return;
  openModal(`<h2 style="margin-top:0">${esc(t("Check and repair"))}</h2><div id="rpBox"><span class="spin"></span> ${esc(t("Looking at the book …"))}</div>`);
  const box = $("#rpBox");
  let plan;
  try { plan = await api(P("repair")); } catch (e) { box.innerHTML = `<p class="bad">${esc(tsrv(e.message))}</p>`; return; }
  const draw = (plan, result) => {
    const sure = plan.findings.filter((f) => f.certain), rest = plan.findings.filter((f) => !f.certain);
    const outs = plan.outputs.map((o) => OUTPUT_NAME()[o] || o).join(", ");
    box.innerHTML = (result ? `<div class="card rdone" role="status"><b>${esc(result.applied.length ? t("{n} changes made", { n: result.applied.length }) : t("Nothing was changed"))}</b>
        ${result.failed.length ? `<div class="bad">${result.failed.map((x) => esc(t(x.title, x.params) + ": " + tsrv(x.error))).join("<br>")}</div>` : ""}
        ${result.applied.length ? `<div class="row"><button class="b" id="rpUndo">${esc(t("Take back"))}</button>${(result.stale || []).length ? `<button class="b pri" id="rpExport">${esc(t("Export again"))}</button>${Object.values(result.stale_by || {}).some((x) => !x.length) ? `<button class="b" id="rpPart">${esc((result.stale_by.pdf || []).length ? t("Renew the PDFs only") : t("Renew full text, contents and EPUB only"))}</button>` : ""}<span class="hint">${esc(t("Out of date now: {what}", { what: changeLines(result.stale).join(" · ") }))}</span>` : ""}</div>` : ""}</div>` : "")
      + (plan.findings.length ? `<p class="hint">${esc(plan.mode === "ask" ? t("Mode: ask. Nothing is changed without a tick.") : t("Mode: auto. What is sure may be done by itself; the rest is asked."))}</p>
        <div class="rlist">${sure.length ? `<h3>${esc(t("Sure ({n})", { n: sure.length }))}</h3>${sure.map(repairRow).join("")}` : ""}${rest.length ? `<h3>${esc(t("Please check ({n})", { n: rest.length }))}</h3>${rest.map(repairRow).join("")}` : ""}</div>
        <div class="row" style="margin-top:12px"><button class="b pri" id="rpGo">${esc(t("Apply ticked"))}</button><span class="hint" id="rpOut">${outs ? esc(t("Touches: {what}", { what: outs })) : ""}</span></div>`
        : `<div class="card empty">${esc(result ? t("Nothing more to repair.") : t("Nothing to repair: doubles, page numbers and order look right."))}</div>`)
      + (plan.last && !result ? `<div class="row" style="margin-top:10px"><span class="hint">${esc(t("Last run: {what}", { what: plan.last.titles.join(" · ") }))}</span><button class="b" id="rpUndo">${esc(t("Take back"))}</button></div>` : "");
    const go = $("#rpGo"), undo = $("#rpUndo");
    if (go) go.onclick = async () => {
      const ids = [...box.querySelectorAll("input[data-id]:checked")].map((x) => x.dataset.id);
      if (!ids.length) return toast(t("Tick what should be done"), "warn");
      go.disabled = true;
      try { const r = await api(P("repair/apply"), "POST", { ids }); await refreshInfo(); draw(await api(P("repair")), r); if (S.view === "pages") viewPages(); if (S.view === "export") viewExport(); } catch (e) { toast(tsrv(e.message), "bad"); go.disabled = false; }
    };
    if (undo) undo.onclick = async () => {
      try { const r = await api(P("repair/undo"), "POST", {}); toast(t("Taken back: {what}", { what: r.undone.join(" · ") }), "ok"); await refreshInfo(); draw(await api(P("repair"))); if (S.view === "pages") viewPages(); } catch (e) { toast(tsrv(e.message), "bad"); }
    };
    if ($("#rpPart")) $("#rpPart").onclick = async () => { closeModal(); await api(P("jobs"), "POST", { kind: "export", only: [(result.stale_by.pdf || []).length ? "pdf" : "text"] }).catch((e) => toast(tsrv(e.message), "bad")); go_("export"); };
    if ($("#rpExport")) $("#rpExport").onclick = async () => { closeModal(); await api(P("jobs"), "POST", { kind: "export" }).catch((e) => toast(tsrv(e.message), "bad")); go_("export"); };
  };
  draw(plan);
}
const go_ = (view) => (typeof go === "function" ? go(view) : null);
