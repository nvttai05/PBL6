"""Train or replay four offline fusion designs without fitting on December."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from torch.nn.utils.rnn import pad_sequence

from models_v2.learned import checkpoint_hash, load_corrector
from models_v3 import IDENTITY_ARTIFACT
from models_v4 import IDENTITY_ARTIFACT as V4_ARTIFACT
from models_v4.identity import load as load_v4
from models_v5.benchmark_head_features import features
from models_v5.december import TEST_DAYS, load_holdout
from models_v5.final import MODEL_DIR, hardware_trials, training_trials
from robonose_s3.ensemble import fuse, midranks, normalize, tied
from robonose_s3.rescnn64 import ResCNN64Predictor
from scripts.benchmark_baseline_v5 import (
    GAS_INDEX, alignment_parameters, apply_alignment, baseline_levels, read_trace, response,
)
from scripts.benchmark_models_preprocessing import CALIBRATION_END
from scripts.benchmark_three_model_ensemble import calibration, cases, summarize


OUTPUT = Path("models/ensemble/learned_fusion")
METHODS = ("dms", "moe", "rerank", "rerank_evidence", "multi_rerank")
FRONTS = (("mean30", "log_a023"), ("median60", "std_base"), ("pre30", "std_base"))
EPOCHS = 250
L2 = .02
SCHEMA = 1


@dataclass
class Evidence:
    scores: np.ndarray
    query: np.ndarray
    core: np.ndarray
    detailed: np.ndarray
    multi: np.ndarray
    positive: np.ndarray


def gallery_z(values):
    center, scale = values.mean(axis=0), values.std(axis=0)
    return np.divide(values - center, scale, out=np.zeros_like(values), where=scale > 1e-7)


class FusionInputs:
    def __init__(self, encoder, trials, traces):
        self.trials = trials
        base, exposure = (np.stack([tr[i] for tr in traces]) for i in (0, 1))
        levels = baseline_levels(base, traces)
        self.native = response(exposure, base, levels["median30"], "mixed")
        self.fronts = [response(exposure, base, levels[anchor], mode) for anchor, mode in FRONTS]
        logged = base.copy()
        logged[:, GAS_INDEX] = np.log(logged[:, GAS_INDEX])
        self.baseline = logged
        gas = np.maximum(logged[:, GAS_INDEX].std(axis=-1), .001)
        self.shift = np.abs(np.log(levels["pre30"][:, GAS_INDEX, 0] /
                                   levels["median60"][:, GAS_INDEX, 0])) / gas
        self.near_valid = np.array([tr[4] is not None for tr in traces])
        self.context = torch.from_numpy(logged.reshape(-1, 6, 6, 10).mean(-1).astype("float32").reshape(-1, 36))
        self.encoder = encoder
        self.v3 = load_corrector(encoder, IDENTITY_ARTIFACT)
        v4, self.v4a, self.v4b = load_v4(encoder)
        self.weights = np.asarray(v4["fusion_weights"])
        self.hashes = {str(p): checkpoint_hash(p) for p in
                       (MODEL_DIR / "model.pt", MODEL_DIR / "model.json", IDENTITY_ARTIFACT, V4_ARTIFACT)}

    @torch.inference_mode()
    def matrices(self, indices=None, states=None):
        """Fit only on the given fold, or reuse the saved per-front transforms."""
        fitting = states is None
        if fitting:
            states = []
            early = [i for i in indices if self.trials[i].day <= CALIBRATION_END]
            if not early:
                raise ValueError("Fold has no early November alignment data.")
        all_scores, direct = [], []
        cnn = self.encoder.model.eval()
        for i, source in enumerate(self.fronts):
            if fitting:
                params = alignment_parameters(source, self.native, early)
            else:
                params = tuple(np.asarray(row) for row in states[i]["alignment"])
            aligned = apply_alignment(source, params)
            x = torch.from_numpy(((aligned - self.encoder.center) / self.encoder.scale).astype("float32"))
            z3 = cnn.encode(self.v3(self.context, x))
            views = (cnn.encode(x), cnn.encode(self.v4a(self.context, x)), cnn.encode(self.v4b(self.context, x)))
            sv = np.stack([(v @ v.T).clamp(-1, 1).numpy() for v in views], axis=-1)
            f36 = features(x)
            if fitting:
                quartiles = f36[indices].quantile(torch.tensor([.25, .5, .75]), dim=0)
                center = quartiles[1]
                scale = ((quartiles[2] - quartiles[0]) / 1.349).clamp_min(.05)
                states.append({"alignment": [row.tolist() for row in params],
                               "center": center.tolist(), "scale": scale.tolist()})
            else:
                center = torch.tensor(states[i]["center"])
                scale = torch.tensor(states[i]["scale"])
            f36 = (f36 - center) / scale
            sf = -torch.cdist(f36, f36).numpy()
            all_scores.append(np.stack(((z3 @ z3.T).clamp(-1, 1).numpy(), sv @ self.weights, sf), axis=-1))
            direct.append(sv[..., 0])
        native = np.stack([all_scores[i][..., i] for i in range(3)], axis=-1)
        return native, np.concatenate(all_scores, axis=-1), direct[1], direct[2], f36.numpy(), states

    def evidence(self, case, matrices):
        native, pool, raw_v4, raw_near, f36, _ = matrices
        q, g = case.query, list(case.gallery)
        scores = native[q, g]
        z = normalize(scores, "gallery_zscore")
        ranks = np.column_stack([1 / midranks(column) for column in scores.T])
        margins = np.diff(np.sort(z, axis=0)[-2:], axis=0)[0]
        raw = gallery_z(raw_v4[q, g])
        near = gallery_z(raw_near[q, g])
        delta = np.square(f36[q] - f36[g]).reshape(-1, 6, 6).sum(axis=2)
        share = delta[:, 1] / np.maximum(delta.sum(axis=1), 1e-7)
        best_f36 = np.argmax(scores[:, 2])
        best_v4 = np.argmax(scores[:, 1])
        reliability = np.r_[margins, np.log1p(self.shift[q]), self.near_valid[q],
                            share[best_f36], float(np.argmax(raw) == best_v4)]
        core = np.column_stack((z, ranks))
        detailed = np.column_stack((core, raw - z[:, 1], gallery_z(-delta[:, 1]),
                                    z[:, 2] * np.log1p(self.shift[q]), z[:, 2] * share[best_f36]))
        # Six crossed configurations complement the native three. Scaling the
        # crossed CNN columns limits their aggregate leverage under L2.
        crossed_cnn = gallery_z(pool[q, g][:, [1, 3, 6, 7]]) / 2
        crossed_f36 = gallery_z(pool[q, g][:, [2, 5]]) / np.sqrt(2)
        multi = np.column_stack((detailed, near, crossed_cnn, crossed_f36))
        label = self.trials[q].label
        positive = np.asarray([label is not None and self.trials[i].label == label for i in g])
        return Evidence(scores, reliability, core, detailed, multi, positive)


class Inputs(FusionInputs):
    def __init__(self, data):
        encoder = ResCNN64Predictor(MODEL_DIR, [data])
        archive = training_trials(data, encoder, None)
        hardware = hardware_trials(data, encoder, archive)
        december, self.excluded = load_holdout(data, encoder, [*archive, *hardware])
        self.trials = [*archive, *hardware, *(row.trial for row in december)]
        self.train = list(range(len(archive)))
        if not archive or any(row.day >= TEST_DAYS[0] for row in archive):
            raise ValueError("Fusion training requires the November archive only.")
        if len({row.raw_hash for row in self.trials}) != len(self.trials):
            raise ValueError("Duplicate raw input across protocols.")
        archive_ids = {t.id for t in archive}
        archive_hashes = {t.raw_hash for t in archive}
        self.reference_overlap = sum(
            r["trial_id"] in archive_ids or r["raw_sha256"] in archive_hashes
            for r in (encoder.references[0] if encoder.references else [])
        )
        hw = list(range(len(archive), len(archive) + len(hardware)))
        roles = {len(archive) + len(hardware) + i: row.role for i, row in enumerate(december)}
        gallery = [i for i in roles if roles[i] != "verification"]
        self.protocols = {
            "november_hardware": cases(self.trials, hw, hw, "november_hardware", cross_session=True),
            "december_cross": cases(self.trials, [i for i in roles if roles[i] == "ordinary"],
                                    gallery, "december_cross", cross_session=True),
            "december_verify": cases(self.trials, [i for i in roles if roles[i] == "verification"],
                                     [i for i in roles if roles[i] == "registration"], "december_verify"),
        }
        paths = {}
        for path in sorted(data.rglob("trials/*/metadata.json"), key=lambda p: p.is_relative_to(data / "hardware")):
            item = json.loads(path.read_text(encoding="utf-8-sig"))
            paths.setdefault(item["trial_id"], path)
        traces = []
        for row in self.trials:
            folder = paths[row.id].parent
            if checkpoint_hash(folder / "raw.csv") != row.raw_hash:
                raise ValueError(f"Unexpected raw data for {row.id}")
            traces.append(read_trace(folder))
        super().__init__(encoder, self.trials, traces)
        self.archive_manifest = [{"id": t.id, "day": t.day, "session": t.session, "raw": t.raw_hash,
                                  "metadata": checkpoint_hash(paths[t.id])} for t in archive]


def candidate_features(row, method):
    if method == "rerank":
        return row.core
    if method == "rerank_evidence":
        return row.detailed
    return row.multi


def listwise_loss(scores, positive, valid):
    return (scores.masked_fill(~valid, -torch.inf).logsumexp(1) -
            scores.masked_fill(~positive, -torch.inf).logsumexp(1)).mean()


def expert_winners(scores):
    return np.stack([midranks(column) == 1 for column in scores.T], axis=1)


def train_model(method, rows):
    """Use the same query weight for every list, regardless of gallery size."""
    query = method in ("dms", "moe")
    moe = method == "moe"
    center = scale = None
    positive = pad_sequence([torch.from_numpy(r.positive) for r in rows], batch_first=True)
    valid = pad_sequence([torch.ones(len(r.positive), dtype=torch.bool) for r in rows], batch_first=True)
    if query:
        x = torch.tensor(np.stack([r.query for r in rows]), dtype=torch.float32)
        center, scale = x.mean(dim=0), x.std(dim=0, unbiased=False).clamp_min(.05)
        x = (x - center) / scale
        model = nn.Linear(x.shape[-1], 3)
        if moe:
            scores = pad_sequence([torch.tensor(r.core[:, :3], dtype=torch.float32) for r in rows], batch_first=True)
        else:
            targets = torch.tensor(np.stack([(expert_winners(r.scores) & r.positive[:, None]).any(axis=0)
                                             for r in rows]), dtype=torch.float32)
    else:
        x = pad_sequence([torch.tensor(candidate_features(r, method), dtype=torch.float32) for r in rows],
                         batch_first=True)
        model = nn.Linear(x.shape[-1], 1, bias=False)
    nn.init.zeros_(model.weight)
    if model.bias is not None:
        nn.init.zeros_(model.bias)
    optimizer = torch.optim.Adam(model.parameters(), lr=.035)
    for _ in range(EPOCHS):
        optimizer.zero_grad()
        output = model(x)
        if moe:
            loss = listwise_loss((scores * output.softmax(-1)[:, None, :]).sum(-1), positive, valid)
        elif query:
            loss = F.binary_cross_entropy_with_logits(output, targets)
        else:
            loss = listwise_loss(output.squeeze(-1), positive, valid)
        (loss + L2 * model.weight.square().sum()).backward()
        optimizer.step()
    return {"weight": model.weight.detach().tolist(),
            "bias": model.bias.detach().tolist() if query else None,
            "center": center.tolist() if query else None, "scale": scale.tolist() if query else None}


def predict(method, state, row):
    weight = np.asarray(state["weight"])
    if method in ("dms", "moe"):
        x = (row.query - state["center"]) / state["scale"]
        logits = weight @ x + state["bias"]
        if method == "dms":
            chosen = int(logits.argmax())
            return row.scores[:, chosen], {"expert": ("v3", "v4", "features36")[chosen]}
        alpha = np.exp(logits - logits.max())
        alpha /= alpha.sum()
        return row.core[:, :3] @ alpha, {"weights": alpha.tolist()}
    return candidate_features(row, method) @ weight[0], {}


def folds(inputs):
    archive = inputs.train
    trials = inputs.trials
    for day in sorted({trials[i].day for i in archive}):
        held = [i for i in archive if trials[i].day == day]
        held_sessions = {trials[i].session for i in held}
        train = [i for i in archive if trials[i].day != day and trials[i].session not in held_sessions]
        batch = cases(trials, held, train, "oof", cross_session=True)
        if batch:
            yield day, train, batch


def fit(inputs):
    rows, sizes = [], {}
    for day, indices, batch in folds(inputs):
        matrices = inputs.matrices(indices=indices)
        rows.extend(inputs.evidence(case, matrices) for case in batch)
        sizes[day] = len(batch)
    if not rows:
        raise ValueError("No archive queries with matching identities outside the held day.")
    models = {method: train_model(method, rows) for method in METHODS}
    matrices = inputs.matrices(indices=inputs.train)
    fixed = calibration(matrices[0], inputs.trials, inputs.train)["fixed_zscore"]
    bundle = {"schema": SCHEMA, "base_sha256": inputs.hashes, "archive_manifest": inputs.archive_manifest,
              "models": models, "fronts": matrices[-1], "fixed": [x.tolist() for x in fixed],
              "oof_queries_by_day": sizes, "epochs": EPOCHS, "l2": L2}
    return bundle, matrices


def outcome(case, trials, scores, detail):
    rank = midranks(scores)
    query = trials[case.query]
    related = np.array([trials[j].label == query.label for j in case.gallery])
    winner = next((trials[j] for k, j in enumerate(case.gallery) if rank[k] == 1), None)
    hit, miss = scores[related, None], scores[None, ~related]
    ties = tied(hit, miss)
    return {"uuid": query.id, "label": query.label, "day": query.day,
            "winner": winner.id if winner else None, "prediction": winner.label if winner else None,
            "correct": winner is not None and winner.label == query.label,
            "reciprocal_rank": 1 / rank[related].min(), "query_auc": float(((hit > miss) * ~ties + .5 * ties).mean()),
            "state": "RANKED" if winner else "TIED", **detail}


def evaluate_bundle(inputs, bundle, matrices):
    members = bundle["models"]
    if not members or set(members) - set(METHODS):
        raise ValueError("Unsupported learned fusion checkpoint members.")
    results = {}
    for protocol, batch in inputs.protocols.items():
        rows = {}
        for case in batch:
            row = inputs.evidence(case, matrices)
            methods = {name: predict(name, state, row) for name, state in members.items()}
            if "fixed" in bundle:
                methods.update({name: (row.scores[:, i], {})
                                for i, name in enumerate(("v3", "v4", "features36"))})
                for name, mode, weights in (
                    ("rrf", "rrf", (1/3, 1/3, 1/3)),
                    ("equal_minmax", "gallery_minmax", (1/3, 1/3, 1/3)),
                    ("gallery_z_15_57_28", "gallery_zscore", (.15, .57, .28)),
                    ("fixed_z_32_1_67", "fixed_zscore", (.32, .01, .67)),
                    ("fixed_z_8_66_26", "fixed_zscore", (.08, .66, .26)),
                ):
                    fused, _, _ = fuse(row.scores, mode, weights=weights, calibration=bundle["fixed"])
                    methods[name] = fused, {}
            for name, (scores, detail) in methods.items():
                rows.setdefault(name, []).append(outcome(case, inputs.trials, scores, detail))
        results[protocol] = {name: {"metrics": summarize(items), "queries": items}
                             for name, items in rows.items()}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, default=OUTPUT, help="New experiment directory")
    mode.add_argument("--evaluate", type=Path, help="Replay a saved checkpoint without fitting")
    args = parser.parse_args()
    if not args.evaluate and args.output.exists():
        parser.error("--output already exists; use a new directory or --evaluate.")
    torch.set_num_threads(1)
    torch.manual_seed(0)
    inputs = Inputs(args.data.resolve(strict=True))
    if args.evaluate:
        bundle = torch.load(args.evaluate, weights_only=True, map_location="cpu")
        if bundle["schema"] != SCHEMA or bundle["base_sha256"] != inputs.hashes:
            raise ValueError("Incompatible fusion checkpoint or changed base models.")
        matrices = inputs.matrices(states=bundle["fronts"])
    else:
        bundle, matrices = fit(inputs)
    results = evaluate_bundle(inputs, bundle, matrices)
    summary = {name: {method: [item["metrics"]["top1"], item["metrics"]["n"],
                               round(item["metrics"]["mrr"], 4)] for method, item in result.items()}
               for name, result in results.items()}
    print(json.dumps(summary, ensure_ascii=True))
    if not args.evaluate:
        args.output.mkdir(parents=True)
        torch.save(bundle, args.output / "checkpoint.pt")
        report = {"oof_queries_by_day": bundle["oof_queries_by_day"],
                  "archive_reference_overlap": inputs.reference_overlap, "results": results}
        (args.output / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                 encoding="utf-8")


if __name__ == "__main__":
    main()
