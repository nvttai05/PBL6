"""Compare baseline transforms with the released ResCNN64 and MLP V5 weights."""

import csv
from itertools import combinations, product
import json
from pathlib import Path

import numpy as np
import torch

from models_v2.improve import ranks, summarize
from models_v3.smoothing import KERNELS
from models_v5.december import TEST_DAYS, evaluate_scores, figure_trials, load_holdout
from models_v5.encoder import load_model
from models_v5.final import MODEL_DIR, hardware_trials, training_trials
from models_v5.final_report import plot_signals
from models_v5.preprocessing import GAS_INDEX, KEYS
from robonose_s3.rescnn64 import ResCNN64Predictor, _values


OUTPUT = Path("runtime/benchmark_baseline_v5")
ANCHORS = ("mean30", "median30", "trim30", "mean60", "median60", "trim60", "pre30")
MODES = ("mixed", "difference", "relative", "log", "std_exp", "std_base", "mad_base", "iqr_base")
# Voltage floors use two ADC counts. Gas is in log units and RH in percentage points.
DISPERSION_FLOOR = np.array([.000375] * 4 + [.001, .05])[None, :, None]


def read_trace(folder):
    with (folder / "raw.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle, strict=True))
    baseline = [row for row in rows if row["phase"] == "BASELINE"]
    exposure = [row for row in rows if row["phase"] == "EXPOSURE"]
    zero = float(exposure[0]["mono_s"])
    pre = [row for row in rows if row["phase"] in ("BASELINE", "WAIT_EXPOSURE")
           and zero - 30 <= float(row["mono_s"]) < zero]
    usable = (len(pre) >= 24 and all(row["air_path_commanded"] == exposure[0]["air_path_commanded"]
                                    for row in pre))
    try:
        values = _values(pre, "PRE_EXPOSURE") if usable else None
    except ValueError:
        values = None
    return (
        _values(baseline, "BASELINE"), _values(exposure, "EXPOSURE"),
        np.array([float(row["mono_s"]) - zero for row in baseline]),
        np.array([float(row["mono_s"]) - zero for row in exposure]),
        (np.median(values, axis=-1), values) if values is not None else None,
    )


def drift_slope(values, method):
    now = np.arange(values.shape[-1])
    if method == "ols":
        centered = now - now.mean()
        return (values @ centered) / (centered @ centered)
    left, right = np.triu_indices(len(now), k=1)
    return np.median((values[:, right] - values[:, left]) / (right - left), axis=1)


def baseline_levels(baseline, traces):
    levels = {}
    for window in (30, 60):
        values = baseline[:, :, -window:]
        trim = window // 10
        levels[f"mean{window}"] = values.mean(axis=-1)
        levels[f"median{window}"] = np.median(values, axis=-1)
        levels[f"trim{window}"] = np.sort(values, axis=-1)[:, :, trim:-trim].mean(axis=-1)
    levels["pre30"] = np.stack([trace[4][0] if trace[4] is not None else default
                                 for trace, default in zip(traces, levels["median30"], strict=True)])
    levels["pre_gas"] = levels["median30"].copy()
    levels["pre_gas"][:, GAS_INDEX] = levels["pre30"][:, GAS_INDEX]
    for method, gated in product(("ols", "theil"), (False, True)):
        predicted = []
        for trace, level, fallback in zip(traces, levels["pre30"], levels["median30"], strict=True):
            if trace[4] is None:
                predicted.append(np.repeat(fallback[:, None], 120, axis=1))
                continue
            values = trace[4][1]
            slope = drift_slope(values, method)
            if gated:
                early, late = (drift_slope(half, method) for half in np.array_split(values, 2, axis=-1))
                slope = np.where((early * late > 0) & (np.abs(slope) * 60 >= .005 * np.abs(level)), slope, 0)
            limit = .02 * np.abs(level[:, None])
            predicted.append(level[:, None] + np.clip(slope[:, None] * trace[3], -limit, limit))
        levels[f"trend_{method}{'_gated' if gated else ''}"] = np.stack(predicted)
    return {name: level[:, :, None] if level.ndim == 2 else level for name, level in levels.items()}


def response(exposure, baseline, level, mode):
    result = exposure - level
    gas = GAS_INDEX
    if mode == "difference":
        return result
    if mode in ("relative", "relative_a023"):
        channels = slice(0, 5) if mode == "relative" else [0, 2, 3]
        result[:, channels] /= level[:, channels]
        if mode == "relative_a023":
            result[:, gas] = np.log(exposure[:, gas] / level[:, gas])
        return result
    if mode in ("log", "log_a023"):
        channels = slice(0, 5) if mode == "log" else [0, 2, 3, GAS_INDEX]
        result[:, channels] = np.log(exposure[:, channels] / level[:, channels])
        return result
    result[:, gas] = np.log(exposure[:, gas] / level[:, gas])
    if mode == "mixed":
        return result
    values = (exposure if mode == "std_exp" else baseline).copy()
    values[:, gas] = np.log(values[:, gas])
    if mode.startswith("std"):
        dispersion = values.std(axis=-1, keepdims=True)
    elif mode == "mad_base":
        dispersion = 1.4826 * np.median(np.abs(values - np.median(values, axis=-1, keepdims=True)),
                                        axis=-1, keepdims=True)
    else:
        low, high = np.quantile(values, [.25, .75], axis=-1, keepdims=True)
        dispersion = (high - low) / 1.349
    return result / np.maximum(dispersion, DISPERSION_FLOOR)


def alignment_parameters(source, reference, training):
    a, b, c = np.quantile(source[training], [.25, .5, .75], axis=(0, 2))
    x, y, z = np.quantile(reference[training], [.25, .5, .75], axis=(0, 2))
    gain = np.divide(z - x, c - a, out=np.zeros_like(b), where=c - a > 1e-10)
    return b, gain, y


def apply_alignment(source, parameters):
    center, gain, target = parameters
    return (source - center[None, :, None]) * gain[None, :, None] + target[None, :, None]


def align(source, reference, training):
    """Map the candidate's median and IQR to the native units expected by the encoder."""
    return apply_alignment(source, alignment_parameters(source, reference, training))


def encode(values, baseline, encoder, model, smoothing, mlp):
    corrector, cnn = model
    x = torch.from_numpy(((values - encoder.center) / encoder.scale).astype(np.float32))
    if smoothing != "none":
        # Match the repository filter's unchanged edge points and double-precision weighted sum.
        weights = torch.tensor(KERNELS[smoothing], dtype=torch.float64)
        radius = len(weights) // 2
        x[..., radius:-radius] = x.double().unfold(-1, len(weights), 1) @ weights
    with torch.inference_mode():
        if mlp:
            x = corrector(baseline, x)
        embedding = torch.cat([cnn.encode(batch) for batch in x.split(32)])
    if not torch.isfinite(embedding).all():
        raise ValueError("Non-finite embedding")
    return embedding, x


def pair_metrics(matrix, trials, *, cross_day=False, cosine=True):
    same, different = [], []
    for i, j in combinations(range(len(trials)), 2):
        a, b = trials[i], trials[j]
        if a.session == b.session or (cross_day and a.day == b.day):
            continue
        (same if a.label == b.label else different).append(float(matrix[i, j]))
    pos, neg = np.array(same), np.array(different)
    difference = pos[:, None] - neg
    threshold = np.sort(pos)[len(pos) // 2]
    return {"auc": float(np.mean((difference > 0) + .5 * (difference == 0))),
            "positive": len(pos), "negative": len(neg),
            "pos80": int(sum(pos >= .80)) if cosine else None,
            "neg80": int(sum(neg >= .80)) if cosine else None,
            "fpr_at_half": float(np.mean(neg >= threshold)), "tpr_at_half": float(np.mean(pos >= threshold))}


def main():
    torch.set_num_threads(1)
    data = Path("data").resolve()
    encoder = ResCNN64Predictor(MODEL_DIR, [data])
    saved, model = load_model(encoder)
    archive = training_trials(data, encoder, None)
    hardware = hardware_trials(data, encoder, archive)
    december, excluded = load_holdout(data, encoder, archive)
    trials = [*archive, *hardware, *(row.trial for row in december)]
    paths = {}
    for path in sorted(data.rglob("trials/*/metadata.json"),
                       key=lambda path: path.is_relative_to(data / "hardware")):
        meta = json.loads(path.read_text(encoding="utf-8-sig"))
        paths.setdefault(meta["trial_id"], path.parent)
    traces = [read_trace(paths[row.id]) for row in trials]
    baseline = np.stack([trace[0] for trace in traces])
    exposure = np.stack([trace[1] for trace in traces])
    features = torch.stack([row.baseline for row in trials])
    levels = baseline_levels(baseline, traces)
    native = response(exposure, baseline, levels["median30"], "mixed")
    a, h = len(archive), len(archive) + len(hardware)
    all_archive = np.arange(a)
    folds = [(np.flatnonzero([row.day != day for row in archive]),
              np.flatnonzero([row.day == day for row in archive]))
             for day in sorted({row.day for row in archive})]
    archive_scores = list(zip([[archive[i] for i in query] for _, query in folds],
                              [[archive[i] for i in train] for train, _ in folds], strict=True))
    output = {"checkpoint": saved["variant"], "archive_trials": a, "hardware_trials": len(hardware),
              "december_trials": len(december), "excluded_december": excluded,
              "pre_fallback": [row.id for row, trace in zip(trials, traces, strict=True) if trace[4] is None],
              "candidates": {}}
    trio = [next(i for i, row in enumerate(december) if row.trial.id.startswith(prefix))
            for prefix in ("72e8f501", "031ec545", "2c98945e")]

    def run(anchor, mode, smoothing, mlp):
        name = f"{anchor}.{mode}.{smoothing}.{'mlp' if mlp else 'cnn'}"
        values = response(exposure, baseline, levels[anchor], mode)
        # Mixed deltas are already in native V / log ratio / RH units.
        calibration = mode != "mixed"
        mapped = align(values, native, all_archive) if calibration else values
        embedding, _ = encode(mapped, features, encoder, model, smoothing, mlp)
        november = []
        for (train, query), (query_trials, gallery_trials) in zip(folds, archive_scores, strict=True):
            z = embedding[:a]
            if calibration:
                fold_data = align(values[:a], native[:a], train)
                z, _ = encode(fold_data, features[:a], encoder, model, smoothing, mlp)
            november.extend(ranks(query_trials, gallery_trials, z[query] @ z[train].T, cross_session=True))
        dec_z = embedding[h:]
        matrix = (dec_z @ dec_z.T).clamp(-1, 1)
        hw = embedding[a:h]
        hw_score = summarize(ranks(hardware, hardware, hw @ hw.T, cross_session=True))
        result = evaluate_scores(december, matrix.tolist())
        dec_trials = [row.trial for row in december]
        output["candidates"][name] = {
            "archive": summarize(november), "hardware": hw_score, "december": result,
            "december_to_archive": summarize(ranks(dec_trials, archive, dec_z @ embedding[:a].T, cross_session=True)),
            "pairs": pair_metrics(matrix, dec_trials), "cross_day_pairs": pair_metrics(matrix, dec_trials, cross_day=True),
            "tai_trio": [float(matrix[i, j]) for i, j in combinations(trio, 2)],
        }
        return name

    official = run("median30", "mixed", "light3", True)
    v1 = run("median30", "mixed", "none", False)
    run("median30", "mixed", "light3", False)
    for mlp in (False, True):
        for anchor, mode in product(ANCHORS, MODES):
            name = f"{anchor}.{mode}.light3.{'mlp' if mlp else 'cnn'}"
            if name not in output["candidates"]:
                run(anchor, mode, "light3", mlp)
        for anchor in ("trend_ols", "trend_ols_gated", "trend_theil", "trend_theil_gated"):
            run(anchor, "mixed", "light3", mlp)
        for anchor, mode in product(("median30", "pre_gas"), ("mixed", "relative_a023", "log_a023")):
            if anchor != "median30" or mode != "mixed":
                run(anchor, mode, "light3", mlp)
        print(f"Finished core sweep, MLP={mlp}: {len(output['candidates'])} configurations", flush=True)

    def order(name):
        row = output["candidates"][name]["archive"]
        return row["macro_top1"], row["mrr"], row["top1"]

    semifinal = sorted(output["candidates"], key=order, reverse=True)[:5]
    for name in semifinal:
        anchor, mode, _, head = name.split(".")
        for smoothing in ("none", "sg5_half"):
            candidate = f"{anchor}.{mode}.{smoothing}.{head}"
            if candidate not in output["candidates"]:
                run(anchor, mode, smoothing, head == "mlp")
    chosen = max(output["candidates"], key=order)
    illustrated = max((name for name in output["candidates"] if not name.startswith("median30.mixed.")), key=order)
    output.update(v1=v1, v5=official, selected_on_archive=chosen, illustrated_alternative=illustrated)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "metrics.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    anchor, mode, smoothing, head = illustrated.split(".")
    values = response(exposure, baseline, levels[anchor], mode)
    mapped = align(values, native, all_archive) if mode != "mixed" else values
    _, candidate = encode(mapped, features, encoder, model, smoothing, head == "mlp")
    _, reference = encode(native, features, encoder, model, "light3", True)
    indices = {row.id: i for i, row in enumerate(trials)}
    for number, row in enumerate(figure_trials(december), 1):
        i = indices[row.id]
        b, e, tb, te, _ = traces[i]
        stem = OUTPUT / f"mau_{number:02d}"
        label = f"{row.label} · {row.day} · {row.id[:8]}"
        plot_signals(stem.with_name(stem.name + "_raw.png"), label, te, e,
                     ("V", "V", "V", "V", "Ω", "%RH"), baseline_time=tb, baseline=b)
        for suffix, name, tensor in (("v5", official, reference), ("ung_vien", illustrated, candidate)):
            plot_signals(stem.with_name(stem.name + f"_{suffix}.png"), f"{label} · {name}", te,
                         tensor[i].numpy(), ("Chuẩn hóa",) * len(KEYS))
    print(f"{len(output['candidates'])} configurations. November selection: {chosen}. {OUTPUT}", flush=True)


if __name__ == "__main__":
    main()
