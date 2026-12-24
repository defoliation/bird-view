"""One background pass on new, published bird identities. No camera or LAN API."""

from birdview.core.storage import read, single_instance
from birdview.detection.detector import Detector
from birdview.journal.trash import EDITION, publishing, trash_state, visible
from birdview.journal.watch import sources
from birdview.species.crops import frames, sheet
from birdview.species.service import candidates, history, submit, write


def load_visible(data):
    with publishing(data):
        edition = read(data / EDITION)
        profiles, visits, _ = visible(edition, trash_state(data)["items"])
    return profiles, visits


def process(library, report, *, consent=False, send=submit, selected=None, cancelled=lambda: False):
    if not consent:
        raise PermissionError("未授权向外部服务发送裁图")
    data, recordings = library.state, library.recordings
    blocked = data / "species-held.json"
    holds = read(blocked) if blocked.exists() else {}
    files = sources(recordings)
    detector = None
    completed = 0
    while not cancelled():
        profiles, visits = load_visible(data)
        todo = [
            row
            for row in candidates(profiles, visits, data, holds)
            if selected is None or row[:2] in selected
        ]
        if not todo:
            break
        if detector is None:
            detector = Detector(library.models)
        batch = []
        for who, anchor, group, version in todo[:3]:
            if cancelled():
                return
            report("筛选局部画面")
            pics, refs = frames(detector, files, group)
            if not pics:
                # A new visit can supply safer/better evidence later.
                holds[who] = version
                write(blocked, holds)
                continue
            batch.append((who, anchor, sheet(pics, "P" + str(len(batch) + 1)), refs))
        if not batch:
            continue
        current, _ = load_visible(data)
        if any(
            w not in current
            or current[w]["anchor"] != a
            or any(n not in current[w]["summary"]["sources"] for n, _, _ in samples)
            for w, a, _, samples in batch
        ):
            continue
        report("正在识别 " + str(len(batch)) + " 份档案")
        if cancelled():
            return
        rows = send(data, batch)
        if not rows:
            break
        completed += len(rows)
    results, pending = history(data)
    report(f"新增 {completed} 份，已识别 {len(results)} 份，待核对 {len(pending)} 份")


def run(library, *, consent=False):
    with single_instance(library.state / "species.lock") as locked:
        if not locked:
            return 1
        process(library, print, consent=consent)
    return 0
