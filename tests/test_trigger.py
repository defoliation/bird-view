import unittest

import av
import numpy as np

from birdview.detection.light import Light
from birdview.detection.stay import Detection, StayFilter


class TriggerTests(unittest.TestCase):
    def test_stay(self):
        def visit(samples):
            stay = StayFilter()
            return [
                start
                for t, score, x in samples
                if (start := stay.observe(t, Detection(score, x, 200, 80, 60))) is not None
            ]

        assert not visit([(0, 0.95, 100)])
        assert not visit([(0, 0.9, 100), (0.2, 0.9, 100), (0.6, 0.9, 100)])
        assert not visit([(0, 0.9, 100), (0.6, 0.9, 300), (1.2, 0.9, 500)])
        assert not visit([(0, 0.9, 100), (0.2, 0.9, 100), (4.5, 0.9, 100)])
        assert not visit([(0, 0.2, 100), (0.2, 0.2, 100), (1.2, 0.2, 100)])
        assert visit([(0, 0.15, 100), (0.2, 0.6, 110), (1, 0.15, 100)]) == [0]
        assert not Detection(0.33, 704, 235, 127, 275).strong()

    def test_light(self):
        t = 0
        light = Light(65, print, lambda: t)
        for t, v, expected in [
            (0, 30, False),
            (60, 95, False),
            (120, 100, True),
            (125, 30, True),
            (420, 80, True),
            (430, 40, True),
            (725, 40, True),
            (730, 40, False),
            (790, 90, False),
            (850, 90, True),
        ]:
            frame = av.VideoFrame.from_ndarray(np.full((180, 320, 3), v, np.uint8), format="rgb24")
            light.observe(frame)
            assert light.active == expected
