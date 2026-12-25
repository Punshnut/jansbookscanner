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

    def state(self) -> dict:
        eng = self.engine()
        if not eng or not getattr(eng, "running", False):
            return {"running": False}
        s = eng.snapshot()
        light = s.get("light") or {}
        return {"running": True, "project": s["project"], "mode": s["mode"], "paused": s["paused"], "status": s["status"], "pages": s["pages"],
                "captures": s["captures"], "state": s["state"], "rate": s.get("rate_per_min"), "light": light.get("text", ""),
                "hints": (light.get("hints") or [])[:2], "level": light.get("level"), "last": s.get("last_scan"), "shift": bool(s.get("shift_pending")),
                "error": s.get("error")}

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


STRINGS = {
    "en": {"code": "Code from the computer", "go": "Connect", "wrong": "Wrong code", "none": "No scan is running on the computer", "next": "Next page",
           "undo": "Undo", "pause": "Pause", "resume": "Go on", "retake": "Retake", "auto": "Auto", "manual": "By hand", "newdoc": "New document",
           "pages": "pages", "shift": "Turn the page", "paused": "Paused", "beta": "Beta"},
    "de": {"code": "Code vom Rechner", "go": "Verbinden", "wrong": "Falscher Code", "none": "Am Rechner läuft kein Scan", "next": "Nächste Seite",
           "undo": "Zurück", "pause": "Pause", "resume": "Weiter", "retake": "Neu aufnehmen", "auto": "Automatik", "manual": "Von Hand", "newdoc": "Neues Dokument",
           "pages": "Seiten", "shift": "Seite umblättern", "paused": "Pause", "beta": "Beta"},
    "es": {"code": "Código del ordenador", "go": "Conectar", "wrong": "Código incorrecto", "none": "No hay ningún escaneo en el ordenador", "next": "Página siguiente",
           "undo": "Deshacer", "pause": "Pausa", "resume": "Seguir", "retake": "Repetir", "auto": "Automático", "manual": "A mano", "newdoc": "Documento nuevo",
           "pages": "páginas", "shift": "Pasa la página", "paused": "En pausa", "beta": "Beta"},
    "ga": {"code": "Cód ón ríomhaire", "go": "Ceangail", "wrong": "Cód mícheart", "none": "Níl scanadh ar siúl ar an ríomhaire", "next": "An chéad leathanach eile",
           "undo": "Cealaigh", "pause": "Sos", "resume": "Lean ar aghaidh", "retake": "Athghlac", "auto": "Uathoibríoch", "manual": "De láimh", "newdoc": "Doiciméad nua",
           "pages": "leathanaigh", "shift": "Iompaigh an leathanach", "paused": "Ar sos", "beta": "Béite"}}

PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>jbs remote</title><style>
:root{color-scheme:dark light;--bg:#111;--fg:#eee;--dim:#999;--b:#2a2a2a;--ok:#2e8b57;--warn:#c28a00;--bad:#b03030;--pri:#2563eb}
@media(prefers-color-scheme:light){:root{--bg:#f4f4f2;--fg:#111;--dim:#666;--b:#ddd}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:18px system-ui,sans-serif;min-height:100dvh;display:flex;flex-direction:column;padding:env(safe-area-inset-top) 14px env(safe-area-inset-bottom)}
header{display:flex;align-items:baseline;gap:8px;padding:12px 2px}header b{font-size:22px}header small{color:var(--dim)}.sp{flex:1}
#st{padding:14px;border-radius:14px;background:var(--b);margin-bottom:12px}#st .big{font-size:30px;font-weight:700}#st .s{color:var(--dim);margin-top:4px;min-height:1.3em}
#st.ok{border-left:8px solid var(--ok)}#st.warn{border-left:8px solid var(--warn)}#st.bad{border-left:8px solid var(--bad)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;flex:1}button{font:inherit;font-weight:600;border:0;border-radius:18px;background:var(--b);color:var(--fg);padding:18px 8px;min-height:84px}
button:active{filter:brightness(1.3)}button.pri{background:var(--pri);color:#fff;grid-column:1/3;min-height:150px;font-size:30px}button.on{outline:3px solid var(--pri)}
button:disabled{opacity:.4}
#login{margin:auto 0;text-align:center}
#login input{font:inherit;font-size:34px;letter-spacing:.3em;text-align:center;width:100%;padding:14px;border-radius:14px;border:2px solid var(--b);background:transparent;color:var(--fg)}
#login button{margin-top:14px;width:100%;background:var(--pri);color:#fff;min-height:64px}#err{color:var(--bad);min-height:1.5em;margin-top:8px}.hide{display:none!important}
</style></head><body>
<header><b>jbs</b><small id="beta"></small><span class="sp"></span><small id="proj"></small></header>
<div id="login" class="hide"><p id="lc"></p><input id="pin" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="······"><button id="go"></button><div id="err"></div></div>
<main id="main" class="hide"><div id="st"><div class="big" id="big">-</div><div class="s" id="sub"></div></div>
<img id="last" class="hide" alt="" style="width:100%;border-radius:14px;margin-bottom:12px">
<div class="grid"><button class="pri" id="trigger"></button><button id="undo"></button><button id="retake"></button>
<button id="pause"></button><button id="mode"></button><button id="newdoc"></button><button id="shift" class="hide"></button></div></main>
<script>
const L=__STRINGS__;const lang=(navigator.language||"en").slice(0,2);const T=L[lang]||L.en;const $=i=>document.getElementById(i);
$("beta").textContent=T.beta;$("lc").textContent=T.code;$("go").textContent=T.go;
$("trigger").textContent=T.next;$("undo").textContent=T.undo;$("retake").textContent=T.retake;$("newdoc").textContent=T.newdoc;$("shift").textContent=T.shift;
let S={},lastCaps=-1,wake=null,shown=null;
async function post(path,body){const r=await fetch(path,{method:"POST",headers:{"X-JBS":"1","Content-Type":"application/json"},body:JSON.stringify(body||{})});return[r.status,await r.json().catch(()=>({}))]}
function show(login){$("login").classList.toggle("hide",!login);$("main").classList.toggle("hide",login)}
function paint(s){S=s;show(false);const run=s.running;$("proj").textContent=run?s.project:"";
 $("big").textContent=run?(s.paused?T.paused:s.pages+" "+T.pages):T.none;
 $("sub").textContent=run?(s.status||""):"";
 const cls=!run?"":(s.error||s.level==="bad")?"bad":(s.paused||s.level==="warn"||(s.hints&&s.hints.length))?"warn":"ok";$("st").className=cls;
 $("pause").textContent=s.paused?T.resume:T.pause;$("mode").textContent=s.mode==="auto"?T.manual:T.auto;
 $("shift").classList.toggle("hide",!s.shift);
 for(const b of document.querySelectorAll("button"))b.disabled=!run;
 if(run&&lastCaps>=0&&s.captures>lastCaps&&navigator.vibrate)navigator.vibrate(60);lastCaps=run?s.captures:-1;if(run&&s.last&&s.last!==shown){shown=s.last;const im=$("last");im.onload=()=>im.classList.remove("hide");im.onerror=()=>im.classList.add("hide");im.src="/last.jpg?"+s.last}if(!run){shown=null;$("last").classList.add("hide")}}
async function poll(){try{const r=await fetch("/state");if(r.status===401){show(true);return}paint(await r.json())}catch(e){$("sub").textContent="..."}}
async function act(a){const[c,d]=await post("/do",{action:a});if(c===401){show(true);return}if(d.running!==undefined)paint(d)}
$("trigger").onclick=()=>act("trigger");$("undo").onclick=()=>act("undo");
$("retake").onclick=()=>act("retake");$("newdoc").onclick=()=>act("newdoc");$("shift").onclick=()=>act("skip_shift");
$("pause").onclick=()=>act(S.paused?"resume":"pause");$("mode").onclick=()=>act(S.mode==="auto"?"mode_manual":"mode_auto");
$("go").onclick=async()=>{const[c,d]=await post("/login",{pin:$("pin").value});if(c===200){$("err").textContent="";poll()}else $("err").textContent=c===401?T.wrong:(d.error||"")};
$("pin").onkeydown=e=>{if(e.key==="Enter")$("go").click()};
async function keepAwake(){try{if("wakeLock" in navigator)wake=await navigator.wakeLock.request("screen")}catch(e){}}
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible"){keepAwake();poll()}});
keepAwake();poll();setInterval(poll,1000);
</script></body></html>
""".replace("__STRINGS__", json.dumps(STRINGS, ensure_ascii=False))
