"""Shared, reversible journal edits. No write operations on the recordings or MP4s."""

import json
import os
import re
import time
from contextlib import contextmanager
from copy import deepcopy

from birdview.core.storage import atomic, read
from birdview.journal.catalog import describe
from birdview.journal.report import report, stamp
from birdview.recognition.tracking import timelines

CLIP = re.compile(r"bird_[0-9]{8}_[0-9]{6}_[0-9]{6}\.mkv")
STATE = "video-trash.json"
EDITION = "full-journal.json"


def save(path, data):
    atomic(path, json.dumps(data, ensure_ascii=False, separators=(",", ":")))


@contextmanager
def publishing(data):
    # The long decode/recognition step stays outside this short critical section.
    with (data / "publish.lock").open("a+b") as f:
        f.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX)
        yield  # Closing the handle also releases the lock after a crash.


def trash_state(data):
    path = data / STATE
    return read(path) if path.exists() else {"revision": 0, "items": {}}


def clip_spans(spans, windows):
    """Intersect only with visible camera time. Count overlapping clips once."""
    out = []
    for a, b in sorted(spans):
        for x, y in sorted(windows):
            lo, hi = max(a, x), min(b, y)
            if lo > hi or (lo == hi and a != b):
                continue
            if out and lo <= out[-1][1]:
                out[-1] = (out[-1][0], max(out[-1][1], hi))
            else:
                out.append((lo, hi))
    return out


def visible(edition, removed):
    visits = []
    for original in edition["visits"]:
        names = [n for n in original["sources"] if n not in removed]
        if not names:
            continue
        v = deepcopy(original)
        if len(names) != len(v["sources"]):
            spans = clip_spans(v["spans"], [edition["bounds"][n] for n in names])
            if not spans:
                continue
            views = [view for view in v["views"] if view[0] in names]
            photo = v["photo"]
            if photo[0] in removed:
                photo = (
                    max(views, key=lambda view: view[3])[:2]
                    if views
                    else [names[0], v["jumps"][names[0]]]
                )
            v.update(
                sources=names,
                views=views,
                photo=photo,
                spans=spans,
                jumps={n: v["jumps"][n] for n in names},
                start=spans[0][0],
                end=spans[-1][1],
                long=original["long"] and sum(b - a for a, b in spans) > 5,
                reason="按剩余录像计时",
            )
        visits.append(v)
    profiles = {}
    for who, summary in describe(visits).items():
        p = deepcopy(edition["profiles"][who])
        p["summary"] = summary
        if p["source"] in removed:
            views = [view for v in visits if v["id"] == who for view in v["views"]]
            if views:
                name, t, (x, y, w, h), _ = max(views, key=lambda view: view[3])
                p.update(
                    source=name,
                    portrait=[t, (x + w / 2) / 0.96, (y + h / 2) / 0.96, max(w * 1.35, h * 1.85)],
                )
            else:
                name, t = next(v["photo"] for v in visits if v["id"] == who)
                p.update(source=name, portrait=[t, 400, 225, 648])
        profiles[who] = p
    videos = []
    for e in edition["videos"]:
        if e["name"] in removed:
            continue
        marks = [
            {
                "id": v["id"],
                "at": v["jumps"][e["name"]],
                "key": v["key"],
                "long": v["long"],
                "seconds": round(sum(b - a for a, b in v["spans"]), 2),
            }
            for v in visits
            if e["name"] in v["jumps"]
        ]
        marks.sort(key=lambda mark: mark["at"])
        main = list(dict.fromkeys(profiles[b["id"]]["name"] for b in marks if b["long"]))
        brief = sum(not b["long"] for b in marks)
        if brief:
            main.append(f"短暂入镜 {brief} 次")
        entry = dict(e, birds=marks, label=" / ".join(main) or "未确认停留")
        if e.get("join", {}).get("previous") in removed:
            entry.pop("join", None)
        if any(n in removed for n in e.get("combined", {}).get("names", [])):
            entry.pop("combined", None)
        videos.append(entry)
    return profiles, visits, videos


def render(edition, state, data, folder, files):
    profiles, visits, videos = visible(edition, state["items"])
    report(profiles, visits, files, set(edition["dates"]), videos, folder, trash=state)
    save(data / "visits.json", visits)
    stays = sum(p["summary"]["long"] > 0 for p in profiles.values())
    return f"停留档案 {stays}，仅短暂入镜 {len(profiles) - stays}，录像 {len(videos)} 段"


def publish(profiles, visits, videos, dates, records, files, data, folder):
    bounds = {
        r["name"]: [origin + offset, origin + offset + r["frames"][-1][0]]
        for origin, clips in timelines(records.values())
        for offset, r in clips
    }
    edition = {
        "profiles": profiles,
        "visits": visits,
        "videos": videos,
        "dates": sorted(dates),
        "bounds": bounds,
    }
    with publishing(data):
        state = trash_state(data)
        save(data / EDITION, edition)
        return render(edition, state, data, folder, files)


def change(library, action, name, revision):
    """Update journal visibility while preserving the original files."""
    if action not in ("trash", "restore") or not CLIP.fullmatch(name):
        return 400
    data = library.state
    folder = library.journal
    with publishing(data):
        state = trash_state(data)
        if state["revision"] != revision:
            return 409
        edition = read(data / EDITION)
        entry = next((e for e in edition["videos"] if e["name"] == name), None)
        if not entry:
            return 404
        if (name in state["items"]) != (action == "restore"):
            return 409
        if action == "restore" and not (folder / "视频" / (name[:-4] + ".mp4")).is_file():
            return 410
        updated = deepcopy(state)
        if action == "trash":
            meta = {k: entry[k] for k in ("date", "time", "name", "duration")}
            updated["items"][name] = dict(meta, removed=stamp(time.time()))
        else:
            del updated["items"][name]
        updated["revision"] += 1
        files = {
            p.name: p
            for p in library.recordings.glob("bird_*.mkv")
            if CLIP.fullmatch(p.name) and not p.is_symlink()
        }
        # Keep the old publication usable if a CSV is locked by Excel, etc.
        outputs = [
            folder / s
            for s in (
                "来访记录.html",
                "个体档案.json",
                "每日统计.csv",
                "全部出现.csv",
                "来访明细.csv",
                "档案总览.csv",
            )
        ] + [data / "visits.json"]
        before = {p: p.read_bytes() for p in outputs if p.is_file()}
        save(data / STATE, updated)
        try:
            render(edition, updated, data, folder, files)
        except Exception:
            save(data / STATE, state)
            for path, content in before.items():
                if not path.exists() or path.read_bytes() != content:
                    atomic(path, content)
            raise
        return 200
