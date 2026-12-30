"use strict";
// UI translation. English texts are the keys; every other language is one JSON file in web/lang/ (see README there).
// t(key, vars)    - UI text with {placeholders}
// tsrv(text)      - translate texts that come from the server (statuses, errors, hints) by exact match or pattern
// issueText(issue)- message + suggestion of a finding in the current language (templates keyed by issue code)
// setLang(l)      - switch language; app.js re-renders the open view afterwards (see applyLanguage)
let LANG = "en";
let L = null;           // table of the current language; null = English, the keys themselves
let LANGUAGES = [{ code: "en", name: "English" }];

// server texts with variable parts: [id, regex]; the translation is patterns[id] with $1, $2 …
const PATTERNS = [
  ["page_range", /^Page (\d+)-(\d+)$/],
  ["page_saved", /^Page (\d+)$/],
  ["stitch_pair", /^Second capture - pages (\d+) \+ (\d+) will be stitched$/],
  ["move_book", /^Move the book slightly to the (.+)$/],
  ["straighten", /^Straighten the book \((.+)\)$/],
  ["pdf", /^PDF (color|gray|bw|clean|compact)$/],
  ["ocr_langs", /^OCR \((.+)\)$/],
  ["scan_running", /^A scan is already running \(project: (.+)\)\. Stop it first\.$/],
  ["insert_after", /^Cannot insert after page (\d+) - the project has (\d+) pages \(0 = at the very front\)\.$/],
  ["no_such_page", /^Page (\d+) does not exist - the project has (\d+) pages\.$/],
  ["no_such_position", /^Position (\d+) does not exist \(1\.\.(\d+)\)$/],
  ["camera_error", /^Camera not available: (.+)$/],
  ["finished_away", /^The folder for the finished files is not connected: (.+)$/],
  ["raw_gone", /^The raw pictures of this book were deleted on (.+): it can be read, but no longer scanned into, exported or changed$/],
  ["work_away", /^The folder for the work files is not connected: (.+)$/],
  ["backup_away", /^The backup folder is not connected: (.+)$/],
  ["backup_room", /^Not enough room for the backup: ([\d.]+) GB needed, ([\d.]+) GB free \((.+)\)$/],
  ["backup_damaged", /^A file in the backup is damaged: (.+)$/],
  ["backup_missing", /^A file is missing in the backup: (.+)$/],
  ["export_space", /^Not enough disk space for the export: ([\d.]+) GB free, about ([\d.]+) GB needed$/],
  ["export_space_on", /^Not enough disk space for the export: ([\d.]+) GB free, about ([\d.]+) GB needed \((.+)\)$/],
  ["no_project", /^No project found: (.+)$/],
  ["two_pages", /^Give at least two different pages\.$/],
  ["saved_range_good", /^Saved positions (\d+)-(\d+) in good quality - please turn the page$/],
  ["saved_one_good", /^Saved position (\d+) in good quality - please turn the page$/],
  ["saved_range_fair", /^Saved positions (\d+)-(\d+) - quality is fair, please turn the page$/],
  ["saved_one_fair", /^Saved position (\d+) - quality is fair, please turn the page$/],
  ["saved_range_low", /^Saved positions (\d+)-(\d+) - quality is low, please check the light and retake if you can$/],
  ["saved_one_low", /^Saved position (\d+) - quality is low, please check the light and retake if you can$/],
  ["retake_other_page", /^This picture shows another page than the one to be replaced: both are kept, the new one stands behind position (\d+)$/],
  ["already_saved_range", /^Pages (\d+)-(\d+) are already saved in good quality - please turn to a new page$/],
  ["already_saved_place", /^This page \(position (\d+)\) is already saved in good quality - please turn to a new page$/],
  ["already_saved_pos", /^Page (\d+) is already saved in good quality - please turn to a new page$/],
  ["retake_page", /^Retake page (\d+): lay it as before and capture$/]
];

