"""Benchmark V4, feature ablations and a two-positive-day stress test."""

import argparse
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from .benchmark import FOLDER, MANIFEST, POSITIVE, PROFILE, ROOT, digest, dump, fit, load_entries
from .benchmark_v2 import apply_guard, choose_guard, counts
from .predict import model_logit
from .predict_v4 import SCHEMA, measure


COLUMNS = {"v3_binary": tuple(range(14)), "a3_only": (*range(14), 14),
           "bme_only": (*range(14), 15), "v4": tuple(range(16))}


class Archive:
    def __init__(self, entries):
        self.entries = entries
        self.groups = np.array([x["group"] for x in entries])
        self.labels = np.isin(self.groups, tuple(POSITIVE))
        self.days = np.array([x["day"] for x in entries])
        self.sessions = np.array([x["session"] for x in entries])
        vectors, evidence = zip(*(measure(x["rows"]) for x in entries))
        self.vectors = np.array(vectors)
        self.evidence = np.array([min(x["a0_snr"], x["bme_snr"]) for x in evidence])

    @lru_cache(maxsize=None)
    def train(self, name, days=(), sessions=()):
        train = ~np.isin(self.days, days) & ~np.isin(self.sessions, sessions)
        return fit(self.vectors[train][:, COLUMNS[name]], self.labels[train])

    @lru_cache(maxsize=None)
    def scores(self, name, days=(), sessions=()):
        model = self.train(name, days, sessions)
        return np.array([model_logit(x, model) for x in self.vectors[:, COLUMNS[name]]])

    def calibrate(self, name, days=(), sessions=()):
        use = ~np.isin(self.days, days) & ~np.isin(self.sessions, sessions)
        inner = np.full(len(use), np.nan)
        for day in sorted(set(self.days[use])):
            test = use & (self.days == day)
            inner[test] = self.scores(name, tuple(sorted((*days, day))), sessions)[test]
        return choose_guard(inner[use], self.evidence[use], self.groups[use])

    def evaluate(self, name, axis):
        keys = self.days if axis == "day" else self.sessions
        logit = np.full(len(keys), np.nan)
        verdict = np.full(len(keys), -1)
        folds = {}
        for key in sorted(set(keys)):
            days, sessions = ((key,), ()) if axis == "day" else ((), (key,))
            mask = keys == key
            level = self.calibrate(name, days, sessions)
            logit[mask] = self.scores(name, days, sessions)[mask]
            verdict[mask] = apply_guard(logit[mask], self.evidence[mask], level)
            folds[key] = {"guard_min_snr": level, "metrics": counts(self.groups[mask], verdict[mask])}
        return {"binary": counts(self.groups, apply_guard(logit, self.evidence, None)),
                "guard": counts(self.groups, verdict), "folds": folds,
                "trials": {item["uuid"]: {"group": item["group"], "logit": float(score), "decision": int(outcome)}
                           for item, score, outcome in zip(self.entries, logit, verdict, strict=True)}}

    def stress(self):
        report = {}
        for pair in combinations(sorted(set(self.days[self.labels])), 2):
            mask = np.isin(self.days, pair)
            report["+".join(pair)] = {name: counts(self.groups[mask],
                 apply_guard(self.scores(name, pair)[mask], self.evidence[mask], None)) for name in COLUMNS}
        return report


def historical(entries, model):
    rows = {}
    for item in entries:
        vector, evidence = measure(item["rows"])
        logit = model_logit(vector, model)
        inputs = np.array([min(evidence["a0_snr"], evidence["bme_snr"])])
        outcome = apply_guard(np.array([logit]), inputs, model["guard_min_snr"])[0]
        rows[item["uuid"]] = {"group": item["group"], "logit": logit, "decision": int(outcome)}
    groups = np.array([item["group"] for item in rows.values()])
    return {"guard": counts(groups, np.array([item["decision"] for item in rows.values()])), "trials": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path, default=FOLDER)
    args = parser.parse_args()
    entries = load_entries(args.data_root.resolve())
    archive = Archive([x for x in entries if x["cohort"] == "archive"])
    sha = digest(MANIFEST)
    v2 = json.loads((FOLDER / "benchmark_v2_results.json").read_text(encoding="utf-8"))
    v3 = json.loads((FOLDER / "benchmark_v3_results.json").read_text(encoding="utf-8"))
    if any(old["manifest_sha256"] != sha for old in (v2, v3)):
        raise ValueError("Expected identical manifests for V2–V4")
    model = {"schema": SCHEMA, "version": "coffee-fixed-v4", **PROFILE, "threshold": 0.,
             "manifest_sha256": sha, "training_count": len(archive.entries),
             "guard_min_snr": archive.calibrate("v4"), **archive.train("v4")}
    report = {"manifest_sha256": sha, "columns": COLUMNS, "guard_min_snr": model["guard_min_snr"],
              "archive": {name: {axis: archive.evaluate(name, axis) for axis in ("day", "session")} for name in COLUMNS},
              "stress_binary": archive.stress(),
              "nov07": historical([x for x in entries if x["cohort"] == "nov07"], model)}
    for axis in ("day", "session"):
        report["archive"]["v4"][axis]["v2_guard"] = v2[axis]["v2_nested_guard"]
        report["archive"]["v4"][axis]["v3_guard"] = v3[axis]["v3"]
    args.output.mkdir(parents=True, exist_ok=True)
    dump(args.output / "fixed_model_v4.json", model)
    dump(args.output / "benchmark_v4_results.json", report)
    for axis in ("day", "session"):
        print(axis, {key: value for key, value in report["archive"]["v4"][axis].items() if key.endswith("guard") or key == "binary"})
    print("nov07", report["nov07"]["guard"])


if __name__ == "__main__":
    main()
