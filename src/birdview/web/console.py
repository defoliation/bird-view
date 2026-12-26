"""Camera control is separate from the optional view-only LAN publication."""

import hashlib
import json
import os
import re
import secrets
import signal
import threading
import time
from contextlib import contextmanager
from http.cookies import CookieError, SimpleCookie
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from birdview.camera import schedule
from birdview.camera.controller import InputError
from birdview.camera.fleet import Fleet
from birdview.core.storage import atomic, read, single_instance
from birdview.species.panel import Panel
from birdview.web.server import JournalHandler, Publication

ROOT = Path(__file__).parent
ASSETS = {
    "/": ("templates/console.html", "text/html"),
    "/console.css": ("static/console.css", "text/css"),
    "/console.js": ("static/console.js", "text/javascript"),
}


class Access:
    """A local desktop needs no login. Containers require an initial administrator."""

    def __init__(self, path):
        self.path = path
        self.sessions = {}
        self.lock = threading.Lock()
        self.failed = []

    def mode(self, header):
        if not self.path:
            return "open"
        if not self.path.is_file():
            return "setup"
        try:
            cookie = SimpleCookie(header or "")
        except CookieError:
            return "login"
        token = cookie.get("bv_session")
        if token and self.sessions.get(token.value, 0) > time.monotonic():
            return "open"
        return "login"

    def enter(self, action, password):
        if not self.path or not isinstance(password, str) or not 10 <= len(password) <= 128:
            raise InputError("请输入 10 至 128 个字符的管理密码。")
        with self.lock:
            now = time.monotonic()
            self.failed = [t for t in self.failed if now - t < 60]
            if len(self.failed) >= 6:
                raise InputError("请稍后再试。")
            exists = self.path.is_file()
            if (action == "setup") == exists:
                raise InputError("状态已变化，请刷新页面。")
            if exists:
                saved = read(self.path)
                salt = bytes.fromhex(saved["salt"])
            else:
                salt = secrets.token_bytes(16)
            result = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()
            if exists:
                if not secrets.compare_digest(result, saved["hash"]):
                    self.failed.append(now)
                    raise InputError("管理密码不正确。")
            else:
                atomic(self.path, json.dumps({"salt": salt.hex(), "hash": result}))
            self.failed.clear()
            token = secrets.token_urlsafe(32)
            self.sessions = {key: t for key, t in self.sessions.items() if t > now}
            self.sessions[token] = now + 43200
            return token

    def logout(self, header):
        with self.lock:
            cookie = SimpleCookie(header or "")
            if "bv_session" in cookie:
                self.sessions.pop(cookie["bv_session"].value, None)


class Console(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, lib, *, container=False, port=0, origin=None, secret=None, bind=None):
        self.shared = False
        self.publication = Publication(lib, True)
        self.lock = threading.Lock()
        self.access = Access(lib.settings / "admin.json" if container else None)
        host = bind or ("0.0.0.0" if container else "127.0.0.1")
        if not container and host != "127.0.0.1":
            raise ValueError("仅限本机")
        super().__init__((host, port), Handler)
        try:
            external = urlsplit(origin or f"http://127.0.0.1:{self.server_port}")
            if (
                external.scheme not in ("http", "https")
                or not external.hostname
                or external.path not in ("", "/")
                or external.password
                or external.username
                or external.query
                or external.fragment
            ):
                raise ValueError("BIRDVIEW_ORIGIN 无效")
            self.authority = external.netloc
            self.url = f"{external.scheme}://{external.netloc}/"
            self.authorities = {self.authority}
            if external.hostname in ("localhost", "127.0.0.1"):
                suffix = f":{external.port}" if external.port else ""
                self.authorities.update(("localhost" + suffix, "127.0.0.1" + suffix))
            self.fleet = Fleet(lib, secret)
            self.controller = self.fleet.get("main")
            self.ai = Panel(self.fleet, container)
            self.publication.camera_name = self.fleet.info["main"]["name"]
            self.publications = {"main": self.publication}
        except BaseException:
            self.server_close()
            raise

    def handle_error(self, request, client_address):
        pass

    def close(self):
        self.server_close()
        self.fleet.signal_close()
        self.ai.close()
        self.fleet.close()


