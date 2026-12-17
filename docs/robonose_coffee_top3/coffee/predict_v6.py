"""Score a single valid raw trial with a frozen V6 research artifact."""

import argparse
import csv
import json
from pathlib import Path

from .features_v6 import WINDOWS, direction, measure, required_channels, vector
from .predict import model_logit, read_trial, validate_trial
from .predict_v2 import decide


ARTIFACT = Path(__file__).with_name("experiments") / "v6" / "fixed_model_v6.json"


def predict_file(path, artifact=ARTIFACT, *, binary=False):
    try:
        model = json.loads(Path(artifact).read_text(encoding="utf-8"))
        if model["schema"] != "robonose.coffee.fixed.v6" or tuple(map(tuple, model["windows"])) != WINDOWS:
            raise ValueError("Artifact V6 không tương thích")
        rows = read_trial(path)
        uuid = validate_trial(rows, model)
        sample = measure(rows, required_channels(model["config"]))
        features = vector(sample, model["config"], model["agreement_scale"])
        score = model_logit(features, model)
        evidence = {k: max(0., direction(k) * sample[k].response / sample[k].noise)
                    for k in ("A0", "BME") if k in sample}
        guard = None if binary or len(evidence) != 2 else model["guard_min_snr"]
        status, result = decide(score, model["threshold"], guard, evidence)
        decision = "UNCERTAIN" if status == "UNCERTAIN" else "COFFEE" if result else "NO_COFFEE"
        return {"status": status, "decision": decision, "has_coffee": result, "trial_id": uuid,
                "model": model["version"], "logit": score, "threshold": model["threshold"], "directional_snr": evidence}
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, csv.Error) as error:
        return {"status": "UNAVAILABLE", "decision": "UNAVAILABLE", "has_coffee": None, "reason": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_csv", type=Path)
    parser.add_argument("--artifact", type=Path, default=ARTIFACT)
    parser.add_argument("--binary", action="store_true")
    args = parser.parse_args()
    result = predict_file(args.raw_csv, args.artifact, binary=args.binary)
    print(json.dumps(result, allow_nan=False))
    return {"PREDICTED": 0, "UNAVAILABLE": 2, "UNCERTAIN": 3}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
