"""Offline benchmark for the three handoff models, with December adaptation."""

import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from itertools import combinations
import json
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile

import numpy as np
import torch
from torch.nn import functional as F

from models_v2.learned import checkpoint_hash, load_corrector
from models_v3 import IDENTITY_ARTIFACT
from models_v4 import IDENTITY_ARTIFACT as V4_ARTIFACT
from models_v4.identity import fuse as fuse_v4, load as load_v4
from models_v5.benchmark_head_features import features
from models_v5.december import TEST_DAYS, load_holdout
from models_v5.final import MODEL_DIR, hardware_trials, training_trials
from robonose_s3.ensemble import EQUAL, MEMBERS, fuse, midranks
from robonose_s3.rescnn64 import ResCNN64Predictor
from scripts.benchmark_baseline_v5 import GAS_INDEX, align, baseline_levels, read_trace, response
from scripts.benchmark_models_preprocessing import CALIBRATION_END
from scripts.benchmark_siamese_triplet import fit as fit_metric


OUTPUT = Path("runtime/ensemble/three_model_review.json")
WEIGHTS = {
    "equal": EQUAL, "emphasis_v3": (.5, .25, .25), "emphasis_v4": (.25, .5, .25),
    "emphasis_f36": (.25, .25, .5), "pair_v3_v4": (.5, .5, 0),
    "pair_v3_f36": (.5, 0, .5), "pair_v4_f36": (0, .5, .5),
}
NORMALIZERS = ("gallery_minmax", "gallery_zscore", "fixed_zscore", "fixed_minmax")
EPOCHS = 8


@dataclass(frozen=True)
class Case:
    query: int
    gallery: tuple[int, ...]
    protocol: str


def cases(trials, queries, gallery, protocol, *, cross_session=False, earlier=False):
    result = []
    for i in queries:
        q = trials[i]
        refs = tuple(j for j in gallery
                     if j != i and (not cross_session or trials[j].session != q.session)
                     and (not earlier or trials[j].day < q.day))
        labels = {trials[j].label for j in refs}
        if len(labels) >= 2 and q.label in labels:
            result.append(Case(i, refs, protocol))
    return result


def calibration(matrix, trials, indices):
    rows = []
    for i in indices:
        refs = [j for j in indices if trials[j].day != trials[i].day and trials[j].session != trials[i].session]
        if refs:
            rows.append(matrix[i, refs])
    if not rows:
        raise ValueError("Calibration requires observations on different days and sessions.")
    center = np.mean([r.mean(axis=0) for r in rows], axis=0)
    variance = np.mean([((r - center) ** 2).mean(axis=0) for r in rows], axis=0)
    merged = np.concatenate(rows)
    low = merged.min(axis=0)
    return {"fixed_zscore": (center, np.sqrt(variance)), "fixed_minmax": (low, merged.max(axis=0) - low)}


def evaluate(trials, batch, matrix, method, *, weights=EQUAL, k=60, calibrators=None):
    examples = []
    for case in batch:
        raw = matrix[case.query, list(case.gallery)]
        if method in MEMBERS:
            scores = raw[:, MEMBERS.index(method)]
            rank = midranks(scores)
            winners = np.flatnonzero(rank == 1).tolist()
            state = "RANKED" if winners else "TIED"
        else:
            frozen = calibrators[case.query][method] if method.startswith("fixed_") else None
            scores, winners, state = fuse(raw, method, weights=weights, k=k, calibration=frozen)
            rank = midranks(scores)
        true = trials[case.query].label
        related = [i for i, j in enumerate(case.gallery) if trials[j].label == true]
        wrong = [i for i, j in enumerate(case.gallery) if trials[j].label != true]
        positive, negative = scores[related, None], scores[None, wrong]
        auc_ties = np.isclose(positive, negative, rtol=1e-6, atol=1e-7)
        auc = float(((positive > negative) * ~auc_ties + .5 * auc_ties).mean())
        winner_index = winners[0] if len(winners) == 1 else None
        winner = case.gallery[winner_index] if winner_index is not None else None
        winning_score = float(scores[winner_index]) if winner_index is not None else None
        alternative = float(np.partition(scores, -2)[-2]) if winner_index is not None else None
        examples.append({
            "uuid": trials[case.query].id, "label": true, "day": trials[case.query].day,
            "protocol": case.protocol, "winner": trials[winner].id if winner is not None else None,
            "prediction": trials[winner].label if winner is not None else None,
            "correct": winner is not None and trials[winner].label == true,
            "winning_score": winning_score,
            "top1_gap": winning_score - alternative if winning_score is not None else None,
            "reciprocal_rank": 1 / min(rank[related]), "query_auc": auc, "state": state,
            "gallery_size": len(case.gallery),
        })
    return summarize(examples), examples


