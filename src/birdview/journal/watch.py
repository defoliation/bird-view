"""Incremental analysis of completed clips. Does not open the camera."""

import hashlib
import json
import os
import re
import time
from datetime import date
from threading import Event

import numpy as np

from birdview.core.storage import atomic, optional, read, single_instance
from birdview.detection.detector import Detector
from birdview.journal.catalog import describe, register
from birdview.journal.report import stamp
from birdview.journal.reviews import matching_reviews
from birdview.journal.trash import EDITION, publish, trash_state
from birdview.media.join import build as build_joined
from birdview.media.video import preview, video_entry
from birdview.recognition.profiles import train
from birdview.recognition.tracking import visits_from
from birdview.recognition.vision import scan
from birdview.species.service import apply_results
from birdview.web.template import ASSETS

PATTERN = re.compile(r"bird_\d{8}_\d{6}_\d{6}\.mkv")


def sources(folder):
    return {
        p.name: p
        for p in folder.glob("bird_*.mkv")
        if PATTERN.fullmatch(p.name) and p.is_file() and not p.is_symlink()
    }


def key(p):
    s = p.stat()
    return [1, s.st_size, s.st_mtime_ns]


def collect(files, cache, progress, models):
    cache.mkdir(parents=True, exist_ok=True)
    records = {}
    failures = []
    model = None
    for path in cache.glob("bird_*.json"):
        if path.stem + ".mkv" in files and path.with_suffix(".npz").is_file():
            records[path.stem + ".mkv"] = read(path)
    for name, p in sorted(files.items()):
        try:
            k = key(p)
            if records.get(name, {}).get("key") == k:
                continue
            progress("识别 " + name)
            if model is None:
                model = Detector(models)
            frames = []
            data = scan(p, model, lambda name=name: progress("识别 " + name), frames)
            if key(p) != k:
                raise RuntimeError("录像在分析期间发生变化")
            data["key"] = k
            data["changed"] = name in records
            target = cache / (p.stem + ".json")
            tmp = target.with_suffix(".npz.tmp")
            with tmp.open("wb") as f:
                np.savez_compressed(f, g=frames)
            tmp.replace(target.with_suffix(".npz"))
            atomic(target, json.dumps(data, separators=(",", ":")))
            records[name] = data
        except Exception as e:  # noqa: BLE001 - keep private diagnostics inside the operation boundary
            records.pop(name, None)
            failures.append(name + " " + type(e).__name__)
    return records, failures


def analyze(records, cache, models, include_brief=False):
    def load(r):
        with np.load(cache / (r["name"][:-4] + ".npz")) as f:
            return f["g"]

    visits = visits_from(records.values(), models, load, include_brief)
    for v in visits:
        token = next(iter(v["jumps"].items()))
        v["key"] = hashlib.sha256(repr((token, v["marker"])).encode()).hexdigest()[:12]
    return visits


def gallery(records, visits, files, folder, progress, failures, profiles):
    videos = []
    versions = folder / "视频" / "index.json"
    known = read(versions) if versions.exists() else {}
    for name, r in sorted(records.items()):
        e = video_entry(r)
        assigned = sorted(
            [
                {"id": v["id"], "at": v["jumps"][name], "key": v["key"], "long": v["long"]}
                for v in visits
                if name in v["jumps"]
            ],
            key=lambda a: a["at"],
        )
        if e is None and assigned:
            t = assigned[0]["at"]
            e = {
                "name": name,
                "start": r["start"],
                "duration": r["frames"][-1][0],
                "poster": t,
                "jump": t,
            }
        if e is None:
            continue
        rel = "视频/" + name[:-4]
        src = files.get(name)
        try:
            if src:
                mismatch = known[name] != r["key"] if name in known else r.get("changed", False)
                preview(src, folder, e, lambda name=name: progress("转换 " + name), force=mismatch)
                known[name] = r["key"]
            if not (folder / (rel + ".mp4")).exists():
                continue
            dt = stamp(e["start"])
            e.update(
                date=dt[:10],
                time=dt[11:],
                birds=assigned,
                media=rel + ".mp4",
                image=rel + ".jpg",
                original=os.path.relpath(src, folder).replace(os.sep, "/") if src else "",
                label=" / ".join(dict.fromkeys(profiles[a["id"]]["name"] for a in assigned))
                or "短片或未确认",
            )
            videos.append(e)
        except Exception as exc:  # noqa: BLE001 - keep private diagnostics inside the operation boundary
            failures.append(name + " " + type(exc).__name__)
    if known:
        atomic(versions, json.dumps(known))
    return sorted(videos, key=lambda v: (v["start"], v["name"]))


