"use strict";
// Several separate scans of one book. Every scan is a project of its own (nothing in scanning or export knows about the others); here they are
// shown as one book: one entry in the project list and the library, a switch for the scans of the open book, and a way to add another one.

/** Start another scan of the book of the open project: asks for a name, makes the project, and goes to scanning or to the import. */
async function addScan(source, from) {
  const book = from || S.project; if (!book) return;
  const n = (S.info && S.info.scans ? S.info.scans.length : 1) + 1;
  const label = await askText(t("Name of the new scan"), t("Scan {n}", { n })); if (label === null) return;
  let info;
  try { info = await api(`projects/${encodeURIComponent(book)}/scans`, "POST", { action: "add", label: label.trim(), source }); } catch { return; }
  await fillProjSel().catch(() => {});
  setProject(info.name); await refreshInfo();
  toast(t("A new scan of this book is ready: {name}", { name: bookTitle(info.name) }), "ok");
  go(source === "import" ? "import" : "scan");
}
/** The menu of "+" and of the scan chips: another scan with the camera or from files, rename, make it a book of its own. */
function scanMenu(x, y) { ctxMenu(scanItems(), x, y); }
function scanItems() {
  const here = S.project, many = S.info && S.info.scans && S.info.scans.length > 1;
  return [
    { label: t("Another scan with the camera"), run: () => addScan("scan") },
    { label: t("Another scan from photos or a PDF"), run: () => addScan("import") },
    "-", { label: t("Rename this scan …"), run: async () => {
      const cur = (S.info && S.info.scans || []).find((m) => m.name === here), v = await askText(t("Name of the new scan"), scanLabel(cur && cur.label, 1)); if (v === null) return;
      await api(`projects/${encodeURIComponent(here)}`, "PATCH", { metadata: { scan_label: v.trim() } }); await fillProjSel().catch(() => {}); await refreshInfo(); paintScanSwitch(); tabPaint && tabPaint();
    } },
    { label: t("Make this scan a book of its own"), off: !many, run: async () => { await api(`projects/${encodeURIComponent(here)}/scans`, "POST", { action: "detach" }); await fillProjSel().catch(() => {}); await refreshInfo(); paintScanSwitch(); tabPaint && tabPaint(); } },
  ];
}
/** In the second row of the navigation: the scans of the open book (when it has more than one, or when the book is set up for it). */
function paintScanSwitch() {
  const old = $("#scanSw"); if (old) old.remove();
  const bar = $("#subnav");
  const scans = (S.project && S.info && S.info.scans) || [];
  const on = scans.length > 1 || (S.info && S.info.settings && S.info.settings.multi_scan);
  if (!bar || !on || !["pages", "read", "issues", "export", "scan", "import"].includes(S.view)) return;
  const sw = el(`<span id="scanSw" class="scansw" role="group" aria-label="${esc(t("Scans of this book"))}">${scans.map((m, i) => `<button type="button" data-n="${esc(m.name)}" class="${m.name === S.project ? "on" : ""}" title="${esc(t("{n} pages", { n: m.pages }))}">${esc(scanLabel(m.label, i + 1))}</button>`).join("")}<button type="button" class="plus" aria-label="${esc(t("Add another scan"))}" title="${esc(t("Add another scan"))}">+</button></span>`);
  bar.append(sw); bar.classList.remove("hidden");
  sw.onclick = async (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.classList.contains("plus")) { const r = b.getBoundingClientRect(); return scanMenu(r.left, r.bottom + 4); }
    if (b.dataset.n === S.project) return;
    setProject(b.dataset.n); await refreshInfo(); go(S.view);
  };
}
/** The scans of one book as rows (project list): name, pages, last, and the buttons of a book. */
function scanRowsHtml(items) {
  return `<div class="scanrows">${items.map((p) => `<div class="scanrow" data-proj="${esc(p.name)}"><span class="sl">${esc(p._label)}${p.scan_source === "import" ? ` <small>${esc(t("imported"))}</small>` : ""}</span>
    <span class="hint">${esc(t("{n} pages", { n: p.pages }))} · ${esc(p.last || "-")}${p.size_mb ? " · " + esc(fmtMB(p.size_mb)) : ""}</span>
    <span class="btns"><button class="b sm" data-a="scan" data-p="${esc(p.name)}">${esc(t("Scan"))}</button><button class="b sm" data-a="pages" data-p="${esc(p.name)}">${esc(t("Pages"))}</button><button class="b sm" data-a="export" data-p="${esc(p.name)}">${esc(t("Export"))}</button>
    <button class="b ic sm" data-a="bin" data-p="${esc(p.name)}" title="${esc(t("Put into the bin"))}" aria-label="${esc(t("Put into the bin"))}">${ico("trash")}</button></span></div>`).join("")}</div>`;
}
