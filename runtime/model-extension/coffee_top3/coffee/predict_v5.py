"""Run the frozen V5 window-response classifier on one raw trial."""

import argparse
import csv
import json
from pathlib import Path

from robonose_s3.coffee_detection import AVAILABLE_SIGNALS, extract_features

from .features import GAS, center, noise_stats, trace
from .predict import model_logit, read_trial, validate_trial
from .predict_v2 import decide


ARTIFACT = Path(__file__).with_name("fixed_model_v5.json")
SCHEMA = "robonose.coffee.fixed.v5"
CHANNELS = tuple(GAS)
WINDOWS = ((0, 15), (15, 35), (35, 55), (55, 75), (75, 95), (95, 115))


def measure(rows):
    required = tuple((key, AVAILABLE_SIGNALS[key]) for key in GAS.values())
    extract_features(rows, required)
    vector, evidence = [], {}
    for label in CHANNELS:
        _, _, exposure, _, noise = noise_stats(trace(rows, label), label)
        direction = -1 if label == "BME" else 1
        window_responses = []
        for start, end in WINDOWS:
            window = [(time, value) for time, value in exposure if start <= time < end]
            if len(window) < .8 * (end - start):
                raise ValueError(f"Thiếu điểm hợp lệ {label} ở cửa sổ {start}–{end}s")
            window_responses.append(direction * center(window))
        vector.append(max(window_responses))
        if label in ("A0", "BME"):
            evidence[label] = max(0., direction * center(exposure) / noise)
    return vector, evidence


def predict_file(path, artifact=ARTIFACT, *, binary=False):
    try:
        model = json.loads(Path(artifact).read_text(encoding="utf-8"))
        if model["schema"] != SCHEMA or tuple(model["channels"]) != CHANNELS:
            raise ValueError("Artifact V5 không tương thích.")
        rows = read_trial(path)
        trial_id = validate_trial(rows, model)
        vector, evidence = measure(rows)
        logit = model_logit(vector, model)
        guard = None if binary else model["guard_min_snr"]
        status, result = decide(logit, model["threshold"], guard, evidence)
        return {"status": status, "has_coffee": result, "trial_id": trial_id, "model": model["version"],
                "logit": logit, "threshold": model["threshold"], "guard_min_snr": guard,
                "window_peaks": dict(zip(CHANNELS, vector, strict=True)), "directional_snr": evidence}
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, csv.Error) as error:
        return {"status": "UNAVAILABLE", "has_coffee": None, "reason": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_csv", type=Path)
    parser.add_argument("--binary", action="store_true", help="Disable the weak-signal review rule")
    args = parser.parse_args()
    result = predict_file(args.raw_csv, binary=args.binary)
    print(json.dumps(result, allow_nan=False))
    return {"PREDICTED": 0, "UNAVAILABLE": 2, "UNCERTAIN": 3}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
