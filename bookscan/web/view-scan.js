"use strict";
// View: live scanning.
// ---------------------------------------------------------------- scanning
function startPreview() {
  const i = $("#pv"); if (!i || i.dataset.on) return;
  S.viewer = Math.random().toString(36).slice(2);                 // names this stream, so that it can be kept alive and ended
  i.src = `/api/camera/stream?plain=1&v=${S.viewer}`; i.dataset.on = 1; $("#pvph").textContent = t("Camera starting …"); $("#pvph").classList.remove("rest");
}
function stopPreview() {
  const i = $("#pv");
  if (i) { if (i.dataset.on) i.src = "data:,"; i.removeAttribute("src"); delete i.dataset.on; }
  if ($("#ov")) { $("#ov").classList.add("off"); $("#ovTags").classList.add("off"); $("#ovFoot").replaceChildren(); $("#ovFoot").dataset.html = ""; $("#pvph").textContent = t("Camera picture off"); $("#pvph").classList.add("rest"); }
  if (S.viewer) { const v = S.viewer; S.viewer = null; fetch("/api/camera/rest", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ v }), keepalive: true }).catch(() => {}); }
}

// ready to scan? only shown while something needs attention (or on request), so it does not get in the way during a scan
async function paintPreflight(force) {
  const box = $("#pfCard"); if (!box || !S.project) return;
  const d = await api(P("preflight")).catch(() => null); if (!d || !box.isConnected) return;       // the view may have been rebuilt meanwhile
  if (d.overall === "ok" && !force) { box.innerHTML = ""; return; }
  const mark = { ok: "ok", warn: "check", bad: "problem" };
  box.innerHTML = `<div class="card"><div class="row"><b>${esc(t("Ready to scan?"))}</b><span class="sp"></span><a href="#" id="pfHide">${esc(t("Hide"))}</a></div>
    <ul class="steps">${d.items.map((i) => `<li class="${i.level === "ok" ? "yes" : ""}"><span class="chip hl ${i.level}">${esc(t(mark[i.level]))}</span> ${esc(i.text)}${i.fix && i.level !== "ok" ? ` <span class="hint">- ${esc(i.fix)}</span>` : ""}${i.key === "length" && i.level !== "ok" ? ` <input id="pfLen" type="number" min="1" max="5000" placeholder="${esc(t("pages"))}" style="width:90px"> <button class="b" id="pfLenGo">${esc(t("Save"))}</button>` : ""}</li>`).join("")}</ul></div>`;
  if ($("#pfLenGo")) $("#pfLenGo").onclick = async () => {
    const n = Number($("#pfLen").value); if (!(n >= 1)) return toast(t("Enter the number of pages"), "bad");
    await api(P(), "PATCH", { settings: { expected_pages: n } }); toast(t("Saved"), "ok"); await refreshInfo(); paintPreflight(true);
  };
  $("#pfHide").onclick = (e) => { e.preventDefault(); box.innerHTML = ""; };
}
// the scan coach: one quiet line, only when there is something worth saying (pace, a break, the lamp, halfway marks)
const COACH = {
  light_darker: "The light is about {n} darker than before - check the lamp", light_brighter: "The light is about {n} brighter than before - check the lamp",
  break: "You have been scanning for {n} minutes - a short break is good for hands and eyes", slower: "{pages_h} pages an hour: {n} % slower than your usual pace",
  faster: "{pages_h} pages an hour: {n} % faster than your usual pace", gap: "The page numbers jump from {a} to {b} - was a page skipped?", mark: "{n} % of the book is done ({pages} of {of} pages)",
};
async function paintCoach() {
  const box = $("#coach"); if (!box || !S.project) { clearInterval(S.coachT); return; }
  const h = await api(P("coach")).catch(() => ({}));
  box.textContent = h && h.key && COACH[h.key] ? t(COACH[h.key], h) : "";
  clearInterval(S.coachT); S.coachT = setInterval(() => { if (S.view !== "scan") return clearInterval(S.coachT); paintCoach(); }, 20000);
}
/**
 * Build the scan view: preview, overlay toggles and controls. Live values are filled in later by paintScan().
 */
