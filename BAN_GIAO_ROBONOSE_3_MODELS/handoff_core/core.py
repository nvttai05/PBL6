"""Shared dataset QC and encoders extracted from RoboNose source."""

import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from .signals import CHANNELS, flag as _flag, validity


# From robonose_s3/rescnn64.py

MODEL_CHANNELS = tuple((key, sensor) for key, _, _, sensor in CHANNELS if key in {
    "tgs2602_voltage_v", "mq3_1_voltage_v", "mq135_2_voltage_v",
    "mq3_2_voltage_v", "gas_resistance_ohm", "humidity_pct",
})


PHASE_COUNTS = {"BASELINE": 60, "EXPOSURE": 120}


DRIFT_LIMIT = 5.0


def _validity(row, key, sensor):
    return validity(row, key, sensor, modern=True)


def _phase_values(rows, phase, count):
    selected = [row for row in rows if row.get("phase") == phase]
    if len(selected) != count:
        raise ValueError(f"{phase}: expected {count} rows, found {len(selected)}")
    times = np.asarray([float(row["mono_s"]) for row in selected], dtype=np.float64)
    if not np.isfinite(times).all() or not np.all(np.abs(np.diff(times) - 1) <= 0.1):
        raise ValueError(f"{phase}: timestamps are not uniformly sampled at 1 Hz")
    return selected, times


def _values(rows, phase):
    output = []
    for key, sensor in MODEL_CHANNELS:
        if any(_validity(row, key, sensor) is not True for row in rows):
            raise ValueError(f"{phase}: {key} has missing/invalid/unknown data")
        output.append([float(row[key]) for row in rows])
    result = np.asarray(output, dtype=np.float64)
    if np.any(result[:5] <= 0) or np.any((result[5] < 0) | (result[5] > 100)):
        raise ValueError(f"{phase}: signal outside the model's physical domain")
    return result


def _unstable(trace, times):
    centered = times - times.mean()
    denominator = np.dot(centered, centered)
    if denominator <= 0:
        raise ValueError("Cannot calculate baseline drift from identical timestamps")
    slope = (trace @ centered) / denominator
    median = np.median(trace, axis=1)
    return np.maximum(abs(slope) * 60, np.ptp(trace, axis=1)) * 100 / median


def _check_compatibility(metadata, expected):
    if not expected:
        return
    config = metadata.get("config")
    if not isinstance(config, dict):
        raise ValueError("Model compatibility cannot be verified: metadata.config is missing")
    device = config.get("device_configuration")
    if not isinstance(device, dict):
        device = {}
    actual = {
        "schema": metadata.get("schema"),
        "sampling_hz": config.get("sampling_hz"),
        "pump_pwm_pct": config.get("pump_pwm_pct"),
        "channel_map": config.get("channel_map"),
        "ads_lsb_v": config.get("ads_lsb_v", device.get("ads_lsb_v")),
        "divider_factor": config.get("divider_factor", device.get("divider_factor")),
        "profile_id": device.get("profile_id", metadata.get("profile_id")),
        "heater_requested_c": device.get("heater_requested_c"),
        "heater_requested_ms": device.get("heater_requested_ms"),
        "os_t_applied": device.get("os_t_applied"),
        "os_h_applied": device.get("os_h_applied"),
        "os_p_applied": device.get("os_p_applied"),
    }
    mismatches = [key for key, value in expected.items() if actual.get(key) != value]
    if mismatches:
        details = ", ".join(f"{key}={actual.get(key)!r} (expected {expected[key]!r})"
                            for key in mismatches)
        raise ValueError(f"Trial is incompatible with the model artifact: {details}")


def prepare_trial(folder, *, baseline_warn=False, compatibility=None):
    """Convert one immutable trial export to the model's (6, 120) tensor."""
    folder = Path(folder).resolve(strict=True)
    raw = folder / "raw.csv"
    metadata_path = folder / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
    if not isinstance(metadata, dict):
        raise ValueError("metadata.json must contain an object")
    with raw.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle, strict=True))
    schema = metadata.get("schema") or (rows[0].get("schema") if rows else None)
    if schema != "robonose.dataset.v1" or metadata.get("status") != "COMPLETE":
        raise ValueError(f"Unsupported schema/status: {schema}/{metadata.get('status')}")
    if not all(metadata.get(key) for key in ("trial_id", "session_id", "started_at")):
        raise ValueError("metadata is missing trial_id, session_id, or started_at")
    _check_compatibility(metadata, compatibility)

    baseline, baseline_times = _phase_values(rows, "BASELINE", PHASE_COUNTS["BASELINE"])
    exposure, exposure_times = _phase_values(rows, "EXPOSURE", PHASE_COUNTS["EXPOSURE"])
    period = np.asarray([float(row["mono_s"]) for row in rows], dtype=np.float64)
    if not np.isfinite(period).all() or np.any(np.diff(period) <= 0):
        raise ValueError("Trial timestamps are not strictly increasing")
    baseline_values = _values(baseline, "BASELINE")
    exposure_values = _values(exposure, "EXPOSURE")
    if np.any(np.ptp(exposure_values[:5], axis=1) == 0):
        raise ValueError("A gas channel is constant throughout EXPOSURE")

    reference = np.median(baseline_values[:, -30:], axis=1)
    drift = _unstable(baseline_values[:5, -30:], baseline_times[-30:])
    warnings = []
    if np.any(drift > DRIFT_LIMIT):
        message = "Baseline drift/range exceeds 5% in the final 30 seconds"
        if not baseline_warn:
            raise ValueError(message)
        warnings.append(message)
    pre = [row for row, mono in zip(rows, period)
           if exposure_times[0] - 30 <= mono < exposure_times[0]
           and row.get("phase") in ("BASELINE", "WAIT_EXPOSURE")]
    if len(pre) >= 24:
        try:
            before = _values(pre, "PRE_EXPOSURE")
            before_times = np.asarray([float(row["mono_s"]) for row in pre], dtype=np.float64)
            if np.any(_unstable(before[:5], before_times) > DRIFT_LIMIT):
                warnings.append("Signals are still drifting immediately before EXPOSURE")
            if np.any(abs(np.median(before[:5], axis=1) / reference[:5] - 1) > 0.05):
                warnings.append("Pre-exposure signal differs by more than 5% from baseline")
        except ValueError as error:
            warnings.append(str(error))
    if any(_flag(row.get("context_straddled")) is True for row in exposure):
        warnings.append("An EXPOSURE row straddles a context transition")

    delta = exposure_values - reference[:, None]
    delta[4] = np.log(exposure_values[4] / reference[4])
    info = {
        "trial_id": metadata["trial_id"],
        "session_id": metadata["session_id"],
        "raw_sha256": hashlib.sha256(raw.read_bytes()).hexdigest(),
        "warnings": warnings,
        "baseline_drift_pct": dict(zip((key for key, _ in MODEL_CHANNELS[:5]), drift.round(3).tolist())),
    }
    return delta.astype(np.float32), info


