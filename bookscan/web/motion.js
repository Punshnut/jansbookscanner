"use strict";
// Calm motion that follows the user: the underline of the tabs and the thumb of the segmented buttons slide to the new place instead of jumping,
// and a view comes in from the side it lies on (forward = from the right). Nothing here changes what is on the screen, only how it gets there;
// without JavaScript, or with "reduce motion", the plain marks of style.css stay.

const INKED = "#nav, #subnav, .seg";
/** Measure the active button of a tab row or segmented control and hand its place to CSS (--ix, --iw). The first placement is not animated. */
function placeInk(c) {
  const on = c.querySelector(":scope > button.on, :scope > button[aria-current=page]");
  if (!on || !c.offsetWidth) { c.classList.remove("ink"); return; }
  const first = !c.classList.contains("ink");
  if (first) c.classList.add("ink-still");
  c.style.setProperty("--ix", `${on.offsetLeft}px`);
  c.style.setProperty("--iw", `${on.offsetWidth}px`);
  c.classList.add("ink");
  if (first) { void c.offsetWidth; c.classList.remove("ink-still"); }
}
{
  const pending = new Set();
  const flush = () => { const list = [...pending]; pending.clear(); list.forEach((c) => c.isConnected && placeInk(c)); };
  const ask = (node) => {
    const c = node && node.nodeType === 1 ? node.closest(INKED) || (node.matches && node.matches(INKED) ? node : null) : node && node.parentElement && node.parentElement.closest(INKED);
    if (c) { if (!pending.size) requestAnimationFrame(flush); pending.add(c); }
  };
  new MutationObserver((list) => {
    for (const m of list) {
      if (m.type === "attributes") { if (m.target.tagName === "BUTTON") ask(m.target); }
      else { ask(m.target); m.addedNodes.forEach((n) => { if (n.nodeType === 1) { if (n.matches && n.matches(INKED)) ask(n); else if (n.querySelectorAll) n.querySelectorAll(INKED).forEach(ask); } }); }
    }
  }).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["class", "aria-current"] });
  const all = () => document.querySelectorAll(INKED).forEach(ask);
  window.addEventListener("resize", all);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(all);
  all();
}

/** Which way a view lies from the one that was open: the order of the tabs, left to right. */
const FLOW_ORDER = typeof GROUPS !== "undefined" ? GROUPS.flatMap((g) => g[1]) : [];
function flowTo(from, to) {
  const a = FLOW_ORDER.indexOf(from), b = FLOW_ORDER.indexOf(to);
  document.body.dataset.flow = a < 0 || b < 0 || a === b ? "" : b > a ? "fwd" : "back";
}
