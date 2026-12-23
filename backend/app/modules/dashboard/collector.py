"""异步收集运行元数据。独立的短事务按提交顺序写入，不占用业务事务或阻塞模型。"""
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from app.agent_engine.telemetry import bind_recorder
from app.agent_engine.telemetry.context import Sink
from app.core.logging import get_logger
from app.modules.model_log.writer import Recorder, body_writer
from .models import AgentModelCall, AgentRun

logger = get_logger(__name__)


async def capture_usage(request: Request) -> AsyncIterator[None]:
    # 仅由已鉴权的 AI 入口注册。后台任务保留创建时身份，不采信请求体中的 operator。
    writer = getattr(request.app.state, "usage_writer", None)
    user = getattr(request.state, "user_id", None)
    if writer is None or user is None:
        yield
        return
    with bind_recorder(str(user), writer):
        yield


def save_event(engine: Engine, event: dict) -> None:
    actor = event["user_id"]
    if "request_id" in event:
        table, key = AgentModelCall.__table__, "request_id"
        values = {k: v for k, v in event.items() if k != "user_id"}
        fields = ("status", "finished_at", "duration_ms", "input_tokens", "output_tokens")
    else:
        table, key = AgentRun.__table__, "run_id"
        values = event
        fields = ("status", "finished_at")
    statement = insert(table).values(**values)
    # 同一编号重复上报只结算一次，延迟的开始事件不得将已完成状态覆盖为运行中。
    statement = statement.on_conflict_do_update(
        index_elements=[key], set_={k: statement.excluded[k] for k in fields},
        where=table.c.status == "running",
    )
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.actor_id', :user, true)"), {"user": actor})
        conn.execute(statement)


@asynccontextmanager
async def usage_writer(engine: Engine) -> AsyncIterator[Sink]:
    queue: asyncio.Queue[tuple | None] = asyncio.Queue(maxsize=4096)

    async def drain():
        while (item := await queue.get()) is not None:
            event, body = item
            try:
                await asyncio.to_thread(save_event, engine, event)
                if body:
                    bodies.put_nowait(item)
            except Exception as exc:
                if body:
                    body.release()
                logger.warning("统计记录写入失败 type=%s", type(exc).__name__)

    async with body_writer(engine) as bodies:
        task = asyncio.create_task(drain(), name="agent-usage-writer")
        try:
            yield Recorder(queue)
        finally:
            await queue.put(None)
            await task
