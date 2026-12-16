"""A sample book to try the program without a scanner: four double pages of the opening of "Alice's Adventures in Wonderland"
(Lewis Carroll, 1865, public domain), drawn as photos of an open book. They go through the real pipeline: import, straightening,
text recognition, export."""
from __future__ import annotations

import tempfile
from pathlib import Path
from .log import swallowed

TITLE = "Alice's Adventures in Wonderland (sample)"
TEXT = """Alice was beginning to get very tired of sitting by her sister on the bank, and of having nothing to do: once or twice she had peeped into the book her sister was reading, but it had no pictures or conversations in it, "and what is the use of a book," thought Alice "without pictures or conversations?"
So she was considering in her own mind (as well as she could, for the hot day made her feel very sleepy and stupid), whether the pleasure of making a daisy-chain would be worth the trouble of getting up and picking the daisies, when suddenly a White Rabbit with pink eyes ran close by her.
There was nothing so very remarkable in that; nor did Alice think it so very much out of the way to hear the Rabbit say to itself, "Oh dear! Oh dear! I shall be late!" (when she thought it over afterwards, it occurred to her that she ought to have wondered at this, but at the time it all seemed quite natural); but when the Rabbit actually took a watch out of its waistcoat-pocket, and looked at it, and then hurried on, Alice started to her feet, for it flashed across her mind that she had never before seen a rabbit with either a waistcoat-pocket, or a watch to take out of it, and burning with curiosity, she ran across the field after it, and fortunately was just in time to see it pop down a large rabbit-hole under the hedge.
In another moment down went Alice after it, never once considering how in the world she was to get out again.
The rabbit-hole went straight on like a tunnel for some way, and then dipped suddenly down, so suddenly that Alice had not a moment to think about stopping herself before she found herself falling down a very deep well.
Either the well was very deep, or she fell very slowly, for she had plenty of time as she went down to look about her and to wonder what was going to happen next. First, she tried to look down and make out what she was coming to, but it was too dark to see anything; then she looked at the sides of the well, and noticed that they were filled with cupboards and book-shelves; here and there she saw maps and pictures hung upon pegs."""


def draw_spreads(folder: Path, spreads: int = 4) -> list[Path]:
    """Writes spread1.jpg ... into `folder` and returns the paths."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    font = ImageFont.load_default(size=34)
    words = " ".join([TEXT] * 9).split()
    PW, PH = 1500, 2100

    def page(words):
        """Typeset words onto one page until it is full; returns the page image and the words left over."""
        im = Image.new("RGB", (PW, PH), (244, 240, 228))
        d = ImageDraw.Draw(im)
        x, y, lh, line = 130, 170, 58, ""
        for k, wd in enumerate(words):
            t = (line + " " + wd).strip()
            if d.textlength(t, font=font) > PW - 260:
                d.text((x, y), line, fill=(30, 30, 30), font=font)
                y, line = y + lh, wd
                if y > PH - 200:
                    return im, words[k:]
            else:
                line = t
        d.text((x, y), line, fill=(30, 30, 30), font=font)
        return im, []
    out = []
    for s in range(spreads):
        left, words = page(words)
        right, words = page(words)
        W, H = 3600, 2700
        bg = Image.new("RGB", (W, H), (120, 125, 130))
        bg.paste(left, (300, 300))
        bg.paste(right, (1800, 300))
        arr = np.array(bg).astype(np.float32)
        shade = 1 - 0.35 * np.exp(-((np.arange(W) - 1800) / 90.0) ** 2)              # the shadow in the gutter
        arr[300:2400] *= shade[None, :, None]
        bg = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
        f = folder / f"spread{s + 1}.jpg"
        bg.save(f, quality=92)
        out.append(f)
    return out


def create(name: str = "Sample book"):
    """Creates (or opens, if it exists) the project and imports the sample pages. Returns the project."""
    from ..capture import importer
    from . import profiles
    from .project import Project
    try:
        return Project.open(name)
    except Exception:  # noqa: BLE001
        swallowed("sample.create")
    p = Project.create(name, None, layout="double")
    profiles.apply(p, "book")
    for k, v in {"title": TITLE, "author": "Lewis Carroll", "year": "1865", "language": "en", "rights": "public domain"}.items():
        p.set_meta(k, v)
    p.set_setting("ocr_langs", "eng")
    with tempfile.TemporaryDirectory() as tmp:
        files = draw_spreads(Path(tmp))
        pl = importer.plan(p, [str(f) for f in files], "double", "name")
        importer.run(p, pl["items"], "double", False)
    p.set_setting("expected_pages", 8)
    p.write_json_mirror()
    return p
