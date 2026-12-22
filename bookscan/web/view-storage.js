"use strict";
// Storage: how much space each book takes, sorted into what must stay, what can be made again and the rest;
// a book opens up into its folders and files, and what can be made again can be cleared piece by piece.

const fmtMB = (x) => (x >= 1024 ? (x / 1024).toFixed(1) + " GB" : x >= 10 ? Math.round(x) + " MB" : x > 0 ? x.toFixed(1) + " MB" : "0");
const KIND = () => ({ keep: t("kept"), rebuild: t("can be made again"), aside: t("set aside"), links: t("no space of its own"), mixed: "", other: "", more: "" });
/** A thin bar split in what is kept, what can be made again and the rest. */
const splitBar = (kept, rebuild, other) => {
  const sum = kept + rebuild + other || 1;
  return `<span class="sbar" role="img" aria-label="${esc(t("kept {a}, can be made again {b}, other {c}", { a: fmtMB(kept), b: fmtMB(rebuild), c: fmtMB(other) }))}"><i class="k" style="width:${(100 * kept) / sum}%"></i><i class="r" style="width:${(100 * rebuild) / sum}%"></i><i class="o" style="width:${(100 * other) / sum}%"></i></span>`;
};
const STORE_NAMES = () => ({ raw: t("Raw pictures"), pdf: t("Finished files"), cache: t("Work files (cache)"), pages: t("Pages in book order"), backup: t("Backups"), duplicates: t("Doubles set aside"), alternates: t("Second shots set aside"),
  debug: t("Diagnostic pictures"), calibration: t("Calibration"), "project.db": t("Database"), "events.jsonl": t("Log"), render: t("Page renderings"), processed: t("Straightened pages"), geometry: t("Page geometry"), ocr: t("Text recognition"), pdfparts: t("PDF blocks"), thumbs: t("Thumbnails") });

function storeRow(n, depth, book) {
  const label = n.kind === "more" ? t("… {n} more", { n: n.count }) : STORE_NAMES()[n.name] || n.name;
  const tag = KIND()[n.kind] ? `<span class="stag ${n.kind}">${esc(KIND()[n.kind])}</span>` : "";
  const clear = n.kind === "rebuild" && n.key ? `<button class="b" data-sclear="${esc(n.key)}" data-book="${esc(book)}" title="${esc(n.note || "")}">${esc(t("Clear"))}</button>` : "";
  const aside = n.kind === "aside" && depth === 0 && n.mb > 0 && ["duplicates", "alternates"].includes(n.name) ? `<button class="b ic sm" data-saside="${esc(n.name)}" data-book="${esc(book)}" data-mb="${n.mb}" title="${esc(t("Delete for good"))}" aria-label="${esc(t("Delete for good"))}">${ico("trash")}</button>` : "";
  const open = n.children && n.children.length ? `<button class="stog" data-stog aria-expanded="false" aria-label="${esc(t("Show what is inside"))}">▸</button>` : `<span class="stog"></span>`;
  return `<div class="srow2 d${depth}"><div class="sl">${open}<span class="snm">${esc(label)}${n.dir || n.kind === "more" ? "" : ""}</span>${tag}${n.note ? `<small class="hint">${esc(t(n.note))}</small>` : ""}</div><span class="smb">${fmtMB(n.mb)}</span><span class="sact">${clear}${aside}</span></div>
    ${n.children && n.children.length ? `<div class="skids hidden">${n.children.map((c) => storeRow(c, depth + 1, book)).join("")}</div>` : ""}`;
}

