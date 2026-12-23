"""认证后按请求解析角色和操作权限，不在进程中缓存授权。"""
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select

from .models import RolePermission, UserRole


@dataclass(frozen=True)
class Access:
    roles: tuple[str, ...]
    permissions: frozenset[str]

    def allows(self, permission: str) -> bool:
        return '*' in self.permissions or permission in self.permissions

    def profile(self):
        return dict(roles=list(self.roles), permissions=sorted(self.permissions))


def roles_for(db, users):
    result = {u.id: ['super_admin'] if u.role == 'admin' else [] for u in users}
    ids = [uid for uid, roles in result.items() if not roles]
    if ids:
        for uid, code in db.execute(select(UserRole.user_id, UserRole.role_code)
                                    .where(UserRole.user_id.in_(ids)).order_by(UserRole.role_code)):
            result[uid].append(code)
    return {uid: roles or ['user'] for uid, roles in result.items()}


def resolve(db, user):
    roles = tuple(roles_for(db, [user])[user.id])
    if user.role == 'admin':
        return Access(roles, frozenset({'*'}))
    permissions = frozenset(db.scalars(select(RolePermission.permission)
                                        .where(RolePermission.role_code.in_(roles))))
    return Access(roles, permissions)


ACTIONS = {'GET': 'read', 'POST': 'create', 'PUT': 'update', 'PATCH': 'update', 'DELETE': 'delete'}
SPECIAL = {
    ('server', 'server_options'): 'options', ('server', 'reveal_server_credential'): 'reveal',
    ('image', 'sync_images'): 'update',
    ('repo', 'sync_repo'): 'sync', ('image', 'list_images'): 'options', ('image', 'presets'): 'options',
    ('workbench', 'configure_deployment'): 'deploy', ('workbench', 'run_stage'): 'update',
    ('workbench', 'reexecute'): 'update', ('workbench', 'trigger'): 'update',
    ('workbench', 'cancel_task'): 'update',
}


def check_endpoint(access, resource, endpoint, method):
    action = SPECIAL.get((resource, endpoint), ACTIONS.get(method))
    required = [f'{resource}.{action}']
    if resource == 'llm_model' and method != 'GET':
        required = ['llm_model.read', 'llm_model.manage']
    if method == 'POST':
        if resource == 'qa':
            required.append('agent.chat')
        if resource == 'workbench' and endpoint in ('create_task', 'run_stage', 'trigger', 'reexecute'):
            required.extend(('agent.requirement', 'agent.code'))
    if not all(access.allows(key) for key in required):
        raise HTTPException(403, {'code': 'FORBIDDEN', 'message': '没有该操作权限'})
