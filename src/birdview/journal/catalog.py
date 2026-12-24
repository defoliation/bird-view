"""A persistent, open-ended field journal. Tentative sightings are never a species."""

import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime
from statistics import median

import numpy as np

from birdview.journal.reviews import apply_timing
from birdview.recognition.appearance import observations, similarity
from birdview.recognition.continuity import stitch
from birdview.recognition.profiles import UNKNOWN
from birdview.recognition.tracking import daily


def named(appearance, box, key, used):
    """Give a new observation a memorable name, independent of the species."""
    _, _, w, h = box
    colors = appearance["palette"] or [[100, 100, 100]] * 3
    head, wing, belly = np.asarray(colors, dtype=float)
    red, green, blue = wing
    if head.mean() < belly.mean() - 32:
        prefixes, desc = "墨黛乌玄夜", "头部比腹部深"
    elif red - blue > 20 and green - blue > 15:
        prefixes, desc = "麦杏金栗橙", "羽色偏暖黄"
    elif green - red > 12:
        prefixes, desc = "青松竹苔碧", "羽色偏青绿"
    elif red - blue > 15:
        prefixes, desc = "枫桃绯丹棠", "羽色偏暖褐"
    elif blue - red > 12:
        prefixes, desc = "蓝湛海澜霁", "羽色偏蓝"
    elif wing.mean() < 77:
        prefixes, desc = "墨暮影夜玄", "羽色偏深"
    elif wing.mean() > 145:
        prefixes, desc = "雪云白梨霜", "羽色较浅"
    else:
        prefixes, desc = "灰雨银雾月", "羽色偏灰"
    suffixes = "翎风翼梢帆" if w > h * 1.45 else ("芽铃豆枝笛" if h > w else "团球栗果羽")
    offset = int(key[:8], 16)
    for j in range(25):
        name = prefixes[(offset + j) % 5] + suffixes[((offset + j) // 5) % 5]
        if name not in used:
            break
    else:
        name += key[:4].upper()
    return name, desc + "。根据录像中的外观暂时单列，等待更多画面。"


def match(v, look, anchors, occupied, references=()):
    """Reference texture needs a visual match too. Other matches require several poses."""
    if len(look["vectors"]) < 2:
        return None
    scores = {
        who: similarity(look, ref) for who, ref in anchors.items() if len(ref["vectors"]) >= 2
    }
    reference_id = v["id"]
    if (
        reference_id in references
        and scores.get(reference_id, 0) >= 0.60
        and reference_id not in occupied
        and scores[reference_id] >= max(scores.values()) - 0.035
    ):
        return reference_id
    if not scores:
        return None
    best = max(scores, key=scores.get)
    if best in occupied or scores[best] < 0.81:
        return None
    if scores[best] - max((s for k, s in scores.items() if k != best), default=0) < 0.055:
        return None
    # In poor light a similar silhouette alone is not enough to select a bird.
    if best in references and reference_id != best:
        return None
    if np.abs(np.asarray(look["palette"]) - np.asarray(anchors[best]["palette"])).mean() > 35:
        return None
    return best


def overlaps(a, b):
    return any(max(x, u) <= min(y, w) for x, y in a["spans"] for u, w in b["spans"])


def register(
    visits,
    records,
    files,
    storage,
    overrides,
    previous,
    renames,
    *,
    models=None,
    notes=None,
    reviews=None,
    references=(),
):
    """Rebuild from observations. Retain original IDs on rescan and on restart."""
    notes = notes or {}
    appearances = {v["key"]: observations(v, records, files, storage, models) for v in visits}
    labels = {m["key"]: who for who, m in notes.items() if m["key"] in appearances}
    protected = set(labels) | {k for k, v in overrides.items() if v in (UNKNOWN, "新建")}
    keep_ids = set(overrides) | {
        p.get("anchor")
        for who, p in previous.items()
        if who in renames or who in overrides.values()
    }
    stitch(visits, appearances, files, protected, records, storage, keep_ids)
    apply_timing(visits, reviews or {}, overrides, renames)
    absorbed = {key for v in visits for key in v.get("track_keys", [])[1:]}
    anchors = {who: appearances[key] for key, who in labels.items()}
    assigned = {}
    # Replaying just part of a previously merged recording should not give it
    # a new owner. Match encoded frames AND the particular track within the clip.
    known_parts = {part: who for who, p in previous.items() for part in p.get("parts", [])}
    names = {who: m["name"] for who, m in notes.items() if m.get("name")}
    names.update(
        {
            who: m.get("defaultName", m["name"])
            for who, m in previous.items()
            if who not in names and m.get("name")
        }
    )
    custom = {who: n.strip() for who, n in renames.items() if isinstance(n, str) and n.strip()}
    # Each non-curated identity is named by its first encounter, never list order.
    for who, p in previous.items():
        if p.get("anchor") in absorbed and who not in notes:
            continue
        if p.get("anchor") in appearances and who not in anchors:
            anchors[who] = appearances[p["anchor"]]
        elif p.get("reference") and who not in anchors:
            anchors[who] = p["reference"]
    active = []
    for v in visits:
        key = v["key"]
        look = appearances[key]
        active = [p for p in active if p["end"] >= v["start"]]
        occupied = {p["id"] for p in active if overlaps(v, p)}
        manual = overrides.get(key)
        who = labels.get(key)
        new_id = "N" + key.upper()
        parts = []
        for name, offset, box in v.get("fragments", []):
            keys = records[name]["keys"]
            if keys:
                content = json.dumps([name, keys, offset, box], sort_keys=True)
                parts.append(hashlib.sha256(content.encode()).hexdigest())
        prior = {known_parts[p] for p in parts if known_parts.get(p) in anchors}
        if manual in (UNKNOWN, "新建"):
            who = new_id
            v["reason"] = "人工单列"
        elif manual is not None:
            if manual not in anchors and manual not in labels.values():
                raise ValueError("校正的目标档案不存在 " + str(manual))
            who = manual
            v["reason"] = "人工指定"
        elif not who and len(prior) == 1 and next(iter(prior)) in anchors:
            who = next(iter(prior))
            original = "与存档中的原片轨迹相同" + (
                "，录像缺口未计时" if len(v["spans"]) > 1 else ""
            )
            v["reason"] = previous[who].get("decisions", {}).get(key, original)
        elif not who:
            # Keep a previously established seed separate even if another archive
            # has since been added with similar colours.
            who = new_id if new_id in anchors else match(v, look, anchors, occupied, references)
            if who and who != new_id:
                v["reason"] = "外观匹配，推测同一只" + (
                    "，录像缺口未计时" if len(v["spans"]) > 1 else ""
                )
            elif not who:
                who = new_id
                v["reason"] = "新建暂定档案"
        if "track_keys" in v and not manual:
            v["reason"] = f"视频连续追踪，合并 {len(v['track_keys'])} 段轨迹" + (
                "，缺口未计时" if len(v["spans"]) > 1 else ""
            )
        if v.get("review") and not manual:
            v["reason"] = "画面复核，" + v["review"]
        if who in occupied:
            if manual:
                raise ValueError("同时出现的两只鸟不能合入同一档案 " + key)
            who = new_id
            v["reason"] = "同框，分开建档"
        v["id"] = who
        active.append(v)
        anchors.setdefault(who, look)
        if who in assigned:
            if not manual:
                assigned[who]["parts"].extend(parts)
                assigned[who]["decisions"][key] = v["reason"]
            continue
        seed = next((o for o in visits if "N" + o["key"].upper() == who), v)
        source, t, box, _ = max(seed["views"], key=lambda x: x[3])
        x, y, w, h = box
        look = appearances[seed["key"]]
        nickname, desc = named(look, box, seed["key"], set(names.values()) | set(custom.values()))
        names.setdefault(who, nickname)
        annotation = notes.get(who, {})
        item = {
            "anchor": seed["key"],
            "source": source,
            "kind": annotation.get("kind", "鸟种待辨"),
            "note": annotation.get("note", desc),
            "portrait": [
                t,
                (x + w / 2) / 0.96,
                (y + h / 2) / 0.96,
                min(800, max(110, w * 1.35, h * 1.85)),
            ],
            "shape": [w, h],
            "palette": look["palette"],
            "spots": next((s[2] for s in seed["results"] if s), 0),
        }
        item.update(
            name=custom.get(who, names[who]),
            defaultName=names[who],
            tentative=who not in references,
            reference=anchors[who],
            parts=[] if manual else parts,
            decisions={} if manual else {key: v["reason"]},
        )
        assigned[who] = item
    return assigned


def describe(visits):
    """Describe the sample without extrapolating beyond days with observations."""
    groups = defaultdict(list)
    for v in visits:
        groups[v["id"]].append(v)
    summaries = {}
    for who, rows in groups.items():
        starts = [datetime.fromtimestamp(v["start"]) for v in rows]
        hours = Counter(t.hour for t in starts)
        dates = sorted({t.date() for t in starts})
        totals = [sum(b - a for a, b in v["spans"]) for v in rows]
        peak = max(hours.values())
        busiest = [f"{h:02d} 时" for h in sorted(hours) if hours[h] == peak]
        if len(rows) == 1:
            pattern = f"仅在 {starts[0]:%H:%M} 记录到一次，尚看不出规律。"
        elif peak == 1:
            pattern = "到访时间分散，暂未重复出现在同一小时。"
        else:
            pattern = (
                "、".join(busiest) + f" 各有 {peak} 次到访。"
                if len(busiest) > 1
                else f"{busiest[0]}到访最多，共 {peak} 次。"
            )
        if len(rows) > 1 and (len(dates) < 3 or len(rows) < 4):
            pattern += "记录天数或次数较少，规律待观察。"
        by_day = daily(rows)
        summaries[who] = {
            "first": min(v["start"] for v in rows),
            "last": max(v["end"] for v in rows),
            "total": len(rows),
            "long": sum(v["long"] for v in rows),
            "days": len(by_day),
            "seconds": round(sum(totals), 2),
            "median": round(median(totals), 2),
            "hours": [hours[h] for h in range(24)],
            "pattern": pattern,
            "byDay": {d: [r[who][0], round(r[who][1], 2)] for d, r in sorted(by_day.items())},
            "sources": list(dict.fromkeys(name for v in rows for name in v["sources"])),
            "visits": [v["key"] for v in rows],
        }
    return summaries
