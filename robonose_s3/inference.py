"""Versioned inference boundary with deterministic mock implementations.

The mock backend exercises orchestration only.  It never claims that a
physical odor or identity was recognized, and it does not inspect or mutate
canonical raw data.  A real preprocessor/model can replace ``MockPredictor``
without changing the web API or acquisition owner.
"""
from collections import deque
from copy import deepcopy
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import queue
import threading
import uuid

from .coffee_detection import predict_trial


PREDICTION_SCHEMA = "robonose.prediction.v1"


def _timestamp():
    return datetime.now(timezone.utc).astimezone().isoformat()


def _score(*parts, low=0.0, high=1.0):
    digest = hashlib.sha256("\x1f".join(str(part) for part in parts).encode("utf-8")).digest()
    fraction = int.from_bytes(digest[:8], "big") / ((1 << 64) - 1)
    return low + (high - low) * fraction


class MockPredictor:
    """Deterministic fake results for UI, storage and failure-path testing."""

    model_id = "mock.identity-embedding.v1"
    backend = "MOCK"
    labels = ("P001", "P002", "P003", "P004")

    def describe(self):
        return {
            "model_id": self.model_id,
            "model_backend": self.backend,
            "synthetic_prediction": True,
            "labels": list(self.labels),
            "unknown_calibrated": False,
            "similarity_threshold": None,
            "margin_threshold": None,
        }

    def predict_identity(self, sample_id):
        sample_id = str(sample_id).strip()
        if not sample_id:
            raise ValueError("sample_id is required")
        digest = hashlib.sha256(sample_id.encode("utf-8")).digest()
        forced_unknown = "unknown" in sample_id.casefold()
        is_unknown = forced_unknown or digest[0] % 7 == 0
        if is_unknown:
            predicted_id = None
            confidence = round(_score(self.model_id, sample_id, "unknown", low=.18, high=.49), 4)
            reason = "mock_unknown_threshold"
        else:
            predicted_id = self.labels[digest[1] % len(self.labels)]
            confidence = round(_score(self.model_id, sample_id, "known", low=.68, high=.96), 4)
            reason = "mock_classification_only"
        ranking = [{"label": label, "similarity": confidence if predicted_id == label else
                    round(_score(self.model_id, sample_id, label, high=confidence), 4)}
                   for label in self.labels]
        ranking.sort(key=lambda item: (-item["similarity"], item["label"]))
        return {
            "schema": PREDICTION_SCHEMA,
            "task": "identity",
            "sample_id": sample_id,
            "model_id": self.model_id,
            "model_backend": self.backend,
            "synthetic_prediction": True,
            "predicted_id": predicted_id,
            "confidence": confidence,
            "is_unknown": is_unknown,
            "status": "UNKNOWN" if is_unknown else "MATCHED",
            "reason": reason,
            "ranking": ranking,
            "created_at": _timestamp(),
        }

    def compare(self, reference_id, candidate_ids):
        reference_id = str(reference_id).strip()
        candidates = [str(value).strip() for value in candidate_ids if str(value).strip()]
        if not reference_id:
            raise ValueError("reference_id is required")
        if len(candidates) < 1:
            raise ValueError("At least one candidate is required")
        if len(set(candidates)) != len(candidates):
            raise ValueError("Candidate UUIDs must be unique")
        ranking = []
        for input_order, candidate_id in enumerate(candidates, 1):
            similarity = 1.0 if candidate_id == reference_id else _score(
                self.model_id, reference_id, candidate_id, low=.42, high=.94)
            ranking.append({"candidate_id": candidate_id, "input_order": input_order,
                            "similarity": round(similarity, 4)})
        ranking.sort(key=lambda item: (-item["similarity"], item["candidate_id"]))
        for rank, item in enumerate(ranking, 1):
            item["rank"] = rank
        return {
            "schema": PREDICTION_SCHEMA,
            "task": "reference_comparison",
            "reference_id": reference_id,
            "model_id": self.model_id,
            "model_backend": self.backend,
            "synthetic_prediction": True,
            "status": "RANKED",
            "ranking": ranking,
            "created_at": _timestamp(),
        }


