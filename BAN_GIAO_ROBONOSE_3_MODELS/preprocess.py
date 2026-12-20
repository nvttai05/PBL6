"""Prepare a trial for inference and optionally export the preprocessing stages."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import torch

from handoff_core.core import MODEL_CHANNELS, _values, features, prepare_trial


ROOT = Path(__file__).resolve().parent
MODELS = {"v3": "01_V3", "v4": "02_V4", "features36": "03_Features36_Euclid"}
CHANNEL_KEYS = tuple(key for key, _ in MODEL_CHANNELS)
GAS = CHANNEL_KEYS.index("gas_resistance_ohm")
DISPERSION_FLOOR = np.array([.000375] * 4 + [.001, .05])[:, None]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pre_exposure_reference(rows, exposure):
    start = float(exposure[0]["mono_s"])
    segment = [row for row in rows if row["phase"] in ("BASELINE", "WAIT_EXPOSURE")
               and start - 30 <= float(row["mono_s"]) < start]
    if len(segment) >= 24 and all(row["air_path_commanded"] == exposure[0]["air_path_commanded"] for row in segment):
        try:
            return np.median(_values(segment, "PRE_EXPOSURE"), axis=-1)
        except ValueError:
            return None
    return None


class Preprocessor:
    def __init__(self, model):
        self.model = model
        self.directory = ROOT / MODELS[model]
        self.params = read_json(self.directory / "parameters.json")
        self.shared = ROOT / "shared_rescnn64"
        self.manifest = read_json(self.shared / "bundle_artifact.json")
        settings_path = self.shared / "model.json"
        if digest(settings_path) != self.manifest["sha256"][settings_path.name]:
            raise ValueError("Checksum mismatch for the ResCNN64 settings.")
        self.settings = read_json(settings_path)
        self.center = np.asarray(self.settings["center"], dtype=np.float32)[:, None]
        self.scale = np.asarray(self.settings["scale"], dtype=np.float32)[:, None]
        alignment = self.params["alignment"]
        self.alignment = tuple(np.asarray(alignment[key])[:, None]
                               for key in ("source_median", "gain", "target_median"))
        if model == "features36":
            self.feature_center = torch.tensor(self.params["feature_center"], dtype=torch.float32)
            self.feature_scale = torch.tensor(self.params["feature_scale"], dtype=torch.float32)

    def _baseline_reference(self, rows, exposure, baseline):
        if self.model == "v3":
            return baseline[:, -30:].mean(axis=-1), "mean_last_30_baseline"
        if self.model == "v4":
            return np.median(baseline, axis=-1), "median_all_60_baseline"
        pre = pre_exposure_reference(rows, exposure)
        if pre is None:
            return np.median(baseline[:, -30:], axis=-1), "median_last_30_baseline_fallback"
        return pre, "median_30_seconds_before_exposure"

    @torch.inference_mode()
    def prepare(self, folder):
        """Return intermediate arrays and metadata for one read-only trial."""
        folder = Path(folder)
        _, info = prepare_trial(folder, baseline_warn=self.settings["baseline_warn"],
                                compatibility=self.manifest["compatibility"])
        with (folder / "raw.csv").open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle, strict=True))
        baseline_rows = [row for row in rows if row["phase"] == "BASELINE"]
        exposure_rows = [row for row in rows if row["phase"] == "EXPOSURE"]
        baseline = _values(baseline_rows, "BASELINE")
        exposure = _values(exposure_rows, "EXPOSURE")
        reference, reference_kind = self._baseline_reference(rows, exposure_rows, baseline)
        info["baseline_reference"] = reference_kind
        info["name"] = read_json(folder / "metadata.json").get("name")

        level = reference[:, None]
        delta = exposure - level
        logged_baseline = baseline.copy()
        logged_baseline[GAS] = np.log(logged_baseline[GAS])
        origin = float(exposure_rows[0]["mono_s"])
        arrays = {
            "baseline_raw": baseline,
            "exposure_raw": exposure,
            "baseline_time_s": np.array([float(row["mono_s"]) - origin for row in baseline_rows]),
            "exposure_time_s": np.array([float(row["mono_s"]) - origin for row in exposure_rows]),
            "baseline_reference": reference,
        }
        if self.model == "v3":
            log_channels = [0, 2, 3, GAS]
            delta[log_channels] = np.log(exposure[log_channels] / level[log_channels])
            response = delta
        else:
            delta[GAS] = np.log(exposure[GAS] / level[GAS])
            std = logged_baseline.std(axis=-1, keepdims=True)
            denominator = np.maximum(std, DISPERSION_FLOOR)
            arrays["baseline_std"] = std[:, 0]
            arrays["response_denominator"] = denominator[:, 0]
            response = delta / denominator
        source, gain, target = self.alignment
        aligned = (response - source) * gain + target
        model_input = ((aligned - self.center) / self.scale).astype(np.float32)
        arrays.update(delta=delta, response=response, aligned=aligned, model_input=model_input)

        if self.model == "features36":
            raw = features(torch.from_numpy(model_input[None]))[0]
            arrays["features36_raw"] = raw.numpy()
            arrays["features36"] = ((raw - self.feature_center) / self.feature_scale).numpy()
        else:
            arrays["baseline_context"] = logged_baseline.reshape(6, 6, 10).mean(-1).astype(np.float32).reshape(36)
        return arrays, info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, choices=MODELS)
    parser.add_argument("--trial", required=True, type=Path, help="Folder containing raw.csv and metadata.json.")
    parser.add_argument("--output", required=True, type=Path, help="Output path for a new NumPy .npz archive.")
    args = parser.parse_args()
    torch.set_num_threads(1)
    try:
        processor = Preprocessor(args.model)
        arrays, info = processor.prepare(args.trial)
        meta = {"model": processor.params["configuration"], "channel_order": CHANNEL_KEYS, "trial": info}
        with args.output.open("xb") as handle:
            np.savez_compressed(handle, **arrays, metadata_json=json.dumps(meta, ensure_ascii=False))
    except (OSError, ValueError, KeyError, csv.Error) as error:
        parser.exit(2, f"Preprocessing or export error: {error}\n")
    print(json.dumps({**meta, "output": str(args.output), "arrays": {key: v.shape for key, v in arrays.items()}},
                     ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
