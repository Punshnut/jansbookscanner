"""Central default values. Overridable per project (table `settings`)."""
from __future__ import annotations

from pathlib import Path

APP_NAME = "jansbookscanner"
MOTTO = "Turn the page. Done. Searchable."
MOTTO_DE = "Umblättern. Fertig. Durchsuchbar."

SCANS_ROOT = Path.home() / "Scans"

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
    "shift_second_shot": True,  # maps/posters: ask for a second, slightly shifted capture and stitch both
    "auto_shots": 3,            # Best-of-N
    "auto_shot_gap_s": 0.35,
    "motion_on": 6.0,           # mean pixel difference (0..255) above which "motion" is assumed
    "motion_off": 1.8,          # below this the scene counts as "calm"
    "settle_s": 0.8,            # how long it must stay calm
    "duplicate_thresh": 3.0,    # difference to the previous capture; below = same page
    "pedal_keys": ["page_down", "page_up", "f13", "f14", "f15", "media_play_pause"],
    "sound": True,
    "speech": False,
    # processing
    "dpi": None,                # fixed value; otherwise automatic (cutting mat) or from field_width_mm
    "field_width_mm": 460.0,    # fallback: width of the camera image at table height (for the DPI estimate)
    "focal_factor": 0.85,       # focal length in pixels = focal_factor * image width
    "keep_paper_tone": False,
    # output quality
    "out_dpi": 400,             # color/gray are upscaled to this resolution (Lanczos) and sharpened
    "bw_dpi": 600,              # black/white at high resolution -> smooth glyph edges
    "paper_texture": True,      # imitate paper texture where objects were removed (off = plain white)
    "denoise": 3,               # denoising (0 = off)
    "sharpen": 0.6,             # sharpening (0 = off)
    "jpeg_out": 90,             # JPEG quality inside the PDFs
    "ocr_langs": "deu+eng",
    "pdf_chunk": 100,
    "workers": 0,               # 0 = automatic (cores - 2)
}

VARIANTS = ("color", "gray", "bw")