def summarize(examples):
    counts = Counter(x["label"] for x in examples)
    hits = Counter(x["label"] for x in examples if x["correct"])
    return {
        "n": len(examples), "top1": sum(hits.values()),
        "macro": mean(hits[label] / n for label, n in counts.items()) if counts else 0,
        "mrr": mean(x["reciprocal_rank"] for x in examples) if examples else 0,
        "query_auc": mean(x["query_auc"] for x in examples) if examples else 0,
        "coverage": sum(x["winner"] is not None for x in examples),
        "by_label": {label: [hits[label], n] for label, n in sorted(counts.items())},
    }


def moving_average_three(x):
    padded = F.pad(x, (1, 1), mode="replicate")
    return (padded[..., :-2] + padded[..., 1:-1] + padded[..., 2:]) / 3


def scaled_features(tensor, train_indices):
    raw = features(tensor)
    train = raw[train_indices]
    center = train.quantile(.5, dim=0)
    spread = ((train.quantile(.75, dim=0) - train.quantile(.25, dim=0)) / 1.349).clamp_min(.05)
    return (raw - center) / spread


def tune(cnn, initial, baseline, exposure, indices, trials):
    """Warm-start an MLP, keeping all encoder weights frozen."""
    tuned = deepcopy(initial)
    b, x = baseline[indices], exposure[indices]
    rows = [trials[i] for i in indices]
    available = torch.tensor([[q.session != g.session and q.day != g.day for g in rows] for q in rows])
    same = torch.tensor([[q.label == g.label for g in rows] for q in rows])
    positive = same & available
    eligible = positive.any(1) & (available & ~same).any(1)
    if not eligible.any():
        raise ValueError("Adaptation split lacks same-label recordings on different days.")
    with torch.no_grad():
        original = cnn.encode(initial(b, x))
    optimizer = torch.optim.AdamW(tuned.parameters(), lr=.001)
    for _ in range(EPOCHS):
        encoded = cnn.encode(tuned(b, x))
        scores = (encoded @ encoded.T)[eligible] / .15
        pos, usable = positive[eligible], available[eligible]
        contrastive = scores.masked_fill(~usable, -torch.inf).logsumexp(1) - (scores * pos).sum(1) / pos.sum(1)
        loss = contrastive.mean() + .25 * (1 - (encoded * original).sum(1)).mean()
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
    return tuned.eval()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weight-grid", action="store_true",
                        help="Sweep all integer E3 weights on the frozen model outputs.")
    args = parser.parse_args()
    torch.set_num_threads(1)
    data = Path("data").resolve()
    encoder = ResCNN64Predictor(MODEL_DIR, [data])
    archive = training_trials(data, encoder, None)
    hardware = hardware_trials(data, encoder, archive)
    holdout, excluded = load_holdout(data, encoder, archive)
    trials = [*archive, *hardware, *(record.trial for record in holdout)]
    if len({r.id for r in trials}) != len(trials) or len({r.raw_hash for r in trials}) != len(trials):
        raise ValueError("Overlapping trial IDs or raw hashes.")
    a, h = len(archive), len(archive) + len(hardware)
    dec = list(range(h, len(trials)))
    names = {}
    paths = {}
    for file in sorted(data.rglob("trials/*/metadata.json"), key=lambda p: p.is_relative_to(data / "hardware")):
        meta = json.loads(file.read_text(encoding="utf-8-sig"))
        paths.setdefault(meta["trial_id"], file.parent)
        names.setdefault(meta["trial_id"], meta.get("name"))
    manifest = {row.id: {"label": row.label, "day": row.day, "session": row.session, "raw_sha256": row.raw_hash,
                         "metadata_sha256": checkpoint_hash(paths[row.id] / "metadata.json")} for row in trials}
    artifacts = (MODEL_DIR / "model.pt", MODEL_DIR / "model.json", IDENTITY_ARTIFACT, V4_ARTIFACT)
    hashes = {str(path): checkpoint_hash(path) for path in artifacts}

    def check_integrity():
        if any(checkpoint_hash(paths[uid] / "raw.csv") != row["raw_sha256"] or
               checkpoint_hash(paths[uid] / "metadata.json") != row["metadata_sha256"] for uid, row in manifest.items()):
            raise ValueError("Trial data changed during the benchmark.")
        if any(checkpoint_hash(path) != hashes[str(path)] for path in artifacts):
            raise ValueError("Artifact changed during the benchmark.")

    trace = [read_trace(paths[row.id]) for row in trials]
    baseline, exposure = (np.stack([item[i] for item in trace]) for i in (0, 1))
    levels = baseline_levels(baseline, trace)
    native = response(exposure, baseline, levels["median30"], "mixed")
    initial_calibration = [i for i, row in enumerate(archive) if row.day <= CALIBRATION_END]
    tensors = []
    for anchor, mode in (("mean30", "log_a023"), ("median60", "std_base"), ("pre30", "std_base")):
        values = response(exposure, baseline, levels[anchor], mode)
        y = align(values, native, initial_calibration)
        tensors.append(torch.from_numpy(((y - encoder.center) / encoder.scale).astype(np.float32)))
    x3, x4, xf = tensors
    baseline[:, GAS_INDEX] = np.log(baseline[:, GAS_INDEX])
    context = torch.from_numpy(baseline.reshape(-1, 6, 6, 10).mean(-1).astype(np.float32).reshape(-1, 36))
    cnn = encoder.model.requires_grad_(False).eval()
    v3 = load_corrector(encoder, IDENTITY_ARTIFACT)
    saved, corrector, filtered = load_v4(encoder)

    @torch.inference_mode()
    def matrices(c3, c4, c4_filter, f_train, *, ma3=False, learned_f=None):
        z3 = cnn.encode(c3(context, x3))
        z4 = fuse_v4((cnn.encode(x4), cnn.encode(c4(context, x4)),
                      cnn.encode(c4_filter(context, moving_average_three(x4) if ma3 else x4))),
                     saved["fusion_weights"])
        zf = scaled_features(xf, f_train)
        if learned_f is not None:
            zf = learned_f(zf)
        stack = torch.stack(((z3 @ z3.T).clamp(-1, 1), (z4 @ z4.T).clamp(-1, 1),
                             -torch.cdist(zf, zf)), dim=-1)
        return stack.numpy().astype(float)

    roles = {h + i: record.role for i, record in enumerate(holdout)}
    registration = [i for i in dec if roles[i] == "registration"]
    previous = [i for i in range(a) if trials[i].day > CALIBRATION_END]
    protocols = {
        "november_archive": cases(trials, previous, list(range(a)), "november_archive", cross_session=True, earlier=True),
        "november_hardware": cases(trials, range(a, h), list(range(a, h)), "november_hardware", cross_session=True),
        "december_cross": cases(trials, [i for i in dec if roles[i] == "ordinary"],
                                [i for i in dec if roles[i] != "verification"], "december_cross", cross_session=True),
        "december_verify": cases(trials, [i for i in dec if roles[i] == "verification"], registration, "december_verify"),
    }
    if [len(v) for v in protocols.values()] != [24, 13, 18, 4]:
        raise ValueError("Unexpected query counts in existing benchmark protocols.")
    once = {name: (name, EQUAL, 60) for name in MEMBERS}
    once.update({"E1": ("vote", EQUAL, 60), "E2_Borda": ("borda", EQUAL, 60)})
    once.update({f"E2_RRF{k}": ("rrf", EQUAL, k) for k in (1, 10, 60)})
    once.update({f"E3_{mode}_{name}": (mode, weights, 60)
                 for mode in NORMALIZERS for name, weights in WEIGHTS.items()})
    base = {}
    diagnostic = {}
    grid_datasets = {}
    for variant in ("handoff_no_filter", "reconstructed_ma3"):
        matrix = matrices(v3, corrector, filtered, list(range(a)), ma3=variant == "reconstructed_ma3")
        frozen = calibration(matrix, trials, list(range(a)))
        validation_matrix = matrix.copy()
        by_day = {}
        for day in sorted({trials[case.query].day for case in protocols["november_archive"]}):
            fit_indices = [j for j in range(a) if trials[j].day < day]
            queries = [case.query for case in protocols["november_archive"] if trials[case.query].day == day]
            fold = matrix.copy()
            with torch.inference_mode():
                local = scaled_features(xf, fit_indices)
                fold[..., 2] = -torch.cdist(local, local).numpy()
            by_day[day] = calibration(fold, trials, fit_indices)
            validation_matrix[queries] = fold[queries]
        calibrators = {case.query: by_day[trials[case.query].day] if name == "november_archive" else frozen
                       for name, batch in protocols.items() for case in batch}
        if args.weight_grid:
            grid_datasets[variant] = (matrix, validation_matrix, calibrators)
            continue
        variants = {}
        december_rows = {}
        for name, (method, weights, k) in once.items():
            variants[name] = {}
            december_rows[name] = {}
            for protocol, batch in protocols.items():
                effective = validation_matrix if protocol == "november_archive" else matrix
                metric, predictions = evaluate(trials, batch, effective, method, weights=weights, k=k, calibrators=calibrators)
                variants[name][protocol] = metric
                if protocol.startswith("december_"):
                    december_rows[name][protocol] = [{**row, "name": names[row["uuid"]]} for row in predictions]
        def order(name):
            val = variants[name]["november_archive"]
            return val["macro"], val["mrr"], name.endswith("equal")
        winner = max((k for k in once if k.startswith("E3_")), key=order)
        demo_methods = (*MEMBERS, "E1", "E2_RRF60", "E3_gallery_minmax_equal",
                        "E3_gallery_minmax_pair_v4_f36", "E3_fixed_minmax_emphasis_v4",
                        "E3_fixed_zscore_emphasis_v4", winner)
        demo = {name: december_rows[name]["december_verify"] for name in demo_methods}
        tai3 = next(i for i in dec if trials[i].id.startswith("72e8f501"))
        extra = cases(trials, [tai3], registration, "tai_day3_demo")
        demo["tai_day3"] = {name: evaluate(trials, extra, matrix, once[name][0], weights=once[name][1], k=once[name][2],
                                          calibrators={tai3: frozen})[1] for name in demo_methods}
        demo["component_scores"] = {names[trials[case.query].id]: {
            names[trials[j].id]: matrix[case.query, j].tolist() for j in case.gallery
        } for case in (*protocols["december_verify"], *extra)}
        check = [evaluate(trials, protocols["december_cross"], matrix, method)[1] for method in MEMBERS]
        right = np.array([[obs["correct"] for obs in member] for member in check])
        diagnostic[variant] = {
            "oracle_top1": int(right.any(axis=0).sum()),
            "unique_correct": dict(zip(MEMBERS, (right & (right.sum(axis=0) == 1)).sum(axis=1).tolist())),
            "double_fault": {f"{MEMBERS[i]}/{MEMBERS[j]}": int((~right[i] & ~right[j]).sum())
                             for i, j in combinations(range(3), 2)},
        }
        base[variant] = {
            "variants": variants, "november_selected_e3": winner, "demo": demo, "december_by_uuid": december_rows,
            "calibration": {mode: {"center": center.tolist(), "scale": scale.tolist()}
                            for mode, (center, scale) in frozen.items()},
        }
        print(f"Scored {variant} and {len(once)} presets", flush=True)

    if args.weight_grid:
        from scripts.ensemble_weight_grid import run as run_grid

        run_grid(trials, protocols, grid_datasets, NORMALIZERS, evaluate, names)
        check_integrity()
        return

    adaptation = {}
    for scope in ("december_only", "archive_plus_december"):
        predictions = {name: {"december_cross": [], "december_verify": []}
                       for name in (*MEMBERS, "features36_learned", "E3_equal")}
        coverage = {}
        for day in TEST_DAYS:
            forbidden = {trials[i].session for i in dec if trials[i].day == day}
            train = [i for i in dec if trials[i].day != day and trials[i].session not in forbidden]
            if scope == "archive_plus_december":
                train = [*range(a), *train]
            coverage[day] = {"train": len(train), "december_train": sum(i >= h for i in train)}
            c3 = tune(cnn, v3, context, x3, train, trials)
            c4 = tune(cnn, corrector, context, x4, train, trials)
            c4_filter = tune(cnn, filtered, context, x4, train, trials)
            current = matrices(c3, c4, c4_filter, train)
            f = scaled_features(xf, train)
            metric, _ = fit_metric(f[train], [trials[i] for i in train], "Siamese")
            with torch.inference_mode():
                z = metric(f)
                weighted = current.copy()
                weighted[..., 2] = -torch.cdist(z, z).numpy()
            for protocol in ("december_cross", "december_verify"):
                batch = [case for case in protocols[protocol] if trials[case.query].day == day]
                for name in predictions:
                    method = "gallery_minmax" if name == "E3_equal" else "features36" if name == "features36_learned" else name
                    _, rows = evaluate(trials, batch, weighted if name == "features36_learned" else current, method)
                    predictions[name][protocol].extend(rows)
            print(f"Adapted {scope}, held {day}, training {len(train)}", flush=True)
        adaptation[scope] = {
            "folds": coverage,
            "summary": {name: {protocol: summarize(rows) for protocol, rows in split.items()}
                        for name, split in predictions.items()},
            "predictions": predictions,
        }

    check_integrity()
    result = {"trial_counts": {"archive": a, "hardware": len(hardware), "december": len(dec)},
              "excluded_december": excluded, "query_counts": {key: len(value) for key, value in protocols.items()},
              "presets": once, "base": base, "complementarity": diagnostic, "adaptation": adaptation,
              "trial_manifest": manifest, "artifact_sha256": hashes, "score_columns": MEMBERS}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=OUTPUT.parent, suffix=".tmp", delete=False) as handle:
        staging = Path(handle.name)
    try:
        staging.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staging.replace(OUTPUT)
    finally:
        staging.unlink(missing_ok=True)
    print(OUTPUT)


if __name__ == "__main__":
    main()
