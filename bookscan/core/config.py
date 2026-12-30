"""Central default values. Overridable per project (table `settings`)."""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "jansbookscanner"
MOTTO = "Your books, searchable. On your machine."

# Projects live here; JBS_HOME overrides it (used by the tests)
SCANS_ROOT = Path(os.environ.get("JBS_HOME") or Path.home() / "Scans")

DEFAULTS: dict = {
    # camera
    "camera_name": "ET13S",
    "width": 4608,
    "height": 3456,
    "jpeg_quality": 95,
    "warmup_s": 1.5,
    # Layout: "single" (one page per capture) or "double" (double page, split at the gutter)
    "layout": "double",
    # Trigger: "auto" or "manual"
    "mode": "auto",
    "auto_spine": True,         # a book standing under the camera is recognised and captured as its spine
    "glare_second_shot": True,  # reflections: ask for a second, slightly moved capture and replace the shiny spots
    "shift_second_shot": True,  # maps/posters: ask for a second, slightly shifted capture and stitch both
    "auto_shots": 3,            # Best-of-N
    "auto_shot_gap_s": 0.35,
    "blur_check": True,         # a soft or partly soft shot: take another, else try once more, else say so
    "burst_mode": False,        # many pictures as fast as the camera delivers them, the best wins; a shorter calm time
    "burst_frames": 7,          # pictures per burst (fewer on a computer with little memory)
    "burst_keep": 2,            # second and third best kept beside the book, the rest is never written
    "motion_on": 6.0,           # mean pixel difference (0..255) above which "motion" is assumed
    "motion_off": 1.8,          # below this the scene counts as "calm"
    "settle_s": 0.8,            # how long it must stay calm
    "duplicate_thresh": 3.0,    # difference to the previous capture; below = same page
    "pedal_keys": ["page_down", "page_up", "f13", "f14", "f15", "media_play_pause"],
    "auto_check_after_scan": True,   # web UI: run the check automatically when a scan ends
    "auto_export_after_scan": False,  # and after that check make the files as well, once no page is missing and nothing waits for a decision
    "auto_renew_files": False,       # bring finished files up to date some minutes after the last edit; only what is out of date is made
    "knock_trigger": False,      # capture when you knock on the table (uses the scanner microphone via ffmpeg)
    "knock_ratio": 6.0,          # knock sensitivity: impulse must be this many times louder than the background
    "sound": True,
    "speech": False,            # say the page numbers
    "page_identity": True,      # recognise a page by its content: no duplicates, a better shot replaces an older one
    "repeat_shots": False,      # automatic mode: also photograph pages that are already in the book (the better shot stays); off = it waits for a new page
    "mute": False,              # quick switch: no sound and no speech at all, whatever the two settings say
    "background": "check",      # work while scanning: "check" = geometry, text and early checks per capture, "off" = only at export
    "temp_in_scans": False,     # short-lived work files (text recognition, PDF tools) go into <Scans>/.tmp instead of the system temp folder; slower on a drive that is slow
    "bin_days": 0,              # the bin for books empties itself after this many days (0 = never; books are only ever deleted from the bin)
    "repair_mode": "auto",      # check and repair: "auto" = what is sure is done by itself, "ask" = nothing without a question
    "power_save": False,        # fewer worker processes, for slow computers and batteries
    # processing
    "dpi": None,                # fixed value; otherwise from field_width_mm
    "field_width_mm": 460.0,    # width of the camera image at table height: the size of the pages follows from it
    "focal_factor": 0.85,       # focal length in pixels = focal_factor * image width
    "keep_paper_tone": False,
    "keep_original": False,     # stamps, notes, stickers and everything else stay: nothing is taken out or filled in
    "unaltered": False,         # unaltered photo scans: only straightened, cropped, exposure, contrast and sharpness adjusted; nothing removed or filled in, no edits by hand (imaging/unaltered.py)
    "volume_pages": 0,          # also write the PDFs in parts of this many pages (0 = only the whole book)
    "auto_turn": True,          # a capture that stands on its head (single pages: also sideways) is turned before processing
    "turn_content": True,       # a page printed sideways (wide table, chart) is turned upright in the finished book
    "tables": True,             # tables with rules: rows and columns in the full text, one CSV each
    "formulas": True,           # displayed formulas: pictured in the full text, as LaTeX if an engine is set up (wiki/science.md)
    "figure_bookmarks": True,   # the PDFs get a bookmark group with every picture (number and caption)
    "qr_codes": True,           # QR codes in the book are read (links in the PDFs, a line in the text, a list)
    "chemistry": True,          # known chemical formulas misread by the text recognition are set right
    "pdfa": False,              # also write archive copies (PDF/A-2b, <name>_<variant>_pdfa.pdf) of the exported PDFs; needs Ghostscript
    "export_dir": "",           # after every export, also put the finished files into <this folder>/<project> (external disk, network drive)
    "backup_dir": "",           # backups with several states go into <this folder>/jbsbackup (another disk, a stick, a network drive); empty = none (core/backup.py)
    "backup_auto": True,        # by itself: whenever a book has changed and the folder is within reach
    "backup_keep": 3,           # so many states of a book stay, older ones make room
    "backup_days": 0,           # states older than this many days go too (0 = no limit); the newest always stays
    "backup_step": "day",       # a new state at every change, or one a day / a week (what comes in between renews the last one)
    "backup_finished": True,    # also the finished files (with the newest state only)
    "sheet_format": "off",      # single sheets: straighten by the four corners to a true format (auto, a4, a5, a6, letter)
    "skip_empty_pages": True,   # completely empty pages are left out of the finished PDFs (the preset Archive keeps them); the book itself keeps them
    "own_page_sizes": True,     # fold-outs, maps and other odd pages keep their size in the PDF (off = fitted onto the book page)
    "match_pages": True,        # book-wide evenness: a stretch scanned in other light gets its own black point (E2)
    # output quality
    "out_dpi": 400,             # color/gray are upscaled to this resolution (Lanczos) and sharpened
    "bw_dpi": 600,              # black/white at high resolution -> smooth glyph edges
    "paper_clean": "light",     # paper refinement: off, light, normal or strong (stains, tint, shading and light halos around the print are evened out, the grain stays)
    "paper_texture": True,      # imitate paper texture where objects were removed (off = plain white)
    "denoise": 3,               # denoising (0 = off)
    "sharpen": 0.6,             # sharpening (0 = off)
    "jpeg_out": 90,             # JPEG quality inside the PDFs
    "ocr_langs": "deu+eng",
    "pdf_chunk": 25,
    "scan_range": "",           # only these printed pages are wanted ("1-180, 200"; empty = the whole book): what lies outside is never missing
    "return_by": "",            # the day the book has to go back (2027-01-31, empty = none)
    "expected_pages": 0,          # printed length of the book (0 = unknown): progress and time left while scanning
    "workers": 0,               # 0 = automatic (cores - 2)
    "reading_direction": "ltr", # ltr or rtl (manga, Arabic, Hebrew): goes into the CBZ and the folder to hand on
    "bw_method": "adaptive",    # black and white: adaptive, sauvola, wolf or otsu
    "notes_in_pdf": True,       # write the page notes and markings into the PDFs as annotations
    "interactive_lists": True,  # make indexes, bibliography, lists of figures and timelines clickable in the PDFs
    "fatigue_notice": True,     # while scanning: say so when the quality slackens (a pause may help); never stops anything
    "doc_name_template": "{date} {type} {sender}",     # how a document is named (bulk documents): {date} {type} {sender} {subject} {number} {total} {index}
    "doc_regions": [],          # bulk documents: the places whose documents are read (core/regions.py); empty = all, the best fit per document
    "doc_type_words": "",       # your own words for kinds of documents: "Schadensmeldung=Schaden; Kita=Kindergarten"
    "doc_folders": "none",      # bulk documents: the PDFs of the documents go into folders by type, year or year/type
    "bulk_documents": False,    # a project of many documents (letters, receipts, files): scanning has "finish document" with a name, each document is a PDF of its own
    "auto_clean": True,         # after an export: remove diagnostics and temporary files (PDF blocks only if the disk is getting full)
    "snap_format": "auto",      # the sheet is set to the common book format it is nearest to (A5, A4, B5, 17x24 ...), off: as measured
    "crop_to": "text",          # text: the type area stays in the same place on every page; paper: pages follow their paper edges
    "setup_check": True,        # when a scan starts: one look at light, reflections, focus and position
    "preview_rest_min": 5,      # the preview rests after this many minutes without a scan or a touch (0 = never)
    "battery_slow": True,       # on battery the background work uses one worker
    "fulltext_frontmatter": True,   # the full-text Markdown starts with a YAML front matter (title, author, year, pages ...)
    "reflow": "off",            # the reflowed PDF: off | pages (a format of your choice) | long (one long page per chapter) | both
    "reflow_format": "a5",      # a4 | a5 | a6 | b5 | b6 | letter | pocket | screen
    "reflow_margin": 16.0,      # mm
    "reflow_size": 10.5,        # pt
    "reflow_marks": True,       # the old printed page in the margin
    "reflow_justify": True,
    "reflow_hyphenate": True,
    "fulltext_page_marks": False,   # also write the printed page visibly in the full text (*[S. 114]*), not only as a comment
    "fulltext_cite_keys": False,   # the visible page marks of the full text carry the BibTeX key of the book: *[@Pantle2024, S. 114]* (Pandoc, Obsidian, Zotero)
    "fulltext_html": False,     # also one HTML file of the whole book (contents, page anchors), to share without an e-book reader
    "fulltext_emphasis": True,      # italic and bold words (read from the shape of the print) written as *italic* and **bold** in the full text
    "fulltext_chunks": True,    # a file of text chunks (one JSON line per paragraph: chapter, section, page, text) next to the full text
    "fulltext_chapters": False, # one Markdown file per chapter in <name>_chapters_md/
    "multi_scan": False,        # this book may have several separate scans (shown under one tab and one library entry)
    "drop_duplicates": True,    # at export: pages photographed twice are made once (the sharper shot stays, the other goes to the bin, restorable)
    "orientation": "held",      # the path "jbs > book > view": short, long (whole folder), held / held_long (only while Ctrl or Option is held), off
    "orientation_place": "tabbar",   # where it is shown: tabbar (right in the tab bar) or corner (bottom left of each pane)
    "overlay_style": "calm",    # the lines drawn over the live picture: calm, hud or minimal
    "overlay_book": True,
    "overlay_objects": True,
    "overlay_spine": True,
    "watermark": "standard",    # the small jbs mark at the foot of PDF pages: standard (books: imprint and last page; documents: none), every, off; the export views set it for all books at once
    "ocr": True,                # read the text on export (off for handwriting, photo albums, comics)
    "variants": ["color", "gray", "bw"],      # which PDFs an export writes (profiles set this)
}

