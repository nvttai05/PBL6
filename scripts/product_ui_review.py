"""Capture real local UI screenshots on isolated simulation data; no COM."""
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
from product.backend.config import Settings
from product.backend.database import migrate
from product.backend.cli import bootstrap_admin

def main():
    phase=sys.argv[1] if len(sys.argv)>1 else 'after'
    if phase not in ('before','after'):raise ValueError('Expected before or after')
    run=ROOT/'runtime/product/redesign'/f'{phase}_{secrets.token_hex(4)}'
    run.mkdir(parents=True)
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    settings=Settings(database_path=run/'db.sqlite3',data_root=run/'datasets',backup_root=run/'backups',log_path=run/'api.log',port=port)
    migrate(settings.database_path)
    password=secrets.token_urlsafe(24);bootstrap_admin(settings,'visualadmin','Quản trị RoboNose',password)
    config=run/'config.json'
    config.write_text(json.dumps({'database_path':str(settings.database_path),'data_root':str(settings.data_root),
        'backup_root':str(settings.backup_root),'log_path':str(settings.log_path),'port':port,
        'mode':'simulation','simulation_speed':2,'ai_adapter':'mock','baseline_s':4,'wait_prepare_s':2,
        'wait_stabilize_s':2,'exposure_s':4,'recovery_s':4,'allowed_origins':[f'http://127.0.0.1:{port}']}),encoding='utf-8')
    node=ROOT/'runtime/product/tools/node-v26.14.0-win-x64'
    env=dict(os.environ,ROBONOSE_PRODUCT_CONFIG=str(config),ROBONOSE_E2E_URL=f'http://127.0.0.1:{port}',
        ROBONOSE_E2E_ADMIN='visualadmin',ROBONOSE_E2E_PASSWORD=password,ROBONOSE_E2E_OUTPUT=str(run/'screens'),
        ROBONOSE_E2E_REPORT=str(run/'results.json'),ROBONOSE_UI_PHASE=phase)
    env['PATH']=str(node)+os.pathsep+env.get('PATH','')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with (run/'server.log').open('w',encoding='utf-8') as log:
        server=subprocess.Popen([sys.executable,'-m','product.backend.cli','serve'],cwd=ROOT,env=env,stdout=log,stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        try:
            for _ in range(100):
                if server.poll() is not None:raise RuntimeError('Visual server exited')
                try:
                    with opener.open(f'http://127.0.0.1:{port}/api/v1/health',timeout=1):break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('Readiness timeout')
            result=subprocess.run([str(node/'node.exe'),str(ROOT/'product/frontend/node_modules/@playwright/test/cli.js'),
                'test','--grep','@visual'],cwd=ROOT/'product/frontend',env=env)
            (ROOT/f'runtime/product/redesign/{phase}-latest.json').write_text(json.dumps({'run':str(run),'port':port,'exit_code':result.returncode}),encoding='utf-8')
            print('UI screenshots:',run)
            return result.returncode
        finally:
            server.terminate()
            try:server.wait(timeout=8)
            except subprocess.TimeoutExpired:server.kill();server.wait(timeout=5)

if __name__=='__main__':raise SystemExit(main())
