"use strict";
// The page editor: mark, comment, black out, erase, keep only an area. Every area is drawn at once as it will look;
// "Make preview" renders this one page for real, "Approve" signs it off and opens the next.
const ED_TOOLS = () => [
  { id: "mark", key: "H", name: t("Highlight"), hint: t("Drag over the text to highlight it") },
  { id: "note", key: "N", name: t("Note"), hint: t("Drag an area, then write what belongs to it") },
  { id: "redact", key: "S", name: t("Black out"), hint: t("Black, and gone from every export: picture and text") },
  { id: "erase", key: "R", name: t("Erase"), hint: t("Drag over what should not be in the finished page; the raw picture stays") },
  { id: "picture", key: "B", name: t("Picture area"), hint: t("This area is a picture: it keeps its tones in black and white") },
  { id: "text", key: "T", name: t("Text"), hint: t("Click a word to correct it. Outlined: the recognition was unsure. Green: corrected by you.") },
  { id: "recolor", key: "F", name: t("Recolour"), hint: t("Drag an area, then it takes the colour: text and lines, or pictures by their hue") },
  { id: "spots", key: "P", name: t("Spot"), hint: t("Paint over spots with the paper around them") },
  { id: "corners", key: "E", name: t("Corners"), hint: t("Drag the corners onto the corners of the page") },
  { id: "crop", key: "C", name: t("Keep only this"), hint: t("Everything outside this area becomes plain paper") },
];
const ED_ICON = {
  pipette: '<path d="M14 4l6 6-3 3-6-6zM11 7l-7 7v4h4l7-7"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  mark: '<path d="M9 12l5 5 6-6-5-5zM9 12l-4 4v3h3l4-4"/>',
  note: '<path d="M4 5h16v11H10l-5 4v-4H4z"/>',
  text: '<path d="M5 6h14M12 6v13M9 19h6"/>',
  redact: '<path d="M4 8h16v8H4z" fill="currentColor"/>',
  erase: '<path d="M7 20h12M5 14l8-8 6 6-6 6H8z"/>',
  picture: '<path d="M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4"/>',
  crop: '<path d="M7 3v14h14M3 7h14v14"/>',
  retype: '<path d="M4 18h16M7 14l3-8 3 8M8 12h4M16 9v5"/>',
  spots: '<circle cx="8" cy="9" r="2.5"/><circle cx="16" cy="8" r="1.8"/><circle cx="13" cy="15" r="3"/><path d="M4 20h16"/>',
  corners: '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>',
  recolor: '<path d="M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z"/>',
};
const edIcon = (id) => `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ED_ICON[id] || ""}</svg>`;
const RC_COLOURS = ["#c0392b", "#d35400", "#b7950b", "#1e8449", "#1f618d", "#6c3483", "#1b1b1b"];
const rcExtra = (a) => (a.kind === "spots" ? { pts: a.pts, r: a.r } : a.kind === "corners" ? { points: a.points } : a.kind === "recolor" ? { mode: a.mode, color: a.color, from: a.from, tol: a.tol } : a.kind === "retype" ? { index: a.index, text: a.text, mode: a.mode } : {});
const ED_GROUP_START = ["text", "redact", "recolor", "picture"];       // a small gap before each group: write, clean, colour, page
const ED_ORDER = ["mark", "note", "text", "redact", "erase", "spots", "crop", "recolor", "picture", "corners"];
const ED_COLOURS = ["yellow", "green", "blue", "pink"];
const edToolsOrdered = () => ED_TOOLS().sort((a, b) => ED_ORDER.indexOf(a.id) - ED_ORDER.indexOf(b.id));
let ED = null;                                   // the open editor: {p, tool, colour, notes, preview, redacted}

