from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import bind_actor, get_db
from app.core.response import ok, page
from app.modules.auth.models import AuthUser
from app.modules.auth.schemas import LoginRequest, RegisterRequest, ResetPasswordRequest
from app.modules.auth import administration, service, access, grants

router = APIRouter(tags=['auth'])
bearer = HTTPBearer(auto_error=False)


def require_user(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)):
    user = service.authenticate(db, credentials.credentials if credentials else None)
    request.state.user_id = str(user.id)
    bind_actor(db, request.state.user_id)
    scope = access.resolve(db, user)
    request.state.access = db.info['access'] = scope
    endpoint = request.scope['endpoint']
    resource = request.app.state.resources.get(endpoint)
    if resource:
        access.check_endpoint(scope, resource, endpoint.__name__, request.method)
    return user


def require_admin(request: Request, user: AuthUser = Depends(require_user)):
    if not request.state.access.allows('users.read' if request.method == 'GET' else 'users.manage'):
        service.fail(403, 'FORBIDDEN', '仅管理员可操作')
    return user


@router.post('/auth/register', status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    return ok(service.register(db, payload), '注册成功，请等待管理员审核通过后登录')


@router.post('/auth/login')
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    return ok(service.login(db, payload))


@router.get('/auth/me')
def me(request: Request, user: AuthUser = Depends(require_user)):
    return ok(service.user_data(user) | request.state.access.profile())


@router.post('/auth/logout')
def logout(user: AuthUser = Depends(require_user), credentials=Depends(bearer), db: Session = Depends(get_db)):
    service.logout(db, credentials.credentials)
    return ok(None)


@router.get('/admin/users')
def users(username: str = Query('', max_length=128), status: Literal['all', 'pending', 'active', 'disabled'] = 'pending',
          page_no: int = Query(1, alias='page', ge=1), page_size: int = Query(20, ge=1, le=100),
          admin: AuthUser = Depends(require_admin), db: Session = Depends(get_db)):
    items, total = administration.list_users(db, username, status, page_no, page_size)
    return page(items, page_no, page_size, total)


@router.post('/admin/users/{user_id}/approve')
def approve(user_id: int, admin=Depends(require_admin), db: Session = Depends(get_db)):
    return ok(administration.change_user(db, admin.id, user_id, 'approve'), '已通过审核')


@router.post('/admin/users/{user_id}/disable')
def disable(user_id: int, admin=Depends(require_admin), db: Session = Depends(get_db)):
    return ok(administration.change_user(db, admin.id, user_id, 'disable'), '已禁用')


@router.post('/admin/users/{user_id}/enable')
def enable(user_id: int, admin=Depends(require_admin), db: Session = Depends(get_db)):
    return ok(administration.change_user(db, admin.id, user_id, 'enable'), '已启用')


@router.post('/admin/users/{user_id}/reset-password')
def reset_password(user_id: int, payload: ResetPasswordRequest, admin=Depends(require_admin), db: Session = Depends(get_db)):
    return ok(administration.change_user(db, admin.id, user_id, 'reset-password', payload.new_password), '密码已重置')


def require_super(user: AuthUser = Depends(require_user)):
    if user.role != 'admin':
        service.fail(403, 'FORBIDDEN', '仅超级管理员可授权')
    return user


@router.get('/admin/users/{user_id}/access')
def get_access(user_id: int, admin=Depends(require_super), db: Session = Depends(get_db)):
    return ok(grants.details(db, user_id))


@router.put('/admin/users/{user_id}/access')
def set_access(user_id: int, payload: grants.Grants, admin=Depends(require_super), db: Session = Depends(get_db)):
    return ok(grants.replace(db, admin.id, user_id, payload))
