"""请求、异步任务和每次 Agent 执行使用各自的上下文。"""
import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from uuid import uuid4

from .logging import get_logger
from .entry import EntryType, classify_entry

logger = get_logger(__name__)
Sink = Callable[[dict], None]
_recorder: ContextVar[tuple[str, Sink] | None] = ContextVar("agent_recorder", default=None)
_source: ContextVar[dict | None] = ContextVar("agent_source", default=None)
_run: ContextVar[str | None] = ContextVar("agent_run_id", default=None)


@contextmanager
def bind_recorder(user_id: str, sink: Sink) -> Iterator[None]:
    token = _recorder.set((user_id, sink))
    try:
        yield
    finally:
        _recorder.reset(token)


def recorded_background(func):
    """FastAPI 在 BackgroundTasks 启动前释放 yield 依赖，只传递身份和入队函数。"""
    recorder = _recorder.get()
    if recorder is None:
        return func

    async def invoke(*args, **kwargs):
        with bind_recorder(*recorder):
            return await func(*args, **kwargs)
    return invoke


@contextmanager
def source(kind: str, key: str | int, *, project_id: str | None = None,
           conversation_id: int | None = None, turn_id: int | None = None) -> Iterator[None]:
    # 问答创建的代码任务继承用户消息编号。异步任务会复制 ContextVar，不能原地修改父请求。
    origin = _source.get() or {}
    token = _source.set(dict(source_type=kind, source_id=str(key), project_id=project_id,
                             conversation_id=conversation_id or origin.get("conversation_id"),
                             turn_id=turn_id or origin.get("turn_id")))
    try:
        yield
    finally:
        _source.reset(token)


def emit(event: dict, body=None) -> None:
    recorder = _recorder.get()
    if recorder:
        try:
            payload = dict(event, user_id=recorder[0])
            if body is None:
                recorder[1](payload)
            else:
                recorder[1].submit(payload, body)
        except Exception as exc:
            logger.warning("统计事件未入队 type=%s", type(exc).__name__)


def current_entry_type() -> EntryType:
    origin = _source.get() or {}
    return classify_entry(origin.get("source_type"), origin.get("conversation_id"))


def current_run() -> str | None:
    return _run.get()


@contextmanager
def agent_run(code: str, *, parent: str | None = None) -> Iterator[str | None]:
    if code != "orchestrator_agent" and not parent:
        raise RuntimeError("子 Agent 执行必须关联主执行")
    origin = _source.get()
    if not origin or not _recorder.get():
        yield None
        return
    if parent != current_run():
        raise RuntimeError("父执行与当前追踪上下文不一致")
    run_id = str(uuid4())
    event = dict(origin, agent_code=code, run_id=run_id, parent_run_id=parent,
                 started_at=datetime.now(timezone.utc), status="running", finished_at=None)
    token = _run.set(run_id)
    emit(event)
    try:
        yield run_id
    except BaseException as exc:
        event["status"] = "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed"
        raise
    else:
        event["status"] = "succeeded"
    finally:
        _run.reset(token)
        event["finished_at"] = datetime.now(timezone.utc)
        emit(event)


def begin_capture():
    recorder = _recorder.get()
    if recorder and (acquire := getattr(recorder[1], "begin_capture", None)):
        try:
            return acquire((_source.get() or {}).get("conversation_id"))
        except Exception as exc:
            logger.warning("正文采集未启动 type=%s", type(exc).__name__)
