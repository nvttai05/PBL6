"""Window-level measurements and compact feature contracts for Coffee V6."""

from dataclasses import dataclass
from statistics import median

from robonose_s3.coffee_detection import AVAILABLE_SIGNALS, extract_features

from .features import GAS, center, noise_stats, scaled_trace, slope, trace
from .predict_v5 import WINDOWS


@dataclass(frozen=True)
class Channel:
    windows: tuple
    response: float
    noise: float
    baseline: float
    mad: float
    slope_per_min: float
    residual: float | None


def measure(rows, names=tuple(GAS)):
    signals = tuple((GAS[name], AVAILABLE_SIGNALS[GAS[name]]) for name in names)
    extract_features(rows, signals)
    result = {}
    for name in names:
        data = trace(rows, name)
        anchor, baseline, exposure, mad, noise = noise_stats(data, name)
        if anchor <= 0:
            raise ValueError(f"Nonpositive baseline on {name}")
        windows = []
        for start, end in WINDOWS:
            chunk = [(time, value) for time, value in exposure if start <= time < end]
            if len(chunk) < .8 * (end - start):
                raise ValueError(f"Insufficient {name} coverage in {start}–{end}s")
            windows.append(center(chunk))
        tail = data.recovery[-20:]
        residual = None
        if len(tail) >= 10 and (name != "BME" or all(value > 0 for _, value in tail)):
            residual = center(scaled_trace(tail, anchor, name))
        result[name] = Channel(tuple(windows), center(exposure), noise, anchor, mad, 60 * slope(baseline), residual)
    return result


def direction(name):
    return -1 if name == "BME" else 1


def agreement_scale(training):
    return {name: max(.5, median(max(0., max(direction(name) * v for v in row[name].windows))
                                  for row in training)) for name in ("A3", "BME")}


def agreement(sample, scale, lag):
    a3, bme = sample["A3"].windows, sample["BME"].windows
    def evidence(i, j):
        return min(max(0., a3[i]) / scale["A3"], max(0., -bme[j]) / scale["BME"])

    n = len(WINDOWS)
    pairs = [(evidence(i, j), i, j) for i in range(n)
             for j in range(max(0, i - lag), min(n, i + lag + 1))]
    strongest, i, j = max(pairs, key=lambda p: (p[0], -abs(p[1] - p[2]), -p[1], -p[2]))
    same = [evidence(i, i) for i in range(n)]
    return strongest, i, j, max((a + b) / 2 for a, b in zip(same, same[1:]))


def vector(sample, config, scale):
    result = []
    for name in config["peaks"]:
        responses = [direction(name) * v for v in sample[name].windows]
        if name in config.get("persistent_peaks", ()):
            result.append(max((a + b) / 2 for a, b in zip(responses, responses[1:])))
        else:
            result.append(max(responses))
    mode = config.get("contrast")
    if mode == "phase":
        a0, a3, bme = (sample[name].response for name in ("A0", "A3", "BME"))
    if mode == "window" or config.get("agreement") or config.get("persistence"):
        strength, i, j, sustained = agreement(sample, scale, config.get("lag", 0))
        if "fixed_window" in config:
            i = j = config["fixed_window"]
        if config.get("agreement"):
            result.append(strength)
        if config.get("persistence"):
            result.append(sustained)
        if mode == "window":
            a0 = (sample["A0"].windows[i], sample["A0"].windows[j])
            a3, bme = sample["A3"].windows[i], sample["BME"].windows[j]
    if mode:
        a0_a3, a0_bme = (a0, a0) if mode == "phase" else a0
        d1, d2 = max(0., .5 * a0_a3 - a3), max(0., 1.5 * a0_bme + bme)
        result.extend((d1, d2)[index] for index in config.get("contrast_columns", (0, 1)))
    if config.get("a2_abs"):
        result.append(max(abs(v) for v in sample["A2"].windows))
    return result


def required_channels(config):
    names = set(config["peaks"])
    if config.get("contrast"):
        names.update(("A0", "A3", "BME"))
    if config.get("agreement") or config.get("persistence"):
        names.update(("A3", "BME"))
    if config.get("a2_abs"):
        names.add("A2")
    return tuple(name for name in GAS if name in names)
