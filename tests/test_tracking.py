import unittest
from datetime import datetime
from unittest.mock import patch

import numpy as np

from birdview.journal.catalog import describe, match, register
from birdview.journal.illustrations import emblem
from birdview.recognition.profiles import UNKNOWN, signature
from birdview.recognition.tracking import confirmed, daily, link, timelines


class Tracking(unittest.TestCase):
    def tracks(self, n, boxes):
        frame = np.zeros((108, 192), dtype=np.uint8)
        return list(
            link(
                (
                    j * 0.25,
                    "test",
                    j * 0.25,
                    frame,
                    [[x, 100, 110, 110, 0.8, [3, 50, 40, 70, 4, 6]] for x in boxes(j)],
                )
                for j in range(n)
            )
        )

    def test_strict_threshold(self):
        self.assertFalse(confirmed(self.tracks(21, lambda j: [50])[0]))
        self.assertTrue(confirmed(self.tracks(22, lambda j: [50])[0]))

    def test_multiple(self):
        self.assertEqual(sum(map(confirmed, self.tracks(25, lambda j: [50, 350]))), 2)
        self.assertEqual(sum(map(confirmed, self.tracks(25, lambda j: [50 if j < 12 else 350]))), 0)
        self.assertEqual(sum(map(confirmed, self.tracks(25, lambda j: [50, 51]))), 1)

    def test_gaps(self):
        self.assertEqual(
            sum(map(confirmed, self.tracks(40, lambda j: [] if 17 < j < 20 else [30]))), 1
        )
        self.assertFalse(
            any(map(confirmed, self.tracks(90, lambda j: [] if 10 < j < 80 else [30])))
        )
        self.assertIsNone(signature(h.box for h in self.tracks(32, lambda j: [50])[0]))

    def test_overlap(self):
        a = {"name": "a", "start": 10, "keys": {"x": 10}}
        b = {"name": "b", "start": 20, "keys": {"x": 0}}
        ((origin, clips),) = timelines([a, b])
        self.assertEqual((origin, clips[1][0]), (10, 10))

    def test_midnight(self):
        m = datetime(2001, 2, 19).timestamp()
        days = daily([{"id": "A", "start": m - 4, "spans": [(m - 4, m + 7)]}])
        self.assertEqual(days["2001-02-18"]["A"], [1, 4])
        self.assertEqual(days["2001-02-19"]["A"], [0, 7])


class AllBirds(unittest.TestCase):
    def test_general_match(self):
        a = {"palette": [[85, 85, 85]] * 3, "vectors": [[1, 0], [1, 0]]}
        b = dict(a, vectors=[[0, 1], [0, 1]])
        self.assertIsNone(match({"id": "A"}, b, {"A": a}, set()))
        self.assertEqual(match({"id": UNKNOWN}, a, {"C": a, "D": b}, set()), "C")
        self.assertIsNone(match({"id": UNKNOWN}, a, {"C": a, "D": a}, set()))
        self.assertIsNone(match({"id": UNKNOWN}, a, {"C": a}, set("C")))
        self.assertIsNone(match({"id": UNKNOWN}, dict(a, vectors=[[1, 0]]), {"C": a}, set()))

    def test_different_birds_same_video(self):
        start = datetime(2001, 1, 1, 9).timestamp()

        def visit(key, t):
            return {
                "key": key,
                "id": UNKNOWN,
                "long": True,
                "start": t,
                "end": t + 12,
                "spans": [(t, t + 12)],
                "sources": ["shared.mkv"],
                "views": [["shared.mkv", 1, [4, 5, 60, 80], 0.7]],
                "results": [],
            }

        rows = [visit("eddb0133", start), visit("0123abcd", start + 3)]
        look = {"palette": [[85, 85, 85]] * 3, "vectors": [[1, 0], [1, 0]]}
        with patch("birdview.journal.catalog.observations", return_value=look):
            profiles = register(rows, {}, {}, None, {}, {}, {})
            self.assertEqual(len(profiles), 2)
            self.assertNotEqual(rows[0]["id"], rows[1]["id"])
            self.assertEqual(len({p["name"] for p in profiles.values()}), 2)
            self.assertEqual(len({emblem(p) for p in profiles.values()}), 2)

    def test_pattern(self):
        times = [datetime(2001, 2, d, h).timestamp() for d, h in [(1, 9), (2, 10), (3, 9), (6, 9)]]
        rows = [
            {
                "start": t,
                "end": t + 9,
                "id": "N",
                "spans": [(t, t + 9)],
                "long": True,
                "sources": ["one"],
                "key": str(t),
            }
            for t in times
        ]
        info = describe(rows)["N"]
        self.assertEqual((info["first"], info["last"]), (times[0], times[-1] + 9))
        self.assertEqual(info["hours"][9], 3)
        self.assertEqual(info["days"], 4)
        self.assertIn("最多", info["pattern"])


if __name__ == "__main__":
    unittest.main()
