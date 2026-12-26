/* Small helpers for narrow screens and the keyboard.
   - Tables with a header row read as cards on a narrow screen (CSS at the end of style.css): every cell gets the label of its column.
   - Clickable cards (project cards, covers, the page grid) can be reached with Tab and opened with Enter or Space; in the page grid
     only one page is a Tab stop and the arrow keys move between pages (a book may have hundreds). */
function cardTables(root) {
  (root.querySelectorAll ? root.querySelectorAll("table:not(.cardable):not(.keys)") : []).forEach((tb) => {
    const rows = [...tb.rows]; if (rows.length < 2) return;
    const heads = [...rows[0].cells]; if (!heads.length || !heads.every((c) => c.tagName === "TH")) return;
    const labels = heads.map((c) => c.textContent.trim());
    rows[0].classList.add("hd");
    rows.slice(1).forEach((r) => [...r.cells].forEach((c, i) => c.setAttribute("data-label", labels[i] || "")));
    tb.classList.add("cardable");
  });
}
function keyable(root) {
  if (!root.querySelectorAll) return;
  const within = (sel) => [...(root.matches && root.matches(sel) ? [root] : []), ...root.querySelectorAll(sel)];
  within(".pcard:not([tabindex]), figure.book:not([tabindex])").forEach((e) => { e.tabIndex = 0; e.setAttribute("role", "button"); });
  within(".pg:not([role])").forEach((e) => {
    e.setAttribute("role", "button");
    e.tabIndex = e.parentElement && e.parentElement.querySelector('.pg[tabindex="0"]') ? -1 : 0;
  });
}
document.addEventListener("keydown", (e) => {
  const x = e.target; if (!(x instanceof Element) || e.ctrlKey || e.metaKey || e.altKey) return;
  if ((e.key === "Enter" || e.key === " ") && x.matches('[role=button]:not(button):not(a):not(input)')) { e.preventDefault(); x.click(); return; }
  if (!x.matches(".pg") || !e.key.startsWith("Arrow") && e.key !== "Home" && e.key !== "End") return;
  const all = [...x.parentElement.querySelectorAll(".pg")], i = all.indexOf(x);
  const cols = all.filter((g) => g.offsetTop === all[0].offsetTop).length || 1;
  const to = { ArrowLeft: i - 1, ArrowRight: i + 1, ArrowUp: i - cols, ArrowDown: i + cols, Home: 0, End: all.length - 1 }[e.key];
  if (to == null || !all[to]) return;
  e.preventDefault(); x.tabIndex = -1; all[to].tabIndex = 0; all[to].focus(); all[to].scrollIntoView({ block: "nearest" });
});
(() => {
  let queued = new Set(), timer = 0;
  new MutationObserver((list) => {
    list.forEach((m) => m.addedNodes.forEach((n) => { if (n.nodeType === 1) queued.add(n); }));
    if (!timer) timer = requestAnimationFrame(() => { timer = 0; const q = queued; queued = new Set(); q.forEach((n) => { cardTables(n); keyable(n); }); });
  }).observe(document.documentElement, { childList: true, subtree: true });
  cardTables(document); keyable(document);
})();
document.getElementById("skip")?.addEventListener("click", (e) => { e.preventDefault(); document.getElementById("main").focus({ preventScroll: false }); });
