"""Feature contracts shared by benchmark training and single-trial inference."""

from dataclasses import dataclass
from itertools import combinations
from math import isfinite, log, log1p, sqrt
from statistics import fmean, median, quantiles

from robonose_s3.coffee_detection import AVAILABLE_SIGNALS, TRUE_FLAGS, extract_features
from robonose_s3.schema import valid_signal


GAS = {label: key for label, key in zip(("A0", "A1", "A2", "A3", "BME"), (
    "tgs2602_voltage_v", "mq3_1_voltage_v", "mq135_2_voltage_v", "mq3_2_voltage_v",
    "gas_resistance_ohm"), strict=True)}
CLIMATE = {"RH": "humidity_pct", "T": "temperature_c"}
CHANNELS = {**GAS, **CLIMATE}
FLOOR = {"A0": .000375, "A1": .000375, "A2": .000375, "A3": .000375,
         "BME": .001, "RH": .05, "T": .05}
WINDOWS = ((5, 30), (40, 80), (85, 105))
CORE = ("A1", "A2", "A3", "BME")
EXTRAS = {"M2": "snr", "M3": "shape", "M4": "A3-BME", "M5": "A2-A3", "M6": "detrend"}


@dataclass(frozen=True)
class Trace:
    baseline: tuple
    exposure: tuple
    recovery: tuple


def points(rows, label, phase):
    key = CHANNELS[label]
    device = AVAILABLE_SIGNALS.get(key, "bme688")
    return tuple((float(row["phase_elapsed_s"]), float(row[key])) for row in rows
                 if row["phase"] == phase and row.get(f"{device}_status") == "OK"
                 and valid_signal(row, key)
                 and (label != "BME" or all(row.get(flag) in TRUE_FLAGS
                                             for flag in ("heater_stable", "new_data"))))


def trace(rows, label):
    return Trace(*(points(rows, label, phase) for phase in ("BASELINE", "EXPOSURE", "RECOVERY")))


def center(points_):
    return median(value for _, value in points_)


def slope(samples):
    times, values = zip(*samples)
    avg_time, avg_value = fmean(times), fmean(values)
    return sum((t - avg_time) * (v - avg_value) for t, v in samples) / sum((t - avg_time)**2 for t in times)


def scaled_trace(samples, anchor, label):
    if label == "BME":
        return tuple((t, 100 * log(v / anchor)) for t, v in samples)
    if label in CLIMATE:
        return tuple((t, v - anchor) for t, v in samples)
    return tuple((t, 100 * (v - anchor) / abs(anchor)) for t, v in samples)


def window_medians(samples):
    values = []
    for start, end in WINDOWS:
        window = [(t, v) for t, v in samples if start <= t < end]
        if len(window) < .8 * (end - start):
            raise ValueError(f"Insufficient coverage in exposure window {start}–{end}s")
        values.append(center(window))
    return values


def noise_stats(data, label):
    anchor = center(data.baseline)
    b = scaled_trace(data.baseline, anchor, label)
    e = scaled_trace(data.exposure, anchor, label)
    mad = median(abs(v) for _, v in b)
    floor = FLOOR[label] * 100 if label == "BME" else FLOOR[label]
    if label in GAS and label != "BME":
        floor *= 100 / abs(anchor)
    return anchor, b, e, mad, max(1.4826 * mad, floor)


def shape(data, label):
    _, _, exposure, _, noise = noise_stats(data, label)
    peak = quantiles([abs(v) for _, v in exposure], n=20, method="inclusive")[18]
    floor = max(peak, 3 * noise)
    normalized = tuple((t, v / floor) for t, v in exposure)
    return normalized, peak, noise


def response_time(samples):
    late = window_medians(samples)[2]
    if abs(late) < .25:
        return 1.
    threshold = abs(late) / 2
    for index in range(len(samples) - 2):
        block = samples[index:index + 3]
        if all(v * late > 0 and abs(v) >= threshold for _, v in block):
            return min(120., block[0][0]) / 120
    return 1.


def area(samples):
    return sum((t1 - t0) * (v0 + v1) / 2 for (t0, v0), (t1, v1) in zip(samples, samples[1:])) / (
        samples[-1][0] - samples[0][0])


