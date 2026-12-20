"""Admin update console which remains available through Product restarts."""
import argparse
from contextlib import asynccontextmanager, closing
import fcntl
import hmac
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
import time
import uuid

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from product.backend.security import COOKIE, csrf_for, digest

from .bundle import MAX_UPLOAD, valid_id
from .manager import Manager, PENDING, TRANSITION, validate_host

STATIC = Path(__file__).resolve().parent/'ui'
PREFIX = '/admin/updates'


def create_app(manager):
    mutation = threading.Lock()

    @asynccontextmanager
    async def lifespan(_):
        with (manager.root/'updater.lock').open('a+b') as lease:
            fcntl.flock(lease,fcntl.LOCK_EX | fcntl.LOCK_NB)
            stop = threading.Event()

            def worker():
                while not stop.wait(.5):
                    try:
                        manager.tick()
                    except Exception as error:
                        logging.getLogger(__name__).error('Updater tick failed: %s',type(error).__name__)
                        stop.wait(5)

            thread = threading.Thread(target=worker,daemon=True)
            thread.start()
            try:
                yield
            finally:
                stop.set()
                thread.join()

    app = FastAPI(lifespan=lifespan,docs_url=None,openapi_url=None,redoc_url=None)

    @app.middleware('http')
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers.update({
            'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff', 'X-Frame-Options':'DENY',
            'Referrer-Policy':'same-origin', 'Content-Security-Policy':
                "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        })
        return response

    def admin(request: Request):
        token = request.cookies.get(COOKIE,'')
        if not token or len(token)>128:
            raise HTTPException(401,'Vui lòng đăng nhập Product')
        with closing(sqlite3.connect(manager.database.as_uri()+'?mode=ro',uri=True,timeout=2)) as con:
            account = con.execute(
                'SELECT u.id,u.role,u.status,s.expires_at FROM auth_sessions s '
                'JOIN users u ON u.id=s.user_id WHERE s.token_hash=?',(digest(token),)
            ).fetchone()
        if not account or account[2]!='ACTIVE' or account[3]<=time.time():
            raise HTTPException(401,'Phiên đăng nhập đã hết hạn')
        if account[1]!='ADMIN':
            raise HTTPException(403,'Chỉ quản trị viên')
        csrf = csrf_for(token)
        if request.method!='GET':
            if request.headers.get('origin')!=manager.settings['origin'] or not hmac.compare_digest(
                request.headers.get('x-csrf-token','').encode(),csrf.encode()
            ):
                raise HTTPException(403,'Origin hoặc CSRF không hợp lệ')
        return account[0],csrf

    @app.get(PREFIX,dependencies=[Depends(admin)])
    @app.get(PREFIX+'/',dependencies=[Depends(admin)])
    def console():
        return FileResponse(STATIC/'index.html',media_type='text/html')

    @app.get(PREFIX+'/console.js',dependencies=[Depends(admin)])
    def script():
        return FileResponse(STATIC/'console.js',media_type='text/javascript')

    @app.get(PREFIX+'/console.css',dependencies=[Depends(admin)])
    def styles():
        return FileResponse(STATIC/'console.css',media_type='text/css')

    @app.get(PREFIX+'/api/status')
    def status(auth=Depends(admin)):
        current = manager.current()
        stable = manager.root/'stable.json'
        previous = json.loads(stable.read_bytes()).get('previous') if stable.exists() else None
        if previous==current:
            previous=None
        jobs = manager.records()
        public = []
        for job in jobs[:20]:
            summary = {key:job[key] for key in ('id','state','updated','message','detail') if key in job}
            if 'manifest' in job:
                manifest = job['manifest']
                summary['release'] = {key:manifest[key] for key in
                                      ('release_id','version','built_at','changelog','target','compatibility','key_id')}
            public.append(summary)
        transitioning = any(item['state'] in TRANSITION for item in jobs)
        actual = None
        reason = 'Job đang chuyển phiên bản' if transitioning else 'Backend chưa xác nhận release'
        try:
            status = manager.local_status()
            actual = status['release_id']
            if not transitioning:
                reason = status['reason'] if actual == current else 'Backend đang chạy khác release đã quản lý'
        except (OSError, ValueError, KeyError):
            pass
        return {'current':current,'version':manager.version(current)['version'],
                'actual':actual,'previous':previous,'jobs':public,'reason':reason,'csrf':auth[1]}

    @app.post(PREFIX+'/api/upload',status_code=202)
    async def upload(request: Request,auth=Depends(admin)):
        if request.headers.get('content-type')!='application/zip':
            raise HTTPException(415,'Chọn gói ZIP đã ký')
        if not mutation.acquire(blocking=False):
            raise HTTPException(409,'Đang tiếp nhận yêu cầu khác')
        try:
            if any(job['state'] in PENDING or job['state']=='READY' for job in manager.records()):
                raise HTTPException(409,'Đã có một gói chờ xử lý')
            try:
                size = int(request.headers.get('content-length','0'))
                if not 0 <= size <= MAX_UPLOAD:
                    raise ValueError
            except ValueError as error:
                raise HTTPException(413,'Gói vượt giới hạn 1 GiB') from error
            try:
                manager.reserve((size or MAX_UPLOAD)+3*1024**3)
            except ValueError as error:
                raise HTTPException(507,str(error)) from error
            identifier=uuid.uuid4().hex
            folder=manager.work(identifier)
            folder.mkdir(mode=0o700)
            received=0
            try:
                with (folder/'bundle.zip').open('xb') as output:
                    async for chunk in request.stream():
                        received+=len(chunk)
                        if received>MAX_UPLOAD:
                            raise HTTPException(413,'Gói vượt giới hạn 1 GiB')
                        output.write(chunk)
                    output.flush()
                    os.fsync(output.fileno())
                if not received:
                    raise HTTPException(422,'Gói trống')
                job={'id':identifier,'actor':auth[0],'created':time.time()}
                manager.write(job,'UPLOADED',message='Đã nhận gói; đang kiểm chữ ký')
            except BaseException:
                (folder/'bundle.zip').unlink(missing_ok=True)
                folder.rmdir()
                raise
            return {'id':identifier}
        finally:
            mutation.release()

    @app.post(PREFIX+'/api/jobs/{identifier}/{operation}',status_code=202)
    def action(identifier: str, operation: str, auth=Depends(admin)):
        try:
            valid_id(identifier)
        except ValueError as error:
            raise HTTPException(404) from error
        with mutation:
            path=manager.work(identifier)/'job.json'
            if not path.is_file():
                raise HTTPException(404)
            job=json.loads(path.read_bytes())
            if operation=='activate' and job['state'] in ({'SUCCEEDED','ROLLED_BACK'} | TRANSITION | {'WAITING_SAFE'}):
                return {'id':identifier}
            if operation=='discard' and job['state']=='READY':
                manager.write(job,'FAILED',message='Admin bỏ qua gói này')
            elif operation=='activate' and job['state']=='READY':
                if any(entry['state'] in PENDING for entry in manager.records()):
                    raise HTTPException(409,'Updater đang bận')
                manager.write(job,'WAITING_SAFE',approved_by=auth[0],approved_at=time.time(),message='Kiểm tra điều kiện an toàn')
            else:
                raise HTTPException(409,'Gói chưa sẵn sàng hoặc thao tác không hợp lệ')
            return {'id':identifier}

    @app.post(PREFIX+'/api/rollback',status_code=202)
    def rollback(auth=Depends(admin)):
        with mutation:
            stable=manager.root/'stable.json'
            snapshot=json.loads(stable.read_bytes()) if stable.exists() else {}
            target=snapshot.get('previous')
            if not target or target==manager.current():
                repeat = next((j for j in manager.records() if j.get('manual_rollback') and j['state'] in PENDING),None)
                if repeat:
                    return {'id':repeat['id']}
                raise HTTPException(409,'Chưa có release ổn định để quay lại')
            repeat=next((j for j in manager.records() if j.get('manual_rollback') and
                         j['state'] in PENDING and j['manifest']['release_id']==target),None)
            if repeat:
                return {'id':repeat['id']}
            if any(j['state'] in PENDING or j['state']=='READY' for j in manager.records()):
                raise HTTPException(409,'Đang có gói chờ xử lý')
            identifier=uuid.uuid4().hex
            manager.work(identifier).mkdir(mode=0o700)
            job={'id':identifier,'created':time.time(),'actor':auth[0],'manual_rollback':True,
                 'manifest':manager.version(target)}
            manager.write(job,'WAITING_SAFE',message='Đang chờ trạm đóng để quay lại bản ổn định')
            return {'id':identifier}

    return app


def main():
    import uvicorn
    parser=argparse.ArgumentParser()
    parser.add_argument('config',type=Path)
    args=parser.parse_args()
    os.umask(0o077)
    validate_host()
    settings=json.loads(args.config.read_bytes())
    uvicorn.run(create_app(Manager(settings)),host='127.0.0.1',port=int(settings['updater_port']),
                proxy_headers=False,access_log=False,workers=1)


if __name__=='__main__':
    main()
