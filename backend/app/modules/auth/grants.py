"""授权管理只对内置超级管理员开放。替换授权、撤销会话及记录审计同事务提交。"""
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select

from app.core.database import commit_on_success
from app.modules.history.service import HistoryService
from .access import roles_for
from .models import AuthUser, Role, UserRole
from .service import fail, revoke


class Grants(BaseModel):
    model_config = ConfigDict(extra='forbid')
    roles: list[str] = Field(min_length=1, max_length=32)


def details(db, user_id):
    user = db.get(AuthUser, user_id)
    if not user:
        fail(404, 'USER_NOT_FOUND', '用户不存在')
    roles = db.execute(select(Role.code, Role.name).where(Role.code != 'super_admin').order_by(Role.code))
    return dict(roles=roles_for(db, [user])[user_id],
                available_roles=[dict(code=c, name=n) for c, n in roles])


def replace(db, actor_id, user_id, payload):
    with commit_on_success(db):
        users = {u.id: u for u in db.scalars(select(AuthUser).where(AuthUser.id.in_([actor_id, user_id]))
                 .order_by(AuthUser.id).with_for_update().execution_options(populate_existing=True))}
        actor = users.get(actor_id)
        if not actor or actor.status != 'active' or actor.role != 'admin':
            fail(403, 'FORBIDDEN', '仅超级管理员可授权')
        if user_id not in users:
            fail(404, 'USER_NOT_FOUND', '用户不存在')
        if users[user_id].role == 'admin':
            fail(403, 'FORBIDDEN', '内置管理员授权受保护')
        roles = set(payload.roles)
        valid = set(db.scalars(select(Role.code).where(Role.code != 'super_admin')))
        if not roles <= valid or ('system_admin' in roles and len(roles) > 1):
            fail(422, 'INVALID_ROLE', '角色无效或系统管理员与其他角色混用')
        db.execute(delete(UserRole).where(UserRole.user_id == user_id))
        db.add_all(UserRole(user_id=user_id, role_code=c) for c in roles)
        revoke(db, user_id)
        HistoryService().log(db, entity_type='auth_user', entity_key=str(user_id), action='authorize',
                             title='更新授权', description=f'管理员 {actor_id} 授予 {sorted(roles)}')
        db.flush()
        return details(db, user_id)
