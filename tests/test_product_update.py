import json
import stat
import subprocess
from types import SimpleNamespace
import zipfile

import pytest

from product.backend.update_gate import admission, synced_flag
from product_updater import bundle
from product_updater.manager import Manager, atomic


@pytest.fixture
def signed(tmp_path):
    source = tmp_path/'source'
    source.mkdir()
    for name in ('gallery_z_bme','legacy_models'):
        model=source/'product/ai_extensions'/name
        model.mkdir(parents=True)
        (model/'manifest.json').write_text('{}')
    backend=source/'product/backend'
    backend.mkdir()
    for filename in ('main.py','update_gate.py'):
        (backend/filename).write_text('# test')
    frontend=tmp_path/'frontend'
    (frontend/'assets').mkdir(parents=True)
    (frontend/'index.html').write_text('<p>test</p>')
    (frontend/'assets/app.js').write_text('void 0')
    lock=tmp_path/'lock'
    lock.write_text(''.join(f'{name}==1 --hash=sha256:{"1"*64}\n' for name in ('torch','fastapi','uvicorn','sqlalchemy')))
    notes=tmp_path/'notes'
    notes.write_text('Test')
    key=tmp_path/'key'
    keys=tmp_path/'keys'
    keys.mkdir()
    subprocess.run(['openssl','genpkey','-algorithm','ED25519','-out',str(key)],check=True)
    subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(keys/'test.pem')],check=True)
    archive=tmp_path/'signed.zip'
    bundle.build(SimpleNamespace(source=source,frontend=frontend,lock=lock,changelog=notes,private_key=key,
                                 key_id='test',release_id='test-1',version='0.1',output=archive,wheels=[]))
    return archive, keys, key, bundle.fingerprint(source)


def rewrite(src, dst, callback):
    with zipfile.ZipFile(src) as original, zipfile.ZipFile(dst,'x') as changed:
        for info in original.infolist():
            name=info.filename
            changed.writestr(name,callback(name,original.read(name)))
    return dst


def test_signed_and_tampered(signed,tmp_path):
    archive,keys,key,model=signed
    output=tmp_path/'extracted'
    assert bundle.verify(archive,keys,model,output)['release_id']=='test-1'
    assert (output/'frontend/index.html').read_text()=='<p>test</p>'
    modified=rewrite(archive,tmp_path/'edited.zip',lambda n,d: b'<p>fail</p>' if n=='frontend/index.html' else d)
    with pytest.raises(ValueError,match='Hash'):
        bundle.verify(modified,keys,model)
    subprocess.run(['openssl','genpkey','-algorithm','ED25519','-out',str(key)],check=True)
    subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(keys/'test.pem')],check=True)
    with pytest.raises(ValueError,match='Chữ ký'):
        bundle.verify(archive,keys,model)


@pytest.mark.parametrize('field,value',[
    ('target',{'architecture':'amd64','os':'debian-12','python':'3.11'}),
    ('target',{'architecture':'aarch64','os':'debian-12','python':'3.12'}),
    ('compatibility',{'updater':1,'backend':1,'database':'new-schema','models':'changed'}),
    ('compatibility',{'updater':1,'backend':1,'database':bundle.SCHEMA,'models':'changed'}),
])
def test_signed_incompatible(signed,tmp_path,field,value):
    archive,keys,key,model=signed
    with zipfile.ZipFile(archive) as z:
        document=json.loads(z.read('manifest.json'))
    document[field]=value
    raw=json.dumps(document).encode()
    sig=bundle.signature(key,raw)
    rewritten=rewrite(archive,tmp_path/'bad.zip',lambda n,d: {'manifest.json':raw,'manifest.sig':sig}.get(n,d))
    with pytest.raises(ValueError):
        bundle.verify(rewritten,keys,model)


@pytest.mark.parametrize('name,mode',[
    ('../escape',stat.S_IFREG),('/absolute',stat.S_IFREG),('frontend/../escape',stat.S_IFREG),
    ('frontend/link.js',stat.S_IFLNK),('FRONTEND/INDEX.HTML',stat.S_IFREG),
    ('product/backend/migrations/new.py',stat.S_IFREG),('models/weights.pt',stat.S_IFREG),
    ('product_updater/web.py',stat.S_IFREG),
])
def test_archive_entries(signed,tmp_path,name,mode):
    archive,keys,key,model=signed
    modified=rewrite(archive,tmp_path/'bad.zip',lambda _,data:data)
    info=zipfile.ZipInfo(name)
    info.create_system=3
    info.external_attr=(mode | 0o600)<<16
    with zipfile.ZipFile(modified,'a') as z:
        z.writestr(info,'invalid')
    with pytest.raises(ValueError):
        bundle.verify(modified,keys,model)


