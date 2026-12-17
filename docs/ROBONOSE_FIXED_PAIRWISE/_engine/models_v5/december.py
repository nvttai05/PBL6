"""Reserved 1–4 December evaluation for the final V5 encoder."""

from dataclasses import dataclass
import json

from models_v2.improve import Trial, summarize
from scripts.clean_with_v3 import original_label

from .encoder import vectors
from .preprocessing import inputs, prepare_exposure


TEST_DAYS = tuple(f"2026-12-{day:02d}" for day in range(1, 5))


@dataclass(frozen=True)
class TestRecord:
    trial: Trial
    role: str
    drift: float


def load_holdout(data, encoder, training):
    refs = encoder.references[0] if encoder.references else []
    seen = {row.id for row in training} | {ref["trial_id"] for ref in refs}
    hashes = {row.raw_hash for row in training} | {ref["raw_sha256"] for ref in refs}
    sessions = {row.session for row in training}
    records, excluded = [], []
    for day in TEST_DAYS:
        root = data / day
        if not root.is_dir():
            raise FileNotFoundError(root)
        for path in sorted(root.rglob("trials/*/metadata.json")):
            m = json.loads(path.read_text(encoding="utf-8-sig"))
            name = m.get("name") or ""
            label = original_label(name)
            try:
                if m.get("mode") != "HARDWARE" or m.get("status") != "COMPLETE" or not m.get("export_finalized"):
                    raise ValueError("Lượt hardware chưa hoàn chỉnh hoặc bản xuất chưa chốt")
                if label is None:
                    raise ValueError("Mẫu không khí hoặc chưa có nhãn người")
                if (m.get("started_at") or "")[:10] != day:
                    raise ValueError("Ngày metadata khác ngày thư mục")
                baseline, exposure, info = inputs(path.parent, encoder)
                if info["trial_id"] in seen or info["raw_sha256"] in hashes or info["session_id"] in sessions:
                    raise ValueError("Trùng UUID/hash hoặc phiên với dữ liệu học hoặc tham chiếu")
            except (OSError, ValueError, KeyError) as error:
                excluded.append({"day": day, "name": name, "id": m.get("trial_id"), "reason": str(error)})
                continue
            seen.add(info["trial_id"])
            hashes.add(info["raw_sha256"])
            role = "registration" if "_dangky_" in name.casefold() else "verification" if "_xacminh_" in name.casefold() else "ordinary"
            trial = Trial(info["trial_id"], info["raw_sha256"], day, info["session_id"], label,
                          baseline, prepare_exposure(exposure))
            records.append(TestRecord(trial, role, max(info["baseline_drift_pct"].values())))
    return records, excluded


def evaluate(records, model):
    trials = [record.trial for record in records]
    z = vectors(trials, model)
    return evaluate_scores(records, (z @ z.T).tolist())


def rank_query(query, candidates, scores):
    labels = {trial.label for trial in candidates}
    if query.label not in labels or len(labels) < 2:
        return None
    ranking = sorted(zip(candidates, scores, strict=True), key=lambda item: (-item[1], item[0].id))
    rank, positive = next((k, value) for k, (row, value) in enumerate(ranking, 1) if row.label == query.label)
    negative = next(value for row, value in ranking if row.label != query.label)
    return {"day": query.day, "label": query.label, "rank": rank, "top1": ranking[0][0].label,
            "cosine": ranking[0][1], "margin": positive - negative}


def evaluate_scores(records, similarities):
    trials = [record.trial for record in records]
    registration = [i for i, row in enumerate(records) if row.role == "registration"]
    results, unscored = {}, []
    for i, query in enumerate(records):
        if query.role == "registration":
            continue
        if query.role == "verification":
            protocol, gallery = "verification", registration
        else:
            protocol = "cross_session"
            gallery = [j for j, row in enumerate(records) if row.role != "verification" and row.trial.session != query.trial.session]
        result = rank_query(query.trial, [trials[j] for j in gallery], [similarities[i][j] for j in gallery])
        if result is None:
            unscored.append(query.trial.id)
            continue
        results[query.trial.id] = {**result, "protocol": protocol}
    metrics = {key: summarize([(row["label"], row["rank"]) for row in results.values() if row["protocol"] == key])
               for key in ("cross_session", "verification")}
    metrics["by_day"] = {day: summarize([(row["label"], row["rank"]) for row in results.values()
                                          if row["protocol"] == "cross_session" and row["day"] == day]) for day in TEST_DAYS}
    return {**metrics, "queries": results, "unscored": unscored}


def figure_trials(records):
    """Pick by date, protocol and background drift without seeing the rankings."""
    chosen = []
    for day, limit in zip(TEST_DAYS, (3, 2, 2, 3), strict=True):
        rows = sorted((row for row in records if row.trial.day == day and row.role != "registration"),
                      key=lambda row: (row.role == "verification", row.drift, row.trial.id))
        if not rows:
            continue
        selection = [rows[0]]
        if len(rows) > 1:
            selection.append(rows[-1])
        if limit == 3 and len(rows) > 2:
            selection.append(next((row for row in rows[1:-1] if row.trial.label not in {item.trial.label for item in selection}),
                                  rows[len(rows) // 2]))
        chosen.extend(row.trial for row in selection)
    return chosen
