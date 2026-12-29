"use strict";
// Which disk for what: measures the disks the person ticks and proposes where books, work files and finished files lie best. Nothing moves without "Apply".

const tuneRow = () => `<div class="sr"><div class="srt"><div class="srn">${esc(t("Optimise performance"))}</div><div class="srd">${esc(t("measures the disks and shares books, work files and finished files out among them"))}</div></div><div class="src"><button class="b" data-tune>${esc(t("Measure…"))}</button></div></div>`;
const TUNE = [["books", "Books"], ["work", "Work files"], ["finished", "Finished files"]];
const tuneSecs = (s) => (s < 10 ? s.toFixed(1) : Math.round(s));

async function tuneDisks() {
  const d = await api("places/plan").catch(() => null); if (!d) return;
  const rows = d.disks, WARN = { "network drive": t("network drive"), "FAT disk": t("FAT disk - files over 4 GB do not fit"), "not writable": t("not writable"), "not connected": t("not connected") };
  const ticked = new Set(rows.filter((r) => r.used && r.ok && !r.warn).map((r) => r.path));      // a drive jbs does not use yet is only touched when it is ticked
  let out = null, busy = false;
  const name = (path) => { const r = rows.find((x) => x.path === path); return r ? placeName(r) : folderName(path); };
  const about = (r, i) => {
    const twin = rows.slice(0, i).find((x) => x.disk && x.disk === r.disk), m = out && out.disks.find((x) => x.path === r.path);
    return [r.solid === true ? t("SSD") : r.solid === false ? t("hard disk") : "", r.ok && r.free_gb != null ? t("{g} GB free", { g: diskGb(r.free_gb) }) : "", r.warn ? WARN[r.warn] || r.warn : "", twin ? t("same disk as {name}", { name: placeName(twin) }) : "",
      m && m.speed ? t("reads {r}, writes {w}, both in turns {b} MB/s", { r: Math.round(m.speed.read), w: Math.round(m.speed.write), b: Math.round(m.speed.both) }) : "", m && m.failed ? tsrv(m.failed) : ""].filter(Boolean).join(" · ");
  };
  openModal(`<div class="tune"><div class="row"><h2 style="margin:0">${esc(t("Optimise performance"))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <p class="hint">${esc(t("An export reads and writes at once. Hard disks are faster when each does only one of the two; the work files belong on the fastest disk."))}</p><div id="tuBox"></div></div>`);
  const box = $("#tuBox");
  const paint = () => {
    const few = new Set(rows.filter((r) => ticked.has(r.path)).map((r) => r.disk || r.path)).size < 2;
    const plan = out && `<h3>${esc(out.change ? t("Best shared out like this") : t("Already as good as these disks allow"))}</h3><div class="sxl">${TUNE.map(([k, title]) => `<div class="sr"><div class="srt"><div class="srn">${esc(t(title))}</div><div class="srd">${esc(out.best[k] === out.now[k] ? t("stays") : t("until now: {name}", { name: name(out.now[k]) }))}</div></div><div class="src tuat" title="${esc(out.best[k])}">${esc(name(out.best[k]))}</div></div>`).join("")}</div>
      <p>${esc(out.change && out.seconds_now ? t("Reading and writing per 100 pages: about {a} s instead of {b} s.", { a: tuneSecs(out.seconds), b: tuneSecs(out.seconds_now) }) : t("Reading and writing per 100 pages: about {a} s.", { a: tuneSecs(out.seconds) }))} <span class="hint">${esc(t("The rest of an export is computing."))}</span></p>
      ${out.moves.length ? `<label class="sr tumove"><span class="srt"><span class="srn">${esc(t("Also for the books that are already there"))}</span><span class="srd">${esc(t("{n} books, {s}: work files and finished files move, the photos stay where they are", { n: out.moves.length, s: fmtMB(out.mb) }))}</span></span><span class="src"><span class="sw"><input type="checkbox" role="switch" id="tuMove"><i></i></span></span></label>` : ""}`;
    box.innerHTML = `<div class="sxl">${rows.map((r, i) => `<label class="sr tudisk"><span class="srt"><span class="srn">${esc(placeName(r))}</span><span class="srd">${esc(about(r, i))}</span></span><span class="src"><span class="sw"><input type="checkbox" role="switch" data-disk="${i}" ${ticked.has(r.path) ? "checked" : ""} ${r.ok && !r.warn && !busy ? "" : "disabled"}><i></i></span></span></label>`).join("")}</div>
      ${plan || ""}<div class="row tuend"><span class="hint" id="tuSay" role="status">${esc(few && !out ? t("Choose at least two disks") : "")}</span><span class="sp"></span>
      <button class="b ${out ? "" : "pri"}" id="tuGo" ${few || busy ? "disabled" : ""}>${esc(out ? t("Measure again") : t("Measure"))}</button>${out ? `<button class="b pri" id="tuSet" ${out.change || out.moves.length ? "" : "disabled"}>${esc(t("Apply"))}</button>` : ""}</div>`;
    $("#tuGo").onclick = go; if (out) { $("#tuSet").onclick = set; const m = $("#tuMove"), ready = () => ($("#tuSet").disabled = !(out.change || (m && m.checked))); ready(); if (m) m.onchange = ready; }
  };
  box.onchange = (e) => { const c = e.target.closest("[data-disk]"); if (!c) return; const r = rows[+c.dataset.disk]; c.checked ? ticked.add(r.path) : ticked.delete(r.path); out = null; paint(); box.querySelector(`[data-disk="${rows.indexOf(r)}"]`).focus({ preventScroll: true }); };
  const go = async () => {
    busy = true; out = null; paint();
    const say = () => { const s = $("#tuSay"); if (s && busy) askQuiet("places/plan").then((x) => { if (busy && s.isConnected && x) s.textContent = x.at && x.at !== "-" ? t("Measuring {name}…", { name: x.at }) : t("Measuring…"); }); };
    $("#tuSay").textContent = t("Measuring…"); const tick = setInterval(say, 1500);
    try { out = await api("places/plan", "POST", { action: "measure", paths: [...ticked] }); } catch { out = null; } finally { clearInterval(tick); busy = false; }
    if (box.isConnected) paint();
  };
  const set = async () => {
    $("#tuSet").disabled = true;
    const r = await api("places/plan", "POST", { action: "apply", move: !!($("#tuMove") && $("#tuMove").checked) }).catch(() => null);
    if (!r) { if (box.isConnected) paint(); return; }
    closeModal(); toast(r.jobs.length ? t("Set. The books are being moved, see the queue.") : t("Set. New books and the next exports follow."), "ok");
    DISK.at = 0; paintDisk(); if (S.view === "settings") viewSettings(); else if ($("#places")) paintPlaces($("#places"));
  };
  paint();
}
