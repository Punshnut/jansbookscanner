"use strict";
// Turning the pages of the reader. The pages near the open one are kept ready (picture decoded, out of sight), so both pages of a spread appear together
// and nothing flashes. How a turn looks follows the style: Cozy bends a leaf over the spine (small strips, each a little further round than the one before it),
// Clean slides straight to the side. Both can be pulled by the outer edge with the mouse, or by a finger anywhere; "reduce motion" swaps at once.

const FLIP = { pool: new Map(), now: null, run: null, ask: 0, last: 0, drag: null, STRIPS: 12, LAG: 0.55 };
const flipStill = () => matchMedia("(prefers-reduced-motion:reduce)").matches || document.hidden;
const flipSame = (a, b) => !!a && !!b && a.L === b.L && a.R === b.R && a.C === b.C;

/** The places of a set of pages: one alone (C), or left and right of the spine. The first page, a cover, lies on the right as in a real book. */
function flipSides(ids) { return READ.single ? { C: ids[0] } : ids[0] === 0 ? { R: 0 } : { L: ids[0], R: ids[1] }; }
const flipIds = (s) => [s.L, s.R, s.C].filter((i) => i !== undefined);
function flipReset() { FLIP.pool.forEach((s) => s.remove()); FLIP.pool.clear(); FLIP.now = FLIP.run = FLIP.drag = null; FLIP.ask++; }

/** The sheet of a page, made once and kept: `ready` settles when its picture can be drawn without a pause. */
function flipSheet(i) {
  const pg = READ.pages[i]; let s = FLIP.pool.get(pg.key);
  if (!s) {
    s = makeSheet(pg, i); s.classList.add("off"); FLIP.pool.set(pg.key, s); $("#rBook").append(s);
    const img = s.querySelector("img"), load = (kind) => { img.src = `/api/${P(`images/${kind}/` + pg.key)}?w=1200`; return img.decode(); };
    s.done = false;
    s.ready = load("render").catch(() => { s.dataset.flat = "1"; s.querySelectorAll(".figspot").forEach((x) => x.remove()); if (rmOf(pg.key).length) rmDraw(s); return load("page"); }).catch(() => {}).then(() => { s.done = true; });
  }
  s.used = performance.now();
  return s;
}
/** Have the neighbours ready before they are asked for; what is far away is let go. */
function flipAhead() {
  const ids = flipIds(FLIP.now), n = READ.single ? 2 : 3, near = [];
  for (let k = 1; k <= n; k++) near.push(ids[ids.length - 1] + k, ids[0] - k);
  near.filter((i) => i >= 0 && i < READ.pages.length).forEach(flipSheet);
  const keep = new Set([...ids, ...near].map((i) => READ.pages[i] && READ.pages[i].key));
  [...FLIP.pool].filter(([k]) => !keep.has(k)).sort((a, b) => a[1].used - b[1].used).slice(0, Math.max(0, FLIP.pool.size - 14)).forEach(([k, s]) => { s.remove(); FLIP.pool.delete(k); });
}
/** The room for the book: down to the lower edge of the window, wherever the page is scrolled to. */
function flipRoom() {
  const box = $("#rPages"), h = Math.max(320, innerHeight - (box.getBoundingClientRect().top + scrollY) - 18);
  box.style.height = `${h}px`;
  return { w: box.clientWidth, h: h - 8 };
}
function flipSize(i) {
  const img = flipSheet(i).querySelector("img"), a = img.naturalWidth || 3, b = img.naturalHeight || 4, r = FLIP.room;
  const k = Math.min(r.h / b, (READ.single ? r.w : (r.w - 4) / 2) / a);
  return { w: a * k, h: b * k };
}
const flipCozy = () => SKIN.choice !== "clean";
const flipGap = () => (flipCozy() || READ.single ? 0 : 2);
/** How far the book lies from the middle: a cover alone is centred. */
const flipShift = (s) => (s.C !== undefined ? 0 : s.L === undefined ? -flipSize(s.R).w / 2 : s.R === undefined ? flipSize(s.L).w / 2 : 0);
function flipPut(i, side, dx) {
  const s = flipSheet(i), z = flipSize(i), g = flipGap();
  s.style.width = `${z.w}px`; s.style.height = `${z.h}px`;
  s.style.transform = `translateX(${(side === "L" ? -z.w - g : side === "R" ? g : -z.w / 2) + dx}px)`;
  s.dataset.side = side; s.classList.remove("off");
  return s;
}
function flipPlace(sides, dx = 0) { for (const k of ["L", "R", "C"]) if (sides[k] !== undefined) flipPut(sides[k], k, dx + flipShift(sides)); }
function flipHide(but = []) { const keep = new Set(but.map((i) => READ.pages[i].key)); FLIP.pool.forEach((s, k) => { if (!keep.has(k)) { s.classList.add("off"); s.style.opacity = ""; } }); }

