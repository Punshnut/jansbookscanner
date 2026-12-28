"""The "wavy" finding looks at the typical line, not at the sum of all lines of the page."""
import sys

from bookscan.output.verify import page_issues

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


def page(rms, typical):
    return {"ok": True, "key": "s1_R", "model": {"pose": {}, "n_lines": 30, "rms": rms, "rms_typical": typical, "edges": {}},
            "measure": {"ptype": "text", "mode": "normal", "W": 1800, "H": 2600, "pictures": 0.0, "text_box": [100, 100, 1700, 2500]}, "light": {}}


codes = lambda f: [c for _, c, _ in page_issues(f, {}, None)]      # noqa: E731
check("a listing on the page (large sum, straight lines) is no waviness", "wavy_lines" not in codes(page(48.0, 0.8)))
check("lines that are really off are", "wavy_lines" in codes(page(3.3, 2.9)))
check("older results without the typical value use the sum", "wavy_lines" in codes(page(3.3, 0.0)) and "wavy_lines" not in codes(page(1.2, 0.0)))
tall = page(1.0, 0.8)
tall["measure"]["H"] = 3100
tall["model"]["edges"] = {"top": False, "bottom": False}
check("a guessed height is no reason to report the size", "size_deviates" not in [c for _, c, _ in page_issues(tall, {}, (1800.0, 2600.0))])
tall["model"]["edges"] = {"top": True, "bottom": True}
check("a measured one is", "size_deviates" in [c for _, c, _ in page_issues(tall, {}, (1800.0, 2600.0))])
check("one the layout evens out is not", "size_deviates" not in [c for _, c, _ in page_issues(tall, {}, (1800.0, 2600.0), (1.0, 2600.0 / tall["measure"]["H"]))])
sys.exit(0 if ok else 1)
