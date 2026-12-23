"""外部系统的入口。调用方提供可信身份、模型、授权及工作区，SDK 不读取工作台配置。"""
import asyncio
from collections.abc import Awaitable, Callable
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from hashlib import sha256
import json

from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver

from ...agent_engine.sandbox import SandboxProvider, SandboxRuntime
from ...agent_engine.telemetry import bind_recorder, source
from ...agent_engine.telemetry.logging import cleaner
from ..chat_agent import create_chat_agent
from ..requirement_analysis_agent import create_requirement_agent
from ..requirement_analysis_agent.nodes import NODE_CODES
from ..requirement_analysis_agent.templates import TEMPLATE_MAP
from .agent import build_orchestrator
from .controlled import CodeRuntime, CodingTask, DesignTask
from .dispatch import Conversation


@dataclass(frozen=True, slots=True)
class WorkspaceSetup:
    prepare: tuple[str, ...] = ()
    python_venv: bool = False
    unit: tuple[str, ...] = ()


class AgentClient:
    def __init__(self, *, namespace: str, model: BaseChatModel,
                 authorize: Callable[[str, str, str], Awaitable[bool]],
                 checkpointer: BaseCheckpointSaver | None = None,
                 recorder: Callable[[dict], None] | None = None,
                 workspace: Callable[[str, str], SandboxProvider] | None = None,
                 clean: Callable[[str], str] = cleaner()):
        if not namespace.strip():
            raise ValueError("接入系统名称不能为空")
        self._namespace = namespace
        self._authorize = authorize
        self._recorder = recorder
        self._workspace = workspace
        self._clean = clean
        self._model = model
        self._agent = build_orchestrator(
            create_chat_agent(model, checkpointer=checkpointer),
            create_requirement_agent(model=model, checkpointer=checkpointer),
            model=model, checkpointer=checkpointer,
        )

    async def _check(self, user_id: str, action: str, key: str, text: str) -> str | None:
        if not user_id.strip() or not key.strip() or not text.strip():
            raise ValueError("用户、业务编号与输入不能为空")
        if await self._authorize(user_id, action, key) is not True:
            raise PermissionError("未授权的 Agent 操作")
        if self._agent.checkpointer is None:
            return None
        identity = json.dumps([self._namespace, user_id, action, key], ensure_ascii=False)
        return "sdk:" + sha256(identity.encode()).hexdigest()

    @contextmanager
    def _trace(self, user_id, action, key):
        recorder = bind_recorder(user_id, self._recorder) if self._recorder is not None else nullcontext()
        with recorder, source(action, key):
            yield

    async def chat(self, user_id: str, conversation_id: int, question: str, *, history=()) -> str:
        key = str(conversation_id)
        thread = await self._check(user_id, "chat", key, question)
        with self._trace(user_id, "chat", key):
            result = await self._agent.run(Conversation(
                dict(user_id=user_id, conversation_id=conversation_id, history=list(history), question=question),
                thread,
            ))
            return result["answer"]

    async def design(self, user_id: str, task_id: str, node: str, instruction: str) -> dict:
        if node not in ("product", "technical", "acceptance"):
            raise ValueError("未知的设计节点")
        action = "design:" + node
        thread = await self._check(user_id, action, task_id, instruction)
        with self._trace(user_id, action, task_id):
            code = NODE_CODES[node]
            prompt = json.dumps({"node_code": code, "required_sections": TEMPLATE_MAP[code]["sections"],
                                 "idea": instruction}, ensure_ascii=False)
            return await self._agent.run(DesignTask("workbench", node, prompt, thread))

    async def code(self, user_id: str, task_id: str, instruction: str, *,
                   save: Callable[[SandboxProvider, str, bool], Awaitable[None]],
                   record: Callable[[str, str, int, str], Awaitable[None]],
                   setup: WorkspaceSetup = WorkspaceSetup(), max_steps: int = 20) -> tuple[str, bool]:
        """独占临时工作区。保存失败保留现场，交由接入方恢复。"""
        thread = await self._check(user_id, "coding", task_id, instruction)
        if self._workspace is None or max_steps < 1:
            raise ValueError("请配置工作区工厂和正数操作步数")
        with self._trace(user_id, "coding", task_id):
            box = self._workspace(user_id, task_id)
            runtime = SandboxRuntime(box)
            release = False
            try:
                await runtime.acquire()
                release = True
                await runtime.prepare(setup, self._clean, record)
                result = await self._agent.run(
                    CodingTask("agent_task", instruction, thread),
                    runtime=CodeRuntime(box, None, self._clean, record, self._model, max_steps, unit=setup.unit),
                )
                release = False
                await save(box, *result)
                release = True
                return result
            except asyncio.CancelledError:
                if release:
                    # 中断失败时保留工作区，防止与仍在执行的进程争用同一目录。
                    release = False
                    async with asyncio.timeout(10):
                        await box.interrupt()
                    release = True
                raise
            finally:
                try:
                    if release:
                        await runtime.release()
                finally:
                    await box.close()
