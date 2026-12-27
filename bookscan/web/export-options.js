"use strict";
// The options of the export as one panel: presets on top (what do I want?), groups below (what, how exactly), and a search that opens a searchable list
// of all options with their groups as soon as you click into it. The inputs are the ones of the export view; this only arranges them and adds the
// settings of the reflowed PDF and of the text files.

const PRESETS = () => [
  ["archive", t("Archive"), t("All three PDFs, text recognised, nothing set anew"), { variants: ["color", "gray", "bw"], reflow: "off" }],
  ["screen", t("Reading on screen"), t("The text set anew in a screen format; the PDFs stay as you chose"), { reflow: "pages", reflow_format: "screen" }],
  ["phone", t("Phone"), t("One long page per chapter; the PDFs stay as you chose"), { reflow: "long" }],
  ["text", t("Text only"), t("The smallest PDF; the text files and the full text are the point"), { variants: ["bw"], reflow: "off" }],
];
/** Presets of one's own: the options of the export as they are now, under a name; kept in this browser. */
const OWN_KEYS = ["variants", "paper_clean", "reflow", "reflow_format", "reflow_size", "reflow_margin", "reflow_mode", "reflow_justify", "reflow_hyphenate", "reflow_marks", "ocr", "ocr_langs", "fulltext_frontmatter", "fulltext_chunks", "fulltext_chapters", "fulltext_page_marks", "own_page_sizes"];
const ownPresets = () => { try { return JSON.parse(localStorage.getItem("xpresets") || "[]"); } catch { return []; } };
const saveOwnPresets = (list) => localStorage.setItem("xpresets", JSON.stringify(list.slice(0, 12)));
const sameList = (a, b) => JSON.stringify([...(a || [])].sort()) === JSON.stringify([...(b || [])].sort());

