"""Read-only adapter for RoboNose dataset-v1 and the DSRM response front."""

import csv
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median
from uuid import UUID


SCHEMA = "robonose.dataset.v1"
CHANNELS = (
    ("tgs2602_voltage_v", "tgs2602"),
    ("mq3_1_voltage_v", "mq3_1"),
    ("mq135_2_voltage_v", "mq135_2"),
    ("mq3_2_voltage_v", "mq3_2"),
    ("gas_resistance_ohm", "bme688"),
    ("humidity_pct", "bme688"),
)
METHODS = ("D1", "D3", "F2")


@dataclass(frozen=True)
class Trial:
    uuid: str
    raw_sha256: str
    mean30: tuple
    pre30: tuple
    exposure: tuple
    pre30_fallback: str | None
    baseline: tuple = ()
    session: str | None = None
    started_at: str | None = None

    def response(self, anchor_name, scale):
        if anchor_name == "mean30":
            anchor = self.mean30
        elif anchor_name == "pre30":
            anchor = self.pre30
        elif anchor_name == "midpoint":
            anchor = tuple((a + b) / 2 for a, b in zip(self.mean30, self.pre30, strict=True))
        else:
            raise ValueError(f"Unknown response anchor: {anchor_name}")
        return tuple(tuple((x - level) / divisor for x in channel)
                     for channel, level, divisor in zip(self.exposure, anchor, scale, strict=True))


def _flag(value):
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "on"}:
        return True
    if text in {"false", "0", "no", "off"}:
        return False
    return None


def _times(rows):
    try:
        times = [float(row.get("mono_s", "")) for row in rows]
    except (ValueError, TypeError) as error:
        raise ValueError("Invalid mono_s") from error
    if not all(map(math.isfinite, times)):
        raise ValueError("Non-finite mono_s")
    return times


def _uniform(times):
    return all(abs(b - a - 1) <= .1 for a, b in zip(times, times[1:]))


def _values(rows, phase):
    channels = []
    for key, prefix in CHANNELS:
        sequence = []
        flags = [prefix + "_fresh", prefix + "_valid"]
        if key == "gas_resistance_ohm":
            flags.extend(("gas_valid", "heater_stable", "new_data"))
        for row in rows:
            if (row.get(prefix + "_status") != "OK"
                    or any(_flag(row.get(flag)) is not True for flag in flags)
                    or any(mark in (row.get(prefix + "_quality") or "") for mark in ("NEGATIVE", "ADC_LIMIT"))):
                raise ValueError(f"{phase}: invalid QC for {key}")
            try:
                value = float(row.get(key, ""))
            except (ValueError, TypeError) as error:
                raise ValueError(f"{phase}: missing or invalid {key}") from error
            valid_range = 0 <= value <= 100 if key == "humidity_pct" else value > 0
            if not math.isfinite(value) or not valid_range:
                raise ValueError(f"{phase}: {key} is outside its physical domain")
            sequence.append(math.log(value) if key == "gas_resistance_ohm" else value)
        channels.append(tuple(sequence))
    return tuple(channels)


def _phase(rows, phase, count):
    selected = [row for row in rows if row.get("phase") == phase]
    if len(selected) != count:
        raise ValueError(f"{phase}: expected {count} rows, found {len(selected)}")
    times = _times(selected)
    if not _uniform(times):
        raise ValueError(f"{phase}: expected 1 Hz with 0.1 s tolerance")
    if any(row.get("air_path_commanded") != "SAMPLE" for row in selected):
        raise ValueError(f"{phase}: expected SAMPLE route")
    return selected, times


def _pre_window(rows, start):
    timed = [(row, _times([row])[0]) for row in rows if row.get("phase") in ("BASELINE", "WAIT_EXPOSURE")]
    window = [(row, t) for row, t in timed if start - 30.000001 <= t < start][-30:]
    times = [t for _, t in window]
    if len(window) != 30 or not _uniform(times) or abs(start - times[-1] - 1) > .1:
        raise ValueError("coverage_or_cadence")
    selected = [row for row, _ in window]
    if any(row.get("air_path_commanded") != "SAMPLE" for row in selected):
        raise ValueError("commanded_route")
    return _values(selected, "PRE_EXPOSURE")


def load_trial(folder):
    """Read an exported trial folder and build all three responses on demand."""
    folder = Path(folder)
    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8-sig"))
    if not isinstance(metadata, dict) or metadata.get("schema") != SCHEMA or metadata.get("status") != "COMPLETE":
        raise ValueError(f"{folder}: expected COMPLETE {SCHEMA} metadata")
    try:
        uid = str(UUID(metadata["trial_id"]))
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ValueError(f"{folder}: invalid trial_id") from error
    raw = (folder / "raw.csv").read_bytes()
    digest = sha256(raw).hexdigest()
    if metadata.get("raw_sha256", digest) != digest:
        raise ValueError(f"{folder}: raw SHA-256 mismatch")
    rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines(keepends=True), strict=True))
    if any(row.get("trial_id") != uid or row.get("schema") != SCHEMA for row in rows):
        raise ValueError(f"{folder}: raw trial_id/schema does not match metadata")
    b_rows, b_times = _phase(rows, "BASELINE", 60)
    e_rows, e_times = _phase(rows, "EXPOSURE", 120)
    if b_times[-1] >= e_times[0]:
        raise ValueError(f"{folder}: BASELINE must precede EXPOSURE")
    baseline = _values(b_rows, "BASELINE")
    exposure = _values(e_rows, "EXPOSURE")
    last30 = [channel[-30:] for channel in baseline]
    reason = None
    try:
        pre = _pre_window(rows, e_times[0])
    except ValueError as error:
        reason = str(error)
        pre = last30
    return Trial(uid, digest, tuple(math.fsum(c) / len(c) for c in last30),
                 tuple(map(median, pre)), exposure, reason, baseline,
                 metadata.get("session_id"), metadata.get("started_at"))
