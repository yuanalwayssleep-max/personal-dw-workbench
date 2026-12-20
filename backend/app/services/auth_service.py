import hashlib
import math
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.passwords import hash_password, verify_password
from app.models.auth import AuthSession, AuthUser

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


def register(db: Session, payload):
    user = AuthUser(username=payload.username, password_hash=hash_password(payload.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.scalar(select(AuthUser.id).where(AuthUser.username == payload.username)) is not None:
            fail(409, 'USERNAME_EXISTS', '用户名已存在，请更换')
        raise
    db.refresh(user)
    return user_data(user)


def login(db: Session, payload):
    user = db.scalar(select(AuthUser).where(AuthUser.username == payload.username).with_for_update())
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
    db.commit()
    return dict(access_token=token, token_type='bearer', expires_in=SESSION_SECONDS, user=user_data(user))


def locked(user, now):
    minutes = max(1, math.ceil((user.locked_until-now).total_seconds()/60))
    fail(423, 'ACCOUNT_LOCKED', f'账号已锁定，请 {minutes} 分钟后重试', remaining_minutes=minutes, remaining_attempts=0)


def authenticate(db, token):
    if not token or len(token) > 256:
        fail(401, 'UNAUTHENTICATED', '请先登录')
    user = db.scalar(select(AuthUser).join(AuthSession).where(
        AuthSession.token_hash == token_digest(token), AuthSession.expires_at > datetime.utcnow(),
        AuthUser.status == 'active',
    ))
    if user is None:
        fail(401, 'UNAUTHENTICATED', '请先登录')
    return user


def change_user(db, actor_id, user_id, action, new_password=None):
    user = db.scalar(select(AuthUser).where(AuthUser.id == user_id).with_for_update())
    if user is None:
        fail(404, 'USER_NOT_FOUND', '用户不存在')
    if action == 'reset-password':
        user.password_hash = hash_password(new_password)
        user.failed_attempts = 0
        user.locked_until = None
        revoke(db, user.id)
    else:
        before, after = {'approve': ('pending', 'active'), 'disable': ('active', 'disabled'), 'enable': ('disabled', 'active')}[action]
        if action == 'disable' and actor_id == user_id:
            fail(409, 'SELF_DISABLE_FORBIDDEN', '不能禁用当前管理员')
        if user.status != before:
            fail(409, 'INVALID_STATUS_TRANSITION', '状态已变化，请刷新列表')
        user.status = after
        if after == 'disabled':
            revoke(db, user.id)
    user.updated_at = datetime.utcnow()
    db.commit()
    return user_data(user)
