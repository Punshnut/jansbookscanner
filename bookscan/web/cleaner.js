"use strict";
// Free up space: what goes (left) out of which books (right), on every disk, with the room it gives before anything is deleted. A book opens up into its own
// kinds, so that single things can be spared; the lock keeps a book out of every clean-up. The server measures (core/freeing.py), here it is only added up.
const CLN = { plan: null, kinds: new Set(["small", "temp", "pdfparts"]), books: null, spare: new Set(), open: new Set(), left: true, logs: false, busy: "" };
const CLN_SETS = () => [["quick", t("Temporary files"), ["small", "temp", "pdfparts"]], ["more", t("+ computed page pictures"), ["small", "temp", "pdfparts", "reads", "render"]], ["all", t("Everything that can be rebuilt"), ["small", "temp", "pdfparts", "reads", "render", "ocr", "processed"]]];
const CLN_NAMES = () => ({ small: t("Odds and ends"), temp: t("Temporary files"), pdfparts: t("PDF blocks"), reads: t("Tables, formulas and pictures read"), render: t("Computed page pictures"), ocr: t("Text recognition"), processed: t("Straightened pages"),
  pdf_color: t("Finished PDF: {k}", { k: t("color") }), pdf_gray: t("Finished PDF: {k}", { k: t("gray") }), pdf_bw: t("Finished PDF: {k}", { k: t("black and white") }), files_rest: t("Other finished files (text, EPUB, pictures)"), aside: t("Doubles and second shots set aside") });
/** What a thing is and what happens without it. */
const CLN_WHAT = () => ({ small: t("Older copies of the database, remains of the program and of the file manager. Nothing is missing without them."), temp: t("Diagnostic pictures, previews and thumbnails. Not needed, they are made again when they are looked at."), pdfparts: t("Prepared pieces of the PDFs. Without them only the next export takes longer."),
  reads: t("What was read in tables, formulas and pictures. The next export reads it again."), render: t("Made from your raw pictures for the PDFs, not the scans themselves. The next export makes them again."), ocr: t("The text read on the pages. Search and text view stay empty until the pages are read again; your corrections stay."),
  processed: t("The scans made flat and straight. The page view is missing them until the next export makes them again, which takes long for big books."), pdf_color: t("Cannot be opened any more until the next export writes it again."), pdf_gray: t("Cannot be opened any more until the next export writes it again."), pdf_bw: t("Cannot be opened any more until the next export writes it again."),
  files_rest: t("Missing until the next export writes them again."), aside: t("Shots that a better one replaced. The book does not need them, but they are gone for good.") });
const CLN_FILES = ["pdf_color", "pdf_gray", "pdf_bw", "files_rest"];

