"""Use, train, or regenerate the report for the single RoboNose V5 model."""

import argparse
from dataclasses import replace
import json
from pathlib import Path

import torch

from models_v2.improve import ARCHIVE_NAMES, END, START, TEST_NAMES, Trial, fit, load, ranks, summarize
from models_v2.learned import GROUPED_CHECKPOINT, checkpoint_hash
from robonose_s3.rescnn64 import ResCNN64Predictor

from .december import TEST_DAYS, evaluate, figure_trials, load_holdout
from .encoder import TUNABLE_PREFIXES, TUNE_EPOCHS, TUNE_LR, VARIANTS, adapted_weights, fit_variant, load_model, vectors
from .final_report import export_examples, write_report
from .preprocessing import CORRECTOR, DEFAULT_CHECKPOINT, PIPELINE, inputs, prepare_exposure


MODEL_DIR = Path("models/rescnn64/20261119_053351_6b8717")
OUTPUT = DEFAULT_CHECKPOINT.parent


def clean_trials(root, encoder):
    manifest = json.loads((root / "provenance.json").read_text(encoding="utf-8"))
    trials, seen_ids, seen_hashes = [], set(), set()
    for row in manifest["retained"]:
        folder = (root / row["copy"]).resolve(strict=True)
        if not folder.is_relative_to(root):
            raise ValueError(f"Manifest points outside data_clean: {folder}")
        day = json.loads((folder / "metadata.json").read_text(encoding="utf-8-sig"))["started_at"][:10]
        if day >= TEST_DAYS[0]:
            continue
        baseline, exposure, info = inputs(folder, encoder)
        trial_id, digest = info["trial_id"], info["raw_sha256"]
        if (trial_id != row["trial_id"] or digest != row["sha256"]["raw.csv"] or trial_id in seen_ids
                or digest in seen_hashes or row["label"] not in encoder.labels):
            raise ValueError(f"Unexpected trial, hash or label in data_clean: {folder}")
        seen_ids.add(trial_id)
        seen_hashes.add(digest)
        trials.append(Trial(trial_id, digest, day, info["session_id"], row["label"], baseline, exposure))
    return trials


def training_trials(data, encoder, clean_root):
    if clean_root:
        return clean_trials(clean_root.resolve(strict=True), encoder)
    trials, _ = load(data, ARCHIVE_NAMES, encoder, exclude_root=data / "hardware", date_range=(START, END), input_reader=inputs)
    return trials


def hardware_trials(data, encoder, archive):
    references = encoder.references[0] if encoder.references else []
    ids = {row.id for row in archive} | {row["trial_id"] for row in references}
    hashes = {row.raw_hash for row in archive} | {row["raw_sha256"] for row in references}
    sessions = {row.session for row in archive}
    records, _ = load(data / "hardware", TEST_NAMES, encoder, input_reader=inputs)
    return [row for row in records if row.id not in ids and row.raw_hash not in hashes and row.session not in sessions]


def prepare(trials):
    return [replace(row, exposure=prepare_exposure(row.exposure)) for row in trials]


def score(queries, gallery, model):
    q = vectors(queries, model)
    g = q if gallery is queries else vectors(gallery, model)
    return ranks(queries, gallery, q @ g.T, cross_session=True)


def validate(encoder, trials, settings, epochs):
    results = {name: [] for name in VARIANTS}
    for day in sorted({row.day for row in trials}):
        train = [row for row in trials if row.day != day]
        query = [row for row in trials if row.day == day]
        if {row.label for row in train}.intersection(row.label for row in query):
            mlp = fit(encoder, train, settings, epochs, corrector_type=CORRECTOR)
            for name in VARIANTS:
                results[name].extend(score(query, train, fit_variant(encoder, train, mlp, name)))
            print(f"Validation {day} ({len(train)} train)", flush=True)
    return {name: summarize(rows) for name, rows in results.items()}


def render_report(output, encoder, test, checkpoint, metrics):
    examples = export_examples(output, encoder, test, checkpoint)
    print(write_report(output, metrics, examples), flush=True)


def regenerate_report(output, encoder, archive, data):
    checkpoint = output / DEFAULT_CHECKPOINT.name
    saved, _ = load_model(encoder, checkpoint)
    metrics = json.loads((output / "metrics.json").read_text(encoding="utf-8"))
    if (metrics["selected"] != PIPELINE or metrics["model_variant"] != saved["variant"]
            or {(row.id, row.raw_hash) for row in archive} != {tuple(row) for row in saved["training_trials"]}):
        raise ValueError("Training snapshot or metrics differ from the saved V5 checkpoint.")
    records, _ = load_holdout(data, encoder, archive)
    render_report(output, encoder, figure_trials(records), checkpoint, metrics)


