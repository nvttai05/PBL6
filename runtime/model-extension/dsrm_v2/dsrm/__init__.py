"""Standalone DSRM scoring API for D1, D3 and F2."""

from hashlib import sha256
import json
import math
from pathlib import Path

from .preprocessing import CHANNELS, METHODS, load_trial


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "artifacts" / "response720.json"
MODEL_DIR = ROOT / "models"
SLOTS = ("A", "B", "C")


def negative_rms(a, b):
    errors = [(x - y) ** 2 for left, right in zip(a, b, strict=True)
              for x, y in zip(left, right, strict=True)]
    return -math.sqrt(math.fsum(errors) / len(errors))


class Matcher:
    def __init__(self):
        raw = ARTIFACT.read_bytes()
        config = json.loads(raw)
        self.artifact_sha256 = sha256(raw).hexdigest()
        self.models = {}
        self.scale = tuple(config["scale_fixed"])
        if (config["schema"] != "dsrm.response720.v1"
                or config["channels"] != [key for key, _ in CHANNELS]
                or len(self.scale) != len(CHANNELS)
                or any(not math.isfinite(x) or x <= 0 for x in self.scale)):
            raise ValueError("Incompatible Response720 artifact")

    def _model(self, method):
        if method not in METHODS:
            raise ValueError(f"Unknown method: {method}")
        if method not in self.models:
            raw = (MODEL_DIR / f"{method}.json").read_bytes()
            config = json.loads(raw)
            if (not isinstance(config, dict) or config.get("schema") != "dsrm.model.v1"
                    or config.get("method") != method or config.get("metric") != "negative_rms"
                    or config.get("response") != "dsrm.response720.v1"
                    or config.get("anchor") not in ("mean30", "pre30", "midpoint")):
                raise ValueError(f"Incompatible model artifact: {method}")
            self.models[method] = config["anchor"], sha256(raw).hexdigest()
        return self.models[method]

    def rank(self, query, references, method):
        """Rank prepared Trial objects on exactly one reference per A/B/C slot."""
        if set(references) != set(SLOTS):
            raise ValueError("Provide exactly the A, B and C reference slots")
        trials = [query, *(references[slot] for slot in SLOTS)]
        if len({t.uuid for t in trials}) != 4 or len({t.raw_sha256 for t in trials}) != 4:
            raise ValueError("Query and references must be four distinct trials")
        anchor, model_hash = self._model(method)
        query_response = query.response(anchor, self.scale)
        ranking = []
        for slot in SLOTS:
            reference = references[slot]
            score = negative_rms(query_response, reference.response(anchor, self.scale))
            ranking.append({"slot": slot, "reference_id": reference.uuid, "score": score})
        ranking.sort(key=lambda row: -row["score"])
        best, second = (r["score"] for r in ranking[:2])
        margin = best - second
        tied = margin <= 1e-7 + 1e-6 * max(abs(best), abs(second))
        return {
            "model_sha256": model_hash,
            "candidate": None if tied else ranking[0]["slot"],
            "ranking": ranking,
            "maximum": best,
            "margin": margin,
        }

    def match(self, query, references, methods=METHODS):
        """Prepare the raw folders once and return score diagnostics per method."""
        q = load_trial(query)
        refs = {slot: load_trial(path) for slot, path in references.items()}
        return {
            "status": "RESEARCH_ONLY_UNCALIBRATED",
            "decision": None,
            "query_id": q.uuid,
            "artifact_sha256": self.artifact_sha256,
            "pre30_fallback": {"query": q.pre30_fallback,
                               **{slot: ref.pre30_fallback for slot, ref in refs.items()}},
            "methods": {method: self.rank(q, refs, method) for method in methods},
        }
