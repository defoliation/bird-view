"""Brightness hysteresis for camera standby and recording."""

import time

import av


class Light:
    def __init__(self, threshold, report, clock=time.monotonic):
        self.threshold = threshold
        self.report = report
        self.clock = clock
        self.active = False
        self.since = None
        self.sampled = -1e9
        self.value = None

    def observe(self, f):
        now = self.clock()
        if now - self.sampled < 5:
            return
        self.sampled = now
        a = f.reformat(width=160, height=90, format="gray").to_ndarray()
        self.value = int(a[9:81, 16:144].mean())
        change = self.value < self.threshold - 8 if self.active else self.value >= self.threshold
        if not change:
            self.since = None
        elif self.since is None:
            self.since = now
        elif now - self.since >= (300 if self.active else 55):
            self.active = not self.active
            self.since = None

    def label(self):
        state = "变暗确认中" if self.active else "变亮确认中"
        return f"亮度 {self.value} " + (state if self.since is not None else "")

    def wait(self, uri, stop):
        av.logging.set_level(av.logging.PANIC)
        with av.open(
            uri, options={"rtsp_transport": "tcp", "allowed_media_types": "video"}, timeout=(7, 8)
        ) as src:
            for f in src.decode(video=0):
                self.observe(f)
                break
            else:
                raise EOFError
        if not self.active:
            self.report("待机 · " + self.label() + " · 60 秒后复查")
            stop.wait(60)
