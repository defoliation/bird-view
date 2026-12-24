"""Deduplicate encoded camera time, track birds separately, account for visits."""

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

import cv2 as cv
import numpy as np


@dataclass
class Hit:
    t: float
    box: list
    name: str
    offset: float
    frame: np.ndarray


def timelines(records):
    """Only identical encoded keyframes establish overlap, not wall clock alone."""
    groups = []
    for r in sorted(records, key=lambda r: r["name"]):
        if groups:
            origin, keys, clips = groups[-1]
            common = keys.keys() & r["keys"].keys()
            if common and abs(r["start"] - origin) < 86400:
                offset = median(keys[k] - r["keys"][k] for k in common)
                if abs(origin + offset - r["start"]) < 30:
                    keys.update({k: v + offset for k, v in r["keys"].items()})
                    clips.append((offset, r))
                    continue
        groups.append((r["start"], dict(r["keys"]), [(0, r)]))
    for origin, keys, clips in groups:
        # Anchor to the median of the file close times to reduce write jitter.
        yield median(r["start"] - offset for offset, r in clips), sorted(clips, key=lambda c: c[0])


def similar(a, b):
    x, y, w, h = a[:4]
    u, v, s, k = b[:4]
    return max(abs(x + w / 2 - u - s / 2) / max(w, s), abs(y + h / 2 - v - k / 2) / max(h, k))


def unchanged(first, second, box):
    x, y, w, h = box[:4]
    roi = np.s_[
        max(0, round((y + 0.14 * h) / 4)) : round((y + 0.86 * h) / 4),
        max(0, round((x + 0.14 * w) / 4)) : round((x + 0.86 * w) / 4),
    ]
    a, b = first[roi], second[roi]
    if a.size < 16:
        return False
    d = cv.absdiff(a, b)
    return d.mean() < 38 and (d > 45).mean() < 0.45


def valid(box):
    x, _y, w, h, score, tex = box
    if not tex or (min(w, h) < 36 and score < 0.4) or w / h > 4.6 or h / w > 2.9:
        return False
    # A bird close to the glass can fill most of the view. Retain the wide
    # box for tracking but still reject narrow edge reflections at night.
    return not ((x <= 2 or x + w >= 766) and h > 215 and score < 0.45 and w < 300)


def separate(boxes):
    def duplicate(box, other):
        x, y, w, h = box[:4]
        l, t, s, k = other[:4]
        # A large foreground bird may partly cover a smaller distant bird.
        if s >= 300 and s * k > 8 * w * h and similar(box, other) > 0.32:
            return False
        overlap = max(0, min(x + w, l + s) - max(x, l)) * max(0, min(y + h, t + k) - max(y, t))
        return overlap > 0.66 * min(w * h, s * k)

    kept = []
    for b in sorted(boxes, key=lambda item: -item[4]):
        if not valid(b):
            continue
        if any(duplicate(b, other) for other in kept):
            continue
        kept.append(b)
    return kept


def different_depth(a, b):
    areas = (a[2] * a[3], b[2] * b[3])
    return max(areas) > max(60000, 4 * min(areas))


def walking(history, prev, box):
    """Require motion through the middle of a gap before joining displaced boxes."""
    x, y, w, h = prev.box[:4]
    u, v, s, k = box[:4]
    start = np.array([x + w / 2, y + h / 2])
    delta = np.array([u + s / 2, v + k / 2]) - start
    length = np.linalg.norm(delta)
    if length < 1:
        return False
    steps = []
    for t, d in history:
        if t <= prev.t:
            continue
        yy, xx = np.where(d > 14)
        if len(xx) > 1800:
            return False
        pos = np.column_stack((xx, yy)) * 4 - start
        along = pos @ delta / (length * length)
        across = np.abs(pos @ np.array([-delta[1], delta[0]])) / length
        inside = along[(along >= -0.25) & (along <= 1.25) & (across < min(h, k) * 0.52)]
        steps.append(float(np.median(inside)) if len(inside) >= 12 else None)
    seen = [m for m in steps if m is not None]
    return (
        len(seen) >= max(5, 0.65 * len(steps))
        and min(seen[:3]) < 0.45
        and max(seen[-3:]) > 0.7
        and sum(0.27 < m < 0.73 for m in seen) >= 2
    )


def link(samples):
    """One-to-one association. A substantial jump starts a new track."""
    active = []
    history = deque(maxlen=52)
    previous = previous_t = None
    for t, name, offset, frame, boxes in samples:
        if previous_t is not None and t - previous_t > 1.1:
            yield from active
            active = []
            history.clear()
        if previous is not None:
            history.append((t, cv.absdiff(previous, frame)))
        candidates = separate(boxes)
        pairs = []
        for i, track in enumerate(active):
            prev = track[-1]
            dt = t - prev.t
            if dt > 16:
                continue
            for j, box in enumerate(candidates):
                dist = similar(prev.box, box)
                if different_depth(prev.box, box):
                    # Do not hand a distant bird's ID to a large occluder.
                    continue
                if dist <= (0.65 if dt <= 1.1 else 0.46) or (
                    2 < dt < 12
                    and dist < 1.5
                    and len(active) == len(candidates) == 1
                    and walking(history, prev, box)
                ):
                    pairs.append((dist + 0.03 * dt + 0.04 * (1 - box[4]), i, j))
        used = set()
        for _, i, j in sorted(pairs):
            if j in used or active[i][-1].t == t:
                continue
            active[i].append(Hit(t, candidates[j], name, offset, frame))
            used.add(j)
        for j, box in enumerate(candidates):
            if j not in used:
                active.append([Hit(t, box, name, offset, frame)])
        keep = []
        for track in active:
            last = track[-1]
            if t - last.t > 16 or (t > last.t and not unchanged(previous, frame, last.box)):
                yield track
            else:
                keep.append(track)
        active = keep
        previous = frame
        previous_t = t
    yield from active


