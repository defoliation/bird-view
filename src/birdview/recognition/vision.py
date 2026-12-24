"""Local bird observations for the window camera. Coordinates are in 768 x 432."""

import hashlib
from datetime import datetime

import av
import cv2 as cv
import numpy as np

cv.setNumThreads(1)
INTERVAL = 0.33


def thumbnail(frame):
    return frame.reformat(width=192, height=108, format="gray").to_ndarray().copy()


def boxes(model, frame):
    # Keep simultaneous birds, unlike the recorder's single best trigger.
    rgb = frame.reformat(width=768, height=432, format="rgb24").to_ndarray()
    data = np.pad(rgb, ((8, 8), (0, 0), (0, 0)), constant_values=114)
    x = np.ascontiguousarray(data.transpose(2, 0, 1)[None], dtype=np.float32) / 255
    pred = model.session.run(None, {model.session.get_inputs()[0].name: x})[0][0]
    cand = []
    for j in np.flatnonzero(pred[18] >= 0.025):
        u, v, w, h = pred[:4, j].round().astype(int).tolist()
        if w < 28 or h < 24 or w > 510 or h > 330:
            continue
        cand.append(([u - w // 2, v - h // 2 - 8, w, h], float(pred[18, j])))
    if not cand:
        return []
    ids = cv.dnn.NMSBoxes([c[0] for c in cand], [c[1] for c in cand], 0.025, 0.32)
    return [[*cand[j][0], round(cand[j][1], 4)] for j in ids[:6]]


def plumage(gray, box):
    """Look for a cluster of small bright, round feather tips on a dark collar.

    Use two spatial scales. Long straight edges, isolated reflections and large
    highlights are poor evidence. Retain wing texture separately from spots.
    """
    x, y, w, h = box[:4]
    region = gray[max(0, y * 2) : max(0, (y + h) * 2), max(0, x * 2) : max(0, (x + w) * 2)]
    if min(region.shape) < 30:
        return None
    small = cv.GaussianBlur(region, (5, 5), 1)
    blur = cv.GaussianBlur(small, (17, 17), 4)
    peak = cv.subtract(small, blur)
    # Suppress the perimeter and the background corners of a rectangular box.
    mask = np.zeros_like(small)
    a, b = small.shape[1] // 2, small.shape[0] // 2
    cv.ellipse(mask, (a, b), (a, b), 0, 0, 360, 255, -1)
    peak = cv.bitwise_and(peak, mask)
    hits = np.zeros_like(peak, np.float32)
    _, _, stats, ctr = cv.connectedComponentsWithStats((peak >= 14).astype(np.uint8))
    for (left, top, dx, dy, size), (u, v) in zip(stats[1:], ctr[1:]):
        if 5 <= size <= 105 and max(dx, dy) <= min(dx, dy) * 2.5 and size >= 0.4 * dx * dy:
            strength = int(peak[top : top + dy, left : left + dx].max())
            if strength >= 20:
                hits[round(v), round(u)] = min(1.5, strength / 35)
    density = cv.boxFilter(hits, -1, (45, 45), normalize=False, borderType=cv.BORDER_CONSTANT)
    _, best, _, (px, py) = cv.minMaxLoc(density)
    # Multiscale luminance texture at the centre of the folded wing/body.
    roi = np.s_[int(0.65 * b) : int(1.35 * b), int(0.62 * a) : int(1.38 * a)]
    light = small[roi]
    fine = cv.absdiff(small, blur)[roi]
    coarse = cv.absdiff(blur, cv.blur(blur, (35, 35)))[roi]
    return [
        round(best, 2),
        px,
        py,
        round(float(light.mean()), 2),
        round(float(fine.mean()), 3),
        round(float(coarse.mean()), 3),
    ]


def scan(path, model, heartbeat=lambda: None, previews=None):
    stamp = datetime.strptime(path.stem, "bird_%Y%m%d_%H%M%S_%f").timestamp()
    observations, keys = [], {}
    t = last = None
    with av.open(str(path)) as video:
        video.streams.video[0].cctx.thread_count = 3
        for pkt in video.demux(video=0):
            if pkt.pts is not None and pkt.is_keyframe:
                keys[hashlib.blake2b(bytes(pkt), digest_size=16).hexdigest()] = float(
                    pkt.pts * pkt.time_base
                )
            for frame in pkt.decode():
                t = frame.time
                if t is None or (last is not None and t - last < INTERVAL - 0.0001):
                    continue
                last = t
                if previews is not None:
                    previews.append(thumbnail(frame))
                birds = boxes(model, frame)
                if birds:
                    g = frame.reformat(width=1536, height=864, format="gray").to_ndarray()
                    for box in birds:
                        box.append(plumage(g, box))
                observations.append([round(t, 4), birds])
                if len(observations) % 40 == 0:
                    heartbeat()
    if last is None:
        raise ValueError("没有可解码的画面")
    start = path.stat().st_mtime - last
    if not -2 <= stamp - start <= 65:
        start = stamp - 11
    return {"name": path.name, "start": round(start, 3), "keys": keys, "frames": observations}