/** The book lies open at `sides` and rests: words to select, hits, and the neighbours in the background. */
function flipRest(sides) {
  if (FLIP.run) { FLIP.run.leaf && FLIP.run.leaf.box.remove(); FLIP.run.casts.forEach((c) => c.remove()); FLIP.run = null; }
  FLIP.now = sides; FLIP.room = flipRoom();
  const ids = flipIds(sides); flipHide(ids);
  ids.forEach((i) => { flipSheet(i).style.opacity = ""; });
  flipPlace(sides); flipGrips();
  ids.forEach((i) => { const s = flipSheet(i); if (!s.worded) { s.worded = true; layWords(s, READ.pages[i]); } if (s.hl !== READ.hl) { s.hl = READ.hl; s.querySelectorAll(".hit").forEach((x) => x.remove()); markHits(s, READ.pages[i]); } });
  setTimeout(() => FLIP.now === sides && $("#rBook") && flipAhead(), 60);
}
/** Bring these pages onto the screen: with a turn, or at once where nobody could follow it. */
async function flipShow(ids, quick = false) {
  const to = flipSides(ids);
  if (FLIP.run && !FLIP.run.held && flipSame(FLIP.run.to, to)) { if (!FLIP.run.p.target) flipRun(1); return; }      // already on its way, or lifted by the mouse
  const ask = ++FLIP.ask, fast = performance.now() - FLIP.last < 170;
  FLIP.last = performance.now();
  if (FLIP.run) flipRest(FLIP.run.p.target ? FLIP.run.to : FLIP.run.from);
  FLIP.drag = null;
  if (flipSame(FLIP.now, to)) return flipRest(to);
  const sheets = ids.map(flipSheet), wait = $("#rWait");
  if (!sheets.every((s) => s.done)) {
    const slow = setTimeout(() => wait.classList.remove("hidden"), 250);
    await Promise.all(sheets.map((s) => s.ready)); clearTimeout(slow);
    if (ask !== FLIP.ask || !wait.isConnected) return;
  }
  wait.classList.add("hidden");
  const kind = FLIP.now && (READ.single ? FLIP.now.C !== undefined : FLIP.now.C === undefined);      // from one page to two: nothing to turn
  if (quick || fast || !kind || flipStill()) return flipRest(to);
  flipBegin(to); flipRun(1);
}