function refineExportOptions(v, i) {
  const st = i.settings || {}, pdfRow = $("#xPdf", v), opts = v.querySelector(".xopts"), more = $("#xMore", v);
  if (!pdfRow || !opts) return;
  const save = (settings) => api(P(), "PATCH", { settings }).then(() => refreshInfo());
  const check = (key, label, on = st[key], hint = "") => `<label class="xo" data-text="${esc((label + " " + key + " " + hint).toLowerCase())}" style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" data-k="${key}" ${on ? "checked" : ""}> ${esc(label)}</label>`;
  const sel = (key, label, options) => `<label class="xo" data-text="${esc((label + " " + key).toLowerCase())}">${esc(label)}<select data-k="${key}">${options.map(([vv, l]) => `<option value="${esc(vv)}" ${String(st[key] ?? "") === vv ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  const num = (key, label, step, min, max) => `<label class="xo" data-text="${esc((label + " " + key).toLowerCase())}">${esc(label)}<input type="number" data-k="${key}" step="${step}" min="${min}" max="${max}" value="${st[key] ?? ""}" style="width:90px"></label>`;
  const active = (PRESETS().find(([, , , s]) => (!s.variants || sameList(s.variants, st.variants || ["color", "gray", "bw"])) && (s.reflow || "off") === (st.reflow || "off") && (!s.reflow_format || s.reflow_format === st.reflow_format)) || [])[0] || "custom";
  const chips = `<div class="xchips" role="group" aria-label="${esc(t("Presets"))}">${PRESETS().map(([id, label, tip]) => `<button type="button" class="chipb ${active === id ? "on" : ""}" data-preset="${id}" title="${esc(tip)}">${esc(label)}</button>`).join("")}<button type="button" class="chipb ${active === "custom" ? "on" : ""}" disabled>${esc(t("Custom"))}</button>${ownPresets().map((o, n) => `<button type="button" class="chipb own" data-own="${n}" title="${esc(t("Your preset"))}">${esc(o.name)}</button><button type="button" class="chipb xdel" data-delown="${n}" aria-label="${esc(t("Delete preset"))}" title="${esc(t("Delete preset"))}">×</button>`).join("")}<button type="button" class="chipb" id="xSavePreset" title="${esc(t("Keep the options as they are now as a preset of your own"))}">+ ${esc(t("Save as preset"))}</button></div>`;
  const group = (id, title, summary, body, open = false) => `<details class="xg" data-g="${id}" ${open ? "open" : ""}><summary><b>${esc(title)}</b><small data-sum="${id}">${esc(summary)}</small></summary><div class="xgb">${body}</div></details>`;
  const reflowOn = (st.reflow || "off") !== "off";
  const panel = el(`<div class="xpanel"><div class="xhead">${chips}<input id="xSearch" type="search" autocomplete="off" placeholder="${esc(t("Search options …"))}" aria-label="${esc(t("Search options …"))}"></div>
    <div class="xgroups">
      ${group("files", t("Files"), (st.variants || ["color", "gray", "bw"]).join(" + "), '<div class="row xrow" data-slot="files"></div>', true)}
      ${group("quality", t("Quality and text recognition"), `OCR ${st.ocr === false ? t("off") : st.ocr_langs || ""}`, '<div class="row xrow" data-slot="quality"></div>')}
      ${group("text", t("Text files"), [st.fulltext_frontmatter !== false && t("front matter"), st.fulltext_chunks !== false && t("chunks"), st.fulltext_chapters && t("chapter files")].filter(Boolean).join(", ") || t("plain"), `<div class="row xrow">${check("fulltext_frontmatter", t("Full text starts with the details of the book (YAML)"), st.fulltext_frontmatter !== false)}${check("fulltext_chunks", t("Text in chunks for search and notes (JSON lines)"), st.fulltext_chunks !== false)}${check("fulltext_chapters", t("One Markdown file per chapter"), !!st.fulltext_chapters)}${check("fulltext_page_marks", t("Printed page numbers visible in the full text"), !!st.fulltext_page_marks)}</div>`)}
      ${group("reflow", t("Reflowed PDF"), reflowOn ? `${st.reflow}, ${st.reflow_format || "a5"}` : t("off"), `<div class="row xrow">${sel("reflow", t("Set the text anew"), [["off", t("off")], ["pages", t("pages of a format of your choice")], ["long", t("one long page per chapter")], ["both", t("both")]])}${sel("reflow_format", t("Page format"), ["a4", "a5", "a6", "b5", "b6", "letter", "pocket", "screen"].map((x) => [x, x]))}${num("reflow_size", t("Type size (pt)"), 0.5, 7, 18)}${num("reflow_margin", t("Margin (mm)"), 1, 6, 40)}${check("reflow_justify", t("Justified"), st.reflow_justify !== false)}${check("reflow_hyphenate", t("Hyphenation"), st.reflow_hyphenate !== false)}${check("reflow_marks", t("Old printed page in the margin"), st.reflow_marks !== false)}</div><div class="hint">${esc(t("New page numbers, contents and references; the covers stay the scans. See the wiki: export."))}</div>`)}
      ${group("paper", t("Paper"), t(({ off: "Off", light: "Gentle", normal: "Normal", strong: "Strong" })[st.paper_clean || "light"]), `<div class="row xrow">${sel("paper_clean", t("Paper clean-up"), [["off", t("Off")], ["light", t("Gentle")], ["normal", t("Normal")], ["strong", t("Strong")]])}</div><p class="hint">${esc(t("Stains, tint, shading and the light halos around the print are evened out; the grain of the paper and the print itself stay. The raw pictures are never touched."))}</p>`)}
      ${group("extras", t("More files and what to compute"), "", '<div class="row xrow" data-slot="extras"></div>')}
    </div><div class="xnone hidden hint">${esc(t("No option matches."))}</div></div>`);
  const slot = (name) => panel.querySelector(`[data-slot="${name}"]`);
  const wrap = (node, text) => { node.classList.add("xo"); node.dataset.text = (text || node.textContent).toLowerCase(); return node; };
  slot("files").append(...[...pdfRow.children].filter((c) => c.tagName === "LABEL").map((c) => wrap(c)));
  for (const id of ["xOcr", "xOwn"]) { const l = $("#" + id, v)?.closest("label"); if (l) slot("quality").append(wrap(l)); }
  for (const id of ["xForce", "xVit", "xPages"]) { const l = $("#" + id, v)?.closest("label"); if (l) slot("extras").append(wrap(l)); }
  if (more) slot("extras").append(...[...more.children].filter((c) => c.tagName === "LABEL").map((c) => wrap(c)));
  pdfRow.id = "xPdf"; panel.querySelector('[data-slot="files"]').id = "xPdfSlot";
  // the old rows go; xPdf keeps existing as the container the handlers read from
  pdfRow.replaceChildren(); pdfRow.style.display = "none";
  slot("files").setAttribute("data-xpdf", "1");
  opts.replaceWith(panel); if (more) more.remove();
  // checkboxes of the PDFs are looked up through #xPdf: give the files slot that id instead
  pdfRow.id = "xPdfOld"; slot("files").id = "xPdf";
  // settings inputs
  panel.addEventListener("change", (e) => {
    const k = e.target.dataset && e.target.dataset.k; if (!k) return;
    const val = e.target.type === "checkbox" ? e.target.checked : e.target.type === "number" ? Number(e.target.value) : e.target.value;
    save({ [k]: val }).then(() => viewExport());
  });
  panel.querySelector(".xhead").onclick = async (e) => {
    const own = e.target.closest("[data-own]");
    if (own) { const o = ownPresets()[Number(own.dataset.own)]; if (o) { await save(o.settings); viewExport(); } return; }
    const del = e.target.closest("[data-delown]");
    if (del) { const l = ownPresets(); l.splice(Number(del.dataset.delown), 1); saveOwnPresets(l); viewExport(); return; }
    if (e.target.closest("#xSavePreset")) {
      const name = (prompt(t("Name of the preset")) || "").trim().slice(0, 30); if (!name) return;
      const settings = Object.fromEntries(OWN_KEYS.filter((k) => st[k] !== undefined).map((k) => [k, st[k]]));
      saveOwnPresets([...ownPresets().filter((o) => o.name !== name), { name, settings }]); viewExport(); return;
    }
    const b = e.target.closest("[data-preset]"); if (!b || b.disabled) return;
    const p = PRESETS().find(([id]) => id === b.dataset.preset); await save(p[3]); viewExport();
  };
  // search: clicking in opens the whole list of options with their groups; typing filters it
  const search = panel.querySelector("#xSearch"), none = panel.querySelector(".xnone"), groups = [...panel.querySelectorAll(".xg")];
  const wasOpen = new Map(groups.map((g) => [g, g.open]));
  const filter = () => {
    const q = search.value.trim().toLowerCase(); let any = false;
    panel.classList.toggle("searching", document.activeElement === search || !!q);
    for (const g of groups) {
      const items = [...g.querySelectorAll(".xo")]; let shown = 0;
      for (const it of items) { const hit = !q || it.dataset.text.includes(q) || g.textContent.toLowerCase().includes(q) && g.querySelector("summary").textContent.toLowerCase().includes(q); it.classList.toggle("hidden", !hit); shown += hit; }
      g.classList.toggle("hidden", !shown); if (shown) any = true; g.open = shown > 0;
    }
    none.classList.toggle("hidden", any);
  };
  const opened = () => { if (!panel.classList.contains("searching")) { for (const g of groups) wasOpen.set(g, g.open); filter(); } };
  search.onfocus = opened; search.onclick = opened;
  search.oninput = filter;
  search.onblur = () => { if (search.value.trim()) return; panel.classList.remove("searching"); groups.forEach((g) => { g.classList.remove("hidden"); g.querySelectorAll(".xo").forEach((x) => x.classList.remove("hidden")); g.open = wasOpen.get(g) ?? false; }); none.classList.add("hidden"); };
  search.onkeydown = (e) => { if (e.key === "Escape") { search.value = ""; search.blur(); } };
  const ex = panel.querySelector('[data-sum="extras"]'); if (ex) ex.textContent = [...slot("extras").querySelectorAll("input:checked")].length ? t("{n} chosen", { n: slot("extras").querySelectorAll("input:checked").length }) : "";
}
