"""Product boundary for the approved reconstructed Gallery Z+BME pipeline."""
import json
import multiprocessing
import threading
from product.ai_extensions.legacy_models import LegacyModelsAI
from .runtime import worker


class GalleryZBMEAI(LegacyModelsAI):
    prepare_existing = True

    def __init__(self, settings):
        self.timeout=max(.01,settings.ai_timeout_s*.8)
        self.lock=threading.Lock();self.process=None;self.connection=None;self.statuses={}
        context=multiprocessing.get_context('spawn');child=None
        try:
            parent,child=context.Pipe();self.connection=parent
            self.process=context.Process(target=worker,args=(child,str(settings.ai_model_dir),
                str(settings.data_root),settings.ai_cpu_threads),daemon=True)
            self.process.start();child.close()
            if not parent.poll(30):raise TimeoutError('GALLERY_PREFLIGHT_TIMEOUT')
            self.statuses=json.loads(parent.recv_bytes(8*1024*1024))
        except Exception:
            if child:child.close()
            self.close()
