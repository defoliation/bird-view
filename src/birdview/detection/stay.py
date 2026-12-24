"""Confirm a visit from model boxes in the 768 x 448 letterboxed image."""

from collections import deque
from typing import NamedTuple


class Detection(NamedTuple):
    score: float
    x: float
    y: float
    width: float
    height: float

    def strong(self):
        # Night reflections sometimes fill the entire side of the window.
        clipped = self.x - self.width / 2 <= 2 or self.x + self.width / 2 >= 766
        return self.score >= (0.45 if clipped and self.height >= 216 else 0.30)

    def nearby(self, other):
        return abs(self.x - other.x) <= max(12, min(self.width, other.width) * 0.5) and abs(
            self.y - other.y
        ) <= max(12, min(self.height, other.height) * 0.5)


class StayFilter:
    window = 4.0
    min_span = 1.0
    min_hits = 3

    def __init__(self):
        self.samples = deque()

    def observe(self, t, detection):
        """Return the first supporting timestamp once a local stay is confirmed."""
        while self.samples and self.samples[0][0] < t - self.window:
            self.samples.popleft()
        if detection.score < 0.10:
            return None
        self.samples.append((t, detection))
        local = [(ts, box) for ts, box in self.samples if detection.nearby(box)]
        if (
            len(local) >= self.min_hits
            and t - local[0][0] >= self.min_span
            and any(box.strong() for _, box in local)
        ):
            return local[0][0]
        return None
