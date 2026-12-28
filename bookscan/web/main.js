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
/** A package that somebody compiled from the public scripts says so in the top right (a copy of the maintainer's, or one run from the source folder, says nothing). */
function paintBuild() {
  const b = $("#buildBadge"), i = HEALTH && HEALTH.build;
  const own = !!(i && i.channel === "self-built");
  b.classList.toggle("hidden", !own);
  if (!own) return;
  b.textContent = t("Self-built");
  b.title = t("This copy was compiled from the public build scripts ({date}), not made by the maintainer. It carries no official signature.", { date: i.built || "?" });
}
const sysOk = () => HEALTH.tools.tesseract && HEALTH.ocr_langs.includes("deu") && HEALTH.ocr_langs.includes("eng");
function paintSys() {
  const h = HEALTH, c = $("#sys"); if (!h) return;
  const ok = sysOk(), low = h.free_gb < 5;                   // the header speaks only when something is wrong; the quiet line stands at the foot of the menu
  c.classList.toggle("hidden", ok && !low); c.textContent = ok ? t("{g} GB free", { g: h.free_gb }) : t("Tool missing");
  c.onclick = () => (ok ? go("storage") : showComponents());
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
  openExternal("https://github.com/Punshnut/jansbookscanner/issues/new?body=" + encodeURIComponent(body));
};
$("#chkUpd").onclick = (e) => { e.preventDefault(); paintUpdate(true); };
/** Follow the address: a link or a pasted address with another project, view or page works without a reload. */
async function followHash() {
  const hp = new URLSearchParams(location.hash.slice(1)), project = hp.get("project"), view = hp.get("view") || "home";
  if (project && project !== S.project) { setProject(project); try { await refreshInfo(); } catch {} }
  if (view !== S.view || !document.querySelector(".view.on")) go(view);
  if (hp.get("page") && S.project && view !== "edit") {               // a link to one page: open it
    try { S.pages = await api(P("pages")); S.issues = S.issues || []; const pg = S.pages[Number(hp.get("page")) - 1]; if (pg) pageDetail(pg); } catch {}
  }
}
window.addEventListener("hashchange", () => { followHash().catch(() => {}); });
(async function init() {
  // each step may fail on its own (server still warming up, project gone): the start must reach the view anyway
  try { await initLanguages(); } catch {}
  try { languagePicker(applyLanguage); applyStaticI18n(); } catch {}
  try { HEALTH = await api("health"); paintSys(); paintBuild(); } catch {}
  paintUpdate(false);
  const startHash = location.hash;                  // setProject writes the hash (view "home"): keep the address that was opened
  const hp = new URLSearchParams(startHash.slice(1)); if (hp.get("project")) S.project = hp.get("project");
  paintChip(); if (!EMBED) connect();
  try { await fillProjSel(); } catch {}
  if (S.project) { try { setProject(S.project); await refreshInfo(); } catch {} }
  history.replaceState(null, "", startHash || location.pathname + location.search);
  await followHash();
})();


