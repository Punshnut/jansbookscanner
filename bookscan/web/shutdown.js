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

/** Closing can also start in the terminal (Ctrl+C, kill): the same screen then appears by itself. */
let closingShown = false;
async function shutDown(fromTerminal = false) {
  if (closingShown) return;
  closingShown = true;
  closeModal(); stopPreview();
  const cover = el(`<div class="closing" role="alertdialog" aria-live="polite"><div class="card"><div class="big" id="sdTitle">${esc(t("Shutting down"))}</div>
    <div class="bar"><i id="sdBar"></i></div><div class="hint" id="sdStep"></div></div></div>`);
  document.body.append(cover);
  const show = (pct, text) => { $("#sdBar").style.width = pct + "%"; $("#sdStep").textContent = text; };
  const done = () => {
    endExtras(cover.querySelector(".card"));
    show(100, t("You can close the browser now. The terminal may need a few more seconds."));
    $("#sdTitle").textContent = t("jbs is shutting down");
    if (window.liveEvents) window.liveEvents.close();               // no "connection lost": it was wanted
  };
  let state = fromTerminal === true ? await fetch("/api/shutdown").then((r) => r.json()).catch(() => null) : await api("shutdown", "POST", {}).catch(() => null);
  if (!state) { closingShown = false; return cover.remove(); }
  while (state) {
    show(Math.max(6, Math.round((100 * state.done) / Math.max(1, state.total))), (CLOSE_STEP()[state.step] || state.step) + " …");
    if (state.done >= state.total) break;
    await new Promise((r) => setTimeout(r, 300));
    state = await fetch("/api/shutdown").then((r) => r.json()).catch(() => null);      // gone: closed
  }
  done();
}

// On the closing screen: the links of the footer, and "Back to jbs", shown only while a jbs answers at this address again.
function endExtras(card) {
  if (!card || card.querySelector(".endlinks")) return;
  const links = [...document.querySelectorAll("#links a[href^='http']")].map((a) => `<a href="${esc(a.href)}" target="_blank" rel="noopener noreferrer">${esc(a.textContent)}</a>`).join("");
  card.append(el(`<div class="endlinks">${links}</div>`));
  const back = el(`<div class="endback hidden"><a class="b" href="/">${esc(t("Back to jbs"))}</a><div class="hint">${esc(t("jbs is running again at this address."))}</div></div>`);
  card.append(back);
  let wasDown = false;                                            // only after it was really gone: a closing jbs still answers for a moment
  setInterval(async () => {
    const ok = await fetch("/api/health", { cache: "no-store" }).then((r) => r.ok).catch(() => false);
    if (!ok) wasDown = true;
    back.classList.toggle("hidden", !(ok && wasDown));
  }, 1500);
}

let gone = 0;
setInterval(async () => {
  if (closingShown) return;
  const st = await fetch("/api/shutdown", { cache: "no-store" }).then((r) => r.json()).catch(() => null);
  if (st && st.closing) return void shutDown(true);
  gone = st ? 0 : gone + 1;
  if (gone === 3 && !closingShown) {                              // closed in the terminal faster than the poll could see: the same end screen
    closingShown = true; stopPreview();
    if (window.liveEvents) window.liveEvents.close();
    document.body.append(el(`<div class="closing" role="alertdialog"><div class="card"><div class="big">${esc(t("jbs is shutting down"))}</div>
      <div class="bar"><i style="width:100%"></i></div><div class="hint">${esc(t("You can close the browser now. The terminal may need a few more seconds."))}</div></div></div>`));
    endExtras(document.querySelector(".closing .card"));
  }
}, 700);

document.addEventListener("keydown", (e) => {
  if (e.key !== "q" && e.key !== "Q") return;
  if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || !$("#modal").classList.contains("hidden")) return;
  if (["INPUT", "SELECT", "TEXTAREA"].includes((document.activeElement || {}).tagName)) return;
  e.preventDefault(); askShutdown();
});
