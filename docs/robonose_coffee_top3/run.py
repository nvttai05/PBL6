"""Use the three frozen Coffee models on one trial or a labeled evaluation set."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from coffee.predict import read_trial
from coffee.predict_v4 import predict_file as v4
from coffee.predict_v5 import predict_file as v5
from coffee.predict_v6 import predict_file as v6a


ROOT = Path(__file__).resolve().parent
MODELS = {"v6a": v6a, "v5": v5, "v4": v4}
ARTIFACTS = {"v6a": "coffee/experiments/v6/fixed_model_v6.json", "v5": "coffee/fixed_model_v5.json",
             "v4": "coffee/fixed_model_v4.json"}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify():
    expected = json.loads((ROOT / "SHA256SUMS.json").read_text(encoding="utf-8"))
    mismatches = [name for name, sha in expected.items() if not (ROOT / name).is_file() or sha256(ROOT / name) != sha]
    return {"status": "MISMATCH" if mismatches else "VERIFIED", "files": len(expected), "mismatches": mismatches}


def score(path, models, binary):
    results = {}
    for key in models:
        prediction = MODELS[key](path, binary=binary)
        if "decision" not in prediction:
            prediction["decision"] = ("COFFEE" if prediction["has_coffee"] else "NO_COFFEE") if (
                prediction["status"] == "PREDICTED") else prediction["status"]
        results[key] = prediction
    return results


def evaluate(path, models, binary):
    manifest = json.loads((ROOT / "coffee/manifest.json").read_text(encoding="utf-8"))["trials"]
    ids, hashes = {x["uuid"] for x in manifest}, {x["raw_sha256"] for x in manifest}
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        if not {"raw_path", "has_coffee"}.issubset(reader.fieldnames or ()):
            raise ValueError("labels.csv must contain raw_path,has_coffee")
        cases = []
        for line, row in enumerate(reader, 2):
            if row["has_coffee"] not in ("true", "false") or not row["raw_path"]:
                raise ValueError(f"Invalid path or confirmed label on line {line}")
            raw_path = path.parent / row["raw_path"]
            digest = sha256(raw_path)
            trial_ids = {record.get("trial_id") for record in read_trial(raw_path)}
            if len(trial_ids) != 1 or not all(trial_ids):
                raise ValueError(f"Expected one trial_id on line {line}")
            uuid = next(iter(trial_ids))
            if uuid in ids or digest in hashes:
                raise ValueError(f"Duplicate or development trial on line {line}: {uuid}")
            ids.add(uuid)
            hashes.add(digest)
            cases.append({"trial_id": uuid, "expected": row["has_coffee"] == "true",
                          "predictions": score(raw_path, models, binary)})
    positive = sum(case["expected"] for case in cases)
    negative = len(cases) - positive
    if not positive or not negative:
        raise ValueError("Include both confirmed positive and negative trials")
    report = {}
    for key in models:
        counts = {name: 0 for name in ("tp", "tn", "fp", "fn", "uncertain_positive", "uncertain_negative",
                                       "unavailable_positive", "unavailable_negative")}
        for case in cases:
            decision = case["predictions"][key]["decision"]
            is_positive = case["expected"]
            if decision == "COFFEE":
                bucket = "tp" if is_positive else "fp"
            elif decision == "NO_COFFEE":
                bucket = "fn" if is_positive else "tn"
            else:
                label = "positive" if is_positive else "negative"
                bucket = f"{decision.lower()}_{label}"
            counts[bucket] += 1
        report[key] = {**counts, "artifact_sha256": sha256(ROOT / ARTIFACTS[key]),
                       "recall": counts["tp"] / positive, "false_positive_rate": counts["fp"] / negative,
                       "decision_coverage": sum(counts[k] for k in ("tp", "tn", "fp", "fn")) / len(cases)}
    return {"mode": "binary" if binary else "review", "positive": positive, "negative": negative,
            "models": report, "cases": cases}


def smoke(models, binary):
    from coffee.test_predict import FixedModelTests

    with TemporaryDirectory() as temp:
        sample = Path(temp) / "synthetic.csv"
        rows = FixedModelTests().make_rows()
        with sample.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        return {"synthetic": True, "predictions": score(sample, models, binary)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_csv", type=Path, nargs="?")
    parser.add_argument("--model", choices=(*MODELS, "all"))
    parser.add_argument("--binary", action="store_true")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--evaluate", type=Path, metavar="LABELS_CSV")
    actions.add_argument("--verify", action="store_true")
    actions.add_argument("--smoke", action="store_true")
    actions.add_argument("--list", action="store_true")
    args = parser.parse_args()
    if args.raw_csv is not None and (args.evaluate or args.verify or args.smoke or args.list):
        parser.error("Provide only one input or action")
    selected = args.model or ("all" if args.evaluate or args.smoke else "v6a")
    models = tuple(MODELS) if selected == "all" else (selected,)
    try:
        if args.verify:
            result = verify()
            exit_code = 2 if result["mismatches"] else 0
        elif args.list:
            result = json.loads((ROOT / "results/ranking.json").read_text(encoding="utf-8"))["ranking"]
            exit_code = 0
        elif args.smoke:
            result = smoke(models, args.binary)
            exit_code = 2 if any(x["status"] != "PREDICTED" for x in result["predictions"].values()) else 0
        elif args.evaluate:
            result = evaluate(args.evaluate, models, args.binary)
            exit_code = 0
        elif args.raw_csv:
            predictions = score(args.raw_csv, models, args.binary)
            result = predictions if selected == "all" else predictions[selected]
            statuses = {x["status"] for x in predictions.values()}
            exit_code = 2 if "UNAVAILABLE" in statuses else 3 if "UNCERTAIN" in statuses else 0
        else:
            parser.error("Provide raw.csv, --evaluate, --smoke, --list or --verify")
        print(json.dumps(result, indent=2, allow_nan=False))
        return exit_code
    except (OSError, ValueError, KeyError, csv.Error) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
