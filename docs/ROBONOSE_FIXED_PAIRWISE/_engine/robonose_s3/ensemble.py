"""Score fusion for RoboNose comparison on a common ordered sample gallery."""

import numpy as np


MEMBERS = ("v3", "v4", "features36")
EQUAL = (1 / 3, 1 / 3, 1 / 3)
ATOL = 1e-7
RTOL = 1e-6


def tied(a, b):
    return abs(a - b) <= ATOL + RTOL * np.maximum(abs(a), abs(b))


def midranks(scores):
    order = np.argsort(-scores, kind="stable")
    ranks = np.empty(len(scores), dtype=float)
    start = 0
    while start < len(order):
        end = start + 1
        best = scores[order[start]]
        while end < len(order) and tied(best, scores[order[end]]):
            end += 1
        ranks[order[start:end]] = (start + 1 + end) / 2
        start = end
    return ranks


def normalize(scores, method, calibration=None):
    if method in ("fixed_zscore", "fixed_minmax"):
        center, scale = (np.asarray(value, dtype=float) for value in calibration)
        if (center.shape != (len(MEMBERS),) or scale.shape != center.shape or
                not np.isfinite([center, scale]).all() or (scale <= ATOL).any()):
            raise ValueError("Invalid score calibration.")
        return (scores - center) / scale

    lo, hi = scores.min(axis=0), scores.max(axis=0)
    if method == "gallery_minmax":
        center, scale = lo, hi - lo
    elif method == "gallery_zscore":
        center, scale = scores.mean(axis=0), scores.std(axis=0)
    else:
        raise ValueError(f"Unknown score normalization: {method}")
    return np.divide(scores - center, scale, out=np.zeros_like(scores), where=~tied(lo, hi) & (scale > ATOL))


def fuse(scores, method, *, weights=EQUAL, k=60, calibration=None):
    """Return fused scores, a unique winning row if available, and tie status."""
    scores = np.asarray(scores, dtype=float)
    weights = np.asarray(weights, dtype=float)
    if scores.ndim != 2 or scores.shape[1] != len(MEMBERS) or not len(scores) or not np.isfinite(scores).all():
        raise ValueError("Expected a nonempty common gallery with three finite score columns.")
    if weights.shape != (len(MEMBERS),) or not np.isfinite(weights).all() or (
        (weights < 0).any() or not np.isclose(weights.sum(), 1)
    ):
        raise ValueError("Expected three nonnegative weights summing to one.")

    if method == "vote":
        top = tied(scores, scores.max(axis=0))
        result = (top & (top.sum(axis=0) == 1)).sum(axis=1) / len(MEMBERS)
        if len(scores) == 1:
            return result, [], "INSUFFICIENT_COMPETITION"
        winners = np.flatnonzero(result >= 2 / 3).tolist()
        return result, winners, "CONSENSUS" if winners else "NO_CONSENSUS"
    if method in ("rrf", "borda"):
        ranks = np.column_stack([midranks(column) for column in scores.T])
        if method == "rrf":
            if k <= 0 or not np.isfinite(k):
                raise ValueError("RRF k must be positive and finite.")
            result = (1 / (k + ranks)) @ weights
        else:
            result = ((len(scores) - ranks) / max(1, len(scores) - 1)) @ weights
    else:
        if method.startswith("fixed_") and calibration is None:
            raise ValueError(f"{method} requires a frozen calibration.")
        result = normalize(scores, method, calibration) @ weights
    winners = np.flatnonzero(tied(result, result.max())).tolist()
    if len(scores) == 1:
        return result, [], "INSUFFICIENT_COMPETITION"
    return result, winners, "RANKED" if len(winners) == 1 else "TIED"
