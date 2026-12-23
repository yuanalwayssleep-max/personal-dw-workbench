"""账号管理。权限复核、状态变更、会话撤销与审计写入共用一个事务。"""
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, load_only

from app.core.database import commit_on_success
from app.core.passwords import hash_password
from app.modules.auth.access import resolve, roles_for
from app.modules.auth.models import AuthUser
from app.modules.auth.service import fail, revoke, user_data
from app.modules.history.service import HistoryService

TRANSITIONS = {
    'approve': ('pending', 'active'),
    'disable': ('active', 'disabled'),
    'enable': ('disabled', 'active'),
}
TITLES = {'approve': '审核通过', 'disable': '禁用账号', 'enable': '启用账号', 'reset-password': '重置密码'}


def list_users(db: Session, username, status, page_no, page_size):
    conditions = []
    if username.strip():
        conditions.append(AuthUser.username.contains(username.strip().lower(), autoescape=True))
    if status != 'all':
        conditions.append(AuthUser.status == status)
    total = db.scalar(select(func.count()).select_from(AuthUser).where(*conditions))
    stmt = (select(AuthUser.id, AuthUser.username, AuthUser.role, AuthUser.status, AuthUser.created_at)
            .where(*conditions).order_by(AuthUser.created_at.desc(), AuthUser.id.desc())
            .offset((page_no - 1) * page_size).limit(page_size))
    rows = db.execute(stmt).all()
    roles = roles_for(db, rows)
    return [user_data(row) | {'roles': roles[row.id]} for row in rows], total


def change_user(db: Session, actor_id, user_id, action, new_password=None):
    with commit_on_success(db):
        # 路由鉴权之后管理员也可能被停用。按主键顺序加锁，避免管理员互相操作时锁顺序相反。
        stmt = (select(AuthUser).where(AuthUser.id.in_({actor_id, user_id})).order_by(AuthUser.id)
                .options(load_only(AuthUser.id, AuthUser.username, AuthUser.role, AuthUser.status, AuthUser.created_at))
                .with_for_update().execution_options(populate_existing=True))
        users = {user.id: user for user in db.scalars(stmt)}
        actor = users.get(actor_id)
        if actor is None or actor.status != 'active' or not resolve(db, actor).allows('users.manage'):
            fail(403, 'FORBIDDEN', '仅管理员可操作')
        user = users.get(user_id)
        if user is None:
            fail(404, 'USER_NOT_FOUND', '用户不存在')
        if actor.role != 'admin' and (user.role == 'admin' or resolve(db, user).allows('users.manage')):
            fail(403, 'FORBIDDEN', '不能操作管理员账号')
        previous = user.status
        if action == 'reset-password':
            user.password_hash = hash_password(new_password)
            user.failed_attempts = 0
            user.locked_until = None
            revoke(db, user.id)
        else:
            before, after = TRANSITIONS[action]
            if action == 'disable' and actor_id == user_id:
                fail(409, 'SELF_DISABLE_FORBIDDEN', '不能禁用当前管理员')
            if user.status != before:
                fail(409, 'INVALID_STATUS_TRANSITION', '状态已变化，请刷新列表')
            user.status = after
            if after == 'disabled':
                revoke(db, user.id)
        user.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        HistoryService().log(
            db, entity_type='auth_user', entity_key=str(user.id), action=action, title=TITLES[action],
            description=f'管理员 {actor_id} 操作账号 {user.id}，状态 {previous} → {user.status}',
        )
        return user_data(user)
