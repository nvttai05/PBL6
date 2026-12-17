"""Compare pair and triplet losses with the same learned diagonal distance."""

import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from models_v2.improve import ranks, summarize
from models_v5.benchmark_head_features import features
from models_v5.december import evaluate_scores, load_holdout
from models_v5.final import MODEL_DIR, hardware_trials, training_trials
from robonose_s3.rescnn64 import ResCNN64Predictor
from scripts.benchmark_baseline_v5 import align, baseline_levels, pair_metrics, read_trace, response
from scripts.benchmark_models_preprocessing import CALIBRATION_END


OUTPUT = Path("runtime/benchmark_siamese_triplet.json")
ANCHORS = ("median60", "pre30")
METHODS = ("Euclid", "Siamese", "Triplet")
EPOCHS = 80
PAIR_MARGIN = .9
TRIPLET_MARGIN = .2
PENALTY = .03


class DiagonalEncoder(nn.Module):
    """Apply the same square-root feature weights to each recording."""

    def __init__(self):
        super().__init__()
        self.logits = nn.Parameter(torch.zeros(36))

    def weights(self):
        w = (1.5 * self.logits.tanh()).exp()
        return w / w.mean()

    def forward(self, data):
        return data * self.weights().sqrt()


def mean_by_anchor(losses, mask, eligible):
    sums = losses.masked_fill(~mask, 0).sum(dim=1)
    return (sums[eligible] / mask.sum(dim=1)[eligible]).mean()


def fit(train, trials, method):
    model = DiagonalEncoder()
    if method == "Euclid":
        return model.eval(), None
    same = torch.tensor([[p.label == q.label for q in trials] for p in trials])
    different_day_session = torch.tensor([[p.day != q.day and p.session != q.session for q in trials] for p in trials])
    positive = same & different_day_session
    negative = ~same
    eligible = positive.any(dim=1) & negative.any(dim=1)
    if not eligible.any():
        raise ValueError("The training fold has no eligible cross-day anchor.")

    difference_sq = (train[:, None] - train[None, :]).square()
    # The fixed reference scale puts both margins in comparable fold-local units.
    reference = difference_sq.sum(dim=2)[negative].median().clamp_min(1e-6)
    optimizer = torch.optim.AdamW(model.parameters(), lr=.03, weight_decay=0)
    for _ in range(EPOCHS):
        weights = model.weights()
        distance_sq = (difference_sq @ weights) / reference
        if method == "Siamese":
            pos_loss = mean_by_anchor(distance_sq, positive, eligible)
            negative_loss = (PAIR_MARGIN - distance_sq.clamp_min(1e-8).sqrt()).relu().square()
            loss = pos_loss + mean_by_anchor(negative_loss, negative, eligible)
        else:
            candidate = distance_sq[:, None, :]
            pos = distance_sq[:, :, None]
            semi_hard = negative[:, None, :] & (candidate > pos) & (candidate < pos + TRIPLET_MARGIN)
            nearest_semi_hard = candidate.expand_as(semi_hard).masked_fill(~semi_hard, torch.inf).amin(dim=2)
            nearest = distance_sq.masked_fill(~negative, torch.inf).amin(dim=1)
            chosen = torch.where(semi_hard.any(dim=2), nearest_semi_hard, nearest[:, None])
            losses = (distance_sq - chosen + TRIPLET_MARGIN).relu()
            loss = mean_by_anchor(losses, positive, eligible)
        loss = loss + PENALTY * weights.log().square().mean()
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
    diagnostics = {"eligible_anchors": int(eligible.sum()), "positive_pairs_directed": int(positive.sum()),
                   "negative_pairs_directed": int(negative.sum()), "final_loss": float(loss.detach())}
    return model.eval(), diagnostics


