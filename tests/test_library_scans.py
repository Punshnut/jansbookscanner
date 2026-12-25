"""Search: the scans of one book give one hit per page, the others are named."""
from bookscan.output.library import one_per_book


def main():
    hits = [{"project": "Book", "page": "12", "snippet": "the quick fox"}, {"project": "Book_2", "page": "12", "snippet": "The quick fox"},
            {"project": "Other", "page": "12", "snippet": "the quick fox"}, {"project": "Book_2", "page": "13", "snippet": "again"},
            {"project": "Book", "page": "note", "snippet": "n"}]
    group = {"Book": "g", "Book_2": "g", "Other": "o"}.get
    out = one_per_book(hits, group)
    assert [h["project"] for h in out] == ["Book", "Other", "Book_2", "Book"], out
    assert out[0]["also"] == ["Book_2"] and "also" not in out[1]
    print("one hit per book ok")


if __name__ == "__main__":
    main()


def chunk_keys():
    from bookscan.output import fulltext_extras as FX
    md = "# T\n\n<!-- Page 1 -->\n\n## One\n\nfirst text\n\n<!-- Page 2 -->\n\nsecond text\n"
    rows = FX.chunks(md, "T", ["s000001_L", "s000001_R"])
    assert [(r["page"], r["key"], r["pos"]) for r in rows] == [("1", "s000001_L", 1), ("2", "s000001_R", 2)], rows
    assert "key" not in FX.chunks(md, "T")[0]
    print("chunks name their page ok")


chunk_keys()


def html_book():
    from bookscan.output import htmlbook as H
    md = "---\ntitle: \"T <x>\"\nlanguage: \"deutsch\"\n---\n\n# T <x>\n\n- [One](#one-1) (3)\n\n<!-- Page 3 -->\n\n<a id=\"one-1\"></a>\n## One\n\nA **bold** line\nand more.\n\n> note\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n"
    h = H.convert(md)
    for need in ('<title>T &lt;x&gt;</title>', 'id="p-3">S. 3<', '<a id="one-1"></a>', '<h2>One</h2>', '<strong>bold</strong>', '<blockquote>note</blockquote>', '<td>2</td>', '<a href="#one-1">One</a>'):
        assert need in h, need
    assert h.count("<h1>") == 1 and "<script" not in h
    print("html book ok")


html_book()
