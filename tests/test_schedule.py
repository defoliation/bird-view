"""Offline schedule and credential regressions. Never contact a camera or real account."""

import json
import os
import secrets
import sys
import tempfile
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo

from birdview.camera import schedule as sch
from birdview.camera import vault
from birdview.camera.rtsp import Camera
from birdview.core.paths import Library
from birdview.web.console import running


class Solar(TestCase):
    def test_sun_and_custom(self):
        day = datetime(2026, 6, 21, 4, tzinfo=UTC)
        plan = sch.validate({"mode": "solar", "city": "上海"})
        self.assertEqual([plan["before"], plan["after"]], [30, 30])
        start, end = sch.window(plan, day)
        local = ZoneInfo("Asia/Shanghai")
        self.assertEqual(start.astimezone(local).hour, 4)
        self.assertEqual(end.astimezone(local).hour, 19)
        custom = sch.validate(
            {
                "mode": "solar",
                "lat": 31.23,
                "lon": 121.47,
                "zone": "Asia/Shanghai",
                "before": 0,
                "after": 0,
            }
        )
        self.assertEqual(
            sch.window(custom, day), (start + timedelta(minutes=30), end - timedelta(minutes=30))
        )
        self.assertTrue(sch.describe(plan, start)["active"])
        self.assertFalse(sch.describe(plan, end)["active"])
        self.assertFalse(sch.describe(plan, start - timedelta(seconds=1))["active"])
        self.assertNotEqual(sch.window(plan, day + timedelta(days=1))[0], start + timedelta(days=1))
        self.assertNotEqual(sch.window(plan, day + timedelta(days=170))[0].hour, start.hour)
        for city in sch.CITIES:
            self.assertIn(
                "日出", sch.describe(sch.validate({"mode": "solar", "city": city}), day)["text"]
            )

    def test_fixed_and_dst(self):
        plan = sch.validate(
            {"mode": "fixed", "zone": "America/New_York", "start": "22:30", "end": "06:00"}
        )
        dt = datetime(2026, 3, 8, 6, tzinfo=UTC)
        a, b = sch.window(plan, dt)
        self.assertEqual(b - a, timedelta(hours=6, minutes=30))
        self.assertTrue(a < dt < b)
        self.assertFalse(sch.describe(plan, b)["active"])

    def test_polar(self):
        plan = sch.validate({"mode": "solar", "lat": 78, "lon": 15, "zone": "Arctic/Longyearbyen"})
        self.assertTrue(sch.describe(plan, datetime(2026, 6, 21, 9, tzinfo=UTC))["active"])
        self.assertFalse(sch.describe(plan, datetime(2026, 12, 21, 9, tzinfo=UTC))["active"])

    def test_reject(self):
        for args in [
            {"mode": "solar"},
            {"mode": "solar", "city": "北京", "after": 181},
            {"mode": "solar", "city": "北京", "before": False},
            {"mode": "solar", "lat": 91, "lon": 120, "zone": "UTC"},
            {"mode": "solar", "lat": 10, "lon": 40, "zone": "../other"},
            {"mode": "fixed", "start": "07:00", "end": "07:00", "zone": "UTC"},
            {"mode": "fixed", "start": "25:00", "end": "12:00", "zone": "UTC"},
        ]:
            with self.assertRaises(ValueError):
                sch.validate(args)

    def test_two_days_and_interrupt(self):
        plan = sch.validate({"mode": "fixed", "start": "07:00", "end": "17:00", "zone": "UTC"})
        day = datetime(2026, 6, 21, tzinfo=UTC)
        clock = [day]
        stop = threading.Event()
        calls = []

        def advance(_):
            clock[0] = day + timedelta(days=len(calls), hours=7)

        def capture(gate):
            self.assertFalse(gate.is_set())
            calls.append(clock[0])
            clock[0] += timedelta(hours=10)
            self.assertTrue(gate.is_set())
            self.assertTrue(gate.wait(10))
            if len(calls) == 2:
                stop.set()

        with (
            patch.object(sch, "now_utc", side_effect=lambda: clock[0]),
            patch.object(stop, "wait", side_effect=advance),
        ):
            sch.run_schedule(plan, stop, lambda text: None, capture)
        self.assertEqual(calls, [day + timedelta(hours=7), day + timedelta(hours=31)])