VARIANTS = ("color", "gray", "bw")
# compact: text as 1-bit mask over a small background; master: every capture untouched; alto, protocol, timelapse: see output/extras.py
ALL_VARIANTS = VARIANTS + ("clean", "compact", "cbz", "proof", "master", "alto", "protocol", "timelapse", "marks")
PEOPLE = ("author", "editor", "translator", "illustrator", "foreword", "lector", "contributor")                       # roles; several names in one are separated by ";"
# project metadata fields. `details` says which set the page shows, "book" or "document" ("" = jbs tells by itself)
META_KEYS = ("title", "subtitle", *PEOPLE, "year", "publisher", "place", "edition", "isbn", "language", "series", "volume", "original_title", "doi", "call_number",
             "sender", "recipient", "date", "number", "kind", "keywords", "rights", "note", "status", "details")


# Allowed ranges for numeric settings (inclusive); anything not listed only has to match the type of its default
RANGES: dict[str, tuple[float, float]] = {
    "reflow_margin": (6, 40), "reflow_size": (7, 18),
    "jpeg_quality": (50, 100), "jpeg_out": (30, 100), "auto_shots": (1, 9), "auto_shot_gap_s": (0, 5), "burst_frames": (3, 15), "burst_keep": (0, 2), "motion_on": (0.5, 100),
    "motion_off": (0.05, 50), "settle_s": (0, 10), "duplicate_thresh": (0, 50), "out_dpi": (72, 1200), "bw_dpi": (72, 1200),
    "denoise": (0, 30), "sharpen": (0, 5), "pdf_chunk": (1, 1000), "expected_pages": (0, 5000), "volume_pages": (0, 5000), "backup_keep": (1, 20), "backup_days": (0, 3650), "workers": (0, 64), "bin_days": (0, 3650), "dpi": (50, 1200), "field_width_mm": (50, 2000),
    "focal_factor": (0.3, 3), "preview_rest_min": (0, 240), "knock_ratio": (2, 50), "warmup_s": (0, 30), "width": (0, 10000), "height": (0, 10000),   # 0 = the largest the camera offers
}
SNAP_CHOICES = ("auto",
    "off",
    "a4",
    "a5",
    "a6",
    "b5",
    "b6", "letter", "half-letter", "legal", "17x24", "16x24", "15.5x23.5", "14x22", "13.5x21.5", "12.5x19", "12x19", "11.5x18.5")
