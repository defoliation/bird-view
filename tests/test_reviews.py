import unittest
from datetime import datetime

from birdview.journal.catalog import describe
from birdview.journal.report import section_table
from birdview.journal.reviews import apply_timing, matching_reviews
from birdview.recognition.tracking import daily


class Reviews(unittest.TestCase):
    def test_fingerprint(self):
        note = {"demo": {"first_key": "expected", "exclude": True}}
        self.assertEqual(matching_reviews({"demo": {"keys": {"different": 1}}}, note), {})
        self.assertEqual(matching_reviews({"demo": {"keys": {"expected": 1}}}, note), note)

    def test_distinct_counts_not_total_seconds_or_files(self):
        t = datetime(2001, 2, 18, 9).timestamp()

        def row(i, who, length):
            start = t + i * 32
            return {
                "id": who,
                "key": str(i),
                "long": length > 5,
                "start": start,
                "end": start + length,
                "spans": [(start, start + length)],
                "sources": ["p.mkv", "q.mkv"],
            }

        visits = [row(0, "A", 7), row(1, "A", 8), row(2, "B", 5), row(3, "B", 4), row(4, "C", 6)]
        info = describe(visits)
        self.assertEqual(info["A"]["long"], 2)
        self.assertEqual(info["B"]["long"], 0)
        stay = [v for v in visits if v["long"]]
        profiles = {i: {"name": i} for i in info if info[i]["long"]}
        _, rows = section_table(daily(stay), set(), profiles)
        self.assertEqual(rows[1][1:], [2, 2, 15, 1, 6])

    def test_visible_continuity_respects_manual_split(self):
        before = {
            "key": "a",
            "start": 0,
            "end": 4,
            "sources": ["test"],
            "entry": ["test", 0, [0, 0, 1, 1]],
            "views": [],
            "fragments": [],
            "results": [],
        }
        after = {
            "key": "b",
            "start": 7,
            "end": 15,
            "sources": ["test"],
            "entry": ["test", 7, [0, 0, 1, 1]],
            "views": [],
            "fragments": [],
            "results": [],
            "spans": [(7, 15)],
            "jumps": {"test": 7},
        }
        notes = {"test": {"track": "b", "continues": "a", "visible": [0, 7], "reason": "reviewed"}}
        v = [before, after]
        apply_timing(v, notes, {"a": "新建"}, {})
        self.assertEqual(len(v), 2)
        apply_timing(v, notes, {}, {})
        self.assertEqual([r["key"] for r in v], ["b"])
        self.assertEqual(v[0]["spans"], [(0, 15)])
        self.assertEqual(v[0]["jumps"]["test"], 0)


if __name__ == "__main__":
    unittest.main()
