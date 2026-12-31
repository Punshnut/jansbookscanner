"use strict";
/** What the choices are called on the screen; the settings file keeps the short English word. */
const OPTION = () => ({ auto: t("Automatic"), manual: t("Manual"), off: t("Off"), none: t("Off"), type: t("Type"), year: t("Year"), "year/type": `${t("Year")} / ${t("Type")}`, double: t("double page"), single: t("single page"),
  calm: t("Coloured"), hud: "HUD", minimal: t("Minimal"), text: t("Text"), paper: t("Paper") });
// View: settings. Two levels - this book, or all books - and every setting can be taken back at its level:
// built in default  <  what is set for all books  <  what is set for this book. A change is saved at once.

const SETDEF = () => [
  [t("Documents"), [["bulk_documents", t("Many documents in this project: finish each with a key and a name, one PDF per document"), "bool"],
    ["doc_regions", t("Places whose documents are read (languages, currencies, dates, VAT; none ticked: all, the best fit is taken per document)"), "regions"],
    ["doc_type_words", t("Your own words for kinds of documents (word=Kind; word=Kind)"), "text"],
    ["doc_name_template", t("Name of a document: {date} {type} {sender} {subject} {number} {total} {index}"), "text"],
    ["doc_folders", t("Documents into folders by"), ["none", "type", "year", "year/type"]]]],
  [t("Capture"), [["multi_scan", t("Several separate scans of this book (one tab, one library entry)"), "bool"], ["mode", t("Default mode"), ["auto", "manual"]], ["layout", t("Layout"), ["double", "single"]], ["auto_shots", t("Captures per page (best counts)"), 1], ["auto_shot_gap_s", t("Pause between those captures (s)"), 0.05], ["blur_check", t("Blurred check: a soft shot is retried, then reported"), "bool"], ["repeat_shots", t("Take known pages again"), "bool"], ["burst_mode", t("Burst mode: many pictures, the best one counts"), "bool"], ["burst_frames", t("Pictures per burst"), 1], ["burst_keep", t("Other shots kept (0-2)"), 1], ["settle_s", t("Calm time before capture (s)"), 0.1], ["motion_on", t("Motion above"), 0.5], ["motion_off", t("Calm below"), 0.1], ["duplicate_thresh", t("Same picture below this difference"), 0.5], ["jpeg_quality", t("JPEG quality (raw)"), 1], ["expected_pages", t("Book length (pages, 0 = unknown)"), 1], ["setup_check", t("Set-up check when a scan starts"), "bool"], ["auto_spine", t("Recognise a standing book as its spine"), "bool"], ["glare_second_shot", t("Reflections: ask for a second capture"), "bool"], ["shift_second_shot", t("Maps/posters: ask for a second, shifted capture"), "bool"], ["knock_trigger", t("Capture on a knock on the table (microphone)"), "bool"], ["knock_ratio", t("Knock sensitivity (lower = more sensitive)"), 0.5], ["auto_check_after_scan", t("Check automatically when a scan ends"), "bool"], ["auto_export_after_scan", t("After that check also create the files, once nothing is missing"), "bool"], ["auto_renew_files", t("Renew the finished files by themselves, some minutes after the last edit"), "bool"], ["page_identity", t("Recognise pages by their content (no duplicates, a better shot replaces an older one)"), "bool"]]],
  [t("Sound"), [["sound", t("Sound"), "bool"], ["speech", t("Speech output"), "bool"], ["mute", t("Mute everything (no sound, no speech)"), "bool"]]],
  [t("Camera"), [["camera_name", t("Camera"), "camera"], ["width", t("Camera resolution (width, 0 = the largest the camera offers)"), 1], ["height", t("Camera resolution (height, 0 = the largest the camera offers)"), 1], ["warmup_s", t("Warm-up of the camera (s)"), 0.5], ["field_width_mm", t("Width of the picture on the table (mm, without a mat)"), 5], ["focal_factor", t("Lens factor (focal length / picture width)"), 0.01], ["preview_rest_min", t("Preview rests after minutes without use (0 = never)"), 1], ["overlay_style", t("Look of the live overlay"), ["calm", "hud", "minimal"]], ["overlay_book", t("Outline of the book"), "bool"], ["overlay_objects", t("Objects"), "bool"], ["overlay_spine", t("Gutter"), "bool"]]],
  [t("Computer"), [["drop_duplicates", t("Leave out pages that were photographed twice (the sharper shot stays, the other goes to the bin)"), "bool"], ["repair_mode", t("Check and repair (auto = what is sure is done by itself, ask = nothing without a question)"), ["auto", "ask"]], ["background", t("Work while scanning (check = geometry, text and early findings)"), ["check", "off"]], ["power_save", t("Power saving mode (fewer worker processes, for slow computers and batteries)"), "bool"], ["battery_slow", t("On battery: one worker in the background"), "bool"], ["workers", t("Worker processes (0 = automatic)"), 1], ["auto_clean", t("Clean up temporary files after an export"), "bool"], ["fatigue_notice", t("While scanning: point out when the quality slackens and suggest a pause"), "bool"]]],
  [t("Storage"), [["place_book", t("Books (raw pictures, pages, corrections and notes)"), "place"], ["place_work", t("Work files (straightened pages, recognised text, computed pictures; on a fast disk the export is faster)"), "place"], ["place_finished", t("Finished files (PDFs, text, EPUB, pictures)"), "place"], ["bin_days", t("Empty the bin by itself after (days, 0 = never)"), 1], ["temp_in_scans", t("Keep short-lived work files inside the Scans folder"), "bool"], ["export_dir", t("Also put finished exports into this folder"), "folder"]]],
  [t("Backups"), [["backup_dir", t("Backup folder (a stick, another disk or any folder; the backups lie there in jbsbackup)"), "folder"], ["backup_auto", t("Back up by itself (when a book has changed and the folder is within reach)"), "bool"],
    ["backup_step", t("A new state (what comes in between renews the last one)"), [["change", t("at every change")], ["day", t("once a day")], ["week", t("once a week")]]], ["backup_keep", t("States to keep (older ones make room)"), 1],
    ["backup_days", t("Keep states no longer than (days, 0 = no limit; the newest always stays)"), 1], ["backup_finished", t("Also the finished files (PDFs, text; with the newest state only)"), "bool"]]],
  [t("Output"), [["watermark", t("Watermark"), [["off", t("Off")], ["standard", t("Standard")], ["every", t("on every page")]]], ["paper_clean", t("Paper clean-up (stains, tint, shading and light halos around the print are evened out, the grain of the paper stays)"), [["off", t("Off")], ["light", t("Gentle")], ["normal", t("Normal")], ["strong", t("Strong")]]], ["unaltered", t("Unaltered photo scan"), "bool"], ["out_dpi", t("Color/gray dpi"), 50], ["bw_dpi", t("B/w dpi"), 50], ["denoise", t("Denoising (0 = off)"), 1], ["sharpen", t("Sharpening"), 0.1], ["jpeg_out", t("JPEG quality in PDF"), 1], ["sheet_format", t("Single sheets: straighten to format"), ["off", "auto", "a4", "a5", "a6", "letter"]], ["crop_to", t("Page edges: text = type area stays put, paper = follow the paper"), ["text", "paper"]], ["snap_format", t("Page size: set to the nearest common book format (A5, B5, 17x24 ...) or off"), ["auto", "off", "a4", "a5", "a6", "b5", "b6", "letter", "half-letter", "legal", "17x24", "16x24", "15.5x23.5", "14x22", "13.5x21.5", "12.5x19", "12x19", "11.5x18.5"]], ["own_page_sizes", t("Fold-outs and maps keep their own size"), "bool"], ["skip_empty_pages", t("Leave out completely empty pages"), "bool"], ["match_pages", t("Even out different light across the book"), "bool"], ["auto_turn", t("Turn pictures that stand on their head"), "bool"], ["bw_method", t("Black and white: method"), ["adaptive", "sauvola", "wolf", "otsu"]], ["volume_pages", t("Also in parts of this many pages (0 = off)"), 50], ["pdfa", t("Also archive copies (PDF/A)"), "bool"], ["paper_texture", t("Imitate paper texture"), "bool"], ["keep_paper_tone", t("Keep paper tone"), "bool"], ["keep_original", t("True to the original: keep stamps, notes and stickers"), "bool"]]],
  [t("Text"), [["fulltext_frontmatter", t("Full-text Markdown starts with the details of the book (YAML front matter)"), "bool"], ["fulltext_page_marks", t("Show the printed page number in the full text (*[p. 114]*), to quote by"), "bool"], ["fulltext_emphasis", t("Mark italic and bold words in the full text (*italic*, **bold**), read from the shape of the print"), "bool"], ["fulltext_chunks", t("Also write the text in chunks (one JSON line per paragraph with chapter and page)"), "bool"], ["fulltext_chapters", t("Also write one Markdown file per chapter"), "bool"], ["fulltext_html", t("Also write the book as one HTML file (contents, page anchors)"), "bool"], ["fulltext_cite_keys", t("Page marks with the citation key of the book (*[@Key, p. 114]*, for Pandoc and Obsidian)"), "bool"], ["turn_content", t("Turn sideways pages upright"), "bool"], ["tables", t("Recognise tables"), "bool"], ["formulas", t("Recognise formulas"), "bool"], ["chemistry", t("Correct chemical formulas"), "bool"], ["qr_codes", t("Read QR codes (links)"), "bool"], ["figure_bookmarks", t("Bookmarks for the pictures in the PDFs"), "bool"], ["notes_in_pdf", t("Notes and markings in the PDFs"), "bool"], ["interactive_lists", t("Clickable indexes and lists"), "bool"], ["ocr", t("Read the text on export (OCR)"), "bool"], ["reading_direction", t("Reading direction (ltr = left to right)"), ["ltr", "rtl"]], ["ocr_langs", t("OCR languages"), ["deu+eng", "deu", "eng", "eng+deu"]], ["pdf_chunk", t("PDF block size (pages)"), 10]]],
  [t("Reflowed PDF"), [["reflow", t("Reflowed PDF: the text set anew (pages of a format of your choice, or one long page per chapter), with new page numbers, contents and references"), [["off", t("off")], ["pages", t("pages of a format of your choice")], ["long", t("one long page per chapter")], ["both", t("both")]]],
    ["reflow_format", t("Reflowed PDF: page format"), ["a4", "a5", "a6", "b5", "b6", "letter", "pocket", "screen"]], ["reflow_size", t("Reflowed PDF: type size (pt)"), 0.5], ["reflow_margin", t("Reflowed PDF: margin (mm)"), 1],
    ["reflow_justify", t("Reflowed PDF: justified text"), "bool"], ["reflow_hyphenate", t("Reflowed PDF: hyphenation"), "bool"], ["reflow_marks", t("Reflowed PDF: the old printed page in the margin, to quote by"), "bool"]]],
  [t("Interface"), [["orientation", t("Where you are: the path jbs › book › view"), [["short", t("short, always")], ["long", t("long (whole folder), always")], ["held", t("short, while Ctrl or Option is held")], ["held_long", t("long, while Ctrl or Option is held")], ["off", t("never")]]],
    ["orientation_place", t("Where the path is shown"), [["tabbar", t("in the tab bar")], ["corner", t("bottom left of each pane")]]]]],
];
const BASIC = ["place_book", "place_work", "place_finished", "paper_clean", "watermark", "bulk_documents", "doc_regions", "doc_folders", "repair_mode", "mode", "layout", "sound", "speech", "mute", "page_identity", "setup_check", "camera_name", "export_dir", "backup_dir", "backup_auto", "backup_step", "backup_keep", "backup_days", "ocr", "ocr_langs", "keep_paper_tone", "crop_to", "own_page_sizes"];
const EXPERT = ["motion_on", "motion_off", "auto_shots", "auto_shot_gap_s", "duplicate_thresh", "knock_ratio", "jpeg_quality", "jpeg_out", "denoise", "sharpen", "bw_method", "bw_dpi", "focal_factor", "field_width_mm", "warmup_s"];

