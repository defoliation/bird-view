"""Offline regression for full-size MP4s, using only temporary files."""

import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import av
import numpy as np

from birdview.media.video import preview


class PreviewTest(unittest.TestCase):
    def test_original_size_and_replacement(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "clip.mkv"
            media = folder / "视频"
            media.mkdir()
            dest = media / "clip.mp4"
            poster = media / "clip.jpg"
            poster.touch()
            for path, w, h in [(source, 1280, 720), (dest, 960, 540)]:
                with av.open(str(path), "w") as out:
                    st = out.add_stream("libx264", rate=Fraction(100, 7))
                    st.cctx.width, st.cctx.height = w, h
                    st.cctx.pix_fmt = "yuv420p"
                    for i in range(10):
                        rgb = np.full((h, w, 3), i * 20, np.uint8)
                        out.mux(st.encode(av.VideoFrame.from_ndarray(rgb, format="rgb24")))
                    out.mux(st.encode())

            entry = {"poster": 0.21}
            preview(source, folder, entry)
            with av.open(str(dest)) as movie:
                frames = list(movie.decode(video=0))
                self.assertEqual([(f.width, f.height) for f in frames], [(1280, 720)] * 10)
                self.assertEqual([round(f.time * 1000) for f in frames], list(range(0, 700, 70)))
            saved = dest.read_bytes(), poster.read_bytes()
            self.assertTrue(saved[1])
            preview(source, folder, entry, heartbeat=lambda: self.fail("unexpected re-encode"))
            with self.assertRaises(ValueError):
                preview(source, folder, {"poster": 99}, force=True)
            self.assertEqual(saved, (dest.read_bytes(), poster.read_bytes()))
            self.assertFalse(list(media.glob(".preview-*")))


if __name__ == "__main__":
    unittest.main()
