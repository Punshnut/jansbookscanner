// The small markdown reader of the printable report: headings, nested lists, tables, bold, code.
import fs from "node:fs";
import vm from "node:vm";
const src = fs.readFileSync(new URL("../bookscan/web/report-print.js", import.meta.url), "utf8");
const ctx = { esc: (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])) };
vm.createContext(ctx); vm.runInContext(src + "\nthis.mdToHtml = mdToHtml;", ctx);
let ok = true;
const check = (name, cond) => { console.log((cond ? "OK   " : "FAIL ") + name); ok = ok && cond; };
const h = ctx.mdToHtml("# Title\n\nSome **bold** and `code` <b>\n\n## Part\n\n- one\n  - sub\n- two\n\n| A | B |\n|---|---|\n| 1 | 2 |\n");
check("heading", h.includes("<h1>Title</h1>") && h.includes("<h2>Part</h2>"));
check("bold, code and escaping", h.includes("<b>bold</b>") && h.includes("<code>code</code>") && h.includes("&lt;b&gt;"));
check("nested list", /<ul>\s*<li>one\s*<ul>\s*<li>sub<\/li>\s*<\/ul><\/li>\s*<li>two<\/li>\s*<\/ul>/.test(h.replace(/\n/g, "")));
check("table", h.includes("<th>A</th>") && h.includes("<td>2</td>"));
const real = ctx.mdToHtml("- Pages: **77** · page size: 2016x3043 px\n  - shots 15, 16\n- Check: **0 errors**\n");
check("report list lines", (real.match(/<li>/g) || []).length === 3);
console.log("Result:", ok ? "all ok" : "FAILED"); process.exit(ok ? 0 : 1);
