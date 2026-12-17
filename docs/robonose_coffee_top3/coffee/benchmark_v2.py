"""Evaluate and freeze V2 on the locked archive, with a weak-response guard."""

import argparse
from functools import lru_cache
from pathlib import Path

import numpy as np

from .benchmark import CONFIGS, FOLDER, MANIFEST, POSITIVE, PROFILE, ROOT, digest, dump, fit, load_entries, vectors
from .predict import model_logit
from .predict_v2 import SCHEMA, decide, directional_snr


GUARD_LEVELS = (2., 4., 6., 8., 10., 12.)
MIN_INNER_COVERAGE = .85
V2_FEATURES = "minus_A1"


def counts(groups, values):
    positive = np.isin(groups, tuple(POSITIVE))
    known = positive | np.isin(groups, ("air", "person_proxy"))
    yes, no, review = (values == code for code in (1, 0, -1))
    def num(mask):
        return int(mask.sum())

    return {"n": len(values), "tp": num(yes & positive), "fn": num(no & positive),
            "fp_air": num(yes & (groups == "air")), "fp_proxy": num(yes & (groups == "person_proxy")),
            "tn": num(no & known & ~positive), "uncertain_positive": num(review & positive),
            "uncertain_negative": num(review & known & ~positive), "uncertain_unlabeled": num(review & ~known),
            "coverage": num(yes | no) / len(values)}


def apply_guard(scores, evidence, level):
    values = (scores > 0).astype(int)
    if level is not None:
        values[(scores <= 0) & (evidence >= level)] = -1
    return values


def choose_guard(scores, evidence, groups):
    def rank(level):
        result = counts(groups, apply_guard(scores, evidence, level))
        if result["coverage"] < MIN_INNER_COVERAGE:
            return -1, 0., 0.
        return result["uncertain_positive"], result["coverage"], float("inf") if level is None else level

    return max((*GUARD_LEVELS, None), key=rank)


class Archive:
    def __init__(self, entries):
        self.entries = entries
        self.groups = np.array([x["group"] for x in entries])
        self.labels = np.isin(self.groups, tuple(POSITIVE))
        self.days = np.array([x["day"] for x in entries])
        self.sessions = np.array([x["session"] for x in entries])
        self.features = {name: checked_vectors(entries, name) for name in ("M1", V2_FEATURES)}
        self.evidence = np.array([min(directional_snr(x["rows"]).values()) for x in entries])

    @lru_cache(maxsize=None)
    def train(self, name, days=(), sessions=()):
        active = ~np.isin(self.days, days) & ~np.isin(self.sessions, sessions)
        return fit(self.features[name][active], self.labels[active])

    @lru_cache(maxsize=None)
    def scores(self, name, days=(), sessions=()):
        model = self.train(name, days, sessions)
        return np.array([model_logit(vector, model) for vector in self.features[name]])

    def calibrate(self, days=(), sessions=()):
        active = ~np.isin(self.days, days) & ~np.isin(self.sessions, sessions)
        predictions = np.full(len(active), np.nan)
        for day in sorted(set(self.days[active])):
            holdout = active & (self.days == day)
            scores = self.scores(V2_FEATURES, tuple(sorted((*days, day))), sessions)
            predictions[holdout] = scores[holdout]
        return choose_guard(predictions[active], self.evidence[active], self.groups[active])

    def evaluate(self, by):
        axis = self.days if by == "day" else self.sessions
        v1_score = np.full(len(axis), np.nan)
        v2_score = v1_score.copy()
        guarded = np.zeros(len(axis), dtype=int)
        folds = {}
        for group in sorted(set(axis)):
            mask = axis == group
            days, sessions = ((group,), ()) if by == "day" else ((), (group,))
            level = self.calibrate(days, sessions)
            v1_score[mask] = self.scores("M1", days, sessions)[mask]
            v2_score[mask] = self.scores(V2_FEATURES, days, sessions)[mask]
            guarded[mask] = apply_guard(v2_score[mask], self.evidence[mask], level)
            folds[group] = {"guard_min_snr": level, "scores": counts(self.groups[mask], guarded[mask])}
        return {"v1": counts(self.groups, apply_guard(v1_score, self.evidence, None)),
                "v2_binary": counts(self.groups, apply_guard(v2_score, self.evidence, None)),
                "v2_nested_guard": counts(self.groups, guarded), "folds": folds,
                "trials": {entry["uuid"]: {"group": entry["group"], "v1_logit": float(a), "v2_logit": float(b),
                                          "guard_evidence": float(evidence), "v2_decision": int(verdict)}
                           for entry, a, b, evidence, verdict in
                           zip(self.entries, v1_score, v2_score, self.evidence, guarded, strict=True)}}


def checked_vectors(entries, key):
    available, matrix, _ = vectors(entries, key)
    if not available.all():
        raise ValueError(f"The locked comparison requires full sensor coverage for {key}")
    return matrix


def evaluate_historical(entries, v1_model, v2_model):
    groups = np.array([x["group"] for x in entries])
    v1 = np.array([model_logit(vector, v1_model) for vector in checked_vectors(entries, "M1")])
    v2 = np.array([model_logit(vector, v2_model) for vector in checked_vectors(entries, V2_FEATURES)])
    evidence = [directional_snr(entry["rows"]) for entry in entries]
    minima = np.array([min(snr.values()) for snr in evidence])
    level = v2_model["guard_min_snr"]
    decisions = [decide(float(score), v2_model["threshold"], level, snr)
                 for score, snr in zip(v2, evidence, strict=True)]
    return {"v1": counts(groups, apply_guard(v1, minima, None)),
            "v2_binary": counts(groups, apply_guard(v2, minima, None)),
            "v2_fixed_guard": counts(groups, apply_guard(v2, minima, level)),
            "trials": {entry["uuid"]: {"group": entry["group"], "v1_logit": float(a), "v2_logit": float(b),
                                       "directional_snr": snr, "status": status, "has_coffee": verdict}
                       for entry, a, b, snr, (status, verdict) in zip(entries, v1, v2, evidence, decisions, strict=True)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path, default=FOLDER)
    args = parser.parse_args()
    entries = load_entries(args.data_root.resolve())
    archive = Archive([entry for entry in entries if entry["cohort"] == "archive"])
    model = {"schema": SCHEMA, "version": "coffee-fixed-v2", **PROFILE, "threshold": 0.,
             "channels": list(CONFIGS[V2_FEATURES][0]), "guard_min_snr": archive.calibrate(),
             "manifest_sha256": digest(MANIFEST), "training_count": len(archive.entries),
             **archive.train(V2_FEATURES)}
    results = {"manifest_sha256": digest(MANIFEST), "guard_grid": list(GUARD_LEVELS),
               "min_inner_coverage": MIN_INNER_COVERAGE, "guard_min_snr": model["guard_min_snr"],
               "day": archive.evaluate("day"), "session": archive.evaluate("session"),
               "nov07": evaluate_historical([entry for entry in entries if entry["cohort"] == "nov07"],
                                             archive.train("M1"), model)}
    args.output.mkdir(parents=True, exist_ok=True)
    dump(args.output / "fixed_model_v2.json", model)
    dump(args.output / "benchmark_v2_results.json", results)
    for name in ("day", "session", "nov07"):
        print(name, {key: val for key, val in results[name].items() if key.startswith("v")})


if __name__ == "__main__":
    main()
