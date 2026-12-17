"""Preprocess and compare finalized raw trials using one split fusion checkpoint."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import uuid

import numpy as np
import torch

from models_v5.final import MODEL_DIR
from robonose_s3.ensemble import MEMBERS, fuse, midranks
from robonose_s3.rescnn64 import ResCNN64Predictor, prepare_trial
from scripts.benchmark_baseline_v5 import read_trace
from scripts.benchmark_learned_ensemble import METHODS, SCHEMA, FusionInputs, predict
from scripts.benchmark_robust_ensemble import score_case
from scripts.benchmark_three_model_ensemble import Case


@dataclass(frozen=True)
class Trial:
    id: str
    label: str | None = None


def read_comparison_trial(encoder, folder):
    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8-sig"))
    if not isinstance(metadata, dict) or not metadata.get("export_finalized"):
        raise ValueError(f"Trial export is not finalized: {folder}")
    _, info = prepare_trial(folder, baseline_warn=encoder.settings.get("baseline_warn", False),
                            compatibility=encoder.artifact.get("compatibility"))
    return Trial(info["trial_id"]), read_trace(folder), info


def check_bundle(inputs, bundle):
    expected = bundle["base_sha256"]
    if bundle["schema"] != SCHEMA or len(expected) != len(inputs.hashes) or {
        Path(p).name: h for p, h in expected.items()
    } != {Path(p).name: h for p, h in inputs.hashes.items()}:
        raise ValueError("Fusion checkpoint does not match the installed base artifacts.")


def prepare_comparison(query, gallery, bundle):
    """Load the raw inputs and apply the alignment and feature scalers saved in the bundle."""
    folders = [Path(path).resolve(strict=True) for path in (query, *gallery)]
    if len(folders) < 3:
        raise ValueError("Supply a query and at least two candidate trial folders.")
    encoder = ResCNN64Predictor(MODEL_DIR, list(dict.fromkeys(path.parent for path in folders)))
    trials, traces, warnings = [], [], {}
    seen_ids, seen_hashes = set(), set()
    for folder in folders:
        trial, trace, info = read_comparison_trial(encoder, folder)
        uid, digest = info["trial_id"], info["raw_sha256"]
        if uid in seen_ids or digest in seen_hashes:
            raise ValueError(f"Duplicate trial UUID or raw data: {folder}")
        seen_ids.add(uid)
        seen_hashes.add(digest)
        trials.append(trial)
        traces.append(trace)
        warnings[uid] = info["warnings"]
    inputs = FusionInputs(encoder, trials, traces)
    check_bundle(inputs, bundle)
    matrix = inputs.matrices(states=bundle["fronts"])
    return inputs, Case(0, tuple(range(1, len(trials))), "comparison"), matrix, warnings


def compare_fixed_pairs(checkpoint, reference_id, candidate_ids, encoder, *, resolve_trial=None):
    """Evaluate each pair in isolation with the frozen Fixed Z calibration."""
    candidates = [str(uuid.UUID(str(value).strip())) for value in candidate_ids]
    if not candidates:
        raise ValueError("At least one candidate is required")
    if len(set(candidates)) != len(candidates):
        raise ValueError("Candidate UUIDs must be unique")
    bundle = torch.load(checkpoint, weights_only=True, map_location="cpu")
    preset = bundle["preset"]
    if preset["normalization"] != "fixed_zscore":
        raise ValueError("Independent comparisons require a frozen Fixed Z checkpoint.")
    if encoder.model_dir != MODEL_DIR.resolve():
        encoder = ResCNN64Predictor(MODEL_DIR, encoder.resolver.roots)
    resolve = encoder.resolver.resolve if resolve_trial is None else resolve_trial
    reference, trace, info = read_comparison_trial(encoder, resolve(reference_id))
    pairs, skipped = [], []
    for order, candidate_id in enumerate(candidates, 1):
        try:
            candidate, candidate_trace, candidate_info = read_comparison_trial(encoder, resolve(candidate_id))
            if candidate.id != candidate_id:
                raise ValueError("Candidate UUID does not match the saved trial.")
            if candidate.id == reference.id or candidate_info["raw_sha256"] == info["raw_sha256"]:
                raise ValueError("Mẫu đối sánh trùng với mẫu tham chiếu.")
        except (OSError, ValueError) as error:
            skipped.append({"candidate_id": candidate_id, "reason": str(error)})
            continue
        inputs = FusionInputs(encoder, [reference, candidate], [trace, candidate_trace])
        check_bundle(inputs, bundle)
        raw = inputs.matrices(states=bundle["fronts"])[0][0, 1]
        scores, _, _ = fuse(raw[None, :], "fixed_zscore", weights=preset["weights"], calibration=bundle["fixed"])
        pairs.append({"candidate_id": candidate.id, "input_order": order, "score": float(scores[0]),
                      "components": dict(zip(MEMBERS, map(float, raw), strict=True)),
                      "warnings": candidate_info["warnings"]})
    return {"reference_id": reference.id, "reference_warnings": info["warnings"], "pairs": pairs,
            "score_kind": "fixed_zscore", "weights": dict(zip(MEMBERS, map(float, preset["weights"]), strict=True)),
            "skipped_candidates": skipped, "status": "SCORED" if pairs else "UNAVAILABLE"}


def compare_trials(checkpoint, query, gallery):
    bundle = torch.load(checkpoint, weights_only=True, map_location="cpu")
    inputs, case, matrix, warnings = prepare_comparison(query, gallery, bundle)
    if "preset" in bundle:
        [(name, (scores, detail))] = score_case(inputs, case, matrix, bundle).items()
    else:
        members = bundle.get("models", {})
        if len(members) != 1 or next(iter(members)) not in METHODS:
            raise ValueError("Select one split ensemble checkpoint.")
        [(name, state)] = members.items()
        scores, detail = predict(name, state, inputs.evidence(case, matrix))
    if not np.isfinite(scores).all():
        raise ValueError("Fusion returned a nonfinite score.")
    ranks = midranks(scores)
    candidates = [inputs.trials[i].id for i in case.gallery]
    order = sorted(range(len(candidates)), key=lambda i: (ranks[i], candidates[i]))
    winner = candidates[order[0]] if ranks[order[0]] == 1 else None
    return {
        "model": name, "query_uuid": inputs.trials[case.query].id, "winner_uuid": winner,
        "state": "RANKED" if winner else "TIED", **detail,
        "ranking": [{"uuid": candidates[i], "score": float(scores[i]), "rank": float(ranks[i])}
                    for i in order],
        "near_exposure_valid": dict(zip((trial.id for trial in inputs.trials),
                                         inputs.near_valid.tolist(), strict=True)),
        "warnings": warnings,
    }


def main(checkpoint):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", type=Path, required=True, help="Trial directory with raw.csv and metadata.json")
    parser.add_argument("--gallery", type=Path, nargs="+", required=True, help="Two or more enrolled trial directories")
    args = parser.parse_args()
    torch.set_num_threads(1)
    result = compare_trials(checkpoint, args.query, args.gallery)
    print(json.dumps(result, indent=2))
