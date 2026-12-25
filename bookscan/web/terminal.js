"use strict";
// The terminal of jbs, mirrored in the browser: read-only, the same text, with colours, carriage returns and progress bars
// drawn the way a terminal draws them. The server keeps the latest text (core/termlog.py); this panel asks for what is new.

const TERM = { seq: 0, lines: [[]], row: 0, col: 0, style: "", open: false, follow: true, timer: null, unread: 0, dirty: new Set(), filter: "", kind: "" };
const TERM_MAX = 30000;                                                  // lines kept in the page
const ANSI16 = ["k", "r", "g", "y", "b", "m", "c", "w"];

/** Apply one SGR code list (the numbers of ESC[...m) to the current style, kept as a short string of class names. */
function termSgr(codes) {
  let st = new Set(TERM.style.split(" ").filter(Boolean));
  const drop = (re) => { for (const c of [...st]) if (re.test(c)) st.delete(c); };
  const list = codes.length ? codes : [0];
  for (let i = 0; i < list.length; i++) {
    const n = list[i];
    if (n === 0) st = new Set();
    else if (n === 1) st.add("tb"); else if (n === 2) st.add("td"); else if (n === 3) st.add("ti"); else if (n === 4) st.add("tu"); else if (n === 7) st.add("tr");
    else if (n === 22) { st.delete("tb"); st.delete("td"); } else if (n === 23) st.delete("ti"); else if (n === 24) st.delete("tu"); else if (n === 27) st.delete("tr");
    else if (n >= 30 && n <= 37) { drop(/^f/); st.add("f" + ANSI16[n - 30]); }
    else if (n >= 90 && n <= 97) { drop(/^f/); st.add("fb" + ANSI16[n - 90]); }
    else if (n === 39) drop(/^f/);
    else if (n >= 40 && n <= 47) { drop(/^g/); st.add("g" + ANSI16[n - 40]); }
    else if (n >= 100 && n <= 107) { drop(/^g/); st.add("gb" + ANSI16[n - 100]); }
    else if (n === 49) drop(/^g/);
    else if (n === 38 || n === 48) {                                      // 38;5;n or 38;2;r;g;b: the nearest of the 16, good enough for a mirror
      const kind = list[i + 1];
      let rgb = null;
      if (kind === 5) { rgb = list[i + 2]; i += 2; } else if (kind === 2) { rgb = [list[i + 2], list[i + 3], list[i + 4]]; i += 4; }
      const cls = termNear(rgb, n === 38 ? "f" : "g");
      drop(n === 38 ? /^f/ : /^g/); if (cls) st.add(cls);
    }
  }
  TERM.style = [...st].join(" ");
}
/** A colour of the 256 or true colour palette as the closest of the 16 named ones. */
function termNear(c, pre) {
  if (c == null) return "";
  let r, g, b;
  if (Array.isArray(c)) [r, g, b] = c;
  else if (c < 16) return pre + (c < 8 ? "" : "b") + ANSI16[c % 8];
  else if (c >= 232) { r = g = b = 8 + (c - 232) * 10; }
  else { const k = c - 16; r = Math.floor(k / 36) * 51; g = Math.floor((k % 36) / 6) * 51; b = (k % 6) * 51; }
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
  if (mx - mn < 40) return mx < 70 ? "" : pre + (mx > 190 ? "bw" : "bk");
  const hue = r >= g && r >= b ? (g > b + 40 && g > r * 0.55 ? "y" : b > g + 40 && b > r * 0.6 ? "m" : "r") : g >= r && g >= b ? (b > r + 40 && b > g * 0.6 ? "c" : "g") : (r > g + 40 && r > b * 0.6 ? "m" : g > r + 40 && g > b * 0.6 ? "c" : "b");
  return pre + (mx > 200 ? "b" : "") + hue;
}

