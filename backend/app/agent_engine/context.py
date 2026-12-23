"""每次调度共享一个根执行编号。只传播身份和链路，不跨任务缓存提示词。"""
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from uuid import uuid4

from .telemetry.context import agent_run


@dataclass(frozen=True)
class ExecutionContext:
    trace_id: str
    agent_code: str
    run_id: str
    parent_run_id: str | None = None


@dataclass
class _Grant:
    owner: ExecutionContext
    action: str
    active: bool = True


_active: ContextVar[ExecutionContext | None] = ContextVar("supervisor_context", default=None)
_thread: ContextVar[str | None] = ContextVar("checkpoint_thread")
_grant: ContextVar[_Grant | None] = ContextVar("dispatch_grant", default=None)
SUPERVISOR = "orchestrator_agent"


def checkpoint_thread(entry_id: str | None = None) -> str | None:
    """尚未进入主调度时采用入口编号。父级显式关闭后，子级不能重新开启。"""
    value = _thread.get(entry_id)
    if value is not None and not value.strip():
        raise ValueError("thread_id 不能为空白字符串")
    return value


def trace_metadata() -> dict[str, str]:
    context = _active.get()
    if context is None:
        return {}
    return {"trace_id": context.trace_id, "agent_run_id": context.run_id}


@contextmanager
def supervision_trace() -> Iterator[ExecutionContext]:
    """流水线和问答派生的异步任务复用根编号，独立请求自动建立新链路。"""
    active = _active.get()
    if active is not None:
        if active.agent_code != SUPERVISOR:
            raise RuntimeError("子 Agent 不能直接调度其他 Agent")
        yield active
        return
    with agent_run(SUPERVISOR) as run_id:
        trace_id = run_id or str(uuid4())
        context = ExecutionContext(trace_id, SUPERVISOR, trace_id)
        token = _active.set(context)
        try:
            yield context
        finally:
            _active.reset(token)


@contextmanager
def supervision(thread_id: str | None = None) -> Iterator[ExecutionContext]:
    """入口按业务需要传入线程编号，异步子任务继承同一选择，不改共享图。"""
    with supervision_trace() as root:
        token = _thread.set(checkpoint_thread(thread_id))
        try:
            yield root
        finally:
            _thread.reset(token)


@contextmanager
def _grant_action(owner: ExecutionContext, action: str) -> Iterator[None]:
    grant = _Grant(owner, action)
    token = _grant.set(grant)
    try:
        yield
    finally:
        # create_task 会复制上下文。执行结束后，副本也不能继续使用本次调用权限。
        grant.active = False
        _grant.reset(token)


@contextmanager
def _dispatching(action: str, thread_id: str | None) -> Iterator[None]:
    """仅供 Orchestrator.run 进入。单独建立追踪或持有线程编号不授予执行权限。"""
    with supervision(thread_id) as root, _grant_action(root, action):
        yield


def _require_action(*actions: str) -> ExecutionContext:
    grant = _grant.get()
    if not grant or not grant.active or grant.owner is not _active.get() or grant.action not in actions:
        raise RuntimeError("缺少主 Agent 的有效调度授权")
    return grant.owner


def require_dispatch(action: str) -> ExecutionContext:
    root = _require_action(action)
    if root.agent_code != SUPERVISOR or root.run_id != root.trace_id:
        raise RuntimeError("只有主 Agent 可以派发任务")
    return root


def require_child(*actions: str) -> None:
    child = _require_action(*actions)
    if child.agent_code == SUPERVISOR or not child.parent_run_id or child.parent_run_id != child.trace_id:
        raise RuntimeError("子 Agent 缺少有效父执行")


@contextmanager
def supervised_child(code: str, *, action: str) -> Iterator[None]:
    root = require_dispatch(action.partition(":")[0])
    if not code or code == SUPERVISOR:
        raise ValueError("子 Agent 编码无效")
    with agent_run(code, parent=root.run_id) as child_id:
        child = ExecutionContext(root.trace_id, code, child_id or str(uuid4()), root.run_id)
        token = _active.set(child)
        try:
            with _grant_action(child, action):
                yield
        finally:
            _active.reset(token)


HISTORY_PAIRS = 20


def chat_history(rows: Iterable[tuple[str, str]]) -> list[dict[str, str]]:
    """输入为已校验归属、倒序排列的问答对。按整轮保留近期文本。"""
    history = []
    remaining = 32_000
    for prompt, answer in rows:
        remaining -= len(prompt) + len(answer)
        if remaining < 0 or len(history) >= 2 * HISTORY_PAIRS:
            break
        history.extend([{"role": "assistant", "content": answer}, {"role": "user", "content": prompt}])
    history.reverse()
    return history


def handoff(results: list[dict[str, str]]) -> list[dict]:
    """监督决策和下一位执行者使用相同编号。交付时仍读取完整成果。"""
    return [{**item, "id": i, "answer": item["answer"][:8000]}
            for i, item in enumerate(results, 1)]


def previous_design(previous: dict | None, source: dict) -> str:
    """仅沿用本节点同一上游版本的完整成果，不带入旧指令或失效版本。"""
    if not previous or previous.get("input_document") != source:
        return ""
    return (f"\n同一输入版本的上一份有效文档（第{previous['number']}轮，仅作参考）"
            f"\n{previous['document_markdown']}\n保留仍适用的内容，以本轮要求为准。")
