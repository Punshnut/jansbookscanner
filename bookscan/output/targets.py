"""Send the finished book where you already keep your books: a folder (also the intake folder of Paperless-ngx, Kavita, Komga,
a Zotero storage folder), the Paperless-ngx web interface through its API, or a Calibre library.
Targets are listed in ~/Scans/targets.json (a list of {name, kind, ...}); the file may hold a token, so it is kept readable
for you only. Nothing is sent anywhere unless you run `jbs send` or export with --send."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from ..core.config import SCANS_ROOT
from ..core.system import tool
from ..core import finished as FIN
from ..core import persons as PE

KINDS = ("folder", "paperless", "calibre")
BEST = ("color", "gray", "compact", "bw")             # which PDF counts as "the" PDF of the book


def file_path() -> Path:
    return SCANS_ROOT.expanduser() / "targets.json"


def load() -> list[dict]:
    f = file_path()
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    except (OSError, ValueError):
        d = []
    return [t for t in d if isinstance(t, dict) and t.get("name") and t.get("kind") in KINDS]


def save(targets: list[dict]) -> None:
    f = file_path()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(targets, indent=1, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass


def add(name: str, kind: str, **opts) -> dict:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    t = {"name": name, "kind": kind, **{k: v for k, v in opts.items() if v not in (None, "")}}
    if kind == "folder" and not t.get("path"):
        raise ValueError("a folder target needs --path")
    if kind == "paperless" and not (t.get("url") and t.get("token")):
        raise ValueError("a Paperless target needs --url and --token")
    if kind == "calibre" and not t.get("library"):
        raise ValueError("a Calibre target needs --library (the folder of the library)")
    save([x for x in load() if x["name"] != name] + [t])
    return t


def remove(name: str) -> bool:
    before = load()
    after = [t for t in before if t["name"] != name]
    save(after)
    return len(after) < len(before)


def _pick_pdf(outputs: dict) -> Path | None:
    for v in BEST:
        if v in outputs and Path(outputs[v]).is_file():
            return Path(outputs[v])
    return None


def _what(t: dict) -> list[str]:
    return list(t.get("what") or ["pdf"])


def _files(t: dict, outputs: dict) -> list[tuple[str, Path]]:
    """(kind, file) pairs the target wants: pdf (the best one), epub, text, bib, hocr."""
    out = []
    for w in _what(t):
        if w == "pdf" and _pick_pdf(outputs):
            out.append(("pdf", _pick_pdf(outputs)))
        elif w in ("epub", "bib", "hocr_zip", "pages_txt") and outputs.get(w) and Path(outputs[w]).is_file():
            out.append((w, Path(outputs[w])))
        elif w == "text" and outputs.get("fulltext"):
            txt = Path(outputs["fulltext"]).with_suffix(".txt")
            if txt.is_file():
                out.append(("text", txt))
    return out


def _title(meta: dict, name: str) -> str:
    return (meta.get("title") or name).strip()


def _send_folder(t: dict, outputs: dict, meta: dict, name: str) -> list[str]:
    dest = Path(t["path"]).expanduser()
    if t.get("subfolder"):
        dest = dest / name
    from ..core import places
    places.make_dirs(dest)
    msgs = []
    for kind, f in _files(t, outputs):
        new = dest / (f"{_title(meta, name)}{f.suffix}" if t.get("rename", True) and kind in ("pdf", "epub") else f.name)
        shutil.copy2(f, new)
        msgs.append(f"copied {new}")
    return msgs


def _post_multipart(url: str, token: str, fields: dict, file: Path, timeout: int = 120) -> tuple[int, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{file.name}"\r\nContent-Type: application/pdf\r\n\r\n'.encode()
                 + file.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(url, data=b"".join(parts), method="POST",
                                 headers={"Authorization": f"Token {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")[:200]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:200]


def _send_paperless(t: dict, outputs: dict, meta: dict, name: str) -> list[str]:
    pdf = _pick_pdf(outputs)
    if not pdf:
        return ["no PDF to send"]
    url = t["url"].rstrip("/") + "/api/documents/post_document/"
    fields = {"title": _title(meta, name)}
    if t.get("tags"):
        fields["tags"] = t["tags"]
    st, body = _post_multipart(url, t["token"], fields, pdf)
    return [f"Paperless accepted the document ({st})" if st in (200, 201, 202) else f"Paperless answered {st}: {body}"]


def _send_calibre(t: dict, outputs: dict, meta: dict, name: str) -> list[str]:
    """Add PDF and EPUB to a Calibre library through calibredb; returns one message per file."""
    msgs = []
    exe = t.get("tool") or tool("calibredb")
    for kind, f in _files(t, outputs):
        if kind not in ("pdf", "epub"):
            continue
        cmd = [exe, "add", "--with-library", str(Path(t["library"]).expanduser()), str(f)]
        if meta.get("title"):
            cmd += ["--title", meta["title"]]
        if meta.get("author"):
            cmd += ["--authors", " & ".join(PE.of(meta))]
        if meta.get("isbn"):
            cmd += ["--isbn", meta["isbn"]]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            msgs.append(f"calibredb add {f.name}: " + (r.stdout.strip().splitlines() or ["ok"])[-1] if r.returncode == 0 else f"calibredb failed: {(r.stderr or r.stdout).strip()[:200]}")
        except (OSError, subprocess.SubprocessError) as e:
            msgs.append(f"calibredb not usable: {e}")
    return msgs or ["nothing to send"]


def outputs_from_disk(project) -> dict:
    """What an earlier export left in pdf/, in the shape export() returns."""
    d, n = FIN.folder(project.root), project.name
    out = {}
    for v in ("color", "gray", "bw", "compact"):
        if (d / f"{n}_{v}.pdf").is_file():
            out[v] = d / f"{n}_{v}.pdf"
    for key, fn in (("epub", f"{n}.epub"), ("bib", f"{n}.bib"), ("hocr_zip", f"{n}_hocr.zip"), ("pages_txt", f"{n}_pages.txt"), ("fulltext", f"{n}_fulltext.md"), ("cbz", f"{n}.cbz"), ("proof_pack", f"{n}_proof.zip")):
        if (d / fn).is_file():
            out[key] = d / fn
    return out


def deliver(name: str, outputs: dict, meta: dict, project_name: str) -> list[str]:
    """Sends what the export produced to the target called `name`; returns one message per step."""
    t = next((x for x in load() if x["name"] == name), None)
    if t is None:
        raise KeyError(f"No target named '{name}' (see `jbs targets`)")
    fn = {"folder": _send_folder, "paperless": _send_paperless, "calibre": _send_calibre}[t["kind"]]
    return fn(t, outputs, meta, project_name)
