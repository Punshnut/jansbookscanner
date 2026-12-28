"use strict";
// The outlines over the live picture: book, gutter and things lying on the book. The page draws them itself (the server only sends where they are),
// so they stay sharp at any size, glide from one place to the next, and the picture underneath need not be made anew for them.
// Three looks: "calm" (called Coloured) tints what was found, "hud" names every thing with its size and what it lies on, "minimal" draws thin lines only.
const OUTLINE_MS = 260;         // how long an outline glides to its new place
const OUTLINE_STILL = 0.003;    // a new outline that differs less than this share of the picture is measuring noise: the old one stays

/** The point of the closed outline `poly` that is nearest to `p`. */
function nearestOn(poly, p) {
  let best = poly[0], least = Infinity;
  poly.forEach((a, i) => {
    const b = poly[(i + 1) % poly.length], dx = b[0] - a[0], dy = b[1] - a[1], n = dx * dx + dy * dy;
    const k = n ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n)) : 0, q = [a[0] + k * dx, a[1] + k * dy], d = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2;
    if (d < least) { least = d; best = q; }
  });
  return best;
}
const farthest = (from, to) => Math.max(...from.map((p) => { const q = nearestOn(to, p); return Math.hypot(q[0] - p[0], q[1] - p[1]); }));
/** The outline begins at its upper left corner: the line that fills while the book rests starts where one starts to read. */
function fromTopLeft(poly) {
  let k = 0; poly.forEach((p, i) => { if (p[0] + p[1] < poly[k][0] + poly[k][1]) k = i; });
  return [...poly.slice(k), ...poly.slice(0, k)];
}
/** The gutter is drawn as far as the book reaches, not across the table. */
function withinBook(spine, book) {
  const ys = (book || []).map((p) => p[1]); if (!spine || !ys.length) return spine;
  const at = (y) => spine[0] + ((spine[2] - spine[0]) * (y - spine[1])) / ((spine[3] - spine[1]) || 1), a = Math.min(...ys), b = Math.max(...ys);
  return [at(a), a, at(b), b];
}
/** A new measurement came with the event stream. */
function takeOutline(d) {
  if (S.held) { S.outlineNext = d; return; }
  const old = S.outline || {};
  if (d.book && d.book.length > 2) {
    d.book = fromTopLeft(d.book);
    if (old.book && Math.max(farthest(d.book, old.book), farthest(old.book, d.book)) < OUTLINE_STILL) d.book = old.book;
  } else d.book = null;
  d.spine = withinBook(d.spine, d.book);
  if (d.spine && old.spine && d.spine.every((v, i) => Math.abs(v - old.spine[i]) < OUTLINE_STILL)) d.spine = old.spine;
  const glide = !document.hidden && !matchMedia("(prefers-reduced-motion:reduce)").matches;
  S.outline = d; S.outlineAt = performance.now();
  S.outlineFrom = { book: glide && d.book && old.book && d.book !== old.book ? d.book.map((p) => nearestOn(old.book, p)) : null, spine: glide && d.spine && old.spine && d.spine !== old.spine ? old.spine : null };
  cancelAnimationFrame(takeOutline.f);
  if (S.outlineFrom.book || S.outlineFrom.spine) glideOutline(); else drawOutline(1);
}
function glideOutline() {
  const k = Math.min(1, (performance.now() - S.outlineAt) / OUTLINE_MS);
  drawOutline(1 - (1 - k) ** 3);
  if (k < 1) takeOutline.f = requestAnimationFrame(glideOutline);
}
/** Draws the outlines; k: how far they have come from the old place to the new one (0..1). */
function drawOutline(k) {
  const svg = $("#ov"), img = $("#pv"); if (!svg || !img) return;
  const d = S.outline || {}, cfg = d.cfg || {}, from = S.outlineFrom || {}, W = svg.clientWidth, H = svg.clientHeight;
  const off = !S.viewer || !img.naturalWidth; svg.classList.toggle("off", off); if ($("#ovTags")) $("#ovTags").classList.toggle("off", off);
  if (!W || !H || !img.naturalWidth) return;
  const a = img.naturalWidth / img.naturalHeight, w = Math.min(W, H * a), h = w / a, x0 = (W - w) / 2, y0 = (H - h) / 2;      // where the picture lies in its field
  const mix = (now, was) => (was ? was + (now - was) * k : now), px = (p) => [x0 + p[0] * w, y0 + p[1] * h];
  const path = (poly) => (poly && poly.length ? "M" + poly.map((p) => px(p).map((v) => v.toFixed(1)).join(" ")).join("L") + "Z" : "");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.dataset.look = cfg.style || "calm";
  const book = cfg.book && d.book ? d.book.map((p, i) => (from.book ? [from.book[i][0] + (p[0] - from.book[i][0]) * k, from.book[i][1] + (p[1] - from.book[i][1]) * k] : p)) : null;
  const line = path(book); svg.classList.toggle("nobook", !line);
  if (line) svg.querySelectorAll(".ovbook").forEach((e) => e.setAttribute("d", line));                                        // (without a book the old outline fades where it is)
  const spine = cfg.spine && d.spine && !d.closed ? d.spine.map((v, i) => mix(v, from.spine && from.spine[i])) : null; svg.classList.toggle("nospine", !spine);
  if (spine) { const [p, q] = [px([spine[0], spine[1]]), px([spine[2], spine[3]])]; svg.querySelectorAll(".ovspine").forEach((e) => e.setAttribute("d", `M${p.map((v) => v.toFixed(1)).join(" ")}L${q.map((v) => v.toFixed(1)).join(" ")}`)); }
  const things = cfg.objects ? d.things || [] : [], put = (cls, dd) => svg.querySelectorAll(cls).forEach((e) => { if (e.getAttribute("d") !== dd) e.setAttribute("d", dd); });
  put(".ovthings", things.filter((o) => o.on !== "print").map((o) => path(o.poly)).join("")); put(".ovhides", things.filter((o) => o.on === "print").map((o) => path(o.poly)).join(""));
  const hud = cfg.style === "hud", pages = hud && cfg.book ? d.pages || [] : [];
  put(".ovmarks", pages.map((p) => corners(p.poly.map(px))).join(""));
  put(".ovtext", pages.length && d.lines ? d.lines.map(([x, y, n]) => { const q = px([x, y]); return `M${q.map((v) => v.toFixed(1)).join(" ")}h${(n * w).toFixed(1)}`; }).join("") : "");
  if (k === 1 || S.tagsOf !== d) { S.tagsOf = d; paintFoot(); drawTags(d, cfg, things, pages, spine, px, [0, 0, W, H]); }
}
/** A right angle at each of the four corners of a page, along its real edges, so that a page lying askew shows. */
function corners(q) {
  if (q.length < 4) return "";
  const pick = (f) => q.reduce((a, b) => (f(b) < f(a) ? b : a)), c = [pick((p) => p[0] + p[1]), pick((p) => p[1] - p[0]), pick((p) => -p[0] - p[1]), pick((p) => p[0] - p[1])];
  const n = Math.min(...c.map((p, i) => Math.hypot(p[0] - c[(i + 1) % 4][0], p[1] - c[(i + 1) % 4][1]))) * 0.1;
  const to = (p, o) => { const l = Math.hypot(o[0] - p[0], o[1] - p[1]) || 1; return `${(p[0] + ((o[0] - p[0]) * n) / l).toFixed(1)} ${(p[1] + ((o[1] - p[1]) * n) / l).toFixed(1)}`; };
  return c.map((p, i) => `M${to(p, c[(i + 3) % 4])}L${p.map((v) => v.toFixed(1)).join(" ")}L${to(p, c[(i + 1) % 4])}`).join("");
}
const THING = () => ({ hand: t("Hand"), coloured: t("Coloured object"), dark: t("Dark object"), strip: t("Ruler or strip"), object: t("Object"), clamp: t("Clamp"), glare: t("Reflection") });
const turned = (n) => (Math.abs(n || 0) < 0.3 ? t("straight") : t("tilted {n}°", { n: Math.abs(n).toLocaleString(document.documentElement.lang || undefined) }));
const LIES = () => ({ print: t("covers print"), page: t("on the page, is removed"), edge: t("at the edge, is removed"), rim: t("at the edge") });
const cm = (v) => (v ? v.map((x) => x.toLocaleString(document.documentElement.lang || undefined, { maximumFractionDigits: x < 10 ? 1 : 0 })).join(" × ") + " cm" : "");
/** The tags of what was found: in the HUD one for each thing, in the coloured look only for what lies on print. Each stands beside its thing where it covers least, on the free
 * margin beside the picture if there is one. */
