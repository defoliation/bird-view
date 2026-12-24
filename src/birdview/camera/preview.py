"""Deliver the most recent frame without recording to disk."""

import time

from birdview.camera.rtsp import connect


def preview(camera, stop, show, *, snapshot=False):
    with connect(camera.uri()) as src:
        start = time.monotonic()
        codec = src.streams.video[0].cctx.name
        for n, frame in enumerate(src.decode(video=0), 1):
            if stop.is_set():
                break
            image = frame.to_image()
            size = image.size
            image.thumbnail((780, 440))
            fps = (n - 1) / max(0.001, time.monotonic() - start)
            show(image, f"{codec} · {size[0]} × {size[1]} · {fps:.1f} FPS")
            if snapshot:
                break
