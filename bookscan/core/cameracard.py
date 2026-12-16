"""Camera card (jbs camera-card): a few lines about your scanner or camera to paste into an issue or the compatibility list.
No book content: the camera name, the picture size, what the program measured (scale) and your own remarks."""
from __future__ import annotations

import json
import platform
from pathlib import Path

import cv2

from .. import __version__
from . import system


def info(project=None) -> dict:
    """Collect the facts of the camera card; with a project also picture size, camera setting, dpi and page count."""
    d = {"version": __version__, "system": platform.platform(), "cameras": system.list_cameras(), "tesseract": system.have("tesseract")}
    if project is not None:
        row = project.db.execute("SELECT file FROM captures WHERE status='ok' ORDER BY id DESC LIMIT 1").fetchone()
        if row and (Path(project.root) / row["file"]).is_file():
            full = cv2.imread(str(Path(project.root) / row["file"]), cv2.IMREAD_UNCHANGED)
            d["picture"] = f"{full.shape[1]}x{full.shape[0]}" if full is not None else None
        d["camera_setting"] = project.setting("camera_name")
        lay = Path(project.root) / "cache" / "layout.json"
        if lay.is_file():
            try:
                d["dpi"] = round(float(json.loads(lay.read_text()).get("dpi") or 0))
            except (ValueError, OSError):
                pass
        d["pages"] = len(project.pages())
    return d


def markdown(d: dict) -> str:
    """Format the facts as Markdown, ready to paste into an issue, with a prompt for the user's own experience."""
    lines = ["**Camera card**", "", f"- jansbookscanner: {d['version']}", f"- System: {d['system']}",
             f"- Cameras the computer offers: {', '.join(d['cameras']) or 'none found'}"]
    if "camera_setting" in d:
        lines.append(f"- Camera used by the project: {d['camera_setting']}")
    if d.get("picture"):
        lines.append(f"- Picture size of the captures: {d['picture']}")
    if d.get("dpi"):
        lines.append(f"- Resolution the program measured on the page: about {d['dpi']} dpi")
    lines += [f"- Text recognition (Tesseract) found: {'yes' if d['tesseract'] else 'no'}", "",
              "Please add: how many pages you scanned, what worked, what did not (focus, exposure, light, the stand), and whether the autofocus or exposure moved during a scan."]
    return "\n".join(lines)
