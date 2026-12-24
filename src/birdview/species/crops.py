"""Pick poses across visits and crop locally. No uncropped frames are exported."""

from io import BytesIO

import av
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw


def poses(visit):
    chosen = []
    for clip, t, box, score in sorted(visit["views"], key=lambda r: -r[3]):
        if not any(clip == p and abs(t - u) < 0.30 for p, u, _ in chosen):
            chosen.append((clip, t, box))
    return chosen


def select(visits, limit=6):
    # Interleave separate visits, favouring distinct poses over adjacent frames.
    choices = [poses(v) for v in visits]
    result = []
    for idx in range(max(map(len, choices), default=0)):
        for batch in choices:
            if idx < len(batch) and len(result) < limit:
                result.append(batch[idx])
    return result


def screening(detector, frame, target=None):
    small = cv.resize(frame, (768, 432), interpolation=cv.INTER_AREA)
    data = np.pad(small, ((8, 8), (0, 0), (0, 0)), constant_values=114)
    x = np.ascontiguousarray(data.transpose(2, 0, 1)[None], dtype=np.float32) / 255
    pred = detector.session.run(None, {detector.session.get_inputs()[0].name: x})[0][0]
    bird = pred[18]
    if target is not None:
        # A different bird on the far side of the frame must not permit an
        # unrelated foreground object to be sent.
        x, y, w, h = target
        u, v, s, k = pred[:4]
        v = v - 8
        overlap = np.maximum(
            0, np.minimum(x + w, u + s / 2) - np.maximum(x, u - s / 2)
        ) * np.maximum(0, np.minimum(y + h, v + k / 2) - np.maximum(y, v - k / 2))
        bird = bird[overlap > 0.30 * (w * h + s * k - overlap)]
    return float(pred[4].max()), float(bird.max(initial=0))


def read_crop(detector, path, t, box):
    with av.open(str(path)) as src:
        src.streams.video[0].cctx.thread_count = 2
        src.seek(max(0, int(t * 1e6)))
        for f in src.decode(video=0):
            if f.time is None or f.time < t - 0.035:
                continue
            if abs(f.time - t) > 0.15:
                return None
            x, y, w, h = box
            if not (0 < w <= 510 and 0 < h <= 330 and w * h < 153000):
                return None
            # Never include the camera timestamp in the top band.
            l, r = max(0, x - 0.05 * w), min(768, x + 1.05 * w)
            a, b = max(47, y - 0.055 * h), min(432, y + 1.055 * h)
            if min(r - l, b - a) < 16:
                return None
            image = f.to_ndarray(format="rgb24")
            crop = image[
                int(a * f.height / 432) : int(b * f.height / 432),
                int(l * f.width / 768) : int(r * f.width / 768),
            ]
            person, scene_bird = screening(detector, image, box)
            close_person, close_bird = screening(detector, crop)
            if max(person, close_person) >= 0.12 or max(scene_bird, close_bird) < 0.20:
                return None
            return Image.fromarray(crop)
    return None


def frames(detector, files, visits):
    pictures = []
    refs = []
    for clip, t, box in select(visits):
        if clip not in files:
            continue
        img = read_crop(detector, files[clip], t, box)
        if img:
            pictures.append(img)
            refs.append([clip, t, box])
    return pictures, refs


def sheet(pictures, tag):
    if not pictures:
        raise ValueError("没有安全可用的鸟类裁图")
    cols = 1 if len(pictures) == 1 else 2 if len(pictures) <= 4 else 3
    rows = (len(pictures) + cols - 1) // cols
    w, h = 460, 392
    out = Image.new("RGB", (w * cols, h * rows + 30), (46, 46, 46))
    ImageDraw.Draw(out).text((12, 2), tag, fill="white", font_size=22)
    for i, img in enumerate(pictures):
        view = img.copy()
        view.thumbnail((w - 4, h - 4), Image.Resampling.LANCZOS)
        out.paste(
            view,
            ((i % cols) * w + (w - view.width) // 2, 30 + (i // cols) * h + (h - view.height) // 2),
        )
    buf = BytesIO()
    out.save(buf, "JPEG", quality=94)
    return buf.getvalue()