def similarity(samples, other, *, template=False):
    if template:
        left, right = zip(*[(v, min(t / 40, 1.)) for t, v in samples])
    else:
        second = dict(other)
        pairs = [(v, second[t]) for t, v in samples if t in second]
        if len(pairs) < 20:
            raise ValueError("Insufficient paired samples")
        left, right = zip(*pairs)
        mean_left, mean_right = fmean(left), fmean(right)
        left, right = [v - mean_left for v in left], [v - mean_right for v in right]
    denom = sqrt(sum(v*v for v in left) * sum(v*v for v in right))
    return sum(v*w for v, w in zip(left, right, strict=True)) / max(denom, 1e-9)


def detrended(data, label):
    _, baseline, exposure, _, noise = noise_stats(data, label)
    drift = median((v1 - v0) / (t1 - t0) for (t0, v0), (t1, v1) in combinations(baseline, 2)
                   if t1 - t0 >= 10)
    end = baseline[-1][0]
    intercept = median(v - drift * (t - end) for t, v in baseline)
    limit = 3 * noise
    corrected = [(t, v - intercept - max(-limit, min(limit, drift * t))) for t, v in exposure]
    return window_medians(corrected)


def feature_vector(rows, channels=CORE, extras=()):
    analog = tuple((GAS[label], AVAILABLE_SIGNALS[GAS[label]]) for label in channels if label != "BME")
    vector = list(extract_features(rows, analog))
    stats = {}
    if "BME" in channels:
        key = GAS["BME"]
        extract_features(rows, ((key, AVAILABLE_SIGNALS[key]),))
        stats["BME"] = trace(rows, "BME")
        anchor = center(stats["BME"].baseline)
        vector.extend(100 * log(v / anchor) for v in window_medians(stats["BME"].exposure))
    if extras:
        stats.update({label: trace(rows, label) for label in channels if label not in stats})
    for extra in extras:
        if extra == "snr":
            for label in channels:
                _, _, exposure, _, noise = noise_stats(stats[label], label)
                vector.append(log1p(abs(center(exposure)) / noise))
        elif extra == "shape":
            for label in channels:
                normalized, _, _ = shape(stats[label], label)
                vector.extend((*window_medians(normalized), area(normalized), 60 * slope(normalized),
                               response_time(normalized), similarity(normalized, None, template=True)))
        elif extra == "detrend":
            for label in channels:
                vector.extend(detrended(stats[label], label))
        elif extra in {"A3-BME", "A2-A3"}:
            left, right = extra.split("-")
            x, px, nx = shape(stats[left], left)
            y, py, ny = shape(stats[right], right)
            vector.extend((window_medians(x)[1] - window_medians(y)[1],
                           log(max(px, 3 * nx) / max(py, 3 * ny)), similarity(x, y),
                           60 * (slope(x) - slope(y)), response_time(x) - response_time(y)))
        else:
            raise ValueError(f"Unknown feature group {extra}")
    if not all(map(isfinite, vector)):
        raise ValueError("Non-finite feature vector")
    return vector


def climate_vector(rows):
    values = []
    for label in CLIMATE:
        data = trace(rows, label)
        if len(data.baseline) < 45 or len(data.exposure) < 90:
            raise ValueError(f"Insufficient {label} coverage")
        anchor = center(data.baseline)
        values.extend((anchor, center(data.exposure) - anchor))
    return values


def diagnostics(rows):
    results = {}
    for label in CHANNELS:
        try:
            data = trace(rows, label)
            anchor, baseline, exposure, mad, noise = noise_stats(data, label)
            response = center(exposure)
            recovery = data.recovery[-20:]
            results[label] = {"baseline_median": anchor, "mad": mad, "noise": noise,
                              "baseline_slope_per_min": 60 * slope(baseline), "response": response,
                              "snr": abs(response) / noise,
                              "recovery_residual": center(scaled_trace(recovery, anchor, label))
                              if len(recovery) >= 10 else None}
        except (ArithmeticError, KeyError, TypeError, ValueError):
            results[label] = None
    return results
