"""Export decision errors, signal observations and grouped weak-signal summaries."""

import json
from collections import defaultdict
from itertools import groupby
from math import expm1
from statistics import median

from .benchmark_v6 import OUT, POSITIVE, write_csv


CASES = {
    "619aa027": ("E1", "A3 and BME responses are small and the review SNR gate does not fire.",
                 "Collect paired weak positive and negative person trials in the same session."),
    "a0a71a45": ("E1/E4", "A3 is small and peaks in W6 while BME peaks in W1; allowing one window of lag cannot join them.",
                 "Repeat at controlled sample amounts and measure the timing from sample insertion."),
    "71b6fde2": ("E5", "V5 and V6A retain the correct call. The aligned W6 response is stronger than the full-exposure medians.",
                 "Repeat delayed-response positives, checking that air controls do not show the same late excursion."),
    "2c4cf4d2": ("E3/E8", "A0 and BME both react; aligned D2 is positive. V6A withdraws the positive call close to zero.",
                 "Confirm the negative label and repeat on the same person without coffee."),
    "6209dffd": ("E3/E4/E8", "Aligned D2 is large. A3 and BME have different individual peak windows; V6A withdraws the positive call.",
                 "Verify the negative label and record prior exposure and airflow for a repeat."),
    "fbe083f7": ("E3/E8", "A3 and BME agree in W5 and both contrast penalties are zero. The signal overlaps the positive pattern.",
                 "Confirm the control by collection notes and repeat a same-person coffee/no-coffee pair."),
    "0500f321": ("E1", "A3 full-exposure response is near zero relative to its baseline; BME is small and review evidence is below threshold.",
                 "Repeat at a known small dose with a verified clean baseline and reliable sample presentation."),
    "b7d8323e": ("E1", "Absolute relative responses on A3 and BME are small; BME SNR is below the review threshold.",
                 "Test several dose levels and collect matched blank runs to establish the usable sensitivity range."),
}


def trial_rows(report, name, axis):
    if axis == "nov07":
        return report[axis][name]["trials"]
    return [r for fold in report["archive"][name][axis]["folds"].values() for r in fold["trials"]]


def outcome(row, field):
    value = row[field]
    if value in ("UNAVAILABLE", "UNCERTAIN"):
        return value
    if row["group"] in ("unknown", "ambient"):
        return "UNLABELED"
    return {(True, True): "TP", (True, False): "FN", (False, True): "FP", (False, False): "TN"}[
        row["group"] in POSITIVE, value == "COFFEE"]


