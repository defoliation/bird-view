"""Release invariants. Use a new interpreter to observe initialization order."""

import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release_check", ROOT / "scripts/check_public.py")
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


class ReleaseTests(unittest.TestCase):
    def test_missing_console_blocks_all_packages(self):
        html = "src/birdview/web/templates/console.html"
        for wheel in (True, False):
            with self.subTest(wheel=wheel):
                entries = ((k, (ROOT / k).read_bytes()) for k in policy.REQUIRED if k != html)
                self.assertIn(("missing required file", html), list(policy.audit(entries, wheel)))

    def test_reviewed_assets_and_licenses(self):
        for name in policy.REQUIRED:
            self.assertTrue((ROOT / name).is_file(), name)
        for name in policy.STANDARD:
            self.assertEqual(policy.validate(name, (ROOT / name).read_bytes()), [])
        self.assertTrue(policy.validate("licenses/media-notices.txt", b"changed"))
        self.assertTrue(policy.validate("docs/unreviewed.md", b"unreviewed"))

    def test_only_reviewed_demo_captures_are_accepted(self):
        self.assertEqual(len(policy.SCREENSHOTS), 3)
        for name in policy.SCREENSHOTS:
            data = (ROOT / name).read_bytes()
            self.assertTrue(data.startswith(bytes.fromhex("89504e470d0a1a0a")))
            self.assertEqual(policy.validate(name, data), [])
            self.assertEqual(
                policy.validate(name, data + b"extra metadata"), ["unreviewed screenshot"]
            )
        self.assertEqual(policy.validate("docs/images/other.png", b"private"), ["unexpected file"])

    def test_telemetry_disabled_before_import(self):
        # Simulate a conflicting inherited setting. No model or real camera needed.
        code = """
import os,sys,types
class Stub(types.ModuleType):
    calls=0
    def disable_telemetry_events(self):
        self.calls+=1
import birdview
assert os.environ["ORT_DISABLE_TELEMETRY"]=="1"
stub=Stub("onnxruntime")
sys.modules["onnxruntime"]=stub
import birdview.detection.detector as detector
import birdview.recognition.appearance as appearance
assert detector.ort is stub and appearance.ort is stub and stub.calls==1
"""
        env = dict(os.environ, ORT_DISABLE_TELEMETRY="0")
        subprocess.run([sys.executable, "-B", "-c", code], env=env, check=True, timeout=30)

    def test_actual_runtime_order(self):
        code = """
import os,sys
class Observer:
    seen=False
    def find_spec(self,fullname,path,target=None):
        if fullname=="onnxruntime":
            assert os.environ["ORT_DISABLE_TELEMETRY"]=="1"
            self.seen=True
observer=Observer()
sys.meta_path.insert(0,observer)
from birdview.core.inference import ort
assert observer.seen and ort.get_available_providers()
"""
        subprocess.run(
            [sys.executable, "-B", "-c", code],
            env=dict(os.environ, ORT_DISABLE_TELEMETRY="0"),
            check=True,
            timeout=30,
        )

    def test_deployment_privacy_defaults(self):
        docker = (ROOT / "Dockerfile").read_text("utf8")
        self.assertLess(docker.index("ORT_DISABLE_TELEMETRY=1"), docker.index("RUN "))
        for name in ("compose.yaml", "compose.offline.yaml"):
            contents = (ROOT / name).read_text("utf8")
            self.assertIn('ORT_DISABLE_TELEMETRY: "1"', contents)
            self.assertIn("127.0.0.1:", contents)
        launcher = (ROOT / "packaging/windows/launcher.py").read_text("utf8")
        self.assertLess(launcher.index("ORT_DISABLE_TELEMETRY"), launcher.index("from birdview."))

    def test_archive_cannot_omit_templates(self):
        with TemporaryDirectory() as tmp:
            for prefix, ext in [("bird-view/", ".zip"), ("", ".whl")]:
                archive = Path(tmp) / ("test" + ext)
                with ZipFile(archive, "w") as z:
                    z.writestr(prefix + "birdview/__init__.py", b"# demo")
                rows = policy.normalized(policy.package_files(archive), ext == ".whl")
                self.assertIn(
                    ("missing required file", "src/birdview/web/templates/console.html"),
                    list(policy.audit(rows, ext == ".whl")),
                )
