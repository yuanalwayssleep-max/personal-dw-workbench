"""主 Agent 的受控任务。入口与可执行的动作由后端绑定，模型输出不能扩大任务范围。"""
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from ..requirement_analysis_agent.nodes import NODE_CODES
from ..requirement_analysis_agent.templates import CODES, FLOW_CODES, incomplete_sections
from ...agent_engine.sandbox import SandboxError, SandboxProvider
from langchain_core.language_models import BaseChatModel


@dataclass(frozen=True, slots=True)
class DesignTask:
    entry: Literal["requirement", "advice", "workbench"]
    node: str
    instruction: str
    thread_id: str | None = None


@dataclass(frozen=True, slots=True)
class CodingTask:
    entry: Literal["workbench", "agent_task"]
    instruction: str
    thread_id: str | None = None


@dataclass(frozen=True, slots=True, repr=False)
class CodeRuntime:
    """已授权工作区，仅在进程内传递。禁止写入消息、图状态和检查点。"""
    box: SandboxProvider
    config: object
    clean: Callable[[str], str]
    record: Callable[[str, str, int, str], Awaitable[None]]
    model: BaseChatModel | None = None
    max_steps: int = 20
    unit: tuple[str, ...] = ()
    snapshot: Callable[[], Awaitable[str]] | None = None


class DocumentRejected(ValueError):
    """可反馈给文档生成者的校验结果，不包含模型原文。"""


def document_plan(task: DesignTask) -> str:
    if task.entry == "workbench" and task.node in NODE_CODES:
        return NODE_CODES[task.node]
    if task.entry == "requirement" and task.node in CODES:
        return task.node
    if task.entry == "advice" and task.node in FLOW_CODES:
        return task.node
    raise ValueError("当前入口不允许生成该文档")


def review_document(code: str, sections: dict[str, str]) -> None:
    missing = incomplete_sections(code, sections)
    if missing:
        raise DocumentRejected("请补全章节：" + "、".join(missing))
    if any("\x00" in value for value in sections.values()):
        raise DocumentRejected("请移除文档中的空字符")


class EditReview:
    """只跟踪本次文件操作的执行结果，不保存文件名或内容。实际差异由业务层用 Git 复核。"""

    def __init__(self, runtime: CodeRuntime):
        self.runtime = runtime
        self.attempted = self.succeeded = False

    async def record(self, action: str, path: str, code: int, output: str) -> None:
        if action in ("write", "replace", "delete"):
            self.attempted = True
            self.succeeded |= code == 0
        await self.runtime.record(action, path, code, output)

    def accept(self, summary: str, edited: bool) -> tuple[str, bool]:
        if not isinstance(summary, str) or not summary.strip() or "\x00" in summary:
            raise SandboxError("代码 Agent 未返回有效摘要")
        if self.attempted and not self.succeeded:
            raise SandboxError("本次文件修改均未成功，请检查工具执行记录")
        if edited is not self.succeeded:
            raise SandboxError("开发结果与文件操作记录不一致")
        return self.runtime.clean(summary.strip())[:4000], edited
