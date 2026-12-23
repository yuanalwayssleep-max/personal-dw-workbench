"""Agent 远程命令通道，仅操作分配给任务的目录。"""
import asyncio
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shlex
from uuid import uuid4

from app.core.config import ProjectCommands
from app.infrastructure.docker import client as docker, command_worker
from app.infrastructure.docker.client import CommandResult, SandboxError
from app.infrastructure.docker.compose import CHECK, PREAMBLE
from app.infrastructure.docker.containers import CONTAINER_ID, inspect_container

INSPECT = ('{{.Id}}|{{.Image}}|{{index .Config.Labels "com.docker.compose.project"}}|'
           '{{index .Config.Labels "com.docker.compose.service"}}|{{.HostConfig.Privileged}}|'
           '{{range .Mounts}}{{if eq .Type "bind"}}bind{{end}}{{end}}|{{.State.Status}}')
PROGRAM = Path(command_worker.__file__).read_text(encoding='utf8')


@dataclass(frozen=True)
class Target:
    image_id: str
    name: str
    project: str
    compose_digest: str


@dataclass(frozen=True)
class ProjectSandbox:
    instance_id: int
    server: docker.Server
    target: Target
    commands: ProjectCommands

    @property
    def identity(self):
        target = self.target
        return (f'{self.server.id}/{self.instance_id}/{target.project}/{target.name}/'
                f'{target.image_id}/{target.compose_digest}')


class ProjectBox:
    def __init__(self, binding, workspace_id, timeout=600, *, container_id=None):
        if not re.fullmatch('[a-f0-9]{32}', workspace_id):
            raise SandboxError('工作区编号无效')
        self.binding = binding
        self.container_id = container_id
        self._resolved = False
        self.root = '/tmp/dw-agent-' + workspace_id
        self.uid = str(100000 + int(workspace_id[:8], 16) % 2000000000)
        self.timeout = timeout
        self.active = None

    async def _resolve(self, ssh, action):
        """每个阶段首次执行检查 Compose 配置，仅创建目录时允许绑定新容器。"""
        target = self.binding.target
        if (not re.fullmatch(r'sandbox_[0-9]+_[a-f0-9]{8}', target.project)
                or not re.fullmatch(r'[a-z][a-z0-9_-]{0,62}', target.name)
                or not re.fullmatch(r'[0-9a-f]{64}', target.compose_digest)):
            raise SandboxError('项目沙箱配置标识无效')
        query = shlex.join(['compose', 'ps', '--status', 'running', '-q', target.name])
        body = f'project={target.project}\nexpected={target.compose_digest}\n' + PREAMBLE + CHECK + query
        result = await ssh.run(shlex.join(['sh', '-c', body]), check=False, errors='replace')
        if result.exit_status:
            raise SandboxError('无法核对 Compose 配置和开发服务，请刷新沙箱状态')
        current = result.stdout.strip()
        if not CONTAINER_ID.fullmatch(current):
            raise SandboxError('指定的开发服务必须有且只有一个运行中的容器')
        if self.container_id is None and action == 'create':
            self.container_id = current
        if current != self.container_id:
            raise SandboxError('项目沙箱容器已更换，请重新准备')
        self._resolved = True

    async def _send(self, action, key, data=b'', seconds=30):
        try:
            async with asyncio.timeout(seconds + 15), docker.connect(self.binding.server) as ssh:
                target = self.binding.target
                if not self._resolved:
                    await self._resolve(ssh, action)
                state = await inspect_container(ssh, self.container_id, INSPECT)
                if state != [self.container_id, 'sha256:' + target.image_id, target.project, target.name,
                             'false', '', 'running']:
                    raise SandboxError('开发容器身份、镜像、隔离配置或运行状态不匹配，请重新准备')
                command = shlex.join(['docker', 'exec', '-i', '--user', f'{self.uid}:{self.uid}',
                                      '--workdir', '/tmp', state[0], 'python3', '-I', '-c',
                                      PROGRAM, self.root, action, key])
                result = await ssh.run(command, input=data, encoding=None, check=False)
        except TimeoutError:
            raise
        except docker.REMOTE_ERRORS:
            raise SandboxError('项目沙箱连接失败或容器归属不匹配') from None
        if result.exit_status == 124:
            raise TimeoutError
        if result.exit_status in (125, 126, 127, -1):
            raise SandboxError('沙箱命令不可用、目录异常或输出超过 16 MiB，请检查 Python 3、Git 和项目依赖')
        return result

    async def pin_container(self):
        """问答任务先冻结容器身份，持久化成功后才能创建任务目录。"""
        try:
            async with asyncio.timeout(30), docker.connect(self.binding.server) as ssh:
                await self._resolve(ssh, 'create')
                # 入队后再核对 Compose，禁止任务等待期间容器发生替换。
                self._resolved = False
        except (TimeoutError, *docker.REMOTE_ERRORS):
            raise SandboxError('无法确认项目开发容器，请检查沙箱状态') from None

    async def create(self):
        if (await self._send('create', '-')).exit_status:
            raise SandboxError('无法创建独立任务目录')

    async def exists(self):
        return (await self._send('exists', '-')).exit_status == 0

    async def destroy(self):
        if (await self._send('destroy', '-')).exit_status:
            raise SandboxError('任务目录释放失败')

    async def interrupt(self):
        if self.active:
            await self._send('cancel', self.active)

    async def close(self):
        # 每次命令独立打开并关闭 SSH 通道。
        pass

    async def exec(self, argv, *, env=None, on_bytes=None, timeout=None, stdin=b''):
        seconds = timeout or self.timeout
        request = json.dumps(dict(argv=argv, env=env or {}, seconds=seconds)).encode() + b'\n' + stdin
        self.active = uuid4().hex
        try:
            result = await self._send('run', self.active, request, seconds)
        except (asyncio.CancelledError, TimeoutError):
            try:
                await asyncio.shield(self.interrupt())
            finally:
                raise
        finally:
            self.active = None
        if on_bytes:
            on_bytes(result.stdout)
        return CommandResult(result.exit_status, '' if on_bytes else result.stdout.decode(errors='replace'),
                             result.stderr.decode(errors='replace'))
