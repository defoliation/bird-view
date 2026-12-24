"""On-demand journal server. Only files referenced by the current journal are served."""

import base64
import hashlib
import ipaddress
import json
import re
import secrets
import threading
import time
from collections import deque
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from birdview.journal.trash import CLIP, change

TYPES = {
    ".mp4": "video/mp4",
    ".mkv": "video/x-matroska",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".csv": "text/csv; charset=utf-8",
}
ASSET = re.compile(
    r'["\x27]((?:视频/bird_\d{8}_\d{6}_\d{6}\.(?:mp4|jpg)|画面/bird_\d{8}_\d{6}_\d{6}_\d+\.\d+\.jpg|插画/[A-Z0-9]+\.(?:svg|png)))["\x27]'
)
# Merged originals inherit the same opt-in download policy as individual MKVs.
ORIGINAL = re.compile(
    r'"\.\./recordings/((?:bird_\d{8}_\d{6}_\d{6}|合并录像/\d{8}_\d{6}-\d{6}_(?:连续|含缺口)_[a-f0-9]{12})\.mkv)"'
)
TABLES = ("每日统计.csv", "全部出现.csv", "档案总览.csv", "来访明细.csv")


def allowed_host(host):
    ip = ipaddress.IPv4Address(host)
    if not ip.is_loopback and not any(
        ip in ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("只支持回环地址或指定的私有 IPv4 地址")
    return ip


def byte_range(header, size):
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", header)
    if not match or not size:
        return None
    left, right = match.groups()
    if not left and not right:
        return None
    if max(len(left), len(right)) > 20:
        return None
    start = int(left) if left else max(0, size - int(right))
    end = min(size - 1, int(right)) if left and right else size - 1
    return (start, end) if 0 <= start <= end < size else None


class Publication:
    def __init__(self, library, originals, camera_name=""):
        self.camera_name = camera_name
        self.library = library
        self.originals = originals
        self.lock = threading.Lock()
        self.edition = None

    def snapshot(self):
        with self.lock:
            folder = self.library.journal
            page = folder / "来访记录.html"
            if page.resolve() != page:
                raise FileNotFoundError()
            stat = page.stat()
            tag = f'"{stat.st_mtime_ns}-{stat.st_size}-{stat.st_ino}"'
            if self.camera_name:
                short = hashlib.sha256(self.camera_name.encode()).hexdigest()[:12]
                tag = tag[:-1] + f'-{short}"'
            if not self.edition or self.edition[0] != tag:
                html = page.read_text("utf8")
                assets = {"/" + name: folder / name for name in ASSET.findall(html)}
                for name in TABLES:
                    if f'href="{name}"' in html:
                        assets["/" + name] = folder / name
                if self.originals:
                    for name in ORIGINAL.findall(html):
                        assets["/recordings/" + name] = self.library.recordings / name
                else:
                    html = ORIGINAL.sub('""', html)
                if self.camera_name:
                    label = escape(self.camera_name)
                    html = html.replace(
                        "<title>窗台来客 · 鸟类观察档案</title>",
                        f"<title>{label} · 窗台来客</title>",
                        1,
                    )
                    html = html.replace("<h1>窗台来客</h1>", f"<h1>窗台来客 · {label}</h1>", 1)
                self.edition = (tag, html.encode("utf8"), assets)
            return self.edition


class JournalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, library, host="127.0.0.1", port=0, *, originals=False):
        self.shared = not allowed_host(host).is_loopback
        self.publication = Publication(library, originals or not self.shared)
        self.password = secrets.token_urlsafe(12) if self.shared else None
        self.code = str(10000000 + secrets.randbelow(90000000)) if self.shared else None
        self.lock = threading.Lock()
        self.failed_codes = deque()
        super().__init__((host, port), JournalHandler)
        self.authority = f"{host}:{self.server_port}"
        self.url = "http://" + self.authority + "/"

    def handle_error(self, request, client_address):
        # Never write a request line, credentials or client metadata to a log.
        pass


