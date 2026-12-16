"""Tags a finished PDF so that screen readers know what is what: each page's recognised text is a paragraph in reading order,
the page picture underneath is decoration, and every printed picture is a figure with a description."""
from __future__ import annotations

import pikepdf
from pikepdf import Array, Dictionary, Name, String


def _mark(pdf: pikepdf.Pdf, page) -> bool:
    """Puts the page's images into "artifact" brackets and its text layer (a form) into a paragraph bracket.
    True if the page has text."""
    found = page.obj.get("/Resources", {}).get("/XObject", {})
    out, has_text = [], False
    for operands, operator in pikepdf.parse_content_stream(page):
        inside = None
        if str(operator) == "Do" and str(operands[0]) in found:
            inside = "image" if found[str(operands[0])].get("/Subtype") == Name.Image else "text"
        if inside == "image":
            out.append(([Name.Artifact], pikepdf.Operator("BMC")))
        elif inside == "text":
            out.append(([Name.P, Dictionary(MCID=0)], pikepdf.Operator("BDC")))
            has_text = True
        out.append((operands, operator))
        if inside:
            out.append(([], pikepdf.Operator("EMC")))
    page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
    return has_text


def tag(pdf: pikepdf.Pdf, descriptions: list[list[str]]):
    """descriptions: per page, the texts describing its pictures. Call after all pages and text layers are in place."""
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
    document = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document, P=root, K=Array([])))
    parents = []
    for i, page in enumerate(pdf.pages):
        if _mark(pdf, page):
            paragraph = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.P, P=document, Pg=page.obj, K=0))
            document.K.append(paragraph)
            page.obj.StructParents = len(parents) // 2
            parents += [len(parents) // 2, pdf.make_indirect(Array([paragraph]))]
        for text in descriptions[i] if i < len(descriptions) else []:
            document.K.append(pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure, P=document, Pg=page.obj, Alt=String(text))))
        page.obj.Tabs = Name.S
    root.K = Array([document])
    root.ParentTree = pdf.make_indirect(Dictionary(Nums=Array(parents)))
    root.ParentTreeNextKey = len(parents) // 2
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = Dictionary(Marked=True)
