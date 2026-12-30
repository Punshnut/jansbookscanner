"use strict";
// The details of a book or a document (card beside the export): a few fields that are always there, further ones only where they are filled, found in
// the book or asked for; people one by one with their role; what the book says about itself is offered, never taken over by itself.

const DT_LABEL = () => ({ title: t("title"), subtitle: t("subtitle"), publisher: t("publisher"), year: t("year"), edition: t("edition"), isbn: t("isbn"), language: t("language"), place: t("place of publication"),
  series: t("Series"), volume: t("volume"), original_title: t("original title"), doi: "DOI", call_number: t("shelf mark"), sender: t("sender"), recipient: t("recipient"), date: t("date"),
  number: t("number"), kind: t("Kind"), keywords: t("keywords"), rights: t("rights"), note: t("Note") });
const DT_ROLE = () => ({ author: t("author"), editor: t("editor of the book"), translator: t("translator"), illustrator: t("illustrator"), foreword: t("foreword by"), lector: t("publisher's editor"), contributor: t("contributor") });
const DT_ALWAYS = { book: ["title", "subtitle", "publisher", "year", "edition", "isbn", "language"], document: ["title", "sender", "date", "kind", "number", "language", "keywords"] };
const DT_MORE = { book: ["place", "series", "volume", "original_title", "doi", "call_number", "keywords", "rights", "note", "date", "number", "kind", "sender", "recipient"],
  document: ["recipient", "subtitle", "publisher", "place", "year", "edition", "series", "volume", "call_number", "isbn", "doi", "rights", "note"] };
const dtNames = (text) => String(text || "").split(";").map((x) => x.trim()).filter(Boolean);
const dtSame = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
const dtShort = (names) => (names.length > 3 ? names.slice(0, 2).join(", ") + " +" + (names.length - 2) : names.join(", "));

