"""Reproduce coffee experiments and export a fixed model from locked development trials."""

import argparse
from collections import defaultdict
from functools import lru_cache
import hashlib
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from .features import CORE, EXTRAS, climate_vector, diagnostics, feature_vector, shape, trace
from .predict import MODEL_SCHEMA, model_logit, read_trial, validate_trial


FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parent
MANIFEST = FOLDER / "manifest.json"
PROFILE = {"profile_id": "s3_bringup_300_100_t2h2p4.v1", "pump_pwm_pct": 80}
CONFIGS = {"M0": (CORE[:-1], (), False), "M1": (CORE, (), False),
           **{key: (CORE, (value,), False) for key, value in EXTRAS.items()},
           "M7": (CORE, (), True),
           **{f"minus_{key}": (tuple(c for c in CORE if c != key), (), False) for key in CORE},
           "A3+BME": (("A3", "BME"), (), False), "A2+BME": (("A2", "BME"), (), False),
           "BME": (("BME",), (), False)}
M8_OPTIONS = ("M1", *tuple(f"M{i}" for i in range(2, 8)),
              *(f"{a}+{b}" for a, b in combinations(tuple(f"M{i}" for i in range(2, 8)), 2)))
for option in M8_OPTIONS:
    if "+" in option:
        parts = option.split("+")
        CONFIGS[option] = (CORE, tuple(EXTRAS[m] for m in parts if m in EXTRAS), "M7" in parts)
TESTED = ("M0", "M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8",
          "minus_A1", "minus_A2", "minus_A3", "minus_BME", "A3+BME", "A2+BME", "BME")
