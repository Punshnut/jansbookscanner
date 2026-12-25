"""The phone as a remote control (beta): one big, simple page for the phone in the same network. It shows how the scan is going
and has a few large buttons (next page, undo, pause, retake). Nothing else of the program is reachable from it: no files, no
books, no settings, no pictures.

It is off until it is switched on, on purpose, in the settings or with `jbs --remote`. It listens on the local network (the
normal page never does), asks for a six-digit code that is made anew at every start, allows a few wrong tries and then waits,
and stops with the program. The connection is not encrypted (plain http in your own network): use it at home, not in a public
Wi-Fi."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ..core import qr
from ..core.log import swallowed

PORT_OFFSET = 1                      # the main page is on 8765, the remote on 8766
TRIES = 5                            # wrong codes from one address before it has to wait
WAIT_S = 60
SESSION_S = 12 * 3600
IDLE_OFF_S = 2 * 3600                # no phone, no scan for this long: it switches itself off
ACTIONS = ("trigger", "undo", "retake", "pause", "resume", "mode_auto", "mode_manual", "newdoc", "skip_shift")
# What the phone may do on the computer's page while no scan runs: only to look at a book (turn pages, zoom, scroll), nothing that changes anything.
READ_ACTIONS = ("page_next", "page_prev", "page_next10", "page_prev10", "page_first", "page_last", "loupe", "single")
PAGES_ACTIONS = ("scroll_up", "scroll_down", "scroll_top", "scroll_end", "raw_toggle", "size_cycle")
VIEW_ACTIONS = {"read": READ_ACTIONS, "pages": PAGES_ACTIONS}
CTX_FRESH_S = 6                      # the page of the computer reports every second or so; older than this it is taken as closed


# Names of interfaces that are not the network a phone is in: tunnels (VPN), loopback, virtual machines, containers, Apple's helper links.
_NOT_LAN = re.compile(r"^(lo|utun|tun|tap|ppp|ipsec|wg|awdl|llw|anpi|gif|stf|nan|ap\d|bridge|docker|veth|vmnet|vbox|virbr|br-|tailscale|zt|vEthernet|isatap|teredo|loopback)", re.I)


def _parse_ifconfig(text: str) -> list[tuple[str, str]]:
    """(interface, IPv4 address) from the output of `ifconfig` (macOS, BSD, Linux)."""
    out, name = [], ""
    for line in text.splitlines():
        m = re.match(r"^([\w.\-]+):", line)
        if m:
            name = m.group(1)
            continue
        m = re.match(r"^\s+inet (?:addr:)?(\d+\.\d+\.\d+\.\d+)", line)
        if m and name:
            out.append((name, m.group(1)))
    return out


def _parse_ip_addr(text: str) -> list[tuple[str, str]]:
    """The same from `ip -o -4 addr` (Linux)."""
    return [(m.group(1), m.group(2)) for m in re.finditer(r"^\d+:\s+([\w.\-@]+)\s+inet (\d+\.\d+\.\d+\.\d+)", text, re.M)]


def _parse_ipconfig(text: str) -> list[tuple[str, str]]:
    """The same from `ipconfig` (Windows): the adapter is the heading line, the address the line "IPv4 ...: x"."""
    out, name = [], ""
    for line in text.splitlines():
        if line and not line[0].isspace() and line.rstrip().endswith(":"):
            name = re.sub(r"^(Ethernet|Wireless LAN|Tunnel|PPP) adapter ", "", line.rstrip().rstrip(":"))        # (the heading says "Ethernet adapter vEthernet (WSL):")
        m = re.search(r"IPv4[^:]*:\s*(\d+\.\d+\.\d+\.\d+)", line)
        if m and name:
            out.append((name, m.group(1)))
    return out


def _interfaces() -> list[tuple[str, str]]:
    try:
        import psutil
        return [(n, a.address) for n, addrs in psutil.net_if_addrs().items() for a in addrs if a.family == socket.AF_INET]
    except Exception:  # noqa: BLE001 - no psutil: ask the system
        pass
    try:
        if sys.platform.startswith("win"):
            return _parse_ipconfig(subprocess.run(["ipconfig"], capture_output=True, text=True, timeout=5).stdout)
        if shutil.which("ip"):
            got = _parse_ip_addr(subprocess.run(["ip", "-o", "-4", "addr"], capture_output=True, text=True, timeout=5).stdout)
            if got:
                return got
        return _parse_ifconfig(subprocess.run(["ifconfig"], capture_output=True, text=True, timeout=5).stdout)
    except Exception:  # noqa: BLE001
        swallowed("remote.interfaces")
        return []


def rank_addresses(pairs: list[tuple[str, str]]) -> list[str]:
    """The addresses a phone in the same Wi-Fi can reach, best first: no tunnel (a VPN has an address that no phone can reach, and it is often the one the route to
    the outside goes through), no loopback, no virtual networks of machines and containers, no link-local; the usual private ranges first (192.168, then 10, then
    172.16 to 31), and in each the real network cards (en0, eth0, wlan0, Wi-Fi) before others."""
    import ipaddress
    scored = []
    for name, ip in pairs:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if _NOT_LAN.match(name) or a.is_loopback or a.is_link_local or a.is_unspecified or a.is_multicast:
            continue
        rng = 0 if ip.startswith("192.168.") else 1 if ip.startswith("10.") else 2 if a.is_private else 3
        card = 0 if re.match(r"^(en\d|eth\d|wlan\d|wl|wi-?fi|ethernet)", name, re.I) else 1
        scored.append((card, rng, name, ip))
    out = []
    for _, _, _, ip in sorted(scored):
        if ip not in out:
            out.append(ip)
    return out


def lan_addresses() -> list[str]:
    """The addresses of this computer in the local network, the likeliest first (see `rank_addresses`)."""
    return rank_addresses(_interfaces())


class Remote:
    def __init__(self, engine, main_port: int):
        self.engine = engine                      # a function: the running scan engine or None
        self.port = main_port + PORT_OFFSET
        self.server: ThreadingHTTPServer | None = None
        self.pin = ""
        self.sessions: dict[str, float] = {}
        self.meta: dict[str, dict] = {}              # token -> {ip, agent, since, seen}: what the window of the web page lists, one line per phone
        self.fails: dict[str, list[float]] = {}
        self.lock = threading.Lock()
        self.last_seen = 0.0
        self.started = 0.0
        self.context: dict = {}                      # what the page of the computer says it shows (view, language, book, gauges)
        self.ctx_t = 0.0
        self.pages: dict[str, dict] = {}             # every open jbs page reports for itself; the one you are using decides what the phone shows
        self.cmds: list[dict] = []                   # the phone's requests for the page of the computer (turn a page ...), taken by it
        self.cmd_id = 0
        self.closing = False                         # jbs is being shut down: the phone says so instead of waiting

    # ---- switching on and off
    def start(self) -> dict:
        if self.server is None:
            self.pin = f"{secrets.randbelow(10**6):06d}"
            self.sessions.clear()
            self.meta.clear()
            self.fails.clear()
            remote = self

            class H(_Handler):
                owner = remote

            class Quiet(ThreadingHTTPServer):
                def handle_error(self, request, client_address):          # a phone that drops the connection is no news
                    pass
            self.server = Quiet(("0.0.0.0", self.port), H)           # noqa: S104 (the point of it: the local network)
            self.server.daemon_threads = True
            self.started = self.last_seen = time.time()
            threading.Thread(target=self.server.serve_forever, daemon=True, name="remote").start()
            threading.Thread(target=self._watch, args=(self.server,), daemon=True, name="remote-idle").start()
        return self.status()

    def _watch(self, server) -> None:
        """Switches the remote off when nobody has used it for a long time and no scan runs: a forgotten switch does not stay open."""
        while self.server is server:
            time.sleep(min(60.0, max(0.05, IDLE_OFF_S / 4)))
            eng = self.engine()
            busy = bool(eng and getattr(eng, "running", False))
            if self.server is server and not busy and time.time() - max(self.last_seen, self.started) > IDLE_OFF_S:
                self.stop()
                return

    def stop(self) -> dict:
        srv, self.server = self.server, None
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:  # noqa: BLE001
                swallowed("remote.stop")
        self.pin = ""
        self.sessions.clear()
        self.meta.clear()
        return self.status()

    # ---- the phones that are connected
    @staticmethod
    def _id(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()[:10]

    def devices(self) -> list[dict]:
        """The phones that are logged in: {id, ip, agent, since, seen}, newest use first (the token itself never leaves this object)."""
        now = time.time()
        with self.lock:
            return sorted(({"id": self._id(k), "ip": m["ip"], "agent": m["agent"], "since": m["since"], "seen": m["seen"]}
                           for k, m in self.meta.items() if self.sessions.get(k, 0) > now), key=lambda d: -d["seen"])

    def disconnect(self, device: str | None = None) -> int:
        """One phone (by its id) or all of them are logged out: the phone shows the code page at its next look. Returns how many."""
        with self.lock:
            gone = [k for k in list(self.sessions) if device is None or self._id(k) == device]
            for k in gone:
                self.sessions.pop(k, None)
                self.meta.pop(k, None)
        return len(gone)

    def new_code(self) -> dict:
        """A new code, and every phone is logged out (the old code is of no use any more)."""
        if self.server is not None:
            self.pin = f"{secrets.randbelow(10**6):06d}"
            self.disconnect()
            self.fails.clear()
        return self.status()

    def touch(self, token: str) -> None:
        with self.lock:
            if token in self.meta:
                self.meta[token]["seen"] = time.time()

    def status(self) -> dict:
        on = self.server is not None
        addrs = lan_addresses() if on else []
        urls = [f"http://{a}:{self.port}/" for a in addrs]
        return {"on": on, "pin": self.pin if on else "", "port": self.port, "urls": urls, "qr": qr.svg(urls[0]) if urls else "",
                "connected": on and time.time() - self.last_seen < 15, "devices": self.devices() if on else []}

    # ---- checks used by the handler
    def try_pin(self, client: str, pin: str, agent: str = "") -> str | None:
        """A session code if the pin is right; None if not (counts a wrong try; after TRIES the address waits)."""
        now = time.time()
        with self.lock:
            tries = [t for t in self.fails.get(client, []) if now - t < WAIT_S]
            if len(tries) >= TRIES:
                raise PermissionError(f"Too many wrong codes: wait {int(WAIT_S - (now - tries[0]))} seconds")
            if self.pin and hmac.compare_digest(pin.strip(), self.pin):
                self.fails.pop(client, None)
                token = secrets.token_urlsafe(24)
                self.sessions = {k: v for k, v in self.sessions.items() if v > now}
                self.sessions[token] = now + SESSION_S
                self.meta[token] = {"ip": client, "agent": agent[:160], "since": now, "seen": now}
                return token
            tries.append(now)
            self.fails[client] = tries
            return None

    def allowed(self, token: str) -> bool:
        with self.lock:
            until = self.sessions.get(token or "", 0)
        return until > time.time()

    # ---- what the computer shows, and what the phone may ask of it
    @staticmethod
    def _clean(ctx: dict) -> dict:
        """Only known, small values of the page's report are kept."""
        def num(v, lo=-1e9, hi=1e9, default=0.0):
            try:
                return min(hi, max(lo, float(v)))
            except (TypeError, ValueError):
                return default
        out = {"view": re.sub(r"[^a-z_]", "", str(ctx.get("view", ""))[:20]), "lang": re.sub(r"[^a-z]", "", str(ctx.get("lang", ""))[:2]),
               "project": str(ctx.get("project") or "")[:80],
               "page": re.sub(r"[^A-Za-z0-9]", "", str(ctx.get("page") or ""))[:16], "visible": bool(ctx.get("visible", True)), "focus": bool(ctx.get("focus")),
               "idle": round(num(ctx.get("idle"), 0, 1e7, 1e7), 1)}
        r = ctx.get("reader")
        if isinstance(r, dict):
            out["reader"] = {"at": int(num(r.get("at"), 0, 1e6)), "total": int(num(r.get("total"), 0, 1e6)), "label": str(r.get("label") or "")[:12],
                             "single": bool(r.get("single")), "loupe": bool(r.get("loupe"))}
        c = ctx.get("calm")
        if isinstance(c, dict):
            out["calm"] = {"m": round(num(c.get("m"), 0, 1000), 2), "on": round(num(c.get("on"), 0, 1000, 6.0), 2), "off": round(num(c.get("off"), 0, 1000, 1.8), 2),
                           "level": re.sub(r"[^a-z]", "", str(c.get("level") or "")[:8]), "text": str(c.get("text") or "")[:80]}
        j = ctx.get("job")
        if isinstance(j, dict):
            out["job"] = {"kind": re.sub(r"[^a-z_]", "", str(j.get("kind") or "")[:20]), "project": str(j.get("project") or "")[:80], "pct": round(num(j.get("pct"), 0, 100), 1)}
        return out

    def sync(self, ctx: dict | None, after: int = 0) -> dict:
        """A page of the computer reports what it shows and takes the phone's requests meant for it since `after`: {on, cmds: [{id, action}], last}."""
        pid = ""
        now = time.time()
        with self.lock:
            if ctx is not None:
                c = self._clean(ctx)
                pid = c.get("page", "")
                self.pages[pid] = {**c, "t": now}
            for k in [k for k, v in self.pages.items() if now - v["t"] > CTX_FRESH_S]:
                del self.pages[k]
            self._choose()
            cmds = [c for c in self.cmds if c["id"] > after and c.get("target") in (None, "", pid)]
            self.cmds = self.cmds[-20:]
            return {"on": self.server is not None, "cmds": cmds, "last": self.cmd_id, "phones": len(self.meta)}

    def _choose(self) -> None:
        """Several jbs pages may be open (windows, tabs, the reading window): the phone follows the one that is visible and in use, then the one touched last."""
        if not self.pages:
            self.context, self.ctx_t = {}, 0.0
            return
        best = min(self.pages.values(), key=lambda v: (not (v["visible"] and v["focus"]), not v["visible"], v["idle"], -v["t"]))
        self.context, self.ctx_t = best, best["t"]

    def mode(self) -> str:
        """scan (a scan runs), read, pages, scan_idle (the scan view without a scan) or other (any other view, or the page is closed)."""
        eng = self.engine()
        if eng and getattr(eng, "running", False):
            return "scan"
        if time.time() - self.ctx_t > CTX_FRESH_S:
            return "other"
        return {"read": "read", "pages": "pages", "scan": "scan_idle"}.get(self.context.get("view", ""), "other")

    def command(self, action: str) -> dict:
        if action not in VIEW_ACTIONS.get(self.mode(), ()):
            raise ValueError("Not possible in the view the computer shows")
        with self.lock:
            self.cmd_id += 1
            self.cmds.append({"id": self.cmd_id, "action": action, "t": time.time(), "target": self.context.get("page", "")})
        return self.state()

    def state(self) -> dict:
        base = self._scan_state()
        mode = self.mode()
        fresh = time.time() - self.ctx_t <= CTX_FRESH_S
        ctx = self.context if fresh else {}
        base.update({"layout": mode, "lang": ctx.get("lang", ""), "view": ctx.get("view", ""), "reader": ctx.get("reader"), "job": ctx.get("job"),
                     "computer": fresh, "closing": self.closing})
        calm = ctx.get("calm")
        if calm and base.get("running") and base.get("motion") is not None:
            calm = {**calm, "m": base["motion"]}
        base["calm"] = calm
        lang = ctx.get("lang", "")
        if lang and base.get("running"):
            base["status"] = self._tr(base.get("status", ""), lang)
            base["hints"] = [self._tr(h, lang) for h in base.get("hints") or []]
        return base

    _tables: dict = {}

    def _tr(self, text: str, lang: str) -> str:
        """A message of the scan in the language of the computer's page (exact texts of the language files; anything else stays as it is)."""
        if not text or lang not in ("de", "es", "ga"):
            return text
        if lang not in self._tables:
            try:
                d = json.loads((Path(__file__).resolve().parent.parent / "web" / "lang" / f"{lang}.json").read_text(encoding="utf-8"))
                self._tables[lang] = {**d.get("ui", {}), **d.get("server", {})}
            except (OSError, ValueError):
                self._tables[lang] = {}
        return self._tables[lang].get(text, text)

    def _scan_state(self) -> dict:
        eng = self.engine()
        if not eng or not getattr(eng, "running", False):
            return {"running": False}
        s = eng.snapshot()
        light = s.get("light") or {}
        return {"running": True, "project": s["project"], "mode": s["mode"], "paused": s["paused"], "status": s["status"], "pages": s["pages"],
                "captures": s["captures"], "state": s["state"], "rate": s.get("rate_per_min"), "light": light.get("text", ""),
                "hints": (light.get("hints") or [])[:2], "level": light.get("level"), "last": s.get("last_scan"), "shift": bool(s.get("shift_pending")),
                "error": s.get("error"), "motion": s.get("motion")}

    def last_image(self, width: int = 520) -> bytes | None:
        """The last capture as a small JPEG, for the phone to see what was taken (nothing of it leaves the local network without the code)."""
        import sqlite3

        import cv2
        eng = self.engine()
        if not eng or not getattr(eng, "running", False):
            return None
        scan = (eng.snapshot() or {}).get("last_scan")
        if not scan:
            return None
        root = Path(eng.p.root)
        con = sqlite3.connect(f"file:{root / 'project.db'}?mode=ro", uri=True)
        try:
            row = con.execute("SELECT file FROM captures WHERE id=?", (int(scan),)).fetchone()
        finally:
            con.close()
        img = cv2.imread(str(root / row[0])) if row else None
        if img is None:
            return None
        img = cv2.resize(img, (width, int(img.shape[0] * width / img.shape[1])), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return buf.tobytes() if ok else None

    def act(self, action: str) -> dict:
        eng = self.engine()
        if action in READ_ACTIONS + PAGES_ACTIONS:
            return self.command(action)
        if action not in ACTIONS:
            raise KeyError("Unknown action")
        if not eng or not getattr(eng, "running", False):
            raise ValueError("No scan is running")
        names = {"trigger": "trigger", "undo": "undo", "retake": "retake", "newdoc": "new_document", "skip_shift": "skip_shift"}
        if action in names:
            getattr(eng, names[action])()
        elif action in ("pause", "resume"):
            eng.pause(action == "pause")
        else:
            eng.set_mode("auto" if action == "mode_auto" else "manual")
        return self.state()


class _Handler(BaseHTTPRequestHandler):
    owner: Remote
    server_version = "jbs-remote"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str = "application/json", cookie: str | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; manifest-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200, cookie: str | None = None):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), cookie=cookie)

    def _token(self) -> str:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "jbs_remote":
                return v
        return ""

    def _body(self) -> dict:
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 2000)
            data = json.loads(self.rfile.read(n) or b"{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, OSError):
            return {}

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        if path == "/state":
            if not self.owner.allowed(self._token()):
                return self._json({"error": "code"}, 401)
            self.owner.last_seen = time.time()
            self.owner.touch(self._token())
            return self._json(self.owner.state())
        if path == "/last.jpg":
            if not self.owner.allowed(self._token()):
                return self._json({"error": "code"}, 401)
            try:
                jpg = self.owner.last_image()
            except Exception:  # noqa: BLE001
                swallowed("remote.last_image")
                jpg = None
            return self._send(200, jpg, "image/jpeg") if jpg else self._json({"error": "no picture"}, 404)
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?")[0]
        if self.headers.get("X-JBS") != "1":                       # a page of another site cannot set this header
            return self._json({"error": "forbidden"}, 403)
        if path == "/login":
            try:
                token = self.owner.try_pin(self.client_address[0], str(self._body().get("pin", "")), self.headers.get("User-Agent", ""))
            except PermissionError as e:
                return self._json({"error": str(e)}, 429)
            if not token:
                return self._json({"error": "Wrong code"}, 401)
            return self._json({"ok": True}, cookie=f"jbs_remote={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_S}")
        if path == "/do":
            if not self.owner.allowed(self._token()):
                return self._json({"error": "code"}, 401)
            self.owner.last_seen = time.time()
            self.owner.touch(self._token())
            try:
                return self._json(self.owner.act(str(self._body().get("action", ""))))
            except (ValueError, KeyError) as e:
                return self._json({"error": str(e)}, 400)
            except Exception as e:  # noqa: BLE001
                swallowed("remote.act")
                return self._json({"error": str(e)}, 500)
        self._json({"error": "not found"}, 404)


def _wordmark() -> str:
    """The "jbs" outline of the web page (inline in its index.html), as a <symbol> for this page: the same drawing, not text."""
    try:
        html = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text(encoding="utf-8")
        return re.search(r'<symbol id="wm-jbs".*?</symbol>', html, re.S).group(0)
    except (OSError, AttributeError):
        return ""


STRINGS = {
 "en": {
  "code": "Code from the computer",
  "go": "Connect",
  "wrong": "Wrong code",
  "none": "No scan is running on the computer",
  "next": "Next page",
  "undo": "Undo",
  "pause": "Pause",
  "resume": "Go on",
  "retake": "Retake",
  "auto": "Auto",
  "manual": "By hand",
  "newdoc": "New document",
  "pages": "pages",
  "shift": "Turn the page",
  "paused": "Paused",
  "beta": "Beta",
  "scan_idle": "No scan is running. Start it on the computer.",
  "other": "The computer shows: {view}",
  "closed": "The jbs page on the computer is not open",
  "reading": "Reading",
  "prev": "Previous page",
  "next_r": "Next page",
  "prev10": "10 back",
  "next10": "10 on",
  "first": "First page",
  "last": "Last page",
  "loupe": "Magnifier",
  "single": "One page",
  "spread": "Two pages",
  "up": "Up",
  "down": "Down",
  "top": "Top",
  "end": "End",
  "raw": "Raw / page",
  "size": "Size",
  "page": "Page",
  "of": "of",
  "calm": "Calm of the book",
  "job": "Working",
  "views": {
   "home": "Start",
   "scan": "Scan",
   "pages": "Pages",
   "read": "Reading",
   "issues": "Check",
   "export": "Export",
   "queue": "Queue",
   "library": "Library",
   "todo": "To do",
   "settings": "Settings",
   "import": "Import",
   "bin": "Bin"
  },
  "bye": "jbs was closed",
  "byehint": "Start jbs on the computer again. This page connects by itself as soon as it is back.",
  "closing": "jbs is closing …",
  "retry": "Reconnecting …"
 },
 "de": {
  "code": "Code vom Rechner",
  "go": "Verbinden",
  "wrong": "Falscher Code",
  "none": "Am Rechner läuft kein Scan",
  "next": "Nächste Seite",
  "undo": "Zurück",
  "pause": "Pause",
  "resume": "Weiter",
  "retake": "Neu aufnehmen",
  "auto": "Automatik",
  "manual": "Von Hand",
  "newdoc": "Neues Dokument",
  "pages": "Seiten",
  "shift": "Seite umblättern",
  "paused": "Pause",
  "beta": "Beta",
  "scan_idle": "Es läuft kein Scan. Starte ihn am Rechner.",
  "other": "Der Rechner zeigt: {view}",
  "closed": "Die jbs-Seite am Rechner ist nicht offen",
  "reading": "Lesen",
  "prev": "Vorherige Seite",
  "next_r": "Nächste Seite",
  "prev10": "10 zurück",
  "next10": "10 weiter",
  "first": "Erste Seite",
  "last": "Letzte Seite",
  "loupe": "Lupe",
  "single": "Eine Seite",
  "spread": "Zwei Seiten",
  "up": "Hoch",
  "down": "Runter",
  "top": "Anfang",
  "end": "Ende",
  "raw": "Roh / Seite",
  "size": "Größe",
  "page": "Seite",
  "of": "von",
  "calm": "Ruhe des Buchs",
  "job": "Arbeitet",
  "views": {
   "home": "Start",
   "scan": "Scannen",
   "pages": "Seiten",
   "read": "Lesen",
   "issues": "Prüfen",
   "export": "Export",
   "queue": "Warteschlange",
   "library": "Bibliothek",
   "todo": "Aufgaben",
   "settings": "Einstellungen",
   "import": "Import",
   "bin": "Papierkorb"
  },
  "bye": "jbs wurde beendet",
  "byehint": "Starte jbs am Rechner neu. Diese Seite verbindet sich von selbst, sobald es wieder läuft.",
  "closing": "jbs wird beendet …",
  "retry": "Verbindung wird gesucht …"
 },
 "es": {
  "code": "Código del ordenador",
  "go": "Conectar",
  "wrong": "Código incorrecto",
  "none": "No hay ningún escaneo en el ordenador",
  "next": "Página siguiente",
  "undo": "Deshacer",
  "pause": "Pausa",
  "resume": "Seguir",
  "retake": "Repetir",
  "auto": "Automático",
  "manual": "A mano",
  "newdoc": "Documento nuevo",
  "pages": "páginas",
  "shift": "Pasa la página",
  "paused": "En pausa",
  "beta": "Beta",
  "scan_idle": "No hay ningún escaneo. Inícielo en el ordenador.",
  "other": "El ordenador muestra: {view}",
  "closed": "La página de jbs no está abierta en el ordenador",
  "reading": "Lectura",
  "prev": "Página anterior",
  "next_r": "Página siguiente",
  "prev10": "10 atrás",
  "next10": "10 adelante",
  "first": "Primera página",
  "last": "Última página",
  "loupe": "Lupa",
  "single": "Una página",
  "spread": "Dos páginas",
  "up": "Arriba",
  "down": "Abajo",
  "top": "Inicio",
  "end": "Final",
  "raw": "Bruto / página",
  "size": "Tamaño",
  "page": "Página",
  "of": "de",
  "calm": "Calma del libro",
  "job": "Trabajando",
  "views": {
   "home": "Inicio",
   "scan": "Escanear",
   "pages": "Páginas",
   "read": "Lectura",
   "issues": "Revisión",
   "export": "Exportar",
   "queue": "Cola",
   "library": "Biblioteca",
   "todo": "Tareas",
   "settings": "Ajustes",
   "import": "Importar",
   "bin": "Papelera"
  },
  "bye": "jbs se ha cerrado",
  "byehint": "Vuelva a iniciar jbs en el ordenador. Esta página se conecta sola en cuanto vuelva.",
  "closing": "jbs se está cerrando …",
  "retry": "Reconectando …"
 },
 "ga": {
  "code": "Cód ón ríomhaire",
  "go": "Ceangail",
  "wrong": "Cód mícheart",
  "none": "Níl scanadh ar siúl ar an ríomhaire",
  "next": "An chéad leathanach eile",
  "undo": "Cealaigh",
  "pause": "Sos",
  "resume": "Lean ar aghaidh",
  "retake": "Athghlac",
  "auto": "Uathoibríoch",
  "manual": "De láimh",
  "newdoc": "Doiciméad nua",
  "pages": "leathanaigh",
  "shift": "Iompaigh an leathanach",
  "paused": "Ar sos",
  "beta": "Béite",
  "scan_idle": "Níl scanadh ar siúl. Tosaigh é ar an ríomhaire.",
  "other": "Taispeánann an ríomhaire: {view}",
  "closed": "Níl leathanach jbs oscailte ar an ríomhaire",
  "reading": "Léamh",
  "prev": "An leathanach roimhe",
  "next_r": "An chéad leathanach eile",
  "prev10": "10 ar ais",
  "next10": "10 ar aghaidh",
  "first": "An chéad leathanach",
  "last": "An leathanach deireanach",
  "loupe": "Formhéadaitheoir",
  "single": "Leathanach amháin",
  "spread": "Dhá leathanach",
  "up": "Suas",
  "down": "Síos",
  "top": "Barr",
  "end": "Deireadh",
  "raw": "Amh / leathanach",
  "size": "Méid",
  "page": "Leathanach",
  "of": "as",
  "calm": "Socracht an leabhair",
  "job": "Ag obair",
  "views": {
   "home": "Tosaigh",
   "scan": "Scan",
   "pages": "Leathanaigh",
   "read": "Léamh",
   "issues": "Seiceáil",
   "export": "Easpórtáil",
   "queue": "Scuaine",
   "library": "Leabharlann",
   "todo": "Le déanamh",
   "settings": "Socruithe",
   "import": "Iompórtáil",
   "bin": "Araid bruscair"
  },
  "bye": "Dúnadh jbs",
  "byehint": "Tosaigh jbs arís ar an ríomhaire. Ceanglaíonn an leathanach seo leis féin nuair a bhíonn sé ar ais.",
  "closing": "Tá jbs á dhúnadh …",
  "retry": "Ag athcheangal …"
 }
}

PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>jbs remote</title><style>
:root{color-scheme:dark light;--bg:#111;--fg:#eee;--dim:#999;--b:#2a2a2a;--ok:#2e8b57;--warn:#c28a00;--bad:#b03030;--pri:#2563eb;--calm:#1fa89a;--mid:#a064c8;--hot:#e0654f}
@media(prefers-color-scheme:light){:root{--bg:#f4f4f2;--fg:#111;--dim:#666;--b:#ddd}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:18px system-ui,sans-serif;min-height:100dvh;display:flex;flex-direction:column;padding:env(safe-area-inset-top) 14px env(safe-area-inset-bottom)}
header{display:flex;align-items:baseline;gap:8px;padding:12px 2px}.wm{height:26px;aspect-ratio:1.3865;fill:currentColor;color:var(--fg);display:block;align-self:center}header small{color:var(--dim)}.sp{flex:1}
#st{padding:14px;border-radius:14px;background:var(--b);margin-bottom:12px}#st .big{font-size:28px;font-weight:700}#st .s{color:var(--dim);margin-top:4px;min-height:1.3em}
#st.ok{border-left:8px solid var(--ok)}#st.warn{border-left:8px solid var(--warn)}#st.bad{border-left:8px solid var(--bad)}
#calm{position:relative;height:12px;border-radius:6px;margin:0 0 12px;background:linear-gradient(90deg,var(--calm) 0 var(--a),var(--mid) var(--a) var(--bb),var(--hot) var(--bb));opacity:.9}
#calm i{position:absolute;top:-4px;width:6px;height:20px;border-radius:3px;background:var(--fg);left:var(--p);transform:translateX(-50%);transition:left .35s}
#job{height:8px;border-radius:4px;background:var(--b);margin:0 0 12px;overflow:hidden}#job i{display:block;height:100%;width:var(--w);background:var(--pri);transition:width .5s}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;flex:1;align-content:start}button{font:inherit;font-weight:600;border:0;border-radius:18px;background:var(--b);color:var(--fg);padding:18px 8px;min-height:84px}
button:active:not(:disabled){filter:brightness(1.3)}button.pri{background:var(--pri);color:#fff}button.w{grid-column:1/3}button.pri.w{min-height:150px;font-size:30px}button.on{outline:3px solid var(--pri)}
button.tall{min-height:190px;font-size:26px}button:disabled{opacity:.4}.ghost button{opacity:.22}
#login{margin:auto 0;text-align:center}
#login input{font:inherit;font-size:34px;letter-spacing:.3em;text-align:center;width:100%;padding:14px;border-radius:14px;border:2px solid var(--b);background:transparent;color:var(--fg)}
#login button{margin-top:14px;width:100%;background:var(--pri);color:#fff;min-height:64px}#err{color:var(--bad);min-height:1.5em;margin-top:8px}.hide{display:none!important}
#bye{position:fixed;inset:0;background:var(--bg);display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:24px;z-index:10}
#bye .wm{position:absolute;top:calc(14px + env(safe-area-inset-top));left:18px;height:30px}#bye h1{font-size:30px;margin:0 0 10px}#bye p{color:var(--dim);max-width:24em;margin:6px 0}#bye small{margin-top:18px;color:var(--dim)}
</style></head><body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true">__WM__</svg>
<header><svg class="wm" role="img" aria-label="jbs"><use href="#wm-jbs"/></svg><small id="beta"></small><span class="sp"></span><small id="proj"></small></header>
<div id="login" class="hide"><p id="lc"></p><input id="pin" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="······"><button id="go"></button><div id="err"></div></div>
<main id="main" class="hide"><div id="st"><div class="big" id="big">-</div><div class="s" id="sub"></div></div>
<div id="calm" class="hide" role="meter" aria-label=""><i></i></div><div id="job" class="hide"><i></i></div>
<img id="last" class="hide" alt="" style="width:100%;border-radius:14px;margin-bottom:12px">
<div class="grid" id="lay-scan"><button class="pri w" id="trigger"></button><button id="undo"></button><button id="retake"></button>
<button id="pause"></button><button id="mode"></button><button id="newdoc"></button><button id="shift"></button></div>
<div class="grid hide" id="lay-read"><button class="tall" id="page_prev"></button><button class="tall pri" id="page_next"></button>
<button id="page_prev10"></button><button id="page_next10"></button><button id="page_first"></button><button id="page_last"></button><button id="loupe"></button><button id="single"></button></div>
<div class="grid hide" id="lay-pages"><button class="tall" id="scroll_up"></button><button class="tall pri" id="scroll_down"></button>
<button id="scroll_top"></button><button id="scroll_end"></button><button id="raw_toggle"></button><button id="size_cycle"></button></div></main>
<div id="bye" class="hide" role="alert"><svg class="wm" role="img" aria-label="jbs"><use href="#wm-jbs"/></svg><h1 id="byeT"></h1><p id="byeP"></p><small id="byeS"></small></div>
<script>
const L=__STRINGS__;const $=i=>document.getElementById(i);let T=L.en,curLang="",S={},lastCaps=-1,wake=null,shown=null;
function setLang(code){const c=(code||navigator.language||"en").slice(0,2);if(c===curLang)return;curLang=c;T=L[c]||L.en;labels()}
function labels(){$("beta").textContent=T.beta;$("lc").textContent=T.code;$("go").textContent=T.go;$("calm").setAttribute("aria-label",T.calm);
 const m={trigger:"next",undo:"undo",retake:"retake",newdoc:"newdoc",shift:"shift",page_prev:"prev",page_next:"next_r",page_prev10:"prev10",page_next10:"next10",page_first:"first",page_last:"last",loupe:"loupe",scroll_up:"up",scroll_down:"down",scroll_top:"top",scroll_end:"end",raw_toggle:"raw",size_cycle:"size"};
 for(const k in m)$(k).textContent=(k==="page_prev"?"‹ ":k==="page_next"?"› ":k==="scroll_up"?"▲ ":k==="scroll_down"?"▼ ":"")+T[m[k]];
 if(S&&S.layout)paint(S)}
setLang("");
async function post(path,body){const r=await fetch(path,{method:"POST",headers:{"X-JBS":"1","Content-Type":"application/json"},body:JSON.stringify(body||{})});return[r.status,await r.json().catch(()=>({}))]}
function show(login){$("login").classList.toggle("hide",!login);$("main").classList.toggle("hide",login)}
const SCAN_BTNS=["trigger","undo","retake","pause","mode","newdoc","shift"];
function paint(s){S=s;show(false);setLang(s.lang);const mode=s.layout||(s.running?"scan":"other"),run=!!s.running;$("proj").textContent=run?s.project:(s.view&&T.views[s.view]||"");
 $("lay-scan").classList.toggle("hide",mode==="read"||mode==="pages");$("lay-read").classList.toggle("hide",mode!=="read");$("lay-pages").classList.toggle("hide",mode!=="pages");
 $("lay-scan").classList.toggle("ghost",mode!=="scan");
 let big="",sub="",cls="";
 if(mode==="scan"){big=s.paused?T.paused:s.pages+" "+T.pages;sub=s.status||"";cls=(s.error||s.level==="bad")?"bad":(s.paused||s.level==="warn"||(s.hints&&s.hints.length))?"warn":"ok"}
 else if(mode==="read"){const r=s.reader||{};big=T.reading;sub=r.total?T.page+" "+(r.label||r.at+1)+" · "+(r.at+1)+" "+T.of+" "+r.total:""}
 else if(mode==="pages"){big=T.views.pages;sub=""}
 else if(mode==="scan_idle"){big=T.none;sub=T.scan_idle}
 else {big=s.computer?T.none:T.closed;sub=s.computer?T.other.replace("{view}",T.views[s.view]||s.view||"-"):""}
 $("big").textContent=big;$("sub").textContent=sub;$("st").className=cls;
 // the scan buttons keep their places; in other views they stay but are greyed
 const on=mode==="scan";
 $("pause").textContent=s.paused?T.resume:T.pause;$("mode").textContent=s.mode==="auto"?T.manual:T.auto;
 for(const k of SCAN_BTNS)$(k).disabled=!on;
 if(on){$("undo").disabled=!(s.captures>0);$("retake").disabled=!(s.captures>0);$("shift").disabled=!s.shift}
 const r=s.reader||{};$("single").textContent=r.single?T.spread:T.single;$("loupe").classList.toggle("on",!!r.loupe);
 $("page_prev").disabled=!!r.total&&r.at<=0;$("page_next").disabled=!!r.total&&r.at>=r.total-1;
 $("page_prev10").disabled=!!r.total&&r.at<=0;$("page_next10").disabled=!!r.total&&r.at>=r.total-1;$("page_first").disabled=!!r.total&&r.at<=0;$("page_last").disabled=!!r.total&&r.at>=r.total-1;
 const c=s.calm,cb=$("calm");cb.classList.toggle("hide",!c||(mode!=="scan"&&mode!=="scan_idle"));
 if(c){const pos=m=>Math.min(1,Math.log1p(Math.max(0,m))/Math.log1p(c.on*2.2));cb.style.setProperty("--a",(100*pos(c.off))+"%");cb.style.setProperty("--bb",(100*pos(c.on))+"%");cb.style.setProperty("--p",(100*pos(c.m))+"%")}
 const j=s.job,jb=$("job");jb.classList.toggle("hide",!j);if(j)jb.firstChild.style.setProperty("--w",j.pct+"%");
 if(run&&lastCaps>=0&&s.captures>lastCaps&&navigator.vibrate)navigator.vibrate(60);lastCaps=run?s.captures:-1;
 if(run&&s.last&&s.last!==shown){shown=s.last;const im=$("last");im.onload=()=>im.classList.remove("hide");im.onerror=()=>im.classList.add("hide");im.src="/last.jpg?"+s.last}if(!run)$("last").classList.add("hide")}
let fails=0;
function bye(closing){$("byeT").textContent=closing?T.closing:T.bye;$("byeP").textContent=T.byehint;$("byeS").textContent=T.retry;$("bye").classList.remove("hide")}
async function poll(){try{const r=await fetch("/state");fails=0;$("bye").classList.add("hide");if(r.status===401){show(true);return}const d=await r.json();if(d.closing){paint(d);bye(true);return}paint(d)}catch(e){fails++;$("sub").textContent="...";if(fails>=3)bye(false)}}
async function act(a){const[c,d]=await post("/do",{action:a});if(c===401){show(true);return}if(d.layout!==undefined||d.running!==undefined)paint(d)}
for(const k of ["trigger","undo","retake","newdoc","page_prev","page_next","page_prev10","page_next10","page_first","page_last","loupe","single","scroll_up","scroll_down","scroll_top","scroll_end","raw_toggle","size_cycle"])$(k).onclick=()=>act(k);
$("shift").onclick=()=>act("skip_shift");
$("pause").onclick=()=>act(S.paused?"resume":"pause");$("mode").onclick=()=>act(S.mode==="auto"?"mode_manual":"mode_auto");
$("go").onclick=async()=>{const[c,d]=await post("/login",{pin:$("pin").value});if(c===200){$("err").textContent="";poll()}else $("err").textContent=c===401?T.wrong:(d.error||"")};
$("pin").onkeydown=e=>{if(e.key==="Enter")$("go").click()};
async function keepAwake(){try{if("wakeLock" in navigator)wake=await navigator.wakeLock.request("screen")}catch(e){}}
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible"){keepAwake();poll()}});
keepAwake();poll();setInterval(poll,800);
</script></body></html>
""".replace("__STRINGS__", json.dumps(STRINGS, ensure_ascii=False)).replace("__WM__", _wordmark())
