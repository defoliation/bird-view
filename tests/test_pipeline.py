"""Synthetic frames, local HTTP and temporary libraries. No cameras or cloud."""

import base64
import hashlib
import json
import shutil
import subprocess
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import patch

import av
import numpy as np

from birdview.core.paths import Library
from birdview.core.storage import read
from birdview.detection.stay import Detection
from birdview.journal.trash import EDITION, change, clip_spans, trash_state
from birdview.journal.watch import update
from birdview.recording.recorder import run
from birdview.web.server import JournalServer, Publication


def sample(folder):
    src = folder / "sample.mkv"
    with av.open(str(src), "w") as dest:
        stream = dest.add_stream("libx264", rate=10)
        stream.cctx.width, stream.cctx.height = 320, 180
        stream.cctx.pix_fmt = "yuv420p"
        stream.cctx.options = {"preset": "ultrafast", "g": "10", "bf": "0"}
        for i in range(320):
            pixels = np.full((180, 320, 3), 64, np.uint8)
            if 120 <= i < 195:
                pixels[40:100, 60:150] = 205
            dest.mux(stream.encode(av.VideoFrame.from_ndarray(pixels, format="rgb24")))
        dest.mux(stream.encode())
    return src


class Signal:
    def detect(self, frame):
        return Detection(float(12 <= frame.time < 19.5), 200, 150, 100, 120)


