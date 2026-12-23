"""启动及每隔一天分批过期正文，即使暂停采集也执行。"""
import asyncio
from contextlib import asynccontextmanager

from app.core.logging import get_logger
from app.modules.model_log.repository import expire_batch

logger = get_logger(__name__)


@asynccontextmanager
async def model_log_retention(engine):
    stop = asyncio.Event()

    async def run():
        while not stop.is_set():
            try:
                while not stop.is_set() and await asyncio.to_thread(expire_batch, engine):
                    await asyncio.sleep(0)
            except Exception as exc:
                logger.warning("过期模型正文清理失败 type=%s", type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=86400)
            except TimeoutError:
                continue

    task = asyncio.create_task(run(), name="model-log-retention")
    try:
        yield
    finally:
        stop.set()
        await task
