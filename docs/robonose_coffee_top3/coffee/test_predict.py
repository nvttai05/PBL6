"""Regression checks for the fixed single-sample contract."""

import csv
import json
from pathlib import Path
import tempfile
import unittest

from .features import GAS
from .predict import ARTIFACT, model_logit, predict_file


class FixedModelTests(unittest.TestCase):
    def make_rows(self):
        rows = []
        for phase, num in (("BASELINE", 60), ("EXPOSURE", 120)):
            for second in range(num):
                row = {"trial_id": "test-id", "schema": "robonose.dataset.v1", "mode": "HARDWARE",
                       "phase": phase, "phase_elapsed_s": second, "pump_pwm_pct": 80,
                       "profile_id": "s3_bringup_300_100_t2h2p4.v1", "gas_valid": "True",
                       "heater_stable": "True", "new_data": "True"}
                for key in GAS.values():
                    device = key.removesuffix("_voltage_v") if key.endswith("_voltage_v") else "bme688"
                    row.update({key: 10000. if device == "bme688" else .6, f"{device}_status": "OK",
                                f"{device}_valid": "True", f"{device}_fresh": "True"})
                rows.append(row)
        return rows

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "raw.csv"

    def write_rows(self, rows):
        with self.path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    def test_predict_one_without_training_or_sample_name(self):
        self.write_rows(self.make_rows())
        before = ARTIFACT.read_bytes()
        first = predict_file(self.path)
        self.assertEqual(first["status"], "PREDICTED")
        self.assertEqual(first["has_coffee"], first["logit"] > first["threshold"])
        self.assertEqual(first, predict_file(self.path))
        self.assertEqual(before, ARTIFACT.read_bytes())

    def test_mixed_trials_and_invalid_sensor_are_unavailable(self):
        rows = self.make_rows()
        rows[-1]["trial_id"] = "another-id"
        self.write_rows(rows)
        self.assertEqual(predict_file(self.path)["status"], "UNAVAILABLE")
        for row in rows:
            row["trial_id"] = "test-id"
            row["bme688_valid"] = "False"
        self.write_rows(rows)
        self.assertIsNone(predict_file(self.path)["has_coffee"])

    def test_artifact_cutoff_is_applied(self):
        self.write_rows(self.make_rows())
        model = json.loads(ARTIFACT.read_text(encoding="utf-8"))
        model["threshold"] = predict_file(self.path)["logit"]
        artifact = self.path.with_suffix(".json")
        artifact.write_text(json.dumps(model), encoding="utf-8")
        self.assertFalse(predict_file(self.path, artifact)["has_coffee"])
        self.assertEqual(model_logit([10.], {"mean": [4.], "scale": [2.], "weights": [2.], "intercept": 1.}), 7.)
