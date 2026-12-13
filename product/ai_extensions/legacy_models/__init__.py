"""Product plugin for the unchanged legacy ResCNN64 and coffee models."""
import json
import multiprocessing
import threading
import uuid

from .runtime import ROOT, worker


class LegacyModelsAI:
    def __init__(self, settings=None):
        self.timeout = max(.01, (settings.ai_timeout_s if settings else 30)*.8)
        self.lock = threading.Lock()
        self.process = None
        self.connection = None
        self.statuses = {}
        context = multiprocessing.get_context('spawn')
        model_dir = settings.ai_model_dir if settings else ROOT/'models/rescnn64/20261119_053351_6b8717'
        threads = settings.ai_cpu_threads if settings else 1
        child = None
        try:
            parent, child = context.Pipe()
            self.connection = parent
            self.process = context.Process(target=worker, args=(child, str(model_dir), threads), daemon=True)
            self.process.start()
            child.close()
            if not parent.poll(30):
                raise TimeoutError('AI_PREFLIGHT_TIMEOUT')
            self.statuses = json.loads(parent.recv_bytes(8*1024*1024))
        except Exception:
            if child:child.close()
            self.close()

    def get_model_status(self, task):
        if not self.process or not self.process.is_alive():
            return {'status': 'MODEL_NOT_CONFIGURED', 'reason': 'AI_WORKER_OFFLINE', 'synthetic': False}
        return dict(self.statuses[task])

    def _call(self, task, sample, target=None, references=()):
        with self.lock:
            if self.get_model_status(task)['status'] != 'READY':
                return self.get_model_status(task)
            identifier = uuid.uuid4().hex
            request = json.dumps({'id': identifier, 'payload': {'task': task, 'sample': sample,
                                  'target': target, 'references': references}}, allow_nan=False).encode()
            if len(request) > 8*1024*1024:
                return {'status': 'UNAVAILABLE', 'reason': 'AI_REQUEST_TOO_LARGE'}
            try:
                self.connection.send_bytes(request)
                if not self.connection.poll(self.timeout):
                    raise TimeoutError('AI_WORKER_TIMEOUT')
                response = json.loads(self.connection.recv_bytes(8*1024*1024))
                if response['id'] != identifier:
                    raise RuntimeError('AI_RESPONSE_MISMATCH')
                return response['result']
            except (OSError, EOFError, TimeoutError, ValueError, RuntimeError):
                self.close()
                return {'status': 'FAILED', 'reason': 'AI_WORKER_FAILED_OR_TIMEOUT',
                        'message': 'AI worker đã dừng. Khởi động lại backend sau khi kiểm tra lỗi.'}

    def prepare_reference(self, sample, person_id):
        return self._call('REFERENCE', sample, person_id)

    def verify(self, query_sample, target_person_id, references):
        return self._call('VERIFICATION', query_sample, target_person_id, references)

    def identify(self, query_sample, references):
        return self._call('IDENTIFICATION', query_sample, references=references)

    def detect_coffee(self, query_sample):
        return self._call('COFFEE', query_sample)

    def close(self):
        if self.process and self.process.pid:
            if self.process.is_alive():
                self.process.terminate()
            self.process.join(timeout=3)
            if self.process.is_alive():
                self.process.kill()
                self.process.join(timeout=2)
        if self.connection:
            self.connection.close()
