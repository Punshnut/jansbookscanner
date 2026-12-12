"use strict";
// jansbookscanner – Weboberfläche (reines JS, keine Abhängigkeiten). Alles läuft über die JSON-API unter /api.
const $ = (s, r = document) => r.querySelector(s);
const el = (h) => { const t = document.createElement("template"); t.innerHTML = h.trim(); return t.content.firstChild; };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const S = { project: localStorage.getItem("project") || null, view: "projects", scan: { running: false }, jobs: [], pages: [], issues: [], info: null, shots: [] };

async function api(path, method = "GET", body) {
  const r = await fetch("/api/" + path, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { toast(j.error || r.statusText, "bad"); throw new Error(j.error || r.statusText); }
  return j;
}
function toast(msg, kind = "") { const t = $("#toast"); t.textContent = msg; t.className = "toast " + kind; clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.add("hidden"), kind === "bad" ? 7000 : 3500); }
function banner(html) { const b = $("#banner"); if (!html) { b.classList.add("hidden"); return; } b.innerHTML = html; b.classList.remove("hidden"); }
async function fillProjSel() {
  const list = await api("projects"); const sel = $("#projSel");
  sel.innerHTML = `<option value="">– Projekt wählen –</option>` + list.map((p) => `<option value="${esc(p.name)}" ${p.name === S.project ? "selected" : ""}>${esc(p.title || p.name)} (${p.pages})</option>`).join("");
  sel.onchange = async () => { if (sel.value) { setProject(sel.value); await refreshInfo(); go(S.view === "projects" ? "scan" : S.view); } };
}
const P = (p = "") => `projects/${encodeURIComponent(S.project)}${p ? "/" + p : ""}`;
const need = () => { if (!S.project) { toast("Erst ein Projekt wählen", "bad"); go("projects"); return false; } return true; };

// ---------------------------------------------------------------- Navigation
function go(v) {
  S.view = v;
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("on", b.dataset.v === v));
  document.querySelectorAll(".view").forEach((s) => s.classList.toggle("on", s.id === "v-" + v));
  ({ projects: viewProjects, scan: viewScan, pages: viewPages, issues: viewIssues, export: viewExport, settings: viewSettings })[v]();
  if (v !== "scan") stopPreview();
}
$("#nav").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) go(b.dataset.v); });

function setProject(name) { S.project = name; localStorage.setItem("project", name || ""); fillProjSel().catch(() => {}); }

// ---------------------------------------------------------------- Projekte
async function viewProjects() {
  const v = $("#v-projects");
  const list = await api("projects");
  v.innerHTML = `<h2>${list.length ? "Projekte" : "Willkommen – legen wir dein erstes Buch an"}</h2>
  ${list.length ? '<div class="grid cols3" id="plist"></div><h3>Neues Projekt</h3>' : '<p class="hint">Ein Projekt ist ein Buch. Alle Aufnahmen, Seiten und PDFs liegen in einem Ordner unter ~/Scans.</p>'}
  <div class="card"><div class="row">
    <label>Titel / Name<input id="npName" placeholder="z. B. Der Bauernkrieg" size="28"></label>
    <label>Layout<select id="npLayout"><option value="double">Buch aufgeschlagen – Doppelseite</option><option value="single">Einzelne Blätter</option></select></label>
    <label>Autor<input id="npAuthor" size="18"></label><label>Jahr<input id="npYear" size="6"></label>
    <button class="b pri" id="npGo" style="align-self:flex-end">Anlegen und loslegen</button></div></div>`;
  const pl = $("#plist", v);
  (list || []).forEach((p) => {
    const c = el(`<div class="card proj"><div class="pcard">${p.last_scan ? `<img src="/api/projects/${encodeURIComponent(p.name)}/images/thumb/${p.last_scan}">` : '<img alt="">'}
      <div><b>${esc(p.title || p.name)}</b><div class="m">${p.pages} Seiten · ${p.captures} Aufnahmen<br>${p.layout === "double" ? "Doppelseite" : "Einzelseite"} · zuletzt ${esc(p.last || "–")}</div>
      <div class="acts"><button class="b pri" data-a="scan">Weiter scannen</button><button class="b" data-a="pages">Seiten</button><button class="b" data-a="export">Export</button></div></div></div></div>`);
    c.onclick = async (e) => { const a = e.target.closest("[data-a]"); setProject(p.name); await refreshInfo(); go(a ? a.dataset.a : "scan"); };
    if (p.name === S.project) c.style.borderColor = "var(--acc)";
    pl.append(c);
  });
  $("#npGo", v).onclick = async () => {
    const name = $("#npName", v).value.trim(); if (!name) return toast("Bitte einen Namen eingeben", "bad");
    const r = await api("projects", "POST", { name, layout: $("#npLayout", v).value, author: $("#npAuthor", v).value, year: $("#npYear", v).value, title: name });
    setProject(r.name); await refreshInfo(); toast("Projekt angelegt – Buch unterlegen und Scan starten", "ok"); go("scan");
  };
}

