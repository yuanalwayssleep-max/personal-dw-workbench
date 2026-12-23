"""接入方为每个任务提供已授权的工作区。资源生命周期不交给模型。"""
import asyncio
from dataclasses import dataclass
from typing import Protocol


class SandboxError(RuntimeError):
    """仅包含可公开的执行错误。"""


@dataclass(frozen=True)
class CommandResult:
    exit_code: int
    stdout: str
    stderr: str
    truncated: bool = False


class SandboxProvider(Protocol):
    """实例绑定一个独占目录。destroy 必须幂等且不得销毁共享服务。"""

    async def create(self) -> None: ...
    async def exists(self) -> bool: ...
    async def exec(self, argv: list[str]) -> CommandResult: ...
    async def interrupt(self) -> None: ...
    async def destroy(self) -> None: ...
    async def close(self) -> None: ...


# 仅在授权工作区执行，临时文件清理完成后才确认成功。
_WORKSPACE_CHECK = r"""
import subprocess
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory(dir=".") as folder:
    sample = Path(folder) / "probe.py"
    source = "def twice(n): return n * 2"
    sample.write_text(source, encoding="utf-8")
    if sample.read_text(encoding="utf-8") != source:
        raise SystemExit(1)
    namespace = {}
    exec(source, namespace)
    if namespace["twice"](3) != 6 or namespace["twice"](-2) != -4:
        raise SystemExit(1)
try:
    subprocess.run(["git", "--version"], check=True, stdout=subprocess.DEVNULL, timeout=5)
except (OSError, subprocess.SubprocessError):
    print("git-unavailable")
else:
    print("ok")
"""


class SandboxRuntime:
    """工作区归属由接入方冻结，跨阶段复用时只关闭连接。"""

    def __init__(self, provider: SandboxProvider):
        self.provider = provider

    async def acquire(self, *, resume: bool = False) -> None:
        if not resume:
            await self.provider.create()
        elif not await self.provider.exists():
            raise SandboxError('工作区已释放，请重新准备')

    async def check_workspace(self) -> str:
        result = await self.provider.exec(["python3", "-I", "-B", "-S", "-c", _WORKSPACE_CHECK])
        if result.exit_code or result.truncated or result.stdout.strip() not in ("ok", "git-unavailable"):
            raise SandboxError("工作区检查失败，请检查 Python 3 和目录读写权限")
        if result.stdout.strip() == "git-unavailable":
            raise SandboxError("工作区 Git 不可用")
        return "工作区读写、Python 示例和 Git 检查通过"

    async def prepare(self, commands, clean, record) -> None:
        if getattr(commands, 'python_venv', False):
            await run_command(self.provider, 'Python 环境准备',
                              ['python3', '-m', 'venv', '../venv'], clean, record)
        if commands.prepare:
            await run_command(self.provider, '依赖准备', list(commands.prepare), clean, record)

    async def release(self) -> None:
        async with asyncio.timeout(10):
            await self.provider.destroy()


async def run_command(box, name, argv, clean, record):
    if not argv:
        raise SandboxError(f'项目未配置{name}命令')
    result = await box.exec(argv)
    output = clean(result.stdout + '\n' + result.stderr).strip()
    await record(name, argv[0], result.exit_code, output)
    if result.exit_code:
        raise SandboxError(f'{name}失败，退出码 {result.exit_code}')
    return f'{name}通过，退出码 0'