/** str.format-like interpolation: {name} and {name:.Nf}. */
function fmt(tpl, vars = {}) {
  return String(tpl).replace(/\{(\w+)(?::\.(\d)f)?\}/g, (m, k, d) => (k in vars ? (d !== undefined ? Number(vars[k]).toFixed(Number(d)) : vars[k]) : m));
}
const has = (o, k) => !!o && Object.prototype.hasOwnProperty.call(o, k);
const word = (w) => (L && has(L.words, w) ? L.words[w] : w);
function t(key, vars) { return fmt(L && has(L.ui, key) ? L.ui[key] : key, vars); }
/**
 * Translate a server message: exact match first, then the regex PATTERNS; unknown texts stay English.
 */
function tsrv(text) {
  if (!L || !text) return text;
  if (has(L.server, text)) return L.server[text];
  for (const [id, re] of PATTERNS) {
    const m = has(L.patterns, id) && text.match(re);
    if (m) return L.patterns[id].replace(/\$(\d)/g, (_, n) => m[Number(n)].split(" / ").map(word).join(" / "));
  }
  return text;
}
/**
 * Localise a finding from its code and parameters; falls back to the English text of the server.
 */
function issueText(i) {
  if (!L || !has(L.issues, i.code)) return { message: i.message, action: i.action };
  const p = { ...i.params };
  const parts = L.parts || {};
  p.tried = p.tried > 1 ? fmt(parts.tried || "", i.params) : "";
  p.better = i.params && i.params.better_txt ? fmt(parts.better || "", i.params) : "";
  if (p.reason) p.reason = (L.reasons || {})[p.reason] || p.reason;
  if (p.side) p.side = p.side.split(", ").map(word).join(", ");
  if (p.sides) p.sides = p.sides.split(", ").map(word).join(", ");
  const [m, a] = L.issues[i.code];
  return { message: fmt(m, p), action: fmt(a, p) };
}
const TABLES = {};      // the tables of the languages used so far (merged with their base); a language is fetched when it is chosen, never all at once
const RAW = {};
const SECTIONS = ["ui", "server", "patterns", "words", "issues", "reasons", "parts"];
function setLang(l) {
  LANG = TABLES[l] ? l : "en";
  L = TABLES[LANG] || null;
  localStorage.setItem("lang", LANG);
  document.documentElement.lang = LANG;
  document.documentElement.dir = (L && L._meta.dir) || "ltr";
}
const speechLang = () => (L && L._meta.speech) || "en-US";
/** One language file as it is on disk (fetched once). */
const rawLang = (code) => (RAW[code] = RAW[code] || fetch(`lang/${code}.json`).then((r) => { if (!r.ok) throw new Error(code); return r.json(); }));
/** Makes the table of a language ready: its file, and under it the file of its base, and so on. A file that cannot be had leaves the language at English. */
async function ensureLang(code, depth = 0) {
  if (code === "en" || TABLES[code] || depth > 4) return;
  try {
    const own = await rawLang(code), base = (own._meta || {}).base;
    let table = own;
    if (base && base !== code) {
      await ensureLang(base, depth + 1);
      if (TABLES[base]) { table = { _meta: own._meta }; for (const sec of SECTIONS) table[sec] = { ...(TABLES[base][sec] || {}), ...(own[sec] || {}) }; }
    }
    TABLES[code] = table;
  } catch { delete RAW[code]; }
}
/** Switches to a language, fetching it first when it was not used yet. */
async function useLang(code) { await ensureLang(code); setLang(code); }
/** The list of languages, and the stored language, else the first the browser asks for. Only that one language is fetched. */
async function initLanguages() {
  try { LANGUAGES = await (await fetch("api/languages")).json(); } catch {}
  const known = (c) => LANGUAGES.find((x) => x.code.toLowerCase() === c.toLowerCase())
    || LANGUAGES.find((x) => x.code.toLowerCase() === c.toLowerCase().split("-")[0])
    || LANGUAGES.find((x) => x.code.toLowerCase().split("-")[0] === c.toLowerCase().split("-")[0]);
  const wanted = [localStorage.getItem("lang"), navigator.language, ...(navigator.languages || [])].filter(Boolean);
  await useLang((wanted.map(known).find(Boolean) || { code: "en" }).code);
}

// ---------------------------------------------------------------- language picker (made for many languages)
const plain = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();     // "espanol" finds "Español"
/** The order of the language menu: Latin scripts first, then Cyrillic, Greek, right to left, the rest; inside a script alphabetical by name (accents and case ignored),
 *  a variant (Português (Brasil)) right after its base. The same order at any number of languages. */
