"""LangGraph 检查点版本与运行所需结构。"""
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from asyncio import get_running_loop, sleep
from psycopg import AsyncConnection, errors
from psycopg.rows import dict_row

SETUP_HINT = '检查点结构未就绪，请核对版本并执行 app.core.deployment --scope checkpoints'


async def check_checkpoints(connection, *, allow_pending=False):
    async with connection.transaction():
        await connection.execute('SET TRANSACTION READ ONLY')
        try:
            cursor = await connection.execute("SELECT to_regclass('checkpoint_migrations') AS history")
            versions = []
            if (await cursor.fetchone())['history']:
                cursor = await connection.execute('SELECT v FROM checkpoint_migrations ORDER BY v')
                versions = [row['v'] for row in await cursor.fetchall()]
            expected = list(range(len(AsyncPostgresSaver.MIGRATIONS)))
            if versions != expected:
                if allow_pending and versions == expected[:len(versions)]:
                    return
                raise RuntimeError(SETUP_HINT)
            await connection.execute("""SELECT thread_id,checkpoint_ns,checkpoint_id,parent_checkpoint_id,
                type,checkpoint,metadata FROM checkpoints LIMIT 0""")
            await connection.execute("""SELECT thread_id,checkpoint_ns,channel,version,type,blob
                FROM checkpoint_blobs LIMIT 0""")
            await connection.execute("""SELECT thread_id,checkpoint_ns,checkpoint_id,task_id,idx,channel,
                type,blob,task_path FROM checkpoint_writes LIMIT 0""")
            cursor = await connection.execute("""SELECT count(*) AS valid FROM pg_index
                WHERE indisvalid AND (indrelid,indexrelid) IN (
                    ('checkpoints'::regclass,to_regclass('checkpoints_thread_id_idx')),
                    ('checkpoint_writes'::regclass,to_regclass('checkpoint_writes_thread_id_idx')),
                    ('checkpoint_blobs'::regclass,to_regclass('checkpoint_blobs_thread_id_idx')))""")
            if (await cursor.fetchone())['valid'] != 3:
                raise RuntimeError(SETUP_HINT)
        except (errors.UndefinedTable, errors.UndefinedColumn) as exc:
            raise RuntimeError(SETUP_HINT) from exc


async def delete_conversation_threads(saver: BaseCheckpointSaver, prefix: str) -> None:
    """只清理已校验归属的问答线程，包含同一回复的历次重试与子图。"""
    if isinstance(saver, AsyncPostgresSaver):
        # 只读线程编号，避免为删除操作反序列化所有历史消息。
        cursor = await saver.conn.execute(
            "SELECT DISTINCT thread_id FROM checkpoints WHERE starts_with(thread_id, %s)", (prefix,)
        )
        ids = {row["thread_id"] for row in await cursor.fetchall()}
    else:
        ids = {row.config["configurable"]["thread_id"] async for row in saver.alist(None)
               if row.config["configurable"]["thread_id"].startswith(prefix)}
    for thread_id in ids:
        await saver.adelete_thread(thread_id)


async def prepare_checkpoints(uri, *, check=False):
    async with await AsyncConnection.connect(uri, autocommit=True, row_factory=dict_row, connect_timeout=10) as connection:
        if check:
            await check_checkpoints(connection)
            return
        # 使用非阻塞会话锁。阻塞式SELECT等待锁会持有虚拟事务，
        # 与框架迁移中的CREATE INDEX CONCURRENTLY形成相互等待。
        deadline = get_running_loop().time() + 30
        while True:
            cursor = await connection.execute("SELECT pg_try_advisory_lock(760024311) AS acquired")
            if (await cursor.fetchone())["acquired"]:
                break
            if get_running_loop().time() >= deadline:
                raise RuntimeError("等待Checkpointer初始化超时，请稍后重试升级")
            await sleep(0.1)
        try:
            await check_checkpoints(connection, allow_pending=True)
            await AsyncPostgresSaver(connection).setup()
            await check_checkpoints(connection)
        finally:
            await connection.execute("SELECT pg_advisory_unlock(760024311)")
