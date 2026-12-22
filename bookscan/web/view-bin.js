"use strict";
// The bin for books: a book put there only drops out of the lists (its folder stays where it is); from the bin it can come back
// or be deleted for good. Both ways ask first, in a small dialog.

/** A small question with two buttons; resolves true for "yes". */
function askConfirm({ title, text, yes, danger = false }) {
  return new Promise((resolve) => {
    openModal(`<div class="ask" role="alertdialog" aria-labelledby="askT"><h3 id="askT" style="margin-top:0">${esc(title)}</h3><p>${esc(text)}</p>
      <div class="row" style="justify-content:flex-end;gap:8px"><button class="b" id="askNo">${esc(t("Cancel"))}</button><button class="b ${danger ? "bad" : "pri"}" id="askYes">${esc(yes)}</button></div></div>`);
    const done = (v) => { closeModal(); resolve(v); };
    $("#askNo").onclick = () => done(false); $("#askYes").onclick = () => done(true); $("#askNo").focus();
  });
}

/** Put a book into the bin (from the project overview or the library). */
async function binBook(name, title) {
  const ok = await askConfirm({ title: t("Put \"{name}\" into the bin?", { name: title || niceName(name) }), text: t("The book stays where it is on the disk and can be taken out of the bin again."), yes: t("Put into the bin") });
  if (!ok) return false;
  try { await api(`projects/${encodeURIComponent(name)}/bin`, "POST", {}); } catch (e) { toast(tsrv(e.message), "bad"); return false; }
  if (S.project === name) { S.project = null; localStorage.removeItem("project"); S.info = null; }
  toast(t("In the bin: {name}", { name: title || niceName(name) }), "ok", { label: t("Undo"), fn: async () => { await api(`bin/${encodeURIComponent(name)}/restore`, "POST", {}).catch(() => {}); fillProjSel().catch(() => {}); if (S.view === "projects") viewProjects(); if (S.view === "library") viewLibrary(); } });
  fillProjSel().catch(() => {});
  return true;
}

/** The question before the whole bin is emptied: every book with its size, and how much room that frees. */
function askEmptyBin(items, total) {
  return new Promise((resolve) => {
    openModal(`<div class="ask wide" role="alertdialog" aria-labelledby="askT"><h3 id="askT" style="margin-top:0">${esc(t("Empty the bin?"))}</h3>
      <p>${esc(t("These {n} books are deleted from the disk for good: raw pictures, pages and finished files. This cannot be undone.", { n: items.length }))}</p>
      <div class="rlist askl">${items.map((b) => `<div class="rrow"><span></span><span class="rt"><b>${esc(b.title)}</b><small>${esc(t("{n} pages", { n: b.pages }))}</small></span><em>${esc(fmtMB(b.size_mb))}</em></div>`).join("")}
        <div class="rrow total"><span></span><span class="rt"><b>${esc(t("Frees up"))}</b></span><em>${esc(fmtMB(total))}</em></div></div>
      <div class="row" style="justify-content:flex-end;gap:8px;margin-top:14px"><button class="b" id="askNo">${esc(t("Cancel"))}</button><button class="b bad" id="askYes">${esc(t("Delete all for good"))}</button></div></div>`);
    const done = (x) => { closeModal(); resolve(x); };
    $("#askNo").onclick = () => done(false); $("#askYes").onclick = () => done(true); $("#askNo").focus();
  });
}

