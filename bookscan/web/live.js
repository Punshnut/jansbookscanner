"use strict";
// Live updates: server events, early "please retake" advice and audible feedback.
// ---------------------------------------------------------------- live events (SSE)
/**
 * Subscribe to the server event stream; this is the single source of live updates for the whole UI.
 */
function connect() {
  const es = new EventSource("/api/events?look=" + SKIN.choice);
  const first = !S.timersOn; S.timersOn = true;         // the stream is made anew whenever it falls silent; the timers and listeners of the page are set up once (a night without a server left thousands of them, 1400 questions a second)
  window.liveEvents = es; S.eventAt = Date.now();
  es.addEventListener("state", (e) => {
    S.eventAt = Date.now();
    const s = JSON.parse(e.data), was = S.scan.running; S.scan = s;
    if (s.closing) shutDown(true);                        // closed in the terminal: the end screen follows it
    if (s.running) S.wasOnce = !!s.once;
    if (s.retake && s.retake.capture !== S.retakeSeen) {
      S.retakeSeen = s.retake.capture;
      try { sessionStorage.setItem("retakeSeen", String(S.retakeSeen)); } catch {}
      const n = s.retake.position, v = s.retake.verdict;
      toast(v === "sharper" ? t("Retake of page {n}: sharper than before", { n }) : v === "softer" ? t("Retake of page {n}: softer than the old one - better take it again", { n }) : t("Retake of page {n}: about as sharp as before", { n }), v === "softer" ? "bad" : "ok", null, { scan: s.retake.capture, pos: n });
    }
    paintChip();
    if (!was && s.running && !s.once) { S.doneSummary = null; S.scanStarted = Date.now(); S.pagesAtStart = null; }
    if (was && !s.running) { if (!S.wasOnce) S.doneSummary = { captures: s.captures, minutes: S.scanStarted ? (Date.now() - S.scanStarted) / 60000 : 0 }; if (S.place === "fill") S.place = "append"; setTimeout(refreshGaps, 1500); renewSoon(1500); refreshInfo().then(paintScan); if (S.view === "pages") viewPages(); if (s.error) banner(`<b>${esc(t("Scan error:"))}</b> ${esc(tsrv(s.error))} <span class="sp"></span><button class="b" onclick="banner('');go('scan')">OK</button>`); }
    paintScan(); paintActivity();
  });
  es.addEventListener("scan", (e) => {
    const ev = JSON.parse(e.data);
    if (ev.kind === "saved") { feedback(); setTimeout(refreshAdvice, 6000); S.shots.push(ev.scan); S.flash = Date.now(); S.newShot = ev.scan; renderStrip(); holdMoment(); refreshInfo(); if ($("#hero")) { $("#hero").classList.add("flash"); setTimeout(() => $("#hero") && $("#hero").classList.remove("flash"), 900); } }
    if (ev.kind === "saved" && S.wasOnce) singleSaved(ev.scan);
    if (ev.kind === "separator" && typeof nameDocument === "function" && !ev.name) nameDocument(ev.index, true, { document: { index: ev.index, pages: ev.pages, name: "" }, default: ev.default });
    if (ev.kind === "undone") { S.shots = S.shots.filter((x) => x !== ev.scan); renderStrip(); }
    if (ev.kind === "setup") {                            // (the card in the side column says what is wrong) - a sound only when it is something new
      const bad = ev.items.filter((i) => i.level !== "ok").map((i) => i.code || i.text || i.title || "").join("|");
      if (bad && bad !== S.setupBad && !muted()) warnSound();
      S.setupBad = bad;
    }
    if (ev.kind === "error") toast(plainError(ev.message), "bad");
    if (ev.kind === "blurred") {
      // one soft shot is noted quietly (the check lists it and the survey takes the better one of a retake); three within a few captures mean the
      // set-up itself is off (focus, light, a moving book): that stays on the screen
      S.blurred = [...(S.blurred || []).filter((n) => ev.scan - n < 8), ev.scan];
      if (S.blurred.length < 3) { toast(t("Capture {n} is a little soft - noted, the check lists it", { n: ev.scan }), "warn", null, { scan: ev.scan }); return; }
      const where = { all: t("everywhere"), left: t("left page"), right: t("right page"), fold: t("at the fold") }[ev.where] || t("in one part");
      banner(`<b>${esc(t("This capture is not sharp ({where}). Better take it again.", { where }))}</b> <span class="sp"></span><button class="b pri" id="blAgain">${esc(t("Retake"))}</button><button class="b" onclick="banner('')">OK</button>`);
      $("#blAgain").onclick = async () => { banner(""); if (S.scan.running) return api("scan/retake", "POST"); const pages = await api(P("pages")), pg = pages.find((x) => x.scan === ev.scan); if (pg) retake(pg.pos); };
      if (!muted()) warnSound();
    }
    if (ev.kind === "pages_skipped") {                  // stays until dismissed: turning back is easy now, not later
      banner(`<b>${esc(t("Page {n} was skipped. Turn back and capture it.", { n: ev.pages }))}</b> <span class="sp"></span><button class="b" onclick="banner('')">OK</button>`);
      S.skipBanner = $("#banner").innerHTML;
      if (!muted()) warnSound();
    }
    if (ev.kind === "pages_caught_up" && S.skipBanner && $("#banner").innerHTML === S.skipBanner) { S.skipBanner = null; banner(""); }      // captured after all: only this notice goes, never another one
  });
  es.addEventListener("bg", (e) => { S.bg = JSON.parse(e.data); if (S.bg.fill && S.bg.fill.stamp !== S.fillStamp) { S.fillStamp = S.bg.fill.stamp; refreshInfo(); if (S.view === "scan") refreshGaps(); }      // the numbers of the new captures were read: what is still missing is asked again
    paintWork(); if (S.view === "scan") paintScan(); });
  es.addEventListener("outline", (e) => takeOutline(JSON.parse(e.data)));
  es.addEventListener("news", (e) => takeNews(JSON.parse(e.data)));
  es.addEventListener("jobs", (e) => takeJobs(JSON.parse(e.data)));
  es.addEventListener("web", (e) => {                     // jbs was updated while this page was open (or the page came from older files): the old scripts may not fit the new server
    const mine = (document.querySelector('meta[name="jbs-web"]') || {}).content;
    if (mine && mine !== e.data && !S.staleShown) { S.staleShown = true; banner(`<b>${esc(t("jbs was updated. Reload the page to use the new version."))}</b> <span class="sp"></span><button class="b pri" onclick="location.reload()">${esc(t("Reload"))}</button><button class="b" onclick="banner('')">OK</button>`); }
  });
  function takeJobs(list) {
    S.jobs = list; S.jobsAt = Date.now(); if (typeof paintRenew === "function") paintRenew();
    announceJobs(S.jobs);                               // first: a view that fails to paint must not swallow the message that a job finished
    for (const f of [paintJobs, paintWork, () => typeof paintQueueBadge === "function" && paintQueueBadge()]) { try { f(); } catch (err) { console.error(err); } }
  }
  /** What finished is told once per page and per browser, however it reaches the page: by the stream, by the list, or by the history that a page
   * asks for after it slept, was reloaded or opened later. `toldUntil` is the time up to which this page knows what ended (kept over a reload; a
   * browser that had no page open starts from the time its last page was alive), so every browser gets every message and none gets one twice. */
  function announceJobs(list) {
    if (!S.jobsSeen) { try { S.jobsSeen = new Set(JSON.parse(sessionStorage.getItem("jobsSeen") || "[]")); } catch { S.jobsSeen = new Set(); } }
    list.filter((j) => j.state === "done" || j.state === "error" || j.state === "cancelled").sort((a, b) => (a.ended || 0) - (b.ended || 0)).forEach((j) => {
      const key = j.id + j.state + Math.round(j.ended || 0);
      if (j.ended && j.ended <= S.toldUntil) S.jobsSeen.add(key);                                 // old news: this page already knows it
      if (!S.jobsSeen.has(key)) {
        S.jobsSeen.add(key); try { sessionStorage.setItem("jobsSeen", JSON.stringify([...S.jobsSeen].slice(-60))); } catch { /* no storage: told once per page */ } if (j.state === "cancelled") toast(t("{k} cancelled", { k: jobKind(j.kind) }));       // what ended by itself is told by the server (news.js)
      refreshInfo(); if (S.view === "issues") viewIssues(); if (S.view === "export") viewExport(); if (S.view === "queue") viewQueue(); if (S.view === "history") viewHistory(); if (S.view === "todo" || S.view === "overview") viewTodo(); }
      if (j.ended && j.ended > S.toldUntil) { S.toldUntil = j.ended; try { sessionStorage.setItem("toldUntil", String(j.ended)); } catch { /* the page keeps it in memory */ } }
    });
  }
  /** Asks what ended since jbs started (the stream only carries the last minutes): after a sleep, a reload, a lost connection. */
  async function catchUpJobs() {
    try {
      const r = await fetch("/api/jobs/history", { headers: { "X-JBS": "1" } });      // quietly: a background question must not put a red message up when the server is busy or restarting
      if (!r.ok) return;
      const rows = await r.json();
      announceJobs(rows.map((r) => ({ ...r, result: { summary: r.summary, left_out: r.left_out } })));
    } catch { /* the next round */ }
  }
  es.addEventListener("covers", (e) => showCovers(JSON.parse(e.data)));
  es.addEventListener("open", catchUpJobs); es.addEventListener("open", askCovers);
  if (first) { document.addEventListener("visibilitychange", () => { if (!document.hidden) catchUpJobs(); }); poll(catchUpJobs, 30000); }
  if (S.toldUntil === undefined) {                       // fixed before this page writes its own sign of life
    const now = Date.now() / 1000, mine = Number(sessionStorage.getItem("toldUntil")), was = Number(localStorage.getItem("jbsAliveAt"));
    S.toldUntil = mine || (was && now - was < 12 * 3600 ? was : now);
  }
  const alive = () => { try { localStorage.setItem("jbsAliveAt", String(Date.now() / 1000)); } catch { /* no storage */ } };
  alive(); if (first) { setInterval(alive, 15000); addEventListener("pagehide", alive); }
  // the stream is the fast way; if one report never arrives (a sleeping tab, a stalled connection) the list is asked for as well, so a finished job never stays "running"
  if (first) poll(async () => { if (document.hidden || (Date.now() - (S.jobsAt || 0) < 8000 && !S.jobs.some((j) => j.state === "running" || j.state === "queued"))) return; try { takeJobs(await api("jobs/live")); } catch { /* the stream or the next round */ } }, 4000);
  // what is open on the screen follows the work behind it: findings that the check no longer finds go away, the badges and the list of tasks follow, without a click
  let lastIssues = null;
  if (first) poll(async () => {
    if (document.hidden || !S.project) return;
    const book = S.project;
    if (S.view === "todo" || S.view === "overview") { if (!document.querySelector("#v-" + S.view + " input:focus")) viewTodo(); return; }
    if (!["issues", "export", "pages", "read", "scan"].includes(S.view)) return;
    const list = await askQuiet(P("issues")); if (!list) return;
    if (book !== S.project) return;
    const sig = JSON.stringify(list); if (sig === lastIssues) return;
    const first = lastIssues === null; lastIssues = sig; if (first) return;
    S.issues = list; badge();
    const typing = document.activeElement && ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName);
    if (S.view === "issues" && !typing) viewIssues();
    if (S.view === "export") { const li = document.querySelector("#v-export .steps li:nth-child(3)"); if (li) { const n = list.filter(needsAttention).length; li.className = n ? "" : "yes"; li.textContent = n ? t("{n} findings are still open - check them first (Check view)", { n }) : t("No open findings"); } }
    if (typeof refreshInfo === "function") refreshInfo();
  }, 5000);
  es.addEventListener("pages", (e) => {                  // a job rewrote page pictures: the open page, reader and thumbnails show the new ones
    const d = JSON.parse(e.data); if (d.project !== S.project) return;
    document.querySelectorAll('img[src*="/images/"]').forEach((img) => {
      const m = img.getAttribute("src").match(/\/images\/(?:page|render|changes)\/([^?/]+)/); if (!m) return;
      const v = d.changed[decodeURIComponent(m[1])]; if (v === undefined) return;
      const u = new URL(img.getAttribute("src"), location.href); if (u.searchParams.get("v") === String(v)) return;
      u.searchParams.set("v", v); img.style.opacity = ""; img.src = u.pathname + u.search;
    });
  });
  es.onerror = () => { const c = $("#scanChip"); c.textContent = t("Connection lost …"); c.classList.remove("hidden"); };
}
// The stream reports twice a second. If it falls silent (a tab that slept, a connection that hangs, a browser that holds back requests), it is made anew, so that
// notes, findings and progress do not wait for a reload of the page.
S.retakeSeen = (() => { try { return Number(sessionStorage.getItem("retakeSeen")) || undefined; } catch { return undefined; } })();     // a reload does not announce an old verdict again
function reviveEvents() {
  if (EMBED || !window.liveEvents || Date.now() - (S.eventAt || 0) < 8000) return;
  try { window.liveEvents.close(); } catch { /* already closed */ }
  connect();
  if (typeof refreshAdvice === "function") refreshAdvice();
}
setInterval(reviveEvents, 4000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) { S.eventAt = S.eventAt || 0; reviveEvents(); if (typeof refreshAdvice === "function") refreshAdvice(); } });

