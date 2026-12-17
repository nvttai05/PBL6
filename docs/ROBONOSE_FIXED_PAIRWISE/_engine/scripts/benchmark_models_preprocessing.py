"""Cross-check every available identity checkpoint against the baseline sweep."""

import csv
from itertools import product
import json
from pathlib import Path

import numpy as np
import torch

from models_v2.baseline import prepare as prepare_v2_drift
from models_v2.improve import ranks, summarize
from models_v2.learned import CHECKPOINT, GROUPED_CHECKPOINT, SENSOR_CHECKPOINT, load_corrector
from models_v3 import IDENTITY_ARTIFACT
from models_v3.smoothing import KERNELS
from models_v4.identity import fuse, load as load_v4
from models_v5.benchmark_head_features import features
from models_v5.december import evaluate_scores, load_holdout
from models_v5.encoder import load_model
from models_v5.final import MODEL_DIR, hardware_trials, training_trials
from robonose_s3.rescnn64 import ResCNN64Predictor
from scripts.benchmark_baseline_v5 import (
    ANCHORS, GAS_INDEX, MODES, align, baseline_levels, pair_metrics, read_trace, response,
)


OUTPUT = Path("runtime/benchmark_models_preprocessing")
FILTERS = ("none", *KERNELS)
CALIBRATION_END = "2026-11-10"
ALL_ANCHORS = (*ANCHORS, "pre_gas", "trend_ols", "trend_ols_gated", "trend_theil", "trend_theil_gated")
ALL_MODES = (*MODES, "relative_a023", "log_a023")


def smooth(x, method):
    if method == "none":
        return x
    x = x.clone()
    weights = x.new_tensor(KERNELS[method], dtype=torch.float64)
    radius = len(weights) // 2
    x[..., radius:-radius] = x.double().unfold(-1, len(weights), 1) @ weights
    return x


def scores_rows(embedding):
    return embedding @ embedding.T


def overall_score(result):
    metrics = (result["archive"], result["hardware"], result["december"]["cross_session"])
    return sum(metric["macro_top1"] for metric in metrics) / len(metrics)