function viewScan() {
  const v = $("#v-scan");
  if (!S.project) { v.innerHTML = `<div class="card empty"><div class="big">${esc(t("No project chosen yet"))}</div>${esc(t("Choose a project above or create a new one."))}<br><br><button class="b pri" onclick="go('projects')">${esc(t("To the projects"))}</button></div>`; return; }
  // one glance: the status band (what to do, how many pages), the camera, the finished pages. What is set once stands in the four
  // small menus between picture and buttons (kind, place, view, set-up): each says its state on its face and opens upwards over the picture, so nothing moves.
  v.innerHTML = `<div class="herobar"><div class="band"><div id="hero" class="hero idle"></div><div class="count" id="cnt">-<small>${esc(t("pages"))}</small></div><div class="lamp" id="lamp"></div></div></div>
    <div class="scanview">
  <div class="scanmain">
    <div class="preview"><img id="pv" alt=""><svg id="ov" class="off" aria-hidden="true"><path class="ovbook ovshade"/><path class="ovbook ovline"/><path class="ovbook ovready" pathLength="1"/><path class="ovtext"/><path class="ovspine ovdark"/><path class="ovspine ovlight"/><path class="ovthings ovdark"/><path class="ovthings ovlight"/><path class="ovhides ovdark"/><path class="ovhides ovlight"/><path class="ovmarks ovdark"/><path class="ovmarks ovlight"/></svg><div id="ovTags" class="off" aria-hidden="true"></div><div id="ovFoot" aria-hidden="true"></div><div class="ph" id="pvph">${esc(t("Preview off"))}</div>
      <div class="seg" id="ovStyle" title="${esc(t("Look of the live overlay"))}"><button data-os="calm">${esc(t("Coloured"))}</button><button data-os="hud">HUD</button><button data-os="minimal">${esc(t("Minimal"))}</button></div></div>
    <div class="calm" id="calm" role="meter" aria-valuemin="0" aria-valuemax="100" aria-label="${esc(t("Calm of the book"))}"><span class="calmzones"></span><i class="calmfill"></i><b class="calmdot"></b><u class="calmready"></u></div>
    <div class="scanopts" id="scanOpts">
      <div class="opt"><button class="optb" data-opt="kind" aria-expanded="false"><small>${esc(t("Kind"))}</small><b id="optKind"></b></button>
        <div class="optp hidden" data-pop="kind"><div class="optlist" id="kindSeg">
          <button data-kd="page"><b>${esc(t("Page"))}</b><span>${esc(t("The open book, a sheet, a receipt"))}</span></button><button data-kd="glossy"><b>${esc(t("Glossy page"))}</b><span>${esc(t("Shiny paper and posters: several pictures against the glare"))}</span></button>
          <button data-kd="cover"><b>${esc(t("Book cover"))}</b><span>${esc(t("The closed book, one picture"))}</span></button><button data-kd="spine"><b>${esc(t("Book spine"))}</b><span>${esc(t("The book standing on its edge"))}</span></button>
          <button data-kd="flap"><b>${esc(t("Flap with text"))}</b><span>${esc(t("The flap of a jacket, folded open"))}</span></button><button data-kd="foldout"><b>${esc(t("Fold-out"))}</b><span>${esc(t("Map or picture over several pages, from as many pictures as it needs"))}</span></button></div>
          <label class="optc"><input type="checkbox" id="bBurst"><span><b>${esc(t("Burst mode"))}</b><i>${esc(t("Many pictures as fast as the camera delivers them: the best one counts, two more are kept"))}</i></span></label>
          <label class="optc"><input type="checkbox" id="bRepeat"><span><b>${esc(t("Take known pages again"))}</b><i>${esc(t("Pages that are already in the book are photographed again, and the better picture stays. Off: the automatic mode waits for a new page; only flawed pages are taken again."))}</i></span></label>
          <button class="b" id="bDoc" disabled title="${esc(t("The next capture is the first page of a new document; each document gets its own PDF"))}">${esc(t("New document"))}</button></div></div>
      <div class="opt"><button class="optb" data-opt="place" aria-expanded="false"><small>${esc(t("Place"))}</small><b id="optPlace"></b></button>
        <div class="optp hidden" data-pop="place" id="whereCard"><b>${esc(t("Where does it continue?"))}</b>
          <div class="seg" id="placeSeg"><button data-p="append">${esc(t("Append at the end"))}</button><button data-p="after">${esc(t("Insert after …"))}</button><button data-p="replace">${esc(t("Replace page"))}</button></div>
          <label id="placeWrap" class="hidden">${esc(t("Position in the book (not the printed number)"))}<input id="placeN" size="6" type="number" min="0"></label>
          <div class="pcard"><img id="lastImg" alt="" title="${esc(t("Show larger"))}" style="cursor:zoom-in"><div id="lastTxt" class="hint"></div></div></div></div>
      <div class="opt"><button class="optb" data-opt="view" aria-expanded="false"><small>${esc(t("Display"))}</small><b id="optView"></b></button>
        <div class="optp hidden" data-pop="view"><b>${esc(t("Shown in the camera picture"))}</b>
          <label class="optc"><input type="checkbox" data-ov="book" checked><span>${esc(t("Book"))}</span></label><label class="optc"><input type="checkbox" data-ov="spine" checked><span>${esc(t("Gutter"))}</span></label><label class="optc"><input type="checkbox" data-ov="objects" checked><span>${esc(t("Hands and objects"))}</span></label>
          <label class="optc apart"><input type="checkbox" id="pvBtn" checked><span>${esc(t("Camera picture on"))}</span></label>
          <div class="row"><button class="b" id="bMonitor" title="${esc(t("Full-screen monitor, readable from afar"))}">${esc(t("Monitor"))}</button><button class="b" id="bRead" title="${esc(t("The book so far, in a second window"))}">${esc(t("Read along"))}</button></div></div></div>
      <div class="opt"><button class="optb" data-opt="setup" aria-expanded="false"><small>${esc(t("Set-up"))}</small><b id="optSetup"></b></button>
        <div class="optp hidden" data-pop="setup"><div id="lightTxt">${esc(t("Light: -"))}</div>
          <button class="b" id="bTest" title="${esc(t("One test picture: light, resolution and focus before the first page"))}">${esc(t("Test the set-up"))}</button>
          <label class="optc apart"><input type="checkbox" id="bMute"><span><b>${esc(t("Sound"))}</b><i>${esc(t("Beeps, warnings and spoken notes"))}</i></span></label>
          <label class="optc" id="bgWrap"><input type="checkbox" id="bgPause"><span><b>${esc(t("Compute in the background"))}</b><i id="bgInfo"></i></span></label></div></div>
      <div class="optnote" id="hints" role="status"></div>
    </div>
    <div class="toolbar">
      <button class="b pri" id="bStart" title="${esc(t("Autoscan: the page turns are detected by themselves. Without it you take every picture yourself (space bar, button or pedal) - with the same previews and the same processing."))}">${esc(t("Autoscan"))} <kbd>S</kbd></button>
      <button class="b bad hidden" id="bStop" title="${esc(t("Stop the autoscan: from now on every picture is taken by you"))}">${esc(t("Stop autoscan"))} <kbd>S</kbd></button>
      <button class="b" id="bShot" disabled>${esc(t("Capture"))} <kbd>␣</kbd></button>
      <button class="b" id="bUndo" disabled>${esc(t("Undo"))} <kbd>U</kbd></button>
      <button class="b pri hidden" id="bFinishDoc" title="${esc(t("The document in hand is complete: name it, and the next capture starts a new one"))}">${esc(t("Finish document"))} <kbd>D</kbd></button>
      <span class="sp"></span>
      <button class="b hidden" id="bResume" title="${esc(t("Where the book was scanned last, what is open, and where to go on"))}">${esc(t("Where was I?"))}</button>
      <button class="b hidden" id="bPause">${esc(t("Pause"))}</button>
    </div>
  </div>
  <div class="scanside">
    <div id="docCard" class="hidden"></div>
    <div id="flatCard" class="hidden"><div class="flat" id="flat"></div></div>
    <div class="strip" id="strip"></div>
    <div class="notices" tabindex="0" aria-label="${esc(t("Messages"))}">
    <div class="card hidden" id="resumeCard"></div>
    <div id="tired"></div><div id="pinned" class="advice"></div><div id="setupCard"></div><div id="suggest"></div><div id="tips"></div>
    <div class="card hidden" id="retakeCard"></div>
    <div id="advice"></div>
    <div class="card hidden" id="gapCard"></div>
    <div class="card hidden" id="refCard"></div>
    <div class="card hidden" id="doneCard"></div>
    <div id="reviewCard"></div>
    <div id="pfCard"></div><div id="coach" class="hint" aria-live="polite"></div>
    </div>
  </div></div>`;
  $("#scanOpts").onclick = (e) => { const b = e.target.closest(".optb"); if (b) return openOption(b.getAttribute("aria-expanded") === "true" ? null : b.dataset.opt); if (e.detail && e.target.type === "checkbox") e.target.blur(); };      // (a box that keeps the focus would take the space bar away from the camera)
  S.liesSent = undefined;
  $("#pvBtn").onchange = (e) => (e.target.checked ? startPreview() : stopPreview());
  paintPreflight(false); paintCoach();
  $("#pvph").onclick = () => { if (!$("#pv").dataset.on) startPreview(); };
  $("#pv").onerror = () => { if (!$("#pv").getAttribute("src") || $("#pv").src === "data:,") return; delete $("#pv").dataset.on; $("#pvph").textContent = t("Camera not reachable - is the scanner plugged in?"); };
  $("#pv").onload = () => { $("#pvph").textContent = ""; drawOutline(1); };
  new ResizeObserver(() => drawOutline(1)).observe($("#ov"));
  const keep = (key, value) => api("settings", "PATCH", { settings: { [key]: value } }).catch(() => {});   // one look for all books
  const setOvStyle = (st) => { document.querySelectorAll("#ovStyle button").forEach((b) => b.classList.toggle("on", b.dataset.os === st)); api("camera/overlay", "POST", { style: st }).catch(() => {}); };
  $("#ovStyle").onclick = (e) => { const b = e.target.closest("button"); if (b) { setOvStyle(b.dataset.os); keep("overlay_style", b.dataset.os); } };
  const look = (S.info && S.info.settings) || {};
  setOvStyle(look.overlay_style || "calm");
  v.querySelectorAll("[data-ov]").forEach((c) => {
    c.checked = look["overlay_" + c.dataset.ov] !== false;
    api("camera/overlay", "POST", { [c.dataset.ov]: c.checked }).catch(() => {});
    c.onchange = () => { api("camera/overlay", "POST", { [c.dataset.ov]: c.checked }); keep("overlay_" + c.dataset.ov, c.checked); };
  });
  $("#bStart").onclick = startScan;
  $("#bResume").onclick = () => { const open_ = !$("#resumeCard").classList.contains("hidden"); S.resumeManual = !open_; S.resumeHidden = open_; paintResume(false); };
  $("#bTest").onclick = testSetup;
  $("#bRead").onclick = () => window.open(`#project=${encodeURIComponent(S.project)}&view=read&follow=1`, "jbs-read");
  refreshAdvice(); refreshGaps(); refreshRefused();
  $("#lastImg").onclick = async () => { S.pages = await api(P("pages")); const pg = S.pages[S.pages.length - 1]; if (pg) pageDetail(pg); };
  $("#bgPause").onchange = async () => { S.bg = await api("background", "POST", { paused: !(S.bg && S.bg.user_paused) }); paintScan(); };
  $("#bMute").onchange = async () => { await api(P(), "PATCH", { settings: { mute: !muted() } }); await refreshInfo(); };
  $("#bStop").onclick = () => api("scan/stop", "POST").then(() => toast(t("Scan is stopping …")));
  $("#bPause").onclick = () => api(S.scan.paused ? "scan/resume" : "scan/pause", "POST");
  $("#bShot").onclick = () => { $("#bShot").blur(); takeShot(); };
  $("#bRepeat").onchange = async () => { await api(P(), "PATCH", { settings: { repeat_shots: $("#bRepeat").checked } }); await refreshInfo(); };      // counts at once, also in a running scan
  $("#bBurst").onchange = async () => { const on = !((S.info || {}).settings || {}).burst_mode; await api(P(), "PATCH", { settings: { burst_mode: on } }); await refreshInfo(); if (S.scan.running) toast(t("Burst mode counts from the next start of the scan")); };
  $("#bDoc").onclick = () => api("scan/newdoc", "POST");
  $("#bFinishDoc").onclick = finishDocument;
  $("#bUndo").onclick = () => api("scan/undo", "POST");
  $("#bMonitor").onclick = () => { S.monitor = true; paintMonitor(); };
  // the kind can be chosen before anything runs: the next single picture or scan uses it
  $("#kindSeg").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; if (S.scan.running) { openOption(null); return api("scan/kind", "POST", { kind: b.dataset.kd }); } S.nextKind = b.dataset.kd; openOption(null); paintScan(); };
  $("#placeSeg").onclick = (e) => { const b = e.target.closest("button"); if (b) { S.place = b.dataset.p; paintScan(); if (S.place !== "append") $("#placeN").focus(); } };
  $("#placeN").oninput = paintOptions;
  startPreview(); paintScan(); renderStrip(); paintNotes(); pollOverlay();
}
/** Opens one of the small menus under the camera (kind, place, view, setup) and closes the others; null closes all. */
function openOption(name) {
  const at = document.activeElement; if (!name && at && at.closest("#scanOpts .optp")) at.blur();
  document.querySelectorAll("#scanOpts .opt").forEach((o) => { const b = o.querySelector(".optb"), on = b.dataset.opt === name; b.setAttribute("aria-expanded", String(on)); o.querySelector(".optp").classList.toggle("hidden", !on); });
}
document.addEventListener("pointerdown", (e) => { if (S.view === "scan" && !e.target.closest(".opt")) openOption(null); });
document.addEventListener("keydown", (e) => { if (e.key !== "Escape" || S.view !== "scan") return; const b = document.querySelector('#scanOpts .optb[aria-expanded="true"]'); if (b) { openOption(null); b.focus(); } });
/** What the four menus are set to, on their faces; anything that differs from the plain case is marked, so that nobody inserts pages without noticing. */
function paintOptions() {
  if (!$("#optKind")) return;
  const s = S.scan, run = !!s.running, st = (S.info || {}).settings || {}, kind = run ? s.kind || "page" : S.nextKind || "page", place = run ? (s.replace != null ? "replace" : s.insert_after != null ? "after" : S.place === "fill" ? "fill" : "append") : S.place;
  const n = run ? (s.replace ?? s.insert_after) : $("#placeN").value.trim(), kinds = { page: t("Page"), glossy: t("Glossy page"), cover: t("Book cover"), spine: t("Book spine"), flap: t("Flap with text"), foldout: t("Fold-out") };
  const face = (id, text, mark) => { const e = $(id); if (e.textContent !== text) e.textContent = e.title = text; e.parentElement.classList.toggle("set", !!mark); };
  face("#optKind", (kinds[kind] || kind) + (st.burst_mode ? " · " + t("Burst mode") : ""), kind !== "page" || st.burst_mode);
  face("#optPlace", place === "after" ? t("After position {n}", { n: n || "…" }) : place === "replace" ? t("Replaces position {n}", { n: n || "…" }) : place === "fill" ? t("Missing pages") : t("At the end"), place !== "append");
  const hidden = document.querySelectorAll("[data-ov]:not(:checked)").length, live = !!S.viewer;
  face("#optView", !live ? t("Camera picture off") : hidden ? t("Partly hidden") : t("Everything"), !live || hidden);
  $("#pvBtn").checked = live;
  face("#optSetup", muted() ? t("Sound off") : t("Sound on"), S.bg && S.bg.user_paused);
  const lies = ["cover", "spine"].includes(kind) ? kind : ["flap", "foldout"].includes(run && s.shift_pending ? s.shift_pending.kind : kind) ? "single" : st.layout === "single" ? "single" : "double";
  if (S.viewer && S.liesSent !== lies) { S.liesSent = lies; api("camera/overlay", "POST", { lies }).catch(() => (S.liesSent = undefined)); }
}
/** Take one test picture and say in a window what to fix before the first page. */
async function testSetup() {
  toast(t("Taking a test picture …"));
  const d = await api("camera/test", "POST").catch(() => null); if (!d) return;
  const line = (ok, text) => `<li class="${ok ? "yes" : ""}">${esc(text)}</li>`;
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Test the set-up"))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <ul class="steps">${line(d.book, d.book ? t("A book or sheet is in view") : t("No book or sheet found: put it under the camera"))}${line(d.light_ok, tsrv(d.light))}${d.hints.map((h) => line(false, tsrv(h))).join("")}
    ${line(d.dpi >= 250, t("Resolution on the table: about {n} dpi ({w} x {h} pixels)", { n: d.dpi, w: d.width, h: d.height }))}</ul>
    <p class="hint">${esc(t("The middle of the picture at full size. If letters look soft here, adjust the focus or the height."))}</p><img class="big" alt="" src="${d.detail}">`);
}
async function pollOverlay() {
  if (S.view !== "scan") return;
  clearTimeout(pollOverlay.t);                                     // one chain, however often the view is built
  try { const o = await api("camera/overlay" + (S.viewer && !document.hidden ? "?v=" + S.viewer : "")); S.previewLight = S.viewer ? o.light : null; S.previewMotion = S.viewer && o.motion != null ? o.motion : null; if (!S.scan.running) { paintLight(); paintCalm(S.scan, false); } paintFoot(); } catch {}
  pollOverlay.t = setTimeout(pollOverlay, S.viewer && !S.scan.running ? 500 : 2500);
}
/** A picture by hand, at any time: during a scan it is one more, otherwise a single one after which nothing keeps running. */
async function takeShot() {
  const single = S.scan.once && !S.scan.shift_pending;             // a single picture ends by itself: the next one is a new one, never a part of it
  if (S.scan.running && !single) return api("scan/trigger", "POST");
  if (takeShot.busy) { takeShot.again = true; return; }            // pressed quickly: it is taken right after
  takeShot.busy = true;
  try { await startScan(true); } finally { setTimeout(() => { takeShot.busy = false; if (takeShot.again) { takeShot.again = false; takeShot(); } }, 400); }
}
async function startScan(once) {
  once = once === true;                                          // (also used as a click handler)
  if (!need()) return;
  const mode = "auto", n = $("#placeN").value.trim();             // autoscan is the automatic mode; by hand is without it
  const body = { project: S.project, mode };
  if (S.place === "after") { if (n === "") return toast(t("Please say after which page to insert"), "bad"); body.after = Number(n); }
  if (S.place === "replace") { if (n === "") return toast(t("Please say which page to replace"), "bad"); body.replace = Number(n); }
  if (S.place === "fill") body.fill = true;
  if (once) body.once = true;
  if (S.nextKind && S.nextKind !== "page") body.kind = S.nextKind;
  banner(""); $("#bStart").disabled = true;
  try {
    await api("scan/start", "POST", body);
    if (!once) { S.shots = []; toast(t("Scan running - turn the page now"), "ok"); }
    if (["cover", "spine", "flap", "foldout"].includes(S.nextKind)) S.nextKind = "page";     // one of each per book side
    startPreview();
  }
  catch (e) { banner(`<b>${esc(t("Scan could not start:"))}</b> ${esc(tsrv(e.message))} <span class="sp"></span><button class="b" onclick="banner('')">OK</button>`); }
  finally { $("#bStart").disabled = false; }
}
// Big status field: [css class, icon, headline, sub text]
function heroState() {
  const s = S.scan, run = !!s.running;
  if (!S.project) return ["idle", "", t("Choose a project"), ""];
  if (s.error && !run) return ["bad", "", t("Problem"), tsrv(s.error)];
  if (!run) { const n = S.info ? S.info.pages : 0; return ["idle", "", n ? t("Ready to continue scanning") : t("Ready to scan"), t("Start the scan, or press the space bar for a single picture.")]; }
  if (s.once && !s.shift_pending) return ["wait", "", t("Single capture"), tsrv(s.status)];
  if (s.paused) return ["wait", "", t("Paused"), t("Press “Resume” to continue.")];
  if (s.shift_pending && s.shift_pending.kind === "cone") return ["wait", "", t("Reflections detected"), tsrv(s.status)];
  if (s.shift_pending && s.shift_pending.kind === "spine") return ["wait", "", t("Book spine"), tsrv(s.status)];
  if (s.shift_pending && ["flap", "foldout"].includes(s.shift_pending.kind)) return ["wait", "", `${s.shift_pending.kind === "flap" ? t("Flap with text") : t("Fold-out")} · ${s.shift_pending.shots}`, tsrv(s.status)];
  if (s.shift_pending && s.shift_pending.kind === "glare") return ["wait", "", t("Reflections detected"), t("Move or turn the book a little and capture again - until every spot has been seen without glare.") + "  " + t("(shot {n}, {pct} % still glaring)", { n: s.shift_pending.shots, pct: (s.shift_pending.left * 100).toFixed(1) })];
  if (s.shift_pending) return ["wait", "", t("Map / poster detected"), t("Please shift the book a little (about a third) and capture again - both captures are stitched into one image.")];
  if (S.flash && Date.now() - S.flash < 1500) return ["ok", "", tsrv(s.status), t("Now turn the page.")];
  if (s.mode === "manual") return ["turn", "", t("Capture with the space bar"), t("Turn the page, then press the space bar or the button.")];
  return ({
    wait_turn: ["turn", "", t("Turn the page"), t("Then hold still briefly - it is captured automatically.")],
    moving: ["turn", "", t("Turning the page …"), ""], settling: ["wait", "", t("Hold still …"), t("Almost there.")], burst: ["wait", "", t("Capturing …"), ""],
  })[s.state] || ["turn", "", tsrv(s.status), ""];
}
let SAID = "";
function sayInstruction() {                       // spoken guidance: the user looks at the book, not at the screen
  const s = S.scan, st = (S.info || {}).settings || {};
  const text = s.shift_pending && s.status && !muted() ? tsrv(s.status) : "";
  if (text && text !== SAID && (st.speech || (st.sound && ["spine", "cone", "flap", "foldout"].includes(s.shift_pending.kind))) && "speechSynthesis" in window) { const u = new SpeechSynthesisUtterance(text); u.lang = speechLang(); speechSynthesis.speak(u); }
  SAID = text;
}
function paintCaption() {                    // plain words over the live view: what happened and what to do next
  const c = $("#caption"); if (!c) return;
  const s = S.scan, txt = s.running && s.status ? tsrv(s.status) : "";
  const ok = /^Saved|already saved/.test(s.status || ""), ask = /hand|fills the frame|No book|Motion|Hold still/i.test(s.status || "");
  c.textContent = txt; c.className = "caption" + (txt ? " on" : "") + (ok ? " ok" : ask ? " ask" : "");
}
function paintTips() {                     // shown once: how to hold the book gently (dismissed for good with one click)
  const box = $("#tips"); if (!box) return;
  if (localStorage.getItem("tipsSeen")) { box.innerHTML = ""; return; }
  box.innerHTML = `<div class="advice"><div class="adv" style="border-left-color:var(--acc);background:var(--hturn)"><div class="sp"><b>${esc(t("Before you start: be gentle with the book"))}</b>
    <div class="hint">${esc(t("A soft support under the side with fewer pages helps both pages lie level; otherwise the letters at the fold get lost. The spine does not need to be pressed flat, and clamps are better left out, especially on old books."))}</div></div>
    <div class="acts"><button class="b pri" id="tipsOk">${esc(t("Got it"))}</button></div></div></div>`;
  $("#tipsOk").onclick = () => { localStorage.setItem("tipsSeen", "1"); paintTips(); };
}
const SETUP = () => ({ no_book: t("No book in view: put it under the camera"), lamp_off: t("Too dark: switch the lamp on"), too_dark: t("Rather dark: turn the lamp up"),
  too_bright: t("Too bright: turn the lamp down"), glare: t("The paper glares: tilt the lamp or the book a little"), softer: t("Softer than your earlier captures: check the focus and the camera arm"),
  other_light: t("The light differs from your earlier captures of this book"), too_close: t("The book fills the whole picture: move the camera up"), fine: t("Light, focus and position look good") });
/** The look at the set-up when the scan started; a good one says so briefly, problems stay until the next start. */
function paintSetup() {
  const box = $("#setupCard"); if (!box) return;
  const items = (S.scan.running && S.scan.setup) || [];
  if (items.length && items[0].key === "fine" && Date.now() - S.scanStarted > 12000) return void setHtml(box, "");
  setHtml(box, items.length ? `<div class="card setup"><b>${esc(t("Set-up check"))}</b>${items.map((i) => `<div class="row todo ${i.level}"><i class="nicon" aria-hidden="true"></i><span>${esc(SETUP()[i.key] || i.key)}</span></div>`).join("")}</div>` : "");
}
/** The lamp traffic light: from the scan while it runs, else from the preview picture. */
/** The meter of the calm of the book. The scale bends so that small movements show; the zones are the thresholds of the settings (calm below the
 * lower, moving above the upper); the dot is the movement now, the thin line under it fills while the book has been calm and is full when the
 * picture may be taken (the calm time of the settings). */
function paintCalm(s, run) {
  const box = $("#calm"); if (!box) return;
  const st = (S.info && S.info.settings) || {}, on = Number(st.motion_on) || 6, off = Number(st.motion_off) || 1.8, settle = Number(s.settle_s ?? st.settle_s) || 0;
  const pos = (m) => Math.min(1, Math.log1p(Math.max(0, m)) / Math.log1p(on * 2.2));
  const live = run || S.previewMotion != null;                       // the camera is on: the meter runs with or without the autoscan
  const m = run ? s.motion || 0 : S.previewMotion || 0, zone = m <= off ? "calm" : m >= on ? "moving" : "mid", now = Date.now();
  if (live && m <= off) S.calmAt = S.calmAt || now; else S.calmAt = 0;
  const calm = S.calmAt ? (now - S.calmAt) / 1000 : 0, ready = live && S.calmAt && (!settle || calm >= settle) ? 1 : settle ? Math.min(1, calm / settle) : 0;
  box.dataset.zone = live ? zone : "idle"; box.classList.toggle("ready", ready >= 1);
  box.style.setProperty("--a", (100 * pos(off)).toFixed(1) + "%"); box.style.setProperty("--b", (100 * pos(on)).toFixed(1) + "%");
  box.style.setProperty("--cp", (100 * pos(m)).toFixed(1) + "%"); box.style.setProperty("--ready", ready.toFixed(2));
  box.setAttribute("aria-valuenow", String(Math.round(100 * pos(m))));
  box.title = t("The picture is taken when the book has been calm for {s} s", { s: settle || 0 });
}
function paintLight() {
  if (!$("#lamp")) return;
  const run = S.scan.running, L = run ? S.scan.light : S.previewLight;
  const ord = { "": 0, green: 1, yellow: 2, red: 3 }, worst = (...v) => v.reduce((a, b) => (ord[b] > ord[a] ? b : a), "");
  // the lamp says how the book lies as well, not only the light: rotated (a page turned by 3 degrees is seen in every picture) and moving
  const st = (S.info && S.info.settings) || {}, on = Number(st.motion_on) || 6, off = Number(st.motion_off) || 1.8, m = run ? S.scan.motion || 0 : S.previewMotion || 0, live = run || S.previewMotion != null;
  const angle = Math.abs(L && L.angle ? L.angle : 0), pose = angle > 7 ? "red" : angle > 3 ? "yellow" : "green";
  const moving = !live ? "" : m >= on ? "red" : m > off ? "yellow" : "green";
  const light = L ? (L.hints && L.hints.length && L.level === "green" ? "yellow" : L.level) : "";
  const level = L ? worst(light, pose, moving) : "";
  $("#lamp").className = "lamp " + level;
  const extra = [moving === "red" ? t("The book is moving") : moving === "yellow" ? t("Hold the book still") : ""].filter(Boolean);
  $("#lightTxt").textContent = L ? tsrv(L.text) + "  " + t("(brightness {b})", { b: L.brightness }) : t("Light: measured as soon as the camera runs");
  // one line beside the menus, the most pressing word only: a full disk, then the light, then how the book lies
  const fc = (S.info || {}).forecast, full = fc && !fc.enough ? t("Disk space is tight: {n} pages still need about {g} GB, {f} GB are free", { n: fc.pages_left, g: fc.need_gb, f: fc.free_gb }) : "";
  const all = [full, L && L.level !== "green" ? tsrv(L.text) : "", ...(L ? [...L.hints.filter((h) => !/^(Switch|Raise|Lower) the lamp/.test(h)).map(tsrv), ...extra] : [])].filter(Boolean), note = $("#hints");
  note.textContent = all[0] || (fc && fc.next_label && !run ? t("Next printed page number to expect: {n}", { n: fc.next_label }) : ""); note.title = all.length ? all.join("  ·  ") : fc && fc.room_pages ? t("room for about {n} more pages", { n: fc.room_pages }) : ""; note.className = "optnote" + (full ? " bad" : all.length ? " warn" : "");
}
/** The scanning slackens (the watch in core/fatigue.py): a notice that stays until it is clicked away, and may return every 30 minutes while it holds. */
const TIRED_AGAIN_MS = 30 * 60 * 1000;
function paintTired() {
  const box = $("#tired"); if (!box) return;
  const v = S.scan.running ? S.scan.tired : null, hidden = Date.now() < Number(localStorage.getItem("tiredHide") || 0);
  const why = { score: t("the pictures got worse"), pace: t("turning takes longer"), trouble: t("more fingers on the page and failed shots") };
  if (!setHtml(box, v && !hidden ? `<div class="advice"><div class="adv heavy" style="border-left-color:var(--warn);background:var(--hwait)"><div class="sp"><b>${esc(t("The scans are slipping a little"))}</b>
    <div class="hint">${esc(t("Over the last captures: {w}. A short break often brings the quality back.", { w: (v.reasons || []).map((r) => why[r]).filter(Boolean).join(", ") }))}</div></div>
    <div class="acts"><button class="b pri" id="tiPause">${esc(t("Pause scanning"))}</button><button class="b" id="tiNo">${esc(t("Not now"))}</button></div></div></div>` : "")) return;
  if (v && !hidden) {
    $("#tiPause").onclick = () => { api("scan/pause", "POST"); localStorage.setItem("tiredHide", String(Date.now() + TIRED_AGAIN_MS)); };
    $("#tiNo").onclick = () => { localStorage.setItem("tiredHide", String(Date.now() + TIRED_AGAIN_MS)); paintTired(); };
  }
}
function paintSuggest() {                  // the program thinks the last capture is a standing spine: one click decides
  const box = $("#suggest"); if (!box) return;
  const sg = S.scan.suggest;
  if (!setHtml(box, sg ? `<div class="advice"><div class="adv heavy" style="border-left-color:var(--acc);background:var(--hturn)"><div class="sp"><b>${esc(t("This looks like a standing book spine"))}</b>
    <div class="hint">${esc(t("It was saved as a normal page. Capture it as the spine instead?"))}</div></div>
    <div class="acts"><button class="b pri" id="sgYes">${esc(t("Yes, as spine"))}</button><button class="b" id="sgNo">${esc(t("No, it is a page"))}</button></div></div></div>` : "")) return;
  if (sg) { $("#sgYes").onclick = () => api("scan/suggest", "POST", { accept: true }); $("#sgNo").onclick = () => api("scan/suggest", "POST", { accept: false }); }
}
/**
 * Re-render the live parts of the scan view from S.scan. Called on every state event of the engine.
 */
// the retakes chosen in the Check view, one after another: name the next page and set the scan up for it
/** The screen to continue a scan: where the book was scanned last, what is still open, and the first steps. It opens by itself when a book with pages is
 *  opened for scanning and nothing was captured yet in this visit; the button "Where was I?" calls it again at any time. */
function paintResume(run) {
  const box = $("#resumeCard"), btn = $("#bResume"); if (!box) return;
  const i = S.info || {}, has = !!(i.pages && i.recent && i.recent.length);
  if (btn) btn.classList.toggle("hidden", !has || !!run);
  if (run) S.resumeHidden = true;
  const show = has && !run && (S.resumeManual || (!S.resumeHidden && !(S.shots || []).length));
  box.classList.toggle("hidden", !show);
  if (!show) return;
  const last = i.recent[0], when = new Date(last.ts * 1000), days = Math.floor((Date.now() - when.getTime()) / 864e5);
  const ago = days <= 0 ? t("today") : days === 1 ? t("yesterday") : t("{n} days ago", { n: days });
  const ses = i.last_session;
  const gaps = (GAP.data.gaps || []).reduce((n, g) => n + g.numbers.length, 0), open_ = (S.advice || []).length;
  const facts = [
    t("Last capture: {when} ({ago})", { when: when.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }), ago }),
    ses && ses.captures ? t("The last session took {n} captures", { n: ses.captures }) : "",
    t("{n} pages in {s} sessions so far", { n: i.pages, s: i.session_count || 1 }),
    gaps ? t("{n} pages are missing in the numbering: scan them while the book is at hand", { n: gaps }) : "",
    open_ ? t("{n} findings to look at", { n: open_ }) : "",
  ].filter(Boolean);
  const where = i.last_label ? t("Lay the book open after printed page {l}.", { l: i.last_label }) : t("Last scanned: <b>position {n} in the book</b>", { n: i.pages });
  const key = "resume:" + S.project + ":" + last.id + ":" + facts.join("|");
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  const thumbs = i.recent.slice(0, 2).reverse().map((c) => `<img class="rimg" data-scan="${c.id}" src="/api/${P("images/thumb/" + c.id)}" alt="" title="${esc(t("Capture {n}: click to see the pages large", { n: scanId(c.id) }))}">`).join("");
  box.innerHTML = `<div class="row" style="justify-content:space-between"><b>${esc(t("Continue scanning"))}</b><button class="b sm" id="rClose" title="${esc(t("Hide"))}">×</button></div>
    <div class="resume"><div class="rimgs">${thumbs}</div><div><div class="rwhere"><b>${where}</b></div><ul class="steps">${facts.map((f) => `<li>${esc(f)}</li>`).join("")}</ul>
    <div class="hint">${esc(t("Keep the set-up of the last session: scanner height, lamp, mat. A test picture shows whether the light is the same."))}</div></div></div>
    <div class="row" style="margin-top:8px"><button class="b pri" id="rStart">${esc(t("Start autoscan"))}</button><button class="b" id="rTest">${esc(t("Test the set-up"))}</button><button class="b" id="rMore">${esc(t("Insert or replace pages"))}</button></div>`;
  box.querySelectorAll(".rimg").forEach((im) => { im.onclick = () => openCapture(Number(im.dataset.scan)); });
  $("#rClose").onclick = () => { S.resumeHidden = true; S.resumeManual = false; paintResume(false); };
  $("#rStart").onclick = () => { S.resumeHidden = true; S.resumeManual = false; startScan(); };
  $("#rTest").onclick = testSetup;
  $("#rMore").onclick = () => openOption("place");
}
function paintRetakeCard(run) {
  const box = $("#retakeCard"); if (!box) return;
  const key = "retakes:" + S.project, list = JSON.parse(localStorage.getItem(key) || "[]");
  box.classList.toggle("hidden", !list.length || run);
  if (!list.length || run || box.dataset.list === key + list.join()) return;
  box.dataset.list = key + list.join();
  box.innerHTML = `<b>${esc(t("Next retake: page {n}", { n: list[0] }))}</b> <span class="hint">${esc(t("{n} left", { n: list.length }))}</span><div class="row" style="margin-top:8px"><button class="b pri" data-a="go">${esc(t("Set up this retake"))}</button><button class="b" data-a="skip">${esc(t("Skip"))}</button><button class="b" data-a="end">${esc(t("Stop retaking"))}</button></div>`;
  box.onclick = (e) => {
    const a = e.target.closest("[data-a]"); if (!a) return;
    if (a.dataset.a === "go") { S.place = "replace"; $("#placeN").value = list[0]; toast(t("Replacing page {n}: start the scan", { n: list[0] })); }
    localStorage.setItem(key, JSON.stringify(a.dataset.a === "end" ? [] : list.slice(1)));
    paintScan();
  };
}
function paintScan() {
  sayInstruction();
  paintMonitor();
  if (S.view !== "scan" || !$("#hero")) return;
  paintTips(); paintSetup(); paintSuggest(); paintTired(); paintDocs(); paintCaption();
  const s = S.scan, run = !!s.running;
  const [cls, , big, sub] = heroState();
  paintHero(s, cls, big, sub);
  paintFlat();
  const nPages = run ? s.pages : (S.info ? S.info.pages : "-"), exp = (S.info || {}).goal_pages || 0;
  const caps = S.info && typeof S.info.captures === "number" ? S.info.captures : "-";
  let eta = "";
  if (exp && run && s.rate_per_min && typeof nPages === "number" && nPages < exp) eta = " · " + t("about {m} min left", { m: Math.max(1, Math.round((exp - nPages) / (s.rate_per_min * (s.layout === "double" ? 2 : 1)))) });
  const done = exp && typeof nPages === "number" ? Math.min(100, (100 * nPages) / exp) : null;
  const bgRead = S.bg && S.bg.project === S.project && S.bg.total && S.bg.done < S.bg.total ? S.bg : null;          // the reading in the background goes on beside the scanning
  const stepped = typeof nPages === "number" && S.shownPages !== undefined && nPages > S.shownPages;      // only a page more is worth a movement
  if (typeof nPages === "number") S.shownPages = nPages;
  setHtml($("#cnt"), `<div class="ct"><div class="ct1"><b>${caps}</b><span>${esc(t("Captures"))}</span></div>
    <div class="ct2"><i>${nPages}</i><span>${esc(t("Pages found"))}${exp ? " " + esc(t("of {n}", { n: exp })) : ""}${esc(eta)}${bgRead ? ` <em>${esc(t("{d} of {n} read", { d: bgRead.done, n: bgRead.total }))}</em>` : ""}</span></div>
    ${S.info && S.info.last_label ? `<div class="ct2"><i><button type="button" class="fixn" title="${esc(t("Correct the page number"))}">${esc(S.info.last_label)}</button></i><span>${esc(t("Last printed page"))}</span></div>` : ""}</div>${done === null ? "" : `<div class="progress"><i style="width:${done.toFixed(1)}%;--w:${Math.max(1, done).toFixed(1)};${historyWaves("scan:" + S.project, done, "pdf")}"></i></div>`}`);
  if (stepped || (typeof caps === "number" && S.shownCaps !== undefined && caps > S.shownCaps)) restart($("#cnt .ct1 b"), "up");
  S.shownCaps = caps;
  const fix = $("#cnt .fixn"); if (fix) fix.onclick = fixNumber;
  paintReviewCard(run);
  paintPresence();
  const at = S.bg || {}, step = `${at.stage || ""}:${(at.active || []).join()}`; if (step !== STRIP.step) { STRIP.step = step; stripFill(true); }          // another step in the background: something may have become a page
  $("#lamp").title = $("#lightTxt").textContent;
  $("#bBurst").checked = !!((S.info || {}).settings || {}).burst_mode; $("#bRepeat").checked = !!((S.info || {}).settings || {}).repeat_shots; $("#bMute").checked = !muted();
  const bg = S.bg, bgOff = ((S.info || {}).settings || {}).background === "off";
  $("#bgWrap").classList.toggle("hidden", bgOff); $("#bgPause").checked = !(bg && bg.user_paused);
  $("#bgInfo").textContent = bg && bg.user_paused ? t("Background work is paused") : bgOff ? t("Background work is off") : !bg || !bg.total ? "" : bg.paused ? t("Background work waits while capturing") :
    run && bg.later && bg.later >= bg.waiting ? t("{n} older captures are read when the scan rests", { n: bg.later }) : bg.waiting + bg.running ? t("Background: {d} of {n} tasks done", { d: bg.done, n: bg.total }) : t("Background: everything computed so far is ready");
  document.querySelectorAll("#kindSeg button").forEach((b) => b.classList.toggle("on", b.dataset.kd === (run ? s.kind : S.nextKind || "page")));
  $("#bTest").classList.toggle("hidden", run);
  $("#bStart").classList.toggle("hidden", run); $("#bStop").classList.toggle("hidden", !run); $("#bPause").classList.toggle("hidden", !run);
  $("#bPause").innerHTML = `${esc(s.paused ? t("Resume") : t("Pause"))} <kbd>P</kbd>`; $("#bShot").disabled = !!(run && s.once && !s.shift_pending); $("#bShot").innerHTML = `${esc(run ? t("Capture") : t("Single capture"))} <kbd>␣</kbd>`; $("#bUndo").disabled = !run; $("#bDoc").disabled = !run; $("#bDoc").classList.toggle("pri", !!(run && s.new_document));
  paintLight();
  paintCalm(s, run); paintOutline(); paintOptions();
  document.querySelectorAll("#placeSeg button").forEach((b) => { b.classList.toggle("on", b.dataset.p === S.place); b.disabled = run; });
  $("#placeWrap").classList.toggle("hidden", !["after", "replace"].includes(S.place)); $("#placeN").disabled = run;
  const i = S.info;
  if (i && i.last_scan) { const src = `/api/${P("images/thumb/" + i.last_scan)}`; if ($("#lastImg").getAttribute("src") !== src) $("#lastImg").src = src; $("#lastImg").style.visibility = "visible"; } else if ($("#lastImg")) $("#lastImg").style.visibility = "hidden";
  const where = S.place === "fill" ? t("Turn to the missing pages, in any order.") : S.place === "append" ? t("Turn to the spot in the book that comes next.") : S.place === "after" ? t("New pages go after the given position.") : t("The capture of the given page is retaken (the old one stays in the archive).");
  paintRetakeCard(run);
  paintResume(run);
  $("#lastTxt").innerHTML = i && i.pages ? `${!run && S.place === "append" && i.last_label ? `<b>${esc(t("Lay the book open after printed page {l}.", { l: i.last_label }))}</b><br>` : ""}${t("Last scanned: <b>position {n} in the book</b>", { n: i.pages })}${i.last_label ? ` ${esc(t("(printed page number {l})", { l: i.last_label }))}` : ""}.<br>${esc(where)}` : esc(t("No captures yet - put the book down and start."));
  paintAfterScan();
}
// Full-screen monitor: huge page counter + traffic light + status, readable from across the room
/**
 * The big status field. While the picture settles a ring fills up over the calm time, and after a capture a button
 * takes the same page again. The markup is only replaced when it changes, so the ring is not restarted by each update.
 */
function paintHero(s, cls, big, sub) {
  const hero = $("#hero"), filling = s.running && (s.state === "settling" || s.state === "burst");
  const again = s.running && !s.paused && !s.shift_pending && s.state === "wait_turn" && (s.last_keys || []).length;
  const skip = s.shift_pending ? `<button class="b" data-do="skip_shift" >${esc(s.shift_pending.kind !== undefined ? t("Finish now") : t("Skip (only one capture)"))}</button>` : "";
  const ring = filling ? `<span class="ring${s.state === "burst" ? " full" : ""}" style="animation-duration:${s.settle_s || 1}s" aria-hidden="true"></span>` : "";
  const more = again ? `<button class="b" data-do="retake" title="${esc(t("Take this page again - the new picture replaces it"))}">${esc(t("Once more"))}</button>` : "";
  const html = `${ring}<div class="txt" title="${esc(sub)}"><div class="big">${esc(big)}</div><div class="sub">${esc(sub)}</div></div>${skip}${more}`;
  hero.className = "hero " + cls;
  if (hero.dataset.html !== html) { hero.innerHTML = html; hero.dataset.html = html; }
  hero.onclick = (e) => { const b = e.target.closest("button[data-do]"); if (b) api("scan/" + b.dataset.do, "POST"); };
}
/** The pages of the latest capture, straightened. The background worker makes them a few seconds after the shot. */
function paintFlat() {
  const card = $("#flatCard"), keys = (S.scan.project === S.project && S.scan.last_keys) || [];
  const off = ((S.info || {}).settings || {}).background === "off";
  card.classList.toggle("hidden", off);                          // the place stays (no jumping when the first picture arrives)
  const box = $("#flat"), want = keys.join(",");
  if (!keys.length && !off && box.dataset.keys !== "") { box.dataset.keys = ""; box.replaceChildren(el(`<div class="hint flatempty">${esc(t("The straightened pages of the last picture appear here."))}</div>`)); return; }
  if (off || box.dataset.keys === want) return;
  box.dataset.keys = want;
  box.replaceChildren(...keys.map((key) => pageFrame(key, 600)));
  stripFill(true);
}
/** One page as it comes into being: at once its half of the photo, sharp; soft while the program straightens it; then the finished page out of the softness.
 * Nothing is asked for before it is there (the list of pages says when a page was made), so there is always a picture and never an empty field. */
function pageFrame(key, width) {
  const scan = Number(key.slice(1, 7)), part = key.slice(8), half = part === "L" || part === "R" ? "_" + part : "";
  const f = el(`<span class="pgshot" data-key="${key}" data-scan="${scan}" data-width="${width}" data-step="raw"><img class="pgraw" alt="" decoding="async" src="/api/${P("images/thumb/" + scan + half)}${width > 360 ? "?w=1200" : ""}"><img class="pgfin" alt="${esc(t("Straightened page"))}" decoding="async"></span>`);
  f.firstChild.onload = (e) => e.target.classList.add("in"); f.firstChild.onerror = (e) => e.target.remove();
  stepFrame(f);
  return f;
}
/** Brings a frame to where the work is: raw, soft (being straightened) or the finished page. */
function stepFrame(f) {
  const scan = Number(f.dataset.scan), pg = (STRIP.pages[scan] || []).find((x) => x.key === f.dataset.key), made = pg && pg.made, bg = S.bg || {};
  if (!made) {
    if (f.dataset.step === "done") return;
    const at = (bg.stage === "geo" && (bg.active || []).includes(scan)) || liveJobs().some((j) => j.project === S.project && j.state === "running" && j.stage === "Dewarping pages");
    if (at) f.dataset.step = "work"; return;                   // (only forward: never back to the raw photo)
  }
  if (f.dataset.made === String(made)) return;
  f.dataset.made = made;
  const src = `/api/${P("images/page/" + f.dataset.key)}?w=${f.dataset.width}&v=${made}`, next = new Image(), fin = f.querySelector(".pgfin"), first = f.dataset.step !== "done";
  next.onload = () => {
    if (f.dataset.made !== String(made)) return;
    const show = () => { f.style.setProperty("--ar", (next.naturalWidth / next.naturalHeight).toFixed(3)); fin.src = src; f.dataset.step = "done"; const cap = f.closest(".cap"); if (cap) { cap.classList.add("ready"); const c = f.parentElement.querySelector(".chip"); if (c) c.className = "chip found"; } };
    if (!first || f.dataset.step === "work" || S.shots.indexOf(scan) < 0) return show();         // (pages of earlier days are simply there)
    f.dataset.step = "work"; setTimeout(show, 320);                                         // it was made faster than we looked: soft for a moment all the same
  };
  next.onerror = () => { if (f.dataset.made === String(made)) delete f.dataset.made; };        // asked again with the next look
  next.src = src;
}
/**
 * Full-screen readout (page count, state, lamp) that can be read from the scanning position.
 */
function paintMonitor() {
  let m = $("#monitor");
  if (!S.monitor) { if (m) m.remove(); return; }
  if (!m) { m = el('<div id="monitor" class="monitor"></div>'); m.onclick = () => { S.monitor = false; paintMonitor(); }; document.body.append(m); }
  const s = S.scan, L = s.light, [cls, , big, sub] = heroState();
  const lvl = L ? (L.hints && L.hints.length && L.level === "green" ? "yellow" : L.level) : "";
  m.className = "monitor " + cls;
  m.innerHTML = `<div class="mcount">${s.running ? s.pages : (S.info ? S.info.pages : "-")}</div><div class="mlabel">${esc(t("pages"))}</div>
    <div class="mstat">${esc(big)}</div><div class="msub">${esc(sub)}</div><div class="lamp ${lvl}" style="width:54px;height:54px;margin-top:20px"></div>
    <div class="msub" style="margin-top:30px">${esc(t("Click or press Esc to close"))}</div>`;
}
/** The last captures of this session, as the pages that were made of them (straightened, evened) - not the raw pictures. Each capture is there at
 * once with its raw picture faded behind it, and the pages come in as soon as the background has made them; a chip says which page was found
 * (L, R) or that none was. It scrolls sideways; a click opens the pages large, with what was filled in tinted (a clamp or a hand too close to the
 * print shows there) and the raw picture. */
const STRIP = { pages: {}, quick: {}, at: 0, timer: 0 };
async function stripPages(force) {
  if (!force && Date.now() - STRIP.at < 1500) return;
  STRIP.at = Date.now();
  try { const list = await api(P("pages")); STRIP.pages = {}; list.forEach((pg) => (STRIP.pages[pg.scan] = STRIP.pages[pg.scan] || []).push(pg)); } catch { /* the next round */ }
}
function renderStrip() {
  const st = $("#strip"); if (!st) return;
  const older = ((S.info && S.info.recent) || []).map((c) => c.id).filter((id) => !S.shots.includes(id));          // the last captures of earlier sessions follow the new ones, a little paler
  if (!S.shots.length && !older.length) { st.innerHTML = `<span class="hint">${esc(t("The captures of this session appear here."))}</span>`; return; }
  const ids = [...S.shots.slice(-14).reverse(), ...older].slice(0, 14);
  if (st.dataset.book !== S.project) { st.replaceChildren(); st.dataset.book = S.project; }
  [...st.children].forEach((c) => { if (!c.dataset || !ids.includes(Number(c.dataset.scan))) c.remove(); });          // the hint, undone captures
  if (!st.dataset.watched) {                                    // somebody who is looking through the older captures is not pulled away
    st.dataset.watched = "1";
    for (const ev of ["wheel", "pointerdown", "touchstart"]) st.addEventListener(ev, () => { STRIP.userAt = Date.now(); }, { passive: true });
  }
  let added = false;
  const before = new Map([...st.children].map((c) => [c, c.getBoundingClientRect().left]));
  ids.forEach((id, i) => {
    let cap = st.querySelector(`[data-scan="${id}"]`);
    if (!cap) {
      added = true;
      cap = el(`<button type="button" class="cap ${id === S.newShot ? "new" : ""}" data-scan="${id}" title="${esc(t("Capture {n}: click to see the pages large", { n: scanId(id) }))}"><span class="capph" style="background-image:url(/api/${P("images/thumb/" + id)})"></span><span class="capimgs"></span></button>`);
      cap.onclick = () => openCapture(id);
    }
    cap.classList.toggle("old", !S.shots.includes(id));
    if (st.children[i] !== cap) st.insertBefore(cap, st.children[i] || null);
  });
  S.newShot = null;
  const slide = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 480;
  if (slide) [...st.children].forEach((c) => {                // the old ones slide aside, the new one comes in: nothing jumps
    const was = before.get(c), ease = "cubic-bezier(.2,.8,.3,1)";
    if (was === undefined) { if (c.matches(".cap")) c.animate([{ opacity: 0, transform: "translateX(-26px) scale(.95)" }, { opacity: 1, transform: "none" }], { duration: slide, easing: ease }); return; }
    const d = was - c.getBoundingClientRect().left;
    if (Math.abs(d) > 1) c.animate([{ transform: `translateX(${d}px)` }, { transform: "none" }], { duration: slide, easing: ease });
  });
  stripFill();
  // the newest capture stands first: bring it into view, gently, unless the strip is being looked through right now
  if (added && (Date.now() - (STRIP.userAt || 0) > 10000 || st.scrollLeft < 40)) requestAnimationFrame(() => st.scrollTo({ left: 0, behavior: "smooth" }));
}
/** The printed page number the program read on a page, for the badge on its picture: sure ones plain, counted or guessed ones with a "~". */
const stripNumber = (pg) => { const q = STRIP.quick[pg.key], lab = pg.label || (q && q[0]), c = pg.label ? pg.label_conf || 0 : q ? q[1] : 0; return lab ? (c >= 0.9 ? String(lab) : c >= 0.5 ? "~" + lab : lab + "?") : ""; };
/** Colour class as in the page overview: blue = read from the print, yellow = counted from the neighbours, yellow ring with "?" = a guess. */
const stripNumberClass = (num) => (num.endsWith("?") ? "guess" : num.startsWith("~") ? "counted" : "sure");
/** Puts the pages into the captures of the strip; asks again while some are still being made (the pages of a capture come a few seconds after it). */
async function stripFill(now) {
  const st = $("#strip"); if (!st) return;
  await stripPages(now === true);
  document.querySelectorAll(".pgshot").forEach(stepFrame);
  const loose = []; st.querySelectorAll(".cap").forEach((cap) => (STRIP.pages[Number(cap.dataset.scan)] || []).forEach((pg) => { if (!pg.label) loose.push(pg.key); }));
  if (loose.length) { try { Object.assign(STRIP.quick, await api(P("pages/labels?keys=" + loose.slice(0, 40).join(","))) ); } catch { /* the next round */ } }
  let waiting = false, unnumbered = false;
  st.querySelectorAll(".cap").forEach((cap) => {
    const id = Number(cap.dataset.scan), box = cap.querySelector(".capimgs"), pages = STRIP.pages[id] || [];
    if (!pages.length) { waiting = true; box.dataset.keys = ""; box.innerHTML = `<i class="chip wait">${esc(t("reading …"))}</i>`; return; }
    const want = pages.map((x) => x.key).join(",");
    if (box.dataset.keys !== want) {
      box.dataset.keys = want; cap.classList.add("has");
      box.replaceChildren(...pages.map((pg) => {
        const w = el(`<span class="capp"><b class="capnum lb" aria-label="${esc(t("Printed page number"))}"></b><i class="chip wait">${esc(pg.part === "F" ? t("page") : pg.part)}</i></span>`);
        w.prepend(pageFrame(pg.key, 260));
        return w;
      }));
    }
    pages.forEach((pg, k) => {                                  // the number is read a little later in the background: it appears when it is there
      const badge = box.children[k] && box.children[k].querySelector(".capnum"), num = stripNumber(pg);
      if (badge && badge.textContent !== num) { badge.textContent = num; badge.className = "capnum lb " + (num ? stripNumberClass(num) : ""); }
      if (!stripNumber(pg) && Date.now() - (cap.dataset.born || (cap.dataset.born = Date.now())) < 90000) unnumbered = true;
    });
    if (box.querySelector('.pgshot:not([data-step="done"])')) waiting = true;
  });
  clearTimeout(STRIP.timer);
  if ((waiting || unnumbered) && S.view === "scan") STRIP.timer = setTimeout(() => stripFill(!document.hidden), waiting && ((S.bg || {}).active || []).length ? 2000 : 5000);
}
/** A capture large: its pages straightened, the same with what was filled in tinted, or the raw picture; to judge whether the masks sit right. */
async function openCapture(id) {
  await stripPages(true);
  const pages = STRIP.pages[id] || [];
  const show = (mode) => pages.map((pg) => `<figure class="bigp"><img alt="" src="/api/${P(mode === "raw" ? "images/raw/" + id : (mode === "fill" ? "images/changes/" : "images/page/") + pg.key)}?w=1400"><figcaption>${esc(pg.part === "F" ? t("Page") : t("Page {n}", { n: pg.label || pg.part }))}</figcaption></figure>`).join("");
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Capture {n}", { n: scanId(id) }))}</h2><span class="sp"></span><div class="seg" id="bigMode"><button data-m="page" class="on">${esc(t("Page"))}</button><button data-m="fill">${esc(t("Filled in"))}</button><button data-m="raw">${esc(t("Raw"))}</button></div>
    ${pages.length ? `<button class="b" id="bigRetake">${esc(t("Retake"))}</button>` : ""}<button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <div class="hint" style="margin:6px 0 10px">${esc(t("Tinted: what was filled in. A clamp or a hand that is close to the print shows here."))}</div>
    <div class="bigpages" id="bigPages">${pages.length ? show("page") : `<div class="hint">${esc(t("No page was found in this capture yet."))}</div>`}</div>`);
  $("#modalBody").classList.add("wide");
  $("#bigMode").onclick = (e) => { const b = e.target.closest("[data-m]"); if (!b) return; document.querySelectorAll("#bigMode button").forEach((x) => x.classList.toggle("on", x === b)); $("#bigPages").innerHTML = show(b.dataset.m); };
  const rt = $("#bigRetake"); if (rt) rt.onclick = () => { closeModal(); retake(pages[0].pos); };
}
