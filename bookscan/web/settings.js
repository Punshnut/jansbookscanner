"use strict";
// View: settings. Two levels - this book, or all books - and every setting can be taken back at its level:
// built in default  <  what is set for all books  <  what is set for this book. A change is saved at once.

const SETDEF = () => [
  [t("Capture"), [["mode", t("Default mode"), ["auto", "manual"]], ["layout", t("Layout"), ["double", "single"]], ["auto_shots", t("Captures per page (best counts)"), 1], ["auto_shot_gap_s", t("Pause between those captures (s)"), 0.05], ["blur_check", t("Blurred check: a soft shot is retried, then reported"), "bool"], ["burst_mode", t("Burst mode: many pictures, the best one counts"), "bool"], ["burst_frames", t("Pictures per burst"), 1], ["burst_keep", t("Other shots kept (0-2)"), 1], ["settle_s", t("Calm time before capture (s)"), 0.1], ["motion_on", t("Motion above"), 0.5], ["motion_off", t("Calm below"), 0.1], ["duplicate_thresh", t("Same picture below this difference"), 0.5], ["jpeg_quality", t("JPEG quality (raw)"), 1], ["expected_pages", t("Book length (pages, 0 = unknown)"), 1], ["setup_check", t("Set-up check when a scan starts"), "bool"], ["auto_spine", t("Recognise a standing book as its spine"), "bool"], ["glare_second_shot", t("Reflections: ask for a second capture"), "bool"], ["shift_second_shot", t("Maps/posters: ask for a second, shifted capture"), "bool"], ["knock_trigger", t("Capture on a knock on the table (microphone)"), "bool"], ["knock_ratio", t("Knock sensitivity (lower = more sensitive)"), 0.5], ["auto_check_after_scan", t("Check automatically when a scan ends"), "bool"], ["page_identity", t("Recognise pages by their content (no duplicates, a better shot replaces an older one)"), "bool"]]],
  [t("Sound"), [["sound", t("Sound"), "bool"], ["speech", t("Speech output"), "bool"], ["mute", t("Mute everything (no sound, no speech)"), "bool"]]],
  [t("Camera"), [["camera_name", t("Camera"), "camera"], ["width", t("Camera resolution (width, 0 = the largest the camera offers)"), 1], ["height", t("Camera resolution (height, 0 = the largest the camera offers)"), 1], ["warmup_s", t("Warm-up of the camera (s)"), 0.5], ["field_width_mm", t("Width of the picture on the table (mm, without a mat)"), 5], ["focal_factor", t("Lens factor (focal length / picture width)"), 0.01], ["preview_rest_min", t("Preview rests after minutes without use (0 = never)"), 1], ["overlay_style", t("Look of the live overlay"), ["calm", "hud", "minimal"]], ["overlay_book", t("Outline of the book"), "bool"], ["overlay_objects", t("Objects"), "bool"], ["overlay_spine", t("Gutter"), "bool"]]],
  [t("Computer"), [["background", t("Work while scanning (check = geometry, text and early findings)"), ["check", "off"]], ["power_save", t("Power saving mode (fewer worker processes, for slow computers and batteries)"), "bool"], ["battery_slow", t("On battery: one worker in the background"), "bool"], ["workers", t("Worker processes (0 = automatic)"), 1], ["auto_clean", t("Clean up temporary files after an export"), "bool"]]],
  [t("Storage"), [["export_dir", t("Also put finished exports into this folder"), "text"], ["backup_dir", t("Save a copy after every scan into this folder"), "text"]]],
  [t("Output"), [["out_dpi", t("Color/gray dpi"), 50], ["bw_dpi", t("B/w dpi"), 50], ["denoise", t("Denoising (0 = off)"), 1], ["sharpen", t("Sharpening"), 0.1], ["jpeg_out", t("JPEG quality in PDF"), 1], ["sheet_format", t("Single sheets: straighten to format"), ["off", "auto", "a4", "a5", "a6", "letter"]], ["crop_to", t("Page edges: text = type area stays put, paper = follow the paper"), ["text", "paper"]], ["own_page_sizes", t("Fold-outs and maps keep their own size"), "bool"], ["match_pages", t("Even out different light across the book"), "bool"], ["auto_turn", t("Turn pictures that stand on their head"), "bool"], ["bw_method", t("Black and white: method"), ["adaptive", "sauvola", "wolf", "otsu"]], ["volume_pages", t("Also in parts of this many pages (0 = off)"), 50], ["pdfa", t("Also archive copies (PDF/A)"), "bool"], ["paper_texture", t("Imitate paper texture"), "bool"], ["keep_paper_tone", t("Keep paper tone"), "bool"], ["keep_original", t("True to the original: keep stamps, notes and stickers"), "bool"]]],
  [t("Text"), [["turn_content", t("Turn sideways pages upright"), "bool"], ["tables", t("Recognise tables"), "bool"], ["formulas", t("Recognise formulas"), "bool"], ["chemistry", t("Correct chemical formulas"), "bool"], ["notes_in_pdf", t("Notes and markings in the PDFs"), "bool"], ["interactive_lists", t("Clickable indexes and lists"), "bool"], ["ocr", t("Read the text on export (OCR)"), "bool"], ["reading_direction", t("Reading direction (ltr = left to right)"), ["ltr", "rtl"]], ["ocr_langs", t("OCR languages"), ["deu+eng", "deu", "eng", "eng+deu"]], ["pdf_chunk", t("PDF block size (pages)"), 10]]],
];
const BASIC = ["mode", "layout", "sound", "speech", "mute", "page_identity", "setup_check", "camera_name", "export_dir", "backup_dir", "ocr", "ocr_langs", "keep_paper_tone", "crop_to", "own_page_sizes"];
const EXPERT = ["motion_on", "motion_off", "settle_s", "auto_shots", "auto_shot_gap_s", "duplicate_thresh", "knock_ratio", "jpeg_quality", "jpeg_out", "denoise", "sharpen", "bw_method", "bw_dpi", "focal_factor", "field_width_mm", "warmup_s"];