def _build_rescnn64(torch, classes):
    nn = torch.nn
    functional = torch.nn.functional

    class ResidualBlock(nn.Module):
        def __init__(self, in_channels, out_channels, kernel, stride):
            super().__init__()
            self.body = nn.Sequential(
                nn.Conv1d(in_channels, out_channels, kernel, stride, kernel // 2, bias=False),
                nn.GroupNorm(8, out_channels), nn.GELU(),
                nn.Conv1d(out_channels, out_channels, kernel, padding=kernel // 2, bias=False),
                nn.GroupNorm(8, out_channels),
            )
            self.skip = (nn.Identity() if in_channels == out_channels and stride == 1 else
                         nn.Conv1d(in_channels, out_channels, 1, stride, bias=False))

        def forward(self, value):
            return functional.gelu(self.body(value) + self.skip(value))

    class ResCNN64(nn.Module):
        def __init__(self):
            super().__init__()
            self.features = nn.Sequential(
                nn.Conv1d(6, 32, 7, padding=3, bias=False), nn.GroupNorm(8, 32), nn.GELU(),
                ResidualBlock(32, 32, 5, 1),
                ResidualBlock(32, 64, 5, 2),
                ResidualBlock(64, 128, 3, 2),
            )
            self.embedding = nn.Sequential(
                nn.Linear(256, 128), nn.GELU(), nn.Dropout(0.2), nn.Linear(128, 64))
            self.classifier = nn.Linear(64, classes, bias=False)

        def encode(self, value):
            features = self.features(value)
            pooled = torch.cat((features.mean(dim=-1), features.amax(dim=-1)), dim=1)
            return functional.normalize(self.embedding(pooled), dim=1)

        def forward(self, value):
            return 12 * (self.encode(value) @ functional.normalize(self.classifier.weight, dim=1).T)

    return ResCNN64()

# From models_v2/learned.py

class BaselineCorrector(nn.Module):
    """Predict bounded offset and slope per channel from all 60 baseline points."""

    def __init__(self, gain=1.0, relative_context=False, sensor_limit=0.0, *, input_features=36):
        super().__init__()
        if relative_context and input_features != 36:
            raise ValueError("Relative context requires exactly 36 window features.")
        self.gain = gain
        self.relative_context = relative_context
        self.sensor_limit = sensor_limit
        if sensor_limit:
            self.sensor_logits = nn.Parameter(torch.zeros(6))
        self.register_buffer("center", torch.zeros(input_features))
        self.register_buffer("scale", torch.ones(input_features))
        self.register_buffer("time", torch.linspace(-1, 1, 120))
        self.network = nn.Sequential(nn.Linear(input_features, 16), nn.Tanh(), nn.Linear(16, 12))
        nn.init.zeros_(self.network[-1].weight)
        nn.init.zeros_(self.network[-1].bias)

    def context(self, baseline):
        if not self.relative_context:
            return baseline
        windows = baseline.unflatten(-1, (6, 6))
        return (windows - windows.mean(dim=-1, keepdim=True)).flatten(-2)

    def forward(self, baseline, exposure):
        features = ((self.context(baseline) - self.center) / self.scale).clamp(-4, 4)
        offset, slope = (.5 * self.network(features).tanh()).unsqueeze(-1).chunk(2, dim=1)
        corrected = exposure + self.gain * (offset + slope * self.time)
        if self.sensor_limit:
            corrected = corrected * self.sensor_gains()[None, :, None]
        return corrected

    def sensor_gains(self):
        return 1 + self.sensor_limit * self.sensor_logits.tanh()

# From models_v5/benchmark_head_features.py

def features(exposure):
    windows = exposure.reshape(-1, 6, 4, 30).quantile(.5, dim=-1)
    spread = exposure.quantile(.9, dim=-1) - exposure.quantile(.1, dim=-1)
    time = torch.linspace(-1, 1, 120, dtype=exposure.dtype)
    slope = (exposure * time).sum(-1) / time.square().sum()
    return torch.cat((windows, spread[..., None], slope[..., None]), dim=-1).flatten(1)
