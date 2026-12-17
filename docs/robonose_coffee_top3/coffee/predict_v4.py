"""Apply fixed V4 weights and the weak-response review rule to one trial."""

import argparse
import csv
import json
from pathlib import Path

from .features import center, noise_stats, trace
from .predict import model_logit, read_trial, validate_trial
from .predict_v2 import decide
from .predict_v3 import measure as measure_v3


ARTIFACT = Path(__file__).with_name("fixed_model_v4.json")
SCHEMA = "robonose.coffee.fixed.v4"


def measure(rows):
    vector, evidence = measure_v3(rows)
    a0, a3, bme = (center(noise_stats(trace(rows, key), key)[2]) for key in ("A0", "A3", "BME"))
    features = (max(0., .5 * a0 - a3), max(0., 1.5 * a0 + bme))
    return [*vector, *features], evidence


def predict_file(path, artifact=ARTIFACT, *, binary=False):
    try:
        model = json.loads(Path(artifact).read_text(encoding="utf-8"))
        if model["schema"] != SCHEMA:
            raise ValueError("Artifact V4 không tương thích.")
        rows = read_trial(path)
        uuid = validate_trial(rows, model)
        vector, evidence = measure(rows)
        logit = model_logit(vector, model)
        guard = None if binary else model["guard_min_snr"]
        snr = {"A0": evidence["a0_snr"], "BME": evidence["bme_snr"]}
        status, outcome = decide(logit, model["threshold"], guard, snr)
        return {"status": status, "has_coffee": outcome, "trial_id": uuid, "model": model["version"],
                "logit": logit, "threshold": model["threshold"], "guard_min_snr": guard,
                "directional_snr": snr, "cross_sensor_features": vector[-2:],
                "reason": "COFFEE_LIKE_RESPONSE_WITH_NEGATIVE_LOGIT" if status == "UNCERTAIN" else None}
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, csv.Error) as error:
        return {"status": "UNAVAILABLE", "has_coffee": None, "reason": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_csv", type=Path)
    parser.add_argument("--binary", action="store_true", help="Always give a binary prediction on valid input")
    args = parser.parse_args()
    result = predict_file(args.raw_csv, binary=args.binary)
    print(json.dumps(result, allow_nan=False))
    return {"PREDICTED": 0, "UNAVAILABLE": 2, "UNCERTAIN": 3}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
