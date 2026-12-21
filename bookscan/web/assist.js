"use strict";
// Help while the book is still here: go through the flagged pages one by one, correct a page number at once,
// and teach the program which keys a foot pedal or a remote sends.

// ---------------------------------------------------------------- pedal and remote
const KEY_DEFAULTS = { shot: "PageDown", again: "PageUp" };
function pedalKeys() {
  try { return { ...KEY_DEFAULTS, ...JSON.parse(localStorage.getItem("pedalKeys") || "{}") }; } catch { return { ...KEY_DEFAULTS }; }
}
const isKey = (what, e) => e.key === pedalKeys()[what];
/** Press the pedal once for each of the two actions; what it sends is remembered in this browser. */
function teachKeys() {
  let waiting = null;
  const rows = () => [["shot", t("Capture")], ["again", t("Take the last page again")]];
  const paint = () => {
    openModal(`<div class="row"><h2 style="margin:0">${esc(t("Pedal and remote"))}</h2><span class="sp"></span><button class="b" id="pkClose">${esc(t("Close"))}</button></div>
      <p class="hint">${esc(t("A page-turner pedal or a remote types keys. Choose what to teach, then press the pedal."))}</p>
      ${rows().map(([id, name]) => `<div class="row"><b class="sp">${esc(name)}</b><kbd>${esc(waiting === id ? t("press it now …") : pedalKeys()[id])}</kbd><button class="b" data-teach="${id}">${esc(t("Learn"))}</button></div>`).join("")}
      <div class="row" style="margin-top:10px"><button class="b" id="pkReset">${esc(t("Back to the usual keys"))}</button></div>`);
    $("#pkClose").onclick = done;
    $("#pkReset").onclick = () => { localStorage.removeItem("pedalKeys"); paint(); };
    document.querySelectorAll("[data-teach]").forEach((b) => (b.onclick = () => { b.blur(); waiting = b.dataset.teach; paint(); }));
  };
  const learn = (e) => {
    if (!waiting || !$("#pkClose")) { if (!$("#pkClose")) removeEventListener("keydown", learn, true); return; }
    e.preventDefault(); e.stopImmediatePropagation();
    if (e.key !== "Escape") localStorage.setItem("pedalKeys", JSON.stringify({ ...pedalKeys(), [waiting]: e.key }));
    waiting = null; paint();
  };
  const done = () => { removeEventListener("keydown", learn, true); closeModal(); };
  addEventListener("keydown", learn, true);
  paint();
}

// ---------------------------------------------------------------- the flagged pages, one after another
/** A card in the scan view, once the scan stands and something was noticed. */
function paintReviewCard(run) {
  const box = $("#reviewCard"); if (!box) return;
  const n = run ? 0 : adviceGroups().length;
  if (setHtml(box, n ? `<div class="card"><b>${esc(t("{n} findings to look at", { n }))}</b><div class="row" style="margin-top:8px"><button class="b pri" id="rvGo">${esc(t("Go through them"))}</button></div></div>` : "") && n) $("#rvGo").onclick = () => review(0);
}
function review(at) {
  const list = adviceGroups(), g = list[at];
  if (!g) { closeModal(); toast(t("All looked at"), "ok"); return paintScan(); }
  const texts = [...new Map(g.items.map((i) => [i.code, i])).values()].map((i) => issueText(i));
  openModal(`<div class="review" id="review"><div class="row"><h2 style="margin:0">${esc(g.label ? t("Page {n}", { n: g.label }) : t("Position {n}", { n: g.pos }))}</h2><span class="hint">${at + 1} / ${list.length}</span><span class="sp"></span><button class="b" id="rvClose">${esc(t("Close"))}</button></div>
    <img class="big" alt="" src="/api/${P("images/raw/" + g.scan)}?w=1400">
    ${texts.map((x) => `<div><b>${esc(x.message)}</b> <span class="hint">${esc(x.action)}</span></div>`).join("")}
    <div class="row" style="margin-top:10px"><button class="b pri" id="rvOk">${esc(t("It is fine"))} <kbd>G</kbd></button><button class="b" id="rvAgain">${esc(t("Retake"))} <kbd>X</kbd></button><button class="b" id="rvLater">${esc(t("Later"))} <kbd>→</kbd></button></div></div>`);
  $("#rvClose").onclick = closeModal;
  $("#rvLater").onclick = () => review(at + 1);
  $("#rvOk").onclick = async () => { S.advice = await api(P("advice/scan/dismiss"), "POST", { scan: g.scan }); paintAdvice(); review(at); };
  $("#rvAgain").onclick = () => { closeModal(); retake(g.pos); };
}
addEventListener("keydown", (e) => {
  if (!$("#review") || $("#modal").classList.contains("hidden") || e.ctrlKey || e.metaKey || e.altKey) return;
  const id = { g: "#rvOk", x: "#rvAgain", ArrowRight: "#rvLater", Escape: "#rvClose" }[e.key.length === 1 ? e.key.toLowerCase() : e.key];
  if (!id) return;
  e.preventDefault(); e.stopImmediatePropagation(); if (!e.repeat) $(id).click();
}, true);

// ---------------------------------------------------------------- the last page number, corrected at once
async function fixNumber() {
  const book = S.project, pages = await api(P("pages"));
  const pg = [...pages].reverse().find((x) => x.label);
  if (!pg || book !== S.project) return;
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Correct the page number"))}</h2><span class="sp"></span><button class="b" onclick="closeModal()">${esc(t("Close"))}</button></div>
    <img class="big" alt="" style="max-height:60vh;width:auto;max-width:100%" src="/api/${P("images/page/" + pg.key)}?w=1400">
    <div class="row" style="margin-top:10px"><label>${esc(t("Printed page number"))}<input id="fnVal" size="8" value="${esc(pg.label)}"></label><button class="b pri" id="fnSave">${esc(t("Save"))}</button></div>`);
  const save = async () => { await api(P(`pages/${pg.pos}/label`), "POST", { label: $("#fnVal").value }); closeModal(); toast(t("Saved"), "ok"); await refreshInfo(); };
  $("#fnSave").onclick = save;
  $("#fnVal").onkeydown = (e) => { if (e.key === "Enter") save(); };
  $("#fnVal").select();
}
