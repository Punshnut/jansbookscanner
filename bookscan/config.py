"""Zentrale Standardwerte. Pro Projekt überschreibbar (Tabelle settings)."""
from __future__ import annotations

from pathlib import Path

APP_NAME = "jansbookscanner"
MOTTO = "Umblättern. Fertig. Durchsuchbar."

SCANS_ROOT = Path.home() / "Scans"

DEFAULTS: dict = {
    # Kamera
    "camera_name": "ET13S",
    "width": 4608,
    "height": 3456,
    "jpeg_quality": 95,
    "warmup_s": 1.5,
    # Layout: "single" (eine Seite pro Aufnahme) oder "double" (Doppelseite, am Falz geteilt)
    "layout": "double",
    # Auslösung: "auto" oder "manual"
    "mode": "auto",
    "auto_shots": 3,            # Best-of-N
    "auto_shot_gap_s": 0.35,
    "motion_on": 6.0,           # mittlere Pixeldifferenz (0..255), ab der „Bewegung“ gilt
    "motion_off": 1.8,          # darunter gilt „ruhig“
    "settle_s": 0.8,            # so lange muss es ruhig sein
    "duplicate_thresh": 3.0,    # Differenz zur letzten Aufnahme, darunter = gleiche Seite
    "pedal_keys": ["page_down", "page_up", "f13", "f14", "f15", "media_play_pause"],
    "sound": True,
    "speech": False,
    # Verarbeitung
    "dpi": None,                # fest vorgeben; sonst automatisch (Schneidematte) bzw. field_width_mm
    "field_width_mm": 460.0,    # Rückfall: Breite des Kamerabildes auf Tischhöhe (für DPI-Schätzung)
    "focal_factor": 0.85,       # Brennweite in Pixeln = focal_factor * Bildbreite
    "keep_paper_tone": False,
    # Ausgabequalität
    "out_dpi": 400,             # Farbe/Grau werden auf diese Auflösung hochskaliert (Lanczos) und geschärft
    "bw_dpi": 600,              # Schwarz/Weiß in hoher Auflösung → glatte Schriftkanten
    "paper_texture": True,      # Papierstruktur in entfernten Gegenstands-Bereichen nachbilden (aus = glattes Weiß)
    "denoise": 3,               # Entrauschen (0 = aus)
    "sharpen": 0.6,             # Nachschärfen (0 = aus)
    "jpeg_out": 90,             # JPEG-Qualität in den PDFs
    "ocr_langs": "deu+eng",
    "pdf_chunk": 100,
    "workers": 0,               # 0 = automatisch (Kerne - 2)
}

VARIANTS = ("farbe", "grau", "sw")