def update(library, progress=lambda text: None):
    folder, cache, settings = library.journal, library.cache, library.settings
    files = sources(library.recordings)
    records, failures = collect(files, cache, progress, library.models)
    model_path = folder / "个体档案.json"
    edition = cache.parent / EDITION
    previous = read(edition)["profiles"] if edition.exists() else {}
    if not previous and model_path.exists():
        previous = read(model_path)
    reviews = matching_reviews(records, optional(settings / "reviews.json"))
    excluded = {name for name, note in reviews.items() if note.get("exclude")}
    records = {n: r for n, r in records.items() if n not in excluded}
    previous = {who: p for who, p in previous.items() if p["source"] in records}
    notes = optional(settings / "notes.json")
    if any(not re.fullmatch(r"[A-Z0-9]{1,32}", who) for who in notes):
        raise ValueError("档案编号仅支持大写字母和数字")
    models = train(records, optional(settings / "references.json"))
    visits = analyze(records, cache, models, include_brief=True)
    profiles = register(
        visits,
        records,
        files,
        cache.parent / "appearance",
        optional(settings / "overrides.json"),
        previous,
        optional(settings / "names.json"),
        models=library.models,
        notes=notes,
        reviews=reviews,
        references=models,
    )
    apply_results(profiles, cache.parent)
    for who, summary in describe(visits).items():
        profiles[who]["summary"] = summary
        if who in models:
            profiles[who].update(
                features=models[who]["features"],
                interval=models[who]["interval"],
                reference_clip=models[who].get("reference_clip", models[who]["source"]),
            )
    videos = gallery(records, visits, files, folder, progress, failures, profiles)
    try:
        build_joined(videos, files, library, trash_state(library.state)["items"], progress)
    except (OSError, RuntimeError, ValueError, TypeError, AttributeError, KeyError) as exc:
        # Missing space or malformed review data must not hide standalone clips.
        for video in videos:
            video.pop("join", None)
            video.pop("combined", None)
        failures.append("合并录像 " + type(exc).__name__)
    dates = {stamp(r["start"])[:10] for r in records.values()}
    return publish(profiles, visits, videos, dates, records, files, cache.parent, folder), failures


def fingerprint(library):
    watched = [
        *ASSETS,
        library.state / "video-trash.json",
        library.state / "species-held.json",
        *(library.state / "species-gpt").glob("job-*.json"),
        *library.settings.glob("*.json"),
        *library.models.glob("*.onnx"),
        *sources(library.recordings).values(),
    ]
    return date.today(), [(str(p), key(p)) for p in sorted(watched) if p.exists()]


def run(library, *, watch=False, stop=None, report=print):
    """Rescan on changes. Never dispatch external services from the watcher."""
    stop = stop or Event()
    last = None
    retry_at = 0
    with single_instance(library.state / "watch.lock") as acquired:
        if not acquired:
            report("已有档案进程正在运行")
            return 1
        while not stop.is_set():
            try:
                current = fingerprint(library)
                if (
                    current != last
                    or not (library.journal / "来访记录.html").exists()
                    or time.monotonic() >= retry_at
                ):
                    message, errors = update(library, report)
                    last = current
                    retry_at = time.monotonic() + 300 if errors else float("inf")
                    report(message + (f" · {len(errors)} 个文件待重试" if errors else ""))
                if not watch:
                    return int(bool(errors))
            except Exception as exc:  # noqa: BLE001 - keep private diagnostics inside the operation boundary
                report("建档失败 · " + type(exc).__name__)
                if not watch:
                    return 1
            stop.wait(10)
    return 0