// the settings of this browser (not of a book): how jbs looks
const LOCALSET = () => [
  ["ui_theme", t("Colour mode"), [["auto", t("Automatic")], ["light", t("Light")], ["dark", t("Dark")]], () => THEME.choice, (x) => THEME.set(x)],
  ["ui_skin", t("Style"), [["cozy", "Cozy"], ["clean", "Clean"]], () => SKIN.choice, (x) => SKIN.set(x)],
  ["ui_rings", t("Progress on pictures"), [["together", t("Rings together")], ["apart", t("Rings apart")]], () => RINGS.choice, (x) => RINGS.set(x)],
];
let SETCUR = (() => { try { return localStorage.getItem("setCur") || ""; } catch (_) { return ""; } })();   // the group that shows
let SETQ = "";                                           // the search text survives a redraw (every change redraws)
/** "Camera resolution (width, 0 = largest)" -> title and the smaller explanation under it. */
const splitLabel = (l) => { const m = l.match(/^(.*?)\s*\((.*)\)\s*$/); return m && m[2].length > 3 ? [m[1], m[2]] : [l, ""]; };
/** The same, and more: "Name: what it does" is split too, and a short title does not repeat the name of its group. */
const WHOLE = ["fatigue_notice", "battery_slow", "bw_method"];
function rowWords(g, k, label) {
  let [title, desc] = splitLabel(label);
  const m = desc || WHOLE.includes(k) ? null : title.match(/^(.{3,60}?)\s?[:：]\s+(.+)$/s), up = (x) => x.charAt(0).toLocaleUpperCase() + x.slice(1);
  if (title.startsWith(g) && /^\s?:/.test(title.slice(g.length)) && title.length - g.length < 48) return [up(title.slice(g.length).replace(/^\s?:\s*/, "")), desc];
  return m ? [m[1], m[2]] : [title, desc];
}

