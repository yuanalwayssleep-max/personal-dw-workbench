from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.response import ok, page
from app.models.auth import AuthSession, AuthUser
from app.schemas.auth import LoginRequest, RegisterRequest, ResetPasswordRequest
from app.services import auth_service as service

router = APIRouter(tags=['auth'])
bearer = HTTPBearer(auto_error=False)


def require_user(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)):
    user = service.authenticate(db, credentials.credentials if credentials else None)
    request.state.user_id = str(user.id)
    return user


def require_admin(user: AuthUser = Depends(require_user)):
    if user.role != 'admin':
        service.fail(403, 'FORBIDDEN', '仅管理员可操作')
    return user


@router.post('/auth/register', status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    return ok(service.register(db, payload), '注册成功，请等待管理员审核通过后登录')


@router.post('/auth/login')
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    return ok(service.login(db, payload))


@router.get('/auth/me')
def me(user: AuthUser = Depends(require_user)):
    return ok(service.user_data(user))


@router.post('/auth/logout')
def logout(user: AuthUser = Depends(require_user), credentials=Depends(bearer), db: Session = Depends(get_db)):
    db.execute(delete(AuthSession).where(AuthSession.token_hash == service.token_digest(credentials.credentials)))
    db.commit()
    return ok(None)


@router.get('/admin/users')
def users(username: str = Query('', max_length=128), status: Literal['all', 'pending', 'active', 'disabled'] = 'pending',
          page_no: int = Query(1, alias='page', ge=1), page_size: int = Query(20, ge=1, le=100),
          admin: AuthUser = Depends(require_admin), db: Session = Depends(get_db)):
    conditions = []
    if username.strip():
        conditions.append(AuthUser.username.contains(username.strip().lower(), autoescape=True))
    if status != 'all':
        conditions.append(AuthUser.status == status)
    total = db.scalar(select(func.count()).select_from(AuthUser).where(*conditions))
    rows = db.scalars(select(AuthUser).where(*conditions).order_by(AuthUser.created_at.desc(), AuthUser.id.desc())
                      .offset((page_no-1)*page_size).limit(page_size)).all()
    return page([service.user_data(user) for user in rows], page_no, page_size, total)


@router.post('/admin/users/{user_id}/approve')
def approve(user_id: int, admin=Depends(require_admin), db: Session = Depends(get_db)):
    return ok(service.change_user(db, admin.id, user_id, 'approve'), '已通过审核')


@router.post('/admin/users/{user_id}/disable')
def disable(user_id: int, admin=Depends(require_admin), db: Session = Depends(get_db)):
    return ok(service.change_user(db, admin.id, user_id, 'disable'), '已禁用')


@router.post('/admin/users/{user_id}/enable')
def enable(user_id: int, admin=Depends(require_admin), db: Session = Depends(get_db)):
    return ok(service.change_user(db, admin.id, user_id, 'enable'), '已启用')


@router.post('/admin/users/{user_id}/reset-password')
def reset_password(user_id: int, payload: ResetPasswordRequest, admin=Depends(require_admin), db: Session = Depends(get_db)):
    return ok(service.change_user(db, admin.id, user_id, 'reset-password', payload.new_password), '密码已重置')
