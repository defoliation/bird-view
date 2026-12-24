"""Keyframe aligned remuxing with pre-roll and delayed stop."""

import shutil
from collections import deque
from datetime import datetime

import av

from birdview.detection.stay import Presence, StayFilter


class Recorder:
    def __init__(self, stream, folder):
        self.stream = stream
        self.folder = folder
        self.buf = deque()
        self.keys = deque()
        self.out = None
        self.stay = StayFilter()
        self.presence = Presence()
        self.tracking = False
        self.absent = None
        self.path = None
        self.check = -100

    def finish(self):
        if self.out:
            out, self.out = self.out, None
            out.close()
            self.presence.reset()
            self.tracking = False
            self.path.rename(self.path.with_suffix(".mkv"))

    def write(self, p):
        q = av.Packet(bytes(p))
        q.pts = p.pts - self.origin
        q.dts = (p.dts if p.dts is not None else p.pts) - self.origin
        q.duration = p.duration
        q.time_base = p.time_base
        q.is_keyframe = p.is_keyframe
        q.stream = self.track
        self.out.mux(q)

    def push(self, p, t, detection, gray=None):
        if p.is_keyframe:
            self.keys.append(t)
        self.buf.append((t, p))
        # Confirmation may arrive several seconds after the first sighting.
        while len(self.keys) > 1 and self.keys[1] <= t - 10 - self.stay.window:
            self.keys.popleft()
        while self.buf and self.buf[0][0] < (self.keys[0] if self.keys else t):
            self.buf.popleft()
        if self.buf and t - self.buf[0][0] > 60:
            raise RuntimeError("无可用关键帧")
        first_seen = None
        if detection is not None:
            if gray is not None:
                self.presence.remember(t, gray)
            first_seen = self.stay.observe(t, detection)
            confirmed = first_seen is not None or detection.strong()
            self.tracking = False
            if gray is not None and (self.out or first_seen is not None):
                if confirmed:
                    self.presence.track(t, detection, gray)
                else:
                    self.tracking = self.presence.supported(t, detection, gray)
            if confirmed or self.tracking:
                self.absent = None
            elif self.absent is None:
                self.absent = t
        if not self.out and first_seen is not None and self.keys:
            while len(self.keys) > 1 and self.keys[1] <= first_seen - 10:
                self.keys.popleft()
            while self.buf[0][0] < self.keys[0]:
                self.buf.popleft()
            self.folder.mkdir(exist_ok=True, parents=True)
            if shutil.disk_usage(self.folder).free < 2 * 1024**3:
                raise OSError("空间不足")
            self.path = self.folder / datetime.now().strftime("bird_%Y%m%d_%H%M%S_%f.part")
            self.out = av.open(
                str(self.path), "w", format="matroska", options={"cluster_time_limit": "1000"}
            )
            self.track = self.out.add_stream_from_template(self.stream)
            first = self.buf[0][1]
            self.origin = first.dts if first.dts is not None else first.pts
            for _, pkt in self.buf:
                self.write(pkt)
        elif self.out:
            if t - self.check >= 2:
                self.check = t
                if shutil.disk_usage(self.folder).free < 2 * 1024**3:
                    raise OSError("空间不足")
            self.write(p)
            if self.absent is not None and t - self.absent >= 10:
                self.finish()


def run(src, model, folder, stop, report, light=None, *, on_frame=None):
    stream = src.streams.video[0]
    stream.cctx.thread_count = 1
    rec = Recorder(stream, folder)
    score = 0
    scan = update = -100
    start = None
    n = 0
    try:
        for p in src.demux(stream):
            if stop.is_set():
                break
            if p.pts is None:
                continue
            t = float((p.dts if p.dts is not None else p.pts) * p.time_base)
            if start is None:
                start = t
            hit = gray = None
            try:
                frames = p.decode()
            except av.error.InvalidDataError:
                report("解码异常，重新连接")
                return
            for frame in frames:
                if light:
                    light.observe(frame)
                    if not light.active:
                        return
                n += 1
                if t - scan >= 0.19:
                    hit = model.detect(frame)
                    gray = frame.reformat(width=192, height=108, format="gray").to_ndarray()
                    score = hit.score
                    scan = t
                if on_frame is not None:
                    # The consumer only retains a reference. JPEG encoding is done by HTTP.
                    on_frame(frame)
            rec.push(p, t, hit, gray)
            if t - update >= 0.5:
                if rec.out:
                    state = "录像中 · 画面追踪" if rec.tracking else "录像中"
                    if rec.absent is not None:
                        state += f" · 离开确认 {max(0, 10 - t + rec.absent):.1f}s"
                else:
                    state = f"监测中 · 缓存 {min(10, t - rec.buf[0][0]):.1f}s"
                report(
                    (light.label() if light else "")
                    + f"{state}  |  鸟 {score:.0%}  |  {t - start:.1f}s  {n} 帧"
                )
                update = t
    finally:
        rec.finish()
