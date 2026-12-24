"use strict";
// Many documents in one project: "finish document" closes the one in hand, a window asks for its name (with suggestions from the first page),
// the scan goes on, the next capture starts the next document. The names end up in the PDF files (one per document) and in the index.csv beside them.

const isBulk = () => !!(S.info && S.info.settings && S.info.settings.bulk_documents);
const BULK = { docs: [], at: 0 };

/** The card beside the preview: the last documents of this project, newest first, with the page count; a click renames. */
async function paintDocs() {
  const card = $("#docCard"), fin = $("#bFinishDoc"); if (!card) return;
  const bulk = isBulk();
  if (fin) fin.classList.toggle("hidden", !bulk || !S.scan.running);
  if (!bulk) { card.classList.add("hidden"); return; }
  if (Date.now() - BULK.at > 4000) {                  // the list is asked for at most every few seconds (the count of pages changes with every capture)
    BULK.at = Date.now();
    try { BULK.docs = (await api(P("documents"))).documents; } catch { /* the card keeps what it had */ }
  }
  const docs = BULK.docs.slice(-6).reverse();
  card.classList.toggle("hidden", !docs.length);
  setHtml(card, docs.length ? `<div class="card"><b>${esc(t("Documents"))}</b> <span class="hint">${esc(t("{n} so far", { n: BULK.docs.length }))}</span> <button class="b" id="dcAll" style="float:right">${esc(t("All documents"))}</button>
    <div class="rlist">${docs.map((d) => `<div class="rrow"><span class="rt"><b>${esc(d.name || t("Document {n}", { n: d.index }))}</b><small>${esc(t("{n} pages", { n: d.pages }))}</small></span><span class="qa"><button class="b" data-docname="${d.index}">${esc(t("Name"))}</button></span></div>`).join("")}</div></div>` : "");
  const all = $("#dcAll"); if (all) all.onclick = openDocuments;
  card.querySelectorAll("[data-docname]").forEach((b) => (b.onclick = () => nameDocument(Number(b.dataset.docname), false)));
}

/** The window for the name. `closing` is true right after "finish document": the scan is paused until the name is saved or skipped. */
async function nameDocument(index, closing, info = null) {
  const d = (info && info.document) || BULK.docs.find((x) => x.index === index) || { index, pages: 0 };
  const dflt = (info && info.default) || d.name || t("Document {n}", { n: index });
  openModal(`<h2 style="margin-top:0">${esc(closing ? t("Document finished") : t("Name of the document"))}</h2>
    <p class="hint">${esc(t("{n} pages", { n: d.pages }))}${closing ? " · " + esc(t("the next capture starts a new document")) : ""}</p>
    <label class="chk" style="display:block"><input type="text" id="dnName" value="${esc(d.name || dflt)}" style="width:100%" autocomplete="off" spellcheck="false"></label>
    <div class="row" id="dnRead" style="margin:8px 0 0;gap:8px"></div>
    <div class="row" id="dnChips" style="margin:8px 0"><span class="hint"><span class="spin"></span> ${esc(t("Reading the first page for a suggestion …"))}</span></div>
    <div class="row"><button class="b pri" id="dnOk">${esc(closing ? t("Save and scan on") : t("Save"))} <kbd>↵</kbd></button><button class="b" id="dnSkip">${esc(t("Keep the default"))}</button></div>`);
  const input = $("#dnName"); input.focus(); input.select();
  let done = false;
  const onEsc = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(false); } };
  document.addEventListener("keydown", onEsc, true);                // whichever way the window is left, the scan goes on
  const finish = async (save) => {
    if (done) return; done = true;
    document.removeEventListener("keydown", onEsc, true);
    const name = save ? input.value.trim() : "";
    const body = { index, name: name || (closing ? dflt : ""), resume: closing };
    if (save && kindTouched) body.kind = ($("#dnKind") || {}).value ? $("#dnKind").value.trim() : "";          // what was said in the mask wins over the text
    try { await api(P("documents/name"), "POST", body); } catch (e) { toast(tsrv(e.message), "bad"); }
    BULK.at = 0; closeModal(); paintDocs();
  };
  $("#dnOk").onclick = () => finish(true); $("#dnSkip").onclick = () => finish(false);
  input.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); finish(true); } if (e.key === "Escape") { e.preventDefault(); finish(false); } };
  $("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") finish(false); }, { once: true });
  let kindTouched = false, shown = "";
  const show = (r) => {                               // the names as buttons, the first one in the field while the field is still as it was
    const box = $("#dnChips"); if (!box || done) return;
    if (!d.name && r.names[0] && (input.value === dflt || input.value === shown)) input.value = r.names[0];
    shown = r.names[0] || "";
    box.innerHTML = r.names.length ? r.names.map((n) => `<button class="b" data-pick="${esc(n)}">${esc(n)}</button>`).join("") : `<span class="hint">${esc(t("No suggestion: the first page has no readable text."))}</span>`;
    box.querySelectorAll("[data-pick]").forEach((b) => (b.onclick = () => { input.value = b.dataset.pick; input.focus(); }));
  };
  const ask = async (region, kind) => {
    const r = await api(P("documents/suggest"), "POST", { index, region: region || "", kind: kind || "" });
    show(r); return r;
  };
  try {                                               // the suggestion arrives a moment later, the window is usable at once
    const r = await ask("", "");
    const regs = await regionsOnce(), mine = regs.filter((x) => r.regions.includes(x.id));
    const rd = $("#dnRead"); if (!rd || done) return;
    const kinds = [...new Set(regs.flatMap((x) => x.types))];
    const total = r.read.total ? ` · ${esc(r.read.total)} ${esc(r.read.currency || "")}` : "";
    rd.innerHTML = `<span class="hint">${esc(t("Read as"))}</span><select id="dnRegion"><option value="">${esc(t("by itself"))}${r.region ? ": " + esc((regs.find((x) => x.id === r.region) || { title: r.region }).title) : ""}</option>${mine.map((x) => `<option value="${esc(x.id)}">${esc(x.title)}</option>`).join("")}</select>
      <span class="hint">${esc(t("Kind"))}</span><input id="dnKind" list="dnKinds" value="${esc(r.read.type)}" size="14" autocomplete="off"><datalist id="dnKinds">${kinds.map((k) => `<option value="${esc(k)}">`).join("")}</datalist><span class="hint">${total}</span>`;
    $("#dnRegion").onchange = async () => { const k = $("#dnKind"); const rr = await ask($("#dnRegion").value, kindTouched ? k.value : ""); if (!kindTouched) k.value = rr.read.type; };
    $("#dnKind").onchange = () => { kindTouched = true; ask($("#dnRegion").value, $("#dnKind").value); };
  } catch { const box = $("#dnChips"); if (box) box.innerHTML = ""; }
}