def test_size_limit_and_locks(signed,tmp_path,monkeypatch):
    archive,keys,key,model=signed
    monkeypatch.setattr(bundle,'MAX_TOTAL',30)
    with pytest.raises(ValueError,match='giải nén'):
        bundle.verify(archive,keys,model)
    with pytest.raises(ValueError):
        bundle.validate_lock(b'--index-url https://test.invalid')
    with admission(tmp_path):
        with pytest.raises(BlockingIOError):
            with admission(tmp_path,exclusive=True):
                pass
    synced_flag(tmp_path,'maintenance',True)
    with pytest.raises(BlockingIOError):
        with admission(tmp_path):
            pass
    synced_flag(tmp_path,'maintenance',False)


@pytest.mark.parametrize('state',['SWITCHING','STARTING','CHECKING','ROLLING_BACK'])
def test_recovery_reselects_before_restart(tmp_path,monkeypatch,state):
    manager=object.__new__(Manager)
    manager.root=tmp_path
    manager.jobs=tmp_path/'jobs'
    manager.releases=tmp_path/'releases'
    for directory in (manager.jobs,manager.releases,manager.work('job'),manager.release('old'),manager.release('new')):
        directory.mkdir()
    for name in ('old','new'):
        atomic(manager.release(name)/'release.json',{'release_id':name})
    manager.point('new')
    calls=[]
    manager.systemctl=lambda command:calls.append(command)
    manager.healthy=lambda release:calls.append(release)
    synced_flag(tmp_path,'maintenance',True)
    manager.write({'id':'job','created':1,'previous':'old'},state)
    manager.tick()
    assert manager.current()=='old'
    assert calls==['stop','start','old']
    assert manager.records()[0]['state']=='ROLLED_BACK'
    assert not (tmp_path/'maintenance').exists()


def test_low_disk(tmp_path,monkeypatch):
    from product_updater import manager as module
    manager=object.__new__(Manager)
    manager.root=tmp_path
    monkeypatch.setattr(module.shutil,'disk_usage',lambda path: SimpleNamespace(free=100))
    with pytest.raises(ValueError,match='dung lượng'):
        manager.reserve(101)


def test_failed_candidate_uses_same_database(tmp_path,monkeypatch):
    manager=object.__new__(Manager)
    manager.root=tmp_path
    manager.jobs=tmp_path/'jobs'
    manager.releases=tmp_path/'releases'
    manager.database=tmp_path/'database.sqlite3'
    manager.database.write_bytes(b'operational bytes')
    manager.product_config=tmp_path/'config.json'
    atomic(manager.product_config, {'data_root':str(tmp_path/'data')})
    for directory in (manager.jobs,manager.releases,manager.work('job'),manager.release('old'),manager.release('new')):
        directory.mkdir()
    for name in ('old','new'):
        atomic(manager.release(name)/'release.json',{'release_id':name})
    manager.point('old')
    manager.busy=lambda:None
    manager.reserve=lambda size:None
    manager.backup=lambda job:None
    calls=[]
    manager.systemctl=lambda command:calls.append(command)

    def health(release):
        calls.append(release)
        if release=='new':
            raise RuntimeError('model not ready')

    manager.healthy=health
    manager.activate({'id':'job','created':1,'manifest':{'release_id':'new'},'manual_rollback':True})
    assert calls==['stop','start','new','stop','start','old']
    assert manager.current()=='old'
    assert manager.records()[0]['state']=='ROLLED_BACK'
    assert manager.database.read_bytes()==b'operational bytes'


def test_waiting_refuses_busy_station_and_ai(tmp_path,monkeypatch):
    manager=object.__new__(Manager)
    manager.root=tmp_path
    manager.jobs=tmp_path/'jobs'
    manager.jobs.mkdir()
    manager.work('job').mkdir()
    manager.systemctl=lambda _: pytest.fail('Device service must remain untouched')
    job={'id':'job','created':10,'approved_at':10,'state':'WAITING_SAFE'}
    monkeypatch.setattr('product_updater.manager.time.time',lambda:11)
    for reason in ('Phiên MONITOR còn mở','AI còn việc','Chưa xác nhận OFF'):
        manager.busy=lambda:reason
        manager.activate(job)
        assert job['state']=='WAITING_SAFE' and job['message']==reason
        assert not (tmp_path/'maintenance').exists()


def test_interruption_preparing_keeps_release(tmp_path):
    manager=object.__new__(Manager)
    manager.root=tmp_path
    manager.jobs=tmp_path/'jobs'
    manager.releases=tmp_path/'releases'
    for folder in (manager.jobs,manager.releases,manager.work('job'),manager.release('old')):
        folder.mkdir()
    atomic(manager.release('old')/'release.json',{'release_id':'old'})
    manager.point('old')
    manager.write({'id':'job','created':1},'PREPARING')
    manager.tick()
    assert manager.current()=='old'
    assert manager.records()[0]['state']=='FAILED'
    assert not (tmp_path/'maintenance').exists()