async function viewSettings() {
  const v = $("#v-settings");
  if (S.project) await refreshInfo();
  const info = S.project && S.info ? S.info : null;
  const all = await api("settings");
  const level = info && localStorage.getItem("setScope") !== "all" ? "book" : "all";
  const own = level === "book" ? info.own : all.global;
  const value = (k) => (level === "book" ? info.settings[k] : k in all.global ? all.global[k] : all.defaults[k]);
  const origin = (k) => (level === "book" && k in info.own ? "book" : k in all.global ? "all" : "default");
  const ORIGIN = { book: t("this book"), all: t("all books"), default: "" };           // only what differs from the default is named
  const tag = (from) => (ORIGIN[from] ? `<small class="from ${from}">${esc(ORIGIN[from])}</small>` : "");
  const back = (attr, on) => `<button type="button" class="reset" ${attr} ${on ? "" : "disabled"} title="${esc(level === "book" ? t("Take back: use the value for all books") : t("Back to the default"))}" aria-label="${esc(t("Back to the default"))}">↺</button>`;
  const sets = await placeSettings(level === "book" ? S.project : "");
  const cams = await api("cameras").catch(() => []);
  const profs = level === "book" ? await api("profiles?lang=" + (typeof LANG !== "undefined" ? LANG : "en")).catch(() => []) : [];
  const regions = await api("regions?lang=" + (typeof LANG !== "undefined" ? LANG : "en")).catch(() => []);
  const input = (k, ty, name = "") => {
    const val = value(k), aria = name ? ` aria-label="${esc(name)}"` : "";
    if (ty === "regions") return `<div class="chips" data-regions="${k}">${regions.map((r) => `<label class="chk" title="${esc(r.languages.join(" + ") + " · " + r.currency + " · " + r.types.slice(0, 4).join(", "))}"><input type="checkbox" data-rg="${esc(r.id)}" ${(val || []).includes(r.id) ? "checked" : ""}> ${esc(r.title)}${r.missing && r.missing.length ? ` <span class="hint">(${esc(t("language data missing: {l}", { l: r.missing.join(", ") }))})</span>` : ""}</label>`).join("")}</div>`;
    if (ty === "camera") return `<select data-k="${k}"${aria}>${[...new Set([val, ...cams])].map((n) => `<option ${n === val ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>`;
    if (Array.isArray(ty)) return `<select data-k="${k}"${aria}>${ty.map((o) => { const [v, l] = Array.isArray(o) ? o : [o, OPTION()[o] || (/^[ab]\d$/.test(o) ? o.toUpperCase() : o)]; return `<option value="${esc(v)}" ${v === val ? "selected" : ""}>${esc(l)}</option>`; }).join("")}</select>`;
    if (ty === "bool") return `<label class="sw"><input type="checkbox" role="switch" data-k="${k}" data-b="1"${aria} ${val ? "checked" : ""}><i></i></label>`;
    if (ty === "folder") return `<button type="button" class="plbtn" data-folder="${k}"${aria} title="${esc(val || t("Off"))}">${ico("folder")}<span>${esc(val ? folderName(val) : t("Off"))}</span><i></i></button>`;
    return ty === "text" ? `<input data-k="${k}"${aria} type="text" value="${esc(val)}">` : `<input data-k="${k}"${aria} type="number" step="${ty}" value="${val}">`;
  };
  const lv = localStorage.getItem("setLevel") || "basic";
  const scroll = $(".libbody", v)?.scrollTop || 0;
  const groups = [...(profs.length ? [{ g: t("Profile"), id: "sgProfile", prof: true }] : []), ...SETDEF().map(([g, items]) => ({ g, id: "sg" + g.replace(/\W+/g, "_"), items })), { g: t("Appearance"), id: "sgLook", local: true, items: LOCALSET() }];
  const rowHtml = (g, [k, label, ty]) => {
    const [title, desc] = rowWords(g, k, label), mod = k in own;
    if (ty === "place") {                                                     // where things lie: not a value of the book but the place itself (places.js)
      const use = PLSET[k], x = sets.own ? sets.own[use] : sets.all[use], differs = sets.own ? use !== "book" && x.place !== sets.all[use].place : use === "book" ? !(sets.list.find((f) => f.main) || {}).default : !!x.place;
      const from = differs ? (sets.own ? "book" : "all") : sets.own && sets.all[use].place && use !== "book" ? "all" : "default";
      const more = use === "book" && !sets.own ? t("counts for new books") : !sets.own ? t("books that are there follow with their next export") : x.mb ? fmtMB(x.mb) : "";
      return `<div class="sr ${differs ? "changed" : ""}" data-row="${k}" data-g="${esc(g)}"><div class="srt"><div class="srn" title="${k}">${esc(title)}${use === "book" && sets.own ? "" : tag(from)}</div><div class="srd">${esc(desc)}${more ? ` · ${esc(more)}` : ""}</div>${x.place ? `<span class="srp" title="${esc(x.place)}">${esc(x.place)}</span>` : ""}</div>
        <div class="src">${placeButton(k, title, x, sets.list)}</div>${back(`data-plreset="${k}"`, differs)}</div>`;
    }
    return `<div class="sr ${mod ? "changed" : ""} ${ty === "bool" || typeof ty === "number" ? "line" : ty === "regions" ? "wide" : ""}" data-row="${k}" data-g="${esc(g)}"><div class="srt"><div class="srn" title="${k}">${esc(title)}${tag(origin(k))}</div>${desc ? `<div class="srd">${esc(desc)}</div>` : ""}${ty === "folder" && value(k) ? `<span class="srp" title="${esc(value(k))}">${esc(value(k))}</span>` : ""}</div>
      <div class="src">${input(k, ty, title)}</div>${back(`data-reset="${k}"`, mod)}</div>`;
  };
  const localHtml = ([k, label, opts, get]) => `<div class="sr" data-row="${k}" data-local="1" data-g="${esc(t("Appearance"))}"><div class="srt"><div class="srn">${esc(label)}</div></div>
      <div class="src"><div class="seg" data-lk="${k}">${opts.map(([id, name]) => `<button type="button" data-id="${id}" class="${get() === id ? "on" : ""}">${esc(name)}</button>`).join("")}</div></div></div>`;
  const profHtml = (group) => profs.filter((x) => x.group === group).map((x) => `<div class="sr" data-row="profile_${esc(x.name)}" data-local="1" data-g="${esc(t("Profile"))}"><div class="srt"><div class="srn">${esc(x.title)}</div><div class="srd">${esc(x.description)}</div></div>
      <div class="src"><button type="button" class="b" data-prof="${esc(x.name)}" aria-label="${esc(`${t("Apply")}: ${x.title}`)}">${esc(t("Apply"))}</button></div></div>`).join("");
  const groupHtml = (x) => (x.prof ? ["material", "quality"].map((m) => `<h3>${esc(x.g)} · ${esc(t(m === "material" ? "Material" : "Quality"))}</h3><div class="sxl">${profHtml(m)}</div>`).join("")
    : `<h3>${esc(x.g)}${x.items.some(([k]) => String(k).startsWith("fulltext")) ? betaBadge() : ""}${x.local ? `<small>${esc(t("This browser"))}</small>` : ""}</h3><div class="sxl">${x.items.map((it) => (x.local ? localHtml(it) : rowHtml(x.g, it))).join("")}</div>${x.g === t("Storage") ? `<div id="setPlaces"></div>` : x.g === t("Backups") ? `<div id="setBackup"></div>` : ""}`);
  const changes = Object.keys(own).length;
  v.innerHTML = `<div class="libtop"><div class="libbar sxbar">
      <input id="setFind" type="search" placeholder="${esc(t("Search settings"))}" value="${esc(SETQ)}" autocomplete="off" aria-label="${esc(t("Search settings"))}">
      <div class="seg" id="setScope"><button data-sc="book" class="${level === "book" ? "on" : ""}" ${info ? `title="${esc(info.metadata.title || niceName(S.project))}"` : "disabled"}>${esc(t("This book"))}</button><button data-sc="all" class="${level === "all" ? "on" : ""}">${esc(t("All books"))}</button></div>
      <div class="seg" id="setLevel">${[["basic", t("Basic")], ["more", t("Advanced")], ["all", t("Everything")]].map(([id, label]) => `<button data-lv="${id}" class="${id === lv ? "on" : ""}">${esc(label)}</button>`).join("")}</div></div>
    <div class="sxsub"><p class="hint">${esc(level === "book" ? t("Changes count for this book only and are saved at once. The arrow takes a change back.") : t("Changes count for every book that has no value of its own, and are saved at once."))}</p><button type="button" id="setAll" ${changes ? "" : "disabled"}>${esc(t("Reset all ({n})", { n: changes }))}</button></div>
    </div><div class="libbody"><div class="sx"><nav class="sxnav" aria-label="${esc(t("Settings"))}">${groups.map((x) => `<button type="button" data-go="${x.id}"><span>${esc(x.g)}</span><em></em></button>`).join("")}</nav>
    <div class="sxbody">${groups.map((x) => `<section class="sxg" id="${x.id}">${groupHtml(x)}</section>`).join("")}
    <p class="hint hidden" id="setNone">${esc(t("No setting matches"))}</p></div></div></div>`;
  const body = $(".libbody", v); fitPane(body); body.scrollTop = scroll;
  paintPlaces($("#setPlaces", v), false);
  const placed = async (k, path) => { if (await choosePlace(k, sets.own ? S.project : "", sets, path)) { DISK.at = 0; paintDisk(); viewSettings(); } };
  v.querySelectorAll("[data-place]").forEach((b) => (b.onclick = () => placed(b.dataset.place)));
  v.querySelectorAll("[data-plreset]").forEach((b) => (b.onclick = () => placed(b.dataset.plreset, sets.own ? sets.all[PLSET[b.dataset.plreset]].place : b.dataset.plreset === "place_book" ? (sets.list.find((f) => f.main) || {}).path : "")));
  v.querySelectorAll("[data-folder]").forEach((b) => (b.onclick = async () => {
    const k = b.dataset.folder, path = await pickPlace({ title: b.getAttribute("aria-label"), now: value(k), none: t("Off"), use: k === "backup_dir" ? "backup" : "" });
    if (path !== null && path !== value(k)) save({ settings: { [k]: path } });
  }));
  paintBackup($("#setBackup", v), level === "book" ? S.project : "");
  const save = async (body) => {
    try { await api(level === "book" ? P() : "settings", "PATCH", body); } catch { /* the reason was shown */ }
    await refreshInfo(); viewSettings();
  };
  v.querySelectorAll("[data-k]").forEach((x) => (x.onchange = () => save({ settings: { [x.dataset.k]: x.dataset.b ? (x.type === "checkbox" ? x.checked : x.value === "true") : x.type === "number" ? Number(x.value) : x.value } })));
  v.querySelectorAll("[data-regions]").forEach((box) => (box.onchange = () => save({ settings: { [box.dataset.regions]: [...box.querySelectorAll("[data-rg]:checked")].map((x) => x.dataset.rg) } })));
  v.querySelectorAll("[data-reset]").forEach((b) => (b.onclick = (e) => { e.preventDefault(); save({ reset: [b.dataset.reset] }); }));
  v.querySelectorAll("[data-lk]").forEach((seg) => (seg.onclick = (e) => {                   // looks of this browser: applied at once, no redraw
    const b = e.target.closest("[data-id]"); if (!b) return;
    LOCALSET().find((x) => x[0] === seg.dataset.lk)[4](b.dataset.id);
    seg.querySelectorAll("button").forEach((o) => o.classList.toggle("on", o === b));
  }));
  $("#setAll").onclick = () => { if (confirm(t("Take back all {n} changes on this level?", { n: Object.keys(own).length }))) save({ reset: "all" }); };
  $("#setScope").onclick = (e) => { const b = e.target.closest("[data-sc]"); if (b) { localStorage.setItem("setScope", b.dataset.sc); viewSettings(); } };
  // which settings show: the everyday ones, those one may tune, or all; a search looks through all of them
  const sift = () => {
    const depth = localStorage.getItem("setLevel") || "basic", q = ($("#setFind").value || "").trim().toLowerCase();
    SETQ = $("#setFind").value;
    v.querySelectorAll("[data-row]").forEach((row) => {
      const k = row.dataset.row;
      const shown = q ? (row.textContent + " " + k + " " + row.dataset.g).toLowerCase().includes(q) : depth === "all" || row.dataset.local || row.classList.contains("changed") || BASIC.includes(k) || (depth === "more" && !EXPERT.includes(k));
      row.classList.toggle("hidden", !shown);
    });
    let any = false;
    v.querySelectorAll(".sxg").forEach((sec) => {
      const n = sec.querySelectorAll("[data-row]:not(.hidden)").length, keep = n || (sec.querySelector("#setPlaces") && !q);
      sec.classList.toggle("hidden", !keep); any = any || !!keep;
      const nb = v.querySelector(`[data-go="${sec.id}"]`); nb.classList.toggle("hidden", !keep); nb.querySelector("em").textContent = n || "";
    });
    v.querySelectorAll(".sxl").forEach((l) => { const none = !l.querySelector("[data-row]:not(.hidden),.sr:not([data-row])"); l.classList.toggle("hidden", none); if (l.previousElementSibling) l.previousElementSibling.classList.toggle("hidden", none); });
    // one group at a time (a search shows every group that has a hit): the page is one screen, not three
    const first = [...v.querySelectorAll(".sxg:not(.hidden)")].map((x) => x.id);
    if (!first.includes(SETCUR)) SETCUR = first.find((x) => x !== "sgProfile") || first[0] || "";
    v.querySelectorAll(".sxg").forEach((sec) => sec.classList.toggle("off", !q && sec.id !== SETCUR));
    v.querySelectorAll("[data-go]").forEach((b) => b.classList.toggle("on", !q && b.dataset.go === SETCUR));
    const bar = v.querySelector(".sxnav"), here = bar.querySelector(".on"); if (here && bar.scrollWidth > bar.clientWidth) bar.scrollLeft = here.offsetLeft - bar.offsetLeft - 12;   // a narrow window: the row of groups moves along
    $("#setNone").classList.toggle("hidden", any);
  };
  $("#setFind").oninput = sift;
  v.querySelector(".sxnav").onclick = (e) => { const b = e.target.closest("[data-go]"); if (!b) return; SETCUR = b.dataset.go; try { localStorage.setItem("setCur", SETCUR); } catch (_) {} $("#setFind").value = ""; sift(); body.scrollTop = 0; };
  window.removeEventListener("scroll", window.setSpy);
  $("#setLevel").onclick = (e) => { const b = e.target.closest("[data-lv]"); if (!b) return; localStorage.setItem("setLevel", b.dataset.lv); $("#setLevel").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); sift(); };
  sift();
  v.querySelectorAll("[data-prof]").forEach((b) => (b.onclick = async () => { const r = await api(P("profile"), "POST", { name: b.dataset.prof }); toast(r.changed._skipped ? t("Profile applied; the page layout stays, the book is already scanned") : t("Profile applied"), "ok"); viewSettings(); }));
}

// ---------------------------------------------------------------- the jbs Companion on the phone: a window of its own (menu), set up, who is connected, disconnect
/** "iPhone, Safari": a short name from what the phone says about itself. */
function deviceName(agent) {
  const a = String(agent || "");
  const os = /iPhone/.test(a) ? "iPhone" : /iPad/.test(a) ? "iPad" : /Android/.test(a) ? t("Android phone") : /Macintosh/.test(a) ? "Mac" : /Windows/.test(a) ? "Windows" : /Linux/.test(a) ? "Linux" : t("Unknown device");
  const br = /Firefox|FxiOS/.test(a) ? "Firefox" : /Edg\//.test(a) ? "Edge" : /CriOS|Chrome/.test(a) ? "Chrome" : /Safari/.test(a) ? "Safari" : "";
  return br ? `${os}, ${br}` : os;
}
const ago = (ts) => { const s = Math.max(0, Math.round(Date.now() / 1000 - ts)); return s < 90 ? t("{n} s ago", { n: s }) : t("{n} min ago", { n: Math.round(s / 60) }); };
/** The phone part of the window "Companion and pedal" (see assist.js): paints into #ctlBody and looks again every 2.5 s while that tab is open. */
async function remotePanel() {
  const paint = async () => {
    const win = $("#ctlBody"); if (!win || $("#modal").classList.contains("hidden") || CTL.tab !== "phone") return;
    let r; try { r = await api("remote"); } catch (e) { win.innerHTML = `<div class="card bad">${esc(tsrv(e.message))}</div>`; return; }
    const urls = r.urls.length ? r.urls : [`http://<${t("this computer")}>:${r.port}/`];
    const state = !r.on ? t("off") : (r.devices || []).length ? t("connected") : t("waiting for a phone");
    const code = String(r.pin || "").replace(/(\d{3})(\d{3})/, "$1 $2");
    const html = `<div class="row"><b>${esc("jbs Companion")}</b><span class="badge2 ${r.on ? ((r.devices || []).length ? "ok" : "wait") : ""}">${esc(state)}</span><small class="hint">${esc(t("beta"))}</small></div>
      <p class="hint">${esc(t("The phone follows the computer: while you scan it shows how the scan goes with big buttons (next page, undo, pause, retake); while you read a book or look at the pages it turns pages, zooms and scrolls; in every other view the buttons are greyed out. It speaks the language of this page."))} ${esc(t("It also has a library: open a book on the phone and turn its pages with a swipe. The phone only shows them, the books stay on this computer. Nothing can be changed from there."))}</p>
      ${r.on ? `<div class="remgrid"><div class="remqr">${r.qr || ""}</div><ol class="remsteps"><li>${esc(t("The phone and this computer are in the same Wi-Fi."))}</li>
        <li>${esc(t("Point the camera of the phone at the code, or type the address:"))}<div>${urls.map((u) => `<b>${esc(u)}</b>`).join("<br>")}</div></li>
        <li>${esc(t("Type the six-digit code:"))}<div class="remcode">${esc(code)}</div></li></ol></div>
      <div class="hint" style="margin-top:10px">${esc(t("Does the page not load on the phone? The phone has to be in the same Wi-Fi as this computer (not on mobile data, not in a guest network); a VPN on the computer or the phone can be in the way."))}</div>
      <h3>${esc(t("Connected phones"))}</h3>
      ${(r.devices || []).length ? `<div class="remdevs">${r.devices.map((d) => `<div class="remdev"><span><b>${esc(deviceName(d.agent))}</b><small>${esc(d.ip)} · ${esc(t("connected {when}", { when: ago(d.since) }))} · ${esc(t("last seen {when}", { when: ago(d.seen) }))}</small></span><button class="b" data-dis="${esc(d.id)}">${esc(t("Disconnect"))}</button></div>`).join("")}</div>` : `<div class="hint">${esc(t("No phone is connected yet."))}</div>`}
      <div class="row" style="margin-top:14px"><button class="b" id="remNew" title="${esc(t("Makes a new code. Every phone is logged out and has to type the new one."))}">${esc(t("New code"))}</button><span class="sp"></span><button class="b bad" id="remOff">${esc(t("Switch off and disconnect everything"))}</button></div>`
      : `<div class="remoff"><ol class="remsteps"><li>${esc(t("Switch the Companion on here."))}</li><li>${esc(t("Open the address or point the phone's camera at the code (the phone has to be in the same Wi-Fi)."))}</li><li>${esc(t("Type the six-digit code that is shown."))}</li></ol>
        <div class="row" style="margin-top:12px"><button class="b pri" id="remOn">${esc(t("Switch on"))}</button></div></div>`}
      <p class="hint" style="margin-top:14px">${esc(t("It is off until you switch it on, stops when jbs closes, and switches itself off after two hours without a phone or a scan. The connection is not encrypted: use it at home, not in a public Wi-Fi."))}</p>`;
    if (win.dataset.html !== html) { win.innerHTML = html; win.dataset.html = html; }
    const act = (body) => async () => { try { await api("remote", "POST", body); } catch (err) { toast(tsrv(err.message), "bad"); } paint(); };
    const on = $("#remOn", win); if (on) on.onclick = act({ on: true });
    const off = $("#remOff", win); if (off) off.onclick = act({ on: false });
    const nc = $("#remNew", win); if (nc) nc.onclick = act({ action: "new_code" });
    win.querySelectorAll("[data-dis]").forEach((b) => (b.onclick = act({ action: "disconnect", device: b.dataset.dis })));
  };
  await paint();
  clearTimeout(window.remWinTimer);
  const again = () => { if (!$("#ctlBody") || $("#modal").classList.contains("hidden") || CTL.tab !== "phone") return; paint(); window.remWinTimer = setTimeout(again, 2500); };
  window.remWinTimer = setTimeout(again, 2500);
}
