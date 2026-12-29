"use strict";
// The backups below their settings: of this book its states and the way back to one, of all books how old each backup is. The drive may be away.

const BKDATE = (ts) => new Date(ts * 1000).toLocaleString(document.documentElement.lang || undefined, { dateStyle: "medium", timeStyle: "short" });
const bkRow = (name, desc, control, path = "", cls = "") => `<div class="sr ${cls}"><div class="srt"><div class="srn">${name}</div>${desc ? `<div class="srd">${desc}</div>` : ""}${path ? `<span class="srp" title="${esc(path)}">${esc(path)}</span>` : ""}</div><div class="src">${control}</div></div>`;
const bkChip = (text) => `<span class="from warn">${esc(text)}</span>`;
const bkBusy = (book) => (S.jobs || []).some((j) => (!book || j.project === book) && ["backup", "restore", "verify"].includes(j.kind) && (j.state === "running" || j.state === "queued"));
/** What one state is, in a line. */
const bkSays = (s) => [t("{n} pages", { n: s.pages }), fmtMB(s.mb), s.finished ? t("with finished files") : "", (s.left_out || []).length ? t("too large for this drive: {n}", { n: s.left_out.map((x) => x.split("/").pop()).join(", ") }) : ""].filter(Boolean).join(" · ");
const bkButton = (attr, text, on) => `<button type="button" class="b" ${attr} ${on ? "" : "disabled"}>${esc(text)}</button>`;

async function paintBackup(box, book) {
  if (!box || !box.isConnected) return;
  const html = book ? await bkBook(box, book) : await bkAll(box);
  if (html === null || !box.isConnected) return;
  setHtml(box, html);
  clearTimeout(window.bkTimer);                                        // a drive comes and goes, a backup runs: looked at again while this is on the screen
  window.bkTimer = setTimeout(() => { if (S.view === "settings" && box.isConnected) paintBackup(box, book); }, bkBusy() ? 2000 : 15000);
}

async function bkBook(box, book) {
  const d = await askQuiet(`projects/${encodeURIComponent(book)}/backup`); if (!d) return null;
  if (!d.place) return "";
  const at = d.place, here = at.ok, busy = bkBusy(book), last = d.states[0];
  box.onclick = (e) => {
    const s = e.target.closest("[data-bkback]");
    if (e.target.closest("[data-bknow]")) bkStart([book], box, book);
    else if (e.target.closest("[data-bkcheck]")) bkCheck(at.folder, d.book, box, book);
    else if (s) bkBring({ place: at.folder, book: d.book, title: bookTitle(book), states: [d.states[+s.dataset.bkback]], here: true });
  };
  return `<h3>${esc(t("States of this book"))}</h3><div class="sxl">
    ${bkRow(esc(last ? t("Last backup: {d}", { d: BKDATE(d.checked || last.at) }) : t("Not backed up yet")) + (here ? "" : bkChip(t("not connected"))) + (d.same_disk ? bkChip(t("on the same disk as the book")) : ""),
      esc(d.failed ? tsrv(d.failed) : !here ? t("As soon as the drive is there the backup is brought up to date.") : at.name || t("This computer")), bkButton("data-bknow", busy ? t("running") : t("Back up now"), here && !busy), at.shelf)}
    ${d.states.map((s, i) => bkRow(esc(BKDATE(s.at)), esc(bkSays(s)), bkButton(`data-bkback="${i}"`, t("Bring back…"), here && s.id && !busy))).join("")}
    ${last ? bkRow(esc(t("Check the backup")), esc(t("reads every file and compares its checksum")), bkButton("data-bkcheck", t("Check now"), here && !busy)) : ""}</div>`;
}

