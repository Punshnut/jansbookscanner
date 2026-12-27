"use strict";
// Blacking out for good: first what it means, then the camera pictures with what will be painted, a tick and a typed word.

function finalBurn(pos) {
  openModal(`<div class="row"><h2 style="margin:0">${esc(t("Black out for good"))} · ${esc(t("Page {n}", { n: pos }))}</h2><span class="sp"></span><button class="x" onclick="closeModal()" aria-label="${esc(t("Close"))}" title="${esc(t("Close"))}">×</button></div>
    <div class="burnwarn"><b>${esc(t("This cannot be undone."))}</b>
    <p>${esc(t("The area is painted black in the camera pictures themselves. Everything made from them, earlier export files, the database backups and saved project archives of this book are destroyed, as are discarded pictures that show this page."))}</p>
    <p class="hint">${esc(t("jbs cannot reach copies elsewhere: Time Machine and other backups, snapshots of the disk, synced folders, files you have passed on. On an SSD old blocks can stay behind."))}</p></div>
    <div class="row" style="margin-top:12px"><button class="b" id="bnLook">${esc(t("Show what will be destroyed"))}</button></div><div id="bnBody"></div>`);
  $("#bnLook").onclick = () => burnLook(pos);
}

async function burnLook(pos) {
  const book = S.project;
  $("#bnLook").disabled = true; $("#bnBody").innerHTML = `<p><span class="spin"></span> ${esc(t("Looking through the pictures …"))}</p>`;
  let plan;
  try { plan = await api(P(`pages/${pos}/burn`), "POST", { step: "look" }); }
  catch { if ($("#bnBody")) { $("#bnBody").innerHTML = ""; $("#bnLook").disabled = false; } return; }
  if (book !== S.project || !$("#bnBody")) return;
  const extra = {};                                               // areas drawn by hand: capture -> [[x0, y0, x1, y1]]
  const word = t("BLACK OUT"), v = Date.now();
  const gone = plan.destroy.map((d) => d.kind === "duplicate" ? `<img alt="" src="/api/${P("refused/" + d.file)}?w=280">`
    : d.kind === "capture" ? `<img alt="" src="/api/${P("images/thumb/" + d.id)}">` : `<code>${esc(d.file)}</code>`).join("");
  $("#bnBody").innerHTML = `<p><b>${esc(t("Check every picture: everything that must disappear has to be black. Drag over a picture to black out more."))}</b></p>
    ${plan.burn.map((b) => `${b.unsure ? `<p class="badc">${esc(t("The area was not found on this picture: draw it by hand."))}</p>` : ""}<div class="burnpic" data-cap="${b.capture}"><img alt="" src="/api/${P("images/raw/" + b.capture)}?w=1600&v=${v}"><svg viewBox="0 0 1 1" preserveAspectRatio="none"></svg></div>`).join("")}
    ${plan.destroy.length ? `<h3>${esc(t("Destroyed completely ({n})", { n: plan.destroy.length }))}</h3><div class="burngone">${gone}</div>` : ""}
    <div class="row" style="margin-top:10px"><button class="b" id="bnUndraw">${esc(t("Remove what I drew"))}</button></div>
    <div class="row" style="margin-top:12px"><label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="bnSeen"> ${esc(t("I have checked every picture"))}</label></div>
    <div class="row" style="margin-top:8px"><label>${esc(t("Type {w} to confirm", { w: word }))}<input id="bnWord" autocomplete="off" spellcheck="false"></label><button class="b bad" id="bnGo" disabled>${esc(t("Black out for good"))}</button></div>`;
  const poly = (pts) => `<polygon points="${pts.map((p) => p.join(",")).join(" ")}"/>`;
  const box = ([a, b, c, d]) => poly([[a, b], [c, b], [c, d], [a, d]]);
  const paint = (el_) => { const b = plan.burn.find((x) => String(x.capture) === el_.dataset.cap); el_.querySelector("svg").innerHTML = b.polys.map(poly).join("") + (extra[b.capture] || []).map(box).join(""); };
  const ready = () => ($("#bnGo").disabled = !($("#bnSeen").checked && $("#bnWord").value.trim().toUpperCase() === word.toUpperCase() && plan.burn.every((b) => !b.unsure || (extra[b.capture] || []).length)));
  document.querySelectorAll(".burnpic").forEach((pic) => {
    paint(pic);
    pic.onpointerdown = (e) => {
      e.preventDefault(); pic.setPointerCapture(e.pointerId);
      const at = (m) => { const r = pic.getBoundingClientRect(); return [Math.min(1, Math.max(0, (m.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (m.clientY - r.top) / r.height))]; };
      const from = at(e), list = (extra[pic.dataset.cap] = extra[pic.dataset.cap] || []), n = list.length;
      const span = (to) => [Math.min(from[0], to[0]), Math.min(from[1], to[1]), Math.max(from[0], to[0]), Math.max(from[1], to[1])];
      pic.onpointermove = (m) => { list[n] = span(at(m)); paint(pic); };
      pic.onpointerup = (u) => {
        pic.onpointermove = pic.onpointerup = null;
        const r = span(at(u));
        if (r[2] - r[0] < 0.005 || r[3] - r[1] < 0.003) list.length = n; else list[n] = r;
        $("#bnSeen").checked = false;                              // something new: look again
        paint(pic); ready();
      };
    };
  });
  $("#bnUndraw").onclick = () => { for (const k in extra) delete extra[k]; document.querySelectorAll(".burnpic").forEach(paint); $("#bnSeen").checked = false; ready(); };
  $("#bnSeen").onchange = ready; $("#bnWord").oninput = ready;
  $("#bnGo").onclick = async () => {
    $("#bnGo").disabled = true;
    try { await api(P(`pages/${pos}/burn`), "POST", { step: "apply", token: plan.token, confirm: true, extra }); }
    catch { ready(); return; }
    closeModal(); S.undo = [];
    toast(t("Blacked out for good. The page is made anew."), "ok");
    api(P("jobs"), "POST", { kind: "process" }).catch(() => {});
    await refreshInfo(); if (S.view === "pages") viewPages();
  };
}