const clnFree = (b) => !b.kept && !b.busy;                                       // may it be cleaned at all?
const clnTakes = (b, k) => clnFree(b) && CLN.kinds.has(k) && CLN.books.has(b.name) && !CLN.spare.has(b.name + "|" + k) && !!b.cells[k];
/** Adds up what is chosen: {mb, s, disks: {name: mb}, books: [[book, kinds]]}. */
function clnSum() {
  const out = { mb: 0, s: 0, disks: {}, books: [], kinds: new Set() };
  const add = (disk, mb) => { out.mb += mb; out.disks[disk] = (out.disks[disk] || 0) + mb; };
  for (const b of CLN.plan.books) {
    const mine = CLN.plan.kinds.filter((k) => clnTakes(b, k));
    for (const k of mine) { add(b.cells[k].disk, b.cells[k].mb); out.s += b.cells[k].s; out.kinds.add(k); }
    if (mine.length) out.books.push([b, mine]);
  }
  if (CLN.left) for (const l of CLN.plan.leftovers) add(l.disk, l.mb);
  if (CLN.logs) add(CLN.plan.logs.disk, CLN.plan.logs.mb);
  return out;
}
/** What it costs to do without a kind, for the chosen books. */
function clnCost(k) {
  const what = CLN_WHAT()[k];
  if (k === "aside") return `<small class="gone">${esc(what)}</small>`;
  const s = CLN.plan.books.filter((b) => clnFree(b) && CLN.books.has(b.name) && b.cells[k]).reduce((n, b) => n + b.cells[k].s, 0);
  return `<small>${esc(what)}${s >= 30 ? ` <b>${esc(t("the next export takes {t} longer", { t: mins(s) }))}</b>` : ""}</small>`;
}
function drawCleaner(box) {
  const p = CLN.plan, names = CLN_NAMES(), sum = clnSum(), many = p.disks.length > 1, diskOf = (d) => d || t("This computer");
  const avail = (k) => p.books.filter((b) => clnFree(b) && CLN.books.has(b.name) && !CLN.spare.has(b.name + "|" + k) && b.cells[k]).reduce((n, b) => n + b.cells[k].mb, 0);
  const of = (b) => p.kinds.filter((k) => clnTakes(b, k)).reduce((n, k) => n + b.cells[k].mb, 0);
  const shown = p.kinds.filter((k) => p.books.some((b) => b.cells[k])), preset = CLN_SETS().find(([, , ks]) => shown.every((k) => ks.includes(k) === CLN.kinds.has(k)));
  const kindRow = (k) => `<label class="clrow"><input type="checkbox" data-k="${k}" ${CLN.kinds.has(k) ? "checked" : ""}><span class="cln">${esc(names[k])}${clnCost(k)}</span><span class="clmb">${fmtMB(avail(k))}</span></label>`;
  const bookRow = (b) => {
    const ks = p.kinds.filter((k) => b.cells[k]), open = CLN.open.has(b.name), all = Object.values(b.cells).reduce((n, c) => n + c.mb, 0);
    return `<div class="clbook ${clnFree(b) ? "" : "off"}"><div class="clrow"><button class="stog" data-open="${esc(b.name)}" aria-expanded="${open}" aria-label="${esc(t("Show what is inside"))}">${open ? "▾" : "▸"}</button>
        <label><input type="checkbox" data-b="${esc(b.name)}" ${CLN.books.has(b.name) && clnFree(b) ? "checked" : ""} ${clnFree(b) ? "" : "disabled"}><span class="cln">${esc(b.title)}<small>${esc([many ? diskOf(b.disk) : "", b.raw.gone ? t("raw pictures deleted") : "", b.kept ? t("kept on purpose") : b.busy ? t("busy") : ""].filter(Boolean).join(" · "))}</small></span></label>
        <span class="clmb">${clnFree(b) ? fmtMB(of(b)) : ""}<small>${esc(t("of {s}", { s: fmtMB(all) }))}</small></span>
        <button class="b ic sm ${b.kept ? "on" : ""}" data-keep="${esc(b.name)}" aria-pressed="${b.kept}" title="${esc(t("Never clean up this book"))}" aria-label="${esc(t("Never clean up this book"))}">${ico("lock")}</button></div>
      ${open ? `<div class="clcells">${ks.map((k) => `<label class="clrow"><input type="checkbox" data-c="${esc(b.name)}|${k}" ${clnTakes(b, k) ? "checked" : ""} ${clnFree(b) ? "" : "disabled"}><span class="cln">${esc(names[k])}${many && b.cells[k].disk !== b.disk ? `<small>${esc(diskOf(b.cells[k].disk))}</small>` : ""}</span><span class="clmb">${fmtMB(b.cells[k].mb)}</span></label>`).join("")}</div>` : ""}</div>`;
  };
  const able = p.books.filter(clnFree), every = able.length && able.every((b) => CLN.books.has(b.name));
  const left = p.leftovers.reduce((n, l) => n + l.mb, 0);
  const diskRow = (d) => {
    const mb = sum.disks[d.name] || 0, gb = (mb * 1.048576) / 1000, w = (x) => ((100 * x) / (d.total_gb || 1)).toFixed(2), after = d.free_gb + gb;
    return `<div class="cldisk"><div><b>${esc(diskOf(d.name))}</b><span>${esc(gb >= 0.05 ? t("{a} GB free, afterwards {b} GB", { a: diskGb(d.free_gb), b: after >= 100 ? Math.round(after) : after.toFixed(1) }) : t("{g} GB free", { g: diskGb(d.free_gb) }))}</span></div>
      <div class="sbar big" role="img" aria-label="${esc(diskOf(d.name))}"><i class="used" style="width:${w(Math.max(0, d.total_gb - d.free_gb - gb))}%"></i><i class="won" style="width:${gb >= 0.05 ? w(Math.max(gb, d.total_gb / 250)) : 0}%"></i></div></div>`;
  };
  setHtml(box, `<div class="row"><b>${esc(t("Free up space"))}</b><span class="sp"></span><div class="seg" role="group" aria-label="${esc(t("What goes"))}">${CLN_SETS().map((s) => `<button type="button" data-set="${s[0]}" class="${preset && preset[0] === s[0] ? "on" : ""}" aria-pressed="${!!preset && preset[0] === s[0]}">${esc(s[1])}</button>`).join("")}</div></div>
    <div class="clcols"><section><h4>${esc(t("What goes"))}</h4><div class="clrow clstay"><span class="cllock" aria-hidden="true">${ico("lock")}</span><span class="cln">${esc(t("Raw pictures of your scans"))}<small>${esc(t("Everything is made from them, every export needs them. They are never cleaned up along with the rest, only one by one and with a question of their own."))}</small></span><span class="clmb">${fmtMB(p.books.reduce((n, b) => n + b.raw.mb, 0))}<button class="b sm" data-raw ${CLN.busy ? "disabled" : ""}>${esc(t("Delete…"))}</button></span></div>${shown.map(kindRow).join("")}
        ${left ? `<label class="clrow"><input type="checkbox" data-left ${CLN.left ? "checked" : ""}><span class="cln">${esc(t("Remains of moves that were cut off"))}</span><span class="clmb">${fmtMB(left)}</span></label>` : ""}
        ${p.logs.mb ? `<label class="clrow"><input type="checkbox" data-logs ${CLN.logs ? "checked" : ""}><span class="cln">${esc(t("Logs of the program, older than {n} days", { n: p.logs.days }))}<small>${esc(t("Only needed to look for errors."))}</small></span><span class="clmb">${fmtMB(p.logs.mb)}</span></label>` : ""}</section>
      <section><h4><label><input type="checkbox" data-every ${every ? "checked" : ""}> ${esc(t("Out of which books"))}</label>${many ? `<span class="cldisks">${p.disks.map((d) => { const mine = able.filter((b) => b.disk === d.name); return mine.length ? `<button type="button" class="b sm ${mine.every((b) => CLN.books.has(b.name)) ? "on" : ""}" data-disk="${esc(d.name)}">${esc(diskOf(d.name))}</button>` : ""; }).join("")}</span>` : ""}</h4>${p.books.map(bookRow).join("")}</section></div>
    <div class="clfoot"><div class="cldiskbox">${p.disks.map(diskRow).join("")}</div>
      <div class="clgo"><span class="hint" role="status">${esc(CLN.busy || (!sum.mb ? t("Nothing chosen") : sum.s >= 30 ? t("The next exports take about {t} longer together", { t: mins(sum.s) }) : ""))}</span><button class="b pri" data-go ${CLN.busy || !sum.mb ? "disabled" : ""}>${esc(t("Free up {s}", { s: fmtMB(sum.mb) }))}</button></div></div>`);
  const ev = box.querySelector("[data-every]"); if (ev) ev.indeterminate = !every && able.some((b) => CLN.books.has(b.name));
}
const flip = (set, x, on) => (on ? set.add(x) : set.delete(x));
/** Puts the tool into `box`. `fresh`: measure again. */
async function paintCleaner(box, fresh = true) {
  if (fresh || !CLN.plan) {
    if (!CLN.plan) box.innerHTML = `<b>${esc(t("Free up space"))}</b> <span class="spin"></span>`;
    const plan = await api("cleanup/plan").catch(() => null); if (!plan || !box.isConnected) return;
    plan.books = plan.books.filter((b) => Object.keys(b.cells).length);
    CLN.plan = plan; if (!CLN.books) CLN.books = new Set(plan.books.map((b) => b.name));
  }
  drawCleaner(box);
  box.onchange = (e) => {
    const x = e.target, d = x.dataset;
    if (d.k) flip(CLN.kinds, d.k, x.checked);
    else if (d.b) flip(CLN.books, d.b, x.checked);
    else if ("every" in d) CLN.books = new Set(x.checked ? CLN.plan.books.map((b) => b.name) : []);
    else if ("left" in d) CLN.left = x.checked;
    else if ("logs" in d) CLN.logs = x.checked;
    else if (d.c) {                                                                // one thing of one book: ticking it brings its kind and its book along, for this book only
      const [name, k] = d.c.split("|");
      if (x.checked) {
        if (!CLN.kinds.has(k)) { CLN.kinds.add(k); CLN.plan.books.forEach((b) => b.name !== name && CLN.spare.add(b.name + "|" + k)); }
        if (!CLN.books.has(name)) { CLN.books.add(name); CLN.plan.kinds.forEach((o) => o !== k && CLN.spare.add(name + "|" + o)); }
        CLN.spare.delete(d.c);
      } else CLN.spare.add(d.c);
    } else return;
    if (d.k && x.checked) CLN.plan.books.forEach((b) => CLN.spare.delete(b.name + "|" + d.k));       // a kind ticked on the left counts for all chosen books again
    if (d.b && x.checked) CLN.plan.kinds.forEach((k) => CLN.spare.delete(d.b + "|" + k));
    const at = [...box.querySelectorAll("input")].indexOf(x);
    drawCleaner(box); const again = box.querySelectorAll("input")[at]; if (again) again.focus({ preventScroll: true });
  };
  box.onclick = async (e) => {
    const b = e.target.closest("button"); if (!b || CLN.busy) return;
    const d = b.dataset;
    if (d.set) { CLN.kinds = new Set(CLN_SETS().find((s) => s[0] === d.set)[2]); CLN.spare.clear(); return drawCleaner(box); }
    if (d.open) { flip(CLN.open, d.open, !CLN.open.has(d.open)); return drawCleaner(box); }
    if ("disk" in d) { const mine = CLN.plan.books.filter((x) => x.disk === d.disk && clnFree(x)), on = !mine.every((x) => CLN.books.has(x.name)); mine.forEach((x) => flip(CLN.books, x.name, on)); return drawCleaner(box); }
    if (d.keep) {
      const x = CLN.plan.books.find((y) => y.name === d.keep);
      try { x.kept = (await api(`projects/${encodeURIComponent(d.keep)}/cleanup`, "POST", { keep: !x.kept })).kept; } catch { return; }
      return drawCleaner(box);
    }
    if ("go" in d) return runCleaner(box);
    if ("raw" in d) return rawDialog(box);
  };
}
async function runCleaner(box) {
  const sum = clnSum(), names = CLN_NAMES(), gone = sum.kinds.has("aside"), before = Object.fromEntries(CLN.plan.disks.map((d) => [d.name, d.free_gb]));
  const ok = await askConfirm({ title: t("Free up {s}?", { s: fmtMB(sum.mb) }), yes: t("Free up {s}", { s: fmtMB(sum.mb) }), danger: gone || CLN_FILES.some((k) => sum.kinds.has(k)),
    text: [sum.books.length ? (sum.books.length === 1 ? sum.books[0][0].title : t("{n} books", { n: sum.books.length })) + ": " + [...sum.kinds].map((k) => names[k]).join(", ") + "." : "", CLN.logs ? t("Logs of the program, older than {n} days", { n: CLN.plan.logs.days }) + "." : "", gone ? t("What was set aside cannot be made again.") : "", t("Raw pictures, pages, corrections and notes always stay.")].filter(Boolean).join(" ") });
  if (!ok) return;
  let freed = 0, failed = 0, n = 0;
  for (const [b, kinds] of sum.books) {                                          // book by book: a busy one is left out, the others go on
    CLN.busy = t("Clearing {i} of {n}", { i: ++n, n: sum.books.length }); if (box.isConnected) drawCleaner(box);
    const r = await fetch(`/api/projects/${encodeURIComponent(b.name)}/cleanup`, { method: "POST", headers: { "Content-Type": "application/json", "X-JBS": "1" }, body: JSON.stringify({ kinds }) }).then((x) => (x.ok ? x.json() : null)).catch(() => null);
    if (r) freed += r.freed_mb; else failed++;
  }
  if (CLN.left && CLN.plan.leftovers.length) { const r = await api("cleanup/leftovers", "POST", {}).catch(() => null); if (r) freed += r.freed_mb; }
  if (CLN.logs) { const r = await api("cleanup/logs", "POST", {}).catch(() => null); if (r) freed += r.freed_mb; CLN.logs = false; }
  CLN.busy = "";
  toast(t("Freed {n}", { n: fmtMB(freed) }) + (failed ? " · " + t("{n} books were busy", { n: failed }) : ""), failed ? "warn" : "ok");
  if (box.isConnected) await viewStorage();
  const won = CLN.plan.disks.reduce((s, d) => s + d.free_gb - (before[d.name] ?? d.free_gb), 0);          // what the disks say themselves
  if (freed > 1000 && won < freed / 2000) toast(t("The system has not given all of it back yet: snapshots, for example those of Time Machine, can hold deleted files for up to a day."), "warn");
}