def main():
    report = json.loads((OUT / "04_DETAILED_RESULTS.json").read_text(encoding="utf-8"))
    names = tuple(report["archive"])
    by_trial, incorrect = {}, []
    for axis in ("day", "session", "nov07"):
        for name in names:
            for row in trial_rows(report, name, axis):
                uuid = row["uuid"]
                by_trial.setdefault((axis, uuid), {})[name] = row
                info = report["signals"][uuid]
                for mode in ("binary", "review"):
                    event = outcome(row, mode)
                    if event in ("FN", "FP", "UNAVAILABLE", "UNCERTAIN", "UNLABELED") or info["group"] == "person_proxy":
                        incorrect.append({"uuid": uuid, "sample_name": info["sample_name"], "day": info["day"],
                            "session": info["session"], "label_group": info["group"], "label_source": info["label_source"],
                            "axis": axis, "model": name, "fold_configuration": row["configuration"], "mode": mode,
                            "outcome": event, "decision": row[mode], "logit": row["logit"], "threshold": row["threshold"]})
    write_csv(OUT / "08_MISCLASSIFIED_SAMPLES.csv", incorrect)

    descriptions = ["V6 error evidence. Positive and control labels originate from names; person negatives are proxies.",
                    "Physical causes are hypotheses. W1–W6 use the V5 exposure windows."]
    for (axis, uuid), variants in by_trial.items():
        info = report["signals"][uuid]
        current, previous = variants["V6A"], variants["V5"]
        observed = outcome(current, "binary")
        prefix = uuid[:8]
        near = current["binary"] == "COFFEE" and 0 < current["logit"] <= .25
        if not (prefix in CASES or observed in {"FN", "FP"} or near or
                (info["group"] not in {"ambient", "unknown"} and current["binary"] != previous["binary"])):
            continue
        category, explanation, remedy = CASES.get(prefix, (
            "E7/E10", "Decision or margin is observable. A specific physical cause is unconfirmed.",
            "Review raw windows and verify the label in a repeated paired collection."))
        descriptions.extend(("", f"{axis} | {uuid} | {info['sample_name']} | {info['day']} | {info['session']}",
            f"Label = {info['group']} ({info['label_source']}); observed = {observed}; category = {category}",
            f"Evidence: {explanation}", f"Follow-up: {remedy}",
            f"Window agreement = {current.get('agreement')}; V6A contrasts = {current['features'][-2:]}; "
            f"A2 absolute peak = {max(abs(v) for v in info['gas']['A2']['windows']):.4f}",
            "Decisions: " + " | ".join(f"{name} {row['binary']}/{row['review']} logit={row['logit']:.4f} "
                                          f"cut={row['threshold']:.1f}" for name, row in variants.items())))
        for name, gas in info["gas"].items():
            snr = info["diagnostics"][name]["snr"]
            descriptions.append(f"{name}: baseline={gas['baseline']:.5g}, normalized MAD={gas['mad']:.4g}, "
                f"slope/min={gas['slope_per_min']:.4g}, peak={gas['signed_peak']:.4g} in W{gas['peak_window']}, "
                f"SNR*={snr:.4g}, recovery residual={gas['residual']}")
    (OUT / "07_ERROR_ANALYSIS.txt").write_text("\n".join(descriptions) + "\n", encoding="utf-8")

    weak = ["Positive trials by day. Weak = median A3 < 2% or BME log drop < 3 points.",
            "Response units: analog percentage, BME 100 ln ratio, RH percentage points, T Celsius.",
            "Numbers per signal are median(response), median(robust SNR*) and median(abs baseline slope/min)."]
    for day in ("07", "10", "17", "18"):
        axis = "nov07" if day == "07" else "day"
        selected = [row for (split, uuid), row in by_trial.items() if split == axis
                    and report["signals"][uuid]["day"].endswith(day) and row["V6A"]["group"] in POSITIVE]
        items = [report["signals"][x["V6A"]["uuid"]] for x in selected]
        weak.append(f"\n{day}/11: {len(items)} positive, {sum(x['weak'] for x in items)} weak.")
        for name in ("A0", "A1", "A2", "A3", "BME", "RH", "T"):
            diagnostics = [x["diagnostics"][name] for x in items if x["diagnostics"][name] is not None]
            if diagnostics:
                weak.append(f"  {name}: {median(v['response'] for v in diagnostics):.3f}, "
                            f"{median(v['snr'] for v in diagnostics):.3f}, "
                            f"{median(abs(v['baseline_slope_per_min']) for v in diagnostics):.3f}")
        for x in selected:
            r = x["V6A"]
            signal = report["signals"][r["uuid"]]
            peak_gap = abs(signal["gas"]["A3"]["peak_window"] - signal["gas"]["BME"]["peak_window"])
            aligned = [a > 0 and b < 0 for a, b in zip(signal["gas"]["A3"]["windows"],
                                                        signal["gas"]["BME"]["windows"], strict=True)]
            longest = max((sum(1 for _ in run) for active, run in groupby(aligned) if active), default=0)
            a3, bme = signal["gas"]["A3"], signal["gas"]["BME"]
            a3_mv = 10 * a3["baseline"] * a3["response"]
            bme_ohms = bme["baseline"] * expm1(bme["response"] / 100)
            weak.append(f"  {r['uuid'][:8]} {r['group']} weak={r['weak']} {r['review']} logit={r['logit']:.3f} "
                        f"A3 delta≈{a3_mv:.2f} mV BME delta≈{bme_ohms:.1f} ohm "
                        f"peak gap={peak_gap} aligned signed windows={sum(aligned)}/6 longest run={longest} "
                        f"agreement={r['agreement']}")
    sessions = defaultdict(list)
    for record in sorted(report["signals"].values(), key=lambda v: v["started_at"]):
        sessions[record["session"]].append(record)
    pairs = [(previous, current) for records in sessions.values() for previous, current in zip(records, records[1:])
             if previous["group"] in POSITIVE and current["group"] not in POSITIVE]
    weak.append("\nNamed positive followed by another group in the same session, within the locked manifest only:")
    if not pairs:
        weak.append("  No such pair.")
    for previous, current in pairs:
        weak.append(f"  {previous['uuid'][:8]} -> {current['uuid'][:8]} ({current['group']}); "
                    f"previous BME recovery residual={previous['gas']['BME']['residual']}")
    weak.extend(("", "E1: Low measured response can still exceed baseline noise, e.g. a0a71a45 A3 SNR* 7.5.",
                 "E3: fbe083f7 shows paired strong responses; the signal and proxy label require separate checks.",
                 "RH/T differed across days but these observations alone do not show that either variable caused errors.",
                 "Recovery residual includes valve/route changes. Carryover is not identifiable from these trials alone."))
    (OUT / "09_WEAK_SIGNAL_ANALYSIS.txt").write_text("\n".join(weak) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
