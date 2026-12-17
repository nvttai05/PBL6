"""Reproduce V6 temporal fusion, grouped selection, metrics and trial diagnostics."""

import argparse
import csv
from dataclasses import asdict
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from .benchmark import FOLDER, MANIFEST, POSITIVE, PROFILE, ROOT, digest, dump, fit, load_entries
from .features import diagnostics
from .features_v6 import GAS, WINDOWS, agreement, agreement_scale, direction, measure, required_channels, vector
from .predict import model_logit, read_trial, validate_trial
from .predict_v2 import decide
from .predict_v4 import measure as measure_v4
from .predict_v5 import measure as measure_v5


OUT = FOLDER / "experiments/v6"
FULL = tuple(GAS)
V6A = {"peaks": FULL, "contrast": "window"}
V6B = {**V6A, "a2_abs": True}
ABLATION_SENSORS = (FULL, ("A0", "A2", "A3", "BME"), ("A0", "A1", "A3", "BME"),
                    ("A0", "A1", "A2", "BME"), ("A0", "A1", "A2", "A3"),
                    ("A1", "A2", "A3", "BME"), ("A2", "A3", "BME"), ("A3", "BME"), ("BME",))
CONFIGS = {"V6A": V6A, "V6B": V6B, "V6C": {**V6B, "peaks": ABLATION_SENSORS[1]},
           "V6D": {**V6A, "persistent_peaks": ("A3", "BME")}, "V6E": {**V6A, "lag": 1},
           "phase_contrast": {**V6A, "contrast": "phase"},
           "plus_agreement": {**V6A, "agreement": True}, "plus_persistence": {**V6A, "persistence": True},
           "minus_peak": {**V6B, "peaks": ()}, "minus_agreement_window": {**V6A, "contrast": None},
           "fixed_middle_window": {**V6A, "fixed_window": 2},
           "minus_A3_contrast": {**V6A, "contrast_columns": (1,)},
           "minus_BME_contrast": {**V6A, "contrast_columns": (0,)},
           "two_way_A2_only": {"peaks": FULL, "a2_abs": True}}
for index, channels in enumerate(ABLATION_SENSORS):
    CONFIGS[f"S{index}"] = {"peaks": channels, "contrast": "window" if {"A0", "A3", "BME"} <= set(channels) else None,
                            "a2_abs": "A2" in channels}
BASELINES = ("V4", "V5")
CANDIDATES = ("V5", "V6A", "V6B", "V6C", "V6D", "V6E", "phase_contrast", "plus_agreement", "plus_persistence")


def weak(sample):
    return sample["A3"].response < 2. or -sample["BME"].response < 3.


def metrics(trials, field="binary"):
    positive = [r for r in trials if r["group"] in POSITIVE]
    negative = [r for r in trials if r["group"] in ("air", "person_proxy")]
    labeled = positive + negative
    tp = sum(r[field] == "COFFEE" for r in positive)
    tn = sum(r[field] == "NO_COFFEE" for r in negative)
    fp = sum(r[field] == "COFFEE" for r in negative)
    fp_air = sum(r[field] == "COFFEE" and r["group"] == "air" for r in negative)
    fn = sum(r[field] == "NO_COFFEE" for r in positive)
    recall, specificity = tp / len(positive) if positive else None, tn / len(negative) if negative else None
    precision = tp / (tp + fp) if tp + fp else None
    auc = ap = None
    if positive and negative and all(r["logit"] is not None for r in labeled):
        auc = sum((a["logit"] > b["logit"]) + .5 * (a["logit"] == b["logit"])
                  for a in positive for b in negative) / (len(positive) * len(negative))
        targets = {}
        for r in labeled:
            pair = targets.setdefault(r["logit"], [0, 0])
            pair[0] += r["group"] in POSITIVE
            pair[1] += 1
        hits = seen = ap = 0
        for score in sorted(targets, reverse=True):
            new, total = targets[score]
            hits += new
            seen += total
            ap += (new / len(positive)) * (hits / seen)
    return {"n": len(trials), "positive": len(positive), "negative": len(negative),
            "tp": tp, "tn": tn, "fp": fp, "fn": fn, "fp_air": fp_air, "fp_proxy": fp - fp_air,
            "uncertain": sum(r[field] == "UNCERTAIN" for r in trials),
            "unavailable": sum(r[field] == "UNAVAILABLE" for r in trials),
            "coverage": sum(r[field] in ("COFFEE", "NO_COFFEE") for r in trials) / len(trials) if trials else None,
            "accuracy": (tp + tn) / len(labeled) if labeled else None,
            "balanced_accuracy": (recall + specificity) / 2 if positive and negative else None,
            "precision": precision, "recall": recall, "specificity": specificity,
            "f1": 2 * tp / (len(positive) + tp + fp) if len(positive) + tp + fp else None,
            "roc_auc": auc, "pr_average_precision": ap,
            "fpr": fp / len(negative) if negative else None}


