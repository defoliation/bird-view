"""Lossless, chaptered copies. Source files and visit identities stay independent."""

import json
import shutil
from collections import Counter, deque
from fractions import Fraction
from hashlib import blake2b, sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import av

from birdview.core.storage import atomic, optional
from birdview.journal.report import as_csv


def version(path):
    s = path.stat()
    return [s.st_size, s.st_mtime_ns]


def packets(src):
    for p in src.demux(video=0):
        if p.pts is not None:
            yield p


def fingerprint(p):
    return blake2b(bytes(p), digest_size=16).hexdigest()


def inspect(path):
    with av.open(str(path)) as src:
        c = src.streams.video[0].cctx
        fmt = [c.name, c.width, c.height, sha256(c.extradata or b"").hexdigest()]
        if len(src.streams) != 1 or c.name not in ("hevc", "h264") or c.has_b_frames:
            return None
        times = []
        head = []
        tail = deque(maxlen=360)
        intervals = Counter()
        last = None
        count = 0
        for p in packets(src):
            ms = round(p.pts * p.time_base * 1000)
            if (last is None and (ms != 0 or not p.is_keyframe)) or (
                last is not None and ms <= last
            ):
                return None
            if p.dts is not None and p.dts != p.pts:
                return None
            token = fingerprint(p)
            if count <= 360:
                times.append(ms)
            if count < 360:
                head.append(token)
            tail.append(token)
            if last is not None:
                intervals[ms - last] += 1
            last = ms
            count += 1
        if count < 3:
            return None
        step = intervals.most_common(1)[0][0]
        return {
            "fmt": fmt,
            "ms": last + step,
            "frames": count,
            "head": head,
            "tail": list(tail),
            "times": times,
            "version": version(path),
        }


def boundary(a, b, reviewed=False):
    if a["fmt"] != b["fmt"]:
        return None
    gap = b["version"][1] / 1e9 - b["ms"] / 1000 - a["version"][1] / 1e9
    if not -25 <= gap <= 60:
        return None
    # A matching first keyframe alone is insufficient. Require the complete
    # suffix of the previous file to equal the next prefix packet for packet.
    tail, head = a["tail"], b["head"]
    for n in range(min(len(tail), len(head), b["frames"] - 1), 2, -1):
        if tail[-n] == head[0] and tail[-n:] == head[:n] and len(set(head[:n])) >= 3:
            skip = b["times"][n]
            if abs(gap + skip / 1000) < 3:
                return {"skip": skip, "count": n, "gap": 0}
    if reviewed and gap > 0:
        return {"skip": 0, "count": 0, "gap": round(gap, 2)}
    return None


def remux(group, dest):
    """Keep the first copy of each packet. Unrecorded time is never synthesized."""
    if shutil.disk_usage(dest.parent).free < 2 * 1024**3 + sum(
        m["version"][0] for _, m, _ in group
    ):
        raise OSError("合并录像空间不足")
    chapters = []
    for i, (p, m, edge) in enumerate(group, 1):
        start = chapters[-1]["end"] if chapters else 0
        title = p.stem[5:20]
        if edge["gap"]:
            title += f" · 前缺约 {edge['gap']:g} 秒"
        chapters.append(
            {
                "id": i,
                "start": start,
                "end": start + m["ms"] - edge["skip"],
                "time_base": Fraction(1, 1000),
                "metadata": {"title": title},
            }
        )
    with TemporaryDirectory(dir=dest.parent, prefix=".join-") as tmp:
        target = Path(tmp) / dest.name
        expected = sha256()
        count = 0
        with av.open(str(target), "w", format="matroska") as out:
            out.set_chapters(chapters)
            track = None
            for (p, m, edge), chapter in zip(group, chapters):
                with av.open(str(p)) as src:
                    if track is None:
                        track = out.add_stream_from_template(src.streams.video[0])
                    for j, packet in enumerate(packets(src)):
                        if j < edge["count"]:
                            continue
                        ts = (
                            round(packet.pts * packet.time_base * 1000)
                            + chapter["start"]
                            - edge["skip"]
                        )
                        expected.update(bytes(packet))
                        packet.time_base = Fraction(1, 1000)
                        packet.pts = packet.dts = ts
                        packet.stream = track
                        out.mux(packet)
                        count += 1
                if version(p) != m["version"]:
                    raise ValueError("原片在合并时发生变化")
        got = sha256()
        last = -1
        with av.open(str(target)) as check:
            if len(check.chapters()) != len(group):
                raise ValueError("章节校验失败")
            for packet in packets(check):
                if packet.pts <= last:
                    raise ValueError("时间戳不连续")
                last = packet.pts
                count -= 1
                got.update(bytes(packet))
        if count or expected.digest() != got.digest():
            raise ValueError("合并校验失败")
        if dest.exists():
            raise FileExistsError("合并目标已存在")
        target.rename(dest)


