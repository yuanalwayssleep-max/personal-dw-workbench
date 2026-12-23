"""沙箱开发工具。脚本只通过容器执行接口调用，模型不提供可执行命令。"""
import json
from collections.abc import Awaitable, Callable
from pathlib import PurePosixPath

from ...agent_engine.context import require_child
from ...agent_engine.sandbox import CommandResult, SandboxError, SandboxProvider, SandboxRuntime

# 路径逐级拒绝符号链接。写入用同目录原子替换，不通过已有硬链接写入。
FILE_TOOL = r"""
import json, os, sys, tempfile
from pathlib import Path

def hidden(name):
    return (name.lower() in {'.git', '.ssh', '.aws', '.npmrc', '.netrc', '.venv', 'node_modules',
                             '__pycache__', '.gnupg', '.kube', '.pypirc', 'id_rsa', 'id_ed25519'}
            or name.lower().startswith('.env') or name.lower().endswith(('.key', '.pem', '.p12')))

def handle(req):
    op = req['action']
    path = Path(req.get('path') or '.')
    if path.is_absolute() or '..' in path.parts or any(hidden(p) for p in path.parts):
        raise ValueError
    entry = Path('.')
    for part in path.parts:
        entry = entry / part
        if entry.is_symlink():
            raise ValueError
    if op == 'list':
        print('\n'.join(sorted(i.name + ('/' if i.is_dir() else '') for i in path.iterdir()
                               if not hidden(i.name) and not i.is_symlink())[:500]))
        return
    if not path.parts or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1
                                             or path.stat().st_size > 524288)):
        raise ValueError
    if op == 'read':
        start = req.get('offset', 0)
        print(path.read_text(encoding='utf8')[start:start+16000])
        return
    if op == 'delete':
        path.unlink()
        return
    text = req['text']
    if op == 'replace':
        old = req['old']
        body = path.read_text(encoding='utf8')
        if not old or body.count(old) != 1:
            print('原文未唯一匹配，请重新读取文件')
            sys.exit(2)
        text = body.replace(old, text, 1)
    elif op != 'write':
        raise ValueError
    if len(text.encode()) > 524288 or '\x00' in text:
        raise ValueError
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf8') as tmp:
        tmp.write(text)
    os.chmod(tmp.name, (path.stat().st_mode & 0o777) if path.exists() else 0o644)
    os.replace(tmp.name, path)

try:
    handle(json.loads(''.join(sys.argv[1:])))
except (ValueError, OSError, KeyError, TypeError):
    print('文件不可用、越界、敏感、超限或参数无效')
    sys.exit(2)
"""


class SandboxTool:
    """每轮独立绑定已授权工作区，测试命令与版本检查由宿主注入。"""

    def __init__(self, provider: SandboxProvider, *, unit: tuple[str, ...] = (),
                 snapshot: Callable[[], Awaitable[str]] | None = None):
        self.__provider = provider
        self._unit = tuple(unit)
        self._snapshot = snapshot
        self._edits: list[tuple[str, str]] = []
        self._tested_at = 0
        self._remaining = 2
        self._check: CommandResult | None = None

    @property
    def instructions(self) -> str:
        if not self._unit:
            return ""
        return ('\n可按需调用 {"action":"run_tests"} 运行项目预设的单元测试，无需参数。'
                '每次须有新的成功修改，每轮最多两次。失败时根据输出修复，禁止绕过检查。'
                '本轮自测不能代替正式验证。')

    async def _test(self) -> CommandResult:
        require_child("coding")
        if not self._unit:
            raise SandboxError("未授权沙箱自测")
        if not self._remaining:
            return CommandResult(2, "本轮沙箱自测次数已用完", "")
        if len(self._edits) == self._tested_at:
            return CommandResult(2, "尚无新的成功修改，请勿重复运行测试", "")
        self._tested_at = len(self._edits)
        self._remaining -= 1
        before = await self._snapshot() if self._snapshot else None
        result = await self.__provider.exec(list(self._unit))
        if self._snapshot and await self._snapshot() != before:
            raise SandboxError("沙箱自测改变了代码，已停止本轮开发")
        return result

    async def apply(self, action) -> CommandResult:
        require_child("coding")
        op = action.get("action")
        if op in ("changes", "run_tests", "check_workspace"):
            if set(action) != {"action"}:
                raise SandboxError("该操作不接受额外参数")
            if op == "changes":
                return CommandResult(0, json.dumps(self._edits, ensure_ascii=False), "")
            if op == "check_workspace":
                if self._check is None:
                    message = await SandboxRuntime(self.__provider).check_workspace()
                    self._check = CommandResult(0, message, "")
                return self._check
            return await self._test()
        if op not in ("list", "read", "write", "replace", "delete"):
            raise SandboxError("不支持的工作区操作")
        path = action.get('path') or '.'
        if (not isinstance(path, str) or PurePosixPath(path).is_absolute() or '..' in PurePosixPath(path).parts
                or '\x00' in path or len(path) > 1024):
            raise SandboxError('非法的工作区路径')
        encoded = json.dumps(action, ensure_ascii=False)
        if len(encoded.encode()) > 256000:
            raise SandboxError('单次编辑过大，请分段替换')
        chunks = [encoded[i:i + 16000] for i in range(0, len(encoded), 16000)]
        result = await self.__provider.exec(['python3', '-I', '-c', FILE_TOOL, *chunks])
        if result.exit_code == 0 and op in ("write", "replace", "delete"):
            self._edits.append((op, path))
        return result
