"""Read-only bridge to the existing model code; no Serial imports or gallery labels."""
import csv
import hashlib
import json
import math
from collections import OrderedDict
from pathlib import Path

from product.backend.collection_protocol import LEGACY_PROTOCOL, collection_protocol, uses_score_phases

ROOT = Path(__file__).resolve().parents[3]
WARNING = 'Chưa kiểm chứng độ chính xác trên quy trình Product có WAIT_EXPOSURE 90 giây.'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class SampleUnavailable(ValueError):
    pass


class LegacyRuntime:
    def __init__(self, model_dir, threads=1):
        self.model_dir = Path(model_dir)
        self.cache = OrderedDict()
        self.identity = None
        self.statuses = {}
        self.manifest = json.loads(Path(__file__).with_name('manifest.json').read_text(encoding='utf-8'))
        try:
            if digest(ROOT/'robonose_s3/coffee_detection/model.json') != self.manifest['coffee_sha256']:
                raise ValueError('Coffee artifact hash mismatch')
            from robonose_s3.coffee_detection import load_model, predict_trial
            model = load_model()
            for key in ('mean', 'scale', 'weights'):
                if len(model[key]) != 10 or not all(math.isfinite(x) for x in model[key]):
                    raise ValueError('Invalid coffee settings')
            if any(x <= 0 for x in model['scale']) or not math.isfinite(model['intercept']):
                raise ValueError('Invalid coffee scaler')
            self.coffee = predict_trial
            self.coffee_version = model['version'] + ':' + digest(ROOT/'robonose_s3/coffee_detection/model.json')[:16]
            self.statuses['COFFEE'] = self._status(self.coffee_version, 'legacy_coffee.features.v1')
        except Exception as e:
            self.statuses['COFFEE'] = self._missing(type(e).__name__)
        try:
            for name, expected in self.manifest['identity_files'].items():
                if digest(self.model_dir/name) != expected:
                    raise ValueError('Identity artifact hash mismatch')
            import numpy as np
            import torch
            from robonose_s3.rescnn64 import ResCNN64Predictor
            torch.set_num_threads(threads)
            # Preserve the original loader, architecture and artifact verification.
            # Its gallery is never queried; Product supplies all references below.
            self.identity = ResCNN64Predictor(self.model_dir, [ROOT])
            self.np, self.torch = np, torch
            self.identity_version = self.identity.model_id + ':' + digest(self.model_dir/'model.pt')[:16]
            for task in ('REFERENCE', 'VERIFICATION', 'IDENTIFICATION'):
                self.statuses[task] = self._status(self.identity_version, 'legacy_rescnn64.delta_log_center_scale.v1', False)
        except Exception as e:
            for task in ('REFERENCE', 'VERIFICATION', 'IDENTIFICATION'):
                self.statuses[task] = self._missing(type(e).__name__)

    @staticmethod
    def _missing(reason):
        return {'status': 'MODEL_NOT_CONFIGURED', 'reason': reason, 'synthetic': False,
                'message': 'Không nạp được model hoặc dependency; kiểm tra cấu hình và log AI.'}

    @staticmethod
    def _status(version, preprocessor, calibrated=None):
        return {'status': 'READY', 'model_version': version, 'preprocessing_version': preprocessor,
                'synthetic': False, 'calibrated': calibrated, 'protocol_validated': False,
                'warning': WARNING}

    def _check(self, sample):
        raw = Path(sample['raw_path'])
        metadata = json.loads(raw.with_name('metadata.json').read_text(encoding='utf-8-sig'))
        if (not metadata.get('export_finalized') or metadata.get('status') != 'COMPLETE'
                or digest(raw) != sample['raw_sha256']
                or metadata.get('trial_id') != sample['metadata'].get('trial_id')):
            raise SampleUnavailable('SAMPLE_NOT_FINALIZED_OR_HASH_MISMATCH')
        config = sample['config']
        if not uses_score_phases(config):
            raise SampleUnavailable('INCOMPATIBLE_PHASE_DURATIONS: cần nền 60s, chờ 90s và thu 120s')
        protocol = sample.get('collection_protocol_version')
        if protocol != LEGACY_PROTOCOL and ('recovery_s' not in config or protocol != collection_protocol(config)):
            raise SampleUnavailable('UNSUPPORTED_COLLECTION_PROTOCOL')
        if config.get('simulation_speed', 1) != 1:
            raise SampleUnavailable('ACCELERATED_COLLECTION_NOT_SUPPORTED')
        # Coffee has no sensor contract manifest of its own. Apply the conservative
        # installed S3 acquisition contract, without claiming training equivalence.
        from robonose_s3.rescnn64 import _check_compatibility
        try:
            _check_compatibility(metadata, self.manifest['compatibility'])
        except ValueError as e:
            raise SampleUnavailable('INCOMPATIBLE_DEVICE_CONFIGURATION') from e
        return raw

    def _encode(self, sample):
        raw = self._check(sample)
        key = sample['raw_sha256']
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        from robonose_s3.rescnn64 import prepare_trial
        tensor, info = prepare_trial(raw.parent,
            baseline_warn=self.identity.settings.get('baseline_warn', False),
            compatibility=self.identity.artifact['compatibility'])
        scaled = (tensor-self.identity.center)/self.identity.scale
        with self.torch.inference_mode():
            vector = self.identity.model.encode(self.torch.as_tensor(scaled[None], dtype=self.torch.float32))
        vector = vector.detach().cpu().numpy()[0]
        if vector.shape != (64,) or not self.np.isfinite(vector).all() or not self.np.isclose(self.np.linalg.norm(vector), 1, atol=1e-4):
            raise SampleUnavailable('INVALID_EMBEDDING')
        result = vector, info['warnings']
        self.cache[key] = result
        if len(self.cache) > 256:
            self.cache.popitem(last=False)
        return result

    def execute(self, task, sample, target=None, references=()):
        try:
            if self.statuses[task]['status'] != 'READY':
                return self.statuses[task]
            if task == 'COFFEE':
                raw = self._check(sample)
                with raw.open(encoding='utf-8-sig', newline='') as handle:
                    result = self.coffee(list(csv.DictReader(handle, strict=True)))
                if result['status'] != 'PREDICTED':
                    return {'status': 'UNAVAILABLE', 'reason': 'COFFEE_INPUT_INVALID', 'message': result['reason']}
                return {'decision': 'DETECTED' if result['has_coffee'] else 'NOT_DETECTED',
                        'message': 'Có dấu hiệu cà phê trong mẫu.' if result['has_coffee'] else 'Không phát hiện dấu hiệu cà phê trong mẫu.',
                        'warnings': [WARNING]}
            vector, warnings = self._encode(sample)
            if task == 'REFERENCE':
                return {'status': 'SUCCEEDED', 'artifact': {
                    'schema': 'robonose.product.legacy_embedding.v1', 'sample_id': sample['id'],
                    'trial_id': sample['metadata']['trial_id'], 'person_id': target,
                    'raw_sha256': sample['raw_sha256'], 'model_version': self.identity_version,
                    'preprocessing_version': self.statuses[task]['preprocessing_version'],
                    'embedding': vector.tolist()}, 'warnings': [*warnings, WARNING]}
            ranked, skipped = [], []
            for ref in sorted(references, key=lambda x: x['id']):
                if ref['id'] == sample['id'] or ref['raw_sha256'] == sample['raw_sha256']:
                    continue
                if task == 'VERIFICATION' and ref['person_id'] != target:
                    continue
                try:
                    # Always recompute/cache from immutable raw, never trust DB vectors blindly.
                    other, ref_warnings = self._encode(ref)
                except (ValueError, OSError, KeyError) as e:
                    skipped.append({'sample_id': ref['id'], 'reason': type(e).__name__})
                    continue
                score = float(self.np.clip(other @ vector, -1, 1))
                ranked.append({'person_id': ref['person_id'], 'sample_id': ref['id'],
                               'similarity': score, 'warnings': ref_warnings})
            if not ranked:
                return {'status': 'NO_REFERENCE', 'reason': 'NO_COMPATIBLE_REFERENCE', 'skipped_references': skipped}
            ranked.sort(key=lambda x: (-x['similarity'], x['person_id'], x['sample_id']))
            best = {}
            for candidate in ranked:
                best.setdefault(candidate['person_id'], candidate)
            candidates = list(best.values())
            for candidate in candidates:
                candidate['similarity'] = round(candidate['similarity'], 6)
            return {'decision': 'SIMILARITY_ONLY' if task == 'VERIFICATION' else 'RANKED_ONLY',
                    'message': 'Chỉ đối sánh độ tương đồng; chưa có ngưỡng hiệu chuẩn để xác nhận danh tính.',
                    'target_person_id': target, 'candidates': candidates,
                    'similarity': candidates[0]['similarity'], 'calibrated': False,
                    'warnings': [*warnings, WARNING], 'skipped_references': skipped}
        except (ValueError, OSError, KeyError, TypeError) as e:
            # Never return filesystem paths or tracebacks to a user.
            reason = str(e) if isinstance(e, SampleUnavailable) else 'INCOMPATIBLE_OR_INVALID_SAMPLE'
            if not isinstance(e, SampleUnavailable):
                for fragment, code in (('expected', 'PHASE_ROW_COUNT_MISMATCH'),
                        ('timestamps', 'SAMPLING_TIME_INVALID'), ('missing/invalid/unknown', 'INVALID_SENSOR_DATA'),
                        ('constant throughout', 'CONSTANT_GAS_SIGNAL'), ('physical domain', 'SIGNAL_OUTSIDE_DOMAIN'),
                        ('Baseline drift', 'BASELINE_UNSTABLE')):
                    if fragment in str(e):
                        reason = code
                        break
            return {'status': 'UNAVAILABLE', 'reason': reason,
                    'message': 'Mẫu không đáp ứng đầu vào model. Kiểm tra timing, profile, cờ hợp lệ và độ phủ pha.'}


def worker(connection, model_dir, threads):
    """Single child owns Torch, no native code is run in the acquisition process."""
    try:
        runtime = LegacyRuntime(model_dir, threads)
        connection.send_bytes(json.dumps(runtime.statuses, allow_nan=False).encode())
        while True:
            request = json.loads(connection.recv_bytes(8*1024*1024))
            result = runtime.execute(**request['payload'])
            connection.send_bytes(json.dumps({'id': request['id'], 'result': result}, allow_nan=False).encode())
    except (EOFError, BrokenPipeError):
        pass
    finally:
        connection.close()