const SCRIPT_RANK = ["Latin", "Fraktur", "Cyrillic", "Greek", "Georgian", "Armenian", "Hebrew", "Arabic"];
const collator = new Intl.Collator(undefined, { sensitivity: "base", numeric: true });
const scriptRank = (x) => { const i = SCRIPT_RANK.indexOf(x.script || "Latin"); return i < 0 ? SCRIPT_RANK.length : i; };
function languageOrder(a, b) {
  const root = (x) => LANGUAGES.find((y) => y.code === x.base) || x;
  const ra = root(a), rb = root(b);
  return scriptRank(ra) - scriptRank(rb) || (ra.script || "").localeCompare(rb.script || "") || collator.compare(ra.name, rb.name) || (a.base ? 1 : 0) - (b.base ? 1 : 0) || collator.compare(a.name, b.name);
}
function languagePicker(onPick) {
  const btn = document.querySelector("#langBtn"), pop = document.querySelector("#langPop");
  const search = pop.querySelector("input"), list = pop.querySelector("ul");
  let shown = [], at = 0;
  const label = () => {                                 // the header shows the short code, the title the whole name
    document.querySelector("#langCur").textContent = LANG.split("-")[0].toUpperCase();
    btn.title = `${t("Language")}: ${(LANGUAGES.find((x) => x.code === LANG) || {}).name || LANG}`; btn.setAttribute("aria-label", btn.title);
  };
  const close = () => { pop.classList.add("hidden"); btn.setAttribute("aria-expanded", "false"); };
  const pick = async (code) => { await useLang(code); label(); close(); btn.focus(); onPick(); };
  const mark = () => [...list.children].forEach((li, n) => { li.classList.toggle("at", n === at); if (n === at) li.scrollIntoView({ block: "nearest" }); });
  const draw = () => {
    const q = plain(search.value.trim());
    shown = LANGUAGES.filter((x) => plain(x.name).includes(q) || x.code.toLowerCase().startsWith(q)).sort(languageOrder);
    at = Math.max(0, shown.findIndex((x) => x.code === LANG));
    list.replaceChildren(...shown.map((x) => {
      const li = document.createElement("li");
      const prev = shown[shown.indexOf(x) - 1];
      if (prev && (prev.script || "Latin") !== (x.script || "Latin") && !x.base) li.className = "newgroup";
      li.setAttribute("role", "option"); li.setAttribute("aria-selected", String(x.code === LANG)); li.dataset.code = x.code;
      const name = document.createElement("span"), code = document.createElement("small");
      name.textContent = x.name; name.lang = x.code; code.textContent = x.beta ? `${x.code} · beta` : x.code; if (x.beta) li.title = t("Not read through by a native speaker yet: wording may be off. Corrections are welcome.");
      li.append(name, code); li.onclick = () => pick(x.code);
      return li;
    }));
    mark();
  };
  btn.onclick = () => {
    if (!pop.classList.contains("hidden")) return close();
    pop.classList.remove("hidden"); btn.setAttribute("aria-expanded", "true"); search.value = ""; draw(); search.focus();
  };
  search.oninput = draw;
  pop.onkeydown = (e) => {
    e.stopPropagation();                       // the space bar and letters must not trigger scan shortcuts
    if (e.key === "Escape") { close(); btn.focus(); }
    if (e.key === "Enter" && shown[at]) pick(shown[at].code);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); at = (at + (e.key === "ArrowDown" ? 1 : shown.length - 1)) % (shown.length || 1); mark(); }
  };
  document.addEventListener("click", (e) => { if (!e.target.closest("#langBox")) close(); });
  label();
}

/** Translate static HTML: [data-i18n] sets the text, [data-i18n-title] the title attribute. */
function applyStaticI18n() {
  document.documentElement.lang = LANG;
  document.querySelectorAll("[data-i18n]").forEach((n) => { n.textContent = t(n.dataset.i18n); });
  document.querySelectorAll("[data-i18n-label]").forEach((n) => { n.setAttribute("aria-label", t(n.dataset.i18nLabel)); });
  document.querySelectorAll("[data-i18n-title]").forEach((n) => { n.title = t(n.dataset.i18nTitle); });
}