def build(videos, files, library, removed, progress=lambda _: None):
    data = library.state
    cache = data / "joins.json"
    saved = optional(cache)
    sources = saved.get("sources", {})
    outputs = saved.get("outputs", {}).copy()
    by_name = {e["name"]: e for e in videos}
    reviewed = optional(library.settings / "join_review.json")
    folder = library.recordings / "合并录像"
    if folder.resolve() != folder:
        raise ValueError("合并目录不可重定向")
    groups = []
    current = []
    for e in sorted(videos, key=lambda x: x["name"]):
        n = e["name"]
        p = files.get(n)
        e.pop("join", None)
        e.pop("combined", None)
        if not p or n in removed or not p.is_file() or p.resolve() != p:
            current = []
            continue
        m = sources.get(n)
        if not m or m["version"] != version(p):
            before = version(p)
            m = inspect(p)
            if version(p) != before:
                raise ValueError("扫描时原片发生变化")
            if not m:
                current = []
                continue
            sources[n] = m
        edge = None
        if current:
            prev, a, _ = current[-1]
            note = reviewed.get(n, {})
            checked = note.get("previous") == prev.name and note.get("keys") == [
                a["head"][0],
                m["head"][0],
            ]
            edge = boundary(a, m, checked)
        if not edge:
            current = []
            groups.append(current)
            edge = {"skip": 0, "count": 0, "gap": 0}
        else:
            e["join"] = dict(previous=prev.name, **edge)
        e["lengthMs"] = m["ms"]
        current.append((p, m, edge))
    rows = [
        ["合并文件", "原始文件", "合并片起点(秒)", "去重帧数", "跳过重叠(秒)", "前方缺口约(秒)"]
    ]
    for group in groups:
        if len(group) < 2:
            continue
        folder.mkdir(exist_ok=True, parents=True)
        first, last = group[0][0], group[-1][0]
        tag = sha256(
            json.dumps([(p.name, m["version"], edge) for p, m, edge in group]).encode()
        ).hexdigest()[:12]
        kind = "含缺口" if any(e["gap"] for _, _, e in group) else "连续"
        dest = folder / f"{first.stem[5:20]}-{last.stem[14:20]}_{kind}_{tag}.mkv"
        if dest.is_symlink() or dest.resolve() != dest:
            raise ValueError("合并文件不可重定向")
        if not dest.exists():
            progress("合并 " + first.name)
            remux(group, dest)
            outputs[dest.name] = version(dest)
            atomic(cache, json.dumps({"sources": sources, "outputs": outputs}))
        elif outputs.get(dest.name) != version(dest):
            raise ValueError("同名合并文件未经验证，保留原状 " + dest.name)
        by_name[first.name]["combined"] = {
            "path": "../recordings/合并录像/" + dest.name,
            "names": [p.name for p, _, _ in group],
        }
        elapsed = 0
        for p, m, edge in group:
            rows.append(
                [dest.name, p.name, elapsed / 1000, edge["count"], edge["skip"] / 1000, edge["gap"]]
            )
            elapsed += m["ms"] - edge["skip"]
    atomic(cache, json.dumps({"sources": sources, "outputs": outputs}))
    if len(rows) > 1 or folder.exists():
        as_csv(folder / "合并清单.csv", rows)
    return rows[1:]