def normalized_features(values, native, encoder, reference_indices, fit_indices):
    aligned = align(values, native, reference_indices)
    x = torch.from_numpy(((aligned - encoder.center) / encoder.scale).astype(np.float32))
    raw = features(x)
    train = raw[fit_indices]
    scale = ((train.quantile(.75, dim=0) - train.quantile(.25, dim=0)) / 1.349).clamp_min(.05)
    return (raw - train.quantile(.5, dim=0)) / scale


def main():
    torch.set_num_threads(1)
    data = Path("data").resolve()
    encoder = ResCNN64Predictor(MODEL_DIR, [data])
    archive = training_trials(data, encoder, None)
    hardware = hardware_trials(data, encoder, archive)
    records, excluded = load_holdout(data, encoder, archive)
    december = [record.trial for record in records]
    trials = [*archive, *hardware, *december]
    a, h = len(archive), len(archive) + len(hardware)
    if len({row.id for row in trials}) != len(trials) or len({row.raw_hash for row in trials}) != len(trials):
        raise ValueError("Benchmark trial groups overlap.")
    paths = {}
    for path in sorted(data.rglob("trials/*/metadata.json"), key=lambda p: p.is_relative_to(data / "hardware")):
        meta = json.loads(path.read_text(encoding="utf-8-sig"))
        paths.setdefault(meta["trial_id"], path.parent)
    traces = [read_trace(paths[row.id]) for row in trials]
    baseline, exposure = (np.stack([trace[i] for trace in traces]) for i in (0, 1))
    levels = baseline_levels(baseline, traces)
    native = response(exposure, baseline, levels["median30"], "mixed")
    results = {}

    def calibration(indices):
        return [i for i in indices if archive[i].day <= CALIBRATION_END] or indices

    for anchor in ANCHORS:
        values = response(exposure, baseline, levels[anchor], "std_base")
        november = {method: [] for method in METHODS}
        for day in sorted({trial.day for trial in archive}):
            train = [i for i, trial in enumerate(archive) if trial.day != day]
            query = [i for i, trial in enumerate(archive) if trial.day == day]
            gallery, queries = [archive[i] for i in train], [archive[i] for i in query]
            if not ({row.label for row in gallery} & {row.label for row in queries}):
                continue
            f = normalized_features(values[:a], native[:a], encoder, calibration(train), train)
            for method in METHODS:
                model, _ = fit(f[train], gallery, method)
                with torch.inference_mode():
                    score = -torch.cdist(model(f[query]), model(f[train]))
                november[method].extend(ranks(queries, gallery, score, cross_session=True))

        indices = list(range(a))
        f = normalized_features(values, native, encoder, calibration(indices), indices)
        for method in METHODS:
            model, diagnostics = fit(f[:a], archive, method)
            with torch.inference_mode():
                z = model(f)
                scores = -torch.cdist(z, z)
                dec_scores = scores[h:, h:]
                results[f"{anchor}/{method}"] = {
                    "validation": summarize(november[method]),
                    "hardware": summarize(ranks(hardware, hardware, scores[a:h, a:h], cross_session=True)),
                    "december": evaluate_scores(records, dec_scores.tolist()),
                    "pairs": pair_metrics(dec_scores, december, cosine=False),
                    "weights": model.weights().tolist(), "training": diagnostics,
                }
        print(f"Finished {anchor}", flush=True)

    def order(name):
        row = results[name]["validation"]
        return row["macro_top1"], row["mrr"], row["top1"]

    picked = {method: max((f"{anchor}/{method}" for anchor in ANCHORS), key=order) for method in METHODS}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps({
        "archive": a, "hardware": len(hardware), "december": len(december), "excluded": excluded,
        "settings": {"epochs": EPOCHS, "pair_margin": PAIR_MARGIN, "triplet_margin": TRIPLET_MARGIN, "penalty": PENALTY},
        "selected_on_november": picked, "results": results,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, row in results.items():
        print(name, row["validation"]["top1"], row["hardware"]["top1"],
              row["december"]["cross_session"]["top1"], row["december"]["verification"]["top1"])
    print(OUTPUT)


if __name__ == "__main__":
    main()