function drawTags(d, cfg, things, pages, spine, px, [x0, y0, w, h]) {
  const box = $("#ovTags"); if (!box) return;
  const hud = cfg.style === "hud", list = [], span = (poly) => { const q = poly.map(px), xs = q.map((p) => p[0]), ys = q.map((p) => p[1]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };
  (pages.length || !d.closed || !d.cut ? pages : d.pages || []).forEach((p) => { const r = span(p.poly);                  // (a closed book that is cut off is named in every look)
    list.push({ id: "p" + p.part, head: p.part === "L" ? t("Left page") : p.part === "R" ? t("Right page") : d.closed ? (d.closed === "spine" ? t("Book spine") : t("Book cover")) : t("Page"), bad: !!(d.closed && d.cut), sub: d.closed ? [hud && p.cm ? "≈ " + cm(p.cm.map(Math.round)) : "", hud ? turned(d.tilt) : "", d.cut ? t("reaches out of the picture") : ""] : [cm(p.cm), p.lines ? t("about {n} lines", { n: p.lines }) : t("no text found")], at: p.part === "R" ? [[r[2] + 10, r[1] + 30, 0, 0], [r[2], r[1] - 5, 1, 1], [r[2] - 6, r[1] + 6, 1, 0]] : [[r[0] - 10, r[1] + 6, 1, 0], [r[0], r[1] - 5, 0, 1], [r[0] + 6, r[1] + 6, 0, 0]] }); });
  if (hud && spine && d.book) { const r = span(d.book), x = px([spine[2], 0])[0];
    list.push({ id: "g", one: true, head: t("Gutter"), sub: [turned(d.tilt)], at: [[x, r[3] + 5, 0.5, 0], [x, r[3] - 6, 0.5, 1]] }); }
  const count = {};
  things.slice(0, hud ? 7 : 2).forEach((o) => {
    if ((!hud && o.on !== "print") || (o.kind === "glare" && count.glare)) return;                       // (one lamp makes several spots: all are outlined, one is named)
    const r = span(o.poly), n = (count[o.kind] = (count[o.kind] || 0) + 1), my = (r[1] + r[3]) / 2, mx = (r[0] + r[2]) / 2, left = [r[0] - 8, my, 1, 0.5], right = [r[2] + 8, my, 0, 0.5], sides = mx < x0 + w / 2 ? [left, right] : [right, left];
    list.push({ id: o.kind + n, bad: o.on === "print", head: THING()[o.kind] || THING().object, sub: [hud ? cm(o.cm) : "", LIES()[d.closed && o.on === "edge" ? "rim" : o.on], hud && !d.closed && o.on === "print" ? t("{n} % of the pages", { n: Math.max(1, Math.round(o.share)) }) : ""], at: [...sides, [mx, r[1] - 8, 0.5, 1], [mx, r[3] + 8, 0.5, 0], [mx, my, 0.5, 0.5]], own: r });
  });
  const old = new Map([...box.children].map((e) => [e.dataset.id, e])), taken = [], over = (a, b) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
  const seg = $("#ovStyle"), book = pages.length && d.book ? span(d.book) : null; if (seg) taken.push([seg.offsetLeft - 4, 0, seg.offsetLeft + seg.offsetWidth + 4, seg.offsetTop + seg.offsetHeight + 4]);
  const foot = $("#ovFoot"); if (foot && foot.offsetWidth) taken.push([foot.offsetLeft, foot.offsetTop - 2, foot.offsetLeft + foot.offsetWidth + 4, y0 + h]);
  for (const g of list) {
    const e = old.get(g.id) || el(`<div class="ovtag" data-id="${g.id}"></div>`); old.delete(g.id);
    e.classList.toggle("bad", !!g.bad); e.classList.toggle("one", !!g.one); setHtml(e, `<b>${esc(g.head)}</b>${g.sub.filter(Boolean).map((v) => `<span>${esc(v)}</span>`).join("")}`);
    if (!e.isConnected) box.append(e);
    const tw = e.offsetWidth, th = e.offsetHeight; let best = null;
    g.at.forEach(([ax, ay, fx, fy], i) => {                       // the first place that is free wins; else the one that covers least
      const x = Math.max(x0 + 4, Math.min(x0 + w - tw - 4, ax - fx * tw)), y = Math.max(y0 + 4, Math.min(y0 + h - th - 4, ay - fy * th)), r = [x, y, x + tw, y + th];
      const cost = taken.reduce((n, q) => n + over(r, q), 0) * 6 + (g.own ? over(r, g.own) * 2 : 0) + (book && g.own ? over(r, book) * 0.3 : 0) + i * 12 + Math.hypot(x - (ax - fx * tw), y - (ay - fy * th)) * 10;
      if (!best || cost < best.cost) best = { cost, x, y, r };
    });
    taken.push(best.r); e.style.transform = `translate(${best.x.toFixed(0)}px,${best.y.toFixed(0)}px)`;
  }
  old.forEach((e) => e.remove());
}
/** The line at the foot of the HUD: what holds for the whole picture. */
function paintFoot() {
  const box = $("#ovFoot"); if (!box) return;
  const d = S.outline || {}, on = (d.cfg || {}).style === "hud" && !!S.viewer, run = S.scan.running, L = (run ? S.scan.light : S.previewLight) || {}, m = run ? S.scan.motion : S.previewMotion, num = (v, n) => Number(v).toLocaleString(document.documentElement.lang || undefined, { minimumFractionDigits: n, maximumFractionDigits: n });
  setHtml(box, on ? [d.dpi && [t("Resolution"), d.dpi + " dpi"], L.brightness != null && [t("Brightness"), L.brightness], m != null && [t("Movement"), num(m, 1)], d.things && [t("Objects"), d.things.length]].filter(Boolean).map(([k, v]) => `<span>${esc(k)} <b>${esc(String(v))}</b></span>`).join("") : "");
}
/** The moment of the capture: the picture stands still for a third to half a second, with the outlines on it as they were (each look in its own way, now in the colour of
 * "saved"), a quiet light runs along the rim of the picture, then the live picture comes back softly. No bright flash: it was restless to look at. */
const HOLD_MS = { cozy: 480, clean: 320 };
function holdMoment() {
  const img = $("#pv"), box = img && img.parentElement; if (!box || !S.viewer || !img.naturalWidth || document.hidden) return;
  let still = $("#pvStill"); if (!still) { still = el('<canvas id="pvStill" aria-hidden="true"></canvas>'); img.after(still); }
  const k = Math.min(1, (box.clientWidth * (devicePixelRatio || 1)) / img.naturalWidth);
  try { still.width = Math.round(img.naturalWidth * k); still.height = Math.round(img.naturalHeight * k); still.getContext("2d").drawImage(img, 0, 0, still.width, still.height); } catch { return; }
  cancelAnimationFrame(takeOutline.f); drawOutline(1);
  S.held = true; box.classList.add("held"); restart(box, "shot");
  clearTimeout(holdMoment.t);
  holdMoment.t = setTimeout(() => { S.held = false; box.classList.remove("held"); const d = S.outlineNext; S.outlineNext = null; if (d) takeOutline(d); paintOutline(); }, HOLD_MS[document.documentElement.dataset.skin === "clean" ? "clean" : "cozy"]);
}
/** What the scan is doing shows in the outline: it steps back while a page is turned, fills while the book rests, and is full when the picture is taken. */
function paintOutline() {
  const svg = $("#ov"); if (!svg || S.held) return;
  const s = S.scan, auto = s.running && !s.paused && s.mode === "auto";
  const state = !auto ? "" : /hand/i.test(s.status || "") ? "hand" : ["moving", "settling", "burst"].includes(s.state) ? s.state : "";
  svg.style.setProperty("--settle", (Number(s.settle_s) || 1) + "s");
  if (svg.dataset.state !== state) { svg.dataset.state = state; if ($("#ovTags")) $("#ovTags").dataset.state = state; }
  paintFoot();
}