class Integration(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.lib = lib = Library(Path(work.name).resolve()).ensure()
        with av.open(str(sample(lib.root))) as incoming:
            run(incoming, Signal(), lib.recordings, Event(), lambda text: None)
        (self.clip,) = lib.recordings.glob("*.mkv")

        def boxes(model, frame):
            pixels = frame.to_ndarray(format="gray")
            return [[145, 95, 120, 110, 0.9]] if pixels[70, 95] > 120 else []

        for target, func in [
            ("birdview.journal.watch.Detector", lambda folder: None),
            ("birdview.recognition.vision.boxes", boxes),
            ("birdview.recognition.appearance.vector", lambda rgb, models: np.ones(3) / np.sqrt(3)),
        ]:
            stub = patch(target, func)
            stub.start()
            self.addCleanup(stub.stop)
        self.assertFalse(update(lib)[1])
        self.page = lib.journal / "来访记录.html"
        self.edition = read(lib.state / EDITION)
        self.assertEqual(len(self.edition["profiles"]), 1)

    def server(self, shared=False):
        server = JournalServer(self.lib)
        if shared:
            # Test the sharing policy entirely over loopback.
            server.shared = True
            server.password = "test-view"
            server.code = "test-manager"
            server.publication = Publication(self.lib, False)
        task = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        task.start()
        self.addCleanup(task.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def request(self, srv, route, headers=None, data=None):
        conn = HTTPConnection(srv.authority, timeout=5)
        try:
            conn.request("GET" if data is None else "POST", route, body=data, headers=headers or {})
            res = conn.getresponse()
            return res.status, res.read()
        finally:
            conn.close()

    def test_archive_and_rescan(self):
        with av.open(str(self.clip)) as src:
            frames = [f.time for f in src.decode(video=0)]
            self.assertEqual(frames[0], 0)
            self.assertTrue(27 <= frames[-1] <= 29)
        self.assertFalse(list(self.lib.recordings.glob("*.part")))
        self.assertTrue(self.edition["visits"][0]["long"])
        self.assertEqual(len(list(self.lib.journal.rglob("*.mp4"))), 1)
        self.assertEqual(len(list(self.lib.journal.rglob("*.svg"))), 1)
        with patch("birdview.journal.watch.scan", side_effect=AssertionError):
            self.assertFalse(update(self.lib)[1])
        self.assertEqual(
            read(self.lib.state / EDITION)["profiles"].keys(), self.edition["profiles"].keys()
        )

    def test_gallery(self):
        if not shutil.which("node"):
            self.skipTest("Optional gallery tests require Node.js")
        result = subprocess.run(
            ["node", str(Path(__file__).with_name("gallery.cjs")), str(self.page)],
            capture_output=True,
            check=False,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_share(self):
        srv = self.server(shared=True)
        self.assertEqual(self.request(srv, "/")[0], 401)
        auth = {
            "Authorization": "Basic " + base64.b64encode(("bird:" + srv.password).encode()).decode()
        }
        status, html = self.request(srv, "/", auth)
        self.assertEqual(status, 200)
        self.assertNotIn(b"../recordings/", html)
        self.assertEqual(self.request(srv, "/recordings/" + self.clip.name, auth)[0], 404)
        self.assertNotIn(srv.code.encode(), html)
        self.assertNotIn(srv.password.encode(), html)
        headers = {
            **auth,
            "Origin": srv.url[:-1],
            "Content-Type": "application/json",
            "X-Bird-Journal": "manage",
        }
        payload = {"action": "trash", "revision": 0, "name": self.clip.name}
        self.assertEqual(self.request(srv, "/api/video", headers, json.dumps(payload))[0], 401)
        payload["code"] = srv.code
        self.assertEqual(self.request(srv, "/api/video", headers, json.dumps(payload))[0], 200)

    def test_settings_only_apply_in_this_library(self):
        who = next(iter(self.edition["profiles"]))
        (self.lib.settings / "names.json").write_text(json.dumps({who: "Example"}), encoding="utf8")
        self.assertFalse(update(self.lib)[1])
        self.assertEqual(read(self.lib.state / EDITION)["profiles"][who]["name"], "Example")
        (self.lib.settings / "names.json").write_text("{}", encoding="utf8")
        self.assertFalse(update(self.lib)[1])
        self.assertNotEqual(read(self.lib.state / EDITION)["profiles"][who]["name"], "Example")

    def test_view_and_restore(self):
        from urllib.parse import quote

        srv = self.server()
        video = self.edition["videos"][0]
        url = "/" + quote(video["media"])
        original = "/recordings/" + self.clip.name
        digest = hashlib.sha256(self.clip.read_bytes()).digest()
        status, body = self.request(srv, url, {"Range": "bytes=0-7"})
        self.assertEqual((status, len(body)), (206, 8))
        headers = {
            "Origin": srv.url[:-1],
            "X-Bird-Journal": "manage",
            "Content-Type": "application/json",
        }
        for revision, action in enumerate(("trash", "restore")):
            payload = json.dumps({"action": action, "revision": revision, "name": self.clip.name})
            self.assertEqual(self.request(srv, "/api/video", headers, payload)[0], 200)
            self.assertEqual(self.request(srv, "/api/video", headers, payload)[0], 409)
            self.assertFalse(update(self.lib)[1])
            for path in [url, original]:
                self.assertEqual(self.request(srv, path)[0], 404 if not revision else 200)
            self.assertEqual(bool(read(self.lib.state / "visits.json")), bool(revision))
        self.assertEqual(hashlib.sha256(self.clip.read_bytes()).digest(), digest)

    def test_joined_publication_and_trash(self):
        import os
        from datetime import datetime, timedelta
        from urllib.parse import quote

        from birdview.media.join import inspect, packets

        # Replace only the disposable fixture with three slices from one
        # synthetic stream. The first two overlap. The third has a gap.
        self.clip.unlink()
        source = self.lib.root / "sample.mkv"
        paths = []
        for start, end, closed in [(0, 180, 18), (150, 230, 23), (100, 205, 39)]:
            when = datetime(2020, 1, 1) + timedelta(seconds=closed - 1)
            path = self.lib.recordings / when.strftime("bird_%Y%m%d_%H%M%S_%f.mkv")
            with av.open(str(source)) as src, av.open(str(path), "w") as dst:
                track = dst.add_stream_from_template(src.streams.video[0])
                for j, q in enumerate(packets(src)):
                    if start <= j < end:
                        q.pts = q.dts = (j - start) * 100
                        q.stream = track
                        dst.mux(q)
            stamp = datetime(2020, 1, 1).timestamp() + closed
            os.utime(path, (stamp, stamp))
            paths.append(path)
        before = [hashlib.sha256(p.read_bytes()).digest() for p in paths]
        self.assertFalse(update(self.lib)[1])
        videos = read(self.lib.state / EDITION)["videos"]
        self.assertEqual(len(videos), 3)
        self.assertEqual(
            videos[1].get("join", {}).get("count"), 30, [(v["time"], v.get("join")) for v in videos]
        )
        self.assertNotIn("join", videos[2])
        keys = [inspect(p)["head"][0] for p in paths[1:]]
        review = {paths[2].name: {"previous": paths[1].name, "keys": keys}}
        (self.lib.settings / "join_review.json").write_text(json.dumps(review), encoding="utf8")
        self.assertFalse(update(self.lib)[1])
        videos = read(self.lib.state / EDITION)["videos"]
        self.assertEqual(videos[2]["join"]["gap"], 5.5)
        path = videos[0]["combined"]["path"]
        merged = self.lib.journal / path
        mtime = merged.stat().st_mtime_ns
        with av.open(str(merged)) as stream:
            self.assertEqual(len(stream.chapters()), 3)
            self.assertEqual(len(list(stream.decode(video=0))), 335)
        self.assertFalse(update(self.lib)[1])
        self.assertEqual(merged.stat().st_mtime_ns, mtime)
        self.assertEqual(before, [hashlib.sha256(p.read_bytes()).digest() for p in paths])
        local = self.server()
        restricted = self.server(shared=True)
        auth = {"Authorization": "Basic " + base64.b64encode(b"bird:test-view").decode()}
        url = quote(path[2:])
        self.assertEqual(self.request(restricted, url, auth)[0], 404)
        self.assertNotIn(b"../recordings/", self.request(restricted, "/", auth)[1])
        self.assertEqual(
            self.request(local, url, {"Range": "bytes=0-7"}), (206, merged.read_bytes()[:8])
        )
        if shutil.which("node"):
            result = subprocess.run(
                ["node", str(Path(__file__).with_name("gallery.cjs")), str(self.page), "joins"],
                capture_output=True,
                check=False,
                timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        self.assertEqual(change(self.lib, "trash", paths[1].name, 0), 200)
        self.assertEqual(self.request(local, url)[0], 404)
        self.assertNotIn(paths[1].name, self.page.read_text("utf8").split("const trash=")[0])
        self.assertTrue(merged.exists())
        self.assertEqual(change(self.lib, "restore", paths[1].name, 1), 200)
        self.assertEqual(self.request(local, url)[0], 200)

    def test_rollback(self):
        before = self.page.read_bytes()
        with (
            patch("birdview.journal.trash.render", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            change(self.lib, "trash", self.clip.name, 0)
        self.assertEqual(self.page.read_bytes(), before)
        self.assertEqual(trash_state(self.lib.state)["items"], {})
        self.assertEqual(clip_spans([(1, 9)], [(0, 4), (3, 5), (7, 10)]), [(1, 5), (7, 9)])
