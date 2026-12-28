"use strict";
// Free space at the top right: the disk of the open book, without a book the one that takes new books. Pointing at it lists every disk of the settings.
const DISK = { list: null, key: null, at: 0, busy: false };
const DISK_BOOK = ["scan", "import", "pages", "read", "edit", "issues", "export"];      // views that show one book
const diskTone = (g) => (g == null ? "" : g < 5 ? "bad" : g < 8 ? "warn" : "ok");        // the scan warns below 8 GB as well
const diskGb = (g) => (g >= 100 ? Math.round(g) : g);

/** Asks at most once a minute, or at once when another book is meant: nothing here may cost a running scan anything. */
async function paintDisk() {
  if (EMBED) return;
  const book = DISK_BOOK.includes(S.view) && S.project ? S.project : "";
  if (DISK.key === book && Date.now() - DISK.at < 55000) return showDisk();
  if (DISK.busy) return;                                      // a slow network drive: never a second question beside the first
  DISK.busy = true;
  const list = await askQuiet("volumes" + (book ? "?project=" + encodeURIComponent(book) : ""));
  Object.assign(DISK, { list, key: book, at: Date.now(), busy: false });
  showDisk();
  if (book !== (DISK_BOOK.includes(S.view) && S.project ? S.project : "")) paintDisk();
}
function showDisk() {
  const c = $("#disk"), v = DISK.list && (DISK.list.find((x) => x.here) || DISK.list[0]);
  const free = v ? v.free_gb : HEALTH ? HEALTH.free_gb : null, tone = diskTone(free);
  c.classList.toggle("hidden", !v && free == null);
  c.className = "chip " + (c.classList.contains("hidden") ? "hidden" : !tone ? "rec" : tone === "bad" ? "rec" : tone);
  c.textContent = free == null ? t("not connected") : t("{g} GB free", { g: diskGb(free) });
  if (!$("#diskPop").classList.contains("hidden")) fillDiskPop();
}
function fillDiskPop() {
  const uses = (v) => [v.ok && v.uses.includes("books") ? `${t("Books")}: ${v.books}` : "", v.new_books ? t("New books go here") : "", v.uses.includes("export") ? t("Finished files") : "",
    v.uses.includes("backup") ? t("Backups") : "", v.ok && !v.writable ? t("not writable") : ""].filter(Boolean).join(" · ");
  $("#diskPop").innerHTML = (DISK.list || []).map((v) => `<div class="vol ${v.here ? "here" : ""} ${diskTone(v.free_gb)}" title="${esc(v.folders.join("\n"))}"><div><b>${esc(v.name || t("This computer"))}</b><span>${esc(v.ok ? t("{g} GB free of {t} GB", { g: diskGb(v.free_gb), t: v.total_gb }) : t("not connected"))}</span></div>
    ${v.ok ? `<div class="fill"><i style="width:${Math.max(1, Math.min(100, 100 - (100 * v.free_gb) / (v.total_gb || 1))).toFixed(1)}%"></i></div>` : ""}<small>${esc(uses(v))}</small></div>`).join("")
    + `<button tabindex="-1">${esc(t("Storage"))}</button>`;
}
{ const c = $("#disk"), pop = document.createElement("div");
  pop.id = "diskPop"; pop.className = "hidden"; pop.setAttribute("role", "tooltip"); document.body.append(pop); c.setAttribute("aria-describedby", "diskPop");
  let timer = 0, touch = false;
  const hide = () => { clearTimeout(timer); pop.classList.add("hidden"); };
  const show = () => {
    clearTimeout(timer); if (!DISK.list || !pop.classList.contains("hidden")) return;
    fillDiskPop(); pop.classList.remove("hidden");
    const r = c.getBoundingClientRect(), w = pop.offsetWidth;
    pop.style.top = r.bottom + 6 + "px"; pop.style.left = Math.max(12, Math.min(innerWidth - w - 12, r.right - w)) + "px";
    paintDisk();
  };
  const later = (fn, ms) => { clearTimeout(timer); timer = setTimeout(fn, ms); };
  for (const el of [c, pop]) {
    el.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") later(show, 120); });
    el.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") later(hide, 220); });
  }
  c.addEventListener("pointerdown", (e) => { touch = e.pointerType !== "mouse"; });
  c.addEventListener("focus", () => { if (c.matches(":focus-visible")) show(); }); c.addEventListener("blur", () => later(hide, 220));
  c.addEventListener("click", () => { const tap = touch; touch = false; if (tap && DISK.list) { if (pop.classList.contains("hidden")) show(); else hide(); return; } hide(); go("storage"); });
  pop.addEventListener("click", (e) => { if (e.target.closest("button")) { hide(); go("storage"); } });
  document.addEventListener("pointerdown", (e) => { if (!pop.contains(e.target) && !c.contains(e.target)) hide(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
  setInterval(() => { if (!document.hidden) paintDisk(); }, 60000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) paintDisk(); });
}
