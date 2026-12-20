"""FastAPI启动时创建Agent及PostgreSQL Checkpointer，退出时释放连接。"""
from contextlib import AsyncExitStack, asynccontextmanager
from asyncio import get_running_loop, sleep, to_thread

from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from openai import DefaultAsyncHttpxClient, DefaultHttpxClient
from psycopg import AsyncConnection
from psycopg.rows import dict_row

from app.agents.common import create_chat_model
from app.agents.data_qa import build_data_qa_graph
from app.agents.require_agent import CHECKPOINT_TYPES, create_requirement_agent
from app.core.config import settings
from app.core.database import engine, initialize_schema, SessionLocal
from app.services.code_repo_sync_service import CodeRepoSyncService
from app.services.cron_job_scheduler import CronJobScheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.data_qa_graph = None
    app.state.requirement_agent = None
    app.state.checkpointer = None
    app.state.code_repo_sync = None
    app.state.cron_scheduler = None

    if not settings.psycopg_database_url:
        raise RuntimeError("请在backend/.env中配置PSYCOPG_DATABASE_URL")

    async with AsyncExitStack() as stack:
        stack.callback(engine.dispose)
        await to_thread(initialize_schema)
        repo_sync = CodeRepoSyncService(SessionLocal)
        stack.push_async_callback(to_thread, repo_sync.close)
        await to_thread(repo_sync.recover_interrupted)
        app.state.code_repo_sync = repo_sync

        connection = await stack.enter_async_context(
            await AsyncConnection.connect(
                settings.psycopg_database_url.get_secret_value(),
                autocommit=True,
                prepare_threshold=0,
                row_factory=dict_row,
                connect_timeout=10,
            )
        )
        checkpointer = AsyncPostgresSaver(
            connection, serde=JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES)
        )
        # 使用非阻塞会话锁。阻塞式SELECT等待锁会持有虚拟事务，
        # 与框架迁移中的CREATE INDEX CONCURRENTLY形成相互等待。
        deadline = get_running_loop().time() + 30
        while True:
            cursor = await connection.execute("SELECT pg_try_advisory_lock(760024311) AS acquired")
            if (await cursor.fetchone())["acquired"]:
                break
            if get_running_loop().time() >= deadline:
                raise RuntimeError("等待Checkpointer初始化超时，请稍后重启服务")
            await sleep(0.1)
        try:
            await checkpointer.setup()
        finally:
            await connection.execute("SELECT pg_advisory_unlock(760024311)")

        http_client = stack.enter_context(DefaultHttpxClient())
        http_async_client = await stack.enter_async_context(DefaultAsyncHttpxClient())
        model = create_chat_model(http_client=http_client, http_async_client=http_async_client)
        agent = create_requirement_agent(checkpointer=checkpointer, model=model)
        app.state.data_qa_graph = build_data_qa_graph(model, agent)

        app.state.checkpointer = checkpointer
        app.state.requirement_agent = agent
        cron_scheduler = CronJobScheduler(SessionLocal, timezone=settings.scheduler_timezone)
        stack.push_async_callback(to_thread, cron_scheduler.close)
        await to_thread(cron_scheduler.start)
        app.state.cron_scheduler = cron_scheduler
        try:
            yield
        finally:
            # 先停止暴露资源，再由ExitStack按逆序关闭HTTP和数据库连接。
            app.state.data_qa_graph = None
            app.state.requirement_agent = None
            app.state.checkpointer = None
            app.state.code_repo_sync = None
            app.state.cron_scheduler = None
