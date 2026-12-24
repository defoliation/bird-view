"""Plumage descriptors and optional user-selected reference visits."""

import numpy as np

UNKNOWN = "待确认"


def signature(boxes):
    # The densest patch within the upper part of a box is a collar candidate.
    # A clipped body, hidden neck or strong glare must not vote just by colour.
    rows = []
    for x, y, w, h, score, d in boxes:
        if not d or score < 0.08 or w < 65 or h < 55 or not 0.58 < w / h < 3.1:
            continue
        z, u, v, light, fine, coarse = d
        if v > 1.24 * h or not 38 < light < 190 or min(fine, coarse) < 1.5:
            continue
        rows.append([z, fine, coarse, x + u / 2, y + v / 2])
    if len(rows) < 6:
        return None
    data = np.asarray(rows)
    # Do not identify a bird by spots that stay fixed on the glass.
    peaks = data[data[:, 0] >= 3.0]
    if len(peaks) < 3 or np.ptp(peaks[:, 3:], axis=0).max() < 10:
        return None
    score = np.percentile(data[:, 0], [50, 90, 95])
    texture = np.median(data[:, 1:3], axis=0)
    return np.round(np.r_[score, texture], 3).tolist()


def train(records, references):
    """Use only reference intervals explicitly supplied in this library."""
    models = {}
    for who, item in references.items():
        name = item["source"]
        if name not in records:
            continue
        a, b = item["interval"]
        features = signature(
            boxes[0] for sec, boxes in records[name]["frames"] if a <= sec < b and boxes
        )
        if features:
            models[who] = {"source": name, "interval": [a, b], "features": features}
    return models


def identify(features, models):
    if features is None or not models:
        return UNKNOWN, "可比的颈斑或翼羽不足"
    scores = sorted(
        (
            float(
                np.linalg.norm(
                    (np.asarray(features) - item["features"]) / [2.0, 4.0, 5.0, 3.0, 3.0]
                )
            ),
            who,
        )
        for who, item in models.items()
    )
    if scores[0][0] > 1.5 or len(scores) > 1 and scores[1][0] - scores[0][0] < 0.55:
        return UNKNOWN, "特征偏离样本或差异不足"
    return scores[0][1], "参考特征匹配"