// ---------------------------------------------------------------- Scannen
function startPreview() { const i = $("#pv"); if (i && !i.dataset.on) { i.src = "/api/camera/stream?" + Date.now(); i.dataset.on = 1; $("#pvph").textContent = "Kamera startet …"; } }
function stopPreview() { const i = $("#pv"); if (i) { i.removeAttribute("src"); delete i.dataset.on; } }
S.place = "append";   // append | after | replace

function viewScan() {
  const v = $("#v-scan");
  if (!S.project) { v.innerHTML = `<div class="card empty"><div class="big">Noch kein Projekt gewählt</div>Wähle oben ein Projekt oder lege ein neues an.<br><br><button class="b pri" onclick="go('projects')">Zu den Projekten</button></div>`; return; }
  v.innerHTML = `<div id="hero" class="hero idle"></div>
  <div class="grid cols2">
  <div>
    <div class="preview"><img id="pv" alt=""><div class="ph" id="pvph">Vorschau aus</div></div>
    <div class="ovl" style="margin-top:10px">
      <span class="legend"><i style="background:#6edc78"></i>Buch <i style="background:#ff3cdc"></i>Gegenstand <i style="background:#ffaa3c"></i>Falz</span>
      <label><input type="checkbox" data-ov="book" checked> Buch</label><label><input type="checkbox" data-ov="objects" checked> Gegenstände</label><label><input type="checkbox" data-ov="spine" checked> Falz</label>
      <span class="sp"></span><span id="ovInfo"></span><button class="b" id="pvBtn">Vorschau ein/aus</button></div>
    <h3>Letzte Aufnahmen</h3><div class="strip" id="strip"></div>
  </div>
  <div>
  <div class="card">
    <div class="count" id="cnt">–<small>Seiten</small></div>
    <div class="light" style="margin-top:8px"><div class="lamp" id="lamp"></div><div><div id="lightTxt">Licht: –</div><div class="hints" id="hints"></div></div></div>
    <div class="bar" style="margin:10px 0"><i id="mot"></i></div>
    <div class="row">
      <button class="b pri" id="bStart" style="font-size:17px;padding:12px 22px">▶ Scan starten</button>
      <button class="b bad hidden" id="bStop">■ Beenden</button>
      <button class="b hidden" id="bPause">Pause</button>
    </div>
    <div class="row" style="margin-top:10px">
      <div class="seg" id="modeSeg" title="Auto: Umblättern wird erkannt · Manuell: nur auf Knopf/Leertaste"><button data-m="auto">Auto</button><button data-m="manual">Manuell</button></div>
      <button class="b" id="bShot" disabled>📸 Aufnahme <kbd>␣</kbd></button>
      <button class="b" id="bUndo" disabled>↶ Zurück</button>
    </div>
    <div class="hint" style="margin-top:8px"><b>Auto:</b> Seite umblättern, kurz stillhalten – die Aufnahme passiert von selbst. <b>Manuell:</b> Leertaste oder Knopf.</div>
  </div>
  <div class="card" style="margin-top:14px" id="whereCard">
    <b>Wo geht es weiter?</b>
    <div class="pcard" style="margin-top:8px"><img id="lastImg" alt=""><div><div id="lastTxt" class="hint"></div>
      <div class="seg" id="placeSeg" style="margin-top:8px"><button data-p="append">Hinten anhängen</button><button data-p="after">Einfügen nach …</button><button data-p="replace">Seite ersetzen</button></div>
      <div class="row" style="margin-top:8px"><label id="placeWrap" class="hidden">Seite (Position)<input id="placeN" size="6" type="number" min="0"></label></div></div></div>
  </div>
  <div class="card" style="margin-top:14px" id="doneCard" class="hidden"></div>
  </div></div>`;
  $("#pvBtn").onclick = () => ($("#pv").dataset.on ? stopPreview() : startPreview());
  $("#pv").onerror = () => { delete $("#pv").dataset.on; $("#pvph").textContent = "Kamera nicht erreichbar – ist der Scanner angesteckt?"; };
  $("#pv").onload = () => ($("#pvph").textContent = "");
  v.querySelectorAll("[data-ov]").forEach((c) => (c.onchange = () => api("camera/overlay", "POST", { [c.dataset.ov]: c.checked })));
  $("#bStart").onclick = startScan;
  $("#bStop").onclick = () => api("scan/stop", "POST").then(() => toast("Scan wird beendet …"));
  $("#bPause").onclick = () => api(S.scan.paused ? "scan/resume" : "scan/pause", "POST");
  $("#bShot").onclick = () => api("scan/trigger", "POST");
  $("#bUndo").onclick = () => api("scan/undo", "POST");
  $("#modeSeg").onclick = (e) => { const b = e.target.closest("button"); if (b) setMode(b.dataset.m); };
  $("#placeSeg").onclick = (e) => { const b = e.target.closest("button"); if (b) { S.place = b.dataset.p; paintScan(); } };
  startPreview(); paintScan(); renderStrip(); pollOverlay();
}
async function pollOverlay() { if (S.view !== "scan") return; try { const o = await api("camera/overlay"); const n = o.objects; if ($("#ovInfo")) $("#ovInfo").textContent = n ? `${n} Gegenstand${n > 1 ? "stücke" : ""} (${Math.round((o.object_frac || 0) * 100)} %)` : ""; } catch {} setTimeout(pollOverlay, 2500); }
async function setMode(m) { if (S.scan.running) await api("scan/mode", "POST", { mode: m }); else { if (!need()) return; await api(P(), "PATCH", { settings: { mode: m } }); S.info.settings.mode = m; paintScan(); } }
async function startScan() {
  if (!need()) return;
  const mode = (S.info && S.info.settings.mode) || "auto", n = $("#placeN").value.trim();
  const body = { project: S.project, mode };
  if (S.place === "after") { if (n === "") return toast("Bitte angeben, nach welcher Seite eingefügt wird", "bad"); body.after = Number(n); }
  if (S.place === "replace") { if (n === "") return toast("Bitte angeben, welche Seite ersetzt wird", "bad"); body.replace = Number(n); }
  banner(""); $("#bStart").disabled = true;
  try { await api("scan/start", "POST", body); S.shots = []; startPreview(); toast("Scan läuft – jetzt umblättern", "ok"); }
  catch (e) { banner(`<b>Scan konnte nicht starten:</b> ${esc(e.message)} <span class="sp"></span><button class="b" onclick="banner('')">OK</button>`); }
  finally { $("#bStart").disabled = false; }
}
function heroState() {
  const s = S.scan, run = !!s.running;
  if (!S.project) return ["idle", "📖", "Projekt wählen", ""];
  if (s.error && !run) return ["bad", "⚠️", "Problem", s.error];
  if (!run) { const n = S.info ? S.info.pages : 0; return ["idle", "📖", n ? "Bereit zum Weiterscannen" : "Bereit zum Scannen", "Buch unter den Scanner legen, Licht prüfen (Ampel rechts), dann ▶ starten."]; }
  if (s.paused) return ["wait", "⏸", "Pause", "Mit „Weiter“ geht es los."];
  if (s.shift_pending) return ["wait", "🗺️", "Karte / Poster erkannt", "Bitte das Buch ein Stück verschieben (ca. ein Drittel) und noch einmal aufnehmen – beide Aufnahmen werden zu einem Bild zusammengesetzt."];
  if (S.flash && Date.now() - S.flash < 1500) return ["ok", "✅", s.status, "Jetzt umblättern."];
  if (s.mode === "manual") return ["turn", "👆", "Aufnahme per Leertaste", "Seite umblättern, dann Leertaste oder Knopf."];
  return { wait_turn: ["turn", "📖", "Seite umblättern", "Dann kurz stillhalten – es wird automatisch aufgenommen."], moving: ["turn", "✋", "Umblättern …", ""], settling: ["wait", "✋", "Halt still …", "Gleich geht’s los."], burst: ["wait", "📸", "Aufnahme …", ""] }[s.state] || ["turn", "📖", s.status, ""];
}
function paintScan() {
  if (S.view !== "scan" || !$("#hero")) return;
  const s = S.scan, run = !!s.running;
  const [cls, ico, big, sub] = heroState();
  $("#hero").className = "hero " + cls; $("#hero").innerHTML = `<div class="ico">${ico}</div><div><div class="big">${esc(big)}</div><div class="sub">${esc(sub)}</div></div>`;
  if (S.scan.shift_pending) { const b = el('<button class="b" style="margin-top:6px">Überspringen (nur eine Aufnahme)</button>'); b.onclick = () => api("scan/skip_shift", "POST"); $("#hero").lastElementChild.append(b); }
  $("#cnt").innerHTML = `${run ? s.pages : (S.info ? S.info.pages : "–")}<small>Seiten</small>`;
  const mode = run ? s.mode : (S.info ? S.info.settings.mode : "auto");
  document.querySelectorAll("#modeSeg button").forEach((b) => b.classList.toggle("on", b.dataset.m === mode));
  $("#bStart").classList.toggle("hidden", run); $("#bStop").classList.toggle("hidden", !run); $("#bPause").classList.toggle("hidden", !run);
  $("#bPause").textContent = s.paused ? "▶ Weiter" : "⏸ Pause"; $("#bShot").disabled = !run; $("#bUndo").disabled = !run;
  const L = s.light;
  $("#lamp").className = "lamp " + (L ? (L.hints && L.hints.length && L.level === "green" ? "yellow" : L.level) : "");
  $("#lightTxt").textContent = L ? L.text + `  (Helligkeit ${L.brightness})` : "Licht: wird gemessen, sobald die Kamera läuft";
  $("#hints").textContent = L ? L.hints.filter((h) => !h.startsWith("💡")).join("  ·  ") : "";
  $("#mot").style.width = Math.min(100, (s.motion || 0) * 8) + "%";
  // Wo geht es weiter?
  document.querySelectorAll("#placeSeg button").forEach((b) => { b.classList.toggle("on", b.dataset.p === S.place); b.disabled = run; });
  $("#placeWrap").classList.toggle("hidden", S.place === "append"); $("#placeN").disabled = run;
  const i = S.info;
  if (i && i.last_scan) { $("#lastImg").src = `/api/${P("images/thumb/" + i.last_scan)}`; $("#lastImg").style.visibility = "visible"; } else if ($("#lastImg")) $("#lastImg").style.visibility = "hidden";
  $("#lastTxt").innerHTML = i && i.pages ? `Zuletzt gescannt: <b>Seite ${i.pages}</b>${i.last_label ? ` (gedruckt ${esc(i.last_label)})` : ""}.<br>${S.place === "append" ? "Blättere im Buch zu der Stelle, die als Nächstes kommt." : S.place === "after" ? "Neue Seiten kommen nach der angegebenen Position." : "Die Aufnahme der angegebenen Seite wird neu gemacht (die alte bleibt im Archiv)."}` : "Noch keine Aufnahmen – leg das Buch auf und starte.";
  const d = $("#doneCard");
  if (!run && S.doneSummary) { d.classList.remove("hidden"); d.innerHTML = `<b>Scan beendet</b> – ${S.doneSummary.captures} Aufnahmen.<div class="row" style="margin-top:8px"><button class="b pri" id="dChk">Jetzt prüfen</button><button class="b" id="dPg">Seiten ansehen</button><button class="b" id="dEx">Zum Export</button></div>`;
    $("#dChk").onclick = async () => { await api(P("jobs"), "POST", { kind: "check" }); toast("Prüfung läuft …"); go("issues"); }; $("#dPg").onclick = () => go("pages"); $("#dEx").onclick = () => go("export"); } else d.classList.add("hidden");
}
function renderStrip() {
  const st = $("#strip"); if (!st) return; st.innerHTML = "";
  if (!S.shots.length) { st.innerHTML = '<span class="hint">Hier erscheinen die Aufnahmen dieser Sitzung.</span>'; return; }
  S.shots.slice(-14).reverse().forEach((id) => st.append(el(`<img src="/api/${P("images/thumb/" + id)}" title="Scan s${String(id).padStart(6, "0")}">`)));
}

