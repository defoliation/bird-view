"""End-to-end loopback admin and camera controls without a real camera."""

import json
import secrets
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from birdview.camera.controller import Controller, InputError
from birdview.core.paths import Library
from birdview.web.console import running


class ConsoleTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(Path(tmp.name).resolve()).ensure()
        self.options = {
            "host": "camera.invalid",
            "user": "observer",
            "port": 554,
            "path": "/stream1",
            "level": 75,
            "light": False,
        }
        self.cookie = ""

    def request(self, srv, route, **body):
        conn = HTTPConnection(srv.authority, timeout=6)
        headers = {
            "Origin": srv.url.rstrip("/"),
            "Content-Type": "application/json",
            "X-Bird-Journal": "manage",
            "Cookie": self.cookie,
        }
        try:
            conn.request(
                "POST" if body else "GET",
                route,
                body=json.dumps(body) if body else None,
                headers=headers,
            )
            resp = conn.getresponse()
            if resp.getheader("Set-Cookie"):
                self.cookie = resp.getheader("Set-Cookie").split(";")[0]
            return resp.status, resp.read()
        finally:
            conn.close()

    def test_container_onboarding_and_restart(self):
        password = secrets.token_urlsafe(16)
        camera_password = secrets.token_urlsafe(16)
        with running(self.lib, container=True, bind="127.0.0.1") as srv:
            self.assertEqual(self.request(srv, "/journal")[0], 401)
            self.assertEqual(self.request(srv, "/api/status")[0], 401)
            self.assertEqual(self.request(srv, "/healthz")[0], 200)
            self.assertEqual(
                self.request(srv, "/api/control", action="setup", password=password)[0], 200
            )
            status, _ = self.request(
                srv, "/api/control", action="save", password=camera_password, **self.options
            )
            self.assertEqual(status, 200)
            self.assertEqual(
                json.loads(self.request(srv, "/api/settings")[1]),
                dict(self.options, autostart=False),
            )
            for path in self.lib.settings.glob("*.json"):
                text = path.read_text("utf8")
                self.assertNotIn(password, text)
                self.assertNotIn(camera_password, text)
        with running(self.lib, container=True, bind="127.0.0.1") as srv:
            self.assertEqual(self.request(srv, "/api/settings")[0], 401)
            self.assertEqual(
                self.request(srv, "/api/control", action="login", password=password)[0], 200
            )
            self.assertEqual(
                json.loads(self.request(srv, "/api/settings")[1])["host"], "camera.invalid"
            )
            self.assertEqual(self.request(srv, "/api/control", action="forget")[0], 200)
            self.assertEqual(self.request(srv, "/api/settings")[1], b"{}")
            self.assertEqual(self.request(srv, "/api/control", action="logout")[0], 200)
            self.assertEqual(self.request(srv, "/journal")[0], 401)

    def test_page_assets_and_preview(self):
        def capture(camera, stop, show, *, snapshot):
            show(Image.new("RGB", (64, 36), "green"), "OK")

        with running(self.lib) as srv, patch("birdview.camera.controller.preview", capture):
            for path in ("/", "/console.js", "/console.css"):
                self.assertEqual(self.request(srv, path)[0], 200)
            self.assertEqual(
                self.request(srv, "/api/control", action="test", **self.options)[0], 200
            )
            srv.controller.task.join(3)
            self.assertTrue(self.request(srv, "/api/frame")[1].startswith(b"\xff\xd8"))
            self.request(srv, "/api/control", action="stop")
            self.assertEqual(self.request(srv, "/api/frame")[0], 204)
            self.assertFalse(srv.controller.file.exists())

    def test_reject_invalid_settings_before_writing(self):
        with running(self.lib) as srv:
            for bad in (
                {"host": ""},
                {"port": -5},
                {"path": "no-slash"},
                {"path": "/live?secret=a"},
                {"autostart": True},
            ):
                with self.assertRaises(InputError):
                    srv.controller.command("save", self.options | bad)
            self.assertFalse(srv.controller.file.exists())

    def test_mounted_secret_and_restart(self):
        secret = self.lib.root / "external.txt"
        secret.write_text(secrets.token_urlsafe(12))
        with (
            patch("birdview.camera.controller.verified", return_value=True),
            patch("birdview.camera.controller.monitor") as monitor,
        ):
            controller = Controller(self.lib, secret=secret)
            try:
                controller.command("save", dict(self.options, autostart=True))
                self.assertFalse(monitor.called)
                with self.assertRaises(InputError):
                    controller.command("test", dict(self.options, host="other.invalid"))
            finally:
                controller.close()
            controller = Controller(self.lib, secret=secret)
            controller.close()
            self.assertEqual(monitor.call_count, 1)
            self.assertEqual(monitor.call_args.args[0].password, secret.read_text())
            self.assertNotIn(secret.read_text(), controller.file.read_text("utf8"))