async function viewStorage() {
  const v = $("#v-storage");
  if (!v.dataset.html) v.innerHTML = `<div class="card"><span class="spin"></span></div>`;
  let d; try { d = await api("storage"); } catch (e) { v.innerHTML = `<div class="card bad">${esc(tsrv(e.message))}</div>`; return; }
  const other = d.projects.reduce((s, p) => s + p.other_mb, 0), kept = d.projects.reduce((s, p) => s + p.kept_mb, 0);
  const diskMB = d.disk_gb * 1024, freeMB = d.free_gb * 1024;
  setHtml(v, `<h2>${esc(t("Storage"))}</h2>
    <div class="card"><div class="row"><b>${esc(t("jbs uses {u} in {n} books", { u: fmtMB(d.used_mb), n: d.projects.length }))}</b><span class="hint">${esc(t("{a} of it can be made again · {g} GB free of {t} GB", { a: fmtMB(d.rebuild_mb), g: d.free_gb, t: Math.round(d.disk_gb) }))}</span><span class="sp"></span>
      <button class="b" id="stLight">${esc(t("Clear temporary files in all books"))}</button></div>
      <div class="sbar big" style="margin-top:10px" role="img" aria-label="${esc(t("The disk"))}"><i class="k" style="width:${(100 * kept) / diskMB}%"></i><i class="r" style="width:${(100 * d.rebuild_mb) / diskMB}%"></i><i class="o" style="width:${(100 * other) / diskMB}%"></i><i class="used" style="width:${Math.max(0, 100 - (100 * freeMB) / diskMB - (100 * d.used_mb) / diskMB)}%"></i></div>
      <div class="hint legend"><span><i class="k"></i> ${esc(t("kept (raw pictures, database, finished files, backups)"))}</span><span><i class="r"></i> ${esc(t("can be made again (work files)"))}</span><span><i class="o"></i> ${esc(t("other"))}</span><span><i class="used"></i> ${esc(t("other things on the disk"))}</span><span><i class="free"></i> ${esc(t("free"))}</span></div></div>
    <div class="card" style="margin-top:14px"><div class="stbooks">${d.projects.map((p) => `<div class="sbook" data-book="${esc(p.name)}">
      <div class="srow2 head"><div class="sl"><button class="stog" data-sbook aria-expanded="false" aria-label="${esc(t("Show what is inside"))}">▸</button><b class="snm" title="${esc(p.name)}">${esc(bookTitle(p.name))}</b>${p.name === S.project ? `<span class="stag keep">${esc(t("open"))}</span>` : ""}</div>
        ${splitBar(p.kept_mb, p.rebuild_mb, p.other_mb)}<span class="smb"><b>${fmtMB(p.total_mb)}</b></span>
        <span class="sact"><small class="hint">${esc(t("{a} can be made again", { a: fmtMB(p.rebuild_mb) }))}</small><button class="b" data-slight="${esc(p.name)}" ${p.rebuild_mb > 0 ? "" : "disabled"}>${esc(t("Clear temporary files"))}</button></span></div>
      <div class="sdetail hidden"></div></div>`).join("") || `<div class="empty">${esc(t("No books yet."))}</div>`}</div></div>`);
  v.onclick = async (e) => {
    const tog = e.target.closest("[data-sbook]");
    if (tog) {                                                   // a book opens up into its folders
      const box = tog.closest(".sbook"), det = box.querySelector(".sdetail"), on = tog.getAttribute("aria-expanded") !== "true";
      tog.setAttribute("aria-expanded", on); tog.textContent = on ? "▾" : "▸"; det.classList.toggle("hidden", !on);
      if (on && !det.dataset.done) {
        det.innerHTML = `<span class="spin"></span>`;
        try { const tr = await api(`projects/${encodeURIComponent(box.dataset.book)}/storage`); det.innerHTML = tr.parts.map((n) => storeRow(n, 1, box.dataset.book)).join(""); det.dataset.done = 1; }
        catch (err) { det.innerHTML = `<span class="bad">${esc(tsrv(err.message))}</span>`; }
      }
      return;
    }
    const sub = e.target.closest("[data-stog]");
    if (sub) { const kids = sub.closest(".srow2").nextElementSibling; if (kids && kids.classList.contains("skids")) { const on = sub.getAttribute("aria-expanded") !== "true"; sub.setAttribute("aria-expanded", on); sub.textContent = on ? "▾" : "▸"; kids.classList.toggle("hidden", !on); } return; }
    const one = e.target.closest("[data-sclear]");
    if (one) {
      one.disabled = true;
      try { const r = await api(`projects/${encodeURIComponent(one.dataset.book)}/cleanup`, "POST", { parts: [one.dataset.sclear] }); toast(t("Freed {n}", { n: fmtMB(r.freed_mb) }), "ok"); viewStorage(); }
      catch (err) { toast(tsrv(err.message), "bad"); one.disabled = false; }
      return;
    }
    const gone = e.target.closest("[data-saside]");
    if (gone) {
      const ok = await askConfirm({ title: t("Delete what was set aside?"), text: t("{size} of pictures set aside will be deleted from the disk. The pages of the book stay. The next export will not look at them again.", { size: fmtMB(+gone.dataset.mb) }), yes: t("Delete for good"), danger: true });
      if (!ok) return;
      gone.disabled = true;
      try { const r = await api(`projects/${encodeURIComponent(gone.dataset.book)}/cleanup`, "POST", { aside: [gone.dataset.saside] }); toast(t("Freed {n}", { n: fmtMB(r.freed_mb) }), "ok"); viewStorage(); }
      catch (err) { toast(tsrv(err.message), "bad"); gone.disabled = false; }
      return;
    }
    const light = e.target.closest("[data-slight]");
    if (light) {
      light.disabled = true;
      try { const r = await api(`projects/${encodeURIComponent(light.dataset.slight)}/cleanup`, "POST", { level: "light" }); toast(t("Freed {n}", { n: fmtMB(r.freed_mb) }), "ok"); viewStorage(); }
      catch (err) { toast(tsrv(err.message), "bad"); light.disabled = false; }
      return;
    }
    if (e.target.closest("#stLight")) {
      let freed = 0, failed = 0;
      for (const p of d.projects) { try { freed += (await api(`projects/${encodeURIComponent(p.name)}/cleanup`, "POST", { level: "light" })).freed_mb; } catch { failed++; } }
      toast(t("Freed {n}", { n: fmtMB(freed) }) + (failed ? " · " + t("{n} books were busy", { n: failed }) : ""), failed ? "warn" : "ok"); viewStorage();
    }
  };
}
