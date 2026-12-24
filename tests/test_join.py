"""Isolated motion, deduplication and chapter tests on synthetic images."""

import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from birdview.detection.stay import Detection, Presence
from birdview.media.join import boundary, inspect, packets, remux


class Hold(unittest.TestCase):
    def test_persistence_and_empty(self):
        track = Presence()
        empty = np.full((108, 192), 80, np.uint8)
        bird = empty.copy()
        bird[37:62, 85:116] = 158
        bird[40:60:3, 88:114] = 50
        box = Detection(0.8, 400, 208, 128, 104)
        miss = Detection(0, 0, 0, 0, 0)
        track.remember(0, empty)
        self.assertFalse(track.supported(9, miss, bird))
        track.track(10, box, bird)
        self.assertTrue(track.supported(60, miss, np.roll(bird, 2, axis=1)))
        self.assertTrue(track.supported(70, miss, bird))
        self.assertFalse(track.supported(70.1, miss, bird))
        self.assertFalse(track.supported(11, miss, empty))
        track.reset()
        self.assertFalse(track.supported(12, miss, bird))

    def test_video_misses_and_release(self):
        from threading import Event

        from birdview.recording.recorder import run

        class Signal:
            def detect(self, frame):
                return Detection(
                    float(12 <= frame.time < 15 or 39 <= frame.time < 44), 384, 224, 160, 100
                )

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.mkv"
            with av.open(str(path), "w") as out:
                st = out.add_stream("libx264", rate=10)
                st.cctx.width, st.cctx.height = 320, 180
                st.cctx.options = {"g": "10", "bf": "0", "preset": "ultrafast"}
                for i in range(570):
                    im = np.full((180, 320, 3), 64, np.uint8)
                    if 120 <= i < 440:
                        im[60:120, 120:200] = 183
                    out.mux(st.encode(av.VideoFrame.from_ndarray(im, format="rgb24")))
                out.mux(st.encode())
            events = []
            with av.open(str(path)) as incoming:
                run(incoming, Signal(), path.parent / "out", Event(), events.append)
            (clip,) = (path.parent / "out").glob("*.mkv")
            self.assertTrue(any("画面追踪" in event for event in events))
            with av.open(str(clip)) as src:
                self.assertAlmostEqual(src.duration / 1e6, 52.1, delta=0.25)


class Join(unittest.TestCase):
    def test_packet_evidence(self):
        a = {"fmt": "hevc", "tail": list("abcd"), "version": [0, 10000000000]}
        b = {
            "fmt": "hevc",
            "head": list("bcde"),
            "ms": 400,
            "frames": 4,
            "times": [0, 100, 200, 300],
            "version": [0, 10100000000],
        }
        self.assertEqual(boundary(a, b), {"count": 3, "skip": 300, "gap": 0})
        b["head"] = list("bxde")
        self.assertIsNone(boundary(a, b))
        b["version"] = [0, 15400000000]
        self.assertIsNone(boundary(a, b))
        self.assertEqual(boundary(a, b, True), {"count": 0, "skip": 0, "gap": 5})
        b["fmt"] = "other"
        self.assertIsNone(boundary(a, b, True))

    def test_lossless_and_chapters(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            source = root / "source.mkv"
            with av.open(str(source), "w") as out:
                st = out.add_stream("libx264", rate=10)
                st.cctx.width, st.cctx.height = 128, 72
                st.cctx.options = {"g": "10", "bf": "0", "sc_threshold": "0"}
                for i in range(40):
                    im = np.full((72, 128, 3), i * 5, np.uint8)
                    out.mux(st.encode(av.VideoFrame.from_ndarray(im, format="rgb24")))
                out.mux(st.encode())
            paths = []
            for start, stop in [(0, 25), (20, 40)]:
                p = root / f"{start}.mkv"
                with av.open(str(source)) as src, av.open(str(p), "w") as out:
                    track = out.add_stream_from_template(src.streams.video[0])
                    for i, q in enumerate(packets(src)):
                        if start <= i < stop:
                            q.pts = q.dts = (i - start) * 100
                            q.time_base = Fraction(1, 1000)
                            q.stream = track
                            out.mux(q)
                paths.append((p, inspect(p)))
            a, b = paths
            edge = boundary(a[1], b[1])
            self.assertEqual(edge["count"], 5)
            dest = root / "merged.mkv"
            remux([(*a, {"count": 0, "skip": 0, "gap": 0}), (*b, edge)], dest)
            with av.open(str(dest)) as src:
                self.assertEqual(len(src.chapters()), 2)
                self.assertEqual([round(f.time * 10) for f in src.decode(video=0)], list(range(40)))


if __name__ == "__main__":
    unittest.main()
