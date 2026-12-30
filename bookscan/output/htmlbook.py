"""One HTML file of the book: the full text with a table of contents, an anchor on every page and the pictures next to it.
Made from the full-text Markdown (a small subset: front matter, headings, lists, quotes, tables, bold, links, images), so the file
can be shared and read in any browser without an e-book reader. No scripts, no outside resources."""
from __future__ import annotations

import html
import re
from pathlib import Path
from . import stamp as STAMP
from ..core import persons as PE

PAGE = re.compile(r"^<!--\s*Page\s+(.+?)\s*-->$")
ANCHOR = re.compile(r'^<a id="([^"]+)"></a>$')
HEAD = re.compile(r"^(#{1,6})\s+(.*)$")
IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
BOLD = re.compile(r"\*\*(.+?)\*\*")
ITALIC = re.compile(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])")

CSS = ("body{font:17px/1.55 Georgia,'Times New Roman',serif;max-width:42em;margin:2em auto;padding:0 1em;color:#222;background:#fdfcf9}"
       "h1,h2,h3,h4{font-family:system-ui,sans-serif;line-height:1.25}.pg{float:right;margin-right:-4.5em;color:#999;font:12px system-ui,sans-serif}"
       "blockquote{margin:1em 0;padding:.2em 1em;border-left:3px solid #ccc;color:#555}table{border-collapse:collapse;margin:1em 0}"
       "td,th{border:1px solid #ccc;padding:.2em .5em}img{max-width:100%}a{color:#2a5db0}@media(max-width:60em){.pg{float:none;margin:0;display:block}}")


def _inline(text: str) -> str:
    t = html.escape(text, quote=False)
    t = IMAGE.sub(lambda m: f'<img src="{html.escape(m.group(2), quote=True)}" alt="{m.group(1)}">', t)
    t = LINK.sub(lambda m: f'<a href="{html.escape(m.group(2), quote=True)}">{m.group(1)}</a>', t)
    return ITALIC.sub(r"<em>\1</em>", BOLD.sub(r"<strong>\1</strong>", t))


def _front_matter(lines: list[str]) -> tuple[dict, list[str]]:
    if not lines or lines[0].strip() != "---":
        return {}, lines
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            meta = {}
            for row in lines[1:i]:
                k, _, v = row.partition(":")
                meta[k.strip()] = v.strip().strip('"')
            return meta, lines[i + 1:]
    return {}, lines


def convert(md: str, title: str = "") -> str:
    """The HTML document for the Markdown of a full text."""
    meta, lines = _front_matter(md.split("\n"))
    title = title or meta.get("title") or "Book"
    abbreviation = "S." if meta.get("language", "").lower()[:2] in ("de", "ge") else "p."
    out: list[str] = []
    para: list[str] = []
    quote: list[str] = []
    table: list[str] = []
    items: list[str] = []

    def flush():
        if para:
            out.append("<p>" + _inline(" ".join(para)) + "</p>")
            para.clear()
        if quote:
            out.append("<blockquote>" + "<br>".join(_inline(q) for q in quote) + "</blockquote>")
            quote.clear()
        if items:
            out.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>")
            items.clear()
        if table:
            rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in table if not re.fullmatch(r"[|\s:-]+", r)]
            out.append("<table>" + "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows) + "</table>")
            table.clear()

    for raw in lines:
        s = raw.strip()
        m = PAGE.match(s)
        if m:
            flush()
            label = m.group(1)
            out.append(f'<span class="pg" id="p-{html.escape(label, quote=True)}">{abbreviation} {html.escape(label)}</span>')
            continue
        a = ANCHOR.match(s)
        if a:
            flush()
            out.append(f'<a id="{html.escape(a.group(1), quote=True)}"></a>')
            continue
        if s.startswith("<!--"):
            continue
        h = HEAD.match(s)
        if h:
            flush()
            n = min(6, len(h.group(1)))
            out.append(f"<h{n}>{_inline(h.group(2))}</h{n}>")
        elif s.startswith(">"):
            if para or items or table:
                flush()
            quote.append(s.lstrip("> ").rstrip(" "))
        elif s.startswith("|"):
            if para or quote or items:
                flush()
            table.append(s)
        elif s.startswith("- "):
            if para or quote or table:
                flush()
            items.append(s[2:])
        elif s:
            if quote or table or items:
                flush()
            para.append(s)
        else:
            flush()
    flush()
    lang = {"deutsch": "de", "german": "de", "english": "en", "englisch": "en"}.get(meta.get("language", "").lower(), meta.get("language", "")[:2].lower())
    by = " - ".join(x for x in (", ".join(PE.of(meta) or PE.of(meta, "editor")), meta.get("year")) if x)
    head = f"<h1>{html.escape(title)}</h1>" + (f"<p><em>{html.escape(by)}</em></p>" if by else "")
    body = "\n".join(out)
    if body.startswith("<h1>"):                                      # the Markdown has its own title line
        body = body.split("</h1>", 1)[1]
    return (f'<!DOCTYPE html>\n<html lang="{lang or "en"}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="generator" content="{html.escape(STAMP.line())}">'
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head><body>{head}\n{body}\n</body></html>\n")


def write(md: str, path: Path, title: str = "") -> Path:
    path.write_text(convert(md, title), encoding="utf-8")
    return path
