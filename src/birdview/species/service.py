"""Subscription species assessments. Store before publishing, never resubmit an uncertain call."""

import hashlib
import json
import os
import uuid
from datetime import datetime

from birdview.species.provider import classify, validate


def timestamp():
    return datetime.now().isoformat(timespec="seconds")


def write(path, record):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def identity(who, profile):
    return who, profile["anchor"]


def history(data):
    results = {}
    pending = set()
    folder = data / "species-gpt"
    for path in sorted(folder.glob("job-*.json")):
        job = json.loads(path.read_text(encoding="utf8"))
        if job["state"] == "done":
            validate(job["answers"], job["items"])
        for tag, item in job["items"].items():
            key = item["id"], item["anchor"]
            if job["state"] != "done":
                pending.add(key)
                continue
            row = dict(
                job["answers"][tag],
                model=job["model"],
                at=job["finished"],
                samples=item["samples"],
                job=path.stem,
            )
            if key not in results or row["at"] >= results[key]["at"]:
                results[key] = row
    return results, pending - set(results)


def display(row):
    """Keep a guess explicitly provisional, including when it is the only suggestion."""
    if row["group"] == "非鸟":
        return "疑似误检"
    if row["confidence"] == "高" and row["chinese"]:
        return row["chinese"]
    if row["confidence"] == "中" and row["chinese"]:
        return "疑似" + row["chinese"].removeprefix("疑似")
    group = row["group"]
    return (group + " · 待定") if group not in ("未知", "不确定", "鸟类") else "鸟种待定"


def apply_results(profiles, data):
    results, pending = history(data)
    holds = data / "species-held.json"
    held = json.loads(holds.read_text(encoding="utf8")) if holds.exists() else {}
    for who, p in profiles.items():
        key = identity(who, p)
        if key in results:
            row = results[key]
            p.setdefault("original_kind", p["kind"])
            p["kind"] = display(row)
            p["species"] = row
            p.pop("species_status", None)
        elif key in pending:
            p["species_status"] = "识别已提交，等待核对结果"
        elif who in held:
            p["species_status"] = "缺少可安全提交的鸟类局部图，等待下次来访"
        else:
            p["species_status"] = "未进行云端鉴定"


def candidates(profiles, visits, data, holds):
    results, pending = history(data)
    for who, p in profiles.items():
        key = identity(who, p)
        if key in results or key in pending:
            continue
        group = [v for v in visits if v["id"] == who]
        revision = "|".join(v["key"] for v in group)
        if group and holds.get(who) != revision:
            yield who, key[1], group, revision


def submit(data, batch, recognize=classify):
    """Caller holds the single-worker lock. A batch contains id, anchor, crops, evidence."""
    folder = data / "species-gpt"
    folder.mkdir(parents=True, exist_ok=True)
    done, pending = history(data)
    images, items = {}, {}
    for who, anchor, pic, samples in batch:
        if (who, anchor) in done or (who, anchor) in pending:
            continue
        if any(item["id"] == who for item in items.values()):
            raise ValueError("重复档案")
        tag = "P" + str(len(items) + 1)
        images[tag] = pic
        items[tag] = {
            "id": who,
            "anchor": anchor,
            "samples": samples,
            "sha256": hashlib.sha256(pic).hexdigest(),
        }
    if not items:
        return {}
    path = folder / ("job-" + uuid.uuid4().hex + ".json")
    job = {"state": "sent", "started": timestamp(), "items": items, "auth": "ChatGPT", "version": 1}

    def reserve():
        write(path, job)

    answers, model = recognize(images, reserve)
    validate(answers, items)
    job.update(state="done", answers=answers, model=model, finished=timestamp())
    write(path, job)
    return {entry["id"]: answers[tag] for tag, entry in items.items()}
