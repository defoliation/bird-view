"""Index completed clips from an already running, unmodified recorder."""

import csv
import time

import av

from birdview.detection.detector import Detector
from birdview.detection.stay import StayFilter


def has_stay(path, model):
    stay = StayFilter()
    scan = None
    with av.open(str(path)) as video:
        for frame in video.decode(video=0):
            t = frame.time
            if t is None or (scan is not None and t - scan < 0.19):
                continue
            scan = t
            if stay.observe(t, model.detect(frame)) is not None:
                return True
    if scan is None:
        raise ValueError("没有可用视频帧")
    return False


def index(folder, model, known):
    for path in sorted(folder.glob("bird_*.mkv")):
        try:
            stat = path.stat()
            key = (path.name, str(stat.st_size), str(stat.st_mtime_ns))
            if key in known:
                continue
            keep = has_stay(path, model)
            known[key] = "停留" if keep else "未确认停留"
        except (OSError, ValueError, av.error.FFmpegError) as exc:
            yield path.name, type(exc).__name__


def run(library, watch=False):
    folder = library.recordings
    catalog = library.journal / "录像筛选.csv"
    known = {}
    if catalog.exists():
        with catalog.open(encoding="utf-8-sig", newline="") as f:
            rows = csv.reader(f)
            next(rows, None)
            for name, size, modified, result in rows:
                known[name, size, modified] = result
    model = Detector(library.models)
    saved = len(known)
    while True:
        errors = list(index(folder, model, known))
        if saved != len(known):
            tmp = catalog.with_suffix(".csv.tmp")
            try:
                with tmp.open("w", encoding="utf-8-sig", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(["文件名", "字节数", "修改时间(ns)", "筛选结果"])
                    writer.writerows((*key, result) for key, result in known.items())
                tmp.replace(catalog)
                saved = len(known)
            except OSError as exc:
                errors.append((catalog.name, type(exc).__name__))
        if errors and not watch:
            raise OSError("部分录像未能复检")
        if not watch:
            return len(known)
        time.sleep(10)