CHOICES = {"reflow": ("off", "pages", "long", "both"),
           "reflow_format": ("a4", "a5", "a6", "b5", "b6", "letter", "pocket", "screen"),
           "orientation": ("short", "long", "held", "held_long", "off"), "orientation_place": ("tabbar", "corner"), "overlay_style": ("calm", "hud", "minimal"), "sheet_format": ("off", "auto", "a4", "a5", "a6", "letter"),
           "crop_to": ("text", "paper"), "snap_format": SNAP_CHOICES,
           "bw_method": ("adaptive", "sauvola", "wolf", "otsu"), "paper_clean": ("off", "light", "normal", "strong"), "reading_direction": ("ltr", "rtl"), "layout": ("single", "double"), "mode": ("auto", "manual"), "background": ("check", "off"),
           "watermark": ("off", "standard", "every"), "backup_step": ("change", "day", "week"),
           "repair_mode": ("auto", "ask"), "doc_folders": ("none", "type", "year", "year/type")}


def validate_setting(key: str, value):
    """Return the value if it is acceptable for setting `key`, else raise ValueError (used by API and CLI).

    The type of the default value decides which rule applies, so a new setting needs no extra code.
    """
    if key not in DEFAULTS:
        raise ValueError(f"Unknown setting: {key}")
    default = DEFAULTS[key]
    if key in CHOICES and value not in CHOICES[key]:
        raise ValueError(f"{key}: must be one of {', '.join(CHOICES[key])}")
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ValueError(f"{key}: must be true or false")
    elif isinstance(default, (int, float)) or (default is None and key in RANGES):
        if value is None and default is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key}: must be a number")
        lo, hi = RANGES.get(key, (float("-inf"), float("inf")))
        if not lo <= value <= hi:
            raise ValueError(f"{key}: must be between {lo} and {hi}")
    elif key in ("scan_range", "return_by"):
        from . import goal
        if not isinstance(value, str) or len(value) > 200:
            raise ValueError(f"{key}: must be a text")
        goal.parse(value) if key == "scan_range" else goal.valid_date(value)
        return value.strip()
    elif key in ("backup_dir", "export_dir", "doc_type_words"):                 # empty switches it off
        if not isinstance(value, str) or len(value) > 500:
            raise ValueError(f"{key}: must be a folder path")
    elif isinstance(default, str):
        if not isinstance(value, str) or not value.strip() or len(value) > 100:
            raise ValueError(f"{key}: must be a non-empty text")
    elif key == "variants":
        if not isinstance(value, list) or not value or not all(v in ALL_VARIANTS for v in value):
            raise ValueError(f"{key}: a list of {', '.join(ALL_VARIANTS)}")
    elif isinstance(default, list):
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise ValueError(f"{key}: must be a list of texts")
    return value
