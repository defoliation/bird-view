"""Offline only. Never use real account quota in tests."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from birdview.species.provider import InferenceIssue, environment, validate
from birdview.species.service import apply_results, candidates, history, submit
from birdview.species.worker import process


def answer(level="中"):
    return {
        "chinese": "灰喜鹊",
        "scientific": "Cyanopica cyanus",
        "group": "雀形目",
        "confidence": level,
        "evidence": "黑顶浅喉、长尾。",
        "alternative": "喜鹊",
    }


class SpeciesChecks(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.item = ("C", "sample", b"local-test", [])

    def test_auth_fails_closed(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test", "CODEX_API_KEY": "test"}):
            self.assertNotIn("OPENAI_API_KEY", environment())
            self.assertNotIn("CODEX_API_KEY", environment())
        with patch(
            "birdview.species.provider.invoke",
            return_value=SimpleNamespace(returncode=0, stdout=b"API key", stderr=b""),
        ) as cli:
            with self.assertRaises(InferenceIssue):
                submit(self.data, [self.item])
            self.assertEqual(cli.call_count, 1)
            self.assertEqual(history(self.data), ({}, set()))

    def test_ephemeral_structured_call(self):
        def fake(args, folder, **kwargs):
            if args == ["login", "status"]:
                return SimpleNamespace(returncode=0, stdout=b"", stderr=b"Logged in using ChatGPT")
            for flag in [
                "--ephemeral",
                "--ignore-user-config",
                "read-only",
                "--output-schema",
                'forced_login_method="chatgpt"',
                "--image",
            ]:
                self.assertIn(flag, args)
            self.assertNotIn("灰喜鹊", kwargs["input"].decode())
            self.assertTrue((folder / "P1.jpg").is_file())
            (folder / "result.json").write_text(json.dumps({"P1": answer()}))
            return SimpleNamespace(returncode=0, stderr=b"model: gpt-test\n")

        with patch("birdview.species.provider.invoke", side_effect=fake):
            submit(self.data, [self.item])
        p = {"C": {"anchor": "sample", "kind": "旧标注", "name": "示例", "tentative": True}}
        apply_results(p, self.data)
        self.assertEqual(p["C"]["kind"], "疑似灰喜鹊")
        self.assertEqual(p["C"]["original_kind"], "旧标注")
        self.assertTrue(p["C"]["tentative"])
        self.assertEqual(p["C"]["species"]["model"], "gpt-test")
        self.assertFalse(submit(self.data, [self.item], self.fail))
        self.assertFalse(list(candidates(p, [], self.data, {})))

    def test_timeout_will_not_resend(self):
        def uncertain(images, reserve):
            reserve()
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            submit(self.data, [self.item], uncertain)
        self.assertIn(("C", "sample"), history(self.data)[1])
        self.assertFalse(submit(self.data, [self.item], self.fail))

    def test_invalid_output(self):
        with self.assertRaises(InferenceIssue):
            validate({"P1": answer()}, ["P2"])
        with self.assertRaises(InferenceIssue):
            validate({"P1": dict(answer(), evidence="<script>")}, ["P1"])

    def test_worker_needs_consent(self):
        with self.assertRaises(PermissionError):
            process(None, self.fail, send=self.fail)
