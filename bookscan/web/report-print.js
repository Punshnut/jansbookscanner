/* The written reports (_report.md, _summary.md) as a printable page: a small markdown reader and a sheet laid out for paper. */
function mdInline(s) {
  return esc(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, "$1<i>$2</i>").replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, '<a href="$2">$1</a>');
}
function mdToHtml(md) {
  const out = [], rows = String(md).replace(/\r/g, "").split("\n"); let i = 0;
  while (i < rows.length) {
    const r = rows[i];
    if (!r.trim()) { i++; continue; }
    let m;
    if ((m = /^(#{1,4})\s+(.*)$/.exec(r))) { out.push(`<h${m[1].length}>${mdInline(m[2])}</h${m[1].length}>`); i++; continue; }
    if (/^---+\s*$/.test(r)) { out.push("<hr>"); i++; continue; }
    if (r.trim().startsWith("|") && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(rows[i + 1] || "")) {
      const cells = (x) => x.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = cells(r); i += 2; const body = [];
      while (i < rows.length && rows[i].trim().startsWith("|")) body.push(cells(rows[i++]));
      out.push(`<table><thead><tr>${head.map((c) => `<th>${mdInline(c)}</th>`).join("")}</tr></thead><tbody>${body.map((b) => `<tr>${b.map((c) => `<td>${mdInline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(r)) {                         // a list; two spaces of indent make a sub-list
      const stack = []; 
      while (i < rows.length && (m = /^(\s*)([-*]|\d+\.)\s+(.*)$/.exec(rows[i]))) {
        const depth = Math.floor(m[1].length / 2), tag = /\d/.test(m[2]) ? "ol" : "ul";
        while (stack.length > depth + 1) out.push(`</li></${stack.pop()}>`);
        if (stack.length === depth + 1) out.push("</li>"); else { out.push(`<${tag}>`); stack.push(tag); }
        out.push(`<li>${mdInline(m[3])}`); i++;
      }
      while (stack.length) out.push(`</li></${stack.pop()}>`);
      continue;
    }
    const para = [r]; i++;
    while (i < rows.length && rows[i].trim() && !/^(#{1,4}\s|\s*([-*]|\d+\.)\s|\||---)/.test(rows[i])) para.push(rows[i++]);
    out.push(`<p>${mdInline(para.join(" "))}</p>`);
  }
  return out.join("\n");
}
const PRINT_CSS = `@page{size:A4;margin:16mm 15mm}*{box-sizing:border-box}body{font:10.5pt/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;color:#111;background:#fff;margin:0}
h1{font-size:18pt;margin:0 0 4pt}h2{font-size:13pt;margin:16pt 0 4pt;padding-bottom:2pt;border-bottom:1px solid #999}h3{font-size:11pt;margin:10pt 0 2pt}h1,h2,h3,h4{break-after:avoid}
ul,ol{margin:4pt 0 4pt 16pt;padding:0}li{margin:2pt 0;break-inside:avoid}p{margin:4pt 0}code{font:9pt ui-monospace,Menlo,Consolas,monospace;background:#f1f1f1;padding:0 2pt;word-break:break-all}
table{border-collapse:collapse;width:100%;margin:6pt 0}th,td{border:1px solid #999;padding:3pt 5pt;text-align:left;vertical-align:top}th{background:#eee}tr{break-inside:avoid}thead{display:table-header-group}
a{color:#111;text-decoration:underline}hr{border:0;border-top:1px solid #999;margin:10pt 0}.foot{margin-top:18pt;font-size:8.5pt;color:#555}@media screen{body{max-width:190mm;margin:20px auto;padding:0 16px}}`;
/** Opens the report as a sheet laid out for paper and starts the print dialog. */
async function printReport(name) {
  const w = window.open("", "_blank"); if (!w) { toast(t("The browser blocked the new window"), "bad"); return; }
  try {
    const md = await (await fetch(`/api/${P("files/" + encodeURIComponent(name))}`)).text();
    w.document.write(`<!doctype html><meta charset="utf-8"><meta name="color-scheme" content="light"><title>${esc(name)}</title><style>${PRINT_CSS}</style>${mdToHtml(md)}<div class="foot">${esc(name)}</div>`);
    w.document.close(); w.focus(); setTimeout(() => w.print(), 250);
  } catch (e) { w.close(); toast(String(e.message || e), "bad"); }
}
/** Two buttons beside the file list: the quality report and the summary on paper. */
function paintReportPrint(names) {
  const f = $("#files"); if (!f) return;
  $("#rpW")?.remove();
  const mine = ["_report.md", "_summary.md"].map((s) => names.find((n) => n.endsWith(s))).filter(Boolean);
  if (!mine.length) return;
  const box = el(`<div class="row" id="rpW" style="margin-top:8px">${mine.map((n, k) => `<button class="b" data-n="${esc(n)}">${esc(n.endsWith("_report.md") ? t("Print the quality report") : t("Print the summary"))}</button>`).join("")}</div>`);
  f.after(box);
  box.querySelectorAll("button").forEach((b) => (b.onclick = () => printReport(b.dataset.n)));
}