// ---------------------------------------------------------------- menu (top right): things you need now and then, out of the way
(function () {
  const btn = $("#menuBtn"), pop = $("#menuPop");
  const items = () => [[document.fullscreenElement ? t("Leave full screen") : t("Full screen"), toggleFullscreen, "F"], [t("Pedal and remote …"), () => openControls()], [t("Terminal"), () => termToggle(), "Ctrl+`"], [t("Components"), showComponents], [t("Storage"), () => go("storage")], [t("Keyboard shortcuts"), () => document.dispatchEvent(new KeyboardEvent("keydown", { key: "?" }))],
    [t("Report a problem"), () => $("#repProb").click()], [t("Check for updates"), () => $("#chkUpd").click()], [t("Shut down jbs …"), askShutdown, "Q"]];
  const close = () => { pop.classList.add("hidden"); btn.setAttribute("aria-expanded", "false"); };
  btn.onclick = (e) => {
    e.stopPropagation();
    if (!pop.classList.contains("hidden")) return close();
    const looks = [["auto", t("Automatic")], ["light", t("Light")], ["dark", t("Dark")]];
    pop.innerHTML = items().map(([label, , key], i) => `<button role="menuitem" data-i="${i}">${esc(label)}${key ? ` <kbd>${key}</kbd>` : ""}</button>`).join("") +
      `<div class="seg" role="group" aria-label="${esc(t("Appearance"))}" title="${esc(t("Appearance"))}">${looks.map(([id, label]) => `<button data-theme-choice="${id}">${esc(label)}</button>`).join("")}</div>`
      + `<div class="seg" role="group" aria-label="${esc(t("Style"))}" title="${esc(t("Style"))}">${[["cozy", "Cozy"], ["clean", "Clean"]].map(([id, label]) => `<button data-skin-choice="${id}">${label}</button>`).join("")}</div>`
      + `<div class="seg" role="group" aria-label="${esc(t("Font"))}" title="${esc(t("Font: the fonts of your computer, or the same one on every computer"))}">${[["system", t("System")], ["inter", "Inter"], ["source", "Source Sans"]].map(([id, label]) => `<button data-font-choice="${id}">${esc(label)}</button>`).join("")}</div>`
      + `<p class="hint msys"></p>`;
    const sys = () => { if (HEALTH) pop.querySelector(".msys").textContent = sysOk() ? t("ready · {g} GB free", { g: HEALTH.free_gb }) : t("Tool missing"); };
    sys(); api("health").then((h) => { HEALTH = h; paintSys(); sys(); }).catch(() => {});
    pop.classList.remove("hidden"); btn.setAttribute("aria-expanded", "true");
    pop.querySelectorAll("button[data-i]").forEach((b) => (b.onclick = () => { close(); items()[+b.dataset.i][1](); }));
    const mark = () => pop.querySelectorAll("[data-theme-choice]").forEach((b) => b.classList.toggle("on", b.dataset.themeChoice === THEME.choice));
    pop.querySelectorAll("[data-theme-choice]").forEach((b) => (b.onclick = () => { THEME.set(b.dataset.themeChoice); mark(); }));
    const markFont = () => pop.querySelectorAll("[data-font-choice]").forEach((b) => b.classList.toggle("on", b.dataset.fontChoice === FONT.choice));
    pop.querySelectorAll("[data-font-choice]").forEach((b) => (b.onclick = () => { FONT.set(b.dataset.fontChoice); markFont(); }));
    markFont();
    api("fonts").then((have) => pop.querySelectorAll("[data-font-choice]").forEach((b) => { const k = b.dataset.fontChoice; if (k !== "system" && !have[k]) { b.disabled = true; b.title = t("Not installed: run python3 scripts/fetch_fonts.py --ui"); } })).catch(() => {});
    const markS = () => pop.querySelectorAll("[data-skin-choice]").forEach((b) => b.classList.toggle("on", b.dataset.skinChoice === SKIN.choice));
    pop.querySelectorAll("[data-skin-choice]").forEach((b) => (b.onclick = () => { SKIN.set(b.dataset.skinChoice); markS(); }));
    mark(); markS();
  };
  document.addEventListener("click", (e) => { if (!pop.contains(e.target)) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
})();
async function showComponents() {
  const list = await api("components").catch(() => null); if (!list) return;
  const state = (c) => c.job && c.job.state === "running" ? t("installing …") : c.installed ? c.version : c.required ? t("missing") : t("not installed");
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Components"))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <p class="hint">${esc(t("Optional Python packages are installed and updated here. Programs of the system are installed with the command shown, in a terminal."))}</p>
    <table class="clean comps"><tr><th>${esc(t("For"))}</th><th>${esc(t("Installed"))}</th><th>${esc(t("Command"))}</th><th></th></tr>
    ${list.map((c) => `<tr><td>${esc(t(c.for))}</td><td>${esc(state(c))}${c.job && c.job.state === "failed" ? ` <span class="hint" title="${esc(c.job.log)}">${esc(t("failed"))}</span>` : ""}</td><td><code>${esc(c.command)}</code></td>
      <td style="white-space:nowrap">${c.by_program ? `<button class="b" data-i="${esc(c.id)}">${esc(c.installed ? t("Update") : t("Install"))}</button> ` : ""}<button class="b" data-c="${esc(c.command)}">${esc(t("Copy"))}</button></td></tr>`).join("")}</table>`);
  const ld = await api("langdata").catch(() => []);
  if (ld.length) {                                                // language data of the text recognition, loaded on a click from the project's GitHub page
    const mb = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + " MB" : Math.round(n / 1e3) + " kB");
    const row = (r) => `<tr><td><code>${esc(r.pack)}</code> ${esc(r.languages.join(", "))}</td><td>${r.installed ? esc(t("Installed")) : r.job && r.job.state === "running" ? esc(t("downloading …")) : r.job && r.job.state === "failed" ? `<span class="hint" title="${esc(r.job.log)}">${esc(t("failed"))}</span>` : esc(t("not installed"))}</td>
      <td>${r.installed ? "" : `<button class="b" data-pack="${esc(r.pack)}">${esc(t("Download ({size})", { size: mb(r.size) }))}</button>`}</td></tr>`;
    const mine = ld.filter((r) => r.languages.length), rest = ld.filter((r) => !r.languages.length);
    $("#modalBody").insertAdjacentHTML("beforeend", `<h3>${esc(t("Text recognition languages"))}</h3><p class="hint">${esc(t("Language data for the text recognition is loaded from the project's GitHub page, only when you click. Only the request for the file goes out, nothing of your books."))}</p>
      <table class="clean">${mine.map(row).join("")}</table><details style="margin-top:8px"><summary>${esc(t("Show all languages"))}</summary><table class="clean">${rest.map(row).join("")}</table></details>`);
    document.querySelectorAll("#modalBody [data-pack]").forEach((b) => (b.onclick = async () => {
      if (!confirm(t("Load this language data from github.com/Punshnut/jansbookscanner?"))) return;
      await api(`langdata/${b.dataset.pack}/get`, "POST").catch(() => {}); showComponents();
    }));
    if (ld.some((r) => r.job && r.job.state === "running")) setTimeout(() => { if (!$("#modal").classList.contains("hidden") && $(".comps")) showComponents(); }, 2000);
  }
  $("#modalBody").classList.add("wide");
  document.querySelectorAll("#modalBody [data-c]").forEach((b) => (b.onclick = () => navigator.clipboard.writeText(b.dataset.c).then(() => toast(t("Copied"), "ok"))));
  document.querySelectorAll("#modalBody [data-i]").forEach((b) => (b.onclick = async () => {
    if (!confirm(t("Download and install this package from the internet (PyPI)?"))) return;
    await api(`components/${b.dataset.i}/install`, "POST").catch(() => {}); showComponents();
  }));
  if (list.some((c) => c.job && c.job.state === "running")) setTimeout(() => { if (!$("#modal").classList.contains("hidden") && $(".comps")) showComponents(); }, 3000);
}
async function freeSpace() {
  const d = await api("cleanup").catch(() => null); if (!d) return toast(t("Could not read the folders"), "bad");
  const mb = (x) => (x >= 1024 ? (x / 1024).toFixed(1) + " GB" : Math.round(x) + " MB");
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Free up space"))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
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