let REGIONS_CACHE = null;
const regionsOnce = async () => (REGIONS_CACHE = REGIONS_CACHE || (await api("regions?lang=" + (typeof LANG !== "undefined" ? LANG : "en")).catch(() => [])));

/** "Finish document" (button, key D): closes the document in hand, pauses the scan, asks for the name. */
async function finishDocument() {
  if (!need()) return;
  let info;
  try { info = await api(P("documents/finish"), "POST", {}); } catch (e) { toast(tsrv(e.message), "warn"); return; }
  BULK.at = 0;
  nameDocument(info.document.index, true, info);
}

/** All documents with their pages: move the cut by one page (first page to the one before, last page to the one after), join with the one
 *  before, or split where a page begins a new document; the name is edited in place. */
async function openDocuments() {
  if (!need()) return;
  openModal(`<h2 style="margin-top:0">${esc(t("Documents"))}</h2><div id="dcBox"><span class="spin"></span></div>`);
  $("#modalBody").classList.add("wide");
  const box = $("#dcBox");
  const img = (key) => `/api/projects/${encodeURIComponent(S.project)}/images/page/${encodeURIComponent(key)}?w=110`;
  const draw = (docs) => {
    box.innerHTML = `<p class="hint">${esc(t("Move a page between documents with the arrows, cut with the scissors, or join a document with the one before."))}</p><div class="rlist dclist">${docs.map((d) => `<div class="rrow dcdoc" style="display:block">
      <div class="row"><input type="text" class="dcname" data-i="${d.index}" value="${esc(d.name)}" placeholder="${esc(t("Document {n}", { n: d.index }))}" style="flex:1;min-width:0"><span class="hint">${esc(t("{n} pages", { n: d.pages }))}${d.read && d.read.total ? " · " + esc(d.read.total + " " + (d.read.currency || "")) : ""}</span>${d.read && String(d.read.check || "").startsWith("differs") ? `<span class="chip warn" title="${esc(d.read.check)}">${esc(t("sum does not fit"))}</span>` : ""}
        <button class="b" data-sh="${d.index}" data-edge="first" ${d.index === 1 ? "disabled" : ""} title="${esc(t("The first page goes to the document before"))}">◀</button>
        <button class="b" data-sh="${d.index}" data-edge="last" ${d.index === docs.length ? "disabled" : ""} title="${esc(t("The last page goes to the document after"))}">▶</button>
        <button class="b" data-merge="${d.index}" ${d.index === 1 ? "disabled" : ""}>${esc(t("Join with the one before"))}</button></div>
      <div class="row" style="gap:4px;flex-wrap:wrap;margin-top:6px">${d.keys.slice(0, 14).map((k, j) => `${j ? `<button class="b sm" data-split="${d.positions[j]}" title="${esc(t("A new document begins here"))}">✂</button>` : ""}<img loading="lazy" alt="" src="${img(k)}" style="height:74px;border-radius:3px">`).join("")}${d.keys.length > 14 ? `<span class="hint">+${d.keys.length - 14}</span>` : ""}</div></div>`).join("")}</div>`;
    const redo = async (path, body) => { try { const r = await api(P(path), "POST", body); BULK.at = 0; draw(r.documents); paintDocs(); } catch (e) { toast(tsrv(e.message), "bad"); } };
    box.querySelectorAll("[data-sh]").forEach((b) => (b.onclick = () => redo("documents/shift", { index: Number(b.dataset.sh), edge: b.dataset.edge })));
    box.querySelectorAll("[data-merge]").forEach((b) => (b.onclick = () => redo("documents/merge", { index: Number(b.dataset.merge) })));
    box.querySelectorAll("[data-split]").forEach((b) => (b.onclick = () => redo("documents/split", { position: Number(b.dataset.split) })));
    box.querySelectorAll(".dcname").forEach((i) => (i.onchange = async () => { try { await api(P("documents/name"), "POST", { index: Number(i.dataset.i), name: i.value.trim(), clear: !i.value.trim() }); BULK.at = 0; paintDocs(); } catch (e) { toast(tsrv(e.message), "bad"); } }));
  };
  try { draw((await api(P("documents?full=1"))).documents); } catch (e) { box.innerHTML = `<p class="bad">${esc(tsrv(e.message))}</p>`; }
}
