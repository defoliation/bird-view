import unittest
from unittest.mock import patch

import numpy as np

from birdview.recognition.continuity import _motion, stitch


class Continuity(unittest.TestCase):
    def test_motion_requires_a_path(self):
        def images(xs):
            for x in xs:
                frame = np.zeros((216, 384), np.uint8)
                if x is not None:
                    frame[70:105, x : x + 30] = 175
                yield frame

        a, b = [40, 140, 60, 70], [400, 140, 60, 70]
        self.assertTrue(_motion(images(range(20, 201, 20)), a, b)[0])
        empty = [20] + [None] * 9
        self.assertFalse(_motion(images(empty + [200]), a, b)[0])
        self.assertEqual(_motion(images(empty + [20]), a, a), (False, False))

    def test_coexistence_and_protection(self):
        def run(t=1.4, protected=(), keep=(), name="one"):
            def piece(key, start, clip):
                return {
                    "key": key,
                    "entry": [clip, start, [80, 60, 100, 100]],
                    "exit": [clip, start + 1, [80, 60, 100, 100]],
                    "start": start,
                    "end": start + 1,
                    "spans": [(start, start + 1)],
                    "jumps": {clip: start},
                    "views": [],
                    "fragments": [],
                    "results": [],
                }

            rows = [piece("a", 0, "one"), piece("b", t, name)]
            looks = {k: {"vectors": [[1, 0]], "palette": [[30, 30, 30]] * 3} for k in "ab"}
            with patch("birdview.recognition.continuity._motion", return_value=(True, True)):
                stitch(rows, looks, {"one": None}, protected, {}, None, keep)
            return rows

        self.assertEqual(len(run(t=0.9)), 2)
        self.assertEqual(len(run(t=10)), 2)
        self.assertEqual(len(run(name="different")), 2)
        self.assertEqual(len(run(protected={"a"})), 2)
        self.assertEqual(len(run(keep={"b"})), 2)
        self.assertEqual(len(run(keep={"a"})), 1)
        (joined,) = run(t=2)
        self.assertEqual(joined["track_keys"], ["a", "b"])
        self.assertEqual(joined["spans"], [(0, 1), (2, 3)])
