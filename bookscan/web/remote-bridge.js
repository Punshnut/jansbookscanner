"use strict";
// The link between this page and the jbs Companion on the phone: the page tells the program what it shows (view, language, the page being read, the calm of the book,
// the work in progress) and takes the requests of the phone for the view that is open (turn a page, zoom, scroll). Only a few harmless actions exist,
// and the program refuses them in any other view. While the remote is off the page asks only now and then.

const BRIDGE = { after: 0, on: false, timer: 0, id: Math.random().toString(36).slice(2, 10), touched: Date.now() };
// several jbs pages may be open at once (tabs, the reading window): each says whether it is visible and when it was last used, and the program lets the phone follow the one in use
for (const ev of ["pointerdown", "keydown", "wheel", "touchstart", "scroll", "focus"]) addEventListener(ev, () => { BRIDGE.touched = Date.now(); }, { capture: true, passive: true });

function bridgeContext() {
  const ctx = { page: BRIDGE.id, visible: !document.hidden, focus: document.hasFocus(), idle: (Date.now() - BRIDGE.touched) / 1000, view: S.view || "", lang: typeof LANG === "string" ? LANG : "en", project: S.project || "" };
  if (S.view === "read" && typeof READ !== "undefined" && READ.pages.length) {
    const pg = READ.pages[READ.at] || {};
    ctx.reader = { at: READ.at, total: READ.pages.length, label: pg.label || "", single: !!READ.single, loupe: typeof LOUPE !== "undefined" && !!LOUPE.on };
  }
  if (S.view === "scan") {
    const st = (S.info && S.info.settings) || {}, run = !!(S.scan && S.scan.running), m = run ? S.scan.motion || 0 : S.previewMotion;
    if (m != null) {
      const on = Number(st.motion_on) || 6, off = Number(st.motion_off) || 1.8, L_ = run ? S.scan.light : S.previewLight;
      ctx.calm = { m, on, off, level: L_ ? L_.level : "", text: L_ ? tsrv(L_.text) : "" };
    }
  }
  const job = (S.jobs || []).find((j) => j.state === "running");
  if (job) ctx.job = { kind: job.kind, project: job.project, pct: job.total ? (100 * job.done) / job.total : Math.min(100, (job.overall || 0)) };
  return ctx;
}
const bridgeDo = {
  read: {
    page_next: () => turn(1), page_prev: () => turn(-1),
    page_next10: () => { READ.at = Math.min(READ.pages.length - 1, READ.at + 10); paintRead(); },
    page_prev10: () => { READ.at = Math.max(0, READ.at - 10); paintRead(); },
    page_first: () => { READ.at = 0; paintRead(); }, page_last: () => { READ.at = READ.pages.length - 1; paintRead(); },
    loupe: () => toggleLoupe(), single: () => { const b = $("#rView"); if (b) b.click(); },
  },
  pages: {
    scroll_up: () => scrollBy({ top: -innerHeight * 0.8, behavior: "smooth" }), scroll_down: () => scrollBy({ top: innerHeight * 0.8, behavior: "smooth" }),
    scroll_top: () => scrollTo({ top: 0, behavior: "smooth" }), scroll_end: () => scrollTo({ top: document.documentElement.scrollHeight, behavior: "smooth" }),
    raw_toggle: () => { const b = document.querySelector("#imgSeg button:not(.on)"); if (b) b.click(); },
    size_cycle: () => { const bs = [...document.querySelectorAll("#sizeSeg button")], i = bs.findIndex((b) => b.classList.contains("on")); if (bs.length) bs[(i + 1) % bs.length].click(); },
  },
};
async function bridgeTick() {
  clearTimeout(BRIDGE.timer);
  let r = null;
  try { r = await api("remote", "POST", { action: "sync", context: bridgeContext(), after: BRIDGE.after }); } catch { /* the program is gone or busy: try again */ }
  BRIDGE.on = !!(r && r.on);
  if (r) {
    if (r.last < BRIDGE.after) BRIDGE.after = 0;                                  // the program was restarted
    for (const c of r.cmds || []) {
      BRIDGE.after = Math.max(BRIDGE.after, c.id);
      const f = (bridgeDo[S.view] || {})[c.action];
      try { if (f) f(); } catch { /* the view changed under the request */ }
    }
  }
  BRIDGE.timer = setTimeout(bridgeTick, BRIDGE.on ? 700 : 2500);
}
bridgeTick();
