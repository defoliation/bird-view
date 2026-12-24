"""Confirm a visit from model boxes in the 768 x 448 letterboxed image."""

from collections import deque
from typing import NamedTuple

import numpy as np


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


class Presence:
    """Visual support for an established visit only. Never initiates a recording."""

    timeout = 60.0

    def __init__(self):
        self.history = deque()
        self.anchors = []
        self.background = None

    def reset(self):
        self.anchors.clear()
        self.background = None

    def remember(self, t, gray):
        if self.history and t - self.history[-1][0] < 0.45:
            return
        self.history.append((t, gray.copy()))
        while self.history and t - self.history[0][0] > 12:
            self.history.popleft()

    @staticmethod
    def region(box):
        # YOLO's 768 x 448 input includes 8 padding rows above the video.
        x, y, w, h = box.x / 4, (box.y - 8) / 4, box.width / 4, box.height / 4
        return (
            max(0, round(y - 0.36 * h)),
            min(108, round(y + 0.36 * h)),
            max(0, round(x - 0.36 * w)),
            min(192, round(x + 0.36 * w)),
        )

    def track(self, t, box, gray):
        if self.background is None and self.history and t - self.history[0][0] >= 5:
            self.background = self.history[0][1]
        top, bottom, left, right = self.region(box)
        patch = gray[top:bottom, left:right].astype(np.int16)
        if min(patch.shape) < 5:
            return
        # A bird may already be present in the prebuffer. Only trust an
        # empty-scene comparison if it really differs from this observation.
        empty = None
        if self.background is not None:
            bg = self.background[top:bottom, left:right]
            if np.mean(np.abs(patch - bg) > 16) > 0.20:
                empty = bg
        self.anchors = [a for a in self.anchors if not box.nearby(a[1])][:2]
        self.anchors.insert(0, (t, box, patch, empty))

    def supported(self, t, detection, gray):
        for seen, box, patch, empty in self.anchors:
            if t - seen > self.timeout:
                continue
            top, bottom, left, right = self.region(box)
            now = gray[top:bottom, left:right].astype(np.int16)
            if empty is not None and np.mean(np.abs(now - empty) > 16) < 0.10:
                continue
            # Ignore flat regions. Follow small body shifts without updating
            # the reference from weak detections (which could drift to glass).
            if patch.std() < 5 and empty is None:
                continue
            nearby = detection.score >= 0.04 and detection.nearby(box)
            limit = 25 if nearby else (22 if empty is not None else 16)
            for dy, dx in ((0, 0), (-2, 0), (2, 0), (0, 2), (0, -2)):
                if top + dy < 0 or bottom + dy > 108 or left + dx < 0 or right + dx > 192:
                    continue
                delta = np.abs(patch - gray[top + dy : bottom + dy, left + dx : right + dx])
                if delta.mean() < limit and np.mean(delta > 40) < 0.20:
                    return True
        return False