POSITIVE = {"coffee", "person_coffee"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_entries(data_root):
    payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
    entries = payload["trials"]
    seen_ids, seen_hashes = set(), set()
    for entry in entries:
        path = (data_root / entry["raw"]).resolve()
        if not path.is_relative_to(data_root) or digest(path) != entry["raw_sha256"]:
            raise ValueError(f"Raw path/hash mismatch for {entry['uuid']}")
        rows = read_trial(path)
        uuid = validate_trial(rows, PROFILE)
        if uuid != entry["uuid"] or uuid in seen_ids or entry["raw_sha256"] in seen_hashes:
            raise ValueError(f"Duplicate or mismatched trial {uuid}")
        metadata = json.loads(path.with_name("metadata.json").read_text(encoding="utf-8-sig"))
        if (metadata.get("trial_id") != uuid or metadata.get("session_id") != entry["session"] or
                metadata.get("started_at") != entry["started_at"] or entry["started_at"][:10] != entry["day"] or
                metadata.get("status") != "COMPLETE" or not metadata.get("export_finalized")):
            raise ValueError(f"Metadata no longer matches the locked manifest for {uuid}")
        seen_ids.add(uuid)
        seen_hashes.add(entry["raw_sha256"])
        entry["rows"] = rows
    return entries


def standardizer(matrix):
    mean, scale = matrix.mean(axis=0), matrix.std(axis=0)
    scale[scale == 0] = 1
    return mean, scale


def fit(matrix, target, calibration=None, controls=None):
    correction = None
    if calibration is not None:
        mean, scale = standardizer(calibration[controls])
        z = (calibration - mean) / scale
        control_x = z[controls]
        control_y = matrix[controls] - matrix[controls].mean(axis=0)
        weights = np.linalg.solve(control_x.T @ control_x + 10 * np.eye(z.shape[1]), control_x.T @ control_y)
        matrix = matrix - z @ weights
        correction = {"mean": mean.tolist(), "scale": scale.tolist(), "weights": weights.T.tolist()}
    mean, scale = standardizer(matrix)
    scaled = np.column_stack((np.ones(len(target)), (matrix - mean) / scale))
    classes = np.bincount(target.astype(int), minlength=2)
    if not all(classes):
        raise ValueError("Training fold has only one class")
    sample_weights = len(target) / (2 * classes[target.astype(int)])
    beta = np.zeros(scaled.shape[1])
    penalty = np.array([0] + [10.] * (len(beta) - 1))
    for _ in range(60):
        p = 1 / (1 + np.exp(-np.clip(scaled @ beta, -50, 50)))
        gradient = scaled.T @ (sample_weights * (p - target)) + penalty * beta
        hessian = scaled.T @ ((sample_weights * p * (1 - p))[:, None] * scaled) + np.diag(penalty)
        delta = np.linalg.solve(hessian, gradient)
        beta -= delta
        if np.linalg.norm(delta) < 1e-10:
            break
    else:
        raise RuntimeError("Logistic solver did not converge")
    return {"mean": mean.tolist(), "scale": scale.tolist(), "weights": beta[1:].tolist(),
            "intercept": float(beta[0]), "climate": correction}


def metrics(target, groups, scores):
    ok = np.isfinite(scores)
    positive = ok & (scores > 0)
    tp = int((positive & target).sum())
    fp = int((positive & ~target).sum())
    tn = int((ok & ~positive & ~target).sum())
    fn = int((ok & ~positive & target).sum())
    recall = tp / int(target.sum()) if target.any() else None
    specificity = tn / int((~target).sum()) if (~target).any() else None
    return {"tp": tp, "fn": fn, "fp": fp, "tn": tn, "precision": tp / (tp + fp) if tp + fp else None,
            "recall": recall, "balanced_accuracy": (recall + specificity) / 2 if recall is not None and
            specificity is not None else None, "coverage": int(ok.sum()) / len(scores),
            "fp_air": int((positive & (groups == "air")).sum()),
            "fp_person_proxy": int((positive & (groups == "person_proxy")).sum())}


def threshold_at_budget(groups, target, scores, reference):
    budgets = metrics(target, groups, reference)
    available = scores[np.isfinite(scores)]
    thresholds = np.unique(np.r_[available, np.nextafter(available.min(), -np.inf), 0.])

    def rank(threshold):
        result = metrics(target, groups, scores - threshold)
        if result["fp_air"] > budgets["fp_air"] or result["fp_person_proxy"] > budgets["fp_person_proxy"]:
            return -1, 0, 0, 0.
        return result["tp"], -result["fp_air"], -result["fp_person_proxy"], -abs(float(threshold))

    threshold = float(max(thresholds, key=rank))
    return threshold, rank(threshold)


def vectors(entries, key):
    channels, extras, climate = CONFIGS[key]
    features, covariates = [], []
    for entry in entries:
        try:
            vector = feature_vector(entry["rows"], channels, extras)
            environment = climate_vector(entry["rows"]) if climate else None
        except (ArithmeticError, KeyError, TypeError, ValueError) as error:
            vector = environment = None
            print(f"Invalid feature input {key} {entry['uuid']}: {error}", flush=True)
        features.append(vector)
        covariates.append(environment)
    available = np.array([x is not None for x in features])
    matrix = np.full((len(entries), len(next(x for x in features if x is not None))), np.nan)
    matrix[available] = [x for x in features if x is not None]
    env = None
    if climate:
        env = np.full((len(entries), 4), np.nan)
        env[available] = [x for x in covariates if x is not None]
    return available, matrix, env


class Evaluation:
    def __init__(self, entries):
        self.entries = entries
        self.targets = np.array([x["group"] in POSITIVE for x in entries])
        self.groups = np.array([x["group"] for x in entries])
        self.day = np.array([x["day"] for x in entries])
        self.session = np.array([x["session"] for x in entries])
        self.vectors = {key: vectors(entries, key) for key in CONFIGS}

    @lru_cache(maxsize=None)
    def model(self, key, excluded_days=(), excluded_sessions=()):
        available, matrix, env = self.vectors[key]
        train = available & ~np.isin(self.day, excluded_days) & ~np.isin(self.session, excluded_sessions)
        controls = ~self.targets[train]
        return fit(matrix[train], self.targets[train], env[train] if env is not None else None, controls)

    @lru_cache(maxsize=None)
    def scores(self, key, excluded_days=(), excluded_sessions=()):
        available, matrix, env = self.vectors[key]
        model = self.model(key, excluded_days, excluded_sessions)
        result = np.full(len(self.entries), np.nan)
        for index in np.flatnonzero(available):
            result[index] = model_logit(matrix[index], model, env[index] if env is not None else None)
        return result

    @lru_cache(maxsize=None)
    def inner_scores(self, key, days=(), sessions=()):
        active = ~np.isin(self.day, days) & ~np.isin(self.session, sessions)
        result = np.full(len(self.entries), np.nan)
        for day in sorted(set(self.day[active])):
            select = active & (self.day == day)
            scores = self.scores(key, tuple(sorted((*days, day))), sessions)
            result[select] = scores[select]
        return result[active], self.targets[active], self.groups[active]

    def select(self, options, days=(), sessions=()):
        reference, target, groups = self.inner_scores("M1", days, sessions)
        zero_budget = metrics(target, groups, reference)
        at_zero, at_threshold = [], []
        for key in options:
            scores, _, _ = self.inner_scores(key, days, sessions)
            result = metrics(target, groups, scores)
            within_budget = (result["fp_air"] <= zero_budget["fp_air"] and
                             result["fp_person_proxy"] <= zero_budget["fp_person_proxy"])
            at_zero.append(((within_budget, result["tp"], -result["fp_air"], -result["fp_person_proxy"]), key))
            threshold, rank = threshold_at_budget(groups, target, scores, reference)
            at_threshold.append((rank, key, threshold))
        zero = max(at_zero, key=lambda item: item[0])
        calibrated = max(at_threshold, key=lambda item: item[0])
        return zero[1], calibrated[1], calibrated[2]

    def holdout(self, options, by):
        axis = self.day if by == "day" else self.session
        zero = np.full(len(axis), np.nan)
        calibrated = zero.copy()
        folds = {}
        for group in sorted(set(axis)):
            days, sessions = ((group,), ()) if by == "day" else ((), (group,))
            plain, chosen, threshold = self.select(options, days, sessions)
            mask = axis == group
            zero[mask] = self.scores(plain, days, sessions)[mask]
            calibrated[mask] = self.scores(chosen, days, sessions)[mask] - threshold
            folds[group] = {"zero_config": plain, "nested_config": chosen, "threshold": threshold,
                            "zero": metrics(self.targets[mask], self.groups[mask], zero[mask]),
                            "nested": metrics(self.targets[mask], self.groups[mask], calibrated[mask])}
        return {"zero": metrics(self.targets, self.groups, zero),
                "nested": metrics(self.targets, self.groups, calibrated), "folds": folds}, zero, calibrated


def dump(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path, default=FOLDER)
    args = parser.parse_args()
    entries = load_entries(args.data_root.resolve())
    archive = [item for item in entries if item["cohort"] == "archive"]
    evaluation = Evaluation(archive)
    reports, per_trial = {}, defaultdict(dict)
    for tag in TESTED:
        reports[tag] = {}
        options = M8_OPTIONS if tag == "M8" else (tag,)
        for axis in ("day", "session"):
            report, zero, nested = evaluation.holdout(options, axis)
            reports[tag][axis] = report
            for entry, raw, calibrated in zip(archive, zero, nested, strict=True):
                per_trial[entry["uuid"]][f"{tag}_{axis}"] = [float(v) if np.isfinite(v) else None
                                                            for v in (raw, calibrated)]
        print(tag, reports[tag]["day"]["zero"], reports[tag]["day"]["nested"], flush=True)

    # Keep M1 as the fixed model unless a single configuration improves day-level
    # recall without raising either error count on days or sessions. The same
    # guard applies with and without separately calibrated thresholds.
    def guarded(tag):
        for axis in ("day", "session"):
            for mode in ("zero", "nested"):
                candidate, reference = reports[tag][axis][mode], reports["M1"][axis][mode]
                if (candidate["tp"] < reference["tp"] or candidate["fp_air"] > reference["fp_air"] or
                        candidate["fp_person_proxy"] > reference["fp_person_proxy"] or
                        candidate["coverage"] < reference["coverage"]):
                    return False
        return reports[tag]["day"]["zero"]["tp"] > reports["M1"]["day"]["zero"]["tp"]

    eligible = [key for key in TESTED if key != "M8" and guarded(key)]
    fixed = max(eligible, key=lambda key: reports[key]["day"]["zero"]["tp"]) if eligible else "M1"
    channels, extras, _ = CONFIGS[fixed]
    artifact = {"schema": MODEL_SCHEMA, "version": f"coffee-fixed-{fixed.lower()}-v1", **PROFILE,
                "configuration": fixed, "channels": list(channels), "extras": list(extras),
                "threshold": 0.0, "manifest_sha256": digest(MANIFEST), "training_count": len(archive),
                **evaluation.model(fixed)}

    # Only after all development choices are fixed, score the historical 07/11 cohort.
    historical = [entry for entry in entries if entry["cohort"] == "nov07"]
    historical_scores = {}
    for tag in TESTED:
        plain, chosen, threshold = evaluation.select(M8_OPTIONS if tag == "M8" else (tag,))
        historical_scores[tag] = {}
        for mode, key, cutoff in (("zero", plain, 0.), ("nested", chosen, threshold)):
            available, matrix, env = vectors(historical, key)
            model = evaluation.model(key)
            scores = [model_logit(matrix[i], model, env[i] if env is not None else None) if ok else None
                      for i, ok in enumerate(available)]
            positive = [(i, entry) for i, entry in enumerate(historical) if entry["group"] in POSITIVE]
            historical_scores[tag][mode] = {"configuration": key, "threshold": cutoff,
                "tp": sum(scores[i] is not None and scores[i] > cutoff for i, _ in positive),
                "positive_count": len(positive), "coverage": int(available.sum()),
                "scores": {entry["uuid"]: score for entry, score in zip(historical, scores, strict=True)}}
    observations = []
    for entry in entries:
        observed = diagnostics(entry["rows"])
        sign_shape = {}
        for label in CORE:
            try:
                normalized, _, _ = shape(trace(entry["rows"], label), label)
                sign_shape[label] = [float(np.median([v for t, v in normalized if lo <= t < hi]))
                                     for lo, hi in ((5, 30), (40, 80), (85, 105))]
            except (ArithmeticError, KeyError, TypeError, ValueError):
                sign_shape[label] = None
        observations.append({"uuid": entry["uuid"], "day": entry["day"], "session": entry["session"],
                             "group": entry["group"], "diagnostics": observed, "shape_windows": sign_shape,
                             "archive_scores": dict(per_trial[entry["uuid"]])})
    args.output.mkdir(parents=True, exist_ok=True)
    dump(args.output / "fixed_model.json", artifact)
    dump(args.output / "benchmark_results.json", {"manifest_sha256": digest(MANIFEST),
         "configs": CONFIGS, "archive": reports, "historical": historical_scores, "fixed": fixed,
         "eligible_fixed": eligible, "trials": observations})


if __name__ == "__main__":
    main()
