"""Live monitoring must deliver changing JPEGs over a single recording stream."""

import io
import time
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

import av
from PIL import Image

from birdview.core.paths import Library
from birdview.detection.stay import Detection
from birdview.web.console import running


class MonitoringPreview(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(Path(tmp.name).resolve()).ensure()
        self.options = {"host": "camera.invalid", "path": "/demo", "light": False}

    def frame(self, server):
        connection = HTTPConnection(server.authority, timeout=4)
        try:
            connection.request("GET", "/api/frame")
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_monitor_publishes_changed_frames_and_clears_on_disconnect(self):
        sent = Event()
        advance = Event()
        changed = Event()
        disconnected = Event()
        disconnected_seen = Event()

        def camera(*args, on_frame):
            _, _, stop, report, _ = args
            report("录像中")
            on_frame(av.VideoFrame.from_image(Image.new("RGB", (1280, 720), "red")))
            sent.set()
            if not advance.wait(4):
                return
            time.sleep(0.23)
            on_frame(av.VideoFrame.from_image(Image.new("RGB", (1280, 720), "green")))
            changed.set()
            if not disconnected.wait(4):
                return
            on_frame(None)
            disconnected_seen.set()
            stop.wait(4)

        with (
            running(self.lib) as srv,
            patch("birdview.camera.controller.monitor", side_effect=camera) as monitor,
            patch("birdview.camera.controller.preview") as preview,
        ):
            control = srv.controller
            control.ready = True
            control.command("start", self.options)
            self.assertTrue(sent.wait(4))
            self.assertEqual(control.status()["mode"], "start")
            self.assertIsNone(control.frame)  # No JPEG until requested.
            first = self.frame(srv)
            self.assertEqual(first[0], 200)
            self.assertEqual(Image.open(io.BytesIO(first[1])).size, (780, 439))
            self.assertEqual(first, self.frame(srv))
            serial = control.status()["frame"]
            advance.set()
            self.assertTrue(changed.wait(4))
            self.assertGreater(control.status()["frame"], serial)
            second = self.frame(srv)
            self.assertEqual(second[0], 200)
            self.assertNotEqual(first[1], second[1])
            self.assertEqual(control.status()["note"], "录像中")
            disconnected.set()
            self.assertTrue(disconnected_seen.wait(4))
            self.assertEqual(self.frame(srv), (204, b""))
            control.command("stop", {})
            control.task.join(4)
            self.assertEqual(control.status()["mode"], "idle")
            self.assertEqual(control.status()["frame"], 0)
            preview.assert_not_called()
            monitor.assert_called_once()

    def test_real_demux_uses_single_connection_while_recording(self):
        source = self.lib.root / "source.mkv"
        with av.open(str(source), "w") as output:
            stream = output.add_stream("libx264", rate=10)
            stream.cctx.width, stream.cctx.height = 320, 180
            stream.cctx.pix_fmt = "yuv420p"
            stream.cctx.options = {"preset": "ultrafast", "g": "10", "bf": "0"}
            for _ in range(50):
                frame = av.VideoFrame.from_image(Image.new("RGB", (320, 180), "green"))
                output.mux(stream.encode(frame))
            output.mux(stream.encode())
        recording = Event()
        resume = Event()

        def detect(frame):
            if frame.time >= 2 and not recording.is_set():
                recording.set()
                resume.wait(5)
            return Detection(0.95, 200, 150, 100, 120)

        with (
            running(self.lib) as srv,
            patch("birdview.camera.rtsp.Detector") as detector,
            patch(
                "birdview.camera.rtsp.connect", side_effect=lambda uri: av.open(str(source))
            ) as connect,
        ):
            control = srv.controller
            control.ready = True
            detector.return_value.detect.side_effect = detect
            control.command("start", self.options)
            try:
                self.assertTrue(recording.wait(4))
                self.assertIn("录像中", control.status()["note"])
                self.assertTrue(self.frame(srv)[1].startswith(b"\xff\xd8"))
                self.assertEqual(len(list(self.lib.recordings.glob("*.part"))), 1)
                connect.assert_called_once()
            finally:
                control.command("stop", {})
                resume.set()
                control.task.join(5)
            self.assertEqual(self.frame(srv), (204, b""))
            (clip,) = self.lib.recordings.glob("*.mkv")
            with av.open(str(clip)) as result:
                self.assertIsNotNone(next(result.decode(video=0)))
            self.assertFalse(list(self.lib.recordings.glob("*.part")))

    def test_standby_does_not_create_continuous_stream(self):
        sleeping = Event()

        def wait(light, uri, stop):
            light.report("待机 · 60 秒后复查")
            sleeping.set()
            stop.wait(3)

        with (
            running(self.lib) as srv,
            patch("birdview.camera.rtsp.Detector"),
            patch("birdview.camera.rtsp.Light.wait", wait),
            patch("birdview.camera.rtsp.connect") as connect,
        ):
            srv.controller.ready = True
            srv.controller.command("start", dict(self.options, light=True))
            self.assertTrue(sleeping.wait(3))
            self.assertEqual(self.frame(srv), (204, b""))
            connect.assert_not_called()
            srv.controller.command("stop", {})
