"""Copy recorded trials whose original labels agree with the frozen V3 model."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile

import torch

from models_v2.improve import ARCHIVE_NAMES, TEST_NAMES
from models_v2.learned import checkpoint_hash, inputs, load_corrector
from models_v3 import IDENTITY_ARTIFACT
from models_v3.identity import filter_exposure
from robonose_s3.rescnn64 import ResCNN64Predictor, rank_references

LABELS = {
    **ARCHIVE_NAMES, **TEST_NAMES,
    "aduong": "Dương", "duong_cf_ktx": "Dương", "phuc_f209": "Phúc", "phuc_cf_phongtai": "Phúc",
    "tai": "Tài", "tai&cf": "Tài", "taivscf": "Tài", "tai_cf": "Tài", "tan_cf_phongtai": "tan",
    "toan_cf_phongtai": "toan", "toan_muikhakila_phongtai": "toan",
    "anh_phongtai": "Anh", "huy_phongtai": "Huy", "cuc": "Cúc", "cuc_phongtai": "Cúc", "quoc_f209": "Quốc",
}
REGISTRATION_LABELS = {"duong": "Dương", "phuc": "Phúc", "tai": "Tài"}


def original_label(name):
    key = name.strip().casefold()
    registration = re.fullmatch(r"(duong|phuc|tai)_(?:dangky|xacminh)_\d+", key)
    return REGISTRATION_LABELS[registration[1]] if registration else LABELS.get(key)


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def gallery_vectors(encoder, gallery, corrector, smoothing):
    samples, omitted, trials = [], [], []
    for sample in encoder.references[0]:
        source = gallery / sample["path"]
        try:
            baseline, exposure, info = inputs(source, encoder)
            if info["trial_id"] != sample["trial_id"] or info["raw_sha256"] != sample["raw_sha256"]:
                raise ValueError("UUID hoặc SHA-256 khác manifest tham chiếu")
            samples.append({**sample, "session_id": info["session_id"]})
            trials.append((baseline, exposure))
        except (OSError, ValueError, KeyError) as error:
            omitted.append((sample["trial_id"], sample["label"], str(error)))
    if len({sample["label"] for sample in samples}) < 2:
        raise ValueError("Kho tham chiếu cần ít nhất hai nhãn có dữ liệu tương thích.")
    with torch.inference_mode():
        baseline, exposure = zip(*trials, strict=True)
        adjusted = corrector(torch.stack(baseline), torch.stack([filter_exposure(row, smoothing) for row in exposure]))
        return samples, encoder.model.encode(adjusted).numpy(), omitted


def copy_trial(source, target, raw_hash):
    target.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for path in sorted(source.iterdir()):
        if not path.is_file() or path.is_symlink():
            continue
        digest = checkpoint_hash(path)
        if path.name == "raw.csv" and digest != raw_hash:
            raise ValueError(f"Raw changed since V3 scoring: {path}")
        destination = target / path.name
        if not destination.exists():
            with NamedTemporaryFile(dir=target, suffix=".tmp", delete=False) as temporary:
                staging = Path(temporary.name)
            try:
                shutil.copy2(path, staging)
                if checkpoint_hash(staging) != digest:
                    raise ValueError(f"Copy digest differs from source: {path}")
                staging.rename(destination)
            finally:
                staging.unlink(missing_ok=True)
        if checkpoint_hash(destination) != digest:
            raise ValueError(f"Existing copy differs from source: {destination}")
        hashes[path.name] = digest
    if not {"raw.csv", "metadata.json"}.issubset(hashes):
        raise ValueError(f"Missing raw or metadata in {source}")
    return hashes


def load_trials(data, encoder):
    paths = sorted(data.rglob("trials/*/metadata.json"),
                   key=lambda path: (path.relative_to(data).parts[0] != "hardware", path))
    seen_ids, seen_hashes = set(), set()
    for path in paths:
        metadata = json.loads(path.read_text(encoding="utf-8-sig"))
        name, trial_id = metadata.get("name") or "", metadata.get("trial_id") or ""
        day = (metadata.get("started_at") or "")[:10]
        label = original_label(name)
        source = path.parent.relative_to(data).as_posix()
        fields = (day, name, trial_id, label or "", source)
        try:
            if metadata.get("mode") != "HARDWARE" or metadata.get("status") != "COMPLETE":
                raise ValueError(f"Trạng thái {metadata.get('mode')}/{metadata.get('status')}")
            if not metadata.get("export_finalized"):
                raise ValueError("Bản xuất chưa chốt")
            if label is None:
                raise ValueError("Thiếu nhãn người hoặc là lượt đối chứng")
            baseline, exposure, info = inputs(path.parent, encoder)
        except (OSError, ValueError, KeyError, csv.Error) as error:
            yield fields, "INELIGIBLE", str(error), None
            continue
        digest = info["raw_sha256"]
        if trial_id in seen_ids or digest in seen_hashes:
            yield fields, "DUPLICATE", "Đã xét một bản cùng UUID hoặc SHA-256", None
            continue
        seen_ids.add(trial_id)
        seen_hashes.add(digest)
        yield fields, "", "", (path.parent, baseline, exposure, info)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--gallery", type=Path, default=Path("D:/PBL6/curated_raw"))
    parser.add_argument("--model-dir", type=Path, default=Path("models/rescnn64/20261119_053351_6b8717"))
    parser.add_argument("--output", type=Path, default=Path("data_clean"))
    args = parser.parse_args()
    torch.set_num_threads(1)
    data = args.data.resolve(strict=True)
    output = args.output.resolve()
    gallery = args.gallery.resolve(strict=True)
    if any(output.is_relative_to(source) or source.is_relative_to(output) for source in (data, gallery)):
        parser.error("Output, input data and reference data must be in separate folders.")
    encoder = ResCNN64Predictor(args.model_dir, [data])
    v3 = load_corrector(encoder, IDENTITY_ARTIFACT)
    smoothing = v3.version.removeprefix("v3-smoothed-")
    samples, embeddings, omitted = gallery_vectors(encoder, gallery, v3, smoothing)
    retained, log = [], []
    with torch.inference_mode():
        for fields, status, reason, record in load_trials(data, encoder):
            if record is None:
                log.append((*fields, status, "", "", "", "", "", reason))
                continue
            source, baseline, exposure, info = record
            trial_id, digest, label = info["trial_id"], info["raw_sha256"], fields[3]
            eligible = [i for i, ref in enumerate(samples) if ref["session_id"] != info["session_id"]
                        and ref["trial_id"] != trial_id and ref["raw_sha256"] != digest]
            labels = {samples[i]["label"] for i in eligible}
            if label not in labels or len(labels) < 2:
                log.append((*fields, "MISSING_REFERENCE", "", "", "", "", digest,
                            "Thiếu nhãn đúng hoặc nhãn đối chứng trong kho khác phiên"))
                continue
            adjusted = v3(baseline[None], filter_exposure(exposure, smoothing)[None])
            vector = encoder.model.encode(adjusted).numpy()[0]
            top = rank_references(vector, [samples[i] for i in eligible], embeddings[eligible], trial_id, digest)[0]
            destination = ""
            kept = top["label"] == label
            if kept:
                path = output / source.relative_to(data)
                hashes = copy_trial(source, path, digest)
                destination = path.relative_to(output).as_posix()
                retained.append({"trial_id": trial_id, "label": label, "source": str(source),
                                 "copy": destination, "sha256": hashes})
            log.append((*fields, "KEPT" if kept else "WRONG_TOP1", top["label"], top["similarity"],
                        top["reference_trial_id"], destination, digest, ""))
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "manifest_loc.csv", ("day", "name", "trial_uuid", "label", "source", "decision", "v3_top1", "cosine",
              "reference_uuid", "copy_path", "raw_sha256", "reason"), log)
    write_csv(output / "tham_chieu_khong_dung.csv", ("trial_uuid", "label", "reason"), omitted)
    manifest = {"filter": v3.version, "filter_sha256": checkpoint_hash(IDENTITY_ARTIFACT),
                "gallery": str(gallery), "gallery_trial_ids": [sample["trial_id"] for sample in samples],
                "retained": retained}
    (output / "provenance.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    counts = Counter(row[5] for row in log)
    per_label = Counter(row["label"] for row in retained)
    lines = ["# RoboNose — Lọc toàn bộ dữ liệu bằng V3", "",
             f"Dùng checkpoint `{v3.version}` để tính lại embedding của {len(samples)} lượt tham chiếu tháng 11. "
             f"Có {len(omitted)} lượt tham chiếu bị loại. Mỗi truy vấn dùng kho khác phiên và loại UUID/hash trùng. "
             "V3 lấy nhãn của ứng viên cosine gần nhất. "
             "Chỉ sao chép lượt có Top-1 đúng theo nhãn gốc. UUID và toàn bộ file trong lượt sao chép được kiểm SHA-256.", "",
             f"- Đã duyệt **{len(log)} thư mục lượt** trong toàn bộ cây `data/`, kể cả `data/hardware`. "
             "Bản hợp lệ trong `data/hardware` được ưu tiên khi trùng. Phạm vi quét là các thư mục lượt đã xuất trên đĩa.",
             f"- Giữ **{counts['KEPT']}/{counts['KEPT'] + counts['WRONG_TOP1']} lượt đã chấm**.",
             f"- Top-1 sai **{counts['WRONG_TOP1']}**. Thiếu nhãn trong kho tham chiếu **{counts['MISSING_REFERENCE']}**.",
             f"- Trùng dữ liệu **{counts['DUPLICATE']}**. Không đủ điều kiện chấm **{counts['INELIGIBLE']}**.",
             "- Số lượt giữ theo nhãn " + ", ".join(f"**{label} {n}**" for label, n in sorted(per_label.items())) + ".", "",
             "Tập này ưu tiên các lượt V3 nhận đúng. Một phần dữ liệu tháng 11 từng được dùng trong quá trình phát triển model cũ, "
             "nên tỷ lệ giữ chỉ mô tả kết quả lọc.", "",
             "[Manifest kết quả lọc](manifest_loc.csv) · [Kho tham chiếu bị loại](tham_chieu_khong_dung.csv) · "
             "[Hash nguồn và bản sao](provenance.json)", ""]
    report = output / "BAO_CAO_LOC_DATA_V3.md"
    report.write_text("\n".join((*lines, "")), encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