def sections(rows):
    subsets = {name: [row for row in rows if row["group"] == name]
               for name in ("coffee", "person_coffee", "air", "person_proxy", "ambient", "unknown")}
    subsets.update({name: [r for r in rows if r["group"] in POSITIVE and r["weak"] == (name == "weak")]
                    for name in ("weak", "strong")})
    return {mode: {"all": metrics(rows, mode), **{g: metrics(samples, mode) for g, samples in subsets.items()}}
            for mode in ("binary", "review")}


class Study:
    def __init__(self, entries):
        self.entries = entries
        self.train_indices = tuple(i for i, row in enumerate(entries) if row["cohort"] == "archive")
        self.signals = [measure(row["rows"]) for row in entries]
        self.baselines = {"V4": [measure_v4(row["rows"])[0] for row in entries],
                          "V5": [measure_v5(row["rows"])[0] for row in entries]}

    @lru_cache(maxsize=None)
    def train(self, name, train):
        config = CONFIGS.get(name)
        scale = agreement_scale([self.signals[i] for i in train]) if config else {}
        features = [vector(self.signals[i], config, scale) if config else self.baselines[name][i] for i in train]
        return {"config": config, "agreement_scale": scale, "threshold": 0., **fit(np.array(features),
                    np.array([self.entries[i]["group"] in POSITIVE for i in train]))}

    def score(self, name, train, test):
        model = self.train(name, train)
        config, scale = model["config"], model["agreement_scale"]
        rows = []
        for i in test:
            sample, entry = self.signals[i], self.entries[i]
            required = required_channels(config) if config else tuple(GAS)
            features = vector(sample, config, scale) if config else self.baselines[name][i]
            score = model_logit(features, model)
            evidence = {k: max(0., direction(k) * sample[k].response / sample[k].noise)
                        for k in ("A0", "BME") if k in required}
            guard = 6. if len(evidence) == 2 else None
            status, outcome = decide(score, 0., guard, evidence)
            status = "UNCERTAIN" if status == "UNCERTAIN" else "COFFEE" if outcome else "NO_COFFEE"
            row = {k: entry[k] for k in ("uuid", "group", "day", "session", "cohort")}
            row.update(configuration=name, logit=score, threshold=0., weak=weak(sample), features=features,
                       binary="COFFEE" if score > 0 else "NO_COFFEE", review=status)
            if config and (config.get("contrast") == "window" or config.get("agreement") or config.get("persistence")):
                q, a3_window, bme_window, sustained = agreement(sample, scale, config.get("lag", 0))
                row["agreement"] = {"q": q, "a3_window": a3_window + 1, "bme_window": bme_window + 1,
                                    "adjacent_strength": sustained}
            rows.append(row)
        return model, rows

    def folds(self, axis, use):
        for key in sorted({self.entries[i][axis] for i in use}):
            yield key, tuple(i for i in use if self.entries[i][axis] != key), tuple(
                i for i in use if self.entries[i][axis] == key)

    @lru_cache(maxsize=None)
    def select(self, train):
        validators = tuple(self.folds("day", train))
        reports = {}
        for name in CANDIDATES:
            rows = [r for _, inner, test in validators for r in self.score(name, inner, test)[1]]
            reports[name] = metrics(rows)
        budget = reports["V5"]["fp_proxy"]

        def rank(name):
            report = reports[name]
            return (report["fp_air"] == 0 and report["fp_proxy"] <= budget, report["tp"],
                    -report["fp_air"], -report["fp_proxy"], name == "V5")

        return max(CANDIDATES, key=rank), reports

    def grouped(self, name, axis):
        folds, trials = {}, []
        for key, train, test in self.folds(axis, self.train_indices):
            chosen, selection = self.select(train) if name == "V6F" else (name, None)
            model, rows = self.score(chosen, train, test)
            folds[key] = {"configuration": chosen, "model": model, "inner_selection": selection,
                          "metrics": sections(rows), "trials": rows}
            trials.extend(rows)
        return {"metrics": sections(trials), "folds": folds}

    def stress(self):
        days = sorted({self.entries[i]["day"] for i in self.train_indices if self.entries[i]["group"] in POSITIVE})
        result = {}
        for pair in combinations(days, 2):
            mask = tuple(i for i in self.train_indices if self.entries[i]["day"] in pair)
            train = tuple(i for i in self.train_indices if i not in mask)
            result["+".join(pair)] = {name: sections(self.score(name, train, mask)[1])
                                     for name in (*BASELINES, *CONFIGS)}
        return result


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ("uuid",))
        writer.writeheader()
        writer.writerows(rows)