// ---------------------------------------------------------------- Seiten
async function viewPages() {
  const v = $("#v-pages"); if (!need()) { v.innerHTML = ""; return; }
  const [pages, issues] = await Promise.all([api(P("pages")), api(P("issues"))]);
  S.pages = pages; S.issues = issues; badge();
  const sev = {}; issues.forEach((i) => { const o = { error: 3, warn: 2, info: 1 }; if (!sev[i.pos] || o[i.severity] > o[sev[i.pos]]) sev[i.pos] = i.severity; });
  if (!pages.length) { v.innerHTML = `<div class="card empty"><div class="big">Noch keine Seiten</div>Scanne die ersten Seiten – sie erscheinen dann hier.<br><br><button class="b pri" onclick="go('scan')">Zum Scannen</button></div>`; return; }
  v.innerHTML = `<div class="row"><h2 style="margin:0">Seiten (${pages.length})</h2><span class="sp"></span>
    <div class="seg" id="fltSeg"><button data-f="all" class="on">Alle</button><button data-f="bad">Auffällig (${Object.keys(sev).length})</button></div>
    <div class="seg" id="imgSeg"><button data-k="thumb" class="on">Rohbild</button><button data-k="page">Seite</button></div></div><div class="grid pages" id="pgrid" style="margin-top:14px"></div>`;
  let kind = "thumb", flt = "all";
  const draw = () => {
    const g = $("#pgrid"); g.innerHTML = "";
    S.shown = pages.filter((p) => flt === "all" || sev[p.pos]);
    S.shown.forEach((p) => {
      const src = kind === "thumb" ? `/api/${P("images/thumb/" + p.scan)}` : `/api/${P("images/page/" + p.key)}?w=320`;
      const c = el(`<div class="pg"><img loading="lazy" src="${src}" onerror="this.style.opacity=.2"><div class="t"><b>${p.pos}</b><span>${p.label ? "S. " + esc(p.label) + (p.label_conf < 0.6 ? "?" : "") : "–"}</span><span style="color:var(--dim)">${esc(p.part)}${p.type ? " · " + esc(p.type) : ""}</span></div>${sev[p.pos] ? `<span class="dot ${sev[p.pos]}"></span>` : ""}</div>`);
      c.onclick = () => pageDetail(p);
      g.append(c);
    });
  };
  $("#imgSeg").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; kind = b.dataset.k; document.querySelectorAll("#imgSeg button").forEach((x) => x.classList.toggle("on", x === b)); draw(); };
  $("#fltSeg").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; flt = b.dataset.f; document.querySelectorAll("#fltSeg button").forEach((x) => x.classList.toggle("on", x === b)); draw(); };
  draw();
}
function openModal(html) { $("#modalBody").innerHTML = html; $("#modal").classList.remove("hidden"); }
function closeModal() { $("#modal").classList.add("hidden"); }
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
function pageDetail(p) {
  S.cur = p;
  const iss = S.issues.filter((i) => i.pos === p.pos);
  openModal(`<div class="row"><button class="b" id="dPrev">‹</button><button class="b" id="dNext">›</button><h2 style="margin:0">Seite ${p.pos}${p.label ? " (gedruckt " + esc(p.label) + ")" : ""} · s${String(p.scan).padStart(6, "0")} ${esc(p.part)}</h2><span class="sp"></span><button class="b" onclick="closeModal()">Schließen</button></div>
  <div class="seg" id="dSeg" style="margin:10px 0"><button data-k="page" class="on">Seite (entzerrt)</button><button data-k="render">Ausgabe (Farbe)</button><button data-k="raw">Rohbild</button><button data-k="analysis">Analyse</button></div>
  <img class="big" id="dImg" src="/api/${P("images/page/" + p.key)}?w=1400">
  ${iss.length ? `<h3>Hinweise</h3>${iss.map((i) => `<div><span class="sev ${i.severity}"></span> ${esc(i.message)} <span style="color:var(--dim)">${esc(i.action)}</span></div>`).join("")}` : ""}
  <h3>Aktionen</h3><div class="row">
    <label>Gedruckte Seitenzahl<input id="dLab" value="${esc(p.overrides.label || "")}" size="8" placeholder="auto"></label>
    <label title="normal: Textseite · fullbleed: Vollbild/Poster, keine Randbereinigung · spread: Bild über beide Seiten, nicht am Falz teilen">Modus<select id="dMode">${["auto", "normal", "fullbleed", "spread"].map((t) => `<option value="${t}" ${(p.mode || "auto") === t ? "selected" : ""}>${{ auto: "automatisch", normal: "normale Seite", fullbleed: "Vollbild / Poster", spread: "Doppelseite (ein Bild)" }[t]}</option>`).join("")}</select></label>
    <label>Typ<select id="dTyp">${["auto", "text", "mixed", "image", "chapter", "blank"].map((t) => `<option ${((p.overrides.ptype || "auto") === t) ? "selected" : ""}>${t}</option>`).join("")}</select></label>
    <button class="b" id="dSave">Übernehmen</button>
    <label>Verschieben nach Pos.<input id="dMove" size="5"></label><button class="b" id="dMoveGo">Verschieben</button><span class="sp"></span>
    <button class="b pri" id="dRescan">📸 Neu aufnehmen</button><button class="b bad" id="dDel">Löschen</button></div>`);
  const nav = (d) => { const list = S.shown && S.shown.length ? S.shown : S.pages; const k = list.findIndex((x) => x.pos === p.pos) + d; if (list[k]) pageDetail(list[k]); };
  $("#dPrev").onclick = () => nav(-1); $("#dNext").onclick = () => nav(1);
  $("#dSeg").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; document.querySelectorAll("#dSeg button").forEach((x) => x.classList.toggle("on", x === b));
    const k = b.dataset.k, id = k === "raw" || k === "analysis" ? p.scan : p.key; $("#dImg").src = `/api/${P("images/" + k + "/" + id)}?w=1400`; };
  $("#dSave").onclick = async () => { await api(P(`pages/${p.pos}/label`), "POST", { label: $("#dLab").value }); await api(P(`pages/${p.pos}/type`), "POST", { type: $("#dTyp").value }); if ($("#dMode").value !== (p.mode || "auto")) await api(P(`pages/${p.pos}/mode`), "POST", { mode: $("#dMode").value }); toast("Gespeichert – beim nächsten Export wirksam", "ok"); closeModal(); viewPages(); };
  $("#dMoveGo").onclick = async () => { await api(P(`pages/${p.pos}/move`), "POST", { after: Number($("#dMove").value) }); closeModal(); viewPages(); };
  $("#dDel").onclick = async () => { if (confirm("Seite in den Papierkorb legen?")) { await api(P(`pages/${p.pos}/delete`), "POST", {}); closeModal(); viewPages(); } };
  $("#dRescan").onclick = () => { closeModal(); go("scan"); setTimeout(() => { $("#rep").value = p.pos; toast(`Ersetze Seite ${p.pos}: Scan starten`); }, 50); };
}
window.closeModal = closeModal; window.go = go; window.banner = banner;

