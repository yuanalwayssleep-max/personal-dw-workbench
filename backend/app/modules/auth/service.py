import hashlib
import math
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, load_only

from app.core.database import commit_on_success
from app.core.passwords import hash_password, verify_password
from app.modules.auth.access import resolve
from app.modules.auth.schemas import ResetPasswordRequest
from app.modules.auth.models import AuthSession, AuthUser

SESSION_SECONDS = 28800
DUMMY_HASH = hash_password('DummyPassword123')


def fail(status, code, message, **extra):
    raise HTTPException(status, {'code': code, 'message': message, **extra})


def user_data(user):
    return {key: getattr(user, key) for key in ('id', 'username', 'role', 'status')} | {
        'created_at': user.created_at.replace(tzinfo=timezone.utc).isoformat().replace('+00:00', 'Z')
    }


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def revoke(db, user_id):
    db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))


def logout(db: Session, token: str):
    with commit_on_success(db):
        db.execute(delete(AuthSession).where(AuthSession.token_hash == token_digest(token)))


def register(db: Session, payload):
    user = AuthUser(username=payload.username, password_hash=hash_password(payload.password))
    try:
        with commit_on_success(db):
            db.add(user)
            db.flush()
            return user_data(user)
    except IntegrityError:
        if db.scalar(select(AuthUser.id).where(AuthUser.username == payload.username)) is not None:
            fail(409, 'USERNAME_EXISTS', '用户名已存在，请更换')
        raise


def login(db: Session, payload):
    user = db.scalar(select(AuthUser).where(AuthUser.username == payload.username)
                     .with_for_update().execution_options(populate_existing=True))
    now = datetime.utcnow()
    if user is None:
        verify_password(payload.password, DUMMY_HASH)
        fail(401, 'INVALID_CREDENTIALS', '用户名或密码错误', remaining_attempts=5)
    if user.status == 'pending':
        fail(403, 'ACCOUNT_PENDING', '账号待审核，请联系管理员')
    if user.status == 'disabled':
        fail(403, 'ACCOUNT_DISABLED', '账号不可用，请联系管理员')
    if user.locked_until and user.locked_until > now:
        locked(user, now)
    if user.locked_until:
        user.failed_attempts = 0
        user.locked_until = None
    if not verify_password(payload.password, user.password_hash):
        user.failed_attempts += 1
        user.updated_at = now
        if user.failed_attempts >= 5:
            user.locked_until = now + timedelta(minutes=15)
        db.commit()  # 失败状态也必须持久化，不能随 HTTP 异常回滚。
        if user.locked_until:
            locked(user, now)
        fail(401, 'INVALID_CREDENTIALS', '用户名或密码错误', remaining_attempts=5-user.failed_attempts)
    user.failed_attempts = 0
    user.locked_until = None
    user.updated_at = now
    token = secrets.token_urlsafe(32)
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
    db.add(AuthSession(token_hash=token_digest(token), user_id=user.id, expires_at=now+timedelta(seconds=SESSION_SECONDS)))
    profile = user_data(user) | resolve(db, user).profile()
    db.commit()
    return dict(access_token=token, token_type='bearer', expires_in=SESSION_SECONDS, user=profile)


def locked(user, now):
    minutes = max(1, math.ceil((user.locked_until-now).total_seconds()/60))
    fail(423, 'ACCOUNT_LOCKED', f'账号已锁定，请 {minutes} 分钟后重试', remaining_minutes=minutes, remaining_attempts=0)


def authenticate(db, token):
    if not token or len(token) > 256:
        fail(401, 'UNAUTHENTICATED', '请先登录')
    user = db.scalar(
        select(AuthUser).join(AuthSession)
        .options(load_only(AuthUser.id, AuthUser.username, AuthUser.role, AuthUser.status, AuthUser.created_at))
        .where(AuthSession.token_hash == token_digest(token), AuthSession.expires_at > datetime.utcnow(),
               AuthUser.status == 'active')
        .execution_options(populate_existing=True)
    )
    if user is None:
        fail(401, 'UNAUTHENTICATED', '请先登录')
    return user


def bootstrap(db, password):
    existing = db.scalar(select(AuthUser).where(AuthUser.username == 'admin'))
    if existing:
        if existing.role != 'admin':
            raise RuntimeError('admin 用户名已被非管理员占用，请先人工核查')
        return False
    payload = ResetPasswordRequest(new_password=password)
    db.add(AuthUser(username='admin', password_hash=hash_password(payload.new_password), role='admin', status='active'))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(AuthUser).where(AuthUser.username == 'admin'))
        if not existing or existing.role != 'admin':
            raise
        return False
    return True