class JournalHandler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; img-src 'self'; media-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        super().end_headers()

    def reply(self, status, data=b"", mime="application/json", headers=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def permitted(self):
        if self.headers.get("Host") != self.server.authority:
            self.reply(403)
            return False
        if self.server.shared:
            expected = b"Basic " + base64.b64encode(("bird:" + self.server.password).encode())
            if not secrets.compare_digest(self.headers.get("Authorization", "").encode(), expected):
                self.reply(401, headers={"WWW-Authenticate": 'Basic realm="BirdView"'})
                return False
        return True

    def publication(self):
        return self.server.publication

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.permitted():
            return
        route = unquote(urlsplit(self.path).path)
        if route == "/api/video":
            return self.reply(200, json.dumps({"needsCode": self.server.shared}).encode())
        try:
            tag, html, assets = self.publication().snapshot()
            if route in ("/", "/来访记录.html"):
                return self.reply(200, html, "text/html; charset=utf-8", {"ETag": tag})
            path = assets.get(route)
            if path is None or path.resolve() != path:
                return self.reply(404)
            with path.open("rb") as stream:
                self.stream_file(path, stream)
        except (ConnectionError, TimeoutError):
            return
        except OSError:
            self.reply(404)

    def stream_file(self, path, stream):
        size = stream.seek(0, 2)
        header = self.headers.get("Range")
        bounds = byte_range(header, size) if header else (0, size - 1)
        if bounds is None:
            return self.reply(416, headers={"Content-Range": f"bytes */{size}"})
        start, end = bounds
        count = end - start + 1
        self.send_response(206 if header else 200)
        self.send_header("Content-Type", TYPES[path.suffix])
        self.send_header("Content-Length", str(count))
        self.send_header("Accept-Ranges", "bytes")
        if header:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if path.suffix in (".csv", ".mkv"):
            self.send_header("Content-Disposition", "attachment")
        self.end_headers()
        if self.command == "HEAD":
            return
        stream.seek(start)
        while count:
            block = stream.read(min(count, 256 * 1024))
            if not block:
                break
            self.wfile.write(block)
            count -= len(block)

    def expected_origin(self):
        return self.server.url.rstrip("/")

    def do_POST(self):
        if not self.permitted():
            return
        if self.path != "/api/video":
            return self.reply(404)
        if (
            self.headers.get("Origin") != self.expected_origin()
            or self.headers.get("X-Bird-Journal") != "manage"
            or self.headers.get_content_type() != "application/json"
        ):
            return self.reply(403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 512:
                return self.reply(413)
            msg = json.loads(self.rfile.read(length))
            if not isinstance(msg, dict):
                return self.reply(400)
            if self.server.shared:
                with self.server.lock:
                    attempts = self.server.failed_codes
                    now = time.monotonic()
                    while attempts and now - attempts[0] > 60:
                        attempts.popleft()
                    if len(attempts) >= 5:
                        return self.reply(429)
                    if not secrets.compare_digest(
                        str(msg.get("code", "")).encode(), self.server.code.encode()
                    ):
                        attempts.append(now)
                        return self.reply(401)
                    attempts.clear()
            if (
                type(msg["revision"]) is not int
                or not isinstance(msg["name"], str)
                or not CLIP.fullmatch(msg["name"])
            ):
                return self.reply(400)
            if msg["action"] not in ("trash", "restore"):
                return self.reply(400)
        except (KeyError, TypeError, ValueError):
            return self.reply(400)
        if not self.server.lock.acquire(blocking=False):
            return self.reply(423)
        try:
            status = change(self.publication().library, msg["action"], msg["name"], msg["revision"])
        except Exception:  # noqa: BLE001 - keep private diagnostics inside the operation boundary
            status = 503
        finally:
            self.server.lock.release()
        self.reply(status)