// ---- one turn: p runs from 0 (as it was) to 1 (turned); a hand or the clock moves it
function flipBegin(to) {
  const from = FLIP.now, dir = flipIds(to)[0] > flipIds(from)[0] ? 1 : -1;
  window.getSelection().removeAllRanges();
  FLIP.room = flipRoom();
  const run = { from, to, dir, casts: [], leaf: null, p: { at: 0, target: 0 }, cozy: flipCozy(), s0: flipShift(from), s1: flipShift(to) };
  FLIP.run = run;
  if (run.cozy) {
    const one = READ.single, low = dir > 0 ? to : from, high = dir > 0 ? from : to;
    // what lies under the leaf, and the two faces of the leaf itself
    run.under = one ? { C: low.C } : dir > 0 ? { L: from.L, R: to.R } : { L: to.L, R: from.R };
    run.leaf = flipLeaf(one ? high.C : high.R, one ? undefined : low.L);
    flipHide(flipIds(run.under));
    for (const side of one ? ["C"] : ["L", "R"]) if (run.under[side] !== undefined) { const c = el(`<i class="cast ${side}"></i>`); flipSheet(run.under[side]).append(c); run.casts.push(c); }
  } else flipHide([...flipIds(from), ...flipIds(to)]);
  flipSet(0);
  return run;
}
/** A leaf in strips. Every strip hangs on the one before it, so small turns add up to a curve. */
function flipLeaf(front, back) {
  const n = FLIP.STRIPS, a = flipSize(front), b = back === undefined ? a : flipSize(back), dpr = Math.min(2, devicePixelRatio || 1), dark = document.documentElement.dataset.theme === "dark";
  const box = el('<div class="leaf" aria-hidden="true"></div>'), strips = [];
  const draw = (i, z, k) => {
    const c = document.createElement("canvas"), g = c.getContext("2d"), w = z.w / n;
    c.width = Math.ceil((w + 2) * dpr); c.height = Math.ceil(z.h * dpr);
    g.fillStyle = "#fbfaf6"; g.fillRect(0, 0, c.width, c.height);
    const img = i === undefined ? null : flipSheet(i).querySelector("img");
    if (img && img.naturalWidth) { const f = img.naturalWidth / z.w; g.drawImage(img, (k * w - 1) * f, 0, (w + 2) * f, img.naturalHeight, 0, 0, c.width, c.height); }      // a pixel more on both sides: no seam
    if (dark) { g.fillStyle = "rgba(0,0,0,.12)"; g.fillRect(0, 0, c.width, c.height); }
    return c;
  };
  let hang = box;
  for (let k = 0; k < n; k++) {
    const s = el('<div class="strip3"><div class="face f"><i></i><i class="r"></i></div><div class="face b"><i></i><i class="r"></i></div></div>');
    s.children[0].prepend(draw(front, a, k)); s.children[1].prepend(draw(back, b, n - 1 - k));
    hang.append(s); hang = s; strips.push({ s, f: s.children[0].querySelectorAll("i"), b: s.children[1].querySelectorAll("i") });
  }
  $("#rBook").append(box);
  return { box, strips, a, b };
}
function flipSet(p) {
  const run = FLIP.run; if (!run) return;
  run.p.at = p;
  const mix = (a, b) => a + (b - a) * p, sh = mix(run.s0, run.s1);
  if (!run.cozy) {                                                     // straight: the old pages leave to one side, the new ones follow
    const W = FLIP.room.w * 0.5 + (READ.single ? 0 : FLIP.room.w * 0.25);
    flipPlace(run.from, -run.dir * p * W); flipPlace(run.to, run.dir * (1 - p) * W);
    flipIds(run.from).forEach((i) => { flipSheet(i).style.opacity = Math.max(0, 1 - 1.6 * p); });
    flipIds(run.to).forEach((i) => { flipSheet(i).style.opacity = Math.min(1, 1.6 * p); });
    return;
  }
  const one = READ.single, n = FLIP.STRIPS, L = FLIP.LAG, q = run.dir > 0 ? p : 1 - p, leaf = run.leaf;
  for (const side of ["L", "R", "C"]) if (run.under[side] !== undefined) flipPut(run.under[side], side, sh);
  const w = leaf.a.w + (leaf.b.w - leaf.a.w) * q, h = leaf.a.h + (leaf.b.h - leaf.a.h) * q, sw = w / n;
  Object.assign(leaf.box.style, { transform: `translateX(${sh - (one ? leaf.a.w / 2 : 0)}px)`, height: `${h}px`, opacity: one ? Math.max(0, Math.min(1, 2.2 - 2.4 * q)) : 1 });
  let before = 0; const lift = [];
  leaf.strips.forEach((x, k) => {
    // the outer edge goes first, the spine follows
    const lag = L * (1 - k / (n - 1)), u = Math.max(0, Math.min(1, p * (1 + L) - lag)), turn = -180 * (run.dir > 0 ? u : 1 - u);
    lift.push(Math.sin(-turn * Math.PI / 180));
    x.s.style.width = `${sw}px`; x.s.style.transform = `translateX(${k ? sw : 0}px) rotateY(${turn - before}deg)`; before = turn;
  });
  leaf.strips.forEach((x, k) => {                                      // the shade runs from strip to strip without a step: half way to each neighbour at the edges
    const a = (lift[k] + lift[Math.max(0, k - 1)]) / 2, b = (lift[k] + lift[Math.min(n - 1, k + 1)]) / 2;
    x.f[0].style.opacity = 0.34 * a; x.f[1].style.opacity = 0.34 * b; x.b[0].style.opacity = 0.2 * b; x.b[1].style.opacity = 0.2 * a;
  });
  const high = Math.sin(Math.PI * q);
  run.casts.forEach((c) => { c.style.opacity = high * (c.classList.contains("L") ? q : 1 - q * 0.6) * 0.9; });
}
/** Let the turn finish (1) or fall back (0) from where it is. */
function flipRun(target) {
  const run = FLIP.run; if (!run) return;
  run.p.target = target;
  const from = run.p.at, way = Math.abs(target - from), full = run.cozy ? 640 : 360, ms = Math.max(140, full * Math.sqrt(way)), t0 = performance.now();
  const ease = from === 0 && target === 1 ? (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2) : (x) => 1 - Math.pow(1 - x, 3);
  const step = (now) => {
    if (FLIP.run !== run || run.held || run.p.target !== target) return;
    if (!$("#rBook")) { FLIP.run = null; return; }
    const x = Math.max(0, Math.min(1, (now - t0) / ms));
    flipSet(from + (target - from) * ease(x));
    if (x < 1) requestAnimationFrame(step); else flipRest(target ? run.to : run.from);
  };
  requestAnimationFrame(step);
}