def audit(data_root, name, model):
    counts = {"eligible": 0, "available": 0, "duplicates": 0}
    failures, seen_ids, seen_hashes = [], set(), set()
    for meta in sorted(data_root.rglob("metadata.json")):
        info = json.loads(meta.read_text(encoding="utf-8-sig"))
        if info.get("mode") != "HARDWARE" or info.get("status") != "COMPLETE" or not info.get("export_finalized"):
            continue
        uuid = info.get("trial_id")
        if not uuid:
            continue
        raw = meta.with_name("raw.csv")
        try:
            if uuid in seen_ids:
                counts["duplicates"] += 1
                continue
            sha = digest(raw)
            if sha in seen_hashes:
                counts["duplicates"] += 1
                continue
            seen_ids.add(uuid)
            seen_hashes.add(sha)
            counts["eligible"] += 1
            rows = read_trial(raw)
            if validate_trial(rows, PROFILE) != uuid:
                raise ValueError("Metadata and raw UUID differ")
            config = model["config"]
            feature = (vector(measure(rows, required_channels(config)), config, model["agreement_scale"])
                       if config else (measure_v5 if name == "V5" else measure_v4)(rows)[0])
            model_logit(feature, model)
            counts["available"] += 1
        except (OSError, ValueError, TypeError, KeyError, ArithmeticError, csv.Error) as error:
            if uuid not in seen_ids:
                seen_ids.add(uuid)
                counts["eligible"] += 1
            failures.append({"uuid": uuid, "reason": str(error)})
    return {**counts, "failures": failures}


def summarize_csv(result, path, names):
    rows = [{"configuration": name, "axis": axis, "mode": mode, **entry["all"]}
            for name in names for axis, report in result[name].items() for mode, entry in report["metrics"].items()]
    write_csv(path, rows)


