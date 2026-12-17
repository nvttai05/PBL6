"""Command-line entry point shipped with the RoboNose Fixed Z pairwise bundle."""

import argparse
import csv
import json
import os
from pathlib import Path
import sys
import uuid


def load_trial(path):
    folder = path.resolve(strict=True)
    if folder.is_file() and folder.name == "raw.csv":
        folder = folder.parent
    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8-sig"))
    trial_id = str(uuid.UUID(metadata["trial_id"]))
    return trial_id, folder, metadata.get("name") or folder.name


def main():
    parser = argparse.ArgumentParser(description="Score a reference independently against each supplied trial.")
    parser.add_argument("--reference", required=True, type=Path, help="Trial folder or its raw.csv")
    parser.add_argument("--candidates", required=True, nargs="+", type=Path, help="Trial folders or raw.csv paths")
    parser.add_argument("--csv", type=Path, help="Also write a spreadsheet-compatible CSV")
    args = parser.parse_args()

    try:
        reference, *candidates = [load_trial(path) for path in [args.reference, *args.candidates]]
        paths = {trial_id: folder for trial_id, folder, _ in [reference, *candidates]}
        if len(paths) != 1 + len(candidates):
            raise ValueError("Reference and candidate trial UUIDs must be unique.")
        csv_path = args.csv.resolve() if args.csv else None
        if csv_path and any(csv_path.is_relative_to(folder) for folder in paths.values()):
            raise ValueError("Write the result outside the input trial folders.")

        package = Path(__file__).resolve().parent
        engine = package / "_engine"
        sys.path.insert(0, str(engine))
        os.chdir(engine)
        import torch
        from models_v5.final import MODEL_DIR
        from robonose_s3.rescnn64 import ResCNN64Predictor
        from scripts.compare_ensemble_trials import compare_fixed_pairs

        torch.set_num_threads(1)
        encoder = ResCNN64Predictor(MODEL_DIR, [reference[1].parent])
        result = compare_fixed_pairs(package / "model/fixed_z_pairwise.pt", reference[0],
                                     [trial_id for trial_id, _, _ in candidates], encoder, resolve_trial=paths.__getitem__)
        result["reference_name"] = reference[2]
        names = {trial_id: name for trial_id, _, name in candidates}
        for pair in result["pairs"]:
            pair["candidate_name"] = names[pair["candidate_id"]]
        if csv_path:
            with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["input_order", "reference_name", "candidate_name", "candidate_id", "fixed_z", "v3", "v4", "features36"])
                for pair in result["pairs"]:
                    writer.writerow([pair["input_order"], reference[2], pair["candidate_name"], pair["candidate_id"], pair["score"],
                                     *(pair["components"][key] for key in ("v3", "v4", "features36"))])
        print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