class Handler(JournalHandler):
    def state(self):
        return self.server.access.mode(self.headers.get("Cookie"))

    def permitted(self):
        if self.headers.get("Host") not in self.server.authorities:
            self.reply(403)
            return False
        if self.state() != "open":
            self.reply(401)
            return False
        return True

    def respond(self, status, value, headers=None):
        self.reply(status, json.dumps(value, ensure_ascii=False).encode(), headers=headers)

    def publication(self):
        return getattr(self, "_pub", self.server.publication)

    def scope_journal(self, route):
        # Resolve only registered opaque IDs. Never derive a path from a request.
        m = re.fullmatch(r"/c/(c[a-f0-9]{12})/(journal/.*|recordings/.*|api/video)", route)
        if not m:
            return False
        key, rel = m.groups()
        with self.server.fleet.lock:
            ctrl = self.server.fleet.get(key)
            if key not in self.server.publications:
                self.server.publications[key] = Publication(
                    ctrl.lib, True, self.server.fleet.info[key]["name"]
                )
            self._pub = self.server.publications[key]
        self.path = "/" + rel.removeprefix("journal/")
        return True

    def do_GET(self):
        route = self.path.split("?", 1)[0]
        if route == "/healthz":
            return self.respond(200, {"ok": True})
        if self.headers.get("Host") not in self.server.authorities:
            return self.reply(403)
        if route in ASSETS:
            file, mime = ASSETS[route]
            return self.reply(200, (ROOT / file).read_bytes(), mime + "; charset=utf-8")
        if route == "/api/access":
            return self.respond(200, {"mode": self.state(), "login": bool(self.server.access.path)})
        if not self.permitted():
            return
        try:
            if route.startswith("/c/"):
                if not self.scope_journal(route):
                    return self.reply(404)
                return super().do_GET()
            if route == "/api/cities":
                return self.respond(200, schedule.CITIES)
            if route == "/api/cameras":
                return self.respond(200, {"cameras": self.server.fleet.listing()})
            key = parse_qs(urlsplit(self.path).query, keep_blank_values=True).get(
                "camera", ["main"]
            )[0]
            control = self.server.fleet.get(key)
            if route == "/api/ai":
                return self.respond(200, self.server.ai.status(key))
        except InputError:
            return self.reply(404)
        except (OSError, ValueError, KeyError):
            return self.respond(503, {"error": "暂时无法读取档案。"})
        if route == "/api/settings":
            return self.respond(200, control.config())
        if route == "/api/status":
            return self.respond(200, control.status())
        if route == "/api/frame":
            frame = control.read_frame()
            if not frame:
                return self.reply(204)
            return self.reply(200, frame, "image/jpeg")
        if route == "/journal":
            self.path = "/来访记录.html"
        return super().do_GET()

    def expected_origin(self):
        return self.server.url.split(":", 1)[0] + "://" + self.headers["Host"]

    def do_POST(self):
        host = self.headers.get("Host")
        scheme = self.server.url.split(":", 1)[0]
        if (
            host not in self.server.authorities
            or self.headers.get("Origin") != f"{scheme}://{host}"
            or self.headers.get("X-Bird-Journal") != "manage"
            or self.headers.get_content_type() != "application/json"
        ):
            return self.reply(403)
        if self.path.startswith("/c/"):
            if not self.permitted():
                return
            try:
                if not self.path.endswith("/api/video") or not self.scope_journal(self.path):
                    return self.reply(404)
            except InputError:
                return self.reply(404)
        if self.path == "/api/video":
            return super().do_POST()
        if self.path not in ("/api/control", "/api/cameras", "/api/ai", "/api/schedule"):
            return self.reply(404)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 8192:
                return self.reply(413)
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or not isinstance(data.get("action"), str):
                return self.reply(400)
            action = data.pop("action")
            if self.path == "/api/control" and action in ("login", "setup"):
                token = self.server.access.enter(action, data.get("password"))
                flags = "Path=/; HttpOnly; SameSite=Strict" + (
                    "; Secure" if scheme == "https" else ""
                )
                return self.respond(200, {}, {"Set-Cookie": f"bv_session={token}; {flags}"})
            if not self.permitted():
                return
            key = data.pop("camera", "main")
            if self.path == "/api/schedule":
                self.server.fleet.get(key)
                try:
                    plan = schedule.validate(data.get("schedule"))
                    if plan["mode"] not in ("solar", "fixed"):
                        raise InputError("请选择定时模式。")
                    return self.respond(200, schedule.describe(plan))
                except ValueError as exc:
                    raise InputError(str(exc)) from None
            if self.path == "/api/cameras":
                with self.server.ai.lock:
                    if action == "remove" and self.server.ai.current == key:
                        raise InputError("请等待该摄像头的识别任务结束。")
                    selected = self.server.fleet.change(action, key, data.get("name"))
                    if action == "rename" and key in self.server.publications:
                        self.server.publications[key].camera_name = self.server.fleet.info[key][
                            "name"
                        ]
                    if action == "remove":
                        self.server.ai.auto.pop(key, None)
                        self.server.publications.pop(key, None)
                return self.respond(200, {"id": selected, "cameras": self.server.fleet.listing()})
            if self.path == "/api/ai":
                self.server.ai.command(key, action, data)
                return self.respond(200, self.server.ai.status(key))
            if action == "logout":
                self.server.access.logout(self.headers.get("Cookie"))
                return self.respond(
                    200,
                    {},
                    {"Set-Cookie": "bv_session=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"},
                )
            with self.server.ai.lock:
                ctrl = self.server.fleet.get(key)
                saved = ctrl.config()
                changed = action == "forget" or (
                    action in ("save", "start")
                    and any(
                        data.get(field, default) != saved.get(field, default)
                        for field, default in (
                            ("host", ""),
                            ("port", 554),
                            ("path", ""),
                            ("user", ""),
                        )
                    )
                )
                result = self.server.fleet.command(key, action, data)
                if changed and key in self.server.ai.auto:
                    self.server.ai.command(key, "pause", {})
            return self.respond(200, result)
        except InputError as exc:
            self.respond(400, {"error": str(exc)})
        except (ValueError, TypeError, RecursionError, KeyError):
            self.respond(400, {"error": "请检查参数格式。"})
        except OSError:
            self.respond(503, {"error": "读写失败，请检查数据卷权限和剩余空间。"})


@contextmanager
def running(lib, **kwargs):
    with single_instance(lib.state / "console.lock") as acquired:
        if not acquired:
            raise RuntimeError("该数据目录已有控制台")
        server = Console(lib, **kwargs)
        thread = threading.Thread(target=server.serve_forever, name="console", daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
            server.close()


def serve(library, container=False, port=None):
    done = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: done.set())
    signal.signal(signal.SIGINT, lambda *_: done.set())
    with running(
        library,
        container=container,
        port=port if port is not None else 8787,
        origin=os.getenv("BIRDVIEW_ORIGIN") if container else None,
        secret=os.getenv("BIRDVIEW_CAMERA_PASSWORD_FILE") if container else None,
    ) as server:
        if not container:
            print(server.url, flush=True)
        done.wait()
