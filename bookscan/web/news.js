"use strict";
// What happened by itself (a finished export, the end of a scan, a full disk): the server keeps these messages (app/news.py), every browser shows the same
// ones, and reading or removing one here does it everywhere. This file puts the facts into words and gives each message its button.

/** An error in words a reader can use: what the program says about itself (a Python error) goes to the log, not on the screen. */
const TECHNICAL = /^\w*(Error|Exception)\b\s*:|^invalid literal|NoneType|object has no attribute|^'\w+'$|Traceback/;
const plainError = (text) => (TECHNICAL.test(String(text || "")) ? t("Something went wrong inside jbs. The details are in its log.") : tsrv(text));
const spell = (sec) => (sec >= 3600 ? `${Math.floor(sec / 3600)} h ${Math.floor((sec % 3600) / 60)} min` : sec >= 60 ? `${Math.floor(sec / 60)} min ${sec % 60} s` : `${sec || 0} s`);
const NEWS_TEXT = {
  "scan.done": (v) => t("Scan ended: {n} captures in {m} min", { n: v.captures, m: v.minutes }),
  "scan.stopped": (v) => t("The scan stopped by itself: {e}", { e: plainError(v.error) }),
  "check.done": (v) => (v.findings ? t("Check finished, findings to look at: {n}", { n: v.findings }) : t("Check finished, nothing to do")),
  "import.done": (v) => t("Import finished, pictures taken in: {n}", { n: v.captures ?? 0 }) + (v.failed ? " · " + t("could not be read: {n}", { n: v.failed }) : ""),
  "export.done": (v) => [
    v.files == null ? t("{k} finished", { k: jobKind("export") }) : t("Export finished: {pages} pages, {files} files ({mb} MB), {time}", { pages: v.pages, files: v.files, mb: v.mb, time: spell(v.seconds) }),
    v.problems ? t("{n} problems found when the files were opened again", { n: v.problems }) : v.checked ? t("all {n} files checked, no problems", { n: v.checked }) : "",
    v.left_out ? t("Not in the files, could not be processed: positions {n}", { n: v.left_out }) : "",
    v.copy_failed ? t("The copy into the second folder failed: {e}", { e: v.copy_failed }) : "",
    ...(v.watch || []).map((w) => (w.kind === "slower" ? t("Development export tracker (it compares each export with the last one of this book): slower, {now} s per page against {was} s", w)
      : t("Development export tracker (it compares each export with the last one of this book): more findings, {now} warnings against {was}", w))),
  ].filter(Boolean).join(" · "),
  "fill.done": (v) => {
    const open_ = v.unsure + v.duplicate;
    return [v.placed ? t("{n} captures sorted in", { n: v.placed }) : "", v.doubles ? t("{n} pages were captured twice: the better picture was kept, the other is in the trash", { n: v.doubles }) : "",
      open_ ? t("{n} unclear - look at the card in the scan view", { n: open_ }) : "",
      v.missing.length ? t("still missing: {n}", { n: v.missing.join(", ") }) : open_ ? "" : t("All missing pages are in the book")].filter(Boolean).join(" · ");
  },
  disk: (v) => t("The disk is getting full: {g} GB free. Below {s} GB the scan stops.", { g: v.free, s: v.stop }),
  "restore.done": (v) => t("The book is back: {name}", { name: v.name }),
  "copy.done": (v) => t("{n} finished files copied to {p}", { n: v.files, p: folderName(String(v.to).replace(/[\\/][^\\/]+$/, "")) }),
  "backup.fresh": (v) => t("The backup on “{d}” is up to date. The drive can be unplugged.", { d: v.disk }),
  background: () => t("The work in the background has trouble. It tries again by itself."),
};
const newsText = (r) => {
  const v = r.values || {};
  if (NEWS_TEXT[r.code]) return NEWS_TEXT[r.code](v);
  return /\.failed$/.test(r.code) ? t("{k} failed: {e}", { k: jobKind(v.task), e: plainError(v.error) }) : t("{k} finished", { k: jobKind(v.task) });
};
/** The place each message leads to. */
function newsPlace(r) {
  if (r.code === "check.done") return r.values.findings ? "issues" : "export";
  if (r.code === "disk") return "storage";
  if (r.code === "background") return "";
  if (["move.done", "restore.done", "backup.fresh"].includes(r.code)) return "";
  return { scan: "scan", fill: "scan", export: "export", copy: "export", import: "pages" }[r.code.split(".")[0]] || (/failed$/.test(r.code) ? "queue" : "pages");
}
async function openNews(r) {
  if (r.book && r.book !== S.project) {
    if (S.titles && !S.titles[r.book]) return toast(t("This book is not here any more"), "warn");
    setProject(r.book); await refreshInfo();
  }
  go(/\.failed$/.test(r.code) ? "queue" : newsPlace(r));
}
/** The list as the server has it now. Only what is new since the last time floats; what waited before the page was opened rings the bell. */
function takeNews(rows) {
  const known = S.newsUpto;
  for (let i = NOTES.length - 1; i >= 0; i--) if (NOTES[i].srv && !rows.some((r) => r.id === NOTES[i].srv)) { document.querySelectorAll(`#toast [data-note="${NOTES[i].id}"]`).forEach((x) => x.remove()); NOTES.splice(i, 1); }
  for (const r of rows.slice().reverse()) {
    const old = NOTES.find((x) => x.srv === r.id);
    if (old) { old.seen = old.seen || r.seen; if (r.seen) old.pinned = false; continue; }
    const place = newsPlace(r);
    const note = { id: ++noteId, srv: r.id, row: r, head: r.book ? bookTitle(r.book) : "", msg: newsText(r), kind: r.kind, at: r.at * 1000, n: 1, seen: r.seen, book: r.book,
      pinned: !r.seen && (r.kind === "warn" || r.kind === "bad"), action: place ? { label: t("Show"), fn: () => openNews(r) } : null };
    NOTES.push(note);
    if (known !== undefined && r.id > known && !r.seen) float(note);
  }
  NOTES.sort((a, b) => b.at - a.at);
  S.newsUpto = Math.max(known || 0, ...rows.map((r) => r.id));
  if (!$("#drawer").classList.contains("hidden")) readNews();
  paintNotes();
}
const tellNews = (body) => fetch("/api/news", { method: "POST", headers: { "X-JBS": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) }).catch(() => {});
function readNews() { if (S.newsUpto) tellNews({ seen: S.newsUpto }); }
function dropNews(list) { if (list.length) tellNews({ drop: list.map((x) => x.srv) }); }
/** Another language, or the titles of the books have arrived: the messages are put into words again. */
function retellNews() { NOTES.filter((x) => x.srv).forEach((x) => { x.head = x.book ? bookTitle(x.book) : ""; x.msg = newsText(x.row); if (x.action) x.action.label = t("Show"); }); paintNotes(); }
