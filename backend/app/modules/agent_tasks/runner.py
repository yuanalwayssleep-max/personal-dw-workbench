"""独立任务复用工作台文件工具和模型循环，保留可下载的 Git 补丁。"""
from __future__ import annotations

from base64 import b64encode
from pathlib import Path
import re

from app.agent_engine.context import supervision_trace
from app.agents.orchestrator_agent import CodeRuntime, CodingTask, Orchestrator, ReleaseRuntime, ReleaseTask
from app.core.credentials import cleaner
from app.agent_engine.sandbox import SandboxRuntime, run_command
from app.infrastructure.git.sandbox import checkout, tree
from app.core.config import settings
from app.infrastructure.docker.client import SandboxError
from app.modules.agent_tasks.schemas import TaskRequest

_GIT = ["git", "--literal-pathspecs", "-c", "core.hooksPath=/dev/null", "-c", "credential.helper=",
        "-c", "http.followRedirects=false", "-c", "color.ui=false"]
_GIT_ENV = {"GIT_ALLOW_PROTOCOL": "https", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1", "LC_ALL": "C"}


def clip(text: str) -> str:
    if len(text) <= 4000:
        return text
    return text[:1998] + "\n……\n" + text[-1998:]


def failure(summary: str) -> dict:
    return {"status": "failed", "summary": clip(summary),
            "test_result": {"status": "unknown", "summary": ""},
            "deploy_result": {"status": "unknown", "summary": ""}}


class Runner:
    def __init__(self, box, payload: TaskRequest, emit, *, repo_token=None, base_commit=None):
        self.box, self.payload, self.emit = box, payload, emit
        self.ready = False
        self.base_commit = base_commit
        self.actual_branch = self.patch = self.patch_error = None
        self.last_message = ''
        self.repo_token = repo_token or ''
        platform_token = settings.github_access_token.get_secret_value() if settings.github_access_token else ""
        token = repo_token or platform_token
        self._basic = b64encode(f"x-access-token:{token}".encode()).decode() if token else ""
        hidden = {settings.deepseek_api_key.get_secret_value() if settings.deepseek_api_key else "", self._basic, token, platform_token, str(Path(__file__).resolve().parents[4])}
        if Path.home() != Path("/"):
            hidden.add(str(Path.home()))
        self._hidden = sorted(hidden - {""}, key=len, reverse=True)

        self._clean = cleaner(*self._hidden)

    async def record(self, action, path, code, text):
        output = self._clean(text)
        await self.emit('step', dict(tool_name=action, args={'path': path}, exit_code=code,
                                    status='success' if code == 0 else 'failed', result_summary=clip(output),
                                    truncated=len(output) > 4000, full_output=output))
        self.last_message = f'{action} {path}'
        await self.emit('message', self.last_message)

    async def _revision(self) -> None:
        result = await self.box.exec([*_GIT, "rev-parse", "HEAD", "--abbrev-ref", "HEAD"], env=_GIT_ENV)
        commit, _, branch = result.stdout.strip().partition("\n")
        if result.exit_code or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", commit):
            raise SandboxError("无法识别检出提交")
        if not self.base_commit:
            self.base_commit = commit
        self.actual_branch = self._clean(branch) if branch and branch != "HEAD" else None

    async def run(self, resume: bool, *, orchestrator: Orchestrator, thread_id: str | None = None) -> dict:
        self.ready = resume
        commands = self.box.binding.commands
        stage = '仓库准备'
        try:
            if not resume:
                await checkout(self.box, self.payload.repo_url, self.payload.branch, self.repo_token)
            await self._revision()
            self.ready = True
            if not resume:
                await SandboxRuntime(self.box).prepare(commands, self._clean, self.record)
            stage = '代码开发'
            task = CodingTask('agent_task', self.payload.requirement, thread_id)
            runtime = CodeRuntime(self.box, settings, self._clean, self.record,
                                  unit=tuple(commands.unit), snapshot=lambda: tree(self.box, self.base_commit))
            with supervision_trace():
                summary, _ = await orchestrator.run(task, runtime=runtime)
                stage = '单元测试'
                unit = await run_command(self.box, stage, commands.unit, self._clean, self.record)
                stage = '回归测试'
                release = ReleaseRuntime(self.box, commands, self._clean, self.record)
                regression = await orchestrator.run(ReleaseTask('agent_task', 'regression'), runtime=release)
            return dict(status='success', summary=summary,
                        test_result=dict(status='passed', summary=f'{unit}，{regression.summary}'),
                        deploy_result=dict(status='skipped', summary='请在工作台确认发布'))
        except SandboxError as exc:
            result = failure(f'{stage}失败，{self._clean(str(exc))}')
            if stage in ('单元测试', '回归测试'):
                result['test_result'] = dict(status='failed', summary=result['summary'])
            return result

    async def _binary_safe(self, diff: list[str]) -> bool:
        # Git 会压缩二进制补丁。另查原始内容，跨输出块检查凭据，不保留第二份文件。
        hidden = [value.encode() for value in self._hidden]
        overlap = max(map(len, hidden))
        tail = b""
        safe = True

        def inspect(chunk: bytes):
            nonlocal tail, safe
            data = tail + chunk
            safe = safe and not any(value in data for value in hidden)
            tail = data[-overlap:]

        result = await self.box.exec([*diff, "--text", "--unified=2147483647", self.base_commit, "--"],
                                     env=_GIT_ENV, on_bytes=inspect)
        return not result.exit_code and safe

    async def changes(self) -> list[dict]:
        self.patch = None
        self.patch_error = "本轮未能生成完整补丁"
        if not self.ready:
            return []
        add = await self.box.exec([*_GIT, "add", "-N", "."], env=_GIT_ENV)
        if add.exit_code:
            raise SandboxError(f"登记工作区新文件失败，退出码 {add.exit_code}")

        if not self.base_commit:
            await self._revision()
        if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", self.base_commit):
            raise SandboxError("初始基准提交无效")
        # 从同一次 Git 输出提取 NUL 分隔的文件信息和可直接应用的完整补丁。覆盖已暂存及未暂存改动。
        diff = [*_GIT, "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                "--src-prefix=a/", "--dst-prefix=b/"]
        raw = bytearray()
        result = await self.box.exec([*diff, "--raw", "-z", "-p", "--binary", "--full-index",
                                      self.base_commit, "--"], env=_GIT_ENV, on_bytes=raw.extend)
        if result.exit_code or result.truncated:
            raise SandboxError("无法完整读取 Git 差异")
        if not raw:
            self.patch_error = "相对初始提交无文件改动"
            return []
        separator = raw.find(b"\0\0")
        if separator < 0:
            raise SandboxError("无法识别 Git 变更清单")
        fields = raw[:separator].split(b"\0")
        patch = bytes(memoryview(raw)[separator + 2:])
        del raw
        starts = [match.start() for match in re.finditer(rb"^diff --git ", patch, re.M)]
        if not starts or starts[0] or len(starts) * 2 != len(fields):
            raise SandboxError("Git 变更清单和补丁不一致")
        starts.append(len(patch))

        changes = []
        safe = True
        binary = b"\nGIT binary patch\n" in patch
        if binary:
            safe = await self._binary_safe(diff)
        for i, (start, end) in enumerate(zip(starts, starts[1:])):
            path = fields[i * 2 + 1].decode(errors="replace")
            flag = fields[i * 2][-1:]
            kind = "added" if flag == b"A" else "deleted" if flag == b"D" else "modified"
            text = patch[start:end].decode(errors="replace")
            cleaned = self._clean(text)
            safe = safe and cleaned == text and self._clean(path) == path
            if "\nGIT binary patch\n" in text:
                cleaned = "二进制文件改动"
            changes.append({"file_path": self._clean(path), "change_type": kind, "diff": clip(cleaned),
                            "truncated": len(cleaned) > 4000})
            if len(cleaned) > 4000:
                changes[-1]["full_diff"] = cleaned
        if safe:
            self.patch = patch
            self.patch_error = None
        else:
            # 修改补丁正文会破坏 hunk 行数或二进制校验，宁可禁用下载并保留脱敏预览。
            self.patch_error = "补丁包含敏感内容或未能完成安全检查，无法下载"
        return changes