async function viewSettings() {
  const v = $("#v-settings");
  if (S.project) await refreshInfo();
  const info = S.project && S.info ? S.info : null;
  const all = await api("settings");
  const level = info && localStorage.getItem("setScope") !== "all" ? "book" : "all";
  const own = level === "book" ? info.own : all.global;
  const value = (k) => (level === "book" ? info.settings[k] : k in all.global ? all.global[k] : all.defaults[k]);
  const origin = (k) => (level === "book" && k in info.own ? "book" : k in all.global ? "all" : "default");
  const ORIGIN = { book: t("this book"), all: t("all books"), default: t("default") };
  const cams = await api("cameras").catch(() => []);
  const profs = level === "book" ? await api("profiles?lang=" + (typeof LANG !== "undefined" ? LANG : "en")).catch(() => []) : [];
  const input = (k, ty) => {
    const val = value(k);
    if (ty === "camera") return `<select data-k="${k}">${[...new Set([val, ...cams])].map((n) => `<option ${n === val ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>`;
    if (Array.isArray(ty)) return `<select data-k="${k}">${ty.map((o) => `<option ${o === val ? "selected" : ""}>${o}</option>`).join("")}</select>`;
    if (ty === "bool") return `<select data-k="${k}" data-b="1"><option value="true" ${val ? "selected" : ""}>${esc(t("on"))}</option><option value="false" ${!val ? "selected" : ""}>${esc(t("off"))}</option></select>`;
    return ty === "text" ? `<input data-k="${k}" type="text" value="${esc(val)}" size="34">` : `<input data-k="${k}" type="number" step="${ty}" value="${val}">`;
  };
  const lv = localStorage.getItem("setLevel") || "basic";
  const scroll = document.scrollingElement.scrollTop;
  v.innerHTML = `<h2>${esc(t("Settings"))}</h2>
    <div class="row stickytools" style="margin-bottom:10px">
      <div class="seg" id="setScope"><button data-sc="book" class="${level === "book" ? "on" : ""}" ${info ? "" : "disabled"}>${esc(t("This book"))}${info ? ": " + esc(info.metadata.title || S.project) : ""}</button><button data-sc="all" class="${level === "all" ? "on" : ""}">${esc(t("All books"))}</button></div>
      <div class="seg" id="setLevel">${[["basic", t("Basic")], ["more", t("Advanced")], ["all", t("Everything")]].map(([id, label]) => `<button data-lv="${id}" class="${id === lv ? "on" : ""}">${esc(label)}</button>`).join("")}</div>
      <input id="setFind" type="search" placeholder="${esc(t("Search"))}" size="20"><span class="sp"></span>
      <button class="b" id="setAll" ${Object.keys(own).length ? "" : "disabled"}>${esc(t("Reset all ({n})", { n: Object.keys(own).length }))}</button></div>
    <p class="hint">${esc(level === "book" ? t("Changes count for this book only and are saved at once. The arrow takes a change back.") : t("Changes count for every book that has no value of its own, and are saved at once."))}</p>
    ${profs.length ? `<h3>${esc(t("Profile"))}</h3><div class="card"><div class="row"><select id="profSel">${["material", "quality"].map((g) => `<optgroup label="${esc(t(g === "material" ? "Material" : "Quality"))}">${profs.filter((x) => x.group === g).map((x) => `<option value="${esc(x.name)}">${esc(x.title)}</option>`).join("")}</optgroup>`).join("")}</select><button class="b" id="profGo">${esc(t("Apply"))}</button></div><div class="hint" id="profHint"></div></div>` : ""}
    ${SETDEF().map(([g, items]) => `<section><h3>${esc(g)}</h3><div class="card"><div class="set">${items.map(([k, label, ty]) => `<label data-row="${k}" class="${k in own ? "changed" : ""}"><span>${esc(label)}</span>${input(k, ty)}<small class="from ${origin(k)}">${esc(ORIGIN[origin(k)])}</small><button type="button" class="reset" data-reset="${k}" ${k in own ? "" : "disabled"} title="${esc(level === "book" ? t("Take back: use the value for all books") : t("Back to the default"))}" aria-label="${esc(t("Back to the default"))}">↺</button></label>`).join("")}</div>
      ${g === t("Storage") ? `<div id="setPlaces" style="margin-top:14px"></div>` : ""}</div></section>`).join("")}`;
  document.scrollingElement.scrollTop = scroll;
  paintPlaces($("#setPlaces", v));
  const save = async (body) => {
    try { await api(level === "book" ? P() : "settings", "PATCH", body); } catch { /* the reason was shown */ }
    await refreshInfo(); viewSettings();
  };
  v.querySelectorAll("[data-k]").forEach((x) => (x.onchange = () => save({ settings: { [x.dataset.k]: x.dataset.b ? x.value === "true" : x.type === "number" ? Number(x.value) : x.value } })));
  v.querySelectorAll("[data-reset]").forEach((b) => (b.onclick = (e) => { e.preventDefault(); save({ reset: [b.dataset.reset] }); }));
  $("#setAll").onclick = () => { if (confirm(t("Take back all {n} changes on this level?", { n: Object.keys(own).length }))) save({ reset: "all" }); };
  $("#setScope").onclick = (e) => { const b = e.target.closest("[data-sc]"); if (b) { localStorage.setItem("setScope", b.dataset.sc); viewSettings(); } };
  // which settings show: the everyday ones, those one may tune, or all; a search looks through all of them
  const sift = () => {
    const depth = localStorage.getItem("setLevel") || "basic", q = $("#setFind").value.trim().toLowerCase();
    v.querySelectorAll("[data-row]").forEach((row) => {
      const k = row.dataset.row;
      const shown = q ? (row.textContent + " " + k).toLowerCase().includes(q) : depth === "all" || row.classList.contains("changed") || BASIC.includes(k) || (depth === "more" && !EXPERT.includes(k));
      row.classList.toggle("hidden", !shown);
    });
    v.querySelectorAll("section").forEach((s) => s.classList.toggle("hidden", !s.querySelector("[data-row]:not(.hidden)") && !s.querySelector("#setPlaces")));
  };
  $("#setFind").oninput = sift;
  $("#setLevel").onclick = (e) => { const b = e.target.closest("[data-lv]"); if (!b) return; localStorage.setItem("setLevel", b.dataset.lv); $("#setLevel").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); sift(); };
  sift();
  if (profs.length) {
    const hint = () => { const x = profs.find((q) => q.name === $("#profSel").value); $("#profHint").textContent = x ? x.description : ""; };
    $("#profSel").onchange = hint; hint();
    $("#profGo").onclick = async () => { const r = await api(P("profile"), "POST", { name: $("#profSel").value }); toast(r.changed._skipped ? t("Profile applied; the page layout stays, the book is already scanned") : t("Profile applied"), "ok"); viewSettings(); };
  }
}