/** Draws the card into `box` for the open project. */
async function paintDetails(box) {
  const book = S.project, roles = DT_ROLE(), labels = DT_LABEL();
  let found = {}, set = (S.info.metadata || {}).details || "book", asked = new Set(), online = null;
  const meta = () => S.info.metadata || {}, people = () => S.info.people || {};
  const first = (k) => (found[k] || [])[0];
  const stay = () => box.isConnected && S.project === book;

  const hitHtml = (k, now) => (found[k] || []).map((h, i) => (h.value === now ? `<span class="hint">${esc(h.how === "DNB" ? h.how : t("read from scan {n}", { n: h.scan }))}</span>`
    : `<button type="button" class="b use" data-u="${k}:${i}" title="${esc(h.how === "DNB" ? h.how : t("read from scan {n}", { n: h.scan }))}">${esc(t("Use:"))} ${esc(h.value)}</button>`)).join("");
  const personRow = (role, name) => `<div class="dtp"><input class="dtn" value="${esc(name)}" aria-label="${esc(t("Name"))}" autocomplete="off"><select class="dtr" aria-label="${esc(t("Role"))}">${Object.entries(roles).map(([id, label]) => `<option value="${id}" ${id === role ? "selected" : ""}>${esc(label)}</option>`).join("")}</select>
    <button type="button" class="b ic sm" data-rmp title="${esc(t("Remove person"))}" aria-label="${esc(t("Remove person"))}">${ico("close")}</button></div>`;
  const rows = () => [...box.querySelectorAll(".dtp")].map((r) => [r.querySelector(".dtr").value, r.querySelector(".dtn").value.trim()]).filter(([, n]) => n);
  const peopleHits = () => { const now = rows(); return Object.keys(roles).flatMap((role) => (found[role] || []).map((h, i) => ({ role, i, h, names: dtNames(h.value) })).filter((x) => !dtSame(x.names, now.filter(([r]) => r === role).map(([, n]) => n)))); };
  const paintPeopleHits = () => { box.querySelector("[data-peoplehits]").innerHTML = peopleHits().map((x) => `<button type="button" class="b use" data-u="${x.role}:${x.i}" title="${esc(x.names.join(", "))}">${esc(t("Use:"))} ${esc(dtShort(x.names))} <small>${esc(roles[x.role])}</small></button>`).join(""); };
  const empty = () => Object.keys(found).filter((k) => first(k) && (k in roles ? !rows().some(([r]) => r === k) : !(box.querySelector(`[data-md="${k}"]`) || { value: meta()[k] || "" }).value.trim()));
  const paintFill = () => { const n = empty().length, b = box.querySelector("#mdFill"); b.classList.toggle("hidden", n < 2); b.textContent = t("Fill {n} empty fields", { n }); };

  const draw = (keep = {}) => {
    const val = (k) => (k in keep ? keep[k] : meta()[k] || "");
    const shown = [...DT_ALWAYS[set], ...DT_MORE[set].filter((k) => val(k) || asked.has(k) || first(k))], rest = DT_MORE[set].filter((k) => !shown.includes(k));
    const list = keep._people || Object.keys(roles).flatMap((r) => (people()[r] || []).map((n) => [r, n]));
    const persons = `<div class="dtpeople"><span class="dtl">${esc(t("people"))}</span><div class="dtps">${list.map(([r, n]) => personRow(r, n)).join("") || (set === "book" ? personRow("author", "") : "")}</div>
      <div class="found" data-peoplehits></div><button type="button" class="b sm" id="mdPerson">+ ${esc(t("Add a person"))}</button></div>`;
    const field = (k) => `<label><span class="dtl">${esc(labels[k])}</span><input data-md="${k}" value="${esc(val(k))}"${k === "date" ? ' placeholder="2026-12-30"' : ""}><span class="found" data-found="${k}"></span></label>`;
    const lead = shown.filter((k) => ["title", "subtitle"].includes(k)), others = shown.filter((k) => !lead.includes(k));
    box.innerHTML = `<div class="row"><div class="seg" role="group" aria-label="${esc(t("Kind"))}">${[["book", t("Book")], ["document", t("Document")]].map(([id, label]) => `<button type="button" data-set="${id}" class="${id === set ? "on" : ""}" aria-pressed="${id === set}">${esc(label)}</button>`).join("")}</div>
        <span class="sp"></span>${rest.length ? `<select id="mdMore" aria-label="${esc(t("Add a field"))}"><option value="">+ ${esc(t("Add a field"))}</option>${rest.map((k) => `<option value="${k}">${esc(labels[k])}</option>`).join("")}</select>` : ""}</div>
      <div class="set dtlead">${lead.map(field).join("")}</div>${persons}<div class="set">${others.map(field).join("")}</div>
      <div class="row dtgo"><button type="button" class="b pri" id="mdSave">${esc(t("Save"))}</button><button type="button" class="b hidden" id="mdFill"></button>
        ${set === "book" ? `<button type="button" class="b" id="bibAsk" title="${esc(t("Sends only the ISBN to the German National Library"))}">${esc(t("Look up ISBN online"))}</button>` : ""}</div>`;
    box.querySelectorAll("[data-found]").forEach((s) => { const k = s.dataset.found, input = box.querySelector(`[data-md="${k}"]`); s.innerHTML = hitHtml(k, input.value); });
    paintPeopleHits(); paintFill();
  };
  const typed = () => ({ ...Object.fromEntries([...box.querySelectorAll("[data-md]")].map((x) => [x.dataset.md, x.value])), _people: rows() });
  // several names in one role are kept with ";"; a role without anybody is emptied
  const personFields = () => { const out = Object.fromEntries(Object.keys(roles).map((r) => [r, ""])); rows().forEach(([r, n]) => { out[r] += n + "; "; }); return out; };
  const store = async (metadata, from = {}) => { await api(P(), "PATCH", { metadata, from }); if (stay()) await refreshInfo(); toast(t("Saved"), "ok"); };
  const fromOf = (keys) => Object.fromEntries(keys.filter((k) => first(k) && first(k).scan).map((k) => [k, first(k)]));

  box.oninput = (e) => {
    const k = e.target.dataset.md; if (k) box.querySelector(`[data-found="${k}"]`).innerHTML = hitHtml(k, e.target.value);
    paintPeopleHits(); paintFill();
  };
  box.onchange = (e) => { if (e.target.id === "mdMore" && e.target.value) { const k = e.target.value; asked.add(k); draw(typed()); box.querySelector(`[data-md="${k}"]`).focus(); } };
  box.onkeydown = (e) => { if (e.key === "Enter" && e.target.matches("input")) { e.preventDefault(); box.querySelector("#mdSave").click(); } };
  box.onclick = async (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.set) { if (b.dataset.set === set) return; const keep = typed(); set = b.dataset.set; await store({ details: set }); await look(keep); return; }
    if (b.id === "mdPerson") { const s = box.querySelector(".dtps"); s.insertAdjacentHTML("beforeend", personRow(set === "book" ? "author" : "contributor", "")); s.lastElementChild.querySelector("input").focus(); return; }
    if ("rmp" in b.dataset) { b.closest(".dtp").remove(); paintPeopleHits(); paintFill(); return; }
    if (b.dataset.u) {                                                              // one suggestion: written and saved at once
      e.preventDefault(); const [k, i] = b.dataset.u.split(":"), h = found[k][+i], keep = typed();
      if (k in roles) keep._people = [...keep._people.filter(([r]) => r !== k), ...dtNames(h.value).map((n) => [k, n])]; else keep[k] = h.value;
      await store({ [k]: h.value }, h.scan ? { [k]: h } : {}); if (stay()) draw(keep); return;
    }
    if (b.id === "mdFill") {
      const keys = empty(), keep = typed(), m = {};
      keys.forEach((k) => { m[k] = first(k).value; if (k in roles) keep._people.push(...dtNames(m[k]).map((n) => [k, n])); else keep[k] = m[k]; });
      await store(m, fromOf(keys)); if (stay()) draw(keep); return;
    }
    if (b.id === "bibAsk") {                                                        // only on this button does the ISBN leave the computer
      const isbn = box.querySelector('[data-md="isbn"]').value.trim(); if (!isbn) return toast(t("Enter or take over an ISBN first"), "bad");
      b.disabled = true; const r = await api(P("bibliography/online"), "POST", { isbn }).catch(() => null); if (!stay()) return; b.disabled = false; if (!r) return;
      if (!Object.keys(r.found).length) return toast(t("The library does not know this ISBN"), "bad");
      const keep = typed();
      Object.entries(r.found).forEach(([k, value]) => { const seen = (found[k] || []).filter((h) => h.value !== value && h.how !== r.source); found[k] = [...seen, { value, scan: 0, how: r.source }]; });
      draw(keep); return;
    }
    if (b.id === "mdSave") { const { _people, ...m } = typed(); await store({ ...m, ...personFields() }); if (stay()) draw(); }
  };
  const look = async (keep) => {
    draw(keep);
    const r = await askQuiet(P("bibliography")); if (!r || !stay()) return;
    found = r.found || {}; if (!meta().details) set = r.document ? "document" : "book";
    draw(typed());                                                                  // what was typed in the meantime stays
  };
  await look();
}