async function bkAll(box) {
  const d = await askQuiet("backup"); if (!d) return null;
  if (!d.places.length) return "";
  const ready = d.books.filter((b) => b.ok).map((b) => b.name), others = d.places.flatMap((p) => p.others.map((o) => ({ ...o, place: p.folder })));
  box.onclick = (e) => {
    const one = e.target.closest("[data-bkone]"), o = e.target.closest("[data-bkother]");
    if (e.target.closest("[data-bkall]")) bkStart(ready, box, "");
    else if (one) bkStart([one.dataset.bkone], box, "");
    else if (o) { const x = others[+o.dataset.bkother]; bkBring({ place: x.place, book: x.name, title: x.title, states: x.states, here: false }); }
  };
  const say = (b) => [!b.folder ? t("no backup") : b.failed ? tsrv(b.failed) : b.at ? t("Last backup: {d}", { d: BKDATE(b.at) }) : t("Not backed up yet"), b.states ? t("{n} states", { n: b.states }) : "", b.folder && b.at && b.due ? t("changed since") : ""].filter(Boolean).join(" · ");
  return `<h3>${esc(t("Where the backups lie"))}</h3><div class="sxl">
    ${d.places.map((p, i) => bkRow(esc(p.name || t("This computer")) + (p.ok ? "" : bkChip(t("not connected"))), esc(p.ok ? t("{g} GB free", { g: diskGb(p.free_gb) }) : t("As soon as the drive is there the backup is brought up to date.")),
      i ? "" : bkButton("data-bkall", bkBusy() ? t("running") : t("Back up all now"), ready.length && !bkBusy()), p.shelf)).join("")}</div>
    <h3>${esc(t("Books"))}</h3><div class="sxl">
    ${d.books.map((b) => bkRow(esc(bookTitle(b.name)) + (b.same_disk ? bkChip(t("on the same disk as the book")) : ""), esc(say(b)), b.folder ? bkButton(`data-bkone="${esc(b.name)}"`, bkBusy(b.name) ? t("running") : t("Back up now"), b.ok && !bkBusy(b.name)) : "")).join("")}</div>
    ${others.length ? `<h3>${esc(t("Only in the backup"))}</h3><div class="sxl">${others.map((o, i) => bkRow(esc(o.title), esc(`${t("{n} states", { n: o.states.length })} · ${BKDATE(o.states[0].at)}`), bkButton(`data-bkother="${i}"`, t("Bring back…"), !bkBusy()))).join("")}</div>` : ""}`;
}

async function bkStart(books, box, book) {
  for (const b of books) { const j = await api(`projects/${encodeURIComponent(b)}/jobs`, "POST", { kind: "backup" }).catch(() => null); if (j) S.jobs = [j, ...(S.jobs || []).filter((x) => x.id !== j.id)]; }
  paintBackup(box, book);
}
/** Waits for a task and gives its end. */
async function bkDone(id) {
  for (;;) {
    await new Promise((r) => setTimeout(r, 700));
    const j = ((await askQuiet("jobs")) || []).find((x) => x.id === id); if (!j || !["queued", "running"].includes(j.state)) return j;
  }
}
async function bkCheck(place, book, box, shown) {
  const j = await api("backup", "POST", { action: "verify", place, book }).catch(() => null); if (!j) return;
  S.jobs = [j, ...(S.jobs || [])]; paintBackup(box, shown);
  const end = await bkDone(j.id), r = end && end.result;
  if (r && r.files !== undefined) toast(r.bad.length ? t("Damaged or missing in the backup: {n}. The next backup brings them anew if the book still has them.", { n: r.bad.length }) : t("The backup is whole: {n} files checked", { n: r.files }), r.bad.length ? "bad" : "ok");
  paintBackup(box, shown);
}

/** Back to a state: beside the present book, or in its place (that one goes into the bin). */
function bkBring({ place, book, title, states, here }) {
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Bring back “{name}”", { name: title }))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    ${states.length > 1 ? `<label class="bkpick">${esc(t("State"))}<select id="bkState">${states.map((s) => `<option value="${esc(s.id)}">${esc(BKDATE(s.at) + " · " + bkSays(s))}</option>`).join("")}</select></label>` : `<p><b>${esc(BKDATE(states[0].at))}</b> <span class="hint">${esc(bkSays(states[0]))}</span></p>`}
    ${here ? `<p>${esc(t("As a further book: the present one stays as it is, and you can compare the two."))}</p><p>${esc(t("In place of the present one: that goes into the bin, from where you can take it out again."))}</p>` : ""}
    <p class="hint">${esc(t("Every file is compared by checksum. Straightened pages and recognised text are not in the backup: the next export makes them again."))}</p>
    <div class="row" style="justify-content:flex-end"><button class="b" onclick="closeModal()">${esc(t("Cancel"))}</button>${here ? `<button class="b" data-bkgo="1">${esc(t("In place of the present one"))}</button>` : ""}<button class="b pri" data-bkgo="0">${esc(here ? t("As a further book") : t("Bring back"))}</button></div>`);
  $("#modalBody").querySelectorAll("[data-bkgo]").forEach((b) => (b.onclick = async () => {
    const state = $("#bkState") ? $("#bkState").value : states[0].id, j = await api("backup", "POST", { action: "restore", place, book, state, back: b.dataset.bkgo === "1" }).catch(() => null); if (!j) return;
    closeModal(); S.jobs = [j, ...(S.jobs || [])];
    const end = await bkDone(j.id);
    if (end && end.state === "done") { await refreshInfo(); if (S.view === "settings") viewSettings(); }
  }));
}
