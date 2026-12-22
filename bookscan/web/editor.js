"use strict";
// The page editor: mark, comment, black out, erase, keep only an area. Every area is drawn at once as it will look;
// "Make preview" renders this one page for real, "Approve" signs it off and opens the next.
const ED_TOOLS = () => [
  { id: "mark", key: "H", name: t("Highlight"), hint: t("Drag over the text to highlight it") },
  { id: "note", key: "N", name: t("Note"), hint: t("Drag an area, then write what belongs to it") },
  { id: "redact", key: "S", name: t("Black out"), hint: t("Black, and gone from every export: picture and text") },
  { id: "erase", key: "R", name: t("Erase"), hint: t("Drag over what should not be in the finished page; the raw picture stays") },
  { id: "picture", key: "B", name: t("Picture area"), hint: t("This area is a picture: it keeps its tones in black and white") },
  { id: "crop", key: "C", name: t("Keep only this"), hint: t("Everything outside this area becomes plain paper") },
];
const ED_COLOURS = ["yellow", "green", "blue", "pink"];
let ED = null;                                   // the open editor: {p, tool, colour, notes, preview, redacted}

async function openEditor(p) {
  ED = { p, tool: (ED && ED.tool) || "mark", colour: (ED && ED.colour) || "yellow", notes: [], preview: 0, redacted: false, undo: [], sel: null };
  setHash({ page: p.pos });
  openModal(`<div id="ed" class="ed">
    <div class="ed-head"><button class="b" id="edPrev">‹</button><button class="b" id="edNext">›</button>
      <h2>${esc(t("Page {n}", { n: p.pos }))}${p.label ? " " + esc(t("(printed {l})", { l: p.label })) : ""}</h2>
      <span class="chip" id="edMarked">${p.overrides.mark === "keep" ? esc(t("Approved")) : ""}</span><span class="sp"></span>
      <button class="b" id="edInfo">${esc(t("Page details"))}</button><button class="b" id="edClose">${esc(t("Close"))}</button></div>
    <div class="ed-body">
      <div class="ed-stage"><div class="ed-paper" id="edPaper"><img id="edImg" alt=""><div id="edLayer"></div></div><div class="hint" id="edWhere"></div></div>
      <div class="ed-side">
        <div class="ed-tools">${ED_TOOLS().map((x) => `<button class="b" data-tool="${x.id}" title="${esc(x.hint)}">${esc(x.name)} <kbd>${x.key}</kbd></button>`).join("")}</div>
        <div class="ed-colours" id="edColours">${ED_COLOURS.map((c) => `<button type="button" class="sw ${c}" data-c="${c}" aria-label="${c}"></button>`).join("")}</div>
        <div class="hint" id="edHint"></div>
        <div class="ed-bright"><span>${esc(t("Brightness"))}</span><button class="b" data-br="-1" aria-label="${esc(t("Darker"))}">−</button><b id="edBr">0</b><button class="b" data-br="1" aria-label="${esc(t("Lighter"))}">+</button><button class="b" id="edTurn" title="${esc(t("Turn this page"))}">↻</button><button class="b" id="edZoom">${esc(t("Zoom"))} <kbd>Z</kbd></button></div>
        <div id="edNoteBox" class="hidden"><textarea id="edText" rows="3" placeholder="${esc(t("Your note"))}"></textarea><button class="b pri" id="edNoteOk">${esc(t("Add note"))}</button></div>
        <div class="ed-list" id="edList"></div>
        <button class="b bad hidden" id="edBurn">${esc(t("Black out for good …"))}</button>
        <div class="ed-others"><span>${esc(t("Erase, picture and crop areas to"))}</span><select id="edScope"><option value="following">${esc(t("this and all following pages"))}</option><option value="same_side">${esc(t("the same side from here on"))}</option><option value="every_other">${esc(t("every other page from here"))}</option><option value="all">${esc(t("all pages"))}</option></select><button class="b" id="edSpread">${esc(t("Apply to these"))}</button></div>
        <button class="b pri ed-go" id="edMake">${esc(t("Make preview"))} <kbd>G</kbd></button>
        <button class="b ed-go" id="edBack">${esc(t("Back to editing"))}</button>
        <button class="b ed-go" id="edOk">${esc(t("Approve and next"))} <kbd>⏎</kbd></button>
      </div></div></div>`);
  $("#modalBody").classList.add("wide");
  $("#ed .ed-tools").onclick = (e) => { const b = e.target.closest("[data-tool]"); if (b) edTool(b.dataset.tool); };
  $("#edColours").onclick = (e) => { const b = e.target.closest("[data-c]"); if (b) { ED.colour = b.dataset.c; edTool("mark"); } };
  $("#ed .ed-bright").onclick = async (e) => {
    const b = e.target.closest("[data-br]"); if (!b) return;
    const value = Math.max(-2, Math.min(2, (ED.p.overrides.bright || 0) + +b.dataset.br));
    const before = ED.p.overrides.bright || 0;
    await edZone("bright", { value }); ED.undo.push(() => edZone("bright", { value: before })); await edPreview();              // brightness shows only in a rendered page
  };
  $("#edZoom").onclick = edZoom;
  $("#edTurn").onclick = async () => {                    // a quarter turn more; the page is straightened anew, which takes a run
    const now = typeof ED.p.overrides.turn === "number" ? ED.p.overrides.turn : 0;
    await edZone("turn", { value: (now + 90) % 360 });
    ED.redacted = true;                                   // processed again when the editor is left
    toast(t("Turned: the page is made anew when you leave the editor"), "ok");
  };
  $("#edPrev").onclick = () => edGo(-1); $("#edNext").onclick = () => edGo(1);
  $("#edClose").onclick = () => edClose();
  $("#edInfo").onclick = () => { const x = ED.p; edLeave(); pageDetail(x); };
  $("#edMake").onclick = edPreview;
  $("#edBack").onclick = () => { ED.preview = 0; edPaint(); };
  $("#edOk").onclick = edApprove;
  edDrag(); edWheel(); edOthers();
  $("#edBurn").onclick = () => { const pos = ED.p.pos; edLeave(); finalBurn(pos); };
  ED.notes = (await api(P("notes")).catch(() => [])).filter((n) => n.key === p.key);
  edTool(ED.tool);
}
function edTool(id) {
  ED.sel = null; ED.tool = id; ED.preview = 0; ED.pending = null; edPaint();
}
// which picture the areas of the current tool refer to: blacking out happens on the straightened page, all else on the output
const edSpace = () => (ED.preview ? "preview" : ED.tool === "redact" ? "page" : "render");
function edAreas() {
  const ov = ED.p.overrides, out = [];
  (ov.redact || []).forEach((r, i) => {
    const final = (ov.burned || []).some((b) => b.join() === r.join());
    out.push({ kind: "redact", space: "page", rect: r, i, final, name: final ? t("Blacked out for good") : t("Black out") });
  });
  (ov.erase || []).forEach((r, i) => out.push({ kind: "erase", space: "render", rect: r, i, name: t("Erase") }));
  (ov.picture || []).forEach((r, i) => out.push({ kind: "picture", space: "render", rect: r, i, name: t("Picture area") }));
  if (ov.crop) out.push({ kind: "crop", space: "render", rect: ov.crop, i: 0, name: t("Keep only this") });
  ED.notes.forEach((n) => out.push({ kind: n.text ? "note" : "mark", space: "render", rect: n.rect, id: n.id, colour: n.color || "yellow", name: n.text || t("Highlight") }));
  if (ED.pending) out.push({ kind: "note", space: "render", rect: ED.pending, colour: "yellow", pending: true });
  return out;
}
function edPaint() {
  if (!$("#ed")) return;
  const space = edSpace(), img = $("#edImg"), p = ED.p;
  const src = `/api/${P("images/" + space + "/" + p.key)}?w=1800${ED.preview ? "&v=" + ED.preview : ED.rev ? "&v=" + ED.rev : ""}`;
  if (img.dataset.src !== src) {
    img.dataset.src = src; img.src = src;
    img.onerror = () => {
      if (img.dataset.src.includes("/render/")) { img.dataset.src = img.src = `/api/${P("images/page/" + p.key)}?w=1800`; return; }   // not rendered yet
      $("#edWhere").textContent = t("This page has no picture yet: process or export the book first.");
    };
  }
  $("#edWhere").textContent = ED.preview ? t("Preview: this is how the page will be exported") : space === "page" ? t("Straightened page (blacking out is done here)") : "";
  document.querySelectorAll("#ed [data-tool]").forEach((b) => b.classList.toggle("on", b.dataset.tool === ED.tool && !ED.preview));
  document.querySelectorAll("#ed [data-c]").forEach((b) => b.classList.toggle("on", b.dataset.c === ED.colour));
  $("#edHint").textContent = ED_TOOLS().find((x) => x.id === ED.tool).hint;
  const br = ED.p.overrides.bright || 0;
  $("#edBurn").classList.toggle("hidden", !(ED.p.overrides.redact || []).some((r) => !(ED.p.overrides.burned || []).some((b) => b.join() === r.join())));
  $("#edBr").textContent = br > 0 ? "+" + br : String(br);
  $("#edNoteBox").classList.toggle("hidden", !ED.pending);
  $("#edBack").classList.toggle("hidden", !ED.preview); $("#edMake").classList.toggle("hidden", !!ED.preview);
  const all = edAreas(), shown = all.filter((a) => a.rect && (a.space === space || (space === "preview" && (a.kind === "mark" || a.kind === "note"))));   // highlights travel as PDF annotations
  ED.shown = shown;
  $("#edLayer").innerHTML = shown.map((a, n) => `<i class="z ${a.kind} ${a.colour || ""}${a.pending || ED.preview ? "" : " live"}${ED.sel === n ? " sel" : ""}" data-n="${n}" style="left:${a.rect[0] * 100}%;top:${a.rect[1] * 100}%;width:${(a.rect[2] - a.rect[0]) * 100}%;height:${(a.rect[3] - a.rect[1]) * 100}%">${a.pending || ED.preview ? "" : "<u></u>"}</i>`).join("");
  const list = all.filter((a) => !a.pending);
  $("#edList").innerHTML = list.map((a, n) => `<div class="ed-item"><span class="dot ${a.kind} ${a.colour || ""}"></span><span>${esc(a.name)}</span>${a.final ? "" : `<button class="b ic sm" data-del="${n}" aria-label="${esc(t("Delete"))}" title="${esc(t("Delete"))}">${ico("close")}</button>`}</div>`).join("") || `<div class="hint">${esc(t("Nothing marked on this page yet."))}</div>`;
  $("#edList").querySelectorAll("[data-del]").forEach((b) => (b.onclick = () => edDelete(list[+b.dataset.del])));
  $("#edNoteOk").onclick = async () => { const text = $("#edText").value.trim(); if (!text) return toast(t("Write a note first"), "bad"); await edNote(ED.pending, text); $("#edText").value = ""; };
}
// Ctrl/Cmd + Z: every change to an area or note leaves behind how to take it back (for the page that is open)
async function edUndo() {
  const back = ED.undo.pop();
  if (!back) return toast(t("Nothing to undo on this page"));
  try { await back(); ED.preview = 0; edPaint(); } catch (e) { toast(tsrv(e.message), "bad"); }
}
const edNoteBody = (n) => ({ key: ED.p.key, text: n.text || "", rect: n.rect, color: n.color || "" });
async function noteAdd(body) { const n = await api(P("notes"), "POST", body); ED.notes.push(n); return n; }
async function noteDrop(id) { await api(P("notes/" + id), "DELETE"); ED.notes = ED.notes.filter((n) => n.id !== id); }
const zones = (kind) => ED.p.overrides[kind] || [];
async function edNote(rect, text) {
  const n = await api(P("notes"), "POST", { key: ED.p.key, text, rect, color: ED.colour });
  ED.notes.push(n); ED.pending = null; edPaint();
  let id = n.id; ED.undo.push(() => noteDrop(id));
}
async function edZone(kind, body) {
  await api(P(`pages/${ED.p.pos}/${kind}`), "POST", body);
  const pages = await api(P("pages")); S.pages = pages; const now = pages.find((x) => x.key === ED.p.key);
  if (now) ED.p = now;
  if (kind === "redact") { ED.redacted = true; ED.rev = Date.now(); }       // gone from the files at once: show that
  edPaint();
}
async function edDelete(a) {
  if (a.id) {
    const old = edNoteBody(ED.notes.find((n) => n.id === a.id));
    await noteDrop(a.id); ED.undo.push(() => noteAdd(old));
    return edPaint();
  }
  await edZone(a.kind, a.kind === "crop" ? { rect: null } : { remove: a.i });
  ED.undo.push(() => edZone(a.kind, { rect: a.rect }));
}
function edDrag() {
  const layer = $("#edPaper");
  const at = (e) => { const r = $("#edImg").getBoundingClientRect(); return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))]; };
  layer.onpointerdown = (e) => {
    if (ED.preview) return;
    e.preventDefault(); layer.setPointerCapture(e.pointerId);
    const hit = e.target?.closest?.(".z.live");
    if (ED.pan) return edPan(e);
    ED.sel = hit ? +hit.dataset.n : null; layer.querySelectorAll(".z").forEach((z) => z.classList.toggle("sel", z === hit));
    if (hit) return edShift(ED.shown[+hit.dataset.n], hit, e.target.tagName === "U", at, at(e));
    const from = at(e), box = el(`<i class="z ${ED.tool === "note" ? "note" : ED.tool} ${ED.colour}"></i>`); $("#edLayer").append(box);
    const span = (to) => [Math.min(from[0], to[0]), Math.min(from[1], to[1]), Math.max(from[0], to[0]), Math.max(from[1], to[1])];
    layer.onpointermove = (m) => { const [a, b, c, d] = span(at(m)); box.style.cssText = `left:${a * 100}%;top:${b * 100}%;width:${(c - a) * 100}%;height:${(d - b) * 100}%`; };
    layer.onpointerup = async (u) => {
      layer.onpointermove = layer.onpointerup = null;
      const rect = span(at(u));
      if (rect[2] - rect[0] < 0.01 || rect[3] - rect[1] < 0.005) return edPaint();
      try {
        if (ED.tool === "note") { ED.pending = rect; edPaint(); $("#edText").focus(); }
        else if (ED.tool === "mark") await edNote(rect, "");
        else {
          const kind = ED.tool, before = kind === "crop" ? ED.p.overrides.crop || null : null;
          await edZone(kind, { rect });
          ED.undo.push(kind === "crop" ? () => edZone(kind, { rect: before }) : () => edZone(kind, { remove: zones(kind).length - 1 }));
        }
      } catch (err) { toast(tsrv(err.message), "bad"); edPaint(); }
    };
  };
}
// an area that is there already: drag it to move it, drag its corner to resize it
function edShift(a, box, resize, at, from) {
  const layer = $("#edPaper"), [x0, y0, x1, y1] = a.rect;
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  let rect = null;
  layer.onpointermove = (m) => {
    const [x, y] = at(m), dx = x - from[0], dy = y - from[1];
    if (resize) rect = [x0, y0, clamp(x1 + dx, x0 + 0.01, 1), clamp(y1 + dy, y0 + 0.005, 1)];
    else { const mx = clamp(dx, -x0, 1 - x1), my = clamp(dy, -y0, 1 - y1); rect = [x0 + mx, y0 + my, x1 + mx, y1 + my]; }
    box.style.left = `${rect[0] * 100}%`; box.style.top = `${rect[1] * 100}%`; box.style.width = `${(rect[2] - rect[0]) * 100}%`; box.style.height = `${(rect[3] - rect[1]) * 100}%`;
  };
  layer.onpointerup = async () => {
    layer.onpointermove = layer.onpointerup = null;
    if (rect) await edPlace(a, rect);
  };
}
/** Put an existing area or note somewhere else (dragged or nudged); it stays selected. */
async function edPlace(a, rect) {
    try {
      if (a.id) {                                           // the new one first: if that fails, the old one is still there
        const old = ED.notes.find((n) => n.id === a.id);
        const n = await api(P("notes"), "POST", { key: ED.p.key, text: old.text || "", rect, color: old.color || "" });
        await api(P("notes/" + a.id), "DELETE");
        ED.notes = ED.notes.map((o) => (o.id === a.id ? n : o)); edPaint();
        const was = edNoteBody(old); ED.undo.push(async () => { await noteAdd(was); await noteDrop(n.id); });
      } else if (a.kind === "crop") { await edZone("crop", { rect }); ED.undo.push(() => edZone("crop", { rect: a.rect })); }
      else {
        await edZone(a.kind, { rect }); await edZone(a.kind, { remove: a.i });
        ED.undo.push(async () => { await edZone(a.kind, { rect: a.rect }); await edZone(a.kind, { remove: zones(a.kind).length - 2 }); });
      }
      ED.sel = ED.shown.findIndex((x) => x.kind === a.kind && x.rect.every((v, i) => Math.abs(v - rect[i]) < 1e-4)); edPaint();
    } catch (err) { toast(tsrv(err.message), "bad"); edPaint(); }
}
/** Arrows move the selected area a little (Shift: more), Delete takes it away. */
async function edSelKey(key, big) {
  const a = ED.shown[ED.sel]; if (!a || edSelKey.busy) return;
  edSelKey.busy = true;
  try {
    if (key === "Delete" || key === "Backspace") { ED.sel = null; return await edDelete(a); }
    const d = big ? 0.02 : 0.004, [x0, y0, x1, y1] = a.rect, clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
    const dx = clamp(key === "ArrowLeft" ? -d : key === "ArrowRight" ? d : 0, -x0, 1 - x1), dy = clamp(key === "ArrowUp" ? -d : key === "ArrowDown" ? d : 0, -y0, 1 - y1);
    if (dx || dy) await edPlace(a, [x0 + dx, y0 + dy, x1 + dx, y1 + dy]);
  } finally { edSelKey.busy = false; }
}
/** Ctrl/Cmd + wheel (or a pinch) zooms around the pointer; holding the space bar and dragging moves the page. */
function edWheel() {
  const stage = $("#ed .ed-stage"), paper = $("#edPaper");
  stage.addEventListener("wheel", (e) => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    const now = stage.classList.contains("zoomed") ? parseFloat(paper.style.width) || 220 : 100, next = Math.min(500, Math.max(100, now * Math.exp(-e.deltaY / 200)));
    const r = paper.getBoundingClientRect(), fx = (e.clientX - r.left) / r.width, fy = (e.clientY - r.top) / r.height;
    stage.classList.toggle("zoomed", next > 101); $("#edZoom").classList.toggle("on", next > 101);
    paper.style.width = next > 101 ? next + "%" : "";
    const s = paper.getBoundingClientRect();
    stage.scrollLeft += s.left + fx * s.width - e.clientX; stage.scrollTop += s.top + fy * s.height - e.clientY;
  }, { passive: false });
}
function edPan(e) {
  const stage = $("#ed .ed-stage"), layer = $("#edPaper"), x = e.clientX + stage.scrollLeft, y = e.clientY + stage.scrollTop;
  layer.onpointermove = (m) => { stage.scrollLeft = x - m.clientX; stage.scrollTop = y - m.clientY; };
  layer.onpointerup = () => (layer.onpointermove = layer.onpointerup = null);
}
/** Take this page's erase, picture and crop areas over to other pages; the second click does it, Ctrl/Cmd+Z takes it back. */
function edOthers() {
  const b = $("#edSpread"), sel = $("#edScope"), kinds = ["erase", "picture", "crop"];
  const reset = () => { delete b.dataset.sure; b.classList.remove("pri"); b.textContent = t("Apply to these"); };
  sel.onchange = reset;
  b.onclick = async () => {
    const ov = ED.p.overrides;
    if (!kinds.some((k) => ov[k])) return toast(t("This page has no erase, picture or crop area yet"), "bad");
    const scope = sel.value, at = ED.p.pos - 1;
    const hit = S.pages.filter((x, i) => x.key !== ED.p.key && (scope === "all" || (i > at && (scope === "following" || (scope === "same_side" ? x.part === ED.p.part : (i - at) % 2 === 0)))));
    if (!hit.length) return toast(t("No other page is meant by that"));
    if (!b.dataset.sure) { b.dataset.sure = "1"; b.classList.add("pri"); b.textContent = t("Really {n} pages?", { n: hit.length }); return; }
    reset();
    const before = hit.map((x) => ({ pos: x.pos, ov: Object.fromEntries(kinds.map((k) => [k, x.overrides[k]])) }));
    const r = await api(P(`pages/${ED.p.pos}/apply`), "POST", { scope, fields: ["areas"] });
    S.pages = r.pages; toast(t("{n} pages changed - takes effect on the next export", { n: r.changed.length }), "ok");
    ED.undo.push(async () => {
      for (const x of before.filter((y) => r.changed.includes(y.pos))) for (const k of kinds) {
        await api(P(`pages/${x.pos}/${k}`), "POST", { rect: null });
        for (const rect of k === "crop" ? [x.ov.crop].filter(Boolean) : x.ov[k] || []) await api(P(`pages/${x.pos}/${k}`), "POST", { rect });
      }
      S.pages = await api(P("pages"));
    });
  };
}
function edZoom() { $("#edPaper").style.width = ""; $("#ed .ed-stage").classList.toggle("zoomed"); $("#edZoom").classList.toggle("on"); }
async function edPreview() {
  const b = $("#edMake"); b.classList.add("loading"); b.disabled = true;
  try { await api(P(`pages/${ED.p.pos}/preview`), "POST", {}); ED.preview = Date.now(); }
  catch (e) { toast(tsrv(e.message), "bad"); }
  finally { b.classList.remove("loading"); b.disabled = false; edPaint(); }
}
async function edApprove() {
  await api(P(`pages/${ED.p.pos}/mark`), "POST", { value: "keep" });
  S.pages = await api(P("pages")); edGo(1);
}
function edGo(d) {
  const k = S.pages.findIndex((x) => x.key === ED.p.key) + d;
  const next = S.pages[k];
  if (!next) return edClose();
  edLeave(); openEditor(next);
}
// what was blacked out must be blacked out in the book's own page files too, before anything else reads them
function edLeave() {
  if (ED && ED.redacted) api(P("jobs"), "POST", { kind: "process" }).catch(() => {});
  if (ED) ED.redacted = false;
  $("#modalBody").classList.remove("wide");
}
function edClose() { edLeave(); closeModal(); if (S.view === "pages") viewPages(); }
document.addEventListener("keydown", (e) => {
  if (!$("#ed") || $("#modal").classList.contains("hidden")) return;
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === "z" && !["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) { e.preventDefault(); e.stopImmediatePropagation(); return void edUndo(); }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  e.stopImmediatePropagation();                                  // the keys belong to the editor while it is open
  if (["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) { if (e.key === "Escape") document.activeElement.blur(); return; }
  const tool = ED_TOOLS().find((x) => x.key === e.key.toUpperCase());
  if (tool) { e.preventDefault(); return edTool(tool.id); }
  if (e.code === "Space") { e.preventDefault(); ED.pan = true; $("#edPaper").classList.add("pan"); return; }
  if (ED.sel !== null && ED.sel >= 0 && ["Delete", "Backspace", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) { e.preventDefault(); return void edSelKey(e.key, e.shiftKey); }
  if (e.key === "Escape" && ED.sel !== null) { ED.sel = null; return edPaint(); }
  if (e.key === "g" || e.key === "G") return void edPreview();
  if (e.key === "z" || e.key === "Z") return edZoom();
  if (e.key === "Enter") { e.preventDefault(); return void edApprove(); }
  if (e.key === "ArrowLeft") return edGo(-1);
  if (e.key === "ArrowRight") return edGo(1);
  if (e.key === "Escape") edClose();
}, true);
document.addEventListener("keyup", (e) => { if (e.code === "Space" && ED) { ED.pan = false; $("#edPaper")?.classList.remove("pan"); } });