// ---------------------------------------------------------------- Prüfung
async function viewIssues() {
  const v = $("#v-issues"); if (!need()) { v.innerHTML = ""; return; }
  const issues = await api(P("issues")); S.issues = issues; badge();
  v.innerHTML = `<div class="row"><h2 style="margin:0">Prüfung</h2><span class="sp"></span><button class="b pri" id="chk">Seiten prüfen</button></div>
  <div id="ibody" style="margin-top:14px"></div>`;
  $("#chk").onclick = async () => { await api(P("jobs"), "POST", { kind: "check" }); toast("Prüfung läuft …"); };
  const b = $("#ibody");
  if (!issues.length) { b.innerHTML = `<div class="card">✓ Keine Auffälligkeiten (oder noch nicht geprüft – „Seiten prüfen“).</div>`; return; }
  b.innerHTML = `<div class="card"><table><tr><th></th><th>Pos.</th><th>Seite</th><th>Scan</th><th>Problem</th><th>Vorschlag</th><th></th></tr>${issues.map((i) =>
    `<tr><td><span class="sev ${i.severity}"></span></td><td>${i.pos}</td><td>${esc(i.label || "–")}</td><td>s${String(i.capture).padStart(6, "0")}</td><td>${esc(i.message)}</td><td>${esc(i.action)}</td>
     <td style="white-space:nowrap">${i.files.analyse ? `<a class="b" target="_blank" href="/api/${P("images/analysis/" + i.capture)}">Analyse</a> ` : ""}<a class="b" target="_blank" href="/api/${P("images/raw/" + i.capture)}">Roh</a>
     ${i.severity !== "info" ? ` <button class="b pri" data-rs="${i.pos}">Neu aufnehmen</button>` : ""}</td></tr>`).join("")}</table></div>`;
  b.onclick = (e) => { const t = e.target.closest("[data-rs]"); if (t) { go("scan"); setTimeout(() => { $("#rep").value = t.dataset.rs; toast(`Ersetze Seite ${t.dataset.rs}: Scan starten`); }, 50); } };
}
function badge() { const n = S.issues.filter((i) => i.severity !== "info").length, b = $("#issueBadge"); b.textContent = n; b.classList.toggle("hidden", !n); }

