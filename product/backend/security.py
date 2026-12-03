from collections import OrderedDict, deque
import hashlib
import hmac
import secrets
import threading
import time

from fastapi import Depends, HTTPException, Request
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from .models import AuthSession, User

COOKIE = "robonose_product_session"
passwords = PasswordHash.recommended()
DUMMY_HASH = passwords.hash("not-a-real-user-password")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_for(token):
    return hmac.new(token.encode(), b"robonose-product-csrf-v1", hashlib.sha256).hexdigest()


def db_session(request: Request):
    with request.app.state.sessions() as db:
        yield db


def current_user(request: Request, db: Session = Depends(db_session)):
    token = request.cookies.get(COOKIE, "")
    auth = db.get(AuthSession, digest(token)) if token else None
    user = db.get(User, auth.user_id) if auth else None
    if not auth or auth.expires_at <= int(time.time()) or not user or user.status != "ACTIVE":
        raise HTTPException(401, "Vui lòng đăng nhập để tiếp tục")
    request.state.session_token = token
    return user


def csrf_user(request: Request, user: User = Depends(current_user)):
    supplied = request.headers.get("X-CSRF-Token", "")
    if not hmac.compare_digest(supplied, csrf_for(request.state.session_token)):
        raise HTTPException(403, "Phiên thao tác không hợp lệ; hãy tải lại trang")
    return user


def admin_user(user: User = Depends(current_user)):
    if user.role != "ADMIN":
        raise HTTPException(403, "Chỉ quản trị viên được phép thực hiện")
    return user


def new_session(db, user, hours):
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token_hash=digest(token), user_id=user.id, created_at=now,
                       expires_at=now + hours * 3600))
    return token


class AuthLimiter:
    """Bounded per-process limiter for the single-worker local deployment."""
    def __init__(self, limit=12, window=60):
        self.limit, self.window = limit, window
        self.entries = OrderedDict()
        self.lock = threading.Lock()

    def check(self, key):
        now = time.monotonic()
        with self.lock:
            points = self.entries.setdefault(key, deque())
            self.entries.move_to_end(key)
            while points and points[0] <= now - self.window:
                points.popleft()
            if len(points) >= self.limit:
                raise HTTPException(429, "Quá nhiều yêu cầu đăng nhập. Vui lòng chờ một phút.", headers={"Retry-After": "60"})
            points.append(now)
            while len(self.entries) > 4096:
                self.entries.popitem(last=False)
