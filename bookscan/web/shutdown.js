"use strict";
// Closing jbs from the menu: one question, then a bar that follows what is being closed.

const CLOSE_STEP = () => ({ scan: t("Ending the scan"), jobs: t("Stopping running tasks"), background: t("Finishing the background work"), camera: t("Letting the camera go"), server: t("Closing") });

async function askShutdown() {
  const now = await api("shutdown").catch(() => ({}));
  openModal(`<h2 style="margin-top:0">${esc(t("Really shut down jbs?"))}</h2>
    <p>${esc(now.scan ? t("A scan is running: it is ended first, nothing that was captured is lost.") : now.job ? t("A task is running: it is stopped; what is finished is kept for the next start.") : t("Everything is closed properly, as with Ctrl+C in the terminal."))}</p>
    <div class="row"><button class="b bad" id="sdYes">${esc(t("Shut down"))} <kbd>Enter</kbd></button><button class="b" id="sdNo">${esc(t("Keep running"))} <kbd>Esc</kbd></button></div>`);
  $("#sdNo").onclick = closeModal;
  $("#sdYes").onclick = shutDown;
  $("#sdYes").focus();                                    // Enter confirms, Esc keeps it running: no mouse needed
}

const WIKI = "https://github.com/Punshnut/jansbookscanner/wiki/";
const WIKI_PAGES = () => [["Quickstart", t("Quickstart")], ["Install", t("Installing and updating")], ["Web-UI", t("Web UI")], ["Scanning", t("Scanning")], ["Export", t("Export")], ["Checks", t("Checks and repair")],
  ["Settings", t("Settings")], ["Tips", t("Tips")], ["Privacy", t("Privacy")], ["Progress-And-Colours", t("Progress bars and colours")]];
/** The closing screen: the logo in the corner at the left, a help symbol in the corner at the right (what to do to start jbs again, and the documentation), the card in the
 * middle, and the footer of the page (name, version, licence, links) in the background below, as everywhere else. */
