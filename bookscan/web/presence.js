"use strict";
// jbs as the window in front: the screen stays on while scanning, the tab title and the icon in the dock carry the page count.
/** Start a CSS animation again, also when the class is still there from the last time. */
function restart(node, cls) {
  if (!node) return;
  node.classList.remove(cls); void node.offsetWidth; node.classList.add(cls);
  const done = (e) => { if (e.target !== node) return; node.classList.remove(cls); node.removeEventListener("animationend", done); };       // (the end of an animation inside of it counts for nothing)
  node.addEventListener("animationend", done);
}
function toggleFullscreen() {
  const p = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
  if (p) p.catch(() => {});
}
let wake = null, waking = false;
/** Called with every repaint of the scan state; cheap when nothing changed. */
function paintPresence() {
  const s = S.scan, run = !!s.running;
  const title = run ? `${s.pages} · jbs` : "jansbookscanner";
  if (document.title !== title) {
    document.title = title;
    if (navigator.setAppBadge) (run && s.pages ? navigator.setAppBadge(s.pages) : navigator.clearAppBadge()).catch(() => {});
  }
  keepAwake();
}
/** The hands are on the book, not on the mouse: without this the screen goes dark in the middle of a chapter. */
async function keepAwake() {
  const want = !!S.scan.running && !document.hidden;
  if (!navigator.wakeLock || waking || want === !!wake) return;
  waking = true;
  try {
    if (want) { wake = await navigator.wakeLock.request("screen"); wake.addEventListener("release", () => (wake = null)); }
    else { await wake.release(); wake = null; }
  } catch {} finally { waking = false; }
}
document.addEventListener("visibilitychange", keepAwake);
