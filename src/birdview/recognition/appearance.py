"""Local open-set appearance comparison. Neither a species label nor an ID proof."""

import hashlib
import json
from functools import lru_cache

import av
import cv2 as cv
import numpy as np

from birdview.core.inference import ort
from birdview.core.models import model_file
from birdview.core.storage import atomic


@lru_cache(maxsize=1)
def encoder(models):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    return ort.InferenceSession(
        str(model_file(models, "dinov2-small.onnx")), options, providers=["CPUExecutionProvider"]
    )


def vector(rgb, models):
    # Fit the whole bird including the tail. Pad with neutral grey.
    h, w = rgb.shape[:2]
    scale = 224 / max(h, w)
    resized = cv.resize(
        rgb, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv.INTER_AREA
    )
    h, w = resized.shape[:2]
    y, x = (224 - h) // 2, (224 - w) // 2
    a = np.full((224, 224, 3), 0.45, np.float32)
    a[y : y + h, x : x + w] = resized / 255.0
    a -= [0.485, 0.456, 0.406]
    a /= [0.229, 0.224, 0.225]
    tensor = np.ascontiguousarray(a.transpose(2, 0, 1)[None])
    feat = encoder(models).run(["last_hidden_state"], {"pixel_values": tensor})[0][0, 0]
    return feat / max(1e-9, np.linalg.norm(feat))


def region(path, t, box):
    with av.open(str(path)) as src:
        src.seek(int(t * 1e6))
        for frame in src.decode(video=0):
            if frame.time is None or frame.time < t - 0.035:
                continue
            w, h = frame.width, frame.height
            x, y, b, d = box
            left = max(0, int((x - 0.04 * b) * w / 768))
            right = min(w, int((x + 1.04 * b) * w / 768))
            top = max(0, int((y - 0.04 * d) * h / 432))
            bottom = min(h, int((y + 1.04 * d) * h / 432))
            if right - left >= 8 and bottom - top >= 8:
                return frame.to_ndarray(format="rgb24")[top:bottom, left:right].copy()
            break
    return None


def observations(visit, records, files, storage, models):
    """Immutable feature cache per visit, invalidated on source or track change."""
    views = sorted(visit["views"], key=lambda v: -v[3])[:6]
    tag = hashlib.sha256(
        json.dumps([(v, records[v[0]]["key"]) for v in views]).encode()
    ).hexdigest()
    storage.mkdir(exist_ok=True, parents=True)
    dest = storage / (visit["key"] + ".json")
    if dest.exists():
        saved = json.loads(dest.read_text(encoding="utf8"))
        if saved["tag"] == tag and (saved["complete"] or not all(v[0] in files for v in views)):
            return saved
    features = []
    tones = []
    for name, t, box, score in views:
        if name not in files:
            continue
        image = region(files[name], t, box)
        if image is None:
            continue
        features.append(vector(image, models).astype(float).round(5).tolist())
        h, w = image.shape[:2]
        # Sample three interior bands for the local illustration and colour check.
        bands = [
            image[int(y * h) : int((y + 0.18) * h), int(0.3 * w) : int(0.7 * w)]
            for y in (0.16, 0.41, 0.65)
        ]
        tones.append([np.median(band, axis=(0, 1)) for band in bands])
    palette = np.median(tones, axis=0).round().astype(int).tolist() if tones else []
    saved = {
        "tag": tag,
        "vectors": features,
        "palette": palette,
        "complete": len(features) == len(views),
    }
    if features:
        atomic(dest, json.dumps(saved, separators=(",", ":")))
    return saved


def similarity(a, b):
    """Median best match across poses in both directions."""
    if not a["vectors"] or not b["vectors"]:
        return 0.0
    scores = np.asarray(a["vectors"]) @ np.asarray(b["vectors"]).T
    return float(min(np.median(scores.max(axis=axis)) for axis in (0, 1)))
