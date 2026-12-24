"""A new library never adopts a user's existing files."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from birdview.camera.rtsp import Camera
from birdview.core.models import model_file
from birdview.core.paths import Library
from birdview.journal.watch import run, sources
from birdview.web.server import allowed_host, byte_range


class LibraryChecks(TestCase):
    def test_new_library(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"BIRDVIEW_HOME": tmp}):
            lib = Library.current()
            self.assertFalse(list(lib.root.iterdir()))
            with (
                patch("birdview.species.provider.invoke", side_effect=AssertionError),
                patch("birdview.core.models.urlopen", side_effect=AssertionError),
            ):
                for _ in range(2):
                    self.assertEqual(run(lib.ensure(), report=lambda s: None), 0)
            self.assertEqual(len(list(lib.journal.glob("*.csv"))), 4)
            self.assertEqual(json.loads((lib.journal / "个体档案.json").read_text("utf8")), {})
            self.assertFalse(list(lib.settings.iterdir()))
            self.assertFalse(list(lib.models.iterdir()))
            html = (lib.journal / "来访记录.html").read_text("utf8")
            self.assertIn("const entries=[];", html)
            self.assertNotIn(str(lib.root), html)
            self.assertNotIn("/*DATA*/", html)
            (lib.recordings / "example.part").touch()
            self.assertEqual(sources(lib.recordings), {})

    def test_existing_folder_is_protected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            marker = root / "unrelated.txt"
            marker.write_text("intact")
            with self.assertRaises(ValueError):
                Library(root).ensure()
            self.assertEqual(list(root.iterdir()), [marker])
            self.assertEqual(marker.read_text(), "intact")
        with patch.dict(os.environ, {"BIRDVIEW_HOME": "."}), self.assertRaises(ValueError):
            Library.current()

    def test_bad_model_is_preserved(self):
        with TemporaryDirectory() as tmp:
            model = Path(tmp) / "bird.onnx"
            model.write_bytes(b"invalid")
            with self.assertRaises(FileNotFoundError):
                model_file(model.parent, model.name)
            self.assertEqual(model.read_bytes(), b"invalid")

    def test_in_memory_camera(self):
        cam = Camera("camera.invalid", "demo", "p@ss:/")
        self.assertNotIn(cam.password, repr(cam))
        self.assertIn("p%40ss%3A%2F", cam.uri())
        with self.assertRaises(ValueError):
            Camera("rtsp://example.invalid", "", "").uri()

    def test_serving_options(self):
        self.assertTrue(allowed_host("127.0.0.1").is_loopback)
        with self.assertRaises(ValueError):
            allowed_host("0.0.0.0")
        self.assertEqual(byte_range("bytes=-3", 10), (7, 9))
        self.assertEqual(byte_range("bytes=3-6", 10), (3, 6))
        self.assertIsNone(byte_range("bytes=12-", 10))