// ---------------------------------------------------------------- Export
async function refreshInfo() { if (!S.project) return; try { S.info = await api(P()); } catch { S.info = null; } paintScan(); }
async function viewExport() {
  const v = $("#v-export"); if (!need()) { v.innerHTML = ""; return; }
  await refreshInfo(); const i = S.info, md = i.metadata || {};
  v.innerHTML = `<h2>Export</h2><div class="grid cols2"><div>
   <div class="card"><div class="row">
     <button class="b" data-job="process">Nur verarbeiten</button>
     <button class="b pri" data-job="export">PDFs erzeugen (Farbe · Grau · S/W)</button>
     <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="xOcr" checked> OCR (${esc(i.settings.ocr_langs)})</label>
     <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="xForce"> alles neu berechnen</label></div>
     <div id="jobs" style="margin-top:12px"></div></div>
   <h3>Dateien</h3><div class="card" id="files"></div></div>
   <div><h3 style="margin-top:0">Metadaten (in allen PDFs)</h3><div class="card"><div class="set">${["title", "author", "year", "publisher", "isbn", "language", "keywords"].map((k) => `<label>${k}<input data-md="${k}" value="${esc(md[k] || "")}"></label>`).join("")}</div>
   <div class="row" style="margin-top:10px"><button class="b" id="mdSave">Speichern</button></div></div></div></div>`;
  v.querySelectorAll("[data-job]").forEach((b) => (b.onclick = async () => { await api(P("jobs"), "POST", { kind: b.dataset.job, ocr: $("#xOcr").checked, force: $("#xForce").checked }); toast("Gestartet", "ok"); }));
  $("#mdSave").onclick = async () => { const m = {}; v.querySelectorAll("[data-md]").forEach((x) => (m[x.dataset.md] = x.value)); await api(P(), "PATCH", { metadata: m }); toast("Gespeichert", "ok"); };
  const f = $("#files"); const names = Object.keys(i.files || {});
  f.innerHTML = names.length ? names.map((n) => `<div class="row" style="padding:4px 0"><a class="b" target="_blank" href="/api/${P("files/" + encodeURIComponent(n))}">${esc(n)}</a><span style="color:var(--dim)">${(i.files[n].size > 1e6 ? (i.files[n].size / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(i.files[n].size / 1e3)) + " KB")}</span></div>`).join("") : "Noch nichts exportiert.";
  paintJobs();
}
function paintJobs() {
  const j = $("#jobs"); if (!j) return;
  j.innerHTML = S.jobs.filter((x) => !S.project || x.project === S.project).map((x) => {
    const pct = x.total ? Math.round((100 * x.done) / x.total) : x.state === "done" ? 100 : 5;
    return `<div class="job"><b>${esc(x.kind)}</b> · ${esc(x.state === "error" ? "Fehler: " + x.error : x.state === "done" ? "fertig" : x.stage)} ${x.total ? `(${x.done}/${x.total})` : ""}<div class="bar"><i style="width:${pct}%"></i></div></div>`;
  }).join("") || '<span style="color:var(--dim)">Keine laufende Aufgabe.</span>';
}

