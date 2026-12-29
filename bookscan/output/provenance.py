"""Provenance seal (jbs provenance / jbs verify-copy): a small file that ties the copy to the pictures it was made from.
It lists the checksum of every raw picture and every file the export wrote, the program version, the date and the settings.
Anyone can later check that the PDF belongs to these pictures and that nothing changed; with `gpg` it can be signed with your key."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

from .. import __version__
from ..core.fsck import _sha
from . import targets
from ..core import finished as FIN

PRIVATE = {"title", "author", "isbn", "publisher", "year", "language", "keywords", "rights"}
NAME = "{}_provenance.json"


def manifest_path(project) -> Path:
    return FIN.folder(project.root) / NAME.format(project.name)


def build(project, sign: str | None = None) -> Path:
    """Writes pdf/<name>_provenance.json (and .asc when `sign` names a gpg key). Raises RuntimeError if nothing was exported yet.

    The seal is a JSON manifest of SHA-256 sums over raw pictures and outputs, optionally with a detached signature.
    """
    root = Path(project.root)
    out = targets.outputs_from_disk(project)
    files = {}
    for k, f in out.items():
        files[Path(f).name] = {"sha256": _sha(Path(f)), "bytes": Path(f).stat().st_size}
    if not files:
        raise RuntimeError("Nothing exported yet: run `jbs export` first")
    raw = []
    for r in project.db.execute("SELECT id, file, status FROM captures WHERE status IN ('ok','trash','replaced') ORDER BY id"):
        f = root / r["file"]
        if f.is_file():
            raw.append({"scan": r["id"], "file": r["file"], "status": r["status"], "sha256": _sha(f), "bytes": f.stat().st_size})
    m = {"format": 1, "program": "jansbookscanner", "version": __version__, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
         "project": project.name, "pages": len(project.pages()),
         "settings": {k: v for k, v in project.settings().items() if k not in PRIVATE}, "raw": raw, "files": files}
    FIN.need(project.root)
    path = manifest_path(project)
    path.write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
    if sign:
        gpg = shutil.which("gpg")
        if not gpg:
            raise RuntimeError("gpg not found: install GnuPG to sign the seal")
        r = subprocess.run([gpg, "--batch", "--yes", "--armor", "--detach-sign", "-u", sign, str(path)], capture_output=True, text=True, timeout=120)
        if r.returncode:
            raise RuntimeError(f"gpg failed: {r.stderr.strip()[:200]}")
    return path


def verify(project) -> list[tuple[str, str]]:
    """[(level, message)]: 'error' when a picture or file differs from the seal, 'ok' lines for what matches, 'note' for the rest.

    Recompute every checksum in the manifest and report the differences.
    """
    root = Path(project.root)
    FIN.need(project.root)
    path = manifest_path(project)
    if not path.is_file():
        return [("error", "No seal found: run `jbs provenance` first")]
    m = json.loads(path.read_text(encoding="utf-8"))
    out: list[tuple[str, str]] = []
    bad = 0
    for r in m["raw"]:
        f = root / r["file"]
        if not f.is_file():
            out.append(("error", f"Raw picture is gone: {r['file']}"))
            bad += 1
        elif _sha(f) != r["sha256"]:
            out.append(("error", f"Raw picture changed: {r['file']}"))
            bad += 1
    for name, v in m["files"].items():
        f = FIN.folder(root) / name
        if not f.is_file():
            out.append(("note", f"Not present any more: {name}"))
        elif _sha(f) != v["sha256"]:
            out.append(("error", f"File differs from the seal: {name} (made again since?)"))
            bad += 1
    if not bad:
        out.append(("ok", f"{len(m['raw'])} raw pictures and {len(m['files'])} files match the seal of {m['created']} (version {m['version']})"))
    asc = path.with_suffix(path.suffix + ".asc")
    if asc.is_file():
        gpg = shutil.which("gpg")
        if gpg:
            r = subprocess.run([gpg, "--batch", "--verify", str(asc), str(path)], capture_output=True, text=True, timeout=60)
            out.append(("ok" if r.returncode == 0 else "error", "signature valid" if r.returncode == 0 else f"signature check failed: {r.stderr.strip()[:160]}"))
        else:
            out.append(("note", "A signature file exists, but gpg is not installed to check it"))
    return out
