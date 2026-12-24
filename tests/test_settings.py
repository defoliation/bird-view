"""Only loopback, disposable camera libraries and synthetic video. No cloud calls."""

import json
import secrets
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

import av
import numpy as np

from birdview.core.paths import Library
from birdview.core.storage import atomic
from birdview.detection.stay import Detection
from birdview.journal.trash import EDITION
from birdview.species import provider
from birdview.web.console import running


class Settings(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(Path(tmp.name).resolve()).ensure()
        self.opts = {"host": "one.invalid", "user": "observer", "path": "/main", "light": False}

    def http(self, s, route, **body):
        conn = HTTPConnection(s.authority, timeout=8)
        try:
            conn.request(
                "POST" if body else "GET",
                route,
                body=json.dumps(body) if body else None,
                headers={
                    "Origin": s.url[:-1],
                    "Content-Type": "application/json",
                    "X-Bird-Journal": "manage",
                },
            )
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def api(self, s, route, **body):
        code, data = self.http(s, "/api/" + route, **body)
        self.assertEqual(code, 200, data[:100])
        return json.loads(data)

    def add(self, s):
        return self.api(s, "cameras", action="add", name="Back garden")["id"]

    def test_independent_configuration_restart_and_restore(self):
        pw = secrets.token_urlsafe(15)
        with running(self.lib) as s:
            self.api(s, "control", action="save", password=pw, **self.opts)
            key = self.add(s)
            other = s.fleet.get(key).lib
            self.assertNotEqual(other.recordings, self.lib.recordings)
            self.assertEqual(other.models, self.lib.models)
            self.assertEqual(self.api(s, "settings?camera=" + key), {})
            self.api(
                s,
                "control",
                action="save",
                camera=key,
                password=pw,
                **(self.opts | {"host": "two.invalid", "light": True}),
            )
            for folder in [self.lib.settings, other.settings]:
                for p in folder.glob("*.json"):
                    self.assertNotIn(pw, p.read_text(encoding="utf8"))
            self.assertEqual(self.http(s, "/api/cameras", action="add", name="Back garden")[0], 400)
            self.assertEqual(self.http(s, "/api/settings?camera=bad")[0], 404)
            self.api(s, "cameras", action="rename", camera=key, name="East")
            keep = other.recordings / "keep.txt"
            keep.write_text("preserved", encoding="utf8")
        with running(self.lib) as s:
            self.assertEqual(self.api(s, "settings")["host"], "one.invalid")
            self.assertEqual(self.api(s, "settings?camera=" + key)["host"], "two.invalid")
            self.assertEqual(self.api(s, "cameras")["cameras"][1]["name"], "East")
            self.api(s, "cameras", action="remove", camera=key)
            self.assertEqual(self.http(s, "/c/" + key + "/journal/")[0], 404)
            self.assertEqual(self.http(s, "/api/frame?camera=" + key)[0], 404)
            self.api(s, "cameras", action="restore", camera=key)
            self.assertEqual(self.api(s, "settings?camera=" + key)["host"], "two.invalid")
            self.assertTrue(keep.exists())

    def test_parallel_recording_and_stop(self):
        # Real H.264 decode and MKV remux; only camera transport and bird scores are simulated.
        for color in (55, 190):
            with av.open(str(self.lib.root / f"{color}.mkv"), "w") as dst:
                st = dst.add_stream("libx264", rate=10)
                st.cctx.width, st.cctx.height = 160, 90
                st.cctx.options = {"bf": "0", "g": "10"}
                for _ in range(42):
                    im = np.full((90, 160, 3), color, np.uint8)
                    dst.mux(st.encode(av.VideoFrame.from_ndarray(im, format="rgb24")))
                dst.mux(st.encode())
        arrived = {c: Event() for c in (55, 190)}
        release = {c: Event() for c in arrived}

        def detect(f):
            c = 55 if f.to_ndarray(format="gray").mean() < 120 else 190
            if f.time >= 2:
                arrived[c].set()
                release[c].wait(6)
            return Detection(0.92, 270, 190, 96, 120)

        def connect(uri):
            color = 190 if "two.invalid" in uri else 55
            return av.open(str(self.lib.root / f"{color}.mkv"))

        with (
            running(self.lib) as s,
            patch("birdview.camera.rtsp.connect", side_effect=connect),
            patch("birdview.camera.rtsp.Detector") as detector,
        ):
            detector.return_value.detect.side_effect = detect
            s.controller.ready = True
            key = self.add(s)
            other = s.fleet.get(key)
            try:
                self.api(s, "control", action="start", **self.opts)
                self.api(
                    s,
                    "control",
                    action="start",
                    camera=key,
                    **(self.opts | {"host": "two.invalid"}),
                )
                for event in arrived.values():
                    self.assertTrue(event.wait(4))
                self.assertTrue(all(d["recording"] for d in self.api(s, "cameras")["cameras"]))
                self.assertEqual(self.http(s, "/api/cameras", action="remove", camera=key)[0], 400)
                a = self.http(s, "/api/frame")[1]
                b = self.http(s, "/api/frame?camera=" + key)[1]
                self.assertTrue(a.startswith(b"\xff\xd8") and b.startswith(b"\xff\xd8"))
                self.assertNotEqual(a, b)
                self.api(s, "control", action="stop")
                release[55].set()
                s.controller.task.join(3)
                self.assertEqual(other.status()["mode"], "start")
                self.assertEqual(self.http(s, "/api/frame")[0], 204)
                self.assertEqual(len(list(other.lib.recordings.glob("*.part"))), 1)
                self.api(s, "control", action="stop", camera=key)
                release[190].set()
                other.task.join(3)
                for ctrl, c in [(s.controller, 55), (other, 190)]:
                    (clip,) = ctrl.lib.recordings.glob("*.mkv")
                    with av.open(str(clip)) as src:
                        self.assertAlmostEqual(
                            next(src.decode(video=0)).to_ndarray(format="gray").mean(), c, delta=5
                        )
            finally:
                release[55].set()
                release[190].set()

    def test_routes_same_filename_different_bytes(self):
        with patch("birdview.camera.controller.scan"), running(self.lib) as s:
            key = self.add(s)
            name = "bird_" + "20200101_000005_000001"
            for ctrl, tag in [(s.controller, "first"), (s.fleet.get(key), "second")]:
                folder = ctrl.lib.journal
                (folder / "视频").mkdir()
                (folder / "视频" / (name + ".mp4")).write_bytes(tag.encode())
                (ctrl.lib.recordings / (name + ".mkv")).write_bytes(tag.encode())
                atomic(
                    folder / "来访记录.html",
                    f'<h1>窗台来客</h1>"视频/{name}.mp4" "../recordings/{name}.mkv" {tag}',
                )
            from urllib.parse import quote

            prefix = "/c/" + key
            self.assertTrue(self.http(s, prefix + "/journal/")[1].endswith(b"second"))
            self.api(s, "cameras", action="rename", camera=key, name="Garden <west>")
            self.assertIn(b"Garden &lt;west&gt;", self.http(s, prefix + "/journal/")[1])
            self.assertNotIn(b"Garden", self.http(s, "/journal")[1])
            self.assertEqual(
                self.http(s, prefix + "/journal/" + quote("视频/") + name + ".mp4"),
                (200, b"second"),
            )
            self.assertEqual(
                self.http(s, prefix + "/recordings/" + name + ".mkv"), (200, b"second")
            )
            self.assertEqual(self.http(s, "/recordings/" + name + ".mkv"), (200, b"first"))
            with patch("birdview.web.server.change", return_value=200) as change:
                self.assertEqual(
                    self.http(
                        s, prefix + "/api/video", action="trash", name=name + ".mkv", revision=0
                    )[0],
                    200,
                )
                self.assertEqual(change.call_args.args[0], s.fleet.get(key).lib)

    def test_ai_manual_consent_and_new_only(self):
        with (
            patch("birdview.camera.controller.scan"),
            running(self.lib) as s,
            patch("birdview.species.panel.cli_available", return_value=True),
            patch("birdview.species.provider.chatgpt_login"),
            patch("birdview.species.panel.eligible") as elig,
            patch("birdview.species.worker.process") as work,
        ):
            key = self.add(s)
            s.controller.ready = True
            first = ("A", "seed")
            second = ("B", "new")
            elig.return_value = {first}
            atomic(
                s.controller.lib.state / EDITION,
                json.dumps({"profiles": {"A": {"anchor": "seed"}}}),
            )
            self.assertEqual(self.http(s, "/api/ai", action="identify", consent=True)[0], 400)
            self.api(s, "ai", action="connect")
            s.ai.task.join(2)
            self.assertTrue(self.api(s, "ai")["connected"])
            self.assertEqual(self.http(s, "/api/ai", action="enable")[0], 400)
            self.assertEqual(self.http(s, "/api/ai", action="identify", consent=False)[0], 400)
            self.api(s, "ai", action="enable", consent=True)
            self.assertFalse(self.api(s, "ai?camera=" + key)["auto"])
            s.ai.poll_once()
            work.assert_not_called()
            elig.return_value = {first, second}
            s.ai.poll_once()
            s.ai.task.join(2)
            self.assertEqual(work.call_args.kwargs["selected"], {second})
            self.api(s, "ai", action="pause")
            self.assertEqual(
                self.http(s, "/api/ai", action="identify", consent=True, selection="outdated")[0],
                400,
            )
            self.api(
                s, "ai", action="identify", consent=True, selection=self.api(s, "ai")["selection"]
            )
            s.ai.task.join(2)
            self.assertEqual(work.call_args.kwargs["selected"], {first, second})
            self.api(s, "ai", action="disconnect")
            self.assertFalse(self.api(s, "ai")["connected"])

    def test_container_requires_admin_and_cli(self):
        with running(self.lib, container=True, bind="127.0.0.1") as s:
            self.assertEqual(self.http(s, "/api/cameras")[0], 401)
            self.assertEqual(self.http(s, "/api/ai", action="connect")[0], 401)
            self.assertEqual(self.http(s, "/api/cameras", action="add", name="West")[0], 401)
            self.assertEqual(self.http(s, "/c/c000000000000/journal/")[0], 401)
        with (
            running(self.lib) as s,
            patch("birdview.species.panel.cli_available", return_value=False),
        ):
            self.assertEqual(self.http(s, "/api/ai", action="connect")[0], 400)
            self.assertFalse(self.api(s, "ai")["available"])

    def test_login_flow_does_not_trigger_recognition(self):
        with (
            running(self.lib) as s,
            patch("birdview.species.panel.cli_available", return_value=True),
            patch("birdview.species.provider.cli", return_value="test-cli"),
            patch(
                "birdview.species.provider.chatgpt_login",
                side_effect=[provider.InferenceIssue("未登录"), None],
            ),
            patch("birdview.species.panel.subprocess.Popen") as command,
            patch("birdview.species.worker.process") as worker,
        ):
            self.api(s, "ai", action="connect")
            s.ai.task.join(2)
            self.assertTrue(self.api(s, "ai")["connected"])
            self.assertEqual(command.call_args.args[0], ["test-cli", "login"])
            worker.assert_not_called()

    def test_mock_job_history_and_no_double_charge(self):
        profile = {"id": {"anchor": "track", "summary": {"sources": ["test"]}}}
        visits = [{"id": "id", "key": "track"}]

        def fake(images, reserve):
            self.assertEqual(list(images), ["P1"])
            reserve()
            return {
                "P1": {
                    "chinese": "测试鸟",
                    "group": "鸟类",
                    "scientific": "",
                    "confidence": "低",
                    "evidence": "合成测试",
                    "alternative": "",
                }
            }, "test"

        with (
            patch("birdview.camera.controller.scan"),
            running(self.lib) as s,
            patch("birdview.species.panel.cli_available", return_value=True),
            patch("birdview.species.provider.chatgpt_login"),
            patch("birdview.species.worker.load_visible", return_value=(profile, visits)),
            patch("birdview.species.worker.Detector"),
            patch("birdview.species.worker.frames", return_value=([b"mock"], [("test", 0, [])])),
            patch("birdview.species.worker.sheet", return_value=b"fixture"),
            patch("birdview.species.provider.classify", side_effect=fake) as api,
        ):
            key = self.add(s)
            ctrl = s.fleet.get(key)
            atomic(ctrl.lib.state / EDITION, json.dumps({"profiles": profile}))
            s.controller.ready = True
            self.api(s, "ai", action="connect", camera=key)
            s.ai.task.join(2)
            state = self.api(s, "ai?camera=" + key)
            self.assertEqual(state["pending"], 1)
            body = {
                "action": "identify",
                "camera": key,
                "selection": state["selection"],
                "consent": True,
            }
            self.api(s, "ai", **body)
            s.ai.task.join(3)
            after = self.api(s, "ai?camera=" + key)
            self.assertEqual((after["completed"], after["pending"]), (1, 0))
            self.assertTrue(after["history"][0]["complete"])
            self.assertEqual(self.api(s, "ai")["completed"], 0)
            self.assertEqual(self.http(s, "/api/ai", **body)[0], 400)
            api.assert_called_once()

    def test_mounted_secret_not_reused_for_other_device(self):
        secret = self.lib.root / "password"
        secret.write_text(secrets.token_urlsafe(12))
        with running(self.lib, secret=secret) as s:
            key = self.add(s)
            self.assertTrue(self.api(s, "status")["secret"])
            self.assertFalse(self.api(s, "status?camera=" + key)["secret"])
            self.assertEqual(
                self.http(
                    s, "/api/control", action="save", camera=key, autostart=True, **self.opts
                )[0],
                400,
            )

    def test_existing_non_chatgpt_login_untouched(self):
        with (
            running(self.lib) as s,
            patch("birdview.species.panel.cli_available", return_value=True),
            patch(
                "birdview.species.provider.chatgpt_login",
                side_effect=provider.OtherLogin("其他登录方式"),
            ),
            patch("birdview.species.panel.subprocess.Popen") as proc,
        ):
            self.api(s, "ai", action="connect")
            s.ai.task.join(2)
            self.assertFalse(self.api(s, "ai")["connected"])
            proc.assert_not_called()
