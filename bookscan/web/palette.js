// Command palette (Ctrl/Cmd-K) and the keyboard help (?). Loaded after app.js and uses its globals (S, go, api, t, P, toast, VIEWNAME ...).
// Accelerator, not a replacement for the navigation: everything here can also be reached by clicking.
(function () {
  const RECENT = "palette_recent";
  let box = null, items = [], shown = [], cur = 0, opener = null;

  /**
   * Small subsequence matcher: a substring hit beats a scattered one, -1 means no match.
   */
  const fuzzy = (q, s) => {                         // subsequence match; lower is better, -1 = no match
    q = q.toLowerCase(); s = s.toLowerCase();
    if (!q) return 0;
    const at = s.indexOf(q); if (at >= 0) return at;
    let i = 0, last = -1, gaps = 0;
    for (const ch of q) { const k = s.indexOf(ch, i); if (k < 0) return -1; if (last >= 0) gaps += k - last - 1; last = k; i = k + 1; }
    return 100 + gaps;
  };

  /**
   * Gather every command available right now: views, actions, languages, page jump and projects.
   */
  async function collect(q) {
    const out = [];
    const add = (id, label, hint, run) => out.push({ id, label, hint, run });
    for (const v of Object.keys(VIEWNAME)) add("view:" + v, t("Go to {view}", { view: t(VIEWNAME[v]) }), "", () => go(v));
    add("act:check", t("Check the pages"), "", async () => { if (!need()) return; await api(P("jobs"), "POST", { kind: "check" }); toast(t("Check running …")); go("issues"); });
    add("act:export", t("Export the book"), "", () => { if (need()) go("export"); });
    add("act:new", t("New project"), "", () => go("projects"));
    add("act:report", t("Report a problem"), "", () => $("#repProb").click());
    add("act:update", t("Check for updates"), "", () => $("#chkUpd").click());
    add("act:keys", t("Keyboard shortcuts"), "?", () => help());
    for (const l of LANGUAGES) add("lang:" + l.code, t("Language: {name}", { name: l.name }), "", () => { setLang(l.code); applyLanguage(); });
    const n = parseInt(q, 10);
    if (S.project && n > 0) add("page:" + n, t("Open page {n}", { n }), "", async () => { go("pages"); S.pages = await api(P("pages")); S.issues = S.issues || []; const pg = S.pages[n - 1]; if (pg) pageDetail(pg); });
    try { for (const p of await api("projects")) add("proj:" + p.name, t("Open project {name}", { name: p.title || niceName(p.name) }), "", async () => { setProject(p.name); await refreshInfo(); go("pages"); }); } catch {}
    return out;
  }

  function paint() {
    const q = $("#palQ").value.trim();
    const recent = JSON.parse(localStorage.getItem(RECENT) || "[]");
    shown = items.map((it) => ({ it, s: fuzzy(q, it.label) })).filter((x) => x.s >= 0)
      .sort((a, b) => (q ? a.s - b.s : (recent.indexOf(a.it.id) + 1 || 99) - (recent.indexOf(b.it.id) + 1 || 99))).slice(0, 12).map((x) => x.it);
    cur = Math.min(cur, Math.max(shown.length - 1, 0));
    $("#palList").innerHTML = shown.length ? shown.map((it, i) => `<li role="option" id="pal${i}" aria-selected="${i === cur}" class="${i === cur ? "on" : ""}" data-i="${i}"><span>${esc(it.label)}</span><kbd>${esc(it.hint)}</kbd></li>`).join("")
      : `<li class="none">${esc(t("No match"))}</li>`;
    $("#palQ").setAttribute("aria-activedescendant", shown.length ? "pal" + cur : "");
  }

  async function run(it) {
    if (!it) return;
    const recent = [it.id, ...JSON.parse(localStorage.getItem(RECENT) || "[]").filter((x) => x !== it.id)].slice(0, 8);
    localStorage.setItem(RECENT, JSON.stringify(recent));
    close(false);
    await it.run();
  }

  function close(back = true) {
    if (!box) return;
    box.remove(); box = null;
    if (back && opener && document.contains(opener)) opener.focus();
  }

  async function open() {
    if (box) return;
    opener = document.activeElement; cur = 0;
    box = el(`<div class="modal" id="pal" role="dialog" aria-modal="true" aria-label="${esc(t("Command palette"))}"><div class="palbox">
      <input id="palQ" role="combobox" aria-expanded="true" aria-controls="palList" aria-autocomplete="list" autocomplete="off" placeholder="${esc(t("Type a command, a project or a page number"))}">
      <ul id="palList" role="listbox"></ul></div></div>`);
    document.body.append(box);
    $("#palQ").focus();
    items = await collect("");
    paint();
    $("#palQ").oninput = async () => { cur = 0; const q = $("#palQ").value.trim(); if (/^\d+$/.test(q)) items = await collect(q); paint(); };
    $("#palQ").onkeydown = (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); cur = Math.min(cur + 1, shown.length - 1); paint(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); cur = Math.max(cur - 1, 0); paint(); }
      else if (e.key === "Home") { e.preventDefault(); cur = 0; paint(); }
      else if (e.key === "End") { e.preventDefault(); cur = Math.max(shown.length - 1, 0); paint(); }
      else if (e.key === "Enter") { e.preventDefault(); run(shown[cur]); }
      else if (e.key === "Escape") { e.preventDefault(); close(); }
      else if (e.key === "Tab") e.preventDefault();               // focus stays in the field while the palette is open
    };
    $("#palList").onclick = (e) => { const li = e.target.closest("li[data-i]"); if (li) run(shown[+li.dataset.i]); };
    box.addEventListener("mousedown", (e) => { if (e.target === box) close(); });
  }

  // every key in one place, by where it works (menu top right, or "?")
  function help() {
    const groups = [
      [t("Everywhere"), [["Ctrl/Cmd + K", t("Command palette")], ["?", t("Keyboard shortcuts")], ["Ctrl/Cmd + Z", t("Undo the last move or delete")], ["L", t("Calm view: hide or show the bars")], ["F", t("Full screen")], ["Q", t("Shut down jbs …")], ["Esc", t("Close")]]],
      [t("Scan"), [["Space", t("Scan: capture now")], ["S", t("Scan: start or stop")], ["P", t("Scan: pause or continue")], ["M", t("Scan: automatic or manual")], ["U", t("Scan: undo the last capture")], ["PgDn / Enter", t("Scan: capture now (pedal or remote)")], ["R / PgUp", t("Scan: take the last page again")]]],
      [t("Pages"), [["↑ ↓ ← → Enter", t("Page grid: move and open")], ["← →", t("Pages: previous or next page")], ["E R C T A", t("Page window: page, raw, compare, text, analysis")], ["M", t("Edit page")], ["P X U", t("Page window: keep, retake, clear")], ["N D", t("Next problem, mark done")]]],
      [t("Page editor"), [["H", t("Highlight")], ["N", t("Note")], ["S", t("Black out")], ["R", t("Erase")], ["B", t("Picture area")], ["C", t("Keep only this")], ["Z", t("Zoom")], [t("Ctrl/Cmd + wheel"), t("Zoom around the pointer")], [t("Space + drag"), t("Move the zoomed page")], [t("Arrows, Del"), t("Move or delete the selected area")], ["Ctrl/Cmd + Z", t("Undo the last move or delete")], ["G", t("Make preview")], ["Enter", t("Approve and next")]]],
      [t("To do"), [["↑ ↓ Enter R O", t("To do: choose a finding, look, retake, it is fine")]]],
    ];
    openModal(`<div class="row"><h2 style="margin:0">${esc(t("Keyboard shortcuts"))}</h2><span class="sp"></span><button class="b" onclick="closeModal()">${esc(t("Close"))}</button></div>
      <div class="keygrid">${groups.map(([name, rows]) => `<section><h3>${esc(name)}</h3><table class="keys">${rows.map(([k, d]) => `<tr><td><kbd>${esc(k)}</kbd></td><td>${esc(d)}</td></tr>`).join("")}</table></section>`).join("")}</div>
      <p class="hint">${esc(t("In the terminal: q and Enter, or Ctrl+C, closes the program."))}</p>`);
  }

  document.addEventListener("keydown", (e) => {
    const typing = ["INPUT", "SELECT", "TEXTAREA"].includes((document.activeElement || {}).tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); box ? close() : open(); }
    else if (e.key === "?" && !typing && !box) { e.preventDefault(); help(); }
  });
})();
