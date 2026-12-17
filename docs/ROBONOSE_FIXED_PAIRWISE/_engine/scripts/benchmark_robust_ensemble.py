"""Offline fusion using bounded weights and checks tied to sensor evidence."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn.utils.rnn import pad_sequence

from robonose_s3.ensemble import fuse, midranks, normalize
from scripts.benchmark_learned_ensemble import Inputs, folds, listwise_loss, outcome
from scripts.benchmark_three_model_ensemble import calibration, summarize


OUTPUT = Path("models/ensemble/gallery_fixed_bme")
GALLERY_PRIOR = (.15, .57, .28)
FIXED_PRIOR = (.08, .66, .26)
MAX_LOG_CHANGE = .35
SCHEMA = 1


def unique_best(scores):
    winners = np.flatnonzero(midranks(scores) == 1)
    return int(winners[0]) if len(winners) == 1 else None


def channel_distances(query, gallery):
    delta = query - gallery
    return np.square(delta).reshape(*delta.shape[:-1], 6, 6).sum(axis=-1, dtype=np.float64)


def cap_a1(channel_sq):
    """At most half of squared distance can come from A1 after clipping."""
    a1 = channel_sq[..., 1]
    others = channel_sq[..., [0, 2, 3, 4, 5]].sum(axis=-1)
    return -np.sqrt(others + np.minimum(a1, others))


def bme_candidate(near_cnn, channel_sq, valid):
    """Return a shared near-baseline winner whose Euclid win depends on BME."""
    eligible = np.flatnonzero(valid)
    if len(eligible) < 2:
        return None
    selected = unique_best(near_cnn[eligible])
    if selected is None:
        return None
    distances = channel_sq[eligible]
    with_bme = unique_best(-distances.sum(axis=1))
    without_bme = unique_best(-distances[:, [0, 1, 2, 3, 5]].sum(axis=1))
    if selected == with_bme and without_bme is not None and without_bme != selected:
        return int(eligible[selected])
    return None


def promote(scores, index):
    """Place the corroborated UUID first, retaining all other ranks."""
    adjusted = scores.copy()
    if index is not None and index != unique_best(scores):
        adjusted[index] = scores.max() + 1e-5 * max(1., abs(scores.max()))
    return adjusted


def fit_gate(rows):
    """Keep the learned gate close to the existing preset for every query."""
    flags = torch.tensor(np.stack([row.query for row in rows]), dtype=torch.float32)
    center = flags.mean(0)
    scale = flags.std(0, unbiased=False).clamp_min(.05)
    flags = ((flags - center) / scale).clamp(-4., 4.)
    scores = pad_sequence([torch.tensor(row.core[:, :3], dtype=torch.float32) for row in rows],
                          batch_first=True)
    positive = pad_sequence([torch.from_numpy(row.positive) for row in rows], batch_first=True)
    valid = pad_sequence([torch.ones(len(row.positive), dtype=torch.bool) for row in rows], batch_first=True)
    gate = nn.Linear(flags.shape[-1], 3)
    nn.init.zeros_(gate.weight)
    nn.init.zeros_(gate.bias)
    optimizer = torch.optim.Adam(gate.parameters(), lr=.035)
    prior = torch.tensor(GALLERY_PRIOR).log()
    for _ in range(250):
        optimizer.zero_grad()
        weights = (prior + MAX_LOG_CHANGE * gate(flags).tanh()).softmax(1)
        combined = (scores * weights[:, None, :]).sum(2)
        loss = listwise_loss(combined, positive, valid)
        (loss + .1 * (gate.weight.square().sum() + gate.bias.square().sum())).backward()
        optimizer.step()
    return {"center": center.tolist(), "scale": scale.tolist(),
            "weight": gate.weight.detach().tolist(), "bias": gate.bias.detach().tolist()}


def weights_for(gate, query):
    flags = np.clip((query - gate["center"]) / gate["scale"], -4., 4.)
    residual = MAX_LOG_CHANGE * np.tanh(np.asarray(gate["weight"]) @ flags + gate["bias"])
    weights = np.asarray(GALLERY_PRIOR) * np.exp(residual)
    return weights / weights.sum()


def train(inputs):
    rows = []
    for _, indices, batch in folds(inputs):
        matrix = inputs.matrices(indices=indices)
        rows.extend(inputs.evidence(case, matrix) for case in batch)
    if not rows:
        raise ValueError("No November OOF queries available.")
    matrix = inputs.matrices(indices=inputs.train)
    fixed = calibration(matrix[0], inputs.trials, inputs.train)["fixed_zscore"]
    capped_matrix = matrix[0].copy()
    f36 = matrix[4]
    capped_matrix[..., 2] = cap_a1(channel_distances(f36[:, None, :], f36[None, :, :]))
    fixed_capped = calibration(capped_matrix, inputs.trials, inputs.train)["fixed_zscore"]
    return {"schema": SCHEMA, "base_sha256": inputs.hashes, "archive_manifest": inputs.archive_manifest,
            "fronts": matrix[-1], "fixed": [x.tolist() for x in fixed],
            "fixed_capped": [x.tolist() for x in fixed_capped],
            "gate": fit_gate(rows), "oof_count": len(rows)}, matrix


def score_case(inputs, case, matrix, bundle):
    q, g = case.query, list(case.gallery)
    row = inputs.evidence(case, matrix)
    native, _, _, near, f36, _ = matrix
    channel_sq = channel_distances(f36[q], f36[g])
    valid = inputs.near_valid[g] & inputs.near_valid[q]
    backup = bme_candidate(near[q, g], channel_sq, valid)
    diagnostic = {"bme_reference": inputs.trials[g[backup]].id if backup is not None else None}
    if "preset" in bundle:
        preset = bundle["preset"]
        scores = normalize(row.scores, preset["normalization"], bundle.get("fixed"))
        return {preset["name"]: (promote(scores @ preset["weights"], backup), diagnostic)}

    calibration_values = bundle["fixed"]
    fixed, _, _ = fuse(row.scores, "fixed_zscore", weights=FIXED_PRIOR, calibration=calibration_values)
    z = row.core[:, :3]
    gallery = z @ GALLERY_PRIOR
    weights = weights_for(bundle["gate"], row.query)
    anchored = z @ weights
    capped = cap_a1(channel_sq)
    robust_winner = unique_best(capped)
    base_f36_winner = unique_best(row.scores[:, 2])
    a1_guard = (robust_winner is not None and robust_winner == unique_best(native[q, g, 1])
                and base_f36_winner is not None and robust_winner != base_f36_winner)
    revised = fixed
    if a1_guard:
        replacement = row.scores.copy()
        replacement[:, 2] = capped
        revised = normalize(replacement, "fixed_zscore", bundle["fixed_capped"]) @ FIXED_PRIOR
    return {
        "fixed": (fixed, {}),
        "gallery": (gallery, {}),
        "anchored_gate": (anchored, {"weights": weights.tolist()}),
        "fixed_bme": (promote(fixed, backup), diagnostic),
        "gallery_bme": (promote(gallery, backup), diagnostic),
        "anchored_bme": (promote(anchored, backup), {**diagnostic, "weights": weights.tolist()}),
        "fixed_a1_bme": (promote(revised, backup), {**diagnostic, "a1_guard": bool(a1_guard)}),
    }


def evaluate(inputs, bundle, matrix):
    results = {}
    for protocol, batch in inputs.protocols.items():
        rows = {}
        for case in batch:
            for name, (scores, trace) in score_case(inputs, case, matrix, bundle).items():
                result = outcome(case, inputs.trials, scores, trace)
                rows.setdefault(name, []).append(result)
        results[protocol] = {name: {"metrics": summarize(items), "queries": items}
                             for name, items in rows.items()}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, default=OUTPUT)
    mode.add_argument("--evaluate", type=Path, help="Replay without fitting")
    args = parser.parse_args()
    if not args.evaluate and args.output.exists():
        parser.error("--output already exists; use a new directory or --evaluate")
    torch.set_num_threads(1)
    inputs = Inputs(args.data.resolve(strict=True))
    if args.evaluate:
        bundle = torch.load(args.evaluate, map_location="cpu", weights_only=True)
        if bundle["schema"] != SCHEMA or bundle["base_sha256"] != inputs.hashes:
            raise ValueError("Incompatible bundle or changed base checkpoint.")
        matrix = inputs.matrices(states=bundle["fronts"])
    else:
        bundle, matrix = train(inputs)
    results = evaluate(inputs, bundle, matrix)
    summary = {p: {m: [d["metrics"]["top1"], d["metrics"]["n"], round(d["metrics"]["mrr"], 4)]
                   for m, d in r.items()} for p, r in results.items()}
    print(json.dumps(summary))
    if not args.evaluate:
        args.output.mkdir(parents=True)
        torch.save(bundle, args.output / "checkpoint.pt")
        report = {"oof_count": bundle["oof_count"], "results": results}
        (args.output / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                 encoding="utf-8")


if __name__ == "__main__":
    main()
