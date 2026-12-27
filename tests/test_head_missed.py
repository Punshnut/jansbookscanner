"""A running head the page analysis missed (page of figures) is held like the heads that were found: head and body anchors may not mix."""
from types import SimpleNamespace as NS

from bookscan.imaging.layout import _anchor_side

CW, CH, HEAD, GAP = 2000, 2800, 124, 120


def feat(head_found, first):
    """A page with a head at HEAD and the body GAP below it; 'first' is the top of the first line the analysis saw."""
    tb = [140, first, 1500, 2500]
    m = {"ptype": "text", "mode": "normal", "W": 2000, "H": 2800, "pitch": 50.0, "text_box": tb,
         "header": [140, HEAD, 1500, HEAD + 30] if head_found else None,
         "body_box": [140, HEAD + GAP, 1500, 2500] if head_found else tb}
    return {"measure": m, "model": {"edges": {}}}


def test_missed_head_is_held_like_found_heads():
    pages = [NS(key=f"s{i}_R", part="R") for i in range(20)]
    feats = {p.key: feat(i % 2 == 0, HEAD) for i, p in enumerate(pages)}          # half found, half missed (first line = the head)
    place = _anchor_side(pages, feats, CW, CH)
    tops = [HEAD + place[p.key]["dy"] for p in pages]
    assert max(tops) - min(tops) < 2, tops                                         # the head stands on one place, found or not


def test_first_line_far_from_the_heads_is_not_taken_for_one():
    pages = [NS(key=f"s{i}_R", part="R") for i in range(20)]
    feats = {p.key: feat(i % 2 == 0, HEAD) for i, p in enumerate(pages)}
    feats[pages[1].key] = feat(False, 40)                                         # something at the paper edge, far above where heads stand
    place = _anchor_side(pages, feats, CW, CH)
    tops = [HEAD + place[p.key]["dy"] for i, p in enumerate(pages) if i != 1]
    assert max(tops) - min(tops) < 2


if __name__ == "__main__":
    test_missed_head_is_held_like_found_heads()
    test_first_line_far_from_the_heads_is_not_taken_for_one()
    print("ok")
