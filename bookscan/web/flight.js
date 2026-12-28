"use strict";
// FLIGHT RECORDER (temporary, see core/flight.py): reports clicks, view changes, messages and script errors to the server.
(function () {
  const send = (what, data) => fetch("/api/flight", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ what, view: S.view, ...data }), keepalive: true }).catch(() => {});
  window.addEventListener("error", (e) => send("js_error", { message: String(e.message), at: `${e.filename}:${e.lineno}` }));
  window.addEventListener("unhandledrejection", (e) => send("js_rejection", { message: String((e.reason && e.reason.stack) || e.reason).slice(0, 2000) }));
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button, a, .pg"); if (!b) return;
    send("click", { target: (b.id || b.dataset.v || b.textContent || "").trim().slice(0, 60) });
  }, true);
  document.addEventListener("keydown", (e) => { if (!["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) send("key", { key: e.key }); }, true);
  const show = window.toast;
  window.toast = function (msg, kind, ...more) { send("message", { message: String(msg).slice(0, 300), level: kind || "" }); return show(msg, kind, ...more); };
})();