class Credentials(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.lib = Library(self.folder / "data").ensure()
        self.keys = self.folder / "keys"
        self.enterContext(patch.dict(os.environ, {"BIRDVIEW_KEY_DIR": str(self.keys)}))
        self.enterContext(patch("birdview.camera.controller.scan"))
        self.enterContext(patch("birdview.camera.controller.verified", return_value=True))
        self.opts = {
            "host": "camera.invalid",
            "port": 554,
            "path": "/stream1",
            "user": "observer",
            "remember": True,
            "schedule": {"mode": "solar", "city": "北京"},
        }
        self.password = secrets.token_urlsafe(18) + "@!星"
        self.file = self.lib.settings / "camera.json"

    def api(self, server, route, code=200, **msg):
        conn = HTTPConnection(server.authority, timeout=5)
        try:
            conn.request(
                "POST" if msg else "GET",
                "/api/" + route,
                body=json.dumps(msg) if msg else None,
                headers={
                    "Origin": server.url.rstrip("/"),
                    "X-Bird-Journal": "manage",
                    "Content-Type": "application/json",
                },
            )
            res = conn.getresponse()
            raw = res.read()
            self.assertEqual(res.status, code)
            self.assertNotIn(b"sealed", raw)
            self.assertNotIn(self.password.encode(), raw)
            self.assertNotIn(b"dpapi:", raw)
            self.assertNotIn(b"fernet:", raw)
            return json.loads(raw)
        finally:
            conn.close()

    def test_roundtrip_api_restart_change_clear(self):
        with running(self.lib) as s:
            self.assertIn("北京", self.api(s, "cities"))
            self.assertIn(
                "日出",
                self.api(s, "schedule", action="preview", schedule=self.opts["schedule"])["text"],
            )
            self.api(s, "schedule", 400, action="preview", schedule={"mode": "solar"})
            state = self.api(s, "control", action="save", **self.opts, password=self.password)
            self.assertTrue(state["hasPassword"])
            data = json.loads(self.file.read_text("utf8"))
            self.assertNotIn("password", data)
            self.assertNotIn(self.password, json.dumps(data, ensure_ascii=False))
            self.assertTrue(
                data["sealed"].startswith("dpapi:" if sys.platform == "win32" else "fernet:")
            )
            saved = self.api(s, "settings")
            self.assertEqual(saved["schedule"]["before"], 30)
            self.api(s, "control", action="save", **(saved | {"level": 70}))
            self.assertEqual(json.loads(self.file.read_text("utf8"))["sealed"], data["sealed"])
        with running(self.lib) as s, patch("birdview.camera.controller.preview") as preview:
            for field, value in [
                ("host", "other.invalid"),
                ("user", "someone"),
                ("port", 555),
                ("path", "/other"),
            ]:
                self.api(s, "control", 400, action="test", **(self.opts | {field: value}))
            preview.assert_not_called()
            self.api(s, "control", action="test", **self.opts)
            s.controller.task.join(2)
            self.assertTrue(preview.call_args.args[0].password == self.password)
            self.api(s, "control", action="forget_password")
            self.assertFalse(self.api(s, "status")["hasPassword"])
            self.assertNotIn("sealed", json.loads(self.file.read_text("utf8")))
            self.assertEqual(self.api(s, "settings")["host"], self.opts["host"])

    def test_autostart_inside_and_outside(self):
        now = datetime(2026, 6, 21, 4, tzinfo=UTC)
        with (
            patch.object(sch, "now_utc", return_value=now),
            patch("birdview.camera.controller.monitor") as monitor,
        ):
            with running(self.lib) as s:
                self.api(
                    s, "control", action="save", **self.opts, password=self.password, autostart=True
                )
                monitor.assert_not_called()
            with running(self.lib) as s:
                s.controller.task.join(2)
                self.assertTrue(monitor.call_args.args[0].password == self.password)
                self.assertIsNone(monitor.call_args.args[4])
            self.assertEqual(monitor.call_count, 1)
        with (
            patch.object(sch, "now_utc", return_value=now + timedelta(hours=12)),
            patch("birdview.camera.controller.monitor") as monitor,
            running(self.lib) as s,
        ):
            for _ in range(30):
                if s.controller.status()["standby"]:
                    break
                threading.Event().wait(0.02)
            self.assertTrue(s.controller.status()["standby"])
            self.assertTrue(s.controller.status()["scheduled"])
            monitor.assert_not_called()
            self.api(s, "control", action="stop")
            s.controller.task.join(2)
            self.assertFalse(s.controller.task.is_alive())

    def test_scope_integrity_and_update(self):
        cam = Camera("camera.invalid", "user", self.password)
        sealed = vault.seal(cam, "main", self.lib.root)
        for changed, key, token in [
            (cam, "second", sealed),
            (replace(cam, path="/different"), "main", sealed),
            (cam, "main", sealed[:10] + "!" + sealed[12:]),
        ]:
            with self.assertRaises(vault.VaultError):
                vault.unseal(token, changed, key, self.lib.root)
        with running(self.lib) as s:
            self.api(s, "control", action="save", **self.opts, password=self.password)
            self.api(s, "control", action="save", **self.opts, password="new-" + self.password)
            with patch("birdview.camera.controller.preview") as preview:
                self.api(s, "control", action="preview", **self.opts)
                s.controller.task.join(2)
                self.assertTrue(preview.call_args.args[0].password == "new-" + self.password)
            self.api(s, "control", action="forget")
            self.assertFalse(self.file.exists())

    def test_no_plaintext_fallback(self):
        with (
            running(self.lib) as s,
            patch.object(vault, "seal", side_effect=vault.VaultError("failed")),
        ):
            self.api(s, "control", 400, action="save", **self.opts, password=self.password)
            self.assertFalse(self.file.exists())

    def test_key_directory(self):
        f = vault._cipher(True, self.lib.root)
        ciphertext = f.encrypt(self.password.encode())
        self.assertEqual(
            vault._cipher(False, self.lib.root).decrypt(ciphertext), self.password.encode()
        )
        self.assertFalse((self.lib.root / "device.key").exists())
        with (
            patch.dict(os.environ, {"BIRDVIEW_KEY_DIR": str(self.lib.root / "keys")}),
            self.assertRaises(vault.VaultError),
        ):
            vault._cipher(True, self.lib.root)

    def test_two_cameras_cannot_share_secrets(self):
        with running(self.lib) as srv, patch("birdview.camera.controller.preview") as preview:
            key = self.api(srv, "cameras", action="add", name="Garden")["id"]
            self.api(srv, "control", action="save", password=self.password, **self.opts)
            settings = srv.fleet.get(key).file
            settings.write_bytes(self.file.read_bytes())
            self.api(srv, "control", 400, action="test", camera=key, **self.opts)
            preview.assert_not_called()
            self.api(
                srv,
                "control",
                action="save",
                password="other-" + self.password,
                camera=key,
                **self.opts,
            )
            self.api(srv, "control", action="test", camera=key, **self.opts)
            srv.fleet.get(key).task.join(3)
            self.assertTrue(preview.call_args.args[0].password == "other-" + self.password)
            self.api(srv, "control", action="forget_password", camera=key)
            self.assertTrue(self.api(srv, "status")["hasPassword"])

    def test_start_remembers_and_stop_wakes_wait(self):
        now = datetime(2026, 6, 21, 16, tzinfo=UTC)
        with (
            patch.object(sch, "now_utc", return_value=now),
            patch("birdview.camera.controller.monitor") as monitor,
            running(self.lib) as s,
        ):
            s.controller.ready = True
            self.api(s, "control", action="start", password=self.password, **self.opts)
            self.assertTrue(s.controller.has_password)
            self.assertTrue(self.api(s, "status")["scheduled"])
            self.api(s, "control", action="stop")
            s.controller.task.join(2)
            self.assertFalse(s.controller.task.is_alive())
            monitor.assert_not_called()
            self.assertFalse(self.api(s, "status")["scheduled"])

    def test_mounted_secret_with_remember_off(self):
        mounted = self.folder / "mounted"
        token = secrets.token_hex(20)
        mounted.write_text(token, encoding="utf8")
        with (
            running(self.lib, secret=mounted) as s,
            patch("birdview.camera.controller.preview") as preview,
        ):
            self.api(s, "control", action="save", password=self.password, **self.opts)
            self.api(s, "control", action="test", **(self.opts | {"remember": False}))
            s.controller.task.join(2)
            self.assertTrue(preview.call_args.args[0].password == token)
            self.api(s, "control", action="test", **self.opts)
            s.controller.task.join(2)
            self.assertTrue(preview.call_args.args[0].password == self.password)
            self.assertNotIn(token.encode(), self.file.read_bytes())

    def test_opt_out_and_legacy(self):
        with running(self.lib) as s:
            self.api(s, "control", action="save", password=self.password, **self.opts)
            self.api(
                s,
                "control",
                action="save",
                password=self.password,
                **(self.opts | {"remember": False}),
            )
            self.assertNotIn("sealed", json.loads(self.file.read_text(encoding="utf8")))
            self.assertFalse(self.api(s, "status")["hasPassword"])
            self.assertNotIn(self.password.encode(), self.file.read_bytes())

    def test_scheduled_cut_finalizes_video(self):
        import av
        from PIL import Image

        from birdview.detection.stay import Detection
        from birdview.recording.recorder import run

        start = datetime(2026, 1, 1, tzinfo=UTC)
        now = [start]

        class Fake:
            def detect(self, frame):
                now[0] = start + timedelta(seconds=frame.time)
                return Detection(0.90, 200, 200, 90, 75)

        video = self.folder / "fixture.mkv"
        with av.open(str(video), "w") as dst:
            st = dst.add_stream("libx264", rate=10)
            st.cctx.width, st.cctx.height = 160, 90
            st.cctx.options = {"g": "10", "bf": "0"}
            for _ in range(80):
                dst.mux(st.encode(av.VideoFrame.from_image(Image.new("RGB", (160, 90), "green"))))
            dst.mux(st.encode())
        gate = sch.WindowStop(threading.Event(), start, start + timedelta(seconds=4))
        with patch.object(sch, "now_utc", side_effect=lambda: now[0]), av.open(str(video)) as src:
            run(src, Fake(), self.lib.recordings, gate, lambda _: None)
        (clip,) = self.lib.recordings.glob("*.mkv")
        self.assertFalse(list(self.lib.recordings.glob("*.part")))
        with av.open(str(clip)) as src:
            times = [f.time for f in src.decode(video=0)]
            self.assertAlmostEqual(times[-1], 4, delta=0.2)