/** After a single picture: say so, and offer to take it back. */
function singleSaved(scan) {
  toast(t("Picture taken"), "ok", { label: t("Undo"), fn: async () => {
    const pages = await api(P("pages")), pg = pages.find((x) => x.scan === scan);
    if (pg) await api(P(`pages/${pg.pos}/delete`), "POST", { whole_capture: true });
    await refreshInfo(); renderStrip();
  } });
}

// ---------------------------------------------------------------- early findings: "please retake"
const muted = () => !!((S.info || {}).settings || {}).mute;
async function refreshAdvice() {
  if (S.view === "scan") { refreshGaps(); refreshRefused(); }
  if (!S.project || S.view !== "scan") return;
  const book = S.project; let list; try { list = await api(P("advice")); } catch { return; }
  if (book !== S.project) return;
  S.advice = list;
  paintAdvice(); speakAdvice();
}
function adviceGroups() {
  const g = new Map();
  S.advice.filter((a) => !a.quiet).forEach((a) => { if (!g.has(a.scan)) g.set(a.scan, { scan: a.scan, pos: a.pos, label: a.label, items: [] }); g.get(a.scan).items.push(a); if (a.label) g.get(a.scan).label = a.label; });
  return [...g.values()].sort((x, y) => Math.max(...y.items.map((i) => +i.heavy)) - Math.max(...x.items.map((i) => +i.heavy)) || y.scan - x.scan);
}
function paintAdvice() {
  const box = $("#advice"); if (!box) return;
  const all = adviceGroups();
  if (all.length && !S.scan.running && !(S.shots || []).length) {             // not scanning now: one quiet line instead of cards that ask for attention
    setHtml(box, `<div class="hint advice-quiet">${esc(t("{n} captures have findings", { n: all.length }))} <button class="b" data-review="1">${esc(t("Look at them"))}</button></div>`);
    box.querySelectorAll("[data-review]").forEach((b) => (b.onclick = () => go("issues")));
    return;
  }
  const gs = all.slice(0, 1);                            // the one that matters most; the rest waits in the check
  setHtml(box, gs.length ? `<div class="advice">${gs.map((g) => `<div class="adv ${g.items.some((i) => i.heavy) ? "heavy" : ""}">
    <button type="button" class="zoomimg" data-big="${g.scan}" title="${esc(t("Click to see the pictures large"))}"><img src="/api/${P("images/thumb/" + g.scan)}" alt=""></button>
    <div class="sp"><b>${g.label ? `${esc(t("Page {n}", { n: g.label }))} <span class="hint">${esc(t("position {n}", { n: g.pos }))}</span>` : esc(t("Position {n}", { n: g.pos }))}</b>
      ${[...new Map(g.items.map((i) => [i.code, i])).values()].slice(0, 1).map((i) => { const x = issueText(i); return `<div class="one" title="${esc(x.message + " " + x.action)}">${esc(x.message)}</div>`; }).join("")}</div>
    <div class="acts"><button class="b" data-jump="${g.pos}" data-jumpscan="${g.scan}" title="${esc(t("Show in the book"))}">${esc(t("Show in the book"))}</button>${g.items.some((i) => i.code === "page_missing") ? `<button class="b pri" data-add="${g.pos}">${esc(t("Add the missing pages"))}</button>` : `<button class="b pri" data-rt="${g.pos}">${esc(t("Retake"))}</button>`}<button class="b" data-ok="${g.scan}">${esc(t("It is fine"))}</button></div></div>`).join("")}
    ${all.length > 1 ? `<div class="hint">${esc(t("{n} more findings in the check", { n: all.length - 1 }))}</div>` : ""}</div>` : "");
  box.querySelectorAll("[data-big]").forEach((b) => (b.onclick = () => openCapture(Number(b.dataset.big))));
  box.querySelectorAll("[data-rt]").forEach((b) => (b.onclick = () => retake(Number(b.dataset.rt))));
  box.querySelectorAll("[data-add]").forEach((b) => (b.onclick = () => addAfter()));
  box.querySelectorAll("[data-ok]").forEach((b) => (b.onclick = async () => { S.advice = await api(P("advice/scan/dismiss"), "POST", { scan: Number(b.dataset.ok) }); paintAdvice(); }));
}
/** The same kind of finding on three or more captures: say once what to change, instead of repeating it page by page. */
function addAfter() {                          // pages are missing: they are scanned in any order and sorted in by number
  startFill();
}
async function retake(pos) {
  if (S.scan.running) { try { await api("scan/replace", "POST", { position: pos }); toast(t("Lay the page as before - the next capture replaces it"), "ok"); } catch (e) { toast(tsrv(e.message), "bad"); } return; }
  S.place = "replace"; paintScan(); $("#placeN").value = pos; startScan();
}
// said aloud is only what a hand at the book can change at once; everything else (the fold, the order, the light) is seen to by jbs or waits in the check
const SPOKEN = new Set(["blurred_shot", "blurred_part", "hand_in_picture", "object_on_text", "soft_shot"]);
function speakAdvice() {              // only serious findings about the last few pages are announced; the rest stays in the bar and in the log
  const st = (S.info || {}).settings || {};
  const total = (S.info && S.info.pages) || 0, near = (a) => !total || a.pos >= total - 8;       // about the last four captures: the book is still under the hands
  if (muted() || !(st.sound || st.speech) || !S.scan.running) { S.advice.forEach((a) => S.spoken.add(a.id)); return; }
  S.advice.filter((a) => !SPOKEN.has(a.code) || (a.params || {}).focusing).forEach((a) => S.spoken.add(a.id));
  S.advice.filter((a) => a.heavy && !near(a) && !S.spoken.has(a.id)).forEach((a) => S.spoken.add(a.id));      // far back: no start in the middle of the next page
  S.advice.filter((a) => a.heavy && !S.spoken.has(a.id)).slice(0, 1).forEach((a) => {
    S.spoken.add(a.id);
    if ("speechSynthesis" in window) { const u = new SpeechSynthesisUtterance(a.label ? t("Page {n}: please retake", { n: a.label }) : `${t("Position {n}", { n: a.pos })}: ${t("Retake")}`); u.lang = speechLang(); speechSynthesis.speak(u); }
  });
}
poll(refreshAdvice, 4000);
// Audible feedback in the browser: a short beep and/or speech output (settings "sound" and "speech")
function feedback() {
  const st = (S.info && S.info.settings) || {};
  if (muted()) return;
  if (st.sound) tones([[0, 0.09]], 880, 0.08);
  if (st.speech && "speechSynthesis" in window) { const u = new SpeechSynthesisUtterance(t("Position {n}", { n: S.scan.pages })); u.lang = speechLang(); speechSynthesis.speak(u); }
}
/** The stream speaks again: the word that the connection is lost goes. (A running scan is told by the chip beside it, paintActivity.) */
function paintChip() { $("#scanChip").classList.add("hidden"); }
document.addEventListener("keydown", (e) => {
  if (S.monitor && e.key === "Escape") { S.monitor = false; paintMonitor(); return; }
  if (!$("#modal").classList.contains("hidden")) { if (e.key === "Escape") closeModal(); if ((e.key === "m" || e.key === "M") && $("#dEdit")) return void $("#dEdit").click(); if (e.key === "ArrowLeft") $("#dPrev") && $("#dPrev").click(); if (e.key === "ArrowRight") $("#dNext") && $("#dNext").click(); if (!["n", "N", "d", "D", "p", "P", "x", "X", "u", "U", "e", "E", "m", "M", "r", "R", "c", "C", "t", "T", "a", "A"].includes(e.key)) return; }
  const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName);
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === "z" && !typing && S.undo && S.undo.length) {
    e.preventDefault(); const u = S.undo.pop(); u.fn(); toast(t("Undone: {what}", { what: u.msg }), "ok"); return;
  }
  const modalOpen = !$("#modal").classList.contains("hidden");
  if (!typing && !modalOpen && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "f" || e.key === "F")) { e.preventDefault(); toggleFullscreen(); return; }
  if (!typing && !modalOpen && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "l" || e.key === "L") && S.view !== "scan") { document.body.classList.toggle("calm"); toast(document.body.classList.contains("calm") ? t("Calm view: press L to bring the bars back") : t("Bars shown"), "ok"); return; }
  if (!typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
    if (modalOpen) {                                   // in the page window: letters choose the picture (like loupe, compare ...)
      const km = { e: "page", r: "raw", c: "compare", t: "text", a: "analysis" }[e.key.toLowerCase()];
      const b = km && document.querySelector(`#dSeg [data-k="${km}"]`);
      if (b) { e.preventDefault(); b.click(); return; }
    } else if (S.view === "pages" && $("#pgrid")) {      // in the grid: arrows move, Enter opens
      const cards = [...document.querySelectorAll("#pgrid .pg")];
      if (cards.length && ["ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp", "Home", "End", "Enter"].includes(e.key)) {
        e.preventDefault();
        let i = cards.findIndex((c) => c.classList.contains("kf"));
        if (e.key === "Enter") { if (i >= 0) cards[i].click(); return; }
        const cols = Math.max(1, cards.filter((c) => c.offsetTop === cards[0].offsetTop).length);
        const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: cols, ArrowUp: -cols }[e.key];
        i = e.key === "Home" ? 0 : e.key === "End" ? cards.length - 1 : i < 0 ? 0 : Math.max(0, Math.min(cards.length - 1, i + step));
        cards.forEach((c) => c.classList.remove("kf")); cards[i].classList.add("kf"); cards[i].scrollIntoView({ block: "nearest" });
        return;
      }
    }
  }
  if (!typing && (S.view === "issues" || !$("#modal").classList.contains("hidden")) && !e.ctrlKey && !e.metaKey && (e.key === "n" || e.key === "N")) { e.preventDefault(); nextProblem(e.shiftKey ? -1 : 1); return; }
  if (!typing && S.cur && !$("#modal").classList.contains("hidden") && !e.ctrlKey && !e.metaKey && ["p", "P", "x", "X", "u", "U"].includes(e.key) && S.view === "pages") { e.preventDefault(); markPage(S.cur, { p: "keep", x: "retake", u: "none" }[e.key.toLowerCase()]); return; }
  if (!typing && S.cur && !$("#modal").classList.contains("hidden") && (e.key === "d" || e.key === "D") && !e.ctrlKey && !e.metaKey) { const here = S.issues.filter((i) => i.pos === S.cur.pos); if (here.length) { markDone(here); toast(t("Marked as done"), "ok"); badge(); nextProblem(1); } return; }
  if (S.view !== "scan" || typing || modalOpen || e.ctrlKey || e.metaKey || e.altKey) return;
  // page-turner pedals and presenter remotes type PgDn, PgUp or Enter: capture and "once more" without touching the keyboard
  if (isKey("shot", e) || (e.key === "Enter" && document.activeElement === document.body)) { e.preventDefault(); if (!e.repeat) takeShot(); return; }
  if (isKey("again", e) || e.key === "r" || e.key === "R") { e.preventDefault(); if (!e.repeat && S.scan.running && (S.scan.last_keys || []).length) api("scan/retake", "POST"); return; }
  if (e.code === "Space") { e.preventDefault(); if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); if (!e.repeat) takeShot(); return; }
  if (e.key === "s" || e.key === "S") { e.preventDefault(); if (!e.repeat) (S.scan.running ? $("#bStop") : $("#bStart")).click(); return; }
  if (!S.scan.running) return;
  else if ((e.key === "d" || e.key === "D") && S.info && S.info.settings.bulk_documents) { e.preventDefault(); if (!e.repeat) finishDocument(); }
  else if (e.key === "p" || e.key === "P") api(S.scan.paused ? "scan/resume" : "scan/pause", "POST");
  else if (e.key === "u" || e.key === "U") api("scan/undo", "POST");
});