// ---------------------------------------------------------------- Einstellungen
const SETDEF = [
  ["Aufnahme", [["mode", "Standard-Modus", ["auto", "manual"]], ["layout", "Layout", ["double", "single"]], ["auto_shots", "Aufnahmen je Seite (beste zählt)", 1], ["settle_s", "Ruhezeit vor Aufnahme (s)", 0.1], ["motion_on", "Bewegung ab", 0.5], ["motion_off", "Ruhe unter", 0.1], ["jpeg_quality", "JPEG-Qualität (Roh)", 1], ["shift_second_shot", "Karten/Poster: zweite, verschobene Aufnahme erbitten", "bool"], ["sound", "Ton", "bool"], ["speech", "Sprachausgabe", "bool"]]],
  ["Ausgabe", [["out_dpi", "Farbe/Grau dpi", 50], ["bw_dpi", "S/W dpi", 50], ["denoise", "Entrauschen (0 = aus)", 1], ["sharpen", "Schärfen", 0.1], ["jpeg_out", "JPEG-Qualität PDF", 1], ["paper_texture", "Papierstruktur nachbilden", "bool"], ["keep_paper_tone", "Papierton erhalten", "bool"]]],
  ["Text", [["ocr_langs", "OCR-Sprachen", ["deu+eng", "deu", "eng", "eng+deu"]], ["pdf_chunk", "PDF-Blockgröße (Seiten)", 10]]],
];
async function viewSettings() {
  const v = $("#v-settings"); if (!need()) { v.innerHTML = ""; return; }
  await refreshInfo(); const st = S.info.settings;
  v.innerHTML = `<h2>Einstellungen · ${esc(S.project)}</h2>` + SETDEF.map(([g, items]) => `<h3>${g}</h3><div class="card"><div class="set">${items.map(([k, label, t]) => {
    const val = st[k];
    const inp = Array.isArray(t) ? `<select data-k="${k}">${t.map((o) => `<option ${o === val ? "selected" : ""}>${o}</option>`).join("")}</select>` :
      t === "bool" ? `<select data-k="${k}" data-b="1"><option value="true" ${val ? "selected" : ""}>an</option><option value="false" ${!val ? "selected" : ""}>aus</option></select>` :
      `<input data-k="${k}" type="number" step="${t}" value="${val}">`;
    return `<label>${label}${inp}</label>`; }).join("")}</div></div>`).join("") + `<div class="row" style="margin-top:14px"><button class="b pri" id="sSave">Speichern</button><span style="color:var(--dim)">Änderungen an der Ausgabe wirken beim nächsten Export.</span></div>`;
  $("#sSave").onclick = async () => {
    const s = {}; v.querySelectorAll("[data-k]").forEach((x) => { s[x.dataset.k] = x.dataset.b ? x.value === "true" : x.type === "number" ? Number(x.value) : x.value; });
    await api(P(), "PATCH", { settings: s }); toast("Gespeichert", "ok"); refreshInfo();
  };
}

