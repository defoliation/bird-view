"""Recheck gaps between tracklets in the original video before assigning IDs."""

import hashlib
import json

import av
import cv2 as cv
import numpy as np

from birdview.core.storage import atomic
from birdview.recognition.appearance import similarity
from birdview.recognition.tracking import different_depth, similar


def _mask(shape, box):
    x, y, w, h = box
    result = np.zeros(shape, np.uint8)
    cv.rectangle(result, (x // 2, y // 2), ((x + w) // 2, (y + h) // 2), 1, -1)
    return result


def _motion(frames, start, end):
    """Follow connected moving pixels in time, allowing a brief loss at the edge."""
    first = next(frames, None)
    if first is None:
        return False, False
    origin = _mask(first.shape, start)
    target = _mask(first.shape, end)
    reach = origin.copy()
    previous = first
    misses = steps = hits = 0
    local = []
    for frame in frames:
        steps += 1
        moving = (cv.absdiff(previous, frame) > 16).astype(np.uint8)
        previous = frame
        if moving.mean() > 0.30:  # camera moved or lighting changed across the scene
            return False, False
        if np.count_nonzero(moving & (origin | target)) >= 12:
            local.append(steps)
        if misses > 3:
            continue
        # Each decoded frame is about 70 ms apart. Follow a wing or body
        # across an intervening frame even when YOLO has no usable box.
        joined = cv.dilate(moving, np.ones((5, 5), np.uint8))
        _, labels = cv.connectedComponents(joined)
        nearby = cv.dilate(reach, np.ones((25, 25), np.uint8))
        touched = np.bincount(labels[nearby.astype(bool)], minlength=int(labels.max()) + 1)
        touched[0] = 0
        connected = (touched[labels] >= 5).astype(np.uint8)
        if connected.any():
            reach = connected
            hits += 1
            misses = 0
        else:
            misses += 1
    flight = (
        steps >= 3
        and hits >= steps * 0.65
        and misses <= 1
        and np.count_nonzero(reach & target) >= 8
    )
    # Departure and arrival alone do not explain a long empty interval.
    return bool(flight), len(local) >= 2 and any(0.2 * steps < i < 0.85 * steps for i in local)


def _frames(path, start, end):
    with av.open(str(path)) as src:
        src.streams.video[0].cctx.thread_count = 2
        src.seek(max(0, int((start - 0.04) * 1e6)))
        for f in src.decode(video=0):
            if f.time is None or f.time < start - 0.035:
                continue
            if f.time > end + 0.035:
                break
            gray = f.reformat(width=384, height=216, format="gray").to_ndarray()
            yield cv.GaussianBlur(gray, (3, 3), 0)


def _candidate(a, b, looks, files, records, storage):
    name, t, box = a["exit"]
    other, u, nextbox = b["entry"]
    gap = u - t
    if name != other or not 0 < gap <= 5 or a["end"] >= b["start"] or different_depth(box, nextbox):
        return None
    distance = similar(box, nextbox)
    score = similarity(looks[a["key"]], looks[b["key"]])
    # Close, similar poses can be re-associated after occlusion. Displaced
    # birds require a continuous path, even if their appearances match.
    close = distance <= 0.50 and score >= 0.60 and (gap <= 3 or distance <= 0.25)
    fast = gap <= 1.6 and (score >= 0.50 or gap <= 0.42)
    if not close and not fast:
        return None
    cache = None
    if storage is not None:
        signature = [2, records[name]["key"], a["exit"], b["entry"]]
        digest = hashlib.sha256(json.dumps(signature).encode()).hexdigest()
        cache = storage / ("motion-" + digest + ".json")
    if cache is not None and cache.exists():
        flight, local = json.loads(cache.read_text(encoding="utf8"))
    elif name in files:
        flight, local = _motion(_frames(files[name], t, u), box, nextbox)
        if cache is not None:
            atomic(cache, json.dumps([flight, local]))
    else:
        return None
    if not ((close and local) or (fast and flight)):
        return None
    return (int(close), score - 0.12 * distance - 0.06 * gap)


def stitch(visits, looks, files, protected, records, storage, keep_ids=()):
    """One-to-one temporal association within a clip. Keep separate visible intervals."""
    edges = []
    for i, a in enumerate(visits):
        if a["key"] in protected or "exit" not in a:
            continue
        for j in range(i + 1, len(visits)):
            b = visits[j]
            if b["start"] - a["end"] > 5.01:
                break
            if b["key"] in protected or b["key"] in keep_ids or "entry" not in b:
                continue
            score = _candidate(a, b, looks, files, records, storage)
            if score is not None:
                edges.append((score, i, j))
    outgoing = {}
    incoming = set()
    for _, i, j in sorted(edges, reverse=True):
        if i not in outgoing and j not in incoming:
            outgoing[i] = j
            incoming.add(j)
    for i, v in enumerate(visits):
        if i in incoming or i not in outgoing:
            continue
        pieces = [v["key"]]
        while i in outgoing:
            i = outgoing[i]
            b = visits[i]
            pieces.append(b["key"])
            for field in ("views", "fragments", "results"):
                v[field].extend(b[field])
            if b["start"] - v["end"] <= 0.42:
                # Two adjacent observations of a fast pass span one sampling step.
                v["spans"][-1] = (v["spans"][-1][0], b["spans"][0][1])
                v["spans"].extend(b["spans"][1:])
            else:
                v["spans"].extend(b["spans"])
            for name, at in b["jumps"].items():
                v["jumps"].setdefault(name, at)
            v.update(exit=b["exit"], end=b["end"], sources=list(v["jumps"]))
        v["track_keys"] = pieces
        v["long"] = sum(y - x for x, y in v["spans"]) > 5
        # Use multiple poses from each piece when comparing to the catalog.
        parts = [looks[k] for k in pieces if looks[k]["vectors"]]
        if parts:
            looks[v["key"]] = {
                "vectors": [x for p in parts for x in p["vectors"]],
                "palette": np.median([p["palette"] for p in parts], axis=0)
                .round()
                .astype(int)
                .tolist(),
            }
    visits[:] = [v for i, v in enumerate(visits) if i not in incoming]