def confirmed(track):
    seconds = track[-1].t - track[0].t
    return (
        seconds > 5
        and len(track) >= max(6, seconds * 0.55)
        and max(h.box[4] for h in track) >= 0.20
        and sum(h.box[4] >= 0.10 for h in track) >= 3
    )


def samples(clips, load):
    last = -1
    for offset, r in clips:
        frames = load(r)
        for (t, boxes), frame in zip(r["frames"], frames, strict=True):
            if t + offset > last + 0.15:
                last = t + offset
                yield last, r["name"], t, frame, boxes


def landmarks(track):
    """Keep several poses, not the same frame repeatedly in the model input."""
    choices = []
    for chunk in np.array_split(np.arange(len(track)), min(8, len(track))):
        h = max((track[j] for j in chunk), key=lambda h: h.box[4])
        choices.append([h.name, h.offset, h.box[:4], h.box[4]])
    return choices


def short_sightings(tracks):
    """Also admit short visits. Ignore isolated entry/exit frames of an existing track."""
    reliable = [tr for tr in tracks if confirmed(tr)]
    yield from reliable
    for tr in tracks:
        if confirmed(tr):
            continue
        peak = max(tr, key=lambda h: h.box[4])
        score = peak.box[4]
        if score < 0.20:
            continue
        if len(tr) < 2 or tr[-1].t - tr[0].t < 0.33:
            # A lone box near a longer visit is usually the same bird in flight.
            nearby = [other for other in reliable if other[0].t - 2 <= peak.t <= other[-1].t + 2]
            if nearby and not any(
                any(abs(h.t - peak.t) < 0.05 and similar(h.box, peak.box) > 0.7 for h in other)
                for other in nearby
            ):
                continue
            if nearby and score < 0.40:
                continue
        yield tr


def visits_from(records, models, load, include_brief=False):
    from birdview.recognition.profiles import UNKNOWN, identify, signature

    visits = []
    for origin, clips in timelines(records):
        end = max(offset + r["frames"][-1][0] for offset, r in clips)
        tracks = link(samples(clips, load))
        selected = short_sightings(list(tracks)) if include_brief else filter(confirmed, tracks)
        for track in selected:
            first, last = track[0], track[-1]
            sig = signature(h.box for h in track)
            who, reason = identify(sig, models)
            a, b = origin + first.t, origin + last.t
            best = max(track, key=lambda h: h.box[4] + min(h.box[5][0], 12) * 0.05)
            # Keep just two small boundary frames while joining adjacent clips.
            for h in (first, last):
                h.frame = h.frame.copy()
            jumps = {}
            for h in track:
                jumps.setdefault(h.name, h.offset)
            visits.append(
                {
                    "id": who,
                    "reason": reason,
                    "first": first,
                    "last": last,
                    "jumps": jumps,
                    "entry": [first.name, first.offset, first.box[:4]],
                    "exit": [last.name, last.offset, last.box[:4]],
                    "left": first.t <= 1.2,
                    "right": end - last.t <= 1.2,
                    "start": a,
                    "end": b,
                    "spans": [(a, b)],
                    "results": [sig],
                    "photo": (best.name, best.offset),
                    "marker": first.box[:2],
                    "long": confirmed(track),
                    "views": landmarks(track),
                    "fragments": [[first.name, first.offset, first.box[:4]]],
                    "sources": list(dict.fromkeys(h.name for h in track)),
                }
            )
    merged = []
    for v in sorted(visits, key=lambda v: v["start"]):
        # If recording cut out with the bird still present, coalesce only
        # compatible positions at the very edges. Never bill the missing time.
        if merged:
            p = merged[-1]
            u, w = p["last"], v["first"]
            if (
                p["long"]
                and v["long"]
                and p["right"]
                and v["left"]
                and 0 <= v["start"] - p["end"] <= 45
                and (p["id"] == v["id"] or UNKNOWN in (p["id"], v["id"]))
                and similar(u.box, w.box) < 0.36
                and unchanged(u.frame, w.frame, u.box)
            ):
                if p["id"] == UNKNOWN:
                    p["id"] = v["id"]
                p.update(
                    end=v["end"],
                    last=w,
                    exit=v["exit"],
                    right=v["right"],
                    reason="跨文件推测连续，缺口未计时",
                )
                p["jumps"].update(v["jumps"])
                for field in ["spans", "sources", "results", "views", "fragments"]:
                    p[field].extend(v[field])
                continue
        merged.append(v)
    for i, v in enumerate(merged):
        for field in ("first", "last", "left", "right"):
            del v[field]
        # The same individual cannot occupy two simultaneous tracks.
        for p in merged[:i]:
            if p["id"] == v["id"] != UNKNOWN and any(
                min(b, d) > max(a, c) for a, b in p["spans"] for c, d in v["spans"]
            ):
                p["id"] = v["id"] = UNKNOWN
                p["reason"] = v["reason"] = "同框身份冲突"
    return merged


def daily(visits):
    # Arrivals count on the start day only. Split visible seconds at midnight.
    days = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))
    for v in visits:
        who = v["id"]
        days[datetime.fromtimestamp(v["start"]).date().isoformat()][who][0] += 1
        for a, b in v["spans"]:
            while b > a:
                dt = datetime.fromtimestamp(a)
                midnight = datetime.combine(
                    dt.date() + timedelta(days=1), datetime.min.time()
                ).timestamp()
                days[dt.date().isoformat()][who][1] += min(midnight, b) - a
                a = midnight
    return days
