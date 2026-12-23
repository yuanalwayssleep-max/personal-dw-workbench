"""使用已纳管服务器的本地基础镜像构建工具镜像，Dockerfile 仅经 SSH 标准输入传递。"""
import asyncio
import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.task_lock import open_lock_session, try_task_lock
from app.infrastructure.docker import client as docker
from app.modules.image.models import DockerImage
from app.modules.image.pull_models import PullItem, PullTask
from app.modules.image.schemas import ImageBuildRequest
from app.modules.image.sync import inspect_image, store, utc_now
from app.modules.server.docker_host import server_snapshot
from app.modules.server.models import ExecutionServer

# apt 包、apk 包、安装后必须可执行的工具。软件包名均来自服务端。
TOOLS = {
    'python': ('python3 python3-pip python3-venv', 'python3 py3-pip', 'python3 pip3'),
    'nodejs': ('nodejs npm', 'nodejs npm', 'node npm'),
    'git': ('git', 'git', 'git'),
    'curl': ('curl', 'curl', 'curl'),
    'build': ('build-essential', 'build-base', 'make gcc'),
    'nginx': ('nginx', 'nginx', 'nginx'),
}


def dockerfile(base: str, tools: list[str]) -> str:
    if not re.fullmatch(r'[a-z0-9][a-z0-9._:/-]*:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}', base):
        raise HTTPException(400, '基础镜像名称无效，请重新选择')
    if not tools or any(key not in TOOLS for key in tools):
        raise HTTPException(400, '请选择支持的软件工具')
    apt, apk, commands = (' '.join(parts) for parts in zip(*(TOOLS[k] for k in dict.fromkeys(tools))))
    return (
        f'FROM {base}\n'
        'RUN set -eu; \\\n'
        '    if command -v apt-get >/dev/null; then \\\n'
        '        apt-get update; \\\n'
        f'        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends {apt}; \\\n'
        '        rm -rf /var/lib/apt/lists/*; \\\n'
        '    elif command -v apk >/dev/null; then \\\n'
        f'        apk add --no-cache {apk}; \\\n'
        '    else echo "unsupported package manager" >&2; exit 1; fi; \\\n'
        f'    for tool in {commands}; do command -v "$tool" >/dev/null || exit 1; done\n'
    )


def prepare(db: Session, body: ImageBuildRequest) -> tuple[docker.Server, str, str]:
    server = db.get(ExecutionServer, body.serverId, populate_existing=True)
    if not server or server.status != 1:
        raise HTTPException(400, '服务器不存在或已停用')
    image = db.get(DockerImage, body.imageRecordId, populate_existing=True)
    if not image or image.server_id != server.id or image.image_id != body.imageId:
        raise HTTPException(409, '基础镜像已变更或不属于所选服务器，请重新选择')
    base = f'{image.repository}:{image.tag}'
    target = f'{body.repository}:{body.tag}'
    if db.scalar(select(DockerImage.id).where(DockerImage.server_id == server.id,
                 DockerImage.repository == body.repository, DockerImage.tag == body.tag)):
        raise HTTPException(409, '镜像名称和标签已存在，请使用新标签')
    if db.scalar(select(PullItem.id).join(PullTask).where(PullTask.server_id == server.id,
                 PullItem.image_name.in_([base, target]), PullItem.status.in_(['queued', 'running'])).limit(1)):
        raise HTTPException(409, '相关镜像正在拉取，请完成后重试')
    return server_snapshot(server), base, dockerfile(base, body.tools)


async def check_tags(ssh, base: str, expected: str, target: str) -> None:
    source = await docker.command(ssh, 'image', 'inspect', '--format', '{{.Id}}', '--', base)
    if source.exit_status != 0 or source.stdout.strip() != expected:
        raise HTTPException(409, '服务器基础镜像与清单不一致，请同步后重试')
    existing = await docker.command(ssh, 'image', 'ls', '--quiet', '--no-trunc', '--', target)
    if existing.exit_status != 0:
        raise HTTPException(502, '无法检查服务器镜像标签，请检查 Docker 权限')
    if existing.stdout.strip():
        raise HTTPException(409, '服务器已存在同名镜像标签，请使用新标签')


async def build_image(db: Session, body: ImageBuildRequest) -> dict:
    target = f'{body.repository}:{body.tag}'
    # 会话锁和拉取、删除共用服务器键。等待 SSH 时不占用业务事务。
    lock = await run_in_threadpool(open_lock_session, db.get_bind().engine)
    try:
        if not await run_in_threadpool(try_task_lock, lock, 'docker-image', body.serverId):
            raise HTTPException(409, '服务器正在处理其他镜像操作，请稍后重试')
        server, base, recipe = await run_in_threadpool(prepare, db, body)
        await run_in_threadpool(db.rollback)
        async with asyncio.timeout(600), docker.connect(server) as ssh:
            await docker.check_docker(ssh)
            await check_tags(ssh, base, body.imageId, target)
            # 先构建未打标签的镜像，再核对基础镜像和目标标签，避免慢构建覆盖已有标签。
            result = await ssh.run('docker build --pull=false --quiet -', input=recipe, check=False, errors='replace')
            image_id = result.stdout.strip()
            if result.exit_status != 0 or not docker.SHA256_ID.fullmatch(image_id):
                raise HTTPException(502, '构建失败，请检查基础镜像的 apt 或 apk、软件源网络和 Docker 构建权限')
            await check_tags(ssh, base, body.imageId, target)
            tagged = await docker.command(ssh, 'image', 'tag', '--', image_id, target)
            if tagged.exit_status != 0:
                raise HTTPException(502, '镜像构建完成，但设置标签失败，请核对服务器镜像')
            warning = ''
            try:
                started = utc_now()
                snap = await inspect_image(ssh, target)
                if snap.image_id != image_id:
                    raise HTTPException(409, '构建后的镜像标签已发生变化，请同步服务器清单')
                await run_in_threadpool(store, db, server.id, {(body.repository, body.tag): snap}, started)
            except (*docker.REMOTE_ERRORS, SQLAlchemyError):
                warning = '镜像已在服务器构建，清单同步失败，请重新同步镜像清单'
            return dict(image=target, imageId=image_id, syncWarning=warning)
    except TimeoutError:
        raise HTTPException(504, '构建超时，请核对服务器镜像后再重试') from None
    except docker.DockerError as exc:
        raise HTTPException(502, str(exc)) from None
    except docker.CONNECTION_ERRORS:
        raise HTTPException(502, '服务器连接失败，请检查 SSH 配置及服务器镜像状态') from None
    except SQLAlchemyError:
        raise HTTPException(503, '镜像清单暂不可用，请稍后重试') from None
    finally:
        await run_in_threadpool(lock.close)