function closingCover(title, bar, hint) {
  document.body.classList.add("closing-on");
  const cover = el(`<div class="closing" role="alertdialog" aria-live="polite"><div class="endtop"><div class="brand" title="jansbookscanner"><div><svg class="wm wm-brand" role="img" aria-label="jbs"><use href="#wm-jbs"/></svg></div></div>
    <button type="button" class="endhelpbtn" id="endHelp" aria-label="${esc(t("Help"))}" aria-expanded="false" title="${esc(t("Help"))}">?</button></div>
    <div class="card"><div class="big" id="sdTitle">${esc(title)}</div><div class="bar"><i id="sdBar" style="width:${bar}%"></i></div><div class="hint" id="sdStep">${esc(hint)}</div></div></div>`);
  document.body.append(cover);
  const panel = el(`<div class="endhelp hidden" role="dialog" aria-label="${esc(t("Help"))}"><b>${esc(t("Start jbs again"))}</b>
    <p>${esc(t("In the terminal, in the folder of the program:"))}</p><pre>./jbs</pre><div class="hint">${esc(t("(Windows: jbs.cmd)"))}</div>
    <p>${esc(t("Or double-click the app you downloaded for your platform and use: the macOS app, the Windows program or the Linux AppImage."))}</p>
    <p>${esc(t("Then open this address in the browser:"))} <a href="${esc(location.origin)}/">${esc(location.origin)}/</a></p>
    <b>${esc(t("Documentation (wiki)"))}</b>
    <div class="endwiki">${WIKI_PAGES().map(([page, label]) => `<a href="${WIKI}${page}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`).join("")}<a href="${WIKI}Home" target="_blank" rel="noopener noreferrer">${esc(t("All wiki pages"))}</a></div></div>`);
  cover.append(panel);
  $("#endHelp").onclick = () => { const open = panel.classList.toggle("hidden") === false; $("#endHelp").setAttribute("aria-expanded", open); };
  cover.addEventListener("click", (e) => { if (!e.target.closest(".endhelp, .endhelpbtn")) { panel.classList.add("hidden"); $("#endHelp").setAttribute("aria-expanded", "false"); } });
  return cover;
}

/** Closing can also start in the terminal (Ctrl+C, kill): the same screen then appears by itself. */
let closingShown = false;
async function shutDown(fromTerminal = false) {
  if (closingShown) return;
  closingShown = true;
  closeModal(); stopPreview();
  const cover = closingCover(t("Shutting down"), 6, "");
  let at = -1;
  /** The bar glides: at once to what is done, then on slowly towards the end of the step that runs, so that it never stands still and never jumps. */
  const show = (pct, text, next = pct) => {
    if (pct !== at) {
      at = pct;
      const bar = $("#sdBar"), slow = next > pct;
      bar.style.setProperty("--glide", slow ? "4s" : ".6s");
      bar.style.width = (slow ? pct + 0.85 * (next - pct) : pct) + "%";
    }
    $("#sdStep").textContent = text;
  };
  const done = () => {
    endExtras(cover.querySelector(".card"));
    show(100, t("You can close the browser now. The terminal may need a few more seconds."));
    $("#sdTitle").textContent = t("jbs is shutting down");
    if (window.liveEvents) window.liveEvents.close();               // no "connection lost": it was wanted
  };
  let state = fromTerminal === true ? await fetch("/api/shutdown").then((r) => r.json()).catch(() => null) : await api("shutdown", "POST", {}).catch(() => null);
  if (!state) { closingShown = false; return cover.remove(); }
  while (state) {
    const part = 100 / Math.max(1, state.total);
    show(Math.max(6, Math.round(part * state.done)), (CLOSE_STEP()[state.step] || state.step) + " …", Math.min(96, part * (state.done + 1)));
    if (state.done >= state.total) break;
    await new Promise((r) => setTimeout(r, 300));
    state = await fetch("/api/shutdown").then((r) => r.json()).catch(() => null);      // gone: closed
  }
  done();
}

// On the closing screen:  "Back to jbs", shown only while a jbs answers at this address again.
function endExtras(card) {
  if (!card || card.querySelector(".endback")) return;                  // (the links are in the footer of the page, in the background)
  const back = el(`<div class="endback hidden"><a class="b" href="/">${esc(t("Back to jbs"))}</a><div class="hint">${esc(t("jbs is running again at this address."))}</div></div>`);
  card.append(back);
  let wasDown = false;                                            // only after it was really gone: a closing jbs still answers for a moment
  poll(async () => {
    const ok = await fetch("/api/shutdown", { cache: "no-store" }).then((r) => r.ok).catch(() => false);
    if (!ok) wasDown = true;
    back.classList.toggle("hidden", !(ok && wasDown));
  }, 1500);
}

let gone = 0;
poll(async () => {
  if (closingShown || (window.liveEvents && Date.now() - (S.eventAt || 0) < 2000)) return;          // the event stream says it too: ask only when that is silent
  const st = await fetch("/api/shutdown", { cache: "no-store" }).then((r) => r.json()).catch(() => null);
  if (st && st.closing) return void shutDown(true);
  gone = st ? 0 : gone + 1;
  if (gone === 3 && !closingShown) {                              // closed in the terminal faster than the poll could see: the same end screen
    closingShown = true; stopPreview();
    if (window.liveEvents) window.liveEvents.close();
    closingCover(t("jbs is shutting down"), 100, t("You can close the browser now. The terminal may need a few more seconds."));
    endExtras(document.querySelector(".closing .card"));
  }
}, 700);

document.addEventListener("keydown", (e) => {
  if (e.key !== "q" && e.key !== "Q") return;
  if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || !$("#modal").classList.contains("hidden")) return;
  if (["INPUT", "SELECT", "TEXTAREA"].includes((document.activeElement || {}).tagName)) return;
  e.preventDefault(); askShutdown();
});