async function viewBin() {
  const v = $("#v-bin");
  if (!v.dataset.html) v.innerHTML = `<div class="card"><span class="spin"></span></div>`;
  let data; try { data = await api("bin"); } catch (e) { v.innerHTML = `<div class="card bad">${esc(tsrv(e.message))}</div>`; return; }
  const list = data.items, days = data.days;
  const when = (s) => (s ? new Date(s * 1000).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "");
  setHtml(v, `<h2>${esc(t("Bin"))}</h2><p class="hint">${esc(t("Books in the bin are not listed anywhere. Their folders are still on the disk until you delete them for good."))}</p>
    <div class="card"><div class="row binhead"><b>${esc(list.length ? t("{n} books · {s}", { n: list.length, s: fmtMB(data.total_mb) }) : t("The bin is empty."))}</b><span class="sp"></span>
      <label class="binauto">${esc(t("Empty by itself after"))}<select id="binDays">${[[0, t("never")], [7, t("7 days")], [14, t("14 days")], [30, t("30 days")], [90, t("90 days")]].map(([d, l]) => `<option value="${d}" ${d === days ? "selected" : ""}>${esc(l)}</option>`).join("")}${[0, 7, 14, 30, 90].includes(days) ? "" : `<option value="${days}" selected>${esc(t("{n} days", { n: days }))}</option>`}</select></label>
      <button class="b bad" id="binEmpty" ${list.length ? "" : "disabled"}>${esc(t("Empty the bin …"))}</button></div>
    ${list.map((b) => `<div class="qrow" data-name="${esc(b.name)}"><span class="qn"></span><span class="qt"><span class="qh"><b>${esc(b.title)}</b></span><small>${esc(t("{n} pages", { n: b.pages }))} · ${esc(fmtMB(b.size_mb))} · ${esc(t("in the bin since {d}", { d: when(b.at) }))}${b.purge_at ? " · " + esc(t("deleted by itself on {d}", { d: when(b.purge_at) })) : ""}</small></span>
      <span class="qa"><button class="b" data-restore="${esc(b.name)}">${esc(t("Take out"))}</button><button class="b bad ic" data-purge="${esc(b.name)}" title="${esc(t("Delete for good …"))}" aria-label="${esc(t("Delete for good …"))}">${ico("trash")}</button></span></div>`).join("")}</div>`);
  $("#binDays").onchange = async () => {
    try { await api("settings", "PATCH", { settings: { bin_days: Number($("#binDays").value) } }); toast(Number($("#binDays").value) ? t("The bin empties itself after {n} days", { n: $("#binDays").value }) : t("The bin is not emptied by itself"), "ok"); viewBin(); }
    catch (err) { toast(tsrv(err.message), "bad"); }
  };
  $("#binEmpty").onclick = async () => {
    if (!(await askEmptyBin(list, data.total_mb))) return;
    try {
      const r = await api("bin/empty", "POST", { confirm: true, names: list.map((b) => b.name) });
      toast(t("Deleted {n} books, freed {s}", { n: r.deleted.length, s: fmtMB(r.freed_mb) }) + (r.kept.length ? " · " + t("{n} were busy", { n: r.kept.length }) : ""), r.kept.length ? "warn" : "ok");
    } catch (err) { toast(tsrv(err.message), "bad"); }
    viewBin();
  };
  v.onclick = async (e) => {
    const r = e.target.closest("[data-restore]"), d = e.target.closest("[data-purge]");
    if (r) { await api(`bin/${encodeURIComponent(r.dataset.restore)}/restore`, "POST", {}).catch((err) => toast(tsrv(err.message), "bad")); toast(t("Taken out of the bin"), "ok"); fillProjSel().catch(() => {}); viewBin(); }
    if (d) {
      const b = list.find((x) => x.name === d.dataset.purge);
      const ok = await askConfirm({ title: t("Delete \"{name}\" for good?", { name: b.title }), text: t("The whole folder ({s}) is removed from the disk: raw pictures, pages and finished files. This cannot be undone.", { s: fmtMB(b.size_mb) }), yes: t("Delete for good"), danger: true });
      if (!ok) return;
      try { await api(`bin/${encodeURIComponent(b.name)}/purge`, "POST", { confirm: true }); toast(t("Deleted: {name}", { name: b.title }), "ok"); } catch (err) { toast(tsrv(err.message), "bad"); }
      viewBin();
    }
  };
}
