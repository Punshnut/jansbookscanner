"use strict";
// Links to other websites: jbs itself works completely offline, so before a connection to the internet is made a small dialog says where it
// goes and waits five seconds (or until "Open now"); "Cancel" stops it. The page always opens in a new tab, so jbs stays open.

const EXTERNAL_WAIT_S = 5;

function isExternalUrl(href) {
  try { const u = new URL(href, location.href); return /^https?:$/.test(u.protocol) && u.host !== location.host ? u : null; } catch { return null; }
}
/** Ask, count down, open in a new tab. */
function openExternal(href) {
  const u = isExternalUrl(href); if (!u) return;
  document.getElementById("extAsk")?.remove();
  let left = EXTERNAL_WAIT_S, timer = 0;
  const box = el(`<div id="extAsk" class="extask" role="alertdialog" aria-modal="true" aria-labelledby="extTitle">
    <div class="card"><h2 id="extTitle">${esc(t("Opening an external page"))}</h2>
      <p>${esc(t("jbs builds an internet connection to {host}. Apart from this, jbs stays completely offline.", { host: u.host }))}</p>
      <p class="hint" id="extCount"></p>
      <p class="hint">${esc(t("The page opens in a new tab; jbs stays open."))} <a id="extLink" href="${esc(u.href)}" target="_blank" rel="noopener noreferrer" data-noask="1">${esc(t("Or click here"))}</a></p>
      <div class="row"><button class="b pri" id="extGo">${esc(t("Open now"))}</button><button class="b" id="extNo">${esc(t("Cancel"))}</button></div></div></div>`);
  const stop = () => { clearInterval(timer); document.removeEventListener("keydown", onKey, true); box.remove(); };
  const go = () => { stop(); window.open(u.href, "_blank", "noopener,noreferrer"); };
  const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); stop(); } };
  const paint = () => { $("#extCount").textContent = t("The page opens in {s} s", { s: left }); };
  document.body.append(box); paint();
  document.addEventListener("keydown", onKey, true);
  $("#extGo").onclick = go; $("#extNo").onclick = stop; $("#extLink").onclick = () => setTimeout(stop, 50);
  $("#extGo").focus();
  timer = setInterval(() => { left -= 1; if (left <= 0) go(); else paint(); }, 1000);
}
document.addEventListener("click", (e) => {
  const a = e.target.closest && e.target.closest("a[href]"); if (!a || a.dataset.noask) return;
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey) return;
  if (!isExternalUrl(a.getAttribute("href"))) return;
  e.preventDefault(); openExternal(a.href);
}, true);
