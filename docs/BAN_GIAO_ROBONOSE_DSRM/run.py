"""Run the bundled demo or score one raw query against three enrolled trials."""

import argparse
import csv
import json
import math
from pathlib import Path
import sys

from dsrm import METHODS, SLOTS, Matcher, load_trial


DEMO = Path(__file__).resolve().parent / "demo"


def demo(matcher, methods=METHODS):
    refs = {slot: load_trial(DEMO / slot) for slot in SLOTS}
    with (DEMO / "expected_scores.csv").open(encoding="utf-8", newline="") as handle:
        expected = [row for row in csv.DictReader(handle) if row["method"] in methods]
    by_method = {method: {"top1_correct": 0, "known": 0, "outside": 0} for method in methods}
    checks = 0
    max_error = 0.0
    for folder in dict.fromkeys(row["trial"] for row in expected):
        trial = load_trial(DEMO / folder)
        for row in (row for row in expected if row["trial"] == folder):
            method = row["method"]
            result = matcher.rank(trial, refs, method)
            actual = {entry["slot"]: entry["score"] for entry in result["ranking"]}
            for slot in SLOTS:
                error = abs(actual[slot] - float(row[slot]))
                max_error = max(error, max_error)
                if not math.isfinite(error) or error > 1e-10:
                    raise ValueError(f"Demo score mismatch: {folder}/{method}/{slot}")
                checks += 1
            if (result["candidate"] or "") != row["candidate"]:
                raise ValueError(f"Demo candidate mismatch: {folder}/{method}")
            truth = row["truth"]
            summary = by_method[method]
            summary["known" if truth else "outside"] += 1
            if truth and result["candidate"] == truth:
                summary["top1_correct"] += 1
    if checks != 33 * len(methods):
        raise ValueError("Incomplete demo fixture")
    return {"status": "DEMO_PASS", "pair_score_checks": checks, "max_abs_error": max_error,
            "methods": by_method, "decision_mode": "RESEARCH_ONLY_UNCALIBRATED"}


def main():
    app = argparse.ArgumentParser(description=__doc__)
    commands = app.add_subparsers(dest="command")
    replay = commands.add_parser("demo", help="replay the bundled recorded trials")
    replay.add_argument("--method", choices=("all", *METHODS), default="all")
    match = commands.add_parser("match", help="rank three reference folders for one query")
    match.add_argument("--query", required=True, type=Path)
    for slot in SLOTS:
        match.add_argument(f"--{slot.lower()}", required=True, type=Path)
    match.add_argument("--method", choices=("all", *METHODS), default="all")
    args = app.parse_args()
    selected = getattr(args, "method", "all")
    methods = METHODS if selected == "all" else (selected,)
    try:
        matcher = Matcher()
        if args.command == "match":
            refs = {slot: getattr(args, slot.lower()) for slot in SLOTS}
            result = matcher.match(args.query, refs, methods)
        else:
            result = demo(matcher, methods)
    except (OSError, ValueError, OverflowError, csv.Error) as error:
        print(f"DSRM: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
