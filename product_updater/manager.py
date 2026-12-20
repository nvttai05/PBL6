"""Persistent update jobs and fixed local service lifecycle."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from zipfile import BadZipFile
from urllib.request import build_opener, ProxyHandler

from product.backend.update_gate import admission, synced_flag
from product.backend.services.registry import MODELS, PINS

from .bundle import MAX_TOTAL, SCHEMA, digest, fingerprint, valid_id, verify

TRANSITION = {'SWITCHING','STARTING','CHECKING','ROLLING_BACK','RECOVERY_REQUIRED'}
PENDING = {'UPLOADED','VERIFIED','PREPARING','WAITING_SAFE'} | TRANSITION
UNITS = {'robonose-product-managed.service','robonose-product-update-test.service'}


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf-8', delete=False) as out:
        temporary = Path(out.name)
        json.dump(value, out, ensure_ascii=False)
        out.flush()
        os.fsync(out.fileno())
    temporary.replace(path)
    sync_dir(path.parent)


class Manager:
    def __init__(self, settings):
        self.root = Path(settings['root']).resolve(strict=True)
        self.seed = Path(settings['seed']).resolve(strict=True)
        self.database = Path(settings['database']).resolve(strict=True)
        self.keys = Path(settings['keys']).resolve(strict=True)
        self.product_config = Path(settings['product_config']).resolve(strict=True)
        self.wheels = [Path(path).resolve(strict=True) for path in settings['wheelhouses']]
        self.unit = settings['unit']
        if self.unit not in UNITS:
            raise ValueError('Unsupported systemd unit')
        self.port = int(settings['product_port'])
        self.settings = settings
        self.jobs = self.root / 'jobs'
        self.releases = self.root / 'releases'
        for folder in (self.jobs, self.releases):
            folder.mkdir(mode=0o700, exist_ok=True)
        self.model = fingerprint(self.seed)
        gallery = json.loads((self.seed/'product/ai_extensions/gallery_z_bme/manifest.json').read_bytes())
        self.gallery = hashlib.sha256(json.dumps(gallery,sort_keys=True).encode()).hexdigest()
        self.opener = build_opener(ProxyHandler({}))

    def release(self, identifier):
        return self.releases / valid_id(identifier)

    def current(self):
        target = (self.root/'current').resolve(strict=True)
        if target.parent != self.releases or not (target/'release.json').is_file():
            raise ValueError('Invalid current release')
        return target.name

    def point(self, identifier):
        target = self.release(identifier)
        if not (target/'release.json').is_file():
            raise ValueError('Release is not ready')
        temp = self.root / '.current-next'
        temp.unlink(missing_ok=True)
        temp.symlink_to(Path('releases') / identifier)
        temp.replace(self.root/'current')
        sync_dir(self.root)

    def work(self, identifier):
        return self.jobs / valid_id(identifier)

    def records(self):
        return sorted((json.loads(p.read_bytes()) for p in self.jobs.glob('*/job.json')),
                      key=lambda x:x['created'], reverse=True)

    def write(self, job, state, **values):
        job.update(state=state, updated=time.time(), **values)
        atomic(self.work(job['id'])/'job.json', job)

    def version(self, identifier):
        return json.loads((self.release(identifier)/'release.json').read_bytes())

    def reserve(self, bytes_needed):
        if shutil.disk_usage(self.root).free < bytes_needed:
            raise ValueError('Không đủ dung lượng cho staging, venv và bản sao DB')

    def local_status(self):
        with self.opener.open(f'http://127.0.0.1:{self.port}/api/v1/internal/update-status',timeout=5) as response:
            return json.load(response)

    def busy(self):
        try:
            actual = self.local_status()
            if actual['release_id'] != self.current() or actual['contract'] != 1 or actual['schema'] != SCHEMA:
                return 'Backend đang chạy khác release đã quản lý'
            return None if actual['safe'] else actual['reason']
        except (ValueError, OSError, KeyError):
            return 'Backend chưa sẵn sàng để xác nhận trạm an toàn'

    def systemctl(self, command):
        if command not in ('start','stop'):
            raise ValueError('Unsupported service action')
        subprocess.run(['/usr/bin/systemctl','--user',command,self.unit], check=True, timeout=100,
                       stdout=subprocess.DEVNULL)

    def healthy(self, expected):
        deadline = time.monotonic()+95
        stable = None
        index = self.release(expected)/'frontend/index.html'
        expected_frontend = digest(index)
        assets = re.findall(r'"(/assets/[^"]+\.(?:js|css))"',index.read_text())
        if not any(asset.endswith('.js') for asset in assets):
            raise RuntimeError('Frontend release thiếu JavaScript')
        asset_hashes = {asset:digest(index.parent/asset.lstrip('/')) for asset in assets}
        while time.monotonic() < deadline:
            try:
                actual = self.local_status()
                statuses = actual['models']
                assert actual['contract']==1 and actual['release_id']==expected and actual['schema']==SCHEMA
                assert actual['frontend']==expected_frontend and actual['data_access'] and actual['safe']
                assert all(statuses[task]['status']=='READY' and statuses[task]['synthetic'] is False
                           for task in ('REFERENCE','IDENTIFICATION','COFFEE'))
                assert all(statuses[task]['pipeline_fingerprint']==self.gallery for task in ('REFERENCE','IDENTIFICATION'))
                assert all(actual['model_extensions'][key] ==
                           {'status':'READY','pipeline_fingerprint':PINS[MODELS[key][2]]}
                           for key in ('f2','v6a'))
                with self.opener.open(f'http://127.0.0.1:{self.port}/api/v1/health',timeout=4) as response:
                    assert json.load(response)['status']=='ok'
                with self.opener.open(f'http://127.0.0.1:{self.port}/login',timeout=4) as response:
                    assert hashlib.sha256(response.read()).hexdigest()==expected_frontend
                if stable is None:
                    for asset, expected_hash in asset_hashes.items():
                        with self.opener.open(f'http://127.0.0.1:{self.port}{asset}',timeout=4) as response:
                            assert hashlib.sha256(response.read()).hexdigest()==expected_hash
                stable = stable or time.monotonic()
                if time.monotonic()-stable >= 6:
                    return
            except (AssertionError, KeyError, OSError, ValueError):
                stable = None
                present = subprocess.run(['/usr/bin/systemctl','--user','is-active','--quiet',self.unit],
                                         timeout=5, check=False)
                if present.returncode:
                    raise RuntimeError('Product service đã thoát trước khi qua health check')
            time.sleep(1)
        raise RuntimeError('Health check release, schema, frontend hoặc model thất bại')

    def backup(self, job):
        folder = self.work(job['id'])
        dest = folder/'pre-switch.sqlite3'
        with closing(sqlite3.connect(self.database.as_uri()+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(dest)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA quick_check').fetchone()[0]!='ok':
                raise ValueError('Backup SQLite không toàn vẹn')
        with dest.open('rb') as stream:
            os.fsync(stream.fileno())
        atomic(folder/'pre-switch-config.json', json.loads(self.product_config.read_bytes()))

    def prepare(self, job):
        staging = self.work(job['id'])/'payload'
        self.reserve(MAX_TOTAL + 3*1024**3 + self.database.stat().st_size*2)
        staging.mkdir()
        bundle = self.work(job['id'])/'bundle.zip'
        manifest = verify(bundle, self.keys, self.model, staging)
        identifier = manifest['release_id']
        target = self.release(identifier)
        if target.exists():
            raise ValueError('Release ID đã tồn tại')
        bytes_needed = sum(item['size'] for item in manifest['files'].values())
        self.reserve(bytes_needed*2 + 3*1024**3 + self.database.stat().st_size*2)
        self.write(job,'PREPARING')
        target.mkdir(mode=0o700)
        try:
            # Core, migrations and model files come only from the local seed.
            for name in ('product','robonose_s3','models','BAN_GIAO_ROBONOSE_3_MODELS'):
                shutil.copytree(self.seed/name,target/name,dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns('__pycache__', 'node_modules', 'frontend'))
            shutil.copytree(staging/'product/backend',target/'product/backend',dirs_exist_ok=True)
            # Do not retain a deleted base backend module in the new application.
            for path in (target/'product/backend').rglob('*.py'):
                relative = path.relative_to(target)
                if 'migrations' not in relative.parts and relative.as_posix() not in manifest['files']:
                    path.unlink()
            shutil.move(staging/'frontend',target/'frontend')
            shutil.copyfile(staging/'requirements.lock',target/'requirements.lock')
            paths = [*self.wheels]
            if (staging/'wheels').exists():
                paths.insert(0, staging/'wheels')
            log = self.work(job['id'])/'prepare.log'
            with log.open('wb') as output:
                self.command([sys.executable,'-m','venv',str(target/'.venv')],target,output,90)
                py = str(target/'.venv/bin/python')
                args = [py,'-m','pip','--isolated','install','--no-index','--only-binary=:all:',
                        '--require-hashes','--no-cache-dir','-r',str(staging/'requirements.lock')]
                for path in paths:
                    args.extend(('--find-links',str(path)))
                self.command(args,target,output,600)
                self.command([py,'-m','pip','check'],target,output,45)
                with tempfile.TemporaryDirectory(dir=self.work(job['id'])) as tmp:
                    check = Path(tmp)
                    config = json.loads(self.product_config.read_bytes())
                    config.update(mode='simulation',hardware_enabled=False,serial_port='',update_root=None,
                                  database_path=str(check/'test.sqlite3'),data_root=str(check/'data'),
                                  backup_root=str(check/'backups'),log_path=str(check/'api.log'),
                                  frontend_path=str(target/'frontend'))
                    # The local config can use an absolute model path; use only the seed copy.
                    model = Path(config['ai_model_dir'])
                    config['ai_model_dir']=str(target/'models'/model.parent.name/model.name)
                    atomic(check/'config.json',config)
                    self.command([py,'-c','from product.backend.main import create_app; create_app()'],
                                 target,output,35,check/'config.json')
                    self.command([py,'-m','product.ai_extensions.gallery_z_bme.check'],
                                 target,output,60,check/'config.json')
            subprocess.run(['/usr/bin/sync','-f',str(target)],check=True,timeout=45)
            atomic(target/'release.json',manifest)
            sync_dir(self.releases)
            self.write(job,'READY',message='Đã cài dependency và kiểm AI trong release riêng')
        finally:
            shutil.rmtree(staging)

    @staticmethod
    def command(args, cwd, output, timeout, config=None):
        env = {'PATH':'/usr/bin:/bin','HOME':str(cwd),'LANG':'C.UTF-8',
               'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','PYTHONNOUSERSITE':'1'}
        if config:
            env['ROBONOSE_PRODUCT_CONFIG']=str(config)
        subprocess.run(['/usr/bin/nice','-n','10',*args],cwd=cwd,env=env,
                       stdout=output,stderr=subprocess.STDOUT,timeout=timeout,check=True)

    def activate(self, job):
        why = self.busy()
        if why:
            if time.time() - job.get('approved_at',job['created']) > 900:
                self.write(job,'FAILED',message='Hết 15 phút chờ trạm an toàn; hãy upload release ID mới')
                synced_flag(self.root,'maintenance',False)
            elif job.get('message') != why:
                self.write(job,'WAITING_SAFE',message=why)
            return
        old = self.current()
        new = job['manifest']['release_id']
        if new == old:
            raise ValueError('Release đã chạy')
        self.reserve(self.database.stat().st_size*2 + 64*1024**2)
        if not job.get('manual_rollback'):
            manifest = verify(self.work(job['id'])/'bundle.zip',self.keys,self.model)
            if manifest != job['manifest'] or manifest != self.version(new):
                raise ValueError('Manifest release không khớp dữ liệu đã chuẩn bị')
            for name, record in manifest['files'].items():
                if name.startswith('wheels/'):
                    continue
                path = self.release(new)/name
                if path.is_symlink() or path.stat().st_size != record['size'] or digest(path) != record['sha256']:
                    raise ValueError('File release đã chuẩn bị không còn khớp hash')
        # Persist the gate before publishing any state that recovery may restart.
        synced_flag(self.root,'maintenance',True)
        self.write(job,'SWITCHING',previous=old)
        try:
            self.systemctl('stop')
            from robonose_s3.storage_layout import DatasetLease
            with DatasetLease(self.database.parent/'station-owner'):
                config = json.loads(self.product_config.read_bytes())
                for mode in ('hardware','emulation','simulation'):
                    with DatasetLease(Path(config['data_root'])/mode):
                        pass
                self.backup(job)
                self.point(new)
            self.write(job,'STARTING')
            self.systemctl('start')
            self.write(job,'CHECKING')
            self.healthy(new)
            atomic(self.root/'stable.json',{'previous':old,'current':new})
            self.write(job,'SUCCEEDED',message='Bản đang chạy đã qua kiểm tra')
        except Exception as error:
            self.rollback(job,type(error).__name__)
        if job['state'] in ('SUCCEEDED','ROLLED_BACK'):
            synced_flag(self.root,'maintenance',False)

    def rollback(self, job, detail):
        self.write(job,'ROLLING_BACK',detail=detail)
        synced_flag(self.root,'maintenance',True)
        try:
            old = job['previous']
            self.systemctl('stop')
            self.point(old)
            self.systemctl('start')
            self.healthy(old)
            stable = self.root/'stable.json'
            if stable.exists():
                previous = json.loads(stable.read_bytes())
                # A crash after saving the new pointer metadata may leave it ahead of the job.
                if previous.get('current') != old:
                    atomic(stable,{'previous':job.get('prior_stable'),'current':old})
            self.write(job,'ROLLED_BACK',message='Đã khôi phục release trước với DB hiện có')
            synced_flag(self.root,'maintenance',False)
        except Exception as error:
            self.write(job,'RECOVERY_REQUIRED',message='Cần phục hồi thủ công',detail=type(error).__name__)

    def tick(self):
        job = next((entry for entry in self.records() if entry['state'] in PENDING),None)
        if not job:
            # Complete the last durable terminal outcome after a crash before clearing maintenance.
            last = self.records()[:1]
            if last and last[0]['state'] in ('SUCCEEDED','ROLLED_BACK') and (self.root/'maintenance').exists():
                with admission(self.root,exclusive=True):
                    try:
                        self.healthy(self.current())
                    except RuntimeError:
                        self.write(last[0],'RECOVERY_REQUIRED',message='Cần kiểm tra release hiện tại sau restart')
                    else:
                        synced_flag(self.root,'maintenance',False)
            return
        state = job['state']
        if state=='RECOVERY_REQUIRED':
            return
        if state=='UPLOADED':
            try:
                manifest = verify(self.work(job['id'])/'bundle.zip',self.keys,self.model,rate_limit=12*1024**2)
                if self.release(manifest['release_id']).exists():
                    raise ValueError('Release ID đã tồn tại')
                self.write(job,'VERIFIED',manifest=manifest,message='Chữ ký và toàn bộ hash hợp lệ')
            except (ValueError, OSError, KeyError, TypeError, BadZipFile, RuntimeError, subprocess.SubprocessError) as error:
                detail = str(error) if isinstance(error,ValueError) else type(error).__name__
                self.write(job,'REJECTED',message=detail[:200])
            return
        try:
            with admission(self.root,exclusive=True):
                if state in TRANSITION:
                    self.rollback(job,'Interrupted activation')
                elif state=='PREPARING':
                    self.write(job,'FAILED',message='Chuẩn bị bị gián đoạn. Dùng release ID mới để thử lại')
                elif state=='VERIFIED':
                    why = self.busy()
                    if why:
                        if job.get('message') != why:
                            self.write(job,'VERIFIED',message=why)
                    else:
                        self.prepare(job)
                elif state=='WAITING_SAFE':
                    stable = self.root/'stable.json'
                    job['prior_stable'] = json.loads(stable.read_bytes()).get('previous') if stable.exists() else None
                    self.activate(job)
        except BlockingIOError:
            return
        except Exception as error:
            if (self.root/'maintenance').exists():
                self.write(job,'RECOVERY_REQUIRED',message='Cần xác minh trạng thái bảo trì',detail=type(error).__name__)
            else:
                self.write(job,'FAILED',message='Không thể chuẩn bị hoặc xác minh lại release',
                           detail=str(error)[:200] if isinstance(error,ValueError) else type(error).__name__)


def validate_host():
    if platform.system()!='Linux' or platform.machine()!='aarch64' or sys.version_info[:2]!=(3,11):
        raise ValueError('Updater requires Debian 12 ARM64 and Python 3.11')
    os_release = platform.freedesktop_os_release()
    if os_release.get('ID')!='debian' or os_release.get('VERSION_ID')!='12':
        raise ValueError('Updater requires Debian 12')
