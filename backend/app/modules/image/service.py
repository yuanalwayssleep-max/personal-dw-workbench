"""在已启用的服务器上执行单个镜像拉取，成功后同步清单及层明细。"""
import asyncio
import re
import shlex

import asyncssh
from starlette.concurrency import run_in_threadpool

from app.modules.server.docker_host import load_server
from app.modules.image.schemas import PRESETS
from app.infrastructure.docker import client as docker
from app.modules.image.sync import sync_pulled

PULL_TIMEOUT = 300
CHECK_TIMEOUT = 20


def rejected(message: str, server_id: int | None = None, name: str = ''):
    return dict(success=False, message=message, serverId=server_id, serverName=name,
                items=[], successCount=0, failCount=0)


def failure_output(stderr: str, stdout: str) -> str:
    # 仓库报错可能包含带凭据的 URL、签名参数或认证头。
    text = stderr.strip() or stdout.strip() or '镜像拉取失败'
    text = re.sub(r'(?i)(https?://)[^/\s]+@', r'\1***@', text)
    text = re.sub(r'\?[^\s]+', '?***', text)
    text = re.sub(r'(?i)(authorization|password|token|secret)\s*[:=]\s*[^\r\n]+', r'\1=***', text)
    return text[:500]


async def pull_one(ssh, key: str):
    preset = PRESETS[key]
    message = ''
    process = None
    try:
        async with asyncio.timeout(PULL_TIMEOUT):
            cmd = shlex.join(('docker', 'pull', '--quiet', preset.image))
            process = await ssh.create_process(cmd, errors='replace')
            result = await process.wait()
            if result.exit_status != 0:
                message = failure_output(result.stderr, result.stdout)
    except TimeoutError:
        message = '镜像拉取超时'
        if process is not None:
            stdout, stderr = process.collect_output()
            if stdout.strip() or stderr.strip():
                message = f'{message}，{failure_output(stderr, stdout)}'[:500]
    except (asyncssh.Error, OSError):
        message = '服务器连接失败'
    finally:
        if process is not None:
            process.close()
    return dict(success=not message, message=message)


async def execute(sessions, claim):
    preset = PRESETS.get(claim.key)
    if not preset or preset.image != claim.image:
        return dict(success=False, message='镜像预设已变更，请重新提交')
    try:
        server = await run_in_threadpool(load_server, sessions(), claim.server_id)
        async with docker.connect(server) as ssh:
            try:
                async with asyncio.timeout(CHECK_TIMEOUT):
                    await docker.check_docker(ssh)
            except TimeoutError:
                return dict(success=False, message=docker.DOCKER_UNAVAILABLE)
            item = await pull_one(ssh, claim.key)
            if item['success']:
                with sessions() as db:
                    if not await sync_pulled(ssh, db, server.id, claim.image):
                        item['syncWarning'] = '拉取成功，镜像明细同步失败，请重新同步'
            return item
    except docker.DockerError as exc:
        return dict(success=False, message=str(exc))
    except docker.CONNECTION_ERRORS:
        return dict(success=False, message='服务器连接失败，请检查 SSH 配置')
