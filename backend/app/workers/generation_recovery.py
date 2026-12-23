"""定期回收超时的模型任务，不重放用户请求。"""
import asyncio
from datetime import datetime, timezone
import logging

from app.modules.data_qa.service import recover_expired as recover_replies

logger = logging.getLogger(__name__)


def recover_batch(sessions, limit=50):
    stamp = datetime.now(timezone.utc)
    with sessions.begin() as db:
        replies = recover_replies(db, stamp, limit)
    if replies:
        logger.info("回收超时问数回复 %d 条", replies)
    return replies


class GenerationRecovery:
    def __init__(self, sessions):
        self.sessions = sessions
        self.stopping = asyncio.Event()

    async def start(self):
        await asyncio.to_thread(recover_batch, self.sessions)
        self.task = asyncio.create_task(self._run())

    async def _run(self):
        while not self.stopping.is_set():
            try:
                await asyncio.wait_for(self.stopping.wait(), timeout=30)
            except TimeoutError:
                try:
                    await asyncio.to_thread(recover_batch, self.sessions)
                except Exception as exc:
                    logger.warning('回收模型任务失败，下轮重试 error=%s', type(exc).__name__)

    async def close(self):
        self.stopping.set()
        await self.task
