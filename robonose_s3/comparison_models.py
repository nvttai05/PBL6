"""Per-job comparison registry. Never opens acquisition or imports Torch."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import os
import subprocess
import sys
import threading
import uuid
from .ensemble import MEMBERS, ENSEMBLES, validate_profile
from .handoff_catalog import HANDOFF_KEYS, RECONSTRUCTED_KEYS, staged_entries
from . import additional_models as additional

ROOT = Path(__file__).resolve().parents[1]
KEYS = ('legacy_rescnn64', 'v3', 'v4', 'features36') + ENSEMBLES + HANDOFF_KEYS + additional.IDENTITY
FOLDERS = {'v3': '01_V3', 'v4': '02_V4', 'features36': '03_Features36_Euclid'}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class ComparisonModels:
    def __init__(self, config, roots, legacy=None):
        self.config_path = Path(config).resolve()
        self.config = json.loads(self.config_path.read_text(encoding='utf-8-sig'))
        self.bundle = (ROOT / self.config['bundle_root']).resolve()
        self.python = (ROOT / self.config.get('python', sys.executable)).resolve()
        self.manifest = json.loads((ROOT / self.config['manifest']).read_text(encoding='utf-8'))
        self.roots = [str(Path(p).resolve()) for p in roots]
        self.legacy = legacy
        self.timeout = float(self.config.get('timeout_s', 60))
        self.max_candidates = int(self.config.get('max_candidates', 100))
        if not 1 <= self.timeout <= 300 or not 1 <= self.max_candidates <= 1000:
            raise ValueError('Invalid comparison limits')
        self.lock = threading.Lock()
        self.process = None
        self.closed = False
        self.items = {}
        self._preflight()
        self.profiles_path = (ROOT / self.config['ensemble_profiles']).resolve() if self.config.get('ensemble_profiles') else None
        self.profiles_hash = None
        self.ensemble_timeout = float(self.config.get('ensemble_timeout_s', 180))
        if not 1 <= self.ensemble_timeout <= 300:
            raise ValueError('Invalid ensemble timeout')
        self._ensemble_preflight()
        self.items.update(staged_entries(ROOT, self.config))
        self._reconstructed_preflight()
        self.items.update(additional.entries(self.config,self.python))
        model_dir=getattr(legacy,'model_dir',None) or getattr(legacy,'options',{}).get('model_dir')
        self.legacy_dir=Path(model_dir).resolve() if model_dir else None
        self.legacy_files={}
        if self.legacy_dir:
            for name in ('model.pt','model.json','artifact.json','references.json'):
                if (self.legacy_dir/name).is_file():self.legacy_files[name]=sha(self.legacy_dir/name)
        self.legacy_fingerprint=self._legacy_hash() if self.legacy_dir else None

    def _legacy_hash(self):
        values={'files':{name:sha(self.legacy_dir/name) for name in self.legacy_files},
                'source':{name:sha(Path(__file__).with_name(name)) for name in ('rescnn64.py','signals.py','comparison_worker.py','comparison_models.py')}}
        return hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()

    def _files(self, key):
        names = ['predict.py', 'preprocess.py', 'handoff_core/__init__.py',
                 'handoff_core/core.py', 'handoff_core/signals.py',
                 'shared_rescnn64/model.json', 'shared_rescnn64/bundle_artifact.json',
                 FOLDERS[key] + '/parameters.json']
        if key != 'features36':
            names += ['shared_rescnn64/model.pt', FOLDERS[key] + ('/identity_corrector.pt' if key == 'v3' else '/identity_ensemble.pt')]
        return names

    def _verify(self, key):
        if key in (*additional.IDENTITY,additional.COFFEE):
            return additional.selection(self.config,key)['pipeline_fingerprint']
        if key=='v4_unfiltered':
            return hashlib.sha256((self._verify('v4')+'unfiltered_bundle.v1').encode()).hexdigest()
        if key in RECONSTRUCTED_KEYS:
            path=ROOT/self.config.get('handoff_manifest','configs/dev_handoff_manifest.json')
            manifest=json.loads(path.read_text(encoding='utf-8'))
            root=(ROOT/manifest['root']).resolve()
            for name,expected in manifest['files'].items():
                target=(root/name).resolve()
                if not target.is_relative_to(root) or sha(target)!=expected:
                    raise ValueError('Handoff artifact changed: '+name)
            snapshot={'key':key,'manifest':manifest,'manifest_sha256':sha(path),
                      'members':{m:self._verify('v4_unfiltered' if m=='v4' else m) for m in MEMBERS},
                      'source':sha(Path(__file__).with_name('handoff_bme.py'))}
            return hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()
        if key in ENSEMBLES:
            if not self.profiles_path or sha(self.profiles_path) != self.profiles_hash:
                raise ValueError('Ensemble profiles changed; restart required')
            snapshot = {'profile': self.profiles[key], 'profiles_sha256': self.profiles_hash,
                        'members': {m: self._verify(m) for m in MEMBERS},
                        'fusion_sha256': sha(Path(__file__).with_name('ensemble.py'))}
            return hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
        files = self._files(key)
        for name in files:
            if sha(self.bundle / name) != self.manifest['files'][name]:
                raise ValueError('Artifact changed: ' + name)
        snapshot = {'model_key': key, 'files': {n:self.manifest['files'][n] for n in files},
                    'adapter_sha256': sha(Path(__file__).with_name('comparison_worker.py')),
                    'registry_sha256': sha(Path(__file__)),
                    'v4_smoothing': self.config.get('v4_smoothing') if key == 'v4' else 'none'}
        return hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()

    def _preflight(self):
        dependency_error = None
        try:
            check = subprocess.run([str(self.python), '-B', '-c',
                "import sys,json,numpy,torch; print(json.dumps({'python':sys.version.split()[0],'numpy':numpy.__version__,'torch':torch.__version__}))"],
                capture_output=True, timeout=30, text=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if check.returncode:raise ValueError('NumPy/Torch unavailable in comparison Python')
            self.environment = json.loads(check.stdout)
            version=lambda value:tuple(int(p) for p in value.split('+')[0].split('.')[:2])
            if not (version(self.environment['numpy'])>=(1,26) and version(self.environment['numpy'])<(3,0)
                    and version(self.environment['torch'])>=(2,4) and version(self.environment['torch'])<(3,0)):
                raise ValueError('Unsupported NumPy/Torch versions')
        except (OSError, ValueError, subprocess.TimeoutExpired):
            dependency_error = 'Comparison Python or NumPy/Torch unavailable'
            self.environment = {}
        self.dependency_error=dependency_error
        for key in FOLDERS:
            item = {'model_key':key,'display_name':{'v3':'V3 · MLP + ResCNN64','v4':'V4 · Ensemble 60/20/20','features36':'Features36 · Euclid'}[key],
                    'metric':'negative_euclidean' if key == 'features36' else 'cosine',
                    'vector_dims':{'v3':64,'v4':192,'features36':36}[key],
                    'synthetic_prediction':False,'calibrated':False,'status':'AVAILABLE_UNLOADED',
                    'environment':self.environment}
            try:
                if dependency_error:raise ValueError(dependency_error)
                item['pipeline_fingerprint'] = self._verify(key)
                params = json.loads((self.bundle/FOLDERS[key]/'parameters.json').read_text(encoding='utf-8-sig'))
                item['configuration'] = params['configuration']
                if key == 'v4':
                    item['runtime_smoothing'] = self.config.get('v4_smoothing', 'pending_light3')
                    item['checkpoint_smoothing'] = 'light3'
                    if item['runtime_smoothing'] == 'pending_light3':
                        raise ValueError('Awaiting original light3 formula or explicit replacement approval')
                    if item['runtime_smoothing']!='light3_ma3_replicate_filtered.v1':raise ValueError('Unsupported V4 smoothing config')
                    item['source_configuration']=item['configuration']
                    item['configuration']='V4/median60/std_base/'+item['runtime_smoothing']
                    item['smoothing_note']='MA3 đệm lặp biên chỉ nhánh filtered, được người dùng duyệt; chưa đối chiếu công thức train light3 gốc.'
                if key == 'features36':
                    item['baseline_note'] = 'Nền sát EXPOSURE có thể đã chứa mùi; giữ nguyên cửa sổ và ghi fallback thực tế.'
            except (OSError, ValueError, KeyError) as e:
                item['status']='UNAVAILABLE';item['reason']=str(e)
            self.items[key]=item

    def _ensemble_preflight(self):
        self.profiles = {}
        error = None
        try:
            if self.profiles_path:
                self.profiles_hash = sha(self.profiles_path)
                document = json.loads(self.profiles_path.read_text(encoding='utf-8'))
                if document.get('schema') != 'robonose.ensemble.profiles.v1':
                    raise ValueError('Invalid ensemble profile schema')
                self.profiles = document['profiles']
        except (OSError, ValueError, KeyError) as exc:
            error = str(exc)
        names = ('E1 · Bỏ phiếu đa số', 'E2 · Hợp nhất thứ hạng RRF', 'E3 · Hợp nhất điểm (thử nghiệm)')
        methods = dict(zip(ENSEMBLES, ('vote', 'rrf', 'gallery_minmax')))
        for key, name in zip(ENSEMBLES, names):
            item = {'model_key': key, 'display_name': name, 'type': 'late_fusion',
                    'metric': 'ensemble_'+methods[key], 'vector_dims': None,
                    'synthetic_prediction': False, 'calibrated': False,
                    'status': 'AVAILABLE_UNLOADED', 'environment': self.environment}
            try:
                if error: raise ValueError(error)
                profile = self.profiles[key]
                validate_profile(profile)
                if profile['method'] != methods[key]:
                    raise ValueError('Web ensemble method does not match approved option')
                for m in MEMBERS:
                    if self.items[m]['status'] == 'UNAVAILABLE':
                        raise ValueError(m+': '+self.items[m].get('reason', 'Unavailable member'))
                item.update(profile=deepcopy(profile), configuration=profile['version'],
                            weights=profile['weights'],
                            members={m: deepcopy(self.items[m]) for m in MEMBERS})
                item['pipeline_fingerprint'] = self._verify(key)
            except (OSError, ValueError, KeyError) as exc:
                item.update(status='UNAVAILABLE', reason=str(exc))
            self.items[key] = item

    def describe(self):
        with self.lock:
            items=deepcopy(self.items)
        old=self.legacy.describe() if self.legacy else {}
        items['legacy_rescnn64']={'model_key':'legacy_rescnn64','display_name':'ResCNN64 cũ · Cosine',
            'status':'READY' if old.get('synthetic_prediction') is False and self.legacy_dir and not self.dependency_error else 'UNAVAILABLE',
            'metric':'cosine','vector_dims':64,'configuration':old.get('model_id'),
            'pipeline_fingerprint':self.legacy_fingerprint,'environment':self.environment,
            'synthetic_prediction':old.get('synthetic_prediction'), 'calibrated':False,
            'reason':self.dependency_error or (None if old.get('synthetic_prediction') is False else 'Legacy real model not configured')}
        return [items[k] for k in KEYS]

    def _reconstructed_preflight(self):
        if not self.config.get('enable_reconstructed_bme'):return
        for key in RECONSTRUCTED_KEYS:
            item=self.items[key]
            try:
                if not item.get('artifact_verified'):raise ValueError(item.get('reason','Invalid handoff artifacts'))
                members={m:deepcopy(self.items[m]) for m in MEMBERS}
                if any(v['status']=='UNAVAILABLE' for v in members.values()):
                    raise ValueError('Base model unavailable')
                members['v4'].update(model_key='v4_unfiltered',runtime_smoothing='none',
                    configuration='V4/median60/std_base/none',pipeline_fingerprint=self._verify('v4_unfiltered'),
                    smoothing_note='Không lọc: dependency riêng cho BME tái dựng; không thay V4 MA3 hiện tại.')
                item.update(status='AVAILABLE_UNLOADED',members=members,
                    pipeline_fingerprint=self._verify(key),metric='reconstructed_z_bme',
                    runtime_provenance='USER_APPROVED_RECONSTRUCTION_NOT_ORIGINAL_PARITY',
                    runtime_smoothing='v4_unfiltered',
                    experimental=True,original_runtime_parity=False,configuration=key+'/reconstructed.v1',
                    display_name=item['display_name']+' · tái dựng thử nghiệm',
                    reconstruction_note='Tái dựng theo tài liệu; chưa xác nhận khớp runtime gốc. V4 không lọc.')
                item.pop('reason',None);item.pop('blocker',None)
            except (OSError,ValueError,KeyError) as exc:
                item.update(status='UNAVAILABLE',reason=str(exc))

    def selection(self, key):
        if key not in (*KEYS,additional.COFFEE):raise ValueError('Unknown comparison model')
        if key == 'legacy_rescnn64':
            item=self.describe()[0]
            if self.legacy_dir and self._legacy_hash()!=self.legacy_fingerprint:raise ValueError('Legacy assets changed')
        else:
            item=deepcopy(self.items[key])
            if item['status'] in ('AVAILABLE_UNLOADED','READY','LOADING') and self._verify(key)!=item['pipeline_fingerprint']:
                raise ValueError('Comparison pipeline changed; restart and verify assets')
        if item['status'] not in ('READY','AVAILABLE_UNLOADED','LOADING'):
            raise ValueError(item.get('reason') or 'Comparison model unavailable')
        return item

    def batch_selection(self, keys):
        if not isinstance(keys, list) or not 1 <= len(keys) <= len(KEYS):
            raise ValueError('Select at least one pipeline, within registry limit')
        if not all(isinstance(k, str) for k in keys) or len(set(keys))!=len(keys):
            raise ValueError('Pipeline keys must be unique strings')
        selections = [self.selection(key) for key in keys]
        if any(s['model_key']==additional.COFFEE for s in selections):raise ValueError('Coffee is a separate task')
        dependencies = {}
        for selection in selections:
            if selection['model_key'] in ENSEMBLES or selection['model_key'] in RECONSTRUCTED_KEYS:
                dependencies.update({m['model_key']:m for m in selection['members'].values()})
            else:
                dependencies[selection['model_key']] = selection
        value = {'selections': selections, 'dependencies': dependencies}
        fingerprint = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
        return dict(value, model_key='multi_pipeline', configuration='common_gallery_all.v2',
                    pipeline_fingerprint=fingerprint)

    def _selection_fingerprint(self, selection):
        if 'unknown_policy' in selection:
            from .unknown_detection import snapshot
            old=selection['unknown_policy']
            if snapshot(self.config,old['variant'])['fingerprint']!=old['fingerprint']:
                raise ValueError('Unknown decision policy changed after enqueue')
        key = selection['model_key']
        if key == 'multi_pipeline':
            for member in [*selection['selections'], *selection['dependencies'].values()]:
                if self._selection_fingerprint(member)!=member['pipeline_fingerprint']:
                    raise ValueError('Batch pipeline changed after enqueue')
            value = {name: selection[name] for name in ('selections','dependencies')}
            return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
        return self._legacy_hash() if key=='legacy_rescnn64' else self._verify(key)

    def compare(self, reference_id, candidate_ids, selection):
        key=selection['model_key']
        actual=self._selection_fingerprint(selection)
        if actual!=selection['pipeline_fingerprint']:
            raise ValueError('Comparison artifact no longer matches queued job')
        request={'bundle':str(self.bundle),'roots':self.roots,'selection':selection,
                 'reference_id':reference_id,'candidate_ids':candidate_ids,
                 'manifest':self.manifest,'v4_smoothing':self.config.get('v4_smoothing'),
                 'legacy_dir':str(self.legacy_dir) if self.legacy_dir else None,'legacy_files':self.legacy_files}
        needs_handoff=key in RECONSTRUCTED_KEYS or (key=='multi_pipeline' and any(s['model_key'] in RECONSTRUCTED_KEYS for s in selection['selections']))
        request['handoff']=json.loads((ROOT/self.config.get('handoff_manifest','configs/dev_handoff_manifest.json')).read_text(encoding='utf-8')) if needs_handoff else None
        with self.lock:
            if self.closed:raise RuntimeError('Comparison worker is closed')
            if key in self.items:self.items[key]['status']='LOADING'
            child=subprocess.Popen([str(self.python),'-B','-m','robonose_s3.comparison_worker'],cwd=ROOT,
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.process=child
        try:
            timeout = self.ensemble_timeout if key in (*ENSEMBLES,*RECONSTRUCTED_KEYS,*additional.IDENTITY,additional.COFFEE,'multi_pipeline') else self.timeout
            stdout,stderr=child.communicate(json.dumps(request).encode(),timeout=timeout)
            if child.returncode:raise ValueError(stderr.decode('utf-8',errors='replace').strip()[-2000:] or 'Comparison child failed')
            result=json.loads(stdout)
            result.setdefault('requested_gallery',candidate_ids)
            actual=self._selection_fingerprint(selection)
            if actual!=selection['pipeline_fingerprint']:
                raise ValueError('Comparison assets changed during inference')
            if 'unknown_policy' in selection:
                from .unknown_detection import apply
                apply(result,selection['unknown_policy'])
            self._save_trace(result)
            with self.lock:
                if key in self.items:self.items[key]['status']='READY'
            return result
        except subprocess.TimeoutExpired as e:
            self._terminate(child);child.communicate()
            raise TimeoutError('Comparison model timeout; child terminated') from e
        finally:
            if child.poll() is None:self._terminate(child);child.communicate()
            with self.lock:
                self.process=None
                if key in self.items and self.items[key]['status']=='LOADING':self.items[key]['status']='AVAILABLE_UNLOADED'

    def _save_trace(self, result):
        """Bounded result-only storage on inference thread, never the raw writer."""
        result['trace_saved'] = False
        temp = None
        try:
            root = (ROOT / self.config.get('ensemble_trace_root', 'runtime/ensemble_results')).resolve()
            if not root.is_relative_to((ROOT/'runtime').resolve()):
                raise ValueError('Trace root must be inside workspace runtime')
            maximum = int(self.config.get('ensemble_trace_max_files', 100))
            budget = int(self.config.get('ensemble_trace_max_bytes', 20971520))
            if not 1 <= maximum <= 1000 or not 1024 <= budget <= 100*1024*1024:
                raise ValueError('Invalid trace limits')
            root.mkdir(parents=True, exist_ok=True)
            target = root / ('ensemble-'+uuid.uuid4().hex+'.json')
            result.update(trace_saved=True, trace_path=str(target.relative_to(ROOT)))
            data = json.dumps(result, ensure_ascii=True, allow_nan=False).encode()
            if len(data) > min(budget, 4*1024*1024):
                raise ValueError('Trace result exceeds size limit')
            files = sorted(root.glob('ensemble-*.json'), key=lambda p: p.stat().st_mtime_ns)
            size = sum(p.stat().st_size for p in files)
            while files and (len(files)>=maximum or size+len(data)>budget):
                old=files.pop(0)
                if old.is_symlink() or not old.resolve().is_relative_to(root):
                    raise ValueError('Unsafe trace retention target')
                size -= old.stat().st_size
                old.unlink()
            temp = target.with_suffix('.tmp')
            with temp.open('xb') as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, target)
        except (OSError, ValueError) as exc:
            result.update(trace_saved=False, trace_error=str(exc))
            result.pop('trace_path', None)
        finally:
            if temp:
                try:
                    if temp.exists(): temp.unlink()
                except OSError:
                    pass

    def close(self):
        with self.lock:
            self.closed=True
            if self.process and self.process.poll() is None:self._terminate(self.process)

    def freeze_unknown_policy(self,selection,variant):
        from .unknown_detection import snapshot
        return dict(deepcopy(selection),unknown_policy=snapshot(self.config,variant))

    @staticmethod
    def _terminate(child):
        if os.name=='nt' and child.poll() is None:
            subprocess.run(['taskkill','/PID',str(child.pid),'/T','/F'],capture_output=True,
                           creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if child.poll() is None:child.kill()
