"""Classify one trial with a frozen coffee V3 model and two review rules."""

import argparse
import csv
import json
from pathlib import Path

from .features import center, feature_vector, noise_stats, trace
from .predict import model_logit, read_trial, validate_trial
from .predict_v2 import directional_snr


ARTIFACT = Path(__file__).with_name("fixed_model_v3.json")
SCHEMA = "robonose.coffee.fixed.v3"
CHANNELS = ("A2", "A3", "BME")


def measure(rows):
    vector = feature_vector(rows, CHANNELS)
    a2, a3, a0 = (center(noise_stats(trace(rows, channel), channel)[2]) for channel in ("A2", "A3", "A0"))
    snr = directional_snr(rows)
    return [*vector, abs(a2)], {"a3_a0_ratio": max(0., a3) / max(.5, abs(a0)),
                                  "a2_magnitude_pct": abs(a2), "a0_snr": snr["A0"], "bme_snr": snr["BME"]}


def decide(logit, measures, policy):
    if logit > 0:
        if measures["a3_a0_ratio"] < policy["ratio_min"]:
            return -1, "A3_RESPONSE_SMALL_RELATIVE_TO_A0"
        return 1, None
    rule = policy["weak"]
    if (rule is not None and measures["a0_snr"] >= rule[0] and measures["bme_snr"] >= rule[1]
            and (rule[2] is None or measures["a2_magnitude_pct"] <= rule[2])):
        return -1, "COFFEE_LIKE_RESPONSE_WITH_NEGATIVE_LOGIT"
    return 0, None


def predict_file(path, artifact=ARTIFACT):
    try:
        model = json.loads(Path(artifact).read_text(encoding="utf-8"))
        if model["schema"] != SCHEMA:
            raise ValueError("Artifact V3 không tương thích.")
        rows = read_trial(path)
        uuid = validate_trial(rows, model)
        vector, measures = measure(rows)
        logit = model_logit(vector, model)
        verdict, reason = decide(logit, measures, model["policy"])
        return {"status": "UNCERTAIN" if verdict < 0 else "PREDICTED",
                "has_coffee": None if verdict < 0 else bool(verdict), "trial_id": uuid,
                "model": model["version"], "logit": logit, "threshold": 0.,
                "signals": measures, "reason": reason}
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
