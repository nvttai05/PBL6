"""Real-weight browser checks on synthetic signals in a new isolated database."""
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
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests/product'))
from legacy_fixture import make_sample, seed_sample
from product.backend.cli import bootstrap_admin
from product.backend.config import Settings
from product.backend.database import migrate,make_engine,sessions
from product.backend.models import Person


def main():
    run=ROOT/'runtime/product/real_ai_e2e'/secrets.token_hex(5)
    run.mkdir(parents=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    settings=Settings(database_path=run/'test.sqlite3',data_root=run/'datasets',log_path=run/'api.log',
        backup_root=run/'backups',port=port,ai_adapter='plugin:product.ai_extensions.legacy_models:LegacyModelsAI')
    migrate(settings.database_path)
    password=secrets.token_urlsafe(24)
    bootstrap_admin(settings,'aiadmin','AI test admin',password)
    from sqlalchemy import select
    from product.backend.models import User
    engine=make_engine(settings.database_path)
    with sessions(engine)() as db:
        owner=db.scalar(select(User).where(User.username=='aiadmin'))
        p=Person(owner_id=owner.id,display_name='Danh tính thử tổng hợp',code='AI-E2E',consent=True)
        db.add(p);db.commit();person_id=p.id
        ref=make_sample(settings.data_root/'fixtures/ref',2,p.id)
        query=make_sample(settings.data_root/'fixtures/query')
        seed_sample(db,settings,owner.id,ref,True);seed_sample(db,settings,owner.id,query)
    engine.dispose()
    config=run/'config.json'
    config.write_text(json.dumps({'database_path':str(settings.database_path),'data_root':str(settings.data_root),
        'log_path':str(settings.log_path),'backup_root':str(settings.backup_root),'port':port,'mode':'simulation',
        'ai_adapter':settings.ai_adapter,'allowed_origins':[f'http://127.0.0.1:{port}']}),encoding='utf-8')
    env=dict(os.environ,ROBONOSE_PRODUCT_CONFIG=str(config),ROBONOSE_E2E_URL=f'http://127.0.0.1:{port}',
        ROBONOSE_E2E_ADMIN='aiadmin',ROBONOSE_E2E_PASSWORD=password,ROBONOSE_REAL_AI='1',
        ROBONOSE_AI_REFERENCE=ref['id'],ROBONOSE_AI_QUERY=query['id'],ROBONOSE_AI_PERSON=person_id,
        ROBONOSE_E2E_OUTPUT=str(run/'artifacts'),ROBONOSE_E2E_REPORT=str(run/'browser.json'))
    env.pop('ROBONOSE_PRODUCT_SIMULATION',None)
    node=ROOT/'runtime/product/tools/node-v26.14.0-win-x64'
    env['PATH']=str(node)+os.pathsep+env.get('PATH','')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with (run/'server.log').open('w',encoding='utf-8') as log:
        server=subprocess.Popen([sys.executable,'-m','product.backend.cli','serve'],cwd=ROOT,env=env,
            stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            for _ in range(300):
                if server.poll() is not None:raise RuntimeError('Server exited: '+str(run/'server.log'))
                try:
                    with opener.open(f'http://127.0.0.1:{port}/api/v1/health',timeout=1):break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('AI E2E readiness timed out')
            result=subprocess.run([str(node/'node.exe'),str(ROOT/'product/frontend/node_modules/@playwright/test/cli.js'),
                'test','--grep','@real-ai'],cwd=ROOT/'product/frontend',env=env)
            print('Real AI E2E artifacts:',run)
            return result.returncode
        finally:
            # Stop only this runner's server; its lifespan terminates its AI child.
            import signal
            if server.poll() is None:
                # Uvicorn handles SIGTERM on Windows via terminate only on Unix;
                # request graceful exit using a loopback test-only sentinel is avoided.
                if os.name=='nt':
                    # Kill a runner-owned tree so no orphan model worker remains.
                    subprocess.run(['taskkill','/PID',str(server.pid),'/T','/F'],capture_output=True)
                else:server.send_signal(signal.SIGTERM)
                server.wait(timeout=15)


if __name__=='__main__':
    raise SystemExit(main())