async function openEditor(p) {
  ED = { tx: (ED && ED.tx) || "glyphs", rc: (ED && ED.rc) || { mode: "ink", color: RC_COLOURS[0] }, p, tool: (ED && ED.tool) || "mark", colour: (ED && ED.colour) || "yellow", notes: [], preview: 0, redacted: false, undo: [], sel: null };
  setHash({ page: p.pos });
  openModal(`<div id="ed" class="ed">
    <div class="ed-head"><button class="b" id="edPrev">‹</button><button class="b" id="edNext">›</button>
      <h2>${esc(t("Page {n}", { n: p.pos }))}${p.label ? " " + esc(t("(printed {l})", { l: p.label })) : ""}</h2>
      <span class="chip" id="edMarked">${p.overrides.mark === "keep" ? esc(t("Approved")) : ""}</span><span class="sp"></span>
      <button class="b" id="edInfo">${esc(t("Page details"))}</button><button class="b" id="edClose">${esc(t("Close"))}</button></div>
    <div class="ed-body">
      <div class="ed-stage"><div class="ed-paper" id="edPaper"><img id="edImg" alt=""><div id="edLayer"></div></div><div class="hint" id="edWhere"></div></div>
      <div class="ed-side">
        <div class="ed-tools">${edToolsOrdered().map((x) => `<button class="b tl${ED_GROUP_START.includes(x.id) ? " gs" : ""}" data-tool="${x.id}" data-key="${x.key}" title="${esc(x.name)} (${x.key}) - ${esc(x.hint)}" aria-label="${esc(x.name)}">${edIcon(x.id)}</button>`).join("")}</div>
        <div class="ed-colours" id="edColours">${ED_COLOURS.map((c) => `<button type="button" class="sw ${c}" data-c="${c}" aria-label="${c}"></button>`).join("")}</div>
        <div class="ed-rc hidden" id="edRc"><span class="seg"><button class="b" data-rcm="ink" title="${esc(t("Text"))}">Aa</button><button class="b" data-rcm="hue" title="${esc(t("Picture area"))}">${edIcon("picture")}</button><button class="b" data-rcm="swap" title="${esc(t("Swap one colour for another"))}">⇄</button></span>${RC_COLOURS.map((c) => `<button type="button" class="sw" data-rc="${c}" style="background:${c}" aria-label="${c}"></button>`).join("")}<input type="color" id="edRcC" value="#c0392b" title="${esc(t("Custom colour"))}" aria-label="${esc(t("Custom colour"))}"><button class="b ic sm" id="edRcP" title="${esc(t("Pick a colour from the page (Alt+click)"))}" aria-label="${esc(t("Pick a colour from the page (Alt+click)"))}">${edIcon("pipette")}</button><i class="sw" id="edRcF" title="" hidden></i><button class="b hidden" id="edRcAll">${esc(t("Do this on every page of the book"))}</button></div>
        <div class="ed-rc hidden" id="edTx"><span class="seg"><button class="b" data-txm="glyphs" title="${esc(t("Letters cut from the page"))}">Aa</button><button class="b" data-txm="font" title="${esc(t("Closest shipped font"))}">${edIcon("text")}</button></span><span class="hint">Ctrl+⏎ ${edIcon("retype")}</span></div>
        <details class="ed-fr hidden" id="edFr"><summary>${esc(t("Replace in the whole book"))}</summary>
          <div class="ed-frb"><input id="edFind" placeholder="${esc(t("Find in this book"))}"><input id="edRepl" placeholder="${esc(t("Replace with"))}">
            <label><input type="checkbox" id="edWhole" checked> ${esc(t("whole words only"))}</label><span class="hint" id="edFrN"></span>
            <button class="b" id="edFrGo" disabled>${esc(t("Replace in the whole book"))}</button></div></details>
        <div class="hint" id="edHint"></div>
        <div class="ed-bright"><span>${esc(t("Brightness"))}</span><button class="b" data-br="-1" aria-label="${esc(t("Darker"))}">−</button><b id="edBr">0</b><button class="b" data-br="1" aria-label="${esc(t("Lighter"))}">+</button><button class="b" id="edTurn" title="${esc(t("Turn this page"))}">↻</button><button class="b" id="edZoom">${esc(t("Zoom"))} <kbd>Z</kbd></button></div>
        <div class="ed-sl">${[["tilt", t("Tilt"), -3, 3, 0.1], ["contrast", t("Contrast"), -2, 2, 1], ["blackpt", t("Black point"), 0, 60, 5]].map(([k, n, lo, hi, st]) => `<label><span>${esc(n)}</span><input type="range" data-sl="${k}" min="${lo}" max="${hi}" step="${st}" value="0"><b data-slv="${k}">0</b></label>`).join("")}</div>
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
  const frCheck = async (apply) => {
    const find = $("#edFind").value.trim(), repl = $("#edRepl").value.trim();
    if (!find || /\s/.test(find + repl)) { $("#edFrN").textContent = ""; $("#edFrGo").disabled = true; return null; }
    try {
      const r = await api(P("text/replace"), "POST", { find, replace: repl, whole: $("#edWhole").checked, apply });
      $("#edFrN").textContent = t("{n} words on {m} pages", { n: r.n, m: r.pages }); $("#edFrGo").disabled = !r.n; return r;
    } catch (e) { toast(tsrv(e.message), "bad"); return null; }
  };
  let frTimer = 0; const frSoon = () => { clearTimeout(frTimer); frTimer = setTimeout(() => frCheck(false), 300); };
  ["#edFind", "#edRepl", "#edWhole"].forEach((q) => { $(q).oninput = frSoon; $(q).onchange = frSoon; $(q).onkeydown = (e) => e.stopPropagation(); });
  $("#edFrGo").onclick = async () => { const r = await frCheck(true); if (r) { toast(t("Replaced {n} words", { n: r.n }), "ok"); ED.words = null; edPaint(); $("#edFrGo").disabled = true; } };
  document.querySelectorAll("#ed [data-sl]").forEach((r) => {
    r.oninput = () => { document.querySelector(`[data-slv="${r.dataset.sl}"]`).textContent = r.value; };
    r.onchange = async () => {
      const k = r.dataset.sl, before = ED.p.overrides[k] || 0, value = Number(r.value);
      try { await edZone(k, { value }); ED.undo.push(async () => { await edZone(k, { value: before }); await edPreview(); }); await edPreview(); } catch (e) { toast(tsrv(e.message), "bad"); }
    };
    r.ondblclick = () => { r.value = 0; r.onchange(); r.oninput(); };
  });
  const rcSet = (c) => { ED.rc.color = c; edPaint(); };
  $("#edRcC").oninput = (e) => rcSet(e.target.value);
  const sampleAt = (cx, cy) => {                                 // the colour of the picture at a screen point
    const img = $("#edImg"), r = img.getBoundingClientRect(); if (!img.naturalWidth) return null;
    const c = document.createElement("canvas"); c.width = img.naturalWidth; c.height = img.naturalHeight;
    const g = c.getContext("2d"); g.drawImage(img, 0, 0);
    const x = Math.floor((cx - r.left) / r.width * c.width), y = Math.floor((cy - r.top) / r.height * c.height);
    const d = g.getImageData(Math.max(0, x - 1), Math.max(0, y - 1), 3, 3).data; let R = 0, G = 0, B = 0;
    for (let i = 0; i < d.length; i += 4) { R += d[i]; G += d[i + 1]; B += d[i + 2]; }
    const h = (v) => Math.round(v / 9).toString(16).padStart(2, "0"); return "#" + h(R) + h(G) + h(B);
  };
  ED.sample = sampleAt;
  $("#edRcP").onclick = async () => { if (window.EyeDropper) { try { const r = await new EyeDropper().open(); ED.rc.from = r.sRGBHex; if (ED.rc.mode !== "swap") ED.rc.color = r.sRGBHex; edPaint(); } catch (_) {} } else toast(t("Pick a colour from the page (Alt+click)")); };
  $("#edRcAll").onclick = async () => {
    const todo = S.pages.map((x) => x.pos), body = { rect: [0, 0, 1, 1], mode: "swap", color: ED.rc.color, from: ED.rc.from };
    for (let i = 0; i < todo.length; i += 8) await Promise.all(todo.slice(i, i + 8).map((pos) => api(P(`pages/${pos}/recolor`), "POST", body).catch(() => null)));
    S.pages = await api(P("pages")); const now = S.pages.find((x) => x.key === ED.p.key); if (now) ED.p = now; toast(t("Saved - takes effect on the next export"), "ok"); edPaint();
  };
  $("#edTx").onclick = (e) => { const m = e.target.closest("[data-txm]"); if (m) { ED.tx = m.dataset.txm; edPaint(); } };
  $("#edRc").onclick = (e) => { const m = e.target.closest("[data-rcm]"), c = e.target.closest("[data-rc]"); if (m) ED.rc.mode = m.dataset.rcm; if (c) ED.rc.color = c.dataset.rc; edPaint(); };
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
const edSpace = () => (ED.preview ? "preview" : ED.tool === "redact" || ED.tool === "text" || ED.tool === "corners" ? "page" : "render");
function edAreas() {
  const ov = ED.p.overrides, out = [];
  (ov.redact || []).forEach((r, i) => {
    const final = (ov.burned || []).some((b) => b.join() === r.join());
    out.push({ kind: "redact", space: "page", rect: r, i, final, name: final ? t("Blacked out for good") : t("Black out") });
  });
  (ov.erase || []).forEach((r, i) => out.push({ kind: "erase", space: "render", rect: r, i, name: t("Erase") }));
  (ov.picture || []).forEach((r, i) => out.push({ kind: "picture", space: "render", rect: r, i, name: t("Picture area") }));
  (ov.spots || []).forEach((z, i) => { const xs = z.pts.map((q) => q[0]), ys = z.pts.map((q) => q[1]), r = z.r || 0.006; out.push({ kind: "spots", space: "render", rect: [Math.min(...xs) - r, Math.min(...ys) - r, Math.max(...xs) + r, Math.max(...ys) + r], i, still: true, name: t("Spot"), pts: z.pts, r: z.r }); });
  if (ov.corners) out.push({ kind: "corners", space: "page", rect: [0, 0, 0.001, 0.001], i: 0, still: true, name: t("Corners"), points: ov.corners });
  (ov.retype || []).forEach((z, i) => out.push({ kind: "retype", space: "render", rect: z.rect, i, index: z.index, text: z.text, mode: z.mode, still: true, name: `${z.was || ""} → ${z.text}` }));
  (ov.recolor || []).forEach((z, i) => out.push({ kind: "recolor", space: "render", rect: z.rect, i, mode: z.mode, color: z.color, from: z.from, tol: z.tol, name: t("Recolour") }));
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
  $("#edHint").textContent = ED_TOOLS().find((x) => x.id === ED.tool).name + ": " + ED_TOOLS().find((x) => x.id === ED.tool).hint;
  $("#edColours").classList.toggle("hidden", !["mark", "note"].includes(ED.tool));
  $("#edRc").classList.toggle("hidden", ED.tool !== "recolor");
  $("#edTx").classList.toggle("hidden", ED.tool !== "text");
  $("#edFr").classList.toggle("hidden", ED.tool !== "text");
  document.querySelectorAll("#edTx [data-txm]").forEach((b) => b.classList.toggle("on", b.dataset.txm === ED.tx));
  { const f = $("#edRcF"); f.hidden = !ED.rc.from || ED.rc.mode !== "swap"; if (ED.rc.from) f.style.background = ED.rc.from; $("#edRcC").value = ED.rc.color; $("#edRcAll").classList.toggle("hidden", !(ED.rc.mode === "swap" && ED.rc.from)); $("#edRcP").classList.toggle("hidden", !window.EyeDropper); }
  document.querySelectorAll("#edRc [data-rcm]").forEach((b) => b.classList.toggle("on", b.dataset.rcm === ED.rc.mode));
  document.querySelectorAll("#edRc [data-rc]").forEach((b) => b.classList.toggle("on", b.dataset.rc === ED.rc.color));
  const br = ED.p.overrides.bright || 0;
  $("#edBurn").classList.toggle("hidden", !(ED.p.overrides.redact || []).some((r) => !(ED.p.overrides.burned || []).some((b) => b.join() === r.join())));
  document.querySelectorAll("#ed [data-sl]").forEach((r) => { const v = ED.p.overrides[r.dataset.sl] || 0; r.value = v; document.querySelector(`[data-slv="${r.dataset.sl}"]`).textContent = v; });
  $("#edBr").textContent = br > 0 ? "+" + br : String(br);
  $("#edNoteBox").classList.toggle("hidden", !ED.pending);
  $("#edBack").classList.toggle("hidden", !ED.preview); $("#edMake").classList.toggle("hidden", !!ED.preview);
  const all = edAreas(), shown = all.filter((a) => a.rect && (a.space === space || (space === "preview" && (a.kind === "mark" || a.kind === "note"))));   // highlights travel as PDF annotations
  ED.shown = shown.filter((a) => !(ED.hid && ED.hid.has(edKey(a))));
  $("#edLayer").innerHTML = ED.shown.map((a, n) => `<i class="z ${a.kind} ${a.colour || ""}${a.pending || a.still || ED.preview ? "" : " live"}${ED.sel === n || (ED.multi && ED.multi.has(edKey(a))) ? " sel" : ""}" data-n="${n}" style="left:${a.rect[0] * 100}%;top:${a.rect[1] * 100}%;width:${(a.rect[2] - a.rect[0]) * 100}%;height:${(a.rect[3] - a.rect[1]) * 100}%${a.kind === "recolor" ? `;background:${a.color}40` : ""}">${a.pending || ED.preview ? "" : "<u></u>"}</i>`).join("");
  if (ED.tool === "text" && !ED.preview) edWords();
  if (ED.tool === "corners" && !ED.preview) edCorners();
  const list = all.filter((a) => !a.pending);
  $("#edList").innerHTML = list.map((a, n) => `<div class="ed-item"><span class="dot ${a.kind} ${a.colour || ""}"></span><span>${esc(a.name)}</span><button class="b ic sm eye${(ED.hid || new Set()).has(edKey(a)) ? " off" : ""}" data-eye="${n}" aria-label="${esc(t("Show or hide"))}" title="${esc(t("Show or hide"))}">${edIcon("eye")}</button>${a.final ? "" : `<button class="b ic sm" data-del="${n}" aria-label="${esc(t("Delete"))}" title="${esc(t("Delete"))}">${ico("close")}</button>`}</div>`).join("") || `<div class="hint">${esc(t("Nothing marked on this page yet."))}</div>`;
  $("#edList").querySelectorAll("[data-eye]").forEach((b) => (b.onclick = () => { ED.hid = ED.hid || new Set(); const k = edKey(list[+b.dataset.eye]); ED.hid.has(k) ? ED.hid.delete(k) : ED.hid.add(k); edPaint(); }));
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
const edKey = (a) => `${a.kind}:${a.id != null ? a.id : a.i}`;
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
  await edZone(a.kind, a.kind === "crop" ? { rect: null } : a.kind === "corners" ? { points: null } : { remove: a.i });
  ED.undo.push(() => edZone(a.kind, { rect: a.rect, ...rcExtra(a) }));
}
function edDrag() {
  const layer = $("#edPaper");
  const at = (e) => { const r = $("#edImg").getBoundingClientRect(); return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))]; };
  layer.onpointerdown = (e) => {
    if (ED.preview) return;
    e.preventDefault(); layer.setPointerCapture(e.pointerId);
    if (ED.tool === "recolor" && e.altKey) { const c = ED.sample && ED.sample(e.clientX, e.clientY); if (c) { ED.rc.from = c; if (ED.rc.mode !== "swap") ED.rc.color = c; edPaint(); } return; }
    if (ED.tool === "corners") { const ch = e.target?.closest?.(".ch"); if (ch) edCornerDrag(ch, at); return; }
    if (ED.tool === "spots") {
      const pts = [at(e)], r = 0.006, dot = (q) => { const d = el(`<i class="z spotdot" style="left:${q[0] * 100}%;top:${q[1] * 100}%;width:${r * 200}%;aspect-ratio:1"></i>`); $("#edLayer").append(d); };
      dot(pts[0]);
      layer.onpointermove = (m) => { const q = at(m), l = pts[pts.length - 1]; if (Math.hypot(q[0] - l[0], q[1] - l[1]) > r * 0.6) { pts.push(q); dot(q); } };
      layer.onpointerup = async () => {
        layer.onpointermove = layer.onpointerup = null;
        try { await edZone("spots", { pts: pts.slice(0, 400), r }); ED.undo.push(() => edZone("spots", { remove: (ED.p.overrides.spots || []).length - 1 })); } catch (err) { toast(tsrv(err.message), "bad"); edPaint(); }
      };
      return;
    }
    const wd = e.target?.closest?.(".w");
    if (ED.tool === "text") { if (wd) (e.shiftKey ? edLineEdit(wd) : edWordEdit(wd)); return; }
    const hit = e.target?.closest?.(".z.live");
    if (ED.pan) return edPan(e);
    if (hit && (e.shiftKey || e.metaKey) && ED.shown[+hit.dataset.n]) {          // Shift+click adds an area to the selection or takes it out
      ED.multi = ED.multi || new Set(); const k = edKey(ED.shown[+hit.dataset.n]);
      if (ED.sel != null && ED.shown[ED.sel]) { ED.multi.add(edKey(ED.shown[ED.sel])); ED.sel = null; }
      ED.multi.has(k) ? ED.multi.delete(k) : ED.multi.add(k); return edPaint();
    }
    if (!hit && ED.multi) ED.multi = null;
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
          await edZone(kind, kind === "recolor" ? { rect, mode: ED.rc.mode, color: ED.rc.color, from: ED.rc.from } : { rect });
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
        await edZone(a.kind, { rect, ...rcExtra(a) }); await edZone(a.kind, { remove: a.i });
        ED.undo.push(async () => { await edZone(a.kind, { rect: a.rect, ...rcExtra(a) }); await edZone(a.kind, { remove: zones(a.kind).length - 2 }); });
      }
      ED.sel = ED.shown.findIndex((x) => x.kind === a.kind && x.rect.every((v, i) => Math.abs(v - rect[i]) < 1e-4)); edPaint();
    } catch (err) { toast(tsrv(err.message), "bad"); edPaint(); }
}
/** Arrows move the selected area a little (Shift: more), Delete takes it away. */
async function edSelKey(key, big) {
  if (ED.multi && ED.multi.size > 1 && !edSelKey.busy) {                       // several areas selected: delete or move them together
    edSelKey.busy = true;
    try {
      const group = ED.shown.filter((x) => ED.multi.has(edKey(x)) && !x.final);
      if (key === "Delete" || key === "Backspace") { ED.multi = null; for (const x of group.sort((u, v) => (v.i ?? 0) - (u.i ?? 0))) await edDelete(x); }
      else {
        const d = big ? 0.02 : 0.004, dx = key === "ArrowLeft" ? -d : key === "ArrowRight" ? d : 0, dy = key === "ArrowUp" ? -d : key === "ArrowDown" ? d : 0;
        for (const x of group) { const [a0, b0, a1, b1] = x.rect; if (!x.still && (dx || dy)) await edPlace(x, [Math.max(0, a0 + dx), Math.max(0, b0 + dy), Math.min(1, a1 + dx), Math.min(1, b1 + dy)]); }
      }
    } finally { edSelKey.busy = false; edPaint(); }
    return;
  }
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
function edZoomTo(next, cx, cy) {
  const stage = $("#ed .ed-stage"), paper = $("#edPaper");
  next = Math.min(500, Math.max(100, next));
  const r = paper.getBoundingClientRect(), fx = (cx - r.left) / r.width, fy = (cy - r.top) / r.height;
  stage.classList.toggle("zoomed", next > 101); $("#edZoom").classList.toggle("on", next > 101);
  paper.style.width = next > 101 ? next + "%" : "";
  const q = paper.getBoundingClientRect();
  stage.scrollLeft += q.left + fx * q.width - cx; stage.scrollTop += q.top + fy * q.height - cy;
}
function edPinch() {
  const stage = $("#ed .ed-stage"), paper = $("#edPaper"), pts = new Map(); let start = null;
  const dist = () => { const [a, b] = [...pts.values()]; return Math.hypot(a.x - b.x, a.y - b.y); };
  const mid = () => { const [a, b] = [...pts.values()]; return [(a.x + b.x) / 2, (a.y + b.y) / 2]; };
  stage.addEventListener("pointerdown", (e) => {
    if (e.pointerType !== "touch") return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pts.size === 2) {                                   // two fingers: whatever the first one began is dropped, this is zoom and pan
      paper.onpointermove = paper.onpointerup = null; edPaint();
      start = { d: dist(), w: stage.classList.contains("zoomed") ? parseFloat(paper.style.width) || 220 : 100, m: mid() };
      e.stopPropagation(); e.preventDefault();
    }
  }, true);
  stage.addEventListener("pointermove", (e) => {
    if (!pts.has(e.pointerId)) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pts.size === 2 && start) {
      const m = mid(); edZoomTo(start.w * dist() / Math.max(1, start.d), m[0], m[1]);
      stage.scrollLeft -= m[0] - start.m[0]; stage.scrollTop -= m[1] - start.m[1]; start.m = m;
      e.stopPropagation(); e.preventDefault();
    }
  }, true);
  const end = (e) => { pts.delete(e.pointerId); if (pts.size < 2) start = null; };
  stage.addEventListener("pointerup", end, true); stage.addEventListener("pointercancel", end, true);
}
function edWheel() {
  const stage = $("#ed .ed-stage"), paper = $("#edPaper");
  edPinch();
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
  if (((ED.sel !== null && ED.sel >= 0) || (ED.multi && ED.multi.size > 1)) && ["Delete", "Backspace", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) { e.preventDefault(); return void edSelKey(e.key, e.shiftKey); }
  if (e.key === "Escape" && ED.sel !== null) { ED.sel = null; return edPaint(); }
  if (e.key === "g" || e.key === "G") return void edPreview();
  if (e.key === "z" || e.key === "Z") return edZoom();
  if (e.key === "Enter") { e.preventDefault(); return void edApprove(); }
  if (e.key === "ArrowLeft") return edGo(-1);
  if (e.key === "ArrowRight") return edGo(1);
  if (e.key === "Escape") edClose();
}, true);
document.addEventListener("keyup", (e) => { if (e.code === "Space" && ED) { ED.pan = false; $("#edPaper")?.classList.remove("pan"); } });

/** The Text tool: every recognised word of the straightened page is a box; a click opens it for correction, Tab jumps to the next unsure word. */
async function edWords() {
  const p = ED.p;
  if (!ED.words || ED.words.pos !== p.pos) {
    const d = await api(P(`text/${p.pos}/words`)).catch(() => null);
    ED.words = { pos: p.pos, list: d && d.ready ? d.words : [] };
  }
  const layer = $("#edLayer"); if (!layer || ED.tool !== "text") return;
  layer.querySelectorAll(".w").forEach((x) => x.remove());
  layer.insertAdjacentHTML("beforeend", ED.words.list.map((w) => `<i class="w${w[7] ? " fixed" : w[2] < 80 ? " unsure" : ""}" data-i="${w[0]}" title="${esc(w[8])}" style="left:${w[3] * 100}%;top:${w[4] * 100}%;width:${(w[5] - w[3]) * 100}%;height:${(w[6] - w[4]) * 100}%"></i>`).join(""));
  if (!ED.words.list.length) $("#edWhere").textContent = t("The text of this page has not been read yet - export the book first.");
}
function edWordEdit(box) {
  const w = ED.words.list.find((x) => String(x[0]) === box.dataset.i); if (!w) return;
  const layer = $("#edLayer"); layer.querySelectorAll("input.wi").forEach((x) => x.remove());
  const inp = el(`<input class="wi" value="${esc(w[1])}" style="left:${w[3] * 100}%;top:${w[4] * 100}%;min-width:${Math.max(6, (w[5] - w[3]) * 100)}%;height:${(w[6] - w[4]) * 100}%" aria-label="${esc(t("Text"))}">`);
  layer.append(inp); inp.focus(); inp.select();
  const save = async (next) => {
    const text = inp.value.trim(); inp.remove();
    if (text && text !== w[1] && !/\s/.test(text)) {
      const before = w[1];
      try {
        await api(P(`text/${ED.p.pos}/word`), "POST", { index: w[0], original: w[8], text });
        w[1] = text; w[7] = text !== w[8]; w[2] = 100; toast(t("Saved - takes effect on the next export"), "ok");
        ED.undo.push(async () => { await api(P(`text/${ED.p.pos}/word`), "POST", { index: w[0], original: w[8], text: before }); w[1] = before; w[7] = before !== w[8]; edWords(); });
      } catch (e) { toast(tsrv(e.message), "bad"); }
    }
    await edWords();
    if (next) { const list = ED.words.list, at = list.findIndex((x) => x[0] === w[0]); const n = list.slice(at + 1).find((x) => x[2] < 80 && !x[7]); const b = n && $("#edLayer").querySelector(`.w[data-i="${n[0]}"]`); if (b) edWordEdit(b); }
  };
  const setIn = async () => {
    const text = inp.value.trim(); inp.remove(); if (!text) return;
    try {
      await api(P(`pages/${ED.p.pos}/retype`), "POST", { index: w[0], text, mode: ED.tx });
      const pages = await api(P("pages")); S.pages = pages; const now = pages.find((x) => x.key === ED.p.key); if (now) ED.p = now;
      w[1] = text; w[7] = text !== w[8]; ED.words = null; ED.preview = 0; toast(t("Saved - takes effect on the next export"), "ok");
      ED.undo.push(async () => { const z = (ED.p.overrides.retype || []).findIndex((x) => x.index === w[0]); if (z >= 0) await edZone("retype", { remove: z }); await api(P(`text/${ED.p.pos}/word`), "POST", { index: w[0], original: w[8], text: w[8] }); ED.words = null; edPaint(); });
      await edPreview();
    } catch (e) { toast(tsrv(e.message), "bad"); }
  };
  inp.onkeydown = (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); e.stopPropagation(); setIn(); } else if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); save(false); } else if (e.key === "Tab") { e.preventDefault(); e.stopPropagation(); save(true); } else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); inp.remove(); } else e.stopPropagation(); };
  inp.onblur = () => setTimeout(() => inp.isConnected && inp.remove(), 150);
}

/** Shift + click: the whole line as one field; the same number of words, each changed word is stored as a correction. */
function edLineEdit(box) {
  const w = ED.words.list.find((x) => String(x[0]) === box.dataset.i); if (!w) return;
  const mid = (w[4] + w[6]) / 2, line = ED.words.list.filter((x) => x[4] < mid && mid < x[6]).sort((a, b) => a[3] - b[3]);
  const layer = $("#edLayer"); layer.querySelectorAll("input.wi").forEach((x) => x.remove());
  const x0 = line[0][3], x1 = line[line.length - 1][5];
  const inp = el(`<input class="wi" value="${esc(line.map((x) => x[1]).join(" "))}" style="left:${x0 * 100}%;top:${w[4] * 100}%;width:${(x1 - x0) * 100}%;height:${(w[6] - w[4]) * 100}%" aria-label="${esc(t("Text"))}">`);
  layer.append(inp); inp.focus();
  inp.onkeydown = async (e) => {
    e.stopPropagation();
    if (e.key === "Escape") { e.preventDefault(); inp.remove(); }
    if (e.key !== "Enter") return;
    e.preventDefault();
    const parts = inp.value.trim().split(/\s+/);
    if (parts.length !== line.length) return toast(t("Keep the number of words in the line"), "bad");
    const fixes = line.map((x, k) => ({ x, text: parts[k] })).filter((f) => f.text !== f.x[1]).map((f) => ({ index: f.x[0], text: f.text, was: f.x[1], orig: f.x[8], x: f.x }));
    inp.remove(); if (!fixes.length) return;
    try {
      await api(P(`text/${ED.p.pos}/words`), "POST", { fixes: fixes.map((f) => ({ index: f.index, text: f.text })) });
      fixes.forEach((f) => { f.x[1] = f.text; f.x[7] = f.text !== f.orig; f.x[2] = 100; });
      toast(t("Saved - takes effect on the next export"), "ok");
      ED.undo.push(async () => { await api(P(`text/${ED.p.pos}/words`), "POST", { fixes: fixes.map((f) => ({ index: f.index, text: f.was })) }); fixes.forEach((f) => { f.x[1] = f.was; f.x[7] = f.was !== f.orig; }); edWords(); });
    } catch (err) { toast(tsrv(err.message), "bad"); }
    edWords();
  };
}

/** The Corners tool: four handles on the straightened page; dragging one tells where a corner of the page really is. */
function edCorners() {
  const layer = $("#edLayer"); if (!layer) return;
  layer.querySelectorAll(".ch,.cq").forEach((x) => x.remove());
  const c = ED.p.overrides.corners || [[0.03, 0.03], [0.97, 0.03], [0.97, 0.97], [0.03, 0.97]];
  layer.insertAdjacentHTML("beforeend", c.map((q, k) => `<i class="ch" data-k="${k}" style="left:${q[0] * 100}%;top:${q[1] * 100}%"></i>`).join(""));
  layer.insertAdjacentHTML("beforeend", `<svg class="cq" viewBox="0 0 100 100" preserveAspectRatio="none"><polygon points="${c.map((q) => `${q[0] * 100},${q[1] * 100}`).join(" ")}"/></svg>`);
}
function edCornerDrag(h, at) {
  const layer = $("#edPaper"), k = +h.dataset.k;
  const c = (ED.p.overrides.corners || [[0.03, 0.03], [0.97, 0.03], [0.97, 0.97], [0.03, 0.97]]).map((q) => q.slice());
  const before = ED.p.overrides.corners || null;
  layer.onpointermove = (m) => { c[k] = at(m); h.style.left = `${c[k][0] * 100}%`; h.style.top = `${c[k][1] * 100}%`; const pg = $("#edLayer .cq polygon"); if (pg) pg.setAttribute("points", c.map((q) => `${q[0] * 100},${q[1] * 100}`).join(" ")); };
  layer.onpointerup = async () => {
    layer.onpointermove = layer.onpointerup = null;
    try { await edZone("corners", { points: c }); ED.undo.push(() => edZone("corners", { points: before })); await edPreview(); } catch (err) { toast(tsrv(err.message), "bad"); edPaint(); }
  };
}
