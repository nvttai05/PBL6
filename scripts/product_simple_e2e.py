"""Desktop Product E2E: isolated DB/datasets, mock capture or real Gallery weights."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests/product')]
from product.backend.config import Settings
from product.backend.cli import bootstrap_admin
from product.backend.database import migrate,make_engine,sessions
from product.backend.models import Person,User
from sqlalchemy import select


def main():
    real='--real' in sys.argv
    lists='--lists' in sys.argv
    if lists and real:raise ValueError('Choose one isolated scenario')
    run=ROOT/'runtime/product/simple_user_e2e'/secrets.token_hex(5);run.mkdir(parents=True)
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    adapter='plugin:product.ai_extensions.gallery_z_bme:GalleryZBMEAI' if real else 'mock'
    cfg=dict(database_path=str(run/'test.sqlite3'),data_root=str(run/'datasets'),log_path=str(run/'api.log'),
        backup_root=str(run/'backups'),port=port,mode='simulation',ai_adapter=adapter,ai_timeout_s=120,
        allowed_origins=[f'http://127.0.0.1:{port}'])
    if not real:cfg.update(simulation_speed=2,baseline_s=8,wait_prepare_s=4,wait_stabilize_s=4,exposure_s=8,recovery_s=8)
    settings=Settings(**{**cfg,**{k:Path(cfg[k]) for k in ('database_path','data_root','log_path','backup_root')}})
    migrate(settings.database_path);password=secrets.token_urlsafe(24)
    bootstrap_admin(settings,'simpleadmin','Product E2E',password)
    query_id=''
    if lists:
        from test_lists_delete import seed_list
        from product.backend.models import OdorSample
        engine=make_engine(settings.database_path)
        with sessions(engine)() as db:
            owner=db.scalar(select(User).where(User.username=='simpleadmin'))
            ids=seed_list(db,owner.id)
            db.get(OdorSample,ids[1]).display_name='sample1'
            db.get(OdorSample,ids[2]).display_name='Tai_xacminh02'
            for i in range(25):db.add(Person(owner_id=owner.id,display_name=f'List person {i:02}',code='LIST'+str(i),consent=True,created_at=i+1))
            db.commit()
        engine.dispose()
    if real:
        from test_gallery_ai import gallery_sample
        from legacy_fixture import seed_sample
        engine=make_engine(settings.database_path)
        with sessions(engine)() as db:
            owner=db.scalar(select(User).where(User.username=='simpleadmin'))
            for i,name in enumerate(('Tai - generated','Duong - generated','An - generated')):
                p=Person(owner_id=owner.id,display_name=name,code='GEN'+str(i),consent=True);db.add(p);db.commit()
                ref=gallery_sample(settings.data_root/f'ref{i}',1+2*i,p.id);seed_sample(db,settings,owner.id,ref,True)
            query=gallery_sample(settings.data_root/'query',1.01);query_id=seed_sample(db,settings,owner.id,query)
        engine.dispose()
    config=run/'config.json';config.write_text(json.dumps(cfg),encoding='utf-8')
    node=ROOT/'runtime/product/tools/node-v26.14.0-win-x64'
    env=dict(os.environ,ROBONOSE_PRODUCT_CONFIG=str(config),ROBONOSE_E2E_URL=f'http://127.0.0.1:{port}',
        ROBONOSE_E2E_PASSWORD=password,ROBONOSE_SIMPLE_REAL='1' if real else '0',ROBONOSE_SIMPLE_QUERY=query_id,
        ROBONOSE_E2E_OUTPUT=str(run/'artifacts'),ROBONOSE_E2E_REPORT=str(run/'results.json'))
    if lists:env['ROBONOSE_LISTS_E2E']='1'
    env.pop('ROBONOSE_PRODUCT_SIMULATION',None);env['PATH']=str(node)+os.pathsep+env.get('PATH','')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with (run/'server.log').open('w',encoding='utf-8') as log:
        server=subprocess.Popen([sys.executable,'-m','product.backend.cli','serve'],cwd=ROOT,env=env,stdout=log,stderr=log,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            for _ in range(450):
                if server.poll() is not None:raise RuntimeError('Isolated server exited: '+str(run/'server.log'))
                try:
                    with opener.open(f'http://127.0.0.1:{port}/api/v1/health',timeout=1):break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('Readiness timed out')
            result=subprocess.run([str(node/'node.exe'),str(ROOT/'product/frontend/node_modules/@playwright/test/cli.js'),
                'test','lists-profiles.spec.ts' if lists else 'simple-user.spec.ts'],cwd=ROOT/'product/frontend',env=env)
            latest=ROOT/'runtime/product/simple_user_e2e'/('lists-latest.json' if lists else 'real-latest.json' if real else 'mock-latest.json')
            latest.write_text(json.dumps({'run':str(run),'exit_code':result.returncode}),encoding='utf-8')
            print('Desktop E2E artifacts:',run)
            return result.returncode
        finally:
            if server.poll() is None:
                if os.name=='nt':subprocess.run(['taskkill','/PID',str(server.pid),'/T','/F'],capture_output=True)
                else:server.terminate()
                server.wait(timeout=15)


if __name__=='__main__':raise SystemExit(main())
