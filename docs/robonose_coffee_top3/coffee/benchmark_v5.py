"""Compare window peaks, V4 and fusion on grouped development splits."""

import argparse
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from .benchmark import FOLDER, MANIFEST, POSITIVE, PROFILE, ROOT, digest, dump, fit, load_entries
from .benchmark_v2 import apply_guard, counts
from .predict import model_logit
from .predict_v4 import measure as measure_v4
from .predict_v5 import CHANNELS, SCHEMA, WINDOWS, measure


class Archive:
    def __init__(self, entries):
        self.entries = entries
        self.groups = np.array([e["group"] for e in entries])
        self.labels = np.isin(self.groups, tuple(POSITIVE))
        self.axes = {"day": np.array([e["day"] for e in entries]),
                     "session": np.array([e["session"] for e in entries])}
        peaks, evidence = zip(*(measure(e["rows"]) for e in entries))
        self.evidence = np.array([min(x.values()) for x in evidence])
        self.panels = {"v4": np.array([measure_v4(e["rows"])[0] for e in entries]), "v5": np.array(peaks)}

    @lru_cache(maxsize=None)
    def train(self, axis, excluded=()):
        use = ~np.isin(self.axes[axis], excluded)
        return {name: fit(matrix[use], self.labels[use]) for name, matrix in self.panels.items()}

    def score(self, axis, excluded, mask):
        models = self.train(axis, excluded)
        return {name: np.array([model_logit(vector, models[name]) for vector in matrix[mask]])
                for name, matrix in self.panels.items()}

    def grouped(self, axis, guard):
        key = self.axes[axis]
        outputs = {name: np.empty(len(key)) for name in self.panels}
        for group in sorted(set(key)):
            mask = key == group
            for name, score in self.score(axis, (group,), mask).items():
                outputs[name][mask] = score
        v4, v5 = outputs["v4"], outputs["v5"]
        binary = {"v4": v4 > 0, "v5": v5 > 0, "mean": (v4 + v5) > 0, "either": (v4 > 0) | (v5 > 0)}
        review = apply_guard(v5, self.evidence, guard)
        return {"metrics": {**{name: counts(self.groups, values.astype(int)) for name, values in binary.items()},
                            "v5_review": counts(self.groups, review)},
                "trials": {e["uuid"]: {"group": e["group"], "v4_logit": float(a), "v5_logit": float(b),
                                        "v5_review_decision": int(result)} for e, a, b, result in
                           zip(self.entries, v4, v5, review, strict=True)}}

    def stress(self):
        days = self.axes["day"]
        results = {}
        for pair in combinations(sorted(set(days[self.labels])), 2):
            mask = np.isin(days, pair)
            results["+".join(pair)] = {name: counts(self.groups[mask], (score > 0).astype(int)) for name, score in
                                      self.score("day", pair, mask).items()}
        return results


def historical(entries, artifact):
    trials = {}
    for entry in entries:
        vector, evidence = measure(entry["rows"])
        score = model_logit(vector, artifact)
        review = apply_guard(np.array([score]), np.array([min(evidence.values())]), artifact["guard_min_snr"])[0]
        trials[entry["uuid"]] = {"group": entry["group"], "logit": score, "decision": int(review)}
    groups = np.array([x["group"] for x in trials.values()])
    return {"binary": counts(groups, np.array([x["logit"] > 0 for x in trials.values()], int)),
            "review": counts(groups, np.array([x["decision"] for x in trials.values()])), "trials": trials}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    entries = load_entries(args.data_root.resolve())
    archive = Archive([e for e in entries if e["cohort"] == "archive"])
    sha = digest(MANIFEST)
    v4 = json.loads((FOLDER / "fixed_model_v4.json").read_text(encoding="utf-8"))
    if v4["manifest_sha256"] != sha:
        raise ValueError("Expected the same development manifest as V4")
    artifact = {"schema": SCHEMA, "version": "coffee-fixed-v5", **PROFILE, "threshold": 0.,
                "channels": CHANNELS, "exposure_windows": WINDOWS, "guard_min_snr": v4["guard_min_snr"],
                "manifest_sha256": sha, "training_count": len(archive.entries), **archive.train("day")["v5"]}
    report = {"manifest_sha256": sha, "guard_min_snr": artifact["guard_min_snr"],
              **{axis: archive.grouped(axis, artifact["guard_min_snr"]) for axis in archive.axes},
              "stress_binary": archive.stress(),
              "nov07": historical([e for e in entries if e["cohort"] == "nov07"], artifact)}
    dump(FOLDER / "fixed_model_v5.json", artifact)
    dump(FOLDER / "benchmark_v5_results.json", report)
    for key in archive.axes:
        print(key, report[key]["metrics"])
    print("nov07", report["nov07"]["review"])


if __name__ == "__main__":
    main()