def train(output, encoder, archive, data, clean_root):
    if any(row.day >= TEST_DAYS[0] for row in archive):
        raise ValueError("December recordings must never enter V5 training or model selection.")
    encoder.model.requires_grad_(False).eval()
    model_hash = checkpoint_hash(encoder.model_dir / "model.pt")
    settings_hash = checkpoint_hash(encoder.model_dir / "model.json")
    v2 = json.loads(GROUPED_CHECKPOINT.with_name("grouped_training_report.json").read_text(encoding="utf-8"))
    settings, epochs = v2["selected_settings"], v2["epochs"]
    prepared = prepare(archive)
    validation = validate(encoder, prepared, settings, epochs)
    if not all(row["queries"] for row in validation.values()):
        raise ValueError("Training data has no eligible cross-day validation queries.")
    choice = max(validation, key=lambda name: (validation[name]["macro_top1"], validation[name]["mrr"]))
    print(f"Selected on November validation: {choice}", flush=True)
    mlp = fit(encoder, prepared, settings, epochs, corrector_type=CORRECTOR)
    models = {name: fit_variant(encoder, prepared, mlp, name) for name in VARIANTS}
    # The reserved recordings are opened only after the configuration is fixed.
    reserved, excluded = load_holdout(data, encoder, archive)
    test = figure_trials(reserved)
    if len(test) != 10:
        raise ValueError("Expected 10 distinct illustration trials across December 1–4.")
    december = {name: evaluate(reserved, model) for name, model in models.items()}
    old_hardware = prepare(hardware_trials(data, encoder, archive))
    hardware = {name: summarize(score(old_hardware, old_hardware, model)) if old_hardware else summarize([])
                for name, model in models.items()}
    if any(p.grad is not None for p in encoder.model.parameters()) or checkpoint_hash(encoder.model_dir / "model.pt") != model_hash:
        raise RuntimeError("ResCNN64 changed during V5 training.")

    output.mkdir(parents=True, exist_ok=True)
    checkpoint = output / DEFAULT_CHECKPOINT.name
    selected, selected_cnn = models[choice]
    torch.save({"schema": 1, "selected": PIPELINE, "variant": choice, "encoder_sha256": model_hash, "settings_sha256": settings_hash,
                "stabilized": VARIANTS[choice][1], "encoder_adaptation": adapted_weights(selected_cnn) if VARIANTS[choice][0] else {},
                "corrector_options": {key: settings[key] for key in ("gain", "relative_context")},
                "training_trials": [(row.id, row.raw_hash) for row in archive], "weights": selected.state_dict()}, checkpoint)
    metrics = {"selected": PIPELINE, "model_variant": choice, "training_source": "data_clean" if clean_root else "archive",
               "training_trials": len(archive), "training_labels": len({row.label for row in archive}),
               "training_days": sorted({row.day for row in archive}),
               "model_parameters": sum(p.numel() for p in encoder.model.parameters()),
               "tuned_parameters": sum(v.numel() for v in adapted_weights(encoder.model).values()),
               "encoder_settings": {"epochs": TUNE_EPOCHS, "learning_rate": TUNE_LR, "layers": list(TUNABLE_PREFIXES)},
               "settings": {**settings, "epochs": epochs, "seed": 42},
               "validation": validation, "hardware": hardware, "december": december,
               "december_excluded": excluded, "december_valid_trials": len(reserved), "december_dates": list(TEST_DAYS)}
    (output / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    render_report(output, encoder, test, checkpoint, metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--clean-root", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--report-only", action="store_true", help="Regenerate the report with the saved checkpoint.")
    modes.add_argument("--inspect", type=Path, metavar="TRIAL_FOLDER", help="Export raw and processed signals for one trial.")
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT, help="Checkpoint for --inspect.")
    args = parser.parse_args()
    torch.set_num_threads(1)
    if args.inspect:
        folder = args.inspect.resolve(strict=True)
        encoder = ResCNN64Predictor(args.model_dir, [folder])
        metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8-sig"))
        baseline, exposure, info = inputs(folder, encoder)
        trial = Trial(info["trial_id"], info["raw_sha256"], metadata["started_at"][:10], info["session_id"],
                      metadata.get("name") or "Chưa đặt tên", baseline, exposure)
        output = args.output or Path("runtime/v5_inspect")
        export_examples(output, encoder, [trial], args.checkpoint)
        print(output, flush=True)
        return
    data = args.data.resolve(strict=True)
    encoder = ResCNN64Predictor(args.model_dir, [data / "hardware", *(data / day for day in TEST_DAYS)])
    archive = training_trials(data, encoder, args.clean_root)
    if not archive:
        raise ValueError("Training dataset has no compatible labeled recordings.")
    output = args.output or (Path("runtime/v5_clean") if args.clean_root else OUTPUT)
    if args.report_only:
        regenerate_report(output, encoder, archive, data)
    else:
        train(output, encoder, archive, data, args.clean_root)


if __name__ == "__main__":
    main()