class InferenceCoordinator:
    """One bounded worker; future real inference cannot block acquisition."""

    def __init__(self, predictor=None, event_sink=None, queue_size=16, comparison_models=None):
        self.predictor = predictor or MockPredictor()
        self.comparison_models = comparison_models
        self.event_sink = event_sink
        self.queue = queue.Queue(queue_size)
        self.results = deque(maxlen=128)
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, name="inference-worker", daemon=True)
        self.started = False
        self.sequence = 0

    def start(self):
        if not self.started:
            self.started = True
            self.thread.start()

    def _submit(self, task, payload):
        if self.stopping.is_set():
            raise RuntimeError("Inference worker is stopping")
        with self.lock:
            self.sequence += 1
            job = {"sequence": self.sequence, "job_id": str(uuid.uuid4()), "task": task,
                   "state": "QUEUED", "submitted_at": _timestamp(), "payload": deepcopy(payload),
                   "result": None, "error": None}
            self.results.append(job)
        try:
            self.queue.put_nowait(job)
        except queue.Full:
            with self.lock:
                job["state"] = "FAILED"
                job["error"] = "Inference queue full"
            raise RuntimeError("Inference queue full")
        return deepcopy(job)

    def submit_identity(self, sample_id, coffee_raw=None):
        sample_id = str(sample_id or "").strip()
        if not sample_id:
            raise ValueError("sample_id is required")
        return self._submit("identity", {"sample_id": sample_id, "coffee_raw": coffee_raw})

    @staticmethod
    def _check_coffee(path):
        if path is None:
            return {"status": "UNAVAILABLE", "reason": "Cần mẫu thiết bị đã lưu hoàn chỉnh."}
        try:
            with Path(path).open(encoding="utf-8-sig", newline="") as handle:
                return predict_trial(csv.DictReader(handle, strict=True))
        except (OSError, UnicodeError, csv.Error) as error:
            return {"status": "UNAVAILABLE", "reason": f"Không đọc được tín hiệu. {error}"}

    def submit_comparison(self, reference_id, candidate_ids, model_key=None, model_keys=None, detect_unknown=False, unknown_variant='score_margin'):
        if type(detect_unknown) is not bool:raise ValueError('detect_unknown must be boolean')
        if detect_unknown and not self.comparison_models:raise ValueError('Unknown detection needs the real model registry')
        reference_id = str(reference_id or "").strip()
        candidates = [str(value).strip() for value in candidate_ids if str(value).strip()]
        if not reference_id:
            raise ValueError("reference_id is required")
        if len(candidates) < 1:
            raise ValueError("At least one candidate is required")
        if len(set(candidates)) != len(candidates):
            raise ValueError("Candidate UUIDs must be unique")
        payload={"reference_id": reference_id, "candidate_ids": candidates}
        if self.comparison_models:
            if model_key=='coffee_top3':raise ValueError('Use the separate coffee task')
            reference_id=str(uuid.UUID(reference_id));candidates=[str(uuid.UUID(v)) for v in candidates]
            if reference_id in candidates or len(set(candidates))!=len(candidates):
                raise ValueError('Duplicate or self trial in comparison')
            if len(candidates)>self.comparison_models.max_candidates:raise ValueError('Too many comparison candidates')
            if model_keys is not None and model_key is not None:
                raise ValueError('Use model_key or model_keys, not both')
            payload.update(reference_id=reference_id,candidate_ids=candidates,
                selection=self.comparison_models.batch_selection(model_keys) if model_keys is not None
                else self.comparison_models.selection(model_key or 'legacy_rescnn64'))
            if detect_unknown:payload['selection']=self.comparison_models.freeze_unknown_policy(payload['selection'],unknown_variant)
        elif model_key is not None or model_keys is not None:
            raise ValueError('Comparison model registry is not configured')
        return self._submit("reference_comparison",payload)

    def submit_coffee_models(self, sample_id):
        if not self.comparison_models:raise ValueError('Model registry is not configured')
        from .additional_models import COFFEE
        return self._submit('coffee_models',{'reference_id':str(uuid.UUID(str(sample_id))),
            'candidate_ids':[],'selection':self.comparison_models.selection(COFFEE)})

    def snapshot(self, after=0):
        with self.lock:
            return [deepcopy(item) for item in self.results if item["sequence"] > after]

    def label_result(self, job_id, label, identity=''):
        """Human research annotation only; never changes a trial or a model."""
        identifier=str(uuid.UUID(str(job_id)))
        if label not in ('KNOWN','OUTSIDE_GALLERY','UNLABELED'):raise ValueError('Invalid research label')
        if not isinstance(identity,str) or len(identity)>120:raise ValueError('Identity label exceeds 120 characters')
        if label=='KNOWN' and not identity.strip():raise ValueError('KNOWN needs a confirmed identity')
        with self.lock:
            job=next((j for j in self.results if j['job_id']==identifier),None)
            if not job or job['state']!='SUCCEEDED' or job['task']!='reference_comparison':raise ValueError('Completed comparison job required')
            document={'schema':'robonose.research.annotation.v1','job_id':identifier,'label':label,
                      'confirmed_identity':identity.strip() if label=='KNOWN' else None,
                      'source':'USER_CONFIRMED','recorded_at':_timestamp(),'result':deepcopy(job['result'])}
        root=Path(__file__).resolve().parents[1]/'runtime/model_trials'
        root.mkdir(parents=True,exist_ok=True)
        path=root/(identifier+'-'+uuid.uuid4().hex+'.json')
        with path.open('x',encoding='utf-8') as handle:json.dump(document,handle,ensure_ascii=True,allow_nan=False)
        return {'saved':True,'path':str(path.relative_to(root.parents[1])),'annotation':{k:v for k,v in document.items() if k!='result'}}

    def describe(self):
        describe = getattr(self.predictor, "describe", None)
        if describe:
            return deepcopy(describe())
        return {
            "model_id": getattr(self.predictor, "model_id", "unknown"),
            "model_backend": getattr(self.predictor, "backend", "UNKNOWN"),
            "synthetic_prediction": None,
        }

    def _run(self):
        while not self.stopping.is_set() or not self.queue.empty():
            try:
                job = self.queue.get(timeout=.1)
            except queue.Empty:
                continue
            try:
                with self.lock:
                    job["state"] = "PREDICTING"
                if job["task"] == "identity":
                    coffee = self._check_coffee(job["payload"]["coffee_raw"])
                    with self.lock:
                        job["coffee_check"] = coffee
                    result = self.predictor.predict_identity(job["payload"]["sample_id"])
                else:
                    payload=job['payload']
                    if self.comparison_models:
                        result=self.comparison_models.compare(payload['reference_id'],payload['candidate_ids'],payload['selection'])
                    else:
                        result = self.predictor.compare(payload['reference_id'],payload['candidate_ids'])
                with self.lock:
                    job["state"] = "SUCCEEDED"
                    job["result"] = result
                    job["completed_at"] = _timestamp()
                if self.event_sink:
                    try:
                        self.event_sink(deepcopy(result))
                    except Exception:
                        # Acquisition safety and the result cache do not depend on optional event logging.
                        pass
            except Exception as error:
                with self.lock:
                    job["state"] = "FAILED"
                    job["error"] = f"{type(error).__name__}: {error}"
                    job["completed_at"] = _timestamp()
            finally:
                self.queue.task_done()

    def close(self, timeout=2):
        self.stopping.set()
        if self.comparison_models:self.comparison_models.close()
        if self.started:
            self.thread.join(timeout)