def main():
    torch.set_num_threads(2)
    data = Path("data").resolve()
    encoder = ResCNN64Predictor(MODEL_DIR, [data])
    archive = training_trials(data, encoder, None)
    hardware = hardware_trials(data, encoder, archive)
    december, excluded = load_holdout(data, encoder, archive)
    dec_trials = [record.trial for record in december]
    trials = [*archive, *hardware, *dec_trials]
    a, h = len(archive), len(archive) + len(hardware)
    gallery = [i for i, trial in enumerate(archive) if trial.day <= CALIBRATION_END]
    named = {}
    blanks = set()
    for path in sorted(data.rglob("trials/*/metadata.json"), key=lambda p: p.is_relative_to(data / "hardware")):
        metadata = json.loads(path.read_text(encoding="utf-8-sig"))
        named.setdefault(metadata["trial_id"], (path.parent, metadata))
        name = str(metadata.get("name") or "").strip().casefold()
        if name == "blank" or name.startswith(("blank_", "blank ")):
            blanks.add(metadata["trial_id"])
    traces = [read_trace(named[row.id][0]) for row in trials]
    base, exp = (np.stack([trace[i] for trace in traces]) for i in (0, 1))
    levels = baseline_levels(base, traces)
    native = response(exp, base, levels["median30"], "mixed")
    old = base.copy()
    old[:, GAS_INDEX] = np.log(old[:, GAS_INDEX])
    old = torch.from_numpy(old.reshape(-1, 6, 6, 10).mean(-1).astype(np.float32).reshape(-1, 36))
    v5_input = torch.stack([trial.baseline for trial in trials])
    models = {"V2-initial": load_corrector(encoder, CHECKPOINT), "V2": load_corrector(encoder, GROUPED_CHECKPOINT),
              "V3": load_corrector(encoder, IDENTITY_ARTIFACT)}
    if SENSOR_CHECKPOINT.is_file():
        models["V2-sensor"] = load_corrector(encoder, SENSOR_CHECKPOINT)
    v4, correct, filtered = load_v4(encoder)
    v5, (v5_mlp, v5_cnn) = load_model(encoder)
    queries_by_day = [
        ([i for i, trial in enumerate(archive) if trial.day == day],
         [i for i, trial in enumerate(archive) if trial.day < day])
        for day in sorted({row.day for row in archive if row.day > CALIBRATION_END})
    ]
    scored = {}
    official = {"V1": "V1/median30/mixed/none", "V2": "V2/median30/mixed/none",
                "V3": "V3/median30/mixed/light3", "V4": f"V4/median30/mixed/{v4['smoothing']}",
                "V5": "V5/median30/mixed/light3"}

    def record(name, scores, *, cosine=True):
        november = []
        for query, refs in queries_by_day:
            november.extend(ranks([archive[i] for i in query], [archive[i] for i in refs],
                                  scores[query][:, refs], cross_session=True))
        dec = scores[h:, h:]
        hw = summarize(ranks(hardware, hardware, scores[a:h, a:h], cross_session=True))
        scored[name] = {
            "archive": summarize(november), "hardware": hw, "december": evaluate_scores(december, dec.tolist()),
            "december_to_archive": summarize(ranks(dec_trials, archive, scores[h:, :a], cross_session=True)),
            "pairs": pair_metrics(dec, dec_trials, cosine=cosine),
        }

    def encode(x, cnn=encoder.model):
        return torch.cat([cnn.encode(batch) for batch in x.split(64)])

    combinations = list(product(ALL_ANCHORS, ALL_MODES))
    architecture_names = ("V1", *models, "V4", "V5", "Features36")
    drift, drift_excluded = [], {}
    for trial in trials:
        folder, metadata = named[trial.id]
        try:
            material = prepare_v2_drift({**metadata, "folder": folder}, [data], encoder)
            drift.append(np.asarray(material.exposure, dtype=np.float32) -
                         np.asarray(material.bounded_drift, dtype=np.float32))
        except (OSError, ValueError, KeyError, csv.Error) as error:
            drift_excluded[trial.id] = str(error)
    with torch.inference_mode():
        for index, (anchor, mode) in enumerate(combinations, 1):
            values = response(exp, base, levels[anchor], mode)
            if mode != "mixed":
                values = align(values, native, gallery)
            x = torch.from_numpy(((values - encoder.center) / encoder.scale).astype(np.float32))
            z1 = encode(x)
            z4 = encode(correct(old, x))
            for method in FILTERS:
                s = smooth(x, method)
                representations = {"V1": z1 if method == "none" else encode(s)}
                for name, correction in models.items():
                    representations[name] = encode(correction(old, s))
                representations["V4"] = fuse((z1, z4, encode(filtered(old, s))), v4["fusion_weights"])
                y = v5_mlp(v5_input, s)
                representations["V5"] = encode(y, v5_cnn)
                for name, embedding in representations.items():
                    record(f"{name}/{anchor}/{mode}/{method}", scores_rows(embedding).clamp(-1, 1))
                f = features(y)
                fit = f[gallery]
                scale = ((fit.quantile(.75, dim=0) - fit.quantile(.25, dim=0)) / 1.349).clamp_min(.05)
                f = (f - fit.quantile(.5, dim=0)) / scale
                record(f"Features36/{anchor}/{mode}/{method}", -torch.cdist(f, f), cosine=False)
            if index % 10 == 0 or index == len(combinations):
                print(f"{index}/{len(combinations)} preprocessing pairs, {len(scored)} configurations", flush=True)

        if not drift_excluded:
            normalized = torch.from_numpy((np.stack(drift) - encoder.center) / encoder.scale)
            for method in FILTERS:
                z = encode(smooth(normalized, method))
                record(f"V2-drift/median60/mixed/{method}", scores_rows(z).clamp(-1, 1))

    OUTPUT.mkdir(parents=True, exist_ok=True)
    expected = len(combinations) * len(FILTERS) * len(architecture_names) + (0 if drift_excluded else len(FILTERS))
    if len(scored) != expected:
        raise ValueError(f"Expected {expected} configurations but scored {len(scored)}")
    (OUTPUT / "metrics.json").write_text(json.dumps({
        "archive_trials": a, "hardware_trials": len(hardware), "december_trials": len(december),
        "december_excluded": excluded, "calibration_end": CALIBRATION_END, "calibration_trials": len(gallery),
        "matched_blank_labels": len(blanks), "drift_excluded": drift_excluded,
        "v5_checkpoint": v5["variant"], "official": official,
        "grid": {"anchors": ALL_ANCHORS, "modes": ALL_MODES, "filters": FILTERS, "architectures": architecture_names},
        "preprocessing_combinations": len(combinations), "results": scored,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    with (OUTPUT / "ranking.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        csv_rows = csv.writer(handle)
        csv_rows.writerow(("configuration", "archive_top1", "archive_n", "archive_macro", "archive_mrr",
                           "hardware_top1", "hardware_n", "dec_top1", "dec_n", "dec_mrr", "dec_verify",
                           "dec_verify_n", "dec_archive_top1", "dec_archive_n", "auc", "fpr_at_half", "overall_macro"))
        ordered = sorted(scored, key=lambda name: (overall_score(scored[name]),
                        scored[name]["december"]["cross_session"]["mrr"], scored[name]["archive"]["mrr"]),
                         reverse=True)
        for name in ordered:
            result = scored[name]
            ar, hw, across = (result[key] for key in ("archive", "hardware", "december_to_archive"))
            dec, verify = (result["december"][key] for key in ("cross_session", "verification"))
            pairs = result["pairs"]
            csv_rows.writerow((name, ar["top1"], ar["queries"], ar["macro_top1"], ar["mrr"], hw["top1"], hw["queries"],
                               dec["top1"], dec["queries"], dec["mrr"], verify["top1"], verify["queries"],
                               across["top1"], across["queries"], pairs["auc"], pairs["fpr_at_half"], overall_score(result)))
    print(f"Completed {len(scored)} configurations. {OUTPUT}", flush=True)


if __name__ == "__main__":
    main()
