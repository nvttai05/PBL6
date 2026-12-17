"""Apply a frozen classifier to exactly one raw trial using the standard library."""

import argparse
import csv
import json
import math
from pathlib import Path

from robonose_s3.schema import SCHEMA

from .features import climate_vector, feature_vector


ARTIFACT = Path(__file__).with_name("fixed_model.json")
MODEL_SCHEMA = "robonose.coffee.fixed.v1"


def read_trial(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle, strict=True))


def validate_trial(rows, model):
    ids = {row.get("trial_id") for row in rows}
    if len(ids) != 1 or not all(ids):
        raise ValueError("Cần raw.csv của đúng một lượt đo có trial_id.")
    if any(row.get("schema") != SCHEMA for row in rows):
        raise ValueError("Schema raw không tương thích.")
    phases = {"BASELINE", "EXPOSURE"}
    active = [row for row in rows if row.get("phase") in phases]
    if {row["phase"] for row in active} != phases:
        raise ValueError("Thiếu BASELINE hoặc EXPOSURE.")
    if any(row.get("mode") != "HARDWARE" or row.get("profile_id") != model["profile_id"]
           or float(row["pump_pwm_pct"]) != model["pump_pwm_pct"] for row in active):
        raise ValueError("Cần lượt hardware đúng profile BME và PWM của model.")
    runs = [active[0]["phase"]]
    for row in active[1:]:
        if row["phase"] != runs[-1]:
            runs.append(row["phase"])
    if runs != ["BASELINE", "EXPOSURE"]:
        raise ValueError("Thứ tự pha của lượt đo không hợp lệ.")
    return next(iter(ids))


def model_logit(vector, model, covariates=None):
    correction = model.get("climate")
    if correction:
        climate = [(v - m) / s for v, m, s in zip(covariates, correction["mean"], correction["scale"], strict=True)]
        vector = [v - math.fsum(x * w for x, w in zip(climate, weights, strict=True))
                  for v, weights in zip(vector, correction["weights"], strict=True)]
    score = model["intercept"] + math.fsum(
        (value - mean) / scale * weight for value, mean, scale, weight in
        zip(vector, model["mean"], model["scale"], model["weights"], strict=True))
    if not math.isfinite(score):
        raise ValueError("Logit không hữu hạn.")
    return score


def predict_file(path, artifact=ARTIFACT):
    try:
        model = json.loads(Path(artifact).read_text(encoding="utf-8"))
        if model["schema"] != MODEL_SCHEMA or not math.isfinite(model["threshold"]):
            raise ValueError("Artifact không tương thích.")
        rows = read_trial(path)
        trial_id = validate_trial(rows, model)
        vector = feature_vector(rows, model["channels"], model["extras"])
        climate = climate_vector(rows) if model.get("climate") else None
        score = model_logit(vector, model, climate)
        return {"status": "PREDICTED", "has_coffee": score > model["threshold"],
                "trial_id": trial_id, "model": model["version"], "logit": score,
                "threshold": model["threshold"]}
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, csv.Error) as error:
        return {"status": "UNAVAILABLE", "has_coffee": None, "reason": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_csv", type=Path)
    args = parser.parse_args()
    result = predict_file(args.raw_csv)
    print(json.dumps(result, allow_nan=False))
    return 0 if result["status"] == "PREDICTED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
