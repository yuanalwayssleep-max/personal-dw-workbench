"""统计事务成功后才调度正文，写入失败不回滚统计。"""
import asyncio
from contextlib import asynccontextmanager

from sqlalchemy.exc import OperationalError

from app.agent_engine.telemetry.model_capture import Budget
from app.core.config import settings
from app.core.logging import get_logger
from .codec import encode
from .repository import save

logger = get_logger(__name__)


class Recorder:
    def __init__(self, queue):
        self.queue = queue
        self.budget = Budget(settings)

    def begin_capture(self, conversation_id):
        if settings.model_log_enabled:
            body = self.budget.acquire(conversation_id)
            if body is None:
                logger.warning("模型正文采集容量不足")
            return body

    def __call__(self, event):
        self.submit(event, None)

    def submit(self, event, body):
        try:
            self.queue.put_nowait((event, body))
        except asyncio.QueueFull:
            if body:
                body.release()
            raise


@asynccontextmanager
async def body_writer(engine):
    queue = asyncio.Queue(settings.model_log_queue_max_items)

    async def write(event, body):
        values = await asyncio.to_thread(encode, event, body)
        for attempt in range(3):
            try:
                await asyncio.to_thread(save, engine, values)
                return
            except OperationalError:
                if attempt == 2:
                    raise
                await asyncio.sleep(0.1 * (attempt + 1))

    async def drain():
        while (item := await queue.get()) is not None:
            event, body = item
            try:
                await write(event, body)
            except Exception as exc:
                logger.warning("模型正文未保存 type=%s", type(exc).__name__)
            finally:
                body.release()

    task = asyncio.create_task(drain(), name="model-log-writer")
    try:
        yield queue
    finally:
        await queue.put(None)
        await task
