"""Admission and health contract for the external update service."""
from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path
import sqlite3

from sqlalchemy import select
from starlette.responses import JSONResponse

from .models import DeviceSession, InferenceResult


@contextmanager
def admission(root, *, exclusive=False):
    if root is None:
        yield
        return
    import fcntl

    with (root / 'admission.lock').open('a+b') as handle:
        fcntl.flock(handle, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        try:
            if not exclusive and (root / 'maintenance').exists():
                raise BlockingIOError('Maintenance')
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def synced_flag(root, name, present):
    if root is None:
        return
    path = root / name
    if present:
        with path.open('ab') as handle:
            handle.flush()
            os.fsync(handle.fileno())
    else:
        path.unlink(missing_ok=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class UpdateAdmission:
    def __init__(self, app, root):
        self.app = app
        self.root = root

    async def __call__(self, scope, receive, send):
        method = scope.get('method')
        if scope['type'] != 'http' or method in ('GET', 'HEAD', 'OPTIONS'):
            await self.app(scope, receive, send)
            return
        guard = admission(self.root)
        try:
            guard.__enter__()
        except BlockingIOError:
            await JSONResponse({'detail':'RoboNose đang bảo trì'}, status_code=503)(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            guard.__exit__(None, None, None)


def status(app):
    settings = app.state.settings
    root = settings.update_root
    station, ai = app.state.station, app.state.ai
    with station.lock, app.state.sessions() as db:
        reason = None
        active_session = db.scalar(select(DeviceSession.id).where(DeviceSession.status=='ACTIVE').limit(1))
        pending_ai = db.scalar(select(InferenceResult.id).where(
            InferenceResult.status.in_(('PENDING','RUNNING'))).limit(1))
        if station.state != 'OFFLINE' or station.active_id or station.closing or active_session:
            reason = 'Đóng phiên thiết bị và kết thúc lượt thu trước'
        elif settings.mode == 'hardware' and (root / 'hardware-unconfirmed').exists():
            reason = 'Chưa có xác nhận OFF và flush. Cần người vận hành kiểm tra thiết bị'
        elif ai.stalled or ai.queue.unfinished_tasks or pending_ai:
            reason = 'AI còn việc hoặc cần kiểm tra'
        elif settings.mode == 'hardware':
            # Legacy installations may have operated before the durable marker existed.
            latest = db.scalar(select(DeviceSession).where(DeviceSession.mode=='HARDWARE')
                               .order_by(DeviceSession.created_at.desc(), DeviceSession.id.desc()).limit(1))
            if latest and (latest.status != 'CLOSED' or latest.details.get('off_confirmed') is not True):
                reason = 'Phiên hardware gần nhất chưa xác nhận OFF'
        models = ai.status()
        frontend = settings.frontend_path / 'index.html'
        with closing(sqlite3.connect(settings.database_path.resolve().as_uri()+'?mode=ro', uri=True)) as connection:
            schema = connection.execute('SELECT version_num FROM alembic_version').fetchone()[0]
        return {
            'release_id': os.environ.get('ROBONOSE_RELEASE_ID', ''),
            'contract': 1, 'safe': reason is None, 'reason': reason, 'schema': schema,
            'frontend': hashlib.sha256(frontend.read_bytes()).hexdigest(),
            'model_extensions': {
                key: {name:info.get(name) for name in ('status','pipeline_fingerprint')}
                for key in ('f2','v6a')
                for info in (ai.registry.model_info(key),)
            },
            'data_access': all(os.access(p, os.R_OK | os.W_OK | os.X_OK) for p in
                               (settings.database_path.parent, settings.data_root)),
            'models': {task: {key: value.get(key) for key in ('status','synthetic','pipeline_fingerprint')}
                       for task, value in models.items()},
        }
