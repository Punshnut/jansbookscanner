"use strict";
// Language switch, menu, keyboard handling and start-up. Loaded after all views.
// ---------------------------------------------------------------- language switch: re-render everything in place
async function applyLanguage() {
  applyStaticI18n();
  paintChip(); paintSys(); paintNav(S.view);
  await fillProjSel().catch(() => {});
  if (S.view) VIEWS()[S.view]();          // re-render the open view (keeps project, scan state, preview stream)
  if (S.view === "scan") { renderStrip(); }
  if (!$("#modal").classList.contains("hidden") && S.cur) pageDetail(S.cur);
  paintMonitor();
}
let HEALTH = null;
function paintSys() {
  const h = HEALTH, c = $("#sys"); if (!h) return;
  const ok = h.tools.tesseract && h.ocr_langs.includes("deu") && h.ocr_langs.includes("eng");
  c.textContent = ok ? t("ready · {g} GB free", { g: h.free_gb }) : t("Tool missing"); c.className = "chip " + (ok ? "ok" : "dim");
  $("#motto").textContent = t(h.motto);
}
async function paintUpdate(ask) {
  let u; try { u = await api("update", ask ? "POST" : "GET"); } catch { return; }
  $("#ver").textContent = u.current;
  const c = $("#updChip");
  c.classList.toggle("hidden", !u.newer); if (u.newer) { c.textContent = t("Update available: {v} - download", { v: u.latest }); c.href = u.url; }
  if (u.checking) setTimeout(() => paintUpdate(false), 1500);
  else if (ask) toast(!u.enabled ? t("The update check is switched off") : u.error ? t("Could not reach GitHub") : u.newer ? t("Update available: {v} - download", { v: u.latest }) : t("You have the latest version"), u.newer ? "ok" : "");
}
$("#repProb").onclick = async (e) => {
  e.preventDefault();
  let path = "";
  try { path = (await api("report" + (S.project ? "?project=" + encodeURIComponent(S.project) : ""), "POST")).path; } catch {}
  const body = `**What happened?**\n\n\n**Version:** ${$("#ver").textContent}\n**System:** ${navigator.platform}\n\n(Attach the diagnostic package${path ? ": " + path : ""})`;
  toast(path ? t("Diagnostic package written: {p}", { p: path }) : t("Could not write the diagnostic package"));
  window.open("https://github.com/Punshnut/jansbookscanner/issues/new?body=" + encodeURIComponent(body), "_blank", "noopener");
};
$("#chkUpd").onclick = (e) => { e.preventDefault(); paintUpdate(true); };
(async function init() {
  await initLanguages(); languagePicker(applyLanguage); applyStaticI18n();
  try { HEALTH = await api("health"); paintSys(); } catch {}
  paintUpdate(false);
  const hp = new URLSearchParams(location.hash.slice(1)); if (hp.get("project")) S.project = hp.get("project");
  paintChip(); connect(); await fillProjSel().catch(() => {}); if (S.project) { setProject(S.project); await refreshInfo(); }
  go(hp.get("view") || "home");
  if (hp.get("page") && S.project) {               // a link to one page: open it
    try { S.pages = await api(P("pages")); S.issues = S.issues || []; const pg = S.pages[Number(hp.get("page")) - 1]; if (pg) pageDetail(pg); } catch {}
  }
})();