function termLine(i) { while (TERM.lines.length <= i) TERM.lines.push([]); return TERM.lines[i]; }
function termPut(ch) {
  const line = termLine(TERM.row);
  while (line.length < TERM.col) line.push([" ", ""]);
  line[TERM.col] = [ch, TERM.style]; TERM.col++; TERM.dirty.add(TERM.row);
}
/** Feed a piece of terminal text through a very small terminal: \r \n \b, cursor up/down, erase in line, colours. */
function termFeed(text) {
  const re = /\x1b\[([0-9;?]*)([A-Za-z])|\x1b[()][0-9A-B]|\x1b[=>78]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|([\s\S])/gu;
  let m;
  while ((m = re.exec(text))) {
    if (m[2]) {
      const arg = m[1].replace("?", ""), nums = arg ? arg.split(";").map((x) => parseInt(x || "0", 10)) : [];
      const n = nums[0] || 1;
      if (m[2] === "m") termSgr(nums);
      else if (m[2] === "A") TERM.row = Math.max(0, TERM.row - n);
      else if (m[2] === "B") { TERM.row += n; termLine(TERM.row); }
      else if (m[2] === "C") TERM.col += n; else if (m[2] === "D") TERM.col = Math.max(0, TERM.col - n);
      else if (m[2] === "G") TERM.col = Math.max(0, (nums[0] || 1) - 1);
      else if (m[2] === "K") { const l = termLine(TERM.row), mode = nums[0] || 0; if (mode === 0) l.length = Math.min(l.length, TERM.col); else if (mode === 1) for (let i = 0; i < TERM.col && i < l.length; i++) l[i] = [" ", ""]; else l.length = 0; TERM.dirty.add(TERM.row); }
      else if (m[2] === "J" && (nums[0] || 0) >= 2) { TERM.lines = [[]]; TERM.row = TERM.col = 0; TERM.all = true; }
      continue;
    }
    const ch = m[3]; if (ch === undefined) continue;
    if (ch === "\n") { TERM.row++; TERM.col = 0; termLine(TERM.row); TERM.dirty.add(TERM.row - 1); }
    else if (ch === "\r") TERM.col = 0;
    else if (ch === "\b") TERM.col = Math.max(0, TERM.col - 1);
    else if (ch === "\t") { do termPut(" "); while (TERM.col % 8); }
    else if (ch >= " " || ch === "\u00a0") termPut(ch);
  }
  if (TERM.lines.length > TERM_MAX) { const cut = TERM.lines.length - TERM_MAX; TERM.lines.splice(0, cut); TERM.row = Math.max(0, TERM.row - cut); TERM.all = true; }
}

/** One line of cells as HTML: neighbours with the same style share a span. */
function termHtml(cells) {
  let out = "", cur = null, buf = "";
  const flush = () => { if (buf) out += cur ? `<span class="${cur}">${esc(buf)}</span>` : esc(buf); buf = ""; };
  for (const [c, s] of cells) { if (s !== cur) { flush(); cur = s; } buf += c; }
  flush(); return out || "\u200b";
}

function termDraw() {
  const box = document.querySelector("#termBody"); if (!box) return;
  const stick = TERM.follow || box.scrollHeight - box.scrollTop - box.clientHeight < 8;
  if (TERM.all || box.children.length > TERM.lines.length) {
    box.replaceChildren(...TERM.lines.map((l, i) => { const d = document.createElement("div"); d.className = "tl"; d.dataset.i = i; d.innerHTML = termHtml(l); return d; }));
  } else {
    for (const i of TERM.dirty) {
      let d = box.children[i];
      while (!d && box.children.length <= i) { const n = document.createElement("div"); n.className = "tl"; box.append(n); d = box.children[i]; }
      if (d) d.innerHTML = termHtml(TERM.lines[i] || []);
    }
    while (box.children.length < TERM.lines.length) { const n = document.createElement("div"); n.className = "tl"; n.innerHTML = termHtml(TERM.lines[box.children.length]); box.append(n); }
  }
  TERM.all = false; TERM.dirty.clear(); termFilter();
  if (stick) box.scrollTop = box.scrollHeight;
  const empty = document.querySelector("#termEmpty"); if (empty) empty.classList.toggle("hidden", TERM.lines.some((l) => l.length));
  const jump = document.querySelector("#termJump"); if (jump) jump.classList.add("hidden");
}
const TERMKIND = { error: /error|traceback|exception|failed|abort|fehler/, warn: /warn|skipped|not found|missing|could not|uncertain/, task: /export|ocr|check|process|job|backup|survey|repair|queue|import|render|straighten/ };
function termFilter() {
  const box = document.querySelector("#termBody"); if (!box) return;
  const q = TERM.filter.toLowerCase(), kind = TERMKIND[TERM.kind];
  for (const d of box.children) { const x = d.textContent.toLowerCase(); d.classList.toggle("hidden", (!!q && !x.includes(q)) || (!!kind && !kind.test(x))); }
}

async function termPoll() {
  let r; try { r = await api("terminal?since=" + TERM.seq); } catch { return; }
  if (r.reset) { TERM.lines = [[]]; TERM.row = TERM.col = 0; TERM.style = ""; TERM.all = true; }
  if (r.text) {
    termFeed(r.text);
    if (!TERM.open) { TERM.unread += (r.text.match(/\n/g) || []).length; termBadge(); }
    else termDraw();
  } else if (r.reset && TERM.open) termDraw();
  TERM.seq = r.seq;
}
function termBadge() {
  const b = document.querySelector("#termBtn"); if (!b) return;
  b.classList.toggle("on", TERM.open); b.dataset.unread = TERM.unread && !TERM.open ? "1" : "";
}
function termSchedule() { clearTimeout(TERM.timer); TERM.timer = setTimeout(async () => { if (!document.hidden) await termPoll(); termSchedule(); }, TERM.open ? 1000 : 5000); }

function termToggle(on) {
  TERM.open = on == null ? !TERM.open : on;
  let p = document.querySelector("#termPanel");
  if (TERM.open && !p) {
    p = document.createElement("aside"); p.id = "termPanel"; p.setAttribute("aria-label", t("Terminal"));
    p.innerHTML = `<div class="thead" id="termGrip" title="${esc(t("Drag to change the height"))}"><b>${esc(t("Terminal"))}</b><span class="hint">${esc(t("a mirror of the terminal where jbs runs, read-only"))}</span><span class="sp"></span>
      <select id="termKind" aria-label="${esc(t("Kind of line"))}"><option value="">${esc(t("All lines"))}</option><option value="error">${esc(t("Errors"))}</option><option value="warn">${esc(t("Warnings"))}</option><option value="task">${esc(t("Tasks"))}</option></select>
      <input id="termFind" type="search" placeholder="${esc(t("Filter lines"))}" aria-label="${esc(t("Filter lines"))}">
      <button class="b sm" id="termFollow" aria-pressed="true">${esc(t("Follow"))}</button><button class="b sm" id="termCopy">${esc(t("Copy"))}</button><button class="b sm" id="termClear">${esc(t("Clear"))}</button><button class="b sm" id="termNotes">${esc(t("Messages"))}</button><button class="b sm ic" id="termClose" aria-label="${esc(t("Close"))}">×</button></div>
      <div id="termBody" class="tbody" tabindex="0" role="log" aria-live="off"></div><div id="termEmpty" class="tempty hidden">${esc(t("Nothing printed yet in this run of jbs."))}</div><button class="b sm hidden" id="termJump">${esc(t("Jump to the end"))}</button>`;
    document.body.append(p);
    const h = +localStorage.getItem("termH") || 280; p.style.height = h + "px"; document.documentElement.style.setProperty("--termh", h + "px");
    const body = p.querySelector("#termBody");
    body.onscroll = () => { const atEnd = body.scrollHeight - body.scrollTop - body.clientHeight < 8; TERM.follow = atEnd; p.querySelector("#termFollow").setAttribute("aria-pressed", atEnd); p.querySelector("#termJump").classList.toggle("hidden", atEnd); };
    p.querySelector("#termFollow").onclick = () => { TERM.follow = true; body.scrollTop = body.scrollHeight; };
    p.querySelector("#termJump").onclick = () => { TERM.follow = true; body.scrollTop = body.scrollHeight; };
    p.querySelector("#termNotes").onclick = () => toggleDrawer(true);
    p.querySelector("#termClose").onclick = () => termToggle(false);
    p.querySelector("#termClear").onclick = () => { TERM.lines = [[]]; TERM.row = TERM.col = 0; TERM.all = true; termDraw(); };
    p.querySelector("#termCopy").onclick = () => navigator.clipboard.writeText(TERM.lines.map((l) => l.map((c) => c[0]).join("").replace(/\s+$/, "")).join("\n").replace(/\n+$/, "\n")).then(() => toast(t("Copied"), "ok"));
    p.querySelector("#termKind").onchange = (e) => { TERM.kind = e.target.value; termFilter(); };
    p.querySelector("#termFind").oninput = (e) => { TERM.filter = e.target.value; termFilter(); };
    const grip = p.querySelector("#termGrip");                                    // drag the head to change the height
    grip.onpointerdown = (e) => {
      if (e.target.closest("button,input")) return;
      const y0 = e.clientY, h0 = p.offsetHeight; grip.setPointerCapture(e.pointerId);
      grip.onpointermove = (m) => { const h = Math.max(120, Math.min(innerHeight - 140, h0 + y0 - m.clientY)); p.style.height = h + "px"; document.documentElement.style.setProperty("--termh", h + "px"); localStorage.setItem("termH", Math.round(h)); };
      grip.onpointerup = () => { grip.onpointermove = grip.onpointerup = null; };
    };
    TERM.all = true;
  }
  if (p) p.classList.toggle("hidden", !TERM.open);
  document.body.classList.toggle("term-open", TERM.open);
  if (TERM.open) { TERM.unread = 0; TERM.follow = true; TERM.all = true; termPoll().then(termDraw); }
  termBadge(); termSchedule();
}

(function () {
  if (EMBED) return;                                                              // a pane inside a tab has no terminal of its own
  const menu = document.querySelector("#menuBtn"); if (!menu) return;
  const b = document.createElement("button"); b.id = "termBtn"; b.className = "chip termBtn"; b.setAttribute("aria-pressed", "false");
  const label = () => { b.title = t("Terminal") + "  (Ctrl+`)"; b.setAttribute("aria-label", t("Terminal")); };
  b.innerHTML = `<svg class="ico" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 5h16v14H4zM7 10l3 2.5L7 15M12 15h5"/></svg>`;
  menu.parentNode.insertBefore(b, menu); label();
  b.onclick = () => { termToggle(); b.setAttribute("aria-pressed", TERM.open); };
  document.addEventListener("keydown", (e) => { if (e.ctrlKey && e.key === "`") { e.preventDefault(); termToggle(); b.setAttribute("aria-pressed", TERM.open); } });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && TERM.open && document.activeElement && document.activeElement.closest("#termPanel")) termToggle(false); });
  termPoll().then(termSchedule);
})();
