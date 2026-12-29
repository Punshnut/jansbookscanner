"use strict";
// FLIGHT RECORDER (temporary, see core/flight.py): how the interface is used and where it is slow. Clicks, views with the time until they stand, windows,
// clicks that do nothing, answers that take long, moments in which the page does not react, messages and script errors. What is typed is never noted.
(function () {
  const ask = window.fetch.bind(window), now = () => performance.now(), r0 = (n) => Math.round(n);
  const send = (what, data) => ask("/api/flight", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ what, view: S.view, ...data }), keepalive: true }).catch(() => {});
  window.addEventListener("error", (e) => send("js_error", { message: String(e.message), at: `${e.filename}:${e.lineno}` }));
  window.addEventListener("unhandledrejection", (e) => send("js_rejection", { message: String((e.reason && e.reason.stack) || e.reason).slice(0, 2000) }));

  // ---- what is on the way right now (answers of the program, not the pictures)
  const way = { n: 0, asked: 0, last: now(), slow: ["", 0] };
  window.fetch = function (url, ...more) {
    const t0 = now(), path = String(url).split("?")[0]; way.n++; way.asked++;
    return ask(url, ...more).finally(() => { way.n--; way.last = now(); const ms = now() - t0; if (ms > way.slow[1]) way.slow = [path, ms]; });
  };
  const moved = { at: 0 };
  new MutationObserver(() => (moved.at = now())).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "open", "hidden"] });

  // ---- a view: how long until something shows, and until nothing changes any more
  let turn = 0;
  function watch(what, from, to, t0) {
    const mine = ++turn, box = document.querySelector("#v-" + to), n0 = way.asked; way.slow = ["", 0];
    let first = 0, last = 0;
    let used = 0; const use = () => { used = used || now(); }; ["pointerdown", "keydown"].forEach((n) => addEventListener(n, use, true));      // from the first click or key on, what changes is the person's doing
    const mo = new MutationObserver(() => { if (used) return; last = now(); first = first || last; }); if (box) mo.observe(box, { childList: true, subtree: true });
    const done = (left) => { mo.disconnect(); ["pointerdown", "keydown"].forEach((n) => removeEventListener(n, use, true)); clearInterval(tick); send(what, { ...(mine === 1 ? { page_ms: r0(last) } : {}), from: from || "", to, first_ms: r0((first || now()) - t0), ready_ms: r0(Math.max(last || t0, t0) - t0), answers: way.asked - n0, slowest: way.slow[0], slowest_ms: r0(way.slow[1]), nodes: box ? box.querySelectorAll("*").length : 0, pictures: box ? box.querySelectorAll("img").length : 0, left: left ? 1 : 0 }); };
    const tick = setInterval(() => { const t = now(); if (mine !== turn) return done(true); if (used) return done(false); if (t - t0 > 20000 || (first && !way.n && t - last > 400 && t - way.last > 400)) done(false); }, 100);
  }
  const go0 = window.go;
  window.go = function (v) { const from = S.view, t0 = now(); watch("view", from, v, t0); const out = go0.apply(this, arguments); const ms = now() - t0; if (ms > 60) send("blocked", { by: "go " + v, ms: r0(ms) }); return out; };
  window.addEventListener("load", () => setTimeout(() => {
    const n = performance.getEntriesByType("navigation")[0] || {}, paint = performance.getEntriesByName("first-contentful-paint")[0], res = performance.getEntriesByType("resource");
    send("loaded", { how: n.type || "", html_ms: r0(n.responseEnd || 0), dom_ms: r0(n.domContentLoadedEventEnd || 0), load_ms: r0(n.loadEventEnd || 0), paint_ms: r0(paint ? paint.startTime : 0), files: res.length,
      kb: r0(res.reduce((s, e) => s + (e.transferSize || 0), 0) / 1024), window: `${innerWidth}x${innerHeight}@${devicePixelRatio}`, browser: navigator.userAgent, tabs: typeof TABS !== "undefined" ? TABS.list.length : 0 });
  }, 0));

  // ---- the page does not react, or an answer keeps somebody waiting
  const see = (type, more, fn) => { try { new PerformanceObserver((l) => l.getEntries().forEach(fn)).observe({ type, buffered: true, ...more }); } catch { /* this browser does not tell */ } };
  see("longtask", {}, (e) => { if (e.duration > 120) send("blocked", { by: "script", ms: r0(e.duration), at: r0(e.startTime) }); });
  let felt = 0;
  see("event", { durationThreshold: 200 }, (e) => { if (e.interactionId && now() - felt > 300) { felt = now(); send("sluggish", { on: e.name, ms: r0(e.duration), target: name(e.target) }); } });
  see("resource", {}, (e) => { if (e.duration > 700 && !/\/api\/(events|camera|flight)/.test(e.name)) send("slow_answer", { path: e.name.replace(location.origin, "").slice(0, 160), ms: r0(e.duration), waited_ms: r0(Math.max(0, e.requestStart - e.startTime)) }); });
  let shift = 0; see("layout-shift", {}, (e) => { if (!e.hadRecentInput) shift += e.value; });
  setInterval(() => { if (shift > 0.05) send("jumped", { amount: +shift.toFixed(3) }); shift = 0; }, 5000);

  // ---- the hand
  const name = (b) => (b && b.closest ? ((b = b.closest("button, a, summary, label, select, input, .pg, [data-k]") || b), (b.id || b.dataset.v || b.getAttribute("aria-label") || (/^(INPUT|TEXTAREA)$/.test(b.tagName) ? b.type : b.textContent) || b.tagName || "").trim().replace(/\s+/g, " ").slice(0, 60)) : "");
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button, a, summary, label, select, input, .pg"), t0 = now(), asked = way.asked;
    if (b) send("click", { target: name(b), x: e.clientX, y: e.clientY });
    if (!b || b.matches("button, a")) setTimeout(() => { if (moved.at < t0 && way.asked === asked && !getSelection().toString()) send("nothing_happened", { target: name(e.target), on: e.target.className && String(e.target.className.baseVal ?? e.target.className).slice(0, 40), x: e.clientX, y: e.clientY }); }, 900);
  }, true);
  document.addEventListener("change", (e) => { if (e.target.matches && e.target.matches("select, input[type=checkbox], input[type=radio], input[type=range]")) send("set", { target: name(e.target), value: e.target.type === "checkbox" ? String(e.target.checked) : String(e.target.value).slice(0, 40) }); }, true);
  document.addEventListener("keydown", (e) => { if (!e.repeat && !["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) send("key", { key: e.key }); }, true);
  document.addEventListener("visibilitychange", () => send(document.hidden ? "away" : "back", {}));
  let deep = {}, stop = 0;
  document.addEventListener("scroll", (e) => { const x = e.target === document ? document.scrollingElement : e.target; if (!x || !x.scrollHeight) return; deep = { in: x.id || String(x.className).slice(0, 30) || "page", to: r0((100 * (x.scrollTop + x.clientHeight)) / x.scrollHeight) }; clearTimeout(stop); stop = setTimeout(() => send("scrolled", deep), 800); }, { capture: true, passive: true });
  const open0 = window.openModal, shut0 = window.closeModal; let since = 0;
  window.openModal = function (html) { const out = open0.apply(this, arguments); since = now(); const h = document.querySelector("#modalBody h2"); send("window", { title: h ? h.textContent.trim().slice(0, 80) : "" }); return out; };
  window.closeModal = function () { if (since) send("window_shut", { after_ms: r0(now() - since) }); since = 0; return shut0.apply(this, arguments); };
  const show = window.toast;
  window.toast = function (msg, kind, ...more) { send("message", { message: String(msg).slice(0, 300), level: kind || "" }); return show(msg, kind, ...more); };
})();
