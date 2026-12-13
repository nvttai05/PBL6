"""Run browser checks against an isolated DB/server, then stop that server."""
import argparse
import json
import http.cookiejar
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from product.backend.cli import bootstrap_admin
from product.backend.config import Settings
from product.backend.database import migrate


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--grep',help='Run selected browser tests on an isolated server, without restart scenario')
    args=parser.parse_args()
    run = ROOT / "runtime/product/e2e" / secrets.token_hex(5)
    run.mkdir(parents=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    settings = Settings(database_path=run / "test.sqlite3", log_path=run / "api.log", port=port,
        data_root=run/'datasets',backup_root=run/'backups')
    migrate(settings.database_path)
    password = secrets.token_urlsafe(24)
    bootstrap_admin(settings, "browseradmin", "Admin kiểm thử", password)
    config = run / "config.json"
    config.write_text(json.dumps({"database_path": str(settings.database_path),
        "log_path": str(settings.log_path), "port": port,
        "data_root": str(settings.data_root), "backup_root": str(settings.backup_root),
        "mode": "simulation", "simulation_speed": 2, "ai_adapter": "mock",
        "baseline_s": 4, "wait_prepare_s": 2, "wait_stabilize_s": 2, "exposure_s": 4, "recovery_s": 4,
        "allowed_origins": [f"http://127.0.0.1:{port}"]}), encoding="utf-8")
    environment = dict(os.environ, ROBONOSE_PRODUCT_CONFIG=str(config),
                       ROBONOSE_E2E_URL=f"http://127.0.0.1:{port}",
                       ROBONOSE_E2E_ADMIN="browseradmin", ROBONOSE_E2E_PASSWORD=password,
                       ROBONOSE_E2E_OUTPUT=str(run / "artifacts"), ROBONOSE_E2E_REPORT=str(run/'browser-main.json'))
    node_dir = ROOT / "runtime/product/tools/node-v26.14.0-win-x64"
    environment["PATH"] = str(node_dir) + os.pathsep + environment.get("PATH", "")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with (run / "server.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen([sys.executable, "-m", "product.backend.cli", "serve"],
            cwd=ROOT, env=environment, stdout=log, stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        try:
            ready = False
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("E2E server exited; inspect " + str(run / "server.log"))
                try:
                    with opener.open(f"http://127.0.0.1:{port}/api/v1/health", timeout=1) as response:
                        ready = response.status == 200
                    if ready:
                        break
                except OSError:
                    time.sleep(.1)
            if not ready:
                raise RuntimeError("E2E server readiness timed out")
            selection=['--grep',args.grep] if args.grep else ['--grep-invert','@restart|@visual']
            result = subprocess.run([str(node_dir / "node.exe"),
                str(ROOT / "product/frontend/node_modules/@playwright/test/cli.js"), "test", *selection],
                cwd=ROOT / "product/frontend", env=environment)
            if result.returncode or args.grep:
                print('E2E artifacts:',run)
                return result.returncode
            # Crash only this runner's isolated process, after a real API START.
            jar=http.cookiejar.CookieJar()
            client=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(jar))
            def request(path,body=None,csrf=None):
                headers={'Content-Type':'application/json'}
                if csrf:headers['X-CSRF-Token']=csrf
                req=urllib.request.Request(f'http://127.0.0.1:{port}/api/v1'+path,
                    data=json.dumps(body).encode() if body is not None else None,headers=headers)
                with client.open(req,timeout=10) as response:return json.load(response)
            token=request('/auth/login',{'username':'browseradmin','password':password})['csrf_token']
            request('/admin/device/actions',{'action':'open'},token)
            m=request('/measurements',{'purpose':'IDENTIFICATION','idempotency_key':secrets.token_hex(16)},token)
            for _ in range(50):
                if request('/measurements/'+m['id'])['status']=='CAPTURING':break
                time.sleep(.04)
            else:raise RuntimeError('Restart scenario never entered acquisition')
            server.kill();server.wait(timeout=8)
            server=subprocess.Popen([sys.executable,'-m','product.backend.cli','serve'],cwd=ROOT,env=environment,
                stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            for _ in range(100):
                try:
                    request('/health');break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('Restarted E2E backend did not become ready')
            environment['ROBONOSE_E2E_RESTART_MEASUREMENT']=m['id']
            environment['ROBONOSE_E2E_REPORT']=str(run/'browser-restart.json')
            environment['ROBONOSE_E2E_OUTPUT']=str(run/'artifacts-restart')
            result=subprocess.run([str(node_dir/'node.exe'),str(ROOT/'product/frontend/node_modules/@playwright/test/cli.js'),
                'test','--grep','@restart'],cwd=ROOT/'product/frontend',env=environment)
            summary={'run':str(run),'main':json.loads((run/'browser-main.json').read_text(encoding='utf-8'))['stats'],
                'restart':json.loads((run/'browser-restart.json').read_text(encoding='utf-8'))['stats']}
            (ROOT/'runtime/product/stage07_browser_results.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
            print("E2E artifacts:", run)
            return result.returncode
        finally:
            server.terminate()
            try:
                server.wait(timeout=8)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
