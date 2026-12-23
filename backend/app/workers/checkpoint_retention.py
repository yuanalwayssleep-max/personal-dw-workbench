"""按线程压缩已完成的执行，保留可读取的最终状态。"""
import asyncio
import logging
from contextlib import suppress

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import dict_row

logger = logging.getLogger(__name__)

# 必须先取最新根快照再判断完成状态，避免选到同一线程早期已完成的版本。
# 存在旧版根快照的线程不自动处理。只读 JSON 元数据，不反序列化历史消息。
CANDIDATES = """
WITH heads AS (
    SELECT DISTINCT ON (thread_id) thread_id, parent_checkpoint_id,
           checkpoint->>'ts' AS saved_at, checkpoint->'updated_channels' AS changed,
           metadata->>'retention' AS policy, metadata->>'finished' AS finished
    FROM checkpoints
    WHERE checkpoint_ns = ''
    ORDER BY thread_id, checkpoint_id DESC
)
SELECT thread_id FROM heads h
WHERE parent_checkpoint_id IS NOT NULL
  AND NOT EXISTS (
    SELECT 1 FROM checkpoints c WHERE c.thread_id = h.thread_id AND c.checkpoint_ns = ''
      AND (c.metadata->>'retention') IS DISTINCT FROM h.policy
  )
  AND CASE
    WHEN policy = 'qa-v1' AND starts_with(thread_id, 'data-qa:') AND changed ? 'answer'
      THEN saved_at::timestamptz < now() - interval '7 days'
    WHEN policy = 'document-v1' AND (starts_with(thread_id, 'requirement:') OR starts_with(thread_id, 'workbench:'))
         AND changed ? 'structured_response'
      THEN saved_at::timestamptz < now() - interval '30 days'
    WHEN policy = 'code-v1' AND (starts_with(thread_id, 'code:task:') OR starts_with(thread_id, 'code:workbench:'))
         AND finished = 'true'
      THEN saved_at::timestamptz < now() - interval '90 days'
    ELSE false END
ORDER BY saved_at LIMIT 500
"""


async def compact(saver: AsyncPostgresSaver) -> int:
    """使用独立连接，框架在每个线程的事务内同步清理关联写入和无引用的 blob。"""
    cursor = await saver.conn.execute(CANDIDATES)
    ids = [row["thread_id"] for row in await cursor.fetchall()]
    for start in range(0, len(ids), 25):
        await saver.aprune(ids[start:start + 25], strategy="keep_latest")
    return len(ids)


async def _run(uri: str) -> None:
    await asyncio.sleep(60)
    while True:
        try:
            async with await AsyncConnection.connect(uri, autocommit=True, row_factory=dict_row,
                                                     connect_timeout=10) as conn:
                lock = await conn.execute("SELECT pg_try_advisory_lock(760024312) AS acquired")
                if (await lock.fetchone())["acquired"]:
                    count = await compact(AsyncPostgresSaver(conn))
                    logger.info("已压缩 %s 个 Agent 检查点线程", count)
        except Exception as exc:
            logger.warning("检查点清理失败，下一轮重试 %s", type(exc).__name__)
        await asyncio.sleep(86400)


async def stop_retention(task: asyncio.Task) -> None:
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


def start_retention(uri: str) -> asyncio.Task:
    return asyncio.create_task(_run(uri), name="checkpoint-retention")