// ---------------------------------------------------------------- Live-Ereignisse (SSE)
function connect() {
  const es = new EventSource("/api/events");
  es.addEventListener("state", (e) => {
    const s = JSON.parse(e.data), was = S.scan.running; S.scan = s;
    const c = $("#scanChip");
    c.className = "chip " + (s.running ? "rec" : "dim"); c.textContent = s.running ? `● Scan läuft · ${s.pages} Seiten` : "Scan aus";
    if (!was && s.running) S.doneSummary = null;
    if (was && !s.running) { S.doneSummary = { captures: s.captures }; refreshInfo().then(paintScan); if (S.view === "pages") viewPages(); if (s.error) banner(`<b>Scan-Fehler:</b> ${esc(s.error)} <span class="sp"></span><button class="b" onclick="banner('');go('scan')">OK</button>`); }
    paintScan();
  });
  es.addEventListener("scan", (e) => {
    const ev = JSON.parse(e.data);
    if (ev.kind === "saved") { S.shots.push(ev.scan); S.flash = Date.now(); renderStrip(); refreshInfo(); if ($("#hero")) { $("#hero").classList.add("flash"); setTimeout(() => $("#hero") && $("#hero").classList.remove("flash"), 900); } if (ev.hints && ev.hints.length) toast(ev.hints.join(" · ")); }
    if (ev.kind === "undone") { S.shots = S.shots.filter((x) => x !== ev.scan); renderStrip(); }
    if (ev.kind === "error") toast(ev.message, "bad");
    if (ev.kind === "light") toast(ev.text);
  });
  es.addEventListener("jobs", (e) => {
    const prev = S.jobs.map((j) => j.id + j.state).join(); S.jobs = JSON.parse(e.data); paintJobs();
    S.jobs.filter((j) => j.state === "done" || j.state === "error").forEach((j) => { if (!prev.includes(j.id + j.state)) { toast(j.state === "done" ? `${j.kind} fertig` : `Fehler: ${j.error}`, j.state === "done" ? "ok" : "bad"); refreshInfo(); if (S.view === "issues") viewIssues(); if (S.view === "export") viewExport(); } });
  });
  es.onerror = () => { $("#scanChip").textContent = "Verbindung weg …"; };
}
document.addEventListener("keydown", (e) => {
  if (!$("#modal").classList.contains("hidden")) { if (e.key === "Escape") closeModal(); if (e.key === "ArrowLeft") $("#dPrev") && $("#dPrev").click(); if (e.key === "ArrowRight") $("#dNext") && $("#dNext").click(); return; }
  if (S.view !== "scan" || ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName) || !S.scan.running) return;
  if (e.code === "Space") { e.preventDefault(); api("scan/trigger", "POST"); }
  else if (e.key === "p" || e.key === "P") api(S.scan.paused ? "scan/resume" : "scan/pause", "POST");
  else if (e.key === "m" || e.key === "M") setMode(S.scan.mode === "auto" ? "manual" : "auto");
  else if (e.key === "u" || e.key === "U") api("scan/undo", "POST");
});
(async function init() {
  try { const h = await api("health"); const ok = h.tools.tesseract && h.ocr_langs.includes("deu") && h.ocr_langs.includes("eng");
    $("#sys").textContent = ok ? `bereit · ${h.free_gb} GB frei` : "Werkzeug fehlt"; $("#sys").className = "chip " + (ok ? "ok" : "dim"); $("#motto").textContent = h.motto; } catch {}
  const hp = new URLSearchParams(location.hash.slice(1)); if (hp.get("project")) S.project = hp.get("project");
  connect(); await fillProjSel().catch(() => {}); if (S.project) { setProject(S.project); await refreshInfo(); } go(hp.get("view") || (S.project ? "scan" : "projects"));
})();
