"""FastAPI启动时创建Agent及PostgreSQL Checkpointer，退出时释放连接。"""
from contextlib import AsyncExitStack, asynccontextmanager
from asyncio import to_thread

from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from openai import DefaultHttpxClient
from psycopg import AsyncConnection
from psycopg.rows import dict_row

from app.agents.chat_agent import create_chat_agent
from app.agents.code_development_agent.chat_node import code_node
from app.modules.agent_tasks.service import AgentTaskService
from app.agent_engine import create_chat_model
from app.agent_engine.telemetry.model_usage import ModelHttpClient
from app.modules.dashboard.collector import usage_writer
from app.agents.orchestrator_agent import build_orchestrator
from app.agents.requirement_analysis_agent import CHECKPOINT_TYPES, create_requirement_agent
from app.core.config import settings
from app.core.database import engine, SessionLocal
from app.core.schema import check_schema
from app.core.checkpoint_schema import check_checkpoints
from app.modules.workbench.store import check_workbench
from app.modules.agent_tasks.store import check_agent_tasks
from app.workers.generation_recovery import GenerationRecovery
from app.modules.code_repository.sync import CodeRepoSyncService
from app.workers.image_worker import DockerPullWorker
from app.workers.model_log_retention import model_log_retention
from app.workers.checkpoint_retention import start_retention, stop_retention


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.agent_tasks = None
    app.state.orchestrator_agent = None
    app.state.checkpointer = None
    app.state.code_repo_sync = None

    async with AsyncExitStack() as stack:
        async def close_development():
            service = getattr(app.state, 'development', None)
            if service is not None:
                await service.close()
                app.state.development = None
        stack.callback(engine.dispose)
        await to_thread(check_schema)
        await to_thread(check_workbench)
        await to_thread(check_agent_tasks, settings.psycopg_database_url.get_secret_value())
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
        await check_checkpoints(connection)
        recovery = GenerationRecovery(SessionLocal)
        await recovery.start()
        stack.push_async_callback(recovery.close)
        repo_sync = CodeRepoSyncService(SessionLocal)
        stack.push_async_callback(to_thread, repo_sync.close)
        await to_thread(repo_sync.recover_interrupted)
        app.state.code_repo_sync = repo_sync

        await stack.enter_async_context(model_log_retention(engine))
        app.state.usage_writer = await stack.enter_async_context(usage_writer(engine))
        http_client = stack.enter_context(DefaultHttpxClient())
        http_async_client = await stack.enter_async_context(ModelHttpClient(settings.deepseek_model))
        model = create_chat_model(settings=settings, http_client=http_client, http_async_client=http_async_client)
        chat_agent = create_chat_agent(model, checkpointer=checkpointer)
        agent = create_requirement_agent(checkpointer=checkpointer, model=model)
        tasks = AgentTaskService(settings.psycopg_database_url.get_secret_value())
        orchestrator = build_orchestrator(
            chat_agent, agent, model=model, extra_nodes=[code_node(tasks.command)], checkpointer=checkpointer)
        await tasks.start(orchestrator=orchestrator)
        stack.push_async_callback(tasks.close)
        # 先停止任务，再关闭共享检查点连接。
        stack.push_async_callback(close_development)
        app.state.agent_tasks = tasks
        app.state.orchestrator_agent = orchestrator
        app.state.checkpointer = checkpointer
        pulls = DockerPullWorker(SessionLocal)
        stack.push_async_callback(pulls.close)
        pulls.start()
        app.state.docker_pulls = pulls
        stack.push_async_callback(stop_retention, start_retention(settings.psycopg_database_url.get_secret_value()))
        try:
            yield
        finally:
            # 先停止暴露资源，再由ExitStack按逆序关闭HTTP和数据库连接。
            app.state.usage_writer = None
            app.state.agent_tasks = None
            app.state.orchestrator_agent = None
            app.state.checkpointer = None
            app.state.code_repo_sync = None
            app.state.docker_pulls = None
