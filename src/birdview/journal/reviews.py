"""Recorded visual checks, scoped to the actual source and its tracked events."""


def matching_reviews(records, notes):
    return {
        name: note
        for name, note in notes.items()
        if name in records and next(iter(records[name]["keys"]), None) == note["first_key"]
    }


def apply_timing(visits, notes, overrides, renames):
    tracks = {v["key"]: v for v in visits}
    for name, note in notes.items():
        if "visible" not in note:
            continue
        key = note["track"]
        v = tracks.get(key)
        if not v or v["entry"][0] != name or key in overrides:
            continue
        start, end = note["visible"]
        offset = v["start"] - v["entry"][1]
        if "continues" in note:
            earlier = note["continues"]
            prev = tracks.get(earlier)
            if (
                not prev
                or earlier in overrides
                or "N" + earlier.upper() in renames
                or prev["sources"] != [name]
                or prev["end"] >= v["start"]
                or abs(v["entry"][1] - end) > 0.04
            ):
                continue
            # The entire transition is visible. Keep the stable ID of the
            # longer track and the rest of its spans, including later clips.
            v["spans"][0] = (offset + start, v["spans"][0][1])
            for field in ("fragments", "views", "results"):
                v[field] = prev[field] + v[field]
            v["track_keys"] = v.get("track_keys", [key]) + prev.get("track_keys", [earlier])
            v["entry"] = prev["entry"].copy()
            visits.remove(prev)
        else:
            if v["sources"] != [name] or not start <= v["entry"][1] <= v["exit"][1] <= end:
                continue
            v["spans"] = [(offset + start, offset + end)]
            v["exit"][1] = end
            v["end"] = offset + end
        v["start"] = offset + start
        v["entry"][1] = v["jumps"][name] = start
        v["long"] = sum(b - a for a, b in v["spans"]) > 5
        v["review"] = note["reason"]
    visits.sort(key=lambda v: v["start"])