def matched_false_positives(evaluation):
    """Compare pooled ranks at V4/V5 budgets for diagnosis only."""
    result = {}
    for axis in ("day", "session"):
        result[axis] = {}
        for reference in BASELINES:
            budget = evaluation[reference][axis]["metrics"]["binary"]["all"]["fp_proxy"]
            profiles = {}
            for name in evaluation:
                trials = [r for fold in evaluation[name][axis]["folds"].values() for r in fold["trials"]]
                best = None
                for threshold in sorted({r["logit"] for r in trials} | {0.}):
                    changed = [{**r, "binary": "COFFEE" if r["logit"] > threshold else "NO_COFFEE"} for r in trials]
                    positive_calls = [r for r in changed if r["binary"] == "COFFEE"]
                    fp_proxy = sum(r["group"] == "person_proxy" for r in positive_calls)
                    if fp_proxy <= budget and not any(r["group"] == "air" for r in positive_calls):
                        item = (sum(r["group"] in POSITIVE for r in positive_calls), -fp_proxy, -abs(threshold))
                        if best is None or item > best[0]:
                            best = item, threshold, changed
                profiles[name] = {"threshold": best[1], **metrics(best[2])}
            result[axis][reference] = {"proxy_budget": budget, "diagnostic_only": True, "profiles": profiles}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    root = args.data_root.resolve()
    entries = load_entries(root)
    study = Study(entries)
    names = (*BASELINES, *CONFIGS, "V6F")
    evaluation = {name: {axis: study.grouped(name, axis) for axis in ("day", "session")} for name in names}
    selected, deployment_selection = study.select(study.train_indices)
    historical_idx = tuple(i for i, e in enumerate(entries) if e["cohort"] == "nov07")
    historical = {name: study.score(selected if name == "V6F" else name, study.train_indices, historical_idx)[1]
                  for name in names}
    chosen_model = study.train(selected, study.train_indices)
    OUT.mkdir(parents=True, exist_ok=True)
    result = {"manifest_sha256": digest(MANIFEST), "nested_final_configuration": selected,
              "deployment_calibration": deployment_selection, "configs": CONFIGS, "archive": evaluation,
              "stress_binary": study.stress(), "nov07": {k: {"metrics": sections(v), "trials": v} for k, v in historical.items()},
              "inventory_audit": audit(root, selected, chosen_model),
              "matched_false_positives": matched_false_positives(evaluation)}
    local = []
    for item, sample in zip(entries, study.signals, strict=True):
        metadata = json.loads((root / item["raw"]).with_name("metadata.json").read_text(encoding="utf-8-sig"))
        local.append({**{k: item[k] for k in ("uuid", "raw", "raw_sha256", "day", "session", "group", "cohort", "started_at")},
                      "sample_name": metadata.get("name"), "label_source": {"person_proxy": "name proxy only",
                       "air": "named air control", "coffee": "coffee indicated by name", "person_coffee": "coffee indicated by name"}.get(
                           item["group"], "no binary label"), "weak": weak(sample),
                      "gas": {key: {**asdict(signal), "peak_window": 1 + max(range(len(WINDOWS)),
                                                       key=lambda i: direction(key) * signal.windows[i]),
                                    "signed_peak": max(direction(key) * v for v in signal.windows)} for key, signal in sample.items()},
                      "diagnostics": diagnostics(item["rows"])})
    result["signals"] = {item["uuid"]: item for item in local}
    dump(OUT / "04_DETAILED_RESULTS.json", result)
    dump(OUT / "11_DATA_MANIFEST.json", {"source_manifest_sha256": digest(MANIFEST), "trials": [
        {k: v for k, v in row.items() if k not in ("gas", "diagnostics", "weak")} for row in local]})
    if selected in CONFIGS:
        dump(OUT / "fixed_model_v6.json", {"schema": "robonose.coffee.fixed.v6", "version": f"coffee-fixed-{selected.lower()}",
             "configuration": selected, **PROFILE, "manifest_sha256": digest(MANIFEST),
             "training_count": len(study.train_indices), "guard_min_snr": 6., "windows": WINDOWS, **chosen_model})
    summarize_csv(evaluation, OUT / "03_BENCHMARK_RESULTS.csv", names)
    summarize_csv(evaluation, OUT / "05_SENSOR_ABLATION.csv", [f"S{i}" for i in range(9)])
    summarize_csv(evaluation, OUT / "06_FEATURE_ABLATION.csv", [key for key in CONFIGS if not key.startswith("S")])
    print("Final inner selection:", selected, "coverage audit:", result["inventory_audit"])
    for name in names:
        print(name, [(r["tp"], r["fp_proxy"], r["fp_air"]) for r in (
            evaluation[name]["day"]["metrics"]["binary"]["all"],
            evaluation[name]["session"]["metrics"]["binary"]["all"], sections(historical[name])["binary"]["all"])])


if __name__ == "__main__":
    main()