// ---- pulling a page: a grip at each outer edge for the mouse (the text stays free to be selected), a finger anywhere
function flipGrips() {
  const s = FLIP.now, box = $("#rPages"); if (!s || !box) return;
  const sh = flipShift(s), mid = box.clientWidth / 2, wide = (i) => flipSize(i).w;
  const right = mid + sh + (s.C !== undefined ? wide(s.C) / 2 : s.R !== undefined ? wide(s.R) : 0), left = mid + sh - (s.C !== undefined ? wide(s.C) / 2 : s.L !== undefined ? wide(s.L) : 0);
  const into = Math.max(18, wide(flipIds(s)[0]) * 0.06), ids = flipIds(s), h = Math.max(...ids.map((i) => flipSize(i).h));
  Object.assign($("#rGripL").style, { left: "0", width: `${Math.max(0, left + into)}px`, height: `${h}px` });
  Object.assign($("#rGripR").style, { left: `${right - into}px`, width: `${Math.max(0, box.clientWidth - right + into)}px`, height: `${h}px` });
  $("#rGripL").classList.toggle("hidden", ids[0] === 0); $("#rGripR").classList.toggle("hidden", ids[ids.length - 1] >= READ.pages.length - 1);
}
/** Take the page in hand. Only when the pages behind it are there already; otherwise a click still turns. */
function flipTake(dir) {
  if (FLIP.run) { if (FLIP.run.dir === dir && FLIP.run.p.target === 0) return FLIP.run; return null; }
  const ids = nextIds(dir); if (!ids || !FLIP.now || flipStill()) return null;
  if (!ids.map(flipSheet).every((s) => s.done)) return null;
  return flipBegin(flipSides(ids));
}
function flipPull(run, dx) {
  const w = run.cozy ? run.leaf.a.w : FLIP.room.w * (READ.single ? 0.5 : 0.75), way = Math.max(0, -dx * run.dir);
  return run.cozy ? Math.acos(Math.max(-1, 1 - way / w)) / Math.PI : Math.min(1, way / w);
}
function flipHands(box) {
  const start = (e, dir) => { FLIP.drag = { id: e.pointerId, x: e.clientX, y: e.clientY, dir, run: null, moved: false, v: 0, lx: e.clientX, lt: e.timeStamp }; };
  box.addEventListener("pointerdown", (e) => {
    if (e.button || FLIP.drag) return;
    const grip = e.target.closest(".pgrip");
    if (grip) { e.preventDefault(); grip.setPointerCapture(e.pointerId); start(e, grip.id === "rGripR" ? 1 : -1); }
    else if (e.pointerType === "touch" && !e.target.closest(".figspot") && !LOUPE.on) start(e, 0);
  });
  box.addEventListener("pointermove", (e) => {
    const d = FLIP.drag; if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (!d.moved) {
      if (Math.abs(dx) < (d.dir ? 4 : 12) || (!d.dir && (Math.abs(dy) > Math.abs(dx) || String(window.getSelection())))) return;
      if (!d.dir) d.dir = dx < 0 ? 1 : -1;
      d.moved = true; d.run = flipTake(d.dir);
      if (d.run) { d.run.held = true; d.base = d.run.p.at; box.classList.add("pulling"); }
    }
    if (e.timeStamp > d.lt) { d.v = 0.6 * (e.clientX - d.lx) / (e.timeStamp - d.lt) + 0.4 * d.v; d.lx = e.clientX; d.lt = e.timeStamp; }
    if (d.run && FLIP.run === d.run) flipSet(Math.max(d.base * 0.5, flipPull(d.run, dx)));
  });
  const end = (e) => {
    const d = FLIP.drag; if (!d || d.id !== e.pointerId) return;
    FLIP.drag = null; box.classList.remove("pulling");
    if (!d.moved) { if (d.dir && e.type === "pointerup") turn(d.dir); return; }
    if (!d.run) { if (d.dir && e.type === "pointerup") turn(d.dir); return; }
    if (FLIP.run !== d.run) return;
    d.run.held = false;
    const speed = e.timeStamp - d.lt < 90 ? -d.v * d.dir : 0, go_ = e.type === "pointerup" && (speed > 0.35 || (d.run.p.at > 0.36 && speed > -0.35));
    if (go_) { READ.at = flipIds(d.run.to)[0]; readLabels(); }
    flipRun(go_ ? 1 : 0);
  };
  box.addEventListener("pointerup", end); box.addEventListener("pointercancel", end);
  for (const [id, dir] of [["#rGripL", -1], ["#rGripR", 1]]) {                       // Cozy: the page lifts a little under the mouse
    $(id).addEventListener("pointerenter", (e) => { if (e.pointerType !== "mouse" || e.buttons || FLIP.run || !flipCozy()) return; const run = flipTake(dir); if (run) flipHover(run, 0.045); });
    $(id).addEventListener("pointerleave", () => { const r = FLIP.run; if (r && r.hover && !r.held && r.p.target === 0) flipRun(0); });
  }
}
function flipHover(run, to) {
  run.hover = true; const t0 = performance.now();
  const step = (now) => {
    if (FLIP.run !== run || run.held || run.p.target || !run.hover) return;
    const x = Math.max(0, Math.min(1, (now - t0) / 200)); flipSet(to * (1 - (1 - x) * (1 - x)));
    if (x < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
addEventListener("resize", () => { if (S.view === "read" && $("#rBook") && FLIP.now) { FLIP.ask++; flipRest(FLIP.run && FLIP.run.p.target ? FLIP.run.to : FLIP.now); } });
