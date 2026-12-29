"use strict";
// Storage: how much space each book takes, sorted into what must stay, what can be made again and the rest;
// a book opens up into its folders and files, and what can be made again can be cleared piece by piece.

const fmtMB = (x) => (x >= 1024 ? (x / 1024).toFixed(1) + " GB" : x >= 10 ? Math.round(x) + " MB" : x >= 0.1 ? x.toFixed(1) + " MB" : x > 0 ? Math.max(1, Math.round(x * 1024)) + " KB" : "0");
const KIND = () => ({ keep: t("kept"), rebuild: t("can be made again"), aside: t("set aside"), links: t("no space of its own"), mixed: "", other: "", more: "" });
/** A thin bar split in what is kept, what can be made again and the rest. */
const splitBar = (kept, rebuild, other) => {
  const sum = kept + rebuild + other || 1;
  return `<span class="sbar" role="img" aria-label="${esc(t("kept {a}, can be made again {b}, other {c}", { a: fmtMB(kept), b: fmtMB(rebuild), c: fmtMB(other) }))}"><i class="k" style="width:${(100 * kept) / sum}%"></i><i class="r" style="width:${(100 * rebuild) / sum}%"></i><i class="o" style="width:${(100 * other) / sum}%"></i></span>`;
};
const STORE_NAMES = () => ({ raw: t("Raw pictures"), pdf: t("Finished files"), cache: t("Work files (cache)"), pages: t("Pages in book order"), backup: t("Backups"), duplicates: t("Doubles set aside"), alternates: t("Second shots set aside"),
  debug: t("Diagnostic pictures"), calibration: t("Calibration"), "project.db": t("Database"), "events.jsonl": t("Log"), render: t("Computed page pictures"), processed: t("Straightened pages"), geometry: t("Page geometry"), ocr: t("Text recognition"), pdfparts: t("PDF blocks"), thumbs: t("Thumbnails") });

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
  // a bar for every disk that is connected; the one with the most books first
  const diskBar = (x) => {
    const all = x.total_gb * 954 || 1, w = (mb) => ((100 * mb) / all).toFixed(2), rest = Math.max(0, 100 - (100 * (x.free_gb * 954 + x.kept_mb + x.rebuild_mb + x.other_mb)) / all);
    return `<div class="diskrow"><div class="row"><b>${esc(x.name || t("This computer"))}</b><span class="hint">${esc(x.ok ? t("{g} GB free of {t} GB", { g: diskGb(x.free_gb), t: x.total_gb }) : t("not connected"))}</span></div>
      ${x.ok ? `<div class="sbar big" role="img" aria-label="${esc(x.name || t("The disk"))}"><i class="k" style="width:${w(x.kept_mb)}%"></i><i class="r" style="width:${w(x.rebuild_mb)}%"></i><i class="o" style="width:${w(x.other_mb)}%"></i><i class="used" style="width:${rest.toFixed(2)}%"></i></div>` : ""}</div>`;
  };
  const onDisks = d.projects.some((p) => p.disk);
  setHtml(v, `<h2>${esc(t("Storage"))}</h2>
    <div class="card"><div class="row"><b>${esc(t("jbs uses {u} in {n} books", { u: fmtMB(d.used_mb), n: d.projects.length }))}</b><span class="hint">${esc(t("{a} can be made again", { a: fmtMB(d.rebuild_mb) }))}</span></div>
      ${d.disks.map(diskBar).join("")}
      <div class="hint legend"><span><i class="k"></i> ${esc(t("kept (raw pictures, database, finished files, backups)"))}</span><span><i class="r"></i> ${esc(t("can be made again (work files)"))}</span><span><i class="o"></i> ${esc(t("other"))}</span><span><i class="used"></i> ${esc(t("other things on the disk"))}</span><span><i class="free"></i> ${esc(t("free"))}</span></div></div>
    <div class="card" id="cleaner" style="margin-top:14px"></div>
    <div class="card" id="places" style="margin-top:14px"></div>
    <div class="card" style="margin-top:14px"><div class="stbooks">${d.projects.map((p) => `<div class="sbook" data-book="${esc(p.name)}">
      <div class="srow2 head"><div class="sl"><button class="stog" data-sbook aria-expanded="false" aria-label="${esc(t("Show what is inside"))}">▸</button><b class="snm" title="${esc(p.name)}">${esc(bookTitle(p.name))}</b>${p.name === S.project ? `<span class="stag keep">${esc(t("open"))}</span>` : ""}${onDisks ? `<span class="stag">${esc(p.disk || t("This computer"))}</span>` : ""}${p.raw_gone ? `<span class="stag">${esc(t("raw pictures deleted"))}</span>` : ""}${p.finished ? `<span class="stag" title="${esc(p.finished.path)}">${esc(t("finished files on {name}", { name: p.finished.disk || t("This computer") }) + (p.finished.away ? " · " + t("not connected") : ""))}</span>` : ""}${p.work ? `<span class="stag" title="${esc(p.work.path)}">${esc(t("work files on {name}", { name: p.work.disk || t("This computer") }) + (p.work.away ? " · " + t("not connected") : ""))}</span>` : ""}</div>
        ${splitBar(p.kept_mb, p.rebuild_mb, p.other_mb)}<span class="smb"><b>${fmtMB(p.total_mb)}</b></span>
        <span class="sact"><small class="hint">${esc(t("{a} can be made again", { a: fmtMB(p.rebuild_mb) }))}</small><button class="b" data-slight="${esc(p.name)}" ${p.rebuild_mb > 0 ? "" : "disabled"}>${esc(t("Clear temporary files"))}</button><button class="b ic" data-smove="${esc(p.name)}" title="${esc(t("Move…"))}" aria-label="${esc(t("Move…"))}">${ico("folder")}</button></span></div>
      <div class="sdetail hidden"></div></div>`).join("") || `<div class="empty">${esc(t("No books yet."))}</div>`}</div></div>`);
  paintPlaces($("#places", v)); const cleaned = paintCleaner($("#cleaner", v));
  v.onclick = async (e) => {
    const mv = e.target.closest("[data-smove]"); if (mv) return moveBook(mv.dataset.smove);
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
  };
  await cleaned;
}
