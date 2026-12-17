"""Compare V5 heads offline with the same fold-local MLP and reserved test."""

import argparse
import json
from pathlib import Path

import torch

from models_v2.improve import fit, stacked, summarize
from models_v2.learned import GROUPED_CHECKPOINT, checkpoint_hash
from robonose_s3.rescnn64 import ResCNN64Predictor

from .december import TEST_DAYS, evaluate_scores, load_holdout, rank_query
from .encoder import guarded, tune
from .final import MODEL_DIR, prepare, training_trials
from .final_report import write_csv
from .preprocessing import CORRECTOR, DEFAULT_CHECKPOINT, KEYS


OUTPUT = Path("runtime/v5_head_features_benchmark")
BASE, FEATURE, HEAD = "frozen_guard", "features36_guard", "head_only_guard"
METHODS = (BASE, FEATURE, HEAD)


def features(exposure):
    windows = exposure.reshape(-1, 6, 4, 30).quantile(.5, dim=-1)
    spread = exposure.quantile(.9, dim=-1) - exposure.quantile(.1, dim=-1)
    time = torch.linspace(-1, 1, 120, dtype=exposure.dtype)
    slope = (exposure * time).sum(-1) / time.square().sum()
    return torch.cat((windows, spread[..., None], slope[..., None]), dim=-1).flatten(1)


def rank_scores(train, query, cnn, adapted, scaler):
    with torch.inference_mode():
        g, q = cnn.encode(train), cnn.encode(query)
        hg, hq = adapted.encode(train), adapted.encode(query)
        center, scale = scaler
        fg, fq = (features(train) - center) / scale, (features(query) - center) / scale
        return {BASE: (q @ g.T).tolist(), FEATURE: (-torch.cdist(fq, fg, compute_mode="donot_use_mm_for_euclid_dist")).tolist(),
                HEAD: (hq @ hg.T).tolist()}


def train_fold(encoder, trials, settings, epochs):
    corrector = guarded(fit(encoder, trials, settings, epochs, corrector_type=CORRECTOR))
    coverage = {}
    adapted = tune(encoder, trials, corrector, prefixes=("embedding.",), coverage=coverage)
    changed = [name for (name, value), other in zip(encoder.model.state_dict().items(), adapted.state_dict().values(), strict=True)
               if not torch.equal(value, other)]
    params = sum(p.numel() for p in adapted.embedding.parameters())
    if params != 41152 or not changed or any(not key.startswith("embedding.") for key in changed):
        raise RuntimeError("Head-only weight integrity check failed.")
    with torch.inference_mode():
        y = corrector(*stacked(trials))
        f = features(y)
        raw_scale = (f.quantile(.75, dim=0) - f.quantile(.25, dim=0)) / 1.349
        scaler = f.quantile(.5, dim=0), raw_scale.clamp_min(.05)
    feature_names = ("median_00_29", "median_30_59", "median_60_89", "median_90_119", "p90_p10", "slope")
    floor = [f"{key}/{name}" for i, (key, name) in enumerate((k, n) for k in KEYS for n in feature_names)
             if raw_scale[i] <= .05]
    diagnostics = {"ranking_coverage_by_label": coverage, "head_parameter_count": params,
                   "changed_tensors": changed, "floored_features": floor}
    return corrector, adapted, scaler, y, diagnostics


def validation_results(encoder, trials, settings, epochs):
    results = {name: {} for name in METHODS}
    by_day = {}
    for day in sorted({t.day for t in trials}):
        train = [t for t in trials if t.day != day]
        query = [t for t in trials if t.day == day]
        if not {t.label for t in train}.intersection(t.label for t in query):
            continue
        corrector, adapted, scaler, g, by_day[day] = train_fold(encoder, train, settings, epochs)
        with torch.inference_mode():
            q = corrector(*stacked(query))
        for method, matrix in rank_scores(g, q, encoder.model, adapted, scaler).items():
            for trial, values in zip(query, matrix, strict=True):
                candidates = [(t, value) for t, value in zip(train, values, strict=True) if t.session != trial.session]
                result = rank_query(trial, [t for t, _ in candidates], [value for _, value in candidates])
                if result is not None:
                    results[method][trial.id] = {**result, "protocol": "validation"}
        print(f"Validation {day}: {len(train)} train", flush=True)
    return results, by_day


def check_overlap(encoder, trials):
    report = json.loads((encoder.model_dir / "report.json").read_text(encoding="utf-8"))
    refs = encoder.references[0]
    ids = {row["trial_id"] for row in refs}
    hashes = {row["raw_sha256"] for row in refs}
    return {"original_encoder_training_count": report["split"]["train"], "reference_count": len(refs),
            "training_manifest_available": False, "original_encoder_training_days": report["train_groups"],
            "overlapping_days": sorted({row.day for row in trials}.intersection(report["train_groups"])),
            "reference_matches": [row.id for row in trials if row.id in ids or row.raw_hash in hashes]}


