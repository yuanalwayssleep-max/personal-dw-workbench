"""按主机端项目白名单解析 Compose 开发服务。数据库查询期间不连接远程主机。"""
from hashlib import sha256
import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.infrastructure.docker.client import SHA256_ID
from app.infrastructure.docker.project_workspace import ProjectSandbox, Target
from app.modules.image.models import DockerImage
from app.modules.project.scope import require_project
from app.modules.sandbox.compose import NATIVE_SERVICES
from app.modules.sandbox.models import Service
from app.modules.sandbox.service import Actor, find, server


def project_sandbox(db: Session, project_id: str, config: Settings = settings) -> ProjectSandbox:
    commands = config.code_agent_projects.get(project_id)
    if not commands or not commands.sandbox_id or not commands.repo_id or not commands.container:
        raise HTTPException(409, '项目执行环境暂不可用，请配置项目的沙箱编号、开发服务和仓库编号')
    user = db.info.get('actor_id')
    if not user:
        raise HTTPException(403, '缺少项目执行身份')
    require_project(db, project_id)
    access = db.info.get('access')
    sandbox = find(db, Actor(user, bool(access and access.allows('sandbox.all'))), commands.sandbox_id)
    if sandbox.status != 'running':
        raise HTTPException(409, '请先启动项目沙箱并刷新运行状态')
    project = sandbox.compose_project_name
    if (not re.fullmatch(rf'sandbox_{sandbox.id}_[a-f0-9]{{8}}', project)
            or sandbox.compose_path != f'~/workbench/sandboxes/{project}/compose.yaml'
            or not sandbox.compose_content):
        raise HTTPException(409, '项目沙箱的 Compose 配置不完整或路径不匹配')
    host = server(db, sandbox.server_id)
    if not host.account or not host.credential:
        raise HTTPException(409, '请为开发服务器配置 SSH 登录凭据')
    row = db.execute(select(Service, DockerImage).join(DockerImage, Service.image_id == DockerImage.id).where(
        Service.sandbox_id == sandbox.id, Service.service_name == commands.container,
        Service.service_type == 'development', DockerImage.server_id == host.id)).one_or_none()
    if not row:
        raise HTTPException(409, '未找到项目开发服务或镜像，请核对服务名和服务器镜像清单')
    service, image = row
    if (image.repository.rsplit('/', 1)[-1] in NATIVE_SERVICES
            or service.image_name != f'{image.repository}:{image.tag}'
            or not SHA256_ID.fullmatch(image.image_id)):
        raise HTTPException(409, '请选择有效的开发镜像，数据库和网络服务不能执行代码')
    target = Target(image.image_id.removeprefix('sha256:'), service.service_name,
                    project, sha256(sandbox.compose_content.encode()).hexdigest())
    return ProjectSandbox(sandbox.id, host, target, commands)