/** One sound output for the whole page. A new one for every beep (as before) was never given back: after some hundred captures or a break the browser stayed silent. */
const SOUND = { ctx: null, at: -1, told: false };
function soundOut() {
  const a = SOUND.ctx;
  if (!a || a.state === "closed" || (a.state === "running" && SOUND.at >= 0 && a.currentTime === SOUND.at && performance.now() - SOUND.asked > 1000)) {      // (its clock stands still: the loudspeaker was changed or the computer slept)
    if (a && a.state !== "closed") a.close().catch(() => {});
    SOUND.ctx = new (window.AudioContext || window.webkitAudioContext)(); SOUND.at = -1;
  }
  return SOUND.ctx;
}
/** The last capture stayed silent: said in the scan view for as long as that is so, for whoever turns pages by ear. */
function soundGone(on) {
  SOUND.gone = on; let n = $("#sndGone"); if (!on) { if (n) n.remove(); return; }
  if (!n) { n = el('<div id="sndGone" role="alert"></div>'); document.body.append(n); }
  n.textContent = t("The browser keeps the sound silent. Click once anywhere on this page.");
}
/** Plays tones [[start, length], ...]; wakes the output first, and says so once when the browser keeps it silent. */
async function tones(list, hz, loud) {
  try {
    let a = soundOut();
    for (let i = 0; i < 2 && a.state !== "running"; i++) {
      if (i) { a.close().catch(() => {}); SOUND.ctx = null; a = soundOut(); }
      await Promise.race([a.resume().catch(() => {}), new Promise((r) => setTimeout(r, i ? 1500 : 700))]);       // (a wireless loudspeaker or a busy computer takes its time)
    }
    if (a.state !== "running") { if (!SOUND.told) { SOUND.told = true; toast(t("The browser keeps the sound silent. Click once anywhere on this page."), "warn"); } soundGone(true); return; }
    SOUND.told = false; soundGone(false); SOUND.at = a.currentTime; SOUND.asked = performance.now();
    for (const [at, len] of list) {
      const o = a.createOscillator(), g = a.createGain(); o.frequency.value = hz; g.gain.value = loud;
      o.connect(g).connect(a.destination); o.start(a.currentTime + at); o.stop(a.currentTime + at + len);
    }
  } catch { /* no sound output on this computer */ }
}
for (const ev of ["pointerdown", "keydown"]) document.addEventListener(ev, () => {        // a click or a key is what lets a browser make sounds (again)
  if (!SOUND.ctx && S.view !== "scan") return;
  try { const a = soundOut(); if (a.state !== "running") a.resume().then(() => soundGone(a.state !== "running" && SOUND.gone), () => {}); else soundGone(false); } catch { /* none */ }
}, true);
/** Three short low tones: unlike every other sound of the program. */
function warnSound() { tones([[0, 0.14], [0.22, 0.14], [0.44, 0.14]], 330, 0.18); }
