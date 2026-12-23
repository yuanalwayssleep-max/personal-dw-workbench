"""仅通过已纳管服务器执行预定义 Docker 命令。"""
import re
import shlex
from dataclasses import dataclass, field

import asyncssh

from app.agent_engine.sandbox import CommandResult, SandboxError
from app.core.config import settings
from app.core.credentials import CredentialError, decrypt
from app.infrastructure.ssh import client as ssh_client

DOCKER_UNAVAILABLE = '服务器 Docker 环境不可用'
SHA256_ID = re.compile(r'sha256:[0-9a-f]{64}')


class DockerError(Exception):
    """只包含可向用户展示的固定错误信息。"""


# TimeoutError 属于 OSError，需要单独提示超时时由业务入口优先捕获。
CONNECTION_ERRORS = (asyncssh.Error, OSError, CredentialError, ValueError)
REMOTE_ERRORS = (DockerError, *CONNECTION_ERRORS)


@dataclass(frozen=True)
class Server:
    id: int
    name: str
    host: str
    port: int
    account: str | None
    credential: str | None = field(repr=False)


def connect(server: Server):
    credential = decrypt(settings, server.credential)
    if not server.account or not credential:
        raise DockerError('服务器连接失败')
    key = credential.lstrip().startswith('-----BEGIN ') and 'PRIVATE KEY-----' in credential
    return ssh_client.connect(
        server.host, server.port, server.account, known_hosts=settings.ssh_known_hosts,
        private_key=credential if key else None, password=None if key else credential,
    )


async def command(ssh, *args):
    # 所有参数来自白名单或已校验名称，仍逐参数转义，凭据不进入命令行。
    return await ssh.run(shlex.join(('docker', *args)), check=False, errors='replace')


async def check_docker(ssh):
    if (await command(ssh, 'version')).exit_status != 0:
        raise DockerError(DOCKER_UNAVAILABLE)
