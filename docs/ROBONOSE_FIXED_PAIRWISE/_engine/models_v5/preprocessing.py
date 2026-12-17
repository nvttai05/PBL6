"""Canonical V5 median/light3 preprocessing for recorded trials."""

import csv
from functools import partial
from pathlib import Path

import numpy as np
import torch

from models_v2.learned import BaselineCorrector, checkpoint_hash
from models_v3.identity import filter_exposure
from robonose_s3.rescnn64 import MODEL_CHANNELS, prepare_trial


PIPELINE = "v5_median_light3"
DEFAULT_CHECKPOINT = Path(__file__).parent / "bao_cao" / "final" / "model_v5_final.pt"
CORRECTOR = partial(BaselineCorrector, input_features=48)
PAIR_START, PAIR_END = np.triu_indices(60, k=1)
KEYS = tuple(key for key, _ in MODEL_CHANNELS)
GAS_INDEX = KEYS.index("gas_resistance_ohm")


class StableCorrector(BaselineCorrector):
    """Restrict the linear correction relative to the scale of each exposure channel."""

    def __init__(self, gain=0.5, relative_context=False):
        super().__init__(gain, relative_context, input_features=48)

    def forward(self, baseline, exposure):
        adjustment = super().forward(baseline, exposure) - exposure
        center = exposure.median(dim=-1, keepdim=True).values
        mad = (exposure - center).abs().median(dim=-1, keepdim=True).values
        budget = (2 * mad).clamp(min=0.02, max=0.5)
        peak = adjustment.abs().amax(dim=-1, keepdim=True)
        return exposure + adjustment * (budget / peak.clamp_min(1e-6)).clamp_max(1)


def phase_trace(folder, phase):
    with (Path(folder) / "raw.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = [row for row in csv.DictReader(handle, strict=True) if row["phase"] == phase]
    times = np.asarray([float(row["mono_s"]) for row in rows])
    values = np.asarray([[float(row[key]) for row in rows] for key in KEYS])
    return times, values


def baseline_features(times, values):
    times = times - times[0]
    values = values.copy()
    values[GAS_INDEX] = np.log(values[GAS_INDEX])
    windows = np.median(values.reshape(6, 6, 10), axis=-1).reshape(-1)
    slopes = np.median(
        (values[:, PAIR_END] - values[:, PAIR_START]) / (times[PAIR_END] - times[PAIR_START]), axis=1,
    )
    residual = values - slopes[:, None] * times
    mad = np.median(np.abs(residual - np.median(residual, axis=1, keepdims=True)), axis=1)
    return torch.from_numpy(np.concatenate((windows, slopes, mad)).astype(np.float32))


def prepare_exposure(exposure):
    return filter_exposure(exposure, "light3")


def inputs(folder, encoder):
    exposure, info = prepare_trial(
        folder, baseline_warn=encoder.settings.get("baseline_warn", False),
        compatibility=encoder.artifact.get("compatibility"),
    )
    features = baseline_features(*phase_trace(folder, "BASELINE"))
    normalized = torch.from_numpy((exposure - encoder.center) / encoder.scale)
    return features, normalized, info


def load_corrector(encoder, path=DEFAULT_CHECKPOINT):
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if checkpoint["schema"] != 1 or checkpoint["selected"] != PIPELINE or any(
        checkpoint[key] != checkpoint_hash(encoder.model_dir / name)
        for name, key in (("model.pt", "encoder_sha256"), ("model.json", "settings_sha256"))
    ):
        raise ValueError("Checkpoint không khớp MLP V5 median/light3 và ResCNN64.")
    factory = StableCorrector if checkpoint.get("stabilized", False) else CORRECTOR
    model = factory(**checkpoint["corrector_options"])
    model.load_state_dict(checkpoint["weights"], strict=True)
    return checkpoint, model.eval()


def transform(folder, encoder, corrector):
    baseline, normalized, info = inputs(folder, encoder)
    filtered = prepare_exposure(normalized)
    with torch.inference_mode():
        adjusted = corrector(baseline[None], filtered[None])[0]
    return normalized, filtered, adjusted, info
