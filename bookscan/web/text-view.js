"use strict";
// Page window > Text: the page on the left, what jbs read on the right as it flows into the files. Both sides point at each other; the bar on top shows
// one word enlarged with its line and leads from one unsure word to the next, so that a page is proof-read without looking for the places.
// Corrections are kept in the project and applied by the next export (text layer of the PDFs, full text, EPUB).
async function textView(p) {
  const box = $("#dView");
  box.innerHTML = `<div class="hint">${esc(t("Loading the text …"))}</div>`;
  const d = await api(P(`text/${p.pos}/words`)).catch(() => null);
  if (!d || !d.ready) { box.innerHTML = `<div class="card">${esc(t("The text of this page has not been read yet - export the book first."))}</div>`; return; }
  const W = d.words, alt = {}, fine = new Set();                 // alt: the reading of the second opinion; fine: looked at and right as it is (for as long as the page is open)
  const flow = d.pars.flat(), rest = W.map((_, n) => n).filter((n) => !flow.includes(n)), pars = rest.length ? [...d.pars, rest] : d.pars, order = [...flow, ...rest];
  // a word divided at the end of a line is written in one piece; both halves stay words of their own that can be corrected
  const joined = (n, m) => m !== undefined && /[a-zà-ÿ]-$/i.test(W[n][1]) && W[m][3] < W[n][3] && W[m][4] > W[n][4] && /^\p{Ll}/u.test(W[m][1]);
  const run = (ws, show) => ws.map((n, k) => { const j = joined(n, ws[k + 1]); return show(n, j ? W[n][1].slice(0, -1) : W[n][1]) + (j || k === ws.length - 1 ? "" : " "); }).join("");
  const unsure = (w) => !w[7] && !fine.has(w[0]) && (w[2] < 80 || alt[w[0]]);
  const cls = (w) => (w[7] ? "fix" : fine.has(w[0]) ? "" : alt[w[0]] ? "alt" : w[2] < 80 ? "doubt" : "");
  box.innerHTML = `<div class="tv"><div class="tvbar"><div class="tvcrop"><img id="tvCrop" alt=""></div>
      <div class="tvedit"><div class="row"><input id="tvIn" autocomplete="off" spellcheck="false" aria-label="${esc(t("Text"))}"><button class="b pri" id="tvOk">${esc(t("Save"))} <kbd>⏎</kbd></button><button class="b" id="tvFine">${esc(t("Right as it is"))} <kbd>Tab</kbd></button><button class="b hidden" id="tvAlt"></button></div>
        <label class="hint tvname"><input type="checkbox" id="tvName"> ${esc(t("a name: leave it alone from now on"))}</label></div>
      <div class="tvtools"><span class="hint" id="tvSum"></span><button class="b" id="tSecond">${esc(t("Second opinion"))}</button><button class="b" id="tvCopy">${esc(t("Copy the text"))}</button></div></div>
    <div class="tvpage"><div class="txt"><img class="big" alt="" src="/api/${P("images/page/" + p.key)}?w=1400"><div class="tw"></div></div></div>
    <div class="tvtext" lang="${esc((S.info && S.info.metadata && S.info.metadata.language) || "")}"></div></div>`;
  const layer = $(".tw", box), text = $(".tvtext", box);
  showHits(p, $(".txt", box));                                   // the word searched for stands marked here too
  let at = -1;
  const paint = () => {
    layer.innerHTML = W.map((w, n) => `<i data-n="${n}" class="${cls(w)}${n === at ? " here" : ""}" title="${esc(w[1])}" style="left:${w[3] * 100}%;top:${w[4] * 100}%;width:${(w[5] - w[3]) * 100}%;height:${(w[6] - w[4]) * 100}%"></i>`).join("");
    text.innerHTML = pars.map((ws, k) => `<p class="${esc((d.kinds || [])[k] || "")}">${run(ws, (n, word) => `<span data-n="${n}" class="${cls(W[n])}${n === at ? " here" : ""}">${esc(word)}</span>`)}</p>`).join("");
    const left = W.filter(unsure).length;
    $("#tvSum").textContent = t("Words: {n}, unsure: {m}, corrected: {k}", { n: W.length, m: left, k: W.filter((w) => w[7]).length });
  };
  const reveal = (pane, el_) => { if (!el_) return; const a = pane.getBoundingClientRect(), b = el_.getBoundingClientRect(); if (b.top < a.top + 20 || b.bottom > a.bottom - 20) pane.scrollTop += b.top - a.top - pane.clientHeight / 2; };
  const pick = (n, focus = true) => {
    at = n; paint();
    const w = W[n], inp = $("#tvIn"), off = !w;
    ["#tvIn", "#tvOk", "#tvFine", "#tvName"].forEach((q) => ($(q).disabled = off));
    $("#tvAlt").classList.toggle("hidden", off || !alt[w[0]]); $("#tvName").checked = false;
    if (off) { inp.value = ""; inp.placeholder = t("Nothing is unsure on this page: click a word to correct it"); $("#tvCrop").classList.add("hidden"); return; }
    inp.value = w[1]; if (alt[w[0]]) $("#tvAlt").textContent = `${t("Other reading")}: ${alt[w[0]]}`;
    const by = (w[6] - w[4]) * 0.5, mid = (w[3] + w[5]) / 2, half = Math.max(0.14, (w[5] - w[3]) * 0.75);
    $("#tvCrop").classList.remove("hidden");
    $("#tvCrop").src = `/api/${P("images/crop/" + p.key)}?b=${[Math.max(0, mid - half), Math.max(0, w[4] - by), Math.min(1, mid + half), Math.min(1, w[6] + by)].map((v) => v.toFixed(4)).join(",")}&w=900`;
    reveal($(".tvpage", box), $(".here", layer)); reveal(text, $(".here", text));
    if (focus) { inp.focus({ preventScroll: true }); inp.select(); }
  };
  const next = (back) => {                                       // the next unsure word after this one, in reading order, round once
    const k = order.indexOf(at), n = order.length, step = back ? -1 : 1;
    for (let i = 1; i <= n; i++) { const c = order[(((k < 0 && back ? 0 : k) + step * i) % n + n) % n]; if (unsure(W[c])) return pick(c); }
    pick(-1);
  };
  const store = async () => {
    const w = W[at]; if (!w) return;
    const now = $("#tvIn").value.trim(); if (!now || /\s/.test(now)) return toast(t("One word, no spaces"), "bad");
    if (now === w[1] && !$("#tvName").checked) { fine.add(w[0]); return next(); }
    try { await api(P(`text/${p.pos}/word`), "POST", { index: w[0], original: w[8], text: now, name: $("#tvName").checked }); } catch { return; }
    w[1] = now; w[7] = now !== w[8]; if (!w[7]) fine.add(w[0]); next();
  };
  const click = (e) => { const x = e.target.closest("[data-n]"); if (x) pick(+x.dataset.n); };
  layer.onclick = click; text.onclick = click;
  const both = (e, on) => { const x = e.target.closest && e.target.closest("[data-n]"); if (x) box.querySelectorAll(`[data-n="${x.dataset.n}"]`).forEach((y) => y.classList.toggle("hot", on)); };
  for (const side of [layer, text]) { side.onmouseover = (e) => both(e, true); side.onmouseout = (e) => both(e, false); }
  $("#tvOk").onclick = store;
  $("#tvFine").onclick = () => { if (W[at]) fine.add(W[at][0]); next(); };
  $("#tvAlt").onclick = () => { $("#tvIn").value = alt[W[at][0]]; $("#tvIn").focus(); };
  $("#tvIn").onkeydown = (e) => {
    e.stopPropagation();
    if (e.key === "Enter") { e.preventDefault(); store(); }
    else if (e.key === "Tab" && !e.shiftKey) { e.preventDefault(); $("#tvFine").click(); }
    else if (e.key === "Tab") { e.preventDefault(); next(true); }
    else if (e.key === "Escape") { e.preventDefault(); e.target.blur(); }
  };
  $("#tvCopy").onclick = () => navigator.clipboard.writeText(pars.map((ws) => run(ws, (n, word) => word)).join("\n\n")).then(() => toast(t("Copied"), "ok")).catch(() => {});
  $("#tSecond").onclick = async () => {
    const b = $("#tSecond"); b.disabled = true; b.textContent = t("Reading again …");
    const r = await api(P(`text/${p.pos}/second`)).catch(() => null);
    if (!b.isConnected) return;
    b.disabled = false; b.textContent = t("Second opinion");
    if (!r || !r.ready) return toast(t("No second reading possible - export the book first"), "bad");
    r.diff.forEach((x) => (alt[x[0]] = x[2]));
    toast(r.diff.length ? t("{n} words read differently the second time (purple)", { n: r.diff.length }) : t("Both readings agree"), "ok");
    if (W[at]) pick(at, false); else next();
  };
  paint(); next();
}