// ---------------------------------------------------------------- menu (top right): things you need now and then, out of the way
(function () {
  const btn = $("#menuBtn"), pop = $("#menuPop");
  const items = () => [[t("Free up space"), freeSpace], [t("Keyboard shortcuts"), () => document.dispatchEvent(new KeyboardEvent("keydown", { key: "?" }))],
    [t("Report a problem"), () => $("#repProb").click()], [t("Check for updates"), () => $("#chkUpd").click()], [t("Shut down jbs …"), askShutdown, "Q"]];
  const close = () => { pop.classList.add("hidden"); btn.setAttribute("aria-expanded", "false"); };
  btn.onclick = (e) => {
    e.stopPropagation();
    if (!pop.classList.contains("hidden")) return close();
    const looks = [["auto", t("Automatic")], ["light", t("Light")], ["dark", t("Dark")]];
    pop.innerHTML = items().map(([label, , key], i) => `<button role="menuitem" data-i="${i}">${esc(label)}${key ? ` <kbd>${key}</kbd>` : ""}</button>`).join("") +
      `<div class="seg" role="group" aria-label="${esc(t("Appearance"))}" title="${esc(t("Appearance"))}">${looks.map(([id, label]) => `<button data-theme-choice="${id}">${esc(label)}</button>`).join("")}</div>`
      + `<div class="seg" role="group" aria-label="${esc(t("Progress on pictures"))}" title="${esc(t("Progress on pictures"))}">${[["together", t("Rings together")], ["apart", t("Rings apart")]].map(([id, label]) => `<button data-rings-choice="${id}">${esc(label)}</button>`).join("")}</div>`;
    pop.classList.remove("hidden"); btn.setAttribute("aria-expanded", "true");
    pop.querySelectorAll("button[data-i]").forEach((b) => (b.onclick = () => { close(); items()[+b.dataset.i][1](); }));
    const mark = () => pop.querySelectorAll("[data-theme-choice]").forEach((b) => b.classList.toggle("on", b.dataset.themeChoice === THEME.choice));
    pop.querySelectorAll("[data-theme-choice]").forEach((b) => (b.onclick = () => { THEME.set(b.dataset.themeChoice); mark(); }));
    const markR = () => pop.querySelectorAll("[data-rings-choice]").forEach((b) => b.classList.toggle("on", b.dataset.ringsChoice === RINGS.choice));
    pop.querySelectorAll("[data-rings-choice]").forEach((b) => (b.onclick = () => { RINGS.set(b.dataset.ringsChoice); markR(); }));
    mark(); markR();
  };
  document.addEventListener("click", (e) => { if (!pop.contains(e.target)) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
})();
async function freeSpace() {
  const d = await api("cleanup").catch(() => null); if (!d) return toast(t("Could not read the folders"), "bad");
  const mb = (x) => (x >= 1024 ? (x / 1024).toFixed(1) + " GB" : Math.round(x) + " MB");
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Free up space"))}</h2><span class="sp"></span><button class="b" onclick="closeModal()">${esc(t("Close"))}</button></div>
    <p class="hint">${esc(t("{g} GB free. Temporary files and caches are made again when needed; your raw pictures, pages, corrections, notes and finished files are never touched. Temporary files are also cleaned up automatically after an export.", { g: d.free_gb }))}</p>
    <table class="clean"><tr><th>${esc(t("Project"))}</th><th class="n">${esc(t("Raw pictures"))}</th><th class="n">${esc(t("Temporary files"))}</th><th class="n">${esc(t("+ page renderings"))}</th><th class="n">${esc(t("Everything that can be rebuilt"))}</th><th></th></tr>
    ${d.projects.map((p) => `<tr><td>${esc(p.name)}</td><td class="n">${mb(p.raw_mb)}</td><td class="n">${mb(p.light)}</td><td class="n">${mb(p.medium)}</td><td class="n">${mb(p.all)}</td>
      <td style="white-space:nowrap"><button class="b" data-p="${esc(p.name)}" data-l="light">${esc(t("Clear temporary files"))}</button> <button class="b" data-p="${esc(p.name)}" data-l="all">${esc(t("Clear everything"))}</button></td></tr>`).join("") || `<tr><td colspan="6">${esc(t("No projects yet"))}</td></tr>`}</table>`);
  document.querySelectorAll("#modalBody button[data-l]").forEach((b) => (b.onclick = async () => {
    if (b.dataset.l === "all" && !confirm(t("Remove everything that can be rebuilt? The next export will take much longer (the pages are straightened and read again)."))) return;
    try {
      const r = await api(`projects/${encodeURIComponent(b.dataset.p)}/cleanup`, "POST", { level: b.dataset.l });
      toast(t("Freed {n}", { n: mb(r.freed_mb) }), "ok"); freeSpace();
    } catch (e) { toast(String(e.message || e), "bad"); }
  }));
}

// the header wraps to different heights (width, language): what sticks below it needs to know how tall it is
new ResizeObserver(([e]) => document.documentElement.style.setProperty("--hdr", `${Math.round(e.borderBoxSize[0].blockSize)}px`))
  .observe(document.querySelector("header"));
