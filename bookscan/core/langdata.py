"""Text recognition language data that is not inside the program, loaded on an explicit click from the project's GitHub page.

Rules: nothing is fetched unless the user asks for one pack (button in Components, or `jbs langdata get <pack>`); the address is fixed in this
file; only a request for the file goes out, nothing of any book; every file is checked against the size and SHA-256 of `langdata.json` that
ships with the program, so a changed file is refused and removed. Downloaded packs live in <Scans>/langdata/ and are put together with the
packs of the installed Tesseract in <Scans>/langdata/_all, which Tesseract is then pointed at (it reads one folder only)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from . import languages as LG
from . import places
from .config import SCANS_ROOT

MANIFEST_FILE = Path(__file__).with_name("langdata.json")
ALLOWED_HOSTS = ("github.com", "githubusercontent.com")          # a release asset is served from github.com and then from a githubusercontent.com host
JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()


def manifest() -> dict:
    try:
        return json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"base_url": "", "packs": {}}


def user_dir() -> Path:
    return SCANS_ROOT.expanduser() / "langdata"


def system_dir() -> Path | None:
    """The folder of the language data Tesseract uses without ours: the packaged one, else the one `tesseract --list-langs` names."""
    from .system import tool
    env = os.environ.get("JBS_BASE_TESSDATA") or ""
    if env and Path(env).is_dir():
        return Path(env)
    pre = os.environ.get("TESSDATA_PREFIX")
    if pre and Path(pre).is_dir() and Path(pre).resolve() != (user_dir() / "_all").resolve():
        return Path(pre)
    try:
        out = subprocess.run([tool("tesseract"), "--list-langs"], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    first = out.splitlines()[0] if out.splitlines() else ""
    if '"' in first:
        p = Path(first.split('"')[1])
        return p if p.is_dir() else None
    return None


def installed_packs() -> set[str]:
    out: set[str] = set()
    for d in (system_dir(), user_dir()):
        if d and d.is_dir():
            out |= {f.stem for f in d.glob("*.traineddata")}
    return out


def status() -> list[dict]:
    """Every pack of the manifest: {pack, size, installed, languages (interface languages that use it)}."""
    m, have = manifest(), installed_packs()
    uses: dict[str, list[str]] = {}
    for r in LG.listing():
        for p in (r["tess"] or "").split("+"):
            if p:
                uses.setdefault(p, []).append(r["name"])
    return [{"pack": p, "size": v["size"], "installed": p in have, "languages": uses.get(p, []), "job": JOBS.get(p)} for p, v in sorted(m["packs"].items())]


def _opener() -> urllib.request.OpenerDirector:
    class Redirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            host = urlparse(newurl).hostname or ""
            if urlparse(newurl).scheme != "https" or not any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS):
                raise urllib.error.URLError(f"redirect to {host} refused")
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    return urllib.request.build_opener(Redirect)


def download(pack: str, timeout: float = 60.0) -> Path:
    """Fetches one pack, checks it, and puts it in place. Raises ValueError for a pack that is not in the manifest, OSError for a failed or refused download."""
    m = manifest()
    info = m["packs"].get(pack)
    if not info or not m.get("base_url", "").startswith("https://") and not os.environ.get("JBS_LANGDATA_TEST"):
        raise ValueError(f"No language data named {pack}")
    dest = user_dir() / f"{pack}.traineddata"
    places.make_dirs(dest.parent)
    part = dest.with_suffix(".part")
    h, n = hashlib.sha256(), 0
    url = m["base_url"].rstrip("/") + "/" + pack + ".traineddata"
    try:
        with _opener().open(urllib.request.Request(url, headers={"User-Agent": "jansbookscanner"}), timeout=timeout) as r, open(part, "wb") as f:
            while True:
                block = r.read(1 << 16)
                if not block:
                    break
                n += len(block)
                if n > info["size"]:
                    raise OSError("the file is larger than announced")
                h.update(block)
                f.write(block)
        if n != info["size"] or h.hexdigest() != info["sha256"]:
            raise OSError("the file does not match its checksum")
        os.replace(part, dest)
    except Exception:
        part.unlink(missing_ok=True)
        raise
    prepare()
    return dest


def get(pack: str, wait: bool = False) -> dict:
    """Download in the background (one at a time); the result is in JOBS[pack]."""
    with _LOCK:
        if any(j["state"] == "running" for j in JOBS.values()):
            raise ValueError("Another download is running")
        if pack not in manifest()["packs"]:
            raise ValueError(f"No language data named {pack}")
        JOBS[pack] = {"state": "running", "log": ""}

    def run():
        try:
            download(pack)
            JOBS[pack] = {"state": "done", "log": ""}
        except Exception as e:  # noqa: BLE001
            JOBS[pack] = {"state": "failed", "log": str(e)[-300:]}
    t = threading.Thread(target=run, daemon=True)
    t.start()
    if wait:
        t.join()
    return JOBS[pack]


def prepare() -> None:
    """When packs were downloaded, Tesseract is pointed at <Scans>/langdata/_all: links to the packs of the installed Tesseract and to ours (a copy where a link is not possible).
    Without downloaded packs nothing changes."""
    mine = sorted(user_dir().glob("*.traineddata")) if user_dir().is_dir() else []
    if not mine:
        return
    base = system_dir()
    merged = user_dir() / "_all"
    places.make_dirs(merged)
    wanted: dict[str, Path] = {}
    if base:
        wanted.update({f.name: f for f in base.glob("*.traineddata")})
        if (base / "script").is_dir():
            wanted["script"] = base / "script"
    wanted.update({f.name: f for f in mine})
    for name, src in wanted.items():
        link = merged / name
        if link.exists() or link.is_symlink():
            if link.is_symlink() and link.resolve() == src.resolve():
                continue
            link.unlink() if link.is_symlink() or link.is_file() else shutil.rmtree(link)
        try:
            os.symlink(src, link)
        except OSError:
            try:
                os.link(src, link)
            except OSError:
                shutil.copytree(src, link) if src.is_dir() else shutil.copy2(src, link)
    for f in merged.iterdir():                                   # a pack that went away
        if f.name not in wanted:
            f.unlink() if f.is_symlink() or f.is_file() else shutil.rmtree(f)
    os.environ["JBS_BASE_TESSDATA"] = str(base) if base else ""
    os.environ["TESSDATA_PREFIX"] = str(merged)
