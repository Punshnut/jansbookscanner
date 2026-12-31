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

/** A small window with one or more fields instead of the question of the browser: resolves {id: text}, or null when it is left. It lies on top of everything, also of the page window. */
function askFields({ title, text = "", fields, yes = t("Save") }) {
  return new Promise((resolve) => {
    const from = document.activeElement, d = el(`<dialog class="askd" aria-labelledby="askdT"><form method="dialog"><h3 id="askdT">${esc(title)}</h3>${text ? `<p class="hint">${esc(text)}</p>` : ""}
      ${fields.map((f, i) => `<label>${fields.length > 1 || f.label !== title ? esc(f.label) : ""}<input name="${esc(f.id)}" value="${esc(f.value == null ? "" : f.value)}" placeholder="${esc(f.hint || "")}" aria-label="${esc(f.label)}" autocomplete="off" ${f.number ? 'inputmode="numeric"' : ""} ${f.list && f.list.length ? `list="askdL${i}"` : ""}></label>${f.list && f.list.length ? `<datalist id="askdL${i}">${f.list.map((x) => `<option value="${esc(x)}">`).join("")}</datalist>` : ""}`).join("")}
      <div class="row"><button type="button" class="b" data-no>${esc(t("Cancel"))}</button><button class="b pri">${esc(yes)}</button></div></form></dialog>`);
    const done = (v) => { d.remove(); if (from && from.isConnected) from.focus(); resolve(v); };
    d.onkeydown = (e) => e.stopPropagation(); d.oncancel = (e) => { e.preventDefault(); done(null); }; d.querySelector("[data-no]").onclick = () => done(null);
    d.onclick = (e) => { if (e.target === d) done(null); };
    d.querySelector("form").onsubmit = (e) => { e.preventDefault(); done(Object.fromEntries(fields.map((f) => [f.id, d.querySelector(`[name="${f.id}"]`).value]))); };
    document.body.append(d); d.showModal(); d.querySelector("input").select();
  });
}
/** One text, like prompt(): the words, or null. */
const askText = async (title, value = "", more = {}) => { const r = await askFields({ title, fields: [{ id: "v", label: title, value, ...more }] }); return r && r.v; };
/** Series and tags of one book, or of several at once: there an empty field changes nothing, and tags are added to those a book has. */
async function askSeries(books) {
  const all = (await askQuiet("projects")) || [], many = books.length > 1, mine = books.map((n) => all.find((x) => x.name === n) || { name: n }), one = mine[0], split = (x) => String(x || "").split(",").map((s) => s.trim()).filter(Boolean);
  const r = await askFields({ title: t("Series and tags"), text: many ? t("Empty fields stay as they are.") : bookTitle(one.name), fields: [
    { id: "series", label: t("Series"), value: many ? "" : one.series, list: [...new Set(all.map((x) => x.series).filter(Boolean))].sort() },
    { id: "tags", label: many ? t("Tags to add, separated by commas") : t("Tags, separated by commas"), value: many ? "" : one.keywords }] });
  if (!r) return false;
  for (const b of mine) {
    const body = many ? { ...(r.series.trim() ? { series: r.series.trim() } : {}), ...(r.tags.trim() ? { keywords: [...new Set([...split(b.keywords), ...split(r.tags)])].join(", ") } : {}) } : { series: r.series.trim(), keywords: r.tags.trim() };
    if (Object.keys(body).length) await api(`projects/${encodeURIComponent(b.name)}`, "PATCH", { metadata: body });
  }
  return true;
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