// ---- the raw pictures: the only thing here that cannot be made again. Two windows: first the finished books are looked at, then every point is confirmed.
const RAWDEL = { seen: {} };
async function rawDialog(box) {
  RAWDEL.seen = {};
  const books = CLN.plan.books.filter((b) => b.raw.mb >= 0.05), why = { never: t("no finished PDF yet: export the book first"), away: t("the disk with the finished files is not connected") };
  openModal(`<div class="rawdel"><h2 id="rawT">${esc(t("Delete raw pictures for good"))}</h2>
    <p><b>${esc(t("There is no way back."))}</b> ${esc(t("Without the raw pictures a book cannot be exported again, corrected or completed. If something is missing or badly legible, it has to be scanned again, and for that you need the printed book."))}</p>
    <p>${esc(t("What you then have are the finished files alone. If they are damaged or lost and no copy lies elsewhere, the book is lost. We strongly recommend to copy them to another disk first, best together with an archive (.jbs), which holds the raw pictures too."))}</p>
    <p>${esc(t("There is no hurry: you can come back here at any time and delete them later."))}</p>
    <h3>${esc(t("Which books?"))}</h3><div class="rawlist">${books.map((b) => `<div class="rawbook"><label><input type="checkbox" data-rb="${esc(b.name)}" ${b.raw.why_not || b.busy ? "disabled" : ""}><span class="cln">${esc(b.title)}<small>${esc(b.raw.why_not ? why[b.raw.why_not] : b.busy ? t("busy") : "")}</small></span><span class="clmb">${fmtMB(b.raw.mb)}</span></label><div class="rawlook" data-look="${esc(b.name)}"></div></div>`).join("") || `<div class="hint">${esc(t("No raw pictures left."))}</div>`}</div>
    <div class="row rawgo"><span class="sp"></span><button class="b pri" data-rno>${esc(t("Cancel"))}</button><button class="b" data-rnext disabled>${esc(t("Continue…"))}</button></div></div>`);
  const m = $("#modalBody"), next = m.querySelector("[data-rnext]"); m.querySelector("[data-rno]").focus({ preventScroll: true });
  const chosen = () => [...m.querySelectorAll("[data-rb]:checked")].map((x) => x.dataset.rb), ready = () => { const c = chosen(); next.disabled = !c.length || !c.every((n) => RAWDEL.seen[n]); };
  m.querySelector("[data-rno]").onclick = () => closeModal();
  m.querySelector(".rawlist").onchange = async (e) => {                            // a ticked book shows its finished files and what the last check found
    const name = e.target.dataset.rb, at = [...m.querySelectorAll("[data-look]")].find((x) => x.dataset.look === name); if (!name) return;
    if (!e.target.checked) { at.innerHTML = ""; return ready(); }
    if (!RAWDEL.seen[name]) { ready(); at.innerHTML = `<span class="spin"></span>`; RAWDEL.seen[name] = await api(`projects/${encodeURIComponent(name)}/rawgone`).catch(() => null); }
    const r = RAWDEL.seen[name]; if (!r || !e.target.checked) { at.innerHTML = ""; if (!r) e.target.checked = false; return ready(); }
    const open = r.checks.filter((i) => !i.ok);
    at.innerHTML = `<div class="row">${r.files.map((f) => `<a class="b sm" target="_blank" rel="noopener" href="/api/projects/${encodeURIComponent(name)}/files/${encodeURIComponent(f.name)}">${esc(t("Look through {f}", { f: f.name.slice(name.length + 1) }))}</a>`).join("")}<span class="hint">${esc(t("{n} pages, written {d}", { n: r.pages, d: new Date(Math.max(...r.files.map((f) => f.at)) * 1000).toLocaleDateString(document.documentElement.lang || []) }))}</span></div>
      ${open.map((i) => `<div class="rawopen">${esc(["front_cover", "back_cover", "spine", "imprint"].includes(i.key) ? t("Not found: {x}", { x: HANDOVER()[i.key](i) }) : HANDOVER()[i.key](i))}</div>`).join("") || `<div class="rawfine">${esc(t("The check found nothing missing. It cannot replace your own look."))}</div>`}
      <small class="hint">${esc(r.archive ? t("An archive with the raw pictures lies beside the finished files, from {d}.", { d: new Date(r.archive * 1000).toLocaleDateString(document.documentElement.lang || []) }) : t("There is no archive with the raw pictures yet."))}</small>`;
    ready();
  };
  next.onclick = () => rawConfirm(box, chosen());
}
function rawConfirm(box, names) {
  const of = (n) => CLN.plan.books.find((b) => b.name === n), mb = names.reduce((s, n) => s + of(n).raw.mb, 0), open = names.filter((n) => RAWDEL.seen[n].checks.some((i) => !i.ok));
  const points = [["looked", t("I have looked through the finished files from the first to the last page. They are complete and legible, and I am satisfied with them.")],
    ["copies", t("I have saved the finished files in another place, or I knowingly do without a copy.")],
    ["final", t("I know that the raw pictures cannot be brought back and that a book with faults would have to be scanned again.")],
    ["liability", t("I delete them on my own responsibility. jbs comes without any warranty; as far as the law allows, its authors are not liable if something turns out to be missing or damaged.")]];
  openModal(`<div class="rawdel"><h2>${esc(t("Last question before deleting"))}</h2>
    <p>${esc(t("The raw pictures of these books are deleted for good ({s}):", { s: fmtMB(mb) }))}</p><ul>${names.map((n) => `<li><b>${esc(of(n).title)}</b></li>`).join("")}</ul>
    ${open.length ? `<p class="rawopen">${esc(t("The check still has open points here: {x}", { x: open.map((n) => of(n).title).join(", ") }))}</p>` : ""}
    <div class="rawpoints">${points.map(([k, text]) => `<label><input type="checkbox" data-rc="${k}"><span>${esc(text)}</span></label>`).join("")}</div>
    <p>${esc(t("If you are not sure, cancel. You can come back at any time. After the next click there is no way back."))}</p>
    <div class="row rawgo"><button class="b" data-rback>${esc(t("Back"))}</button><span class="sp"></span><button class="b pri" data-rno>${esc(t("Cancel"))}</button><button class="b bad" data-rdel disabled>${esc(t("Delete raw pictures for good"))}</button></div></div>`);
  const m = $("#modalBody"), del = m.querySelector("[data-rdel]"), ticks = [...m.querySelectorAll("[data-rc]")]; m.querySelector("[data-rno]").focus({ preventScroll: true });
  m.querySelector(".rawpoints").onchange = () => (del.disabled = !ticks.every((x) => x.checked));
  m.querySelector("[data-rno]").onclick = () => closeModal(); m.querySelector("[data-rback]").onclick = () => rawDialog(box);
  del.onclick = async () => {
    del.disabled = true; m.querySelectorAll("button,input").forEach((x) => (x.disabled = true)); let freed = 0, done = 0;
    for (const n of names) {                                                      // a book that is busy or has changed meanwhile says so and keeps its pictures
      const r = await api(`projects/${encodeURIComponent(n)}/rawgone`, "POST", { token: RAWDEL.seen[n].token, confirmed: ticks.map((x) => x.dataset.rc) }).catch(() => null);
      if (r) { freed += r.freed_mb; done++; }
    }
    closeModal(); if (done) toast(t("Raw pictures deleted, {s} freed", { s: fmtMB(freed) }), "ok");
    if (box.isConnected) await viewStorage();
  };
}
