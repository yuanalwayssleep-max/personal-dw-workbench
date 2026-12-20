"""真实PostgreSQL Checkpointer隔离测试，不调用外部模型服务。"""
from importlib import import_module
from contextlib import AsyncExitStack, contextmanager
import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi import HTTPException, Request
from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from psycopg import AsyncConnection, sql
from psycopg.conninfo import make_conninfo
from pydantic import SecretStr

from app.agents.require_agent.agent import analyze_requirement
from app.core.config import settings
from app.core.dependencies import get_checkpointer, get_requirement_agent
from app.main import create_app

lifecycle = import_module('app.core.lifespan')


class AgentLifespanTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.uri = settings.psycopg_database_url.get_secret_value()
        self.schema = 'test_checkpoint_' + uuid4().hex
        async with await AsyncConnection.connect(self.uri, autocommit=True) as connection:
            await connection.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(self.schema)))
        self.test_uri = make_conninfo(self.uri, options=f'-c search_path={self.schema}')

    async def asyncTearDown(self):
        async with await AsyncConnection.connect(self.uri, autocommit=True) as connection:
            await connection.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.schema)))

    @contextmanager
    def options(self):
        with patch.object(lifecycle, 'settings', SimpleNamespace(psycopg_database_url=SecretStr(self.test_uri), scheduler_timezone='Asia/Shanghai')), \
             patch.object(lifecycle, 'create_chat_model', return_value=FakeListChatModel(responses=['问数回复'])) as factory, \
             patch.object(lifecycle, 'CodeRepoSyncService', autospec=True) as repo_factory, \
             patch.object(lifecycle, 'CronJobScheduler', autospec=True) as cron_factory:
            self.model_factory = factory
            self.repo_factory = repo_factory
            self.cron_factory = cron_factory
            yield

    async def test_checkpoints_survive_restart_and_clients_close(self):
        captured = []

        def factory(**kwargs):
            captured.append(kwargs)
            return create_agent(
                model=FakeListChatModel(responses=['文档草稿']), tools=[],
                system_prompt='需求分析助手', checkpointer=kwargs['checkpointer'],
            )

        app = create_app()
        self.assertFalse(hasattr(app.state, 'checkpointer'))
        with self.options(), patch.object(lifecycle, 'initialize_schema'), patch.object(lifecycle, 'create_requirement_agent', side_effect=factory):
            async with app.router.lifespan_context(app):
                agent = app.state.requirement_agent
                saver = app.state.checkpointer
                request = Request({'type': 'http', 'app': app})
                self.assertIs(get_requirement_agent(request), agent)
                self.assertIs(app.state.code_repo_sync, self.repo_factory.return_value)
                self.assertIs(app.state.cron_scheduler, self.cron_factory.return_value)
                self.cron_factory.return_value.start.assert_called_once()
                self.repo_factory.return_value.recover_interrupted.assert_called_once()
                answer = await app.state.data_qa_graph.ainvoke({'conversation_id': 1, 'history': [], 'question': '如何去重？'})
                self.assertEqual(answer['answer'], '问数回复')
                self.assertIs(get_checkpointer(request), saver)
                self.assertIs(captured[0]['checkpointer'], saver)
                self.assertEqual(await analyze_requirement(agent, '编写产品设计文档', thread_id='req:42:product'), '文档草稿')
                state = await agent.aget_state({'configurable': {'thread_id': 'req:42:product'}})
                self.assertEqual(len(state.values['messages']), 2)
                empty = await agent.aget_state({'configurable': {'thread_id': 'req:43:product'}})
                self.assertEqual(empty.values, {})
            self.assertTrue(saver.conn.closed)
            self.repo_factory.return_value.close.assert_called_once()
            self.cron_factory.return_value.close.assert_called_once()
            self.assertIsNone(app.state.cron_scheduler)
            self.assertIsNone(app.state.code_repo_sync)
            self.assertTrue(self.model_factory.call_args.kwargs['http_client'].is_closed)
            self.assertTrue(self.model_factory.call_args.kwargs['http_async_client'].is_closed)
            self.assertIsNone(app.state.data_qa_graph)
            self.assertIsNone(app.state.checkpointer)
            self.assertIsNone(app.state.requirement_agent)
            with self.assertRaises(HTTPException) as unavailable:
                get_requirement_agent(request)
            self.assertEqual(unavailable.exception.status_code, 503)
            async with app.router.lifespan_context(app):
                restored = await app.state.requirement_agent.aget_state({'configurable': {'thread_id': 'req:42:product'}})
                self.assertEqual(len(restored.values['messages']), 2)
                await analyze_requirement(app.state.requirement_agent, '补充范围', thread_id='req:42:product')
                restored = await app.state.requirement_agent.aget_state({'configurable': {'thread_id': 'req:42:product'}})
                self.assertEqual(len(restored.values['messages']), 4)

    async def test_concurrent_startups_migrate_without_deadlock(self):
        def factory(**kwargs):
            return create_agent(model=FakeListChatModel(responses=['草稿']),tools=[],checkpointer=kwargs['checkpointer'])
        first,second=create_app(),create_app()
        with self.options(), patch.object(lifecycle,'initialize_schema'), patch.object(lifecycle,'create_requirement_agent',side_effect=factory):
            async with AsyncExitStack() as stack:
                await asyncio.wait_for(asyncio.gather(
                    stack.enter_async_context(first.router.lifespan_context(first)),
                    stack.enter_async_context(second.router.lifespan_context(second)),
                ),timeout=10)
                self.assertIsNotNone(first.state.requirement_agent)
                self.assertIsNotNone(second.state.requirement_agent)
                self.assertIsNot(first.state.checkpointer,second.state.checkpointer)
            self.assertIsNone(first.state.checkpointer)
            self.assertIsNone(second.state.checkpointer)

    async def test_startup_failure_releases_resources(self):
        captured = []

        def fail(**kwargs):
            captured.append(kwargs)
            raise RuntimeError('模拟Agent构建失败')

        app = create_app()
        with self.options(), patch.object(lifecycle, 'initialize_schema'), patch.object(lifecycle, 'create_requirement_agent', side_effect=fail):
            with self.assertRaisesRegex(RuntimeError, '模拟Agent构建失败'):
                async with app.router.lifespan_context(app):
                    self.fail('启动失败时不能进入服务阶段')
        self.assertTrue(captured[0]['checkpointer'].conn.closed)
        self.assertTrue(self.model_factory.call_args.kwargs['http_client'].is_closed)
        self.assertTrue(self.model_factory.call_args.kwargs['http_async_client'].is_closed)
        self.assertIsNone(app.state.data_qa_graph)
        self.assertIsNone(app.state.checkpointer)
        self.assertIsNone(app.state.requirement_agent)

    async def test_thread_id_required_and_forwarded(self):
        agent = SimpleNamespace(ainvoke=AsyncMock(return_value={'messages': [SimpleNamespace(content='草稿')]}))
        for content, thread_id in [(' ', 'req:1'), ('正文', ' ')]:
            with self.assertRaises(ValueError):
                await analyze_requirement(agent, content, thread_id=thread_id)
        agent.ainvoke.assert_not_awaited()
        self.assertEqual(await analyze_requirement(agent, '正文', thread_id='req:1:product'), '草稿')
        self.assertEqual(agent.ainvoke.call_args.kwargs['config']['configurable']['thread_id'], 'req:1:product')
