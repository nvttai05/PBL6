from contextlib import asynccontextmanager
import logging
from logging.handlers import RotatingFileHandler
import secrets
import time
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import delete, func, select, text, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import Settings
from .database import make_engine, sessions
from .models import AuthSession, SystemLog, User, Measurement, OdorSample, Person
from .schemas import AccountStatus, Credentials, PasswordChange, ProfileUpdate, Registration, UserView
from .security import (COOKIE, DUMMY_HASH, MAX_REQUEST_BYTES, AuthLimiter,
                       RequestBodyLimit, SecurityAudit, admin_user, client_ip, csrf_for,
                       csrf_user, current_user, db_session, digest, new_session, passwords)
from .services.measurement import StationService
from .services.ai import AIService
from .api.workflows import router
from .api.model_selection import router as model_router
from .services.result_led import create_result_led
from .lists import page
from .update_gate import UpdateAdmission, status as update_status


def audit(db, actor, action, message):
    db.add(SystemLog(actor_id=actor.id if actor else None, action=action, message=message))


def public_user(user):
    return UserView.model_validate(user).model_dump()


def create_app(settings: Settings | None = None):
    settings = settings or Settings.load()

    @asynccontextmanager
    async def lifespan(app):
        settings.log_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        handler = RotatingFileHandler(settings.log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        logger = logging.getLogger("robonose.product")
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)
        engine = make_engine(settings.database_path)
        try:
            with engine.connect() as connection:
                revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
                if revision != "0003_model_selection":
                    raise RuntimeError("Database migration required: python -m product.backend.cli migrate")
            app.state.sessions = sessions(engine)
            app.state.limiter = AuthLimiter()
            app.state.station = StationService(settings, app.state.sessions)
            app.state.result_led = create_result_led(settings)
            app.state.station.result_led = app.state.result_led
            app.state.ai = AIService(settings, app.state.sessions, app.state.result_led)
            if settings.ai_adapter.startswith("plugin:"):
                for task, status in app.state.ai.status().items():
                    if status.get("status") not in ("READY", "UNAVAILABLE"):
                        logger.warning("security_event=MODEL_PREFLIGHT_FAILED task=%s", task)
            logger.info("Product started; mode=%s; hardware_enabled=%s", settings.mode, settings.hardware_enabled)
            yield
        finally:
            try:
                if getattr(app.state, 'result_led', None) is not None:
                    app.state.result_led.close()
                if hasattr(app.state, 'station'): app.state.station.shutdown()
                if hasattr(app.state, 'ai'): app.state.ai.close()
            finally:
                engine.dispose()
                logger.removeHandler(handler)
                handler.close()

    app = FastAPI(title="RoboNose Product", version="0.7.0", lifespan=lifespan,
                  docs_url="/api/docs" if settings.api_docs_enabled else None, redoc_url=None,
                  openapi_url="/api/openapi.json" if settings.api_docs_enabled else None)
    app.state.settings = settings
    app.state.security_audit = SecurityAudit()
    app.add_middleware(RequestBodyLimit)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        request_id = secrets.token_hex(8)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin is not None and origin not in settings.allowed_origins:
                app.state.security_audit.record("ORIGIN_DENIED", client_ip(request))
                return JSONResponse({"detail": "Nguồn yêu cầu không được phép"}, status_code=403)
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                return JSONResponse({"detail": "Yêu cầu phải dùng application/json"}, status_code=415)
            try:
                size = int(request.headers.get("content-length", "0"))
                if size < 0:
                    raise ValueError
                oversized = size > MAX_REQUEST_BYTES
            except ValueError:
                return JSONResponse({"detail": "Content-Length không hợp lệ"}, status_code=400)
            if oversized:
                return JSONResponse({"detail": "Yêu cầu quá lớn"}, status_code=413)
        try:
            response = await call_next(request)
        except Exception as error:
            logging.getLogger("robonose.product").error("Request failed: %s", type(error).__name__)
            response = JSONResponse({"detail": "Không thể xử lý yêu cầu. Vui lòng thử lại."}, status_code=500)
        if request.url.path.startswith("/api/v1/"):
            if response.status_code == 429:
                app.state.security_audit.record("RATE_LIMITED", client_ip(request))
            elif response.status_code == 403 or (
                response.status_code == 404 and
                request.url.path.startswith(("/api/v1/persons/", "/api/v1/samples/", "/api/v1/inferences/"))
            ):
                app.state.security_audit.record("ACCESS_DENIED", client_ip(request))
        response.headers.update({"X-Request-ID": request_id, "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "same-origin", "X-Frame-Options": "DENY",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'"})
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_, error):
        # Pydantic's default error includes the offending input, possibly a password.
        return JSONResponse({"detail": "Dữ liệu nhập chưa hợp lệ. Vui lòng kiểm tra lại.",
                             "fields": [".".join(map(str, e["loc"][1:])) for e in error.errors()]}, status_code=422)

    @app.exception_handler(Exception)
    async def internal_error(_, error):
        logging.getLogger("robonose.product").error("Request failed: %s", type(error).__name__)
        return JSONResponse({"detail": "Không thể xử lý yêu cầu. Vui lòng thử lại."}, status_code=500)

    @app.get("/api/v1/health")
    def health():
        return {"status": "ok", "stage": 7, "mode": settings.mode.upper(), "hardware_enabled": settings.hardware_enabled}

    @app.post("/api/v1/auth/register", status_code=201, response_model=UserView)
    def register(data: Registration, request: Request, db: Session = Depends(db_session)):
        request.app.state.limiter.check(("register", client_ip(request)))
        user = User(username=data.username, display_name=data.display_name,
                    password_hash=passwords.hash(data.password), role="USER", status="ACTIVE")
        db.add(user)
        try:
            db.flush()
            audit(db, user, "ACCOUNT_REGISTERED", "Tài khoản người dùng được tạo")
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Tên đăng nhập đã được sử dụng")
        return user

    @app.post("/api/v1/auth/login")
    def login(data: Credentials, request: Request, response: Response, db: Session = Depends(db_session)):
        request.app.state.limiter.check(("login", client_ip(request)))
        user = db.scalar(select(User).where(User.username == data.username))
        valid = passwords.verify(data.password, user.password_hash if user else DUMMY_HASH)
        if not user or not valid or user.status != "ACTIVE":
            request.app.state.security_audit.record("LOGIN_FAILED", client_ip(request))
            raise HTTPException(401, "Tên đăng nhập hoặc mật khẩu không đúng")
        old_token = request.cookies.get(COOKIE)
        if old_token:
            db.execute(delete(AuthSession).where(AuthSession.token_hash == digest(old_token)))
        db.execute(delete(AuthSession).where(AuthSession.expires_at <= int(time.time())))
        token = new_session(db, user, settings.session_hours)
        audit(db, user, "LOGIN", "Đăng nhập thành công")
        db.commit()
        response.set_cookie(COOKIE, token, max_age=settings.session_hours * 3600, httponly=True,
                            secure=settings.cookie_secure, samesite="strict", path="/")
        return {"user": public_user(user), "csrf_token": csrf_for(token)}

    @app.get("/api/v1/auth/me")
    def me(request: Request, user: User = Depends(current_user)):
        return {"user": public_user(user), "csrf_token": csrf_for(request.state.session_token)}

    @app.post("/api/v1/auth/logout")
    def logout(request: Request, response: Response, user: User = Depends(csrf_user), db: Session = Depends(db_session)):
        db.execute(delete(AuthSession).where(AuthSession.token_hash == digest(request.state.session_token)))
        audit(db, user, "LOGOUT", "Đăng xuất")
        db.commit()
        response.delete_cookie(COOKIE, path="/", secure=settings.cookie_secure, httponly=True, samesite="strict")
        return {"message": "Đã đăng xuất"}

    @app.patch("/api/v1/auth/me", response_model=UserView)
    def update_profile(data: ProfileUpdate, user: User = Depends(csrf_user), db: Session = Depends(db_session)):
        user.display_name = data.display_name
        audit(db, user, "PROFILE_UPDATED", "Cập nhật tên hiển thị")
        db.commit()
        return user

    @app.post("/api/v1/auth/change-password")
    def change_password(data: PasswordChange, response: Response, user: User = Depends(csrf_user), db: Session = Depends(db_session)):
        if not passwords.verify(data.current_password, user.password_hash):
            raise HTTPException(400, "Mật khẩu hiện tại không đúng")
        user.password_hash = passwords.hash(data.new_password)
        db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
        audit(db, user, "PASSWORD_CHANGED", "Đổi mật khẩu và thu hồi mọi phiên đăng nhập")
        db.commit()
        response.delete_cookie(COOKIE, path="/", secure=settings.cookie_secure, httponly=True, samesite="strict")
        return {"message": "Đã đổi mật khẩu. Vui lòng đăng nhập lại."}

    @app.get("/api/v1/device/status")
    def device_status(request: Request, user: User = Depends(current_user), db: Session = Depends(db_session),
                      history_seconds: Literal['60','120','600'] = '60'):
        station=request.app.state.station
        with station.lock:
            result=station.snapshot(user.role == 'ADMIN',int(history_seconds))
            active=db.get(Measurement,station.active_id) if station.active_id else None
            result['session_controls']={'open':station.state=='OFFLINE',
                'close':station.state not in ('OFFLINE','WARMING_UP') and not station.closing
                    and (not station.active_id or user.role=='ADMIN' or bool(active and active.owner_id==user.id))}
            return result

    @app.get("/api/v1/dashboard")
    def dashboard(request: Request, user: User = Depends(current_user), db: Session = Depends(db_session)):
        def count(cls, *filters):
            return db.scalar(select(func.count()).select_from(cls).where(cls.owner_id == user.id, *filters))
        rows = db.scalars(select(Measurement).where(Measurement.owner_id == user.id).order_by(Measurement.created_at.desc()).limit(5))
        return {"display_name": user.display_name, "samples": count(OdorSample), "measurements": count(Measurement),
                "reference_samples": count(OdorSample, OdorSample.reference_status == 'REGISTERED'),
                "persons": count(Person, Person.status!='DELETED'), "recent_measurements": [{"id": m.id, "name": m.draft_name or m.auto_name, "status": m.status} for m in rows],
                "stage": 7, "ai_status": request.app.state.ai.status(), "station_status": request.app.state.station.state}

    @app.get("/api/v1/models/status")
    def models_status(request: Request, _: User = Depends(current_user)):
        return request.app.state.ai.status()

    @app.get("/api/v1/admin/dashboard")
    def admin_dashboard(request: Request, _: User = Depends(admin_user), db: Session = Depends(db_session)):
        return {"accounts": db.scalar(select(func.count()).select_from(User)),
                "active_sessions": db.scalar(select(func.count()).select_from(AuthSession).where(AuthSession.expires_at > int(time.time()))),
                "samples": db.scalar(select(func.count()).select_from(OdorSample)),
                "persons": db.scalar(select(func.count()).select_from(Person).where(Person.status!='DELETED')),
                "station_status": request.app.state.station.state, "stage": 7,
                "hardware_enabled": settings.hardware_enabled, "ai_status": request.app.state.ai.status()}

    @app.get("/api/v1/admin/users")
    def admin_accounts(_: User = Depends(admin_user), db: Session = Depends(db_session), offset: int = 0,
                       q: str = '', status: str = '', limit: int = 50, paged: bool = False):
        query=select(User)
        if q.strip():query=query.where(or_(User.display_name.icontains(q.strip(),autoescape=True),User.username.icontains(q.strip(),autoescape=True)))
        if status:query=query.where(User.status==status)
        return page(db,query.order_by(User.created_at,User.id),public_user,offset,limit,paged)

    @app.patch("/api/v1/admin/users/{user_id}/status", response_model=UserView, dependencies=[Depends(admin_user)])
    def account_status(user_id: str, data: AccountStatus, actor: User = Depends(csrf_user), db: Session = Depends(db_session)):
        user = db.get(User, user_id)
        if not user:
            raise HTTPException(404, "Không tìm thấy tài khoản")
        if user.role == "ADMIN":
            raise HTTPException(409, "Tài khoản quản trị được bảo vệ; không khóa qua giao diện nền tảng")
        user.status = data.status
        if data.status == "DISABLED":
            db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
        audit(db, actor, "ACCOUNT_STATUS_CHANGED", f"account={user.id}; status={data.status}")
        db.commit()
        return user

    @app.get("/api/v1/admin/logs")
    def logs(_: User = Depends(admin_user), db: Session = Depends(db_session), q: str = '', action: str = '',
             offset: int = 0, limit: int = 30, paged: bool = False):
        query=select(SystemLog)
        if q.strip():query=query.where(or_(SystemLog.message.icontains(q.strip(),autoescape=True),SystemLog.action.icontains(q.strip(),autoescape=True)))
        if action:query=query.where(SystemLog.action==action)
        return page(db,query.order_by(SystemLog.created_at.desc(),SystemLog.id),
            lambda row:{'id':row.id,'action':row.action,'message':row.message,'actor_id':row.actor_id,'created_at':row.created_at},offset,limit,paged)

    if settings.update_root:
        app.add_middleware(UpdateAdmission, root=settings.update_root)

        @app.get("/api/v1/internal/update-status", include_in_schema=False)
        def internal_update_status(request: Request):
            if not request.client or request.client.host != "127.0.0.1":
                raise HTTPException(404)
            return update_status(request.app)

    app.include_router(model_router)
    app.include_router(router)

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PATCH", "PUT", "DELETE"], include_in_schema=False)
    def unknown_api(path: str):
        raise HTTPException(404, "Không tìm thấy endpoint")

    if (settings.frontend_path / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=settings.frontend_path / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/") or path.startswith("assets/"):
            raise HTTPException(404, "Không tìm thấy endpoint")
        entry = settings.frontend_path / "index.html"
        if not entry.is_file():
            raise HTTPException(503, "Frontend chưa build. Chạy scripts/product.ps1 -Action build")
        return FileResponse(entry)

    return app


app = create_app()