def export(output, validation, december, integrity, winner):
    output.mkdir(parents=True, exist_ok=True)
    changes = []
    for split, results in (("validation", validation), ("december", {name: row["queries"] for name, row in december.items()})):
        write_csv(output / f"{split}_by_uuid.csv", ("model", "uuid", "day", "label", "protocol", "rank", "top1", "score", "score_type", "margin"),
                  ((name, uid, row["day"], row["label"], row["protocol"], row["rank"], row["top1"], row["cosine"],
                    "negative_euclidean" if name == FEATURE else "cosine", row["margin"])
                   for name, values in results.items() for uid, row in values.items()))
        for name in (FEATURE, HEAD):
            for uid, before in results[BASE].items():
                after = results[name][uid]
                transition = ("correct_to_" if before["rank"] == 1 else "wrong_to_") + ("correct" if after["rank"] == 1 else "wrong")
                changes.append((split, name, uid, before["label"], before["protocol"], before["rank"], after["rank"], transition))
    write_csv(output / "rank_changes.csv", ("split", "model", "uuid", "label", "protocol", "rank_before", "rank_after", "change"), changes)
    metrics = {"selected_on_november_validation": winner,
               "validation": {name: summarize([(row["label"], row["rank"]) for row in values.values()]) for name, values in validation.items()},
               "december": {name: {key: values[key] for key in ("cross_session", "verification", "by_day")} for name, values in december.items()}}
    for name, payload in (("metrics", metrics), ("integrity_checks", integrity)):
        (output / f"{name}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output / "metrics.json", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    torch.set_num_threads(1)
    data = args.data.resolve(strict=True)
    encoder = ResCNN64Predictor(MODEL_DIR, [data / "hardware"])
    encoder.model.requires_grad_(False).eval()
    protected = (DEFAULT_CHECKPOINT, encoder.model_dir / "model.pt")
    snapshots = [checkpoint_hash(path) for path in protected]
    archive = training_trials(data, encoder, None)
    if len(archive) != 68 or max(t.day for t in archive) >= TEST_DAYS[0]:
        raise ValueError("Expected the 68-trial November training snapshot.")
    prior = json.loads(GROUPED_CHECKPOINT.with_name("grouped_training_report.json").read_text(encoding="utf-8"))
    train = prepare(archive)
    validation, folds = validation_results(encoder, train, prior["selected_settings"], prior["epochs"])
    summary = {name: summarize([(row["label"], row["rank"]) for row in results.values()]) for name, results in validation.items()}
    if (summary[BASE]["top1"], summary[BASE]["queries"]) != (39, 47) or any(set(rows) != set(validation[BASE]) for rows in validation.values()):
        raise RuntimeError("Validation baseline or shared queries differ from the official 39/47 run.")
    winner = max(METHODS, key=lambda name: (summary[name]["macro_top1"], summary[name]["mrr"]))
    print(f"Selected on November validation: {winner}", flush=True)
    corrector, adapted, scaler, _, full = train_fold(encoder, train, prior["selected_settings"], prior["epochs"])
    records, excluded = load_holdout(data, encoder, archive)
    test = [row.trial for row in records]
    if {t.id for t in archive} & {t.id for t in test} or {t.raw_hash for t in archive} & {t.raw_hash for t in test} or {t.session for t in archive} & {t.session for t in test}:
        raise RuntimeError("Training and December test overlap.")
    with torch.inference_mode():
        x = corrector(*stacked(test))
    december = {name: evaluate_scores(records, matrix) for name, matrix in rank_scores(x, x, encoder.model, adapted, scaler).items()}
    if any((row["cross_session"]["queries"], row["verification"]["queries"]) != (18, 4) or set(row["queries"]) != set(december[BASE]["queries"]) for row in december.values()):
        raise RuntimeError("December protocols no longer contain the same 18+4 queries.")
    if [checkpoint_hash(path) for path in protected] != snapshots:
        raise RuntimeError("An official checkpoint changed during the benchmark.")
    integrity = {"encoder_pretraining_audit": check_overlap(encoder, archive), "folds": folds, "full_train": full,
                 "excluded_december": excluded, "december_days": list(TEST_DAYS), "archive_count": len(archive),
                 "test_valid_count": len(test), "checkpoint_hashes": dict(zip(map(str, protected), snapshots, strict=True))}
    export(args.output, validation, december, integrity, winner)


if __name__ == "__main__":
    main()
