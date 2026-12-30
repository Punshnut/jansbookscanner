"""The book to hand on ("Vitrine"): one folder you can open by double-clicking index.html - in any browser, without a server or an
internet connection, from a stick, a share or a web space. Turn the pages, search the whole text with the hits marked on the page,
copy a citation of the page. Pictures are reduced to screen size, so the folder is much smaller than the PDFs."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import cv2

from ..core import persons as PE

TEXT = {
    "en": {"search": "Search the book", "page": "Page", "of": "of", "printed": "printed", "cite": "Copy citation", "copied": "Copied", "none": "No hits",
           "spread": "Two pages", "toc": "Chapters", "hits": "hits", "rights": "Rights", "unstated": "not stated",
           "note": "A digitised copy. Only pass on what you are allowed to.", "made": "Made with jansbookscanner"},
    "de": {"search": "Im Buch suchen", "page": "Seite", "of": "von", "printed": "gedruckt", "cite": "Zitat kopieren", "copied": "Kopiert", "none": "Keine Treffer",
           "spread": "Zwei Seiten", "toc": "Kapitel", "hits": "Treffer", "rights": "Rechte", "unstated": "nicht angegeben",
           "note": "Ein digitalisiertes Exemplar. Gib nur weiter, was du weitergeben darfst.", "made": "Erstellt mit jansbookscanner"},
    "es": {"search": "Buscar en el libro", "page": "Página", "of": "de", "printed": "impresa", "cite": "Copiar cita", "copied": "Copiado", "none": "Sin resultados",
           "spread": "Dos páginas", "toc": "Capítulos", "hits": "resultados", "rights": "Derechos", "unstated": "sin indicar",
           "note": "Una copia digitalizada. Comparte solo lo que tengas permiso de compartir.", "made": "Hecho con jansbookscanner"},
}


def _box(e: dict, h, canvas, bbox) -> list[int]:
    """hOCR box (pixels of the OCR image of the flat page) -> box on the page picture, in ten-thousandths of its width and height."""
    pl = e["place"]
    cw, ch = pl.get("canvas") or canvas
    fw, fh = e["flat_size"]
    sc = pl["scale"]
    sy = pl.get("scale_y", sc)
    _, _, pw, ph = h.page
    x0, y0, x1, y1 = bbox
    f = lambda v, o, n, s_, tot: int(round(10000 * (o + v / n * s_) / tot))      # noqa: E731
    return [f(x0, pl["dx"], pw, fw * sc, cw), f(y0, pl["dy"], ph, fh * sy, ch), f(x1, pl["dx"], pw, fw * sc, cw), f(y1, pl["dy"], ph, fh * sy, ch)]


def _picture(src: str, dst: Path, width: int, quality: int):
    img = cv2.imread(src, cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    if w > width:
        img = cv2.resize(img, (width, int(round(h * width / w))), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(dst), img, [cv2.IMWRITE_JPEG_QUALITY, quality, cv2.IMWRITE_JPEG_OPTIMIZE, 1])


def build(out: Path, meta: dict, pages: list, entries: list[dict], hocrs: dict, labels: list, canvas, outline: list | None = None,
          width: int = 1100, quality: int = 72, rtl: bool = False, links: list | None = None, made: bool = True) -> Path:
    """Writes the folder `out` (index.html, data.js, p/ pictures, w/ word boxes) and returns the path of index.html.

    Static viewer export. Data is shipped as script files, because browsers block fetch() on file:// URLs.
    """
    out = Path(out)
    shutil.rmtree(out, ignore_errors=True)
    (out / "p").mkdir(parents=True)
    (out / "w").mkdir()
    book_pages = []
    by_page: dict[int, list] = {}
    for lk in links or []:
        by_page.setdefault(lk.page, []).append(lk)
    for i, (pg, e) in enumerate(zip(pages, entries), 1):
        src = e["renders"].get("color") or e["renders"].get("gray")
        _picture(src, out / "p" / f"{i:04d}.jpg", width, quality)
        h = hocrs.get(pg.key)
        words, text = [], ""
        if h is not None:
            for w in h.words:
                if w[0]:
                    words.append([w[0]] + _box(e, h, canvas, w[2:6]))
            text = " ".join(w[0] for w in words)
            lk = [_box(e, h, canvas, l.bbox) + [l.target + 1] for l in by_page.get(i - 1, [])]          # clickable page numbers and references
            (out / "w" / f"{i:04d}.js").write_text(f"W({i},{json.dumps(words, ensure_ascii=False, separators=(',', ':'))},{json.dumps(lk)});", encoding="utf-8")
        lab = labels[i - 1][0] if i - 1 < len(labels) and labels[i - 1] else None
        book_pages.append({"l": lab, "t": text})
    lang = (meta.get("language") or "de")[:2]
    book = {"title": meta.get("title") or "", "author": PE.line(meta), "year": meta.get("year") or "", "rights": meta.get("rights") or "",
            "rtl": bool(rtl), "toc": [[t, i + 1] for t, i in (outline or [])], "pages": book_pages, "ui": {**TEXT.get(lang, TEXT["en"]), **({} if made else {"made": ""})}}
    (out / "data.js").write_text("const BOOK=" + json.dumps(book, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
    (out / "index.html").write_text(PAGE.replace("@@TITLE@@", (book["title"] or "Book").replace("<", "&lt;")), encoding="utf-8")
    return out / "index.html"


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>@@TITLE@@</title>
<style>
:root{--bg:#f6f2ea;--panel:#fffdf8;--fg:#1d2433;--dim:#6f7482;--acc:#23407a;--line:#ddd4c2}
@media(prefers-color-scheme:dark){:root{--bg:#15171d;--panel:#1d2028;--fg:#ebe6da;--dim:#9299a8;--acc:#8fb0f2;--line:#343a47}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--panel);border-bottom:1px solid var(--line);display:flex;gap:10px;flex-wrap:wrap;align-items:center;padding:8px 14px}
header h1{font:600 18px Georgia,serif;margin:0 8px 0 0}input,select,button{font:inherit;color:var(--fg);background:var(--bg);border:1px solid var(--line);border-radius:3px;padding:5px 9px}
button{cursor:pointer}input#q{min-width:200px}input#n{width:64px}main{display:flex;gap:14px;padding:14px;justify-content:center;align-items:flex-start}
#view{display:flex;gap:6px;justify-content:center;flex:1}.pg{position:relative;background:#fff;box-shadow:0 1px 8px rgba(0,0,0,.25);max-width:100%}.pg img{display:block;width:100%}
.lk{position:absolute;border-bottom:1px dotted var(--acc);cursor:pointer}.lk:hover{background:rgba(35,64,122,.18)}
.hit{position:absolute;background:rgba(255,214,0,.4);mix-blend-mode:multiply;border-radius:2px}
#res{width:300px;max-height:calc(100vh - 90px);overflow:auto;background:var(--panel);border:1px solid var(--line);border-radius:3px;display:none}
#res div{padding:7px 10px;border-bottom:1px solid var(--line);cursor:pointer;font-size:13px}#res div:hover{background:var(--bg)}#res b{color:var(--acc)}
footer{text-align:center;color:var(--dim);font-size:12px;padding:18px}.sp{flex:1}
@media(max-width:800px){main{flex-direction:column}#res{width:100%}}
</style></head><body>
<header><h1 id="ti"></h1><button id="pv">&lsaquo;</button><input id="n" type="number" min="1"><span id="of"></span><button id="nx">&rsaquo;</button>
<select id="toc"></select><button id="sp"></button><span class="sp"></span><input id="q" type="search"><span id="cnt"></span><button id="ci"></button></header>
<main><div id="view"></div><div id="res"></div></main><footer id="ft"></footer>
<script src="data.js"></script>
<script>
const U=BOOK.ui,P=BOOK.pages,N=P.length,$=s=>document.querySelector(s),pad=i=>String(i).padStart(4,"0");
const WORDS={},LINKS={};function W(i,w,l){WORDS[i]=w;LINKS[i]=l||[];(W.cb[i]||[]).forEach(f=>f());W.cb[i]=[]}W.cb={};
function words(i,f){if(WORDS[i])return f();(W.cb[i]=W.cb[i]||[]).push(f);const s=document.createElement("script");s.src="w/"+pad(i)+".js";s.onerror=()=>f();document.head.append(s)}
let cur=1,two=false,hl=[];
const norm=s=>s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g,"");
function show(i){cur=Math.max(1,Math.min(N,i));const list=two?(cur%2===0?[cur,cur+1]:[cur-1,cur].filter(x=>x>=1)):[cur];
 $("#view").innerHTML="";if(BOOK.rtl)list.reverse();list.filter(x=>x<=N).forEach(x=>{const d=document.createElement("div");d.className="pg";d.style.width=(two?48:70)+"%";d.innerHTML='<img alt="" src="p/'+pad(x)+'.jpg">';$("#view").append(d);
  words(x,()=>{(WORDS[x]||[]).forEach(w=>{if(hl.some(t=>norm(w[0]).includes(t))){const b=document.createElement("i");b.className="hit";b.style.cssText="left:"+w[1]/100+"%;top:"+w[2]/100+"%;width:"+(w[3]-w[1])/100+"%;height:"+(w[4]-w[2])/100+"%";d.append(b)}});(LINKS[x]||[]).forEach(l=>{const a=document.createElement("a");a.className="lk";a.href="#"+l[4];a.style.cssText="left:"+l[0]/100+"%;top:"+l[1]/100+"%;width:"+(l[2]-l[0])/100+"%;height:"+(l[3]-l[1])/100+"%";a.onclick=e=>{e.preventDefault();show(l[4])};d.append(a)})})});
 $("#n").value=cur;$("#of").textContent=U.of+" "+N+(P[cur-1].l?" ("+U.printed+" "+P[cur-1].l+")":"");history.replaceState(null,"","#"+cur);scrollTo(0,0)}
function search(){const q=norm($("#q").value.trim());hl=q?q.split(/\s+/).filter(Boolean):[];const r=$("#res");
 if(!hl.length){r.style.display="none";$("#cnt").textContent="";show(cur);return}
 const out=[];P.forEach((p,i)=>{const t=norm(p.t);if(hl.every(w=>t.includes(w))){const k=t.indexOf(hl[0]);out.push([i+1,p.t.slice(Math.max(0,k-40),k+70)])}});
 r.style.display="block";$("#cnt").textContent=out.length+" "+U.hits;
 r.innerHTML=out.length?out.slice(0,300).map(o=>'<div data-i="'+o[0]+'"><b>'+(P[o[0]-1].l||o[0])+'</b> '+o[1].replace(/</g,"&lt;")+'</div>').join(""):"<div>"+U.none+"</div>";
 show(out.length?out[0][0]:cur)}
$("#res").onclick=e=>{const d=e.target.closest("div[data-i]");if(d)show(+d.dataset.i)};
let tm;$("#q").oninput=()=>{clearTimeout(tm);tm=setTimeout(search,250)};
$("#pv").onclick=()=>show(cur-(two?2:1));$("#nx").onclick=()=>show(cur+(two?2:1));$("#n").onchange=e=>show(+e.target.value);
$("#sp").onclick=()=>{two=!two;show(cur)};
$("#toc").onchange=e=>{if(e.target.value)show(+e.target.value)};
$("#ci").onclick=()=>{const t=BOOK.author+(BOOK.year?" ("+BOOK.year+")":"")+": "+BOOK.title+", "+U.page+" "+(P[cur-1].l||cur)+".";navigator.clipboard&&navigator.clipboard.writeText(t);$("#ci").textContent=U.copied;setTimeout(()=>$("#ci").textContent=U.cite,1200)};
document.addEventListener("keydown",e=>{if(/INPUT|SELECT/.test(document.activeElement.tagName)){if(e.key==="Escape")document.activeElement.blur();return}
 const fw=BOOK.rtl?"ArrowLeft":"ArrowRight",bk=BOOK.rtl?"ArrowRight":"ArrowLeft";
 if(e.key===fw||e.key==="PageDown"){show(cur+(two?2:1))}else if(e.key===bk||e.key==="PageUp"){show(cur-(two?2:1))}else if(e.key==="Home"){show(1)}else if(e.key==="End"){show(N)}else if(e.key==="/"){e.preventDefault();$("#q").focus()}});
$("#ti").textContent=BOOK.title||"";document.title=BOOK.title||document.title;$("#q").placeholder=U.search;$("#sp").textContent=U.spread;$("#ci").textContent=U.cite;
$("#toc").innerHTML='<option value="">'+U.toc+"</option>"+BOOK.toc.map(t=>'<option value="'+t[1]+'">'+t[0].replace(/</g,"&lt;")+"</option>").join("");$("#toc").style.display=BOOK.toc.length?"":"none";
$("#ft").textContent=U.rights+": "+(BOOK.rights||U.unstated)+" - "+U.note+(U.made?" - "+U.made:"");
show(+(location.hash.slice(1))||1);
</script></body></html>
"""
