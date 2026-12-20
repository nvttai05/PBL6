"""Run the frozen V2 classifier on one S3 raw trial."""

import argparse
import csv
import json
from math import isfinite
from pathlib import Path

from robonose_s3.coffee_detection import AVAILABLE_SIGNALS, extract_features

from .features import GAS, feature_vector, noise_stats, trace, center
from .predict import model_logit, read_trial, validate_trial


ARTIFACT = Path(__file__).with_name("fixed_model_v2.json")
SCHEMA = "robonose.coffee.fixed.v2"
GUARD_CHANNELS = (("A0", 1), ("BME", -1))


def directional_snr(rows):
    """Compute signed evidence before the guard decides whether to withhold a call."""
    tgs = GAS["A0"]
    extract_features(rows, ((tgs, AVAILABLE_SIGNALS[tgs]),))
    scores = {}
    for channel, direction in GUARD_CHANNELS:
        _, _, exposure, _, noise = noise_stats(trace(rows, channel), channel)
        scores[channel] = max(0., direction * center(exposure) / noise)
    return scores


def decide(logit, threshold, guard_snr, scores):
    if logit > threshold:
        return "PREDICTED", True
    if guard_snr is not None and min(scores.values()) >= guard_snr:
        return "UNCERTAIN", None
    return "PREDICTED", False


def predict_file(path, artifact=ARTIFACT):
    try:
        model = json.loads(Path(artifact).read_text(encoding="utf-8"))
        guard = model["guard_min_snr"]
        if (model["schema"] != SCHEMA or not isfinite(model["threshold"]) or
                (guard is not None and (not isfinite(guard) or guard <= 0))):
            raise ValueError("Artifact V2 không tương thích.")
        rows = read_trial(path)
        trial_id = validate_trial(rows, model)
        logit = model_logit(feature_vector(rows, model["channels"]), model)
        snr = directional_snr(rows) if guard is not None and logit <= model["threshold"] else None
        status, has_coffee = decide(logit, model["threshold"], guard, snr)
        result = {"status": status, "has_coffee": has_coffee, "trial_id": trial_id,
                  "model": model["version"], "logit": logit, "threshold": model["threshold"],
                  "directional_snr": snr, "guard_min_snr": guard}
        if status == "UNCERTAIN":
            result["reason"] = "Logistic chấm âm và A0, BME đều có đáp ứng đúng hướng đủ mạnh."
        return result
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, csv.Error) as error:
        return {"status": "UNAVAILABLE", "has_coffee": None, "reason": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_csv", type=Path)
    args = parser.parse_args()
    result = predict_file(args.raw_csv)
    print(json.dumps(result, allow_nan=False))
    return {"PREDICTED": 0, "UNAVAILABLE": 2, "UNCERTAIN": 3}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
