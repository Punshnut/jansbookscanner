"use strict";
// Where books are stored (card in the projects view), moving a book, and the guided first start.

async function paintPlaces(box) {
  const list = await api("places").catch(() => null); if (!list || !box.isConnected) return;
  const note = { "not connected": t("not connected"), "not writable": t("not writable"), "network drive": t("network drive - the database is safer on a local disk"), "FAT disk": t("FAT disk - files over 4 GB do not fit") };
  setHtml(box, `<b>${esc(t("Where books are stored"))}</b>
    ${list.map((f) => `<div class="row place"><input type="radio" name="plDef" value="${esc(f.path)}" ${f.default ? "checked" : ""} title="${esc(t("New books go here"))}">
      <code>${esc(f.path)}</code><span class="hint">${esc(t("{n} books", { n: f.projects }))}${f.free_gb != null ? " · " + esc(t("{g} GB free", { g: f.free_gb })) : ""}</span>
      ${f.warn ? `<span class="chip hl warn">${esc(note[f.warn] || f.warn)}</span>` : ""}<span class="sp"></span>${f.main ? "" : `<button class="b" data-rm="${esc(f.path)}">${esc(t("Take off the list"))}</button>`}</div>`).join("")}
    <div class="row" style="margin-top:8px"><input id="plAdd" size="40" placeholder="/Volumes/…" aria-label="${esc(t("Folder"))}"><button class="b" id="plAddGo">${esc(t("Add folder"))}</button></div>`);
  const post = async (body) => { await api("places", "POST", body).catch(() => {}); delete box.dataset.html; paintPlaces(box); };
  box.onchange = (e) => { if (e.target.name === "plDef") post({ action: "default", path: e.target.value }); };
  box.onclick = (e) => {
    if (e.target.id === "plAddGo") return post({ action: "add", path: $("#plAdd").value });
    const rm = e.target.closest("[data-rm]"); if (rm) post({ action: "remove", path: rm.dataset.rm });
  };
}
/** Choose the folder a book moves to; the original goes only after every file of the copy was compared. */
async function moveBook(name, from) {
  const list = (await api("places")).filter((f) => f.path !== from && !["not connected", "not writable"].includes(f.warn));
  if (!list.length) return toast(t("Add a second folder first (below: Where books are stored)"), "warn");
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Move “{name}”", { name }))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <p class="hint">${esc(t("The book is copied, every file is compared, and only then the original is deleted."))}</p>
    ${list.map((f) => `<div class="row"><button class="b pri" data-to="${esc(f.path)}">${esc(t("Move here"))}</button><code>${esc(f.path)}</code></div>`).join("")}`);
  $("#modalBody").querySelectorAll("[data-to]").forEach((b) => (b.onclick = async () => {
    await api(`projects/${encodeURIComponent(name)}/jobs`, "POST", { kind: "move", to: b.dataset.to }); closeModal(); toast(t("Started"), "ok");
  }));
}

// ---------------------------------------------------------------- the first start, step by step
async function guidedStart(step = 0, state = {}) {
  const head = (n, title) => `<div class="row"><span class="hint">${n}/3</span><h2 style="margin:0">${esc(title)}</h2><span class="sp"></span><button class="x" id="gdSkip" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>`;
  if (step === 0) {
    const cams = await api("cameras").catch(() => []);
    openModal(`${head(1, t("Which camera looks at the book?"))}<div class="row" style="margin-top:12px"><select id="gdCam">${cams.map((c) => `<option>${esc(c)}</option>`).join("")}</select></div>
      ${cams.length ? "" : `<p class="hint">${esc(t("No camera found: plug the scanner in and open this again."))}</p>`}
      <p class="hint">${esc(t("Put a dark mat under the book and the lamp over it."))}</p><button class="b pri" id="gdNext">${esc(t("Next"))}</button>`);
    $("#gdNext").onclick = () => guidedStart(1, { camera: $("#gdCam").value });
  } else if (step === 1) {
    openModal(`${head(2, t("Name your first book"))}<div class="row" style="margin-top:12px"><label>${esc(t("Title / name"))}<input id="gdName" size="30"></label><button class="b pri" id="gdNext">${esc(t("Create and start"))}</button></div>`);
    $("#gdNext").onclick = async () => {
      const name = $("#gdName").value.trim(); if (!name) return toast(t("Please enter a name"), "bad");
      const r = await api("projects", "POST", { name, title: name, profile: "book" });
      setProject(r.name);
      if (state.camera) await api(P(), "PATCH", { settings: { camera_name: state.camera } });
      await refreshInfo(); guidedStart(2, state);
    };
  } else {
    openModal(`${head(3, t("One test picture"))}<p>${esc(t("Lay the book open under the camera. The test says what to change before the first page."))}</p>
      <div class="row"><button class="b pri" id="gdTest">${esc(t("Test the set-up"))}</button><button class="b" id="gdScan">${esc(t("To scanning"))}</button></div>`);
    $("#gdTest").onclick = () => { closeModal(); go("scan"); setTimeout(testSetup, 300); };
    $("#gdScan").onclick = () => { closeModal(); go("scan"); };
  }
  $("#gdSkip").onclick = () => { localStorage.setItem("guided", "1"); closeModal(); };
}
