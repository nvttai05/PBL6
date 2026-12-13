"""Encode or compare RoboNose trial exports with a bundled configuration."""

import argparse
import csv
import json
from pathlib import Path

import torch

from handoff_core.core import BaselineCorrector, _build_rescnn64
from preprocess import MODELS, Preprocessor, digest


def load_corrector(options, weights):
    model = BaselineCorrector(**options)
    model.load_state_dict(weights, strict=True)
    return model.eval()


class TrialModel:
    def __init__(self, name):
        self.name = name
        self.preprocessor = Preprocessor(name)
        self.params = self.preprocessor.params
        if name == "features36":
            return
        hashes = self.preprocessor.manifest["sha256"]
        weights_path = self.preprocessor.shared / "model.pt"
        base_hash = digest(weights_path)
        if base_hash != hashes[weights_path.name]:
            raise ValueError("Checksum mismatch for ResCNN64 weights.")
        self.cnn = _build_rescnn64(torch, len(self.preprocessor.settings["labels"]))
        base_state = torch.load(weights_path, map_location="cpu", weights_only=True)
        self.cnn.load_state_dict(base_state["weights"], strict=True)
        self.cnn.eval()

        checkpoint = self.preprocessor.directory / self.params["checkpoint"]
        if digest(checkpoint) != self.params["checkpoint_sha256"]:
            raise ValueError(f"Checksum mismatch for {checkpoint.name}.")
        state = torch.load(checkpoint, map_location="cpu", weights_only=True)
        if (state["schema"] != 1 or state["encoder_sha256"] != base_hash
                or state["settings_sha256"] != hashes["model.json"]):
            raise ValueError(f"{checkpoint.name} does not match the bundled ResCNN64.")
        if name == "v3":
            self.corrector = load_corrector(state["corrector_options"], state["weights"])
        else:
            self.correctors = [load_corrector(state[key]["options"], state[key]["weights"])
                               for key in ("corrected", "filtered")]
            self.fusion = state["fusion_weights"]

    def encode(self, folder):
        arrays, info = self.preprocessor.prepare(folder)
        return self.encode_prepared(arrays), info

    @torch.inference_mode()
    def encode_prepared(self, arrays):
        if "metadata_json" in arrays:
            exported = json.loads(arrays["metadata_json"].item())["model"]
            if exported != self.params["configuration"]:
                raise ValueError(f"Prepared data uses {exported}, expected {self.params['configuration']}.")
        if self.name == "features36":
            return torch.from_numpy(arrays["features36"])
        tensor = torch.from_numpy(arrays["model_input"][None])
        context = torch.from_numpy(arrays["baseline_context"][None])
        if self.name == "v3":
            return self.cnn.encode(self.corrector(context, tensor))[0]
        vectors = [self.cnn.encode(tensor)]
        vectors.extend(self.cnn.encode(corrector(context, tensor)) for corrector in self.correctors)
        return torch.cat([vector * weight ** .5
                          for vector, weight in zip(vectors, self.fusion, strict=True)], dim=-1)[0]

    def score(self, left, right):
        if self.name == "features36":
            return -float(torch.linalg.vector_norm(left - right))
        return float(torch.dot(left, right).clamp(-1, 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--query", required=True, type=Path, help="Trial folder containing raw.csv and metadata.json.")
    parser.add_argument("--candidate", type=Path, nargs="+", default=[],
                        help="Candidate trial folders. Omit to return the query vector.")
    args = parser.parse_args()
    torch.set_num_threads(1)
    try:
        model = TrialModel(args.model)
        query_vector, query = model.encode(args.query)
        output = {"model": model.params["configuration"], "query": query}
        if args.candidate:
            seen_ids = {query["trial_id"]}
            seen_hashes = {query["raw_sha256"]}
            candidates = []
            for folder in args.candidate:
                vector, info = model.encode(folder)
                if info["trial_id"] in seen_ids or info["raw_sha256"] in seen_hashes:
                    raise ValueError(f"Duplicate trial UUID or raw data: {folder}")
                seen_ids.add(info["trial_id"])
                seen_hashes.add(info["raw_sha256"])
                candidates.append({**info, "score": model.score(query_vector, vector)})
            candidates.sort(key=lambda row: (-row["score"], row["trial_id"]))
            output["score_type"] = "negative_euclidean" if args.model == "features36" else "cosine"
            output["ranking"] = candidates
        else:
            output["vector"] = query_vector.tolist()
    except (OSError, ValueError, KeyError, csv.Error) as error:
        parser.exit(2, f"Input or artifact error: {error}\n")
    print(json.dumps(output, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
