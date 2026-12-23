"""真实PostgreSQL Checkpointer隔离测试，不调用外部模型服务。"""
from importlib import import_module
from contextlib import AsyncExitStack, contextmanager, nullcontext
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

from app.core.checkpoint_schema import delete_conversation_threads
from app.agents.orchestrator_agent import CodeRuntime, CodingTask, DesignTask, Orchestrator, conversation
from app.agents.requirement_analysis_agent import create_requirement_agent
from app.core.credentials import cleaner
from tests.test_controlled_dispatch import design_model, product
from tests.test_requirement_generation import DocumentModel
from app.core.config import settings
from app.core.dependencies import get_checkpointer, get_orchestrator_agent
from app.main import create_app
from app.core.deployment import initialize_agent_tasks
from app.core.checkpoint_schema import prepare_checkpoints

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
        with patch.object(lifecycle, 'settings', SimpleNamespace(deepseek_model='test', psycopg_database_url=SecretStr(self.test_uri))), \
             patch.object(lifecycle, 'check_workbench'), \
             patch('app.workers.model_log_retention.expire_batch', return_value=0), \
             patch.object(lifecycle, 'usage_writer', return_value=nullcontext()), \
             patch.object(lifecycle, 'create_chat_model', return_value=FakeListChatModel(responses=['问数回复'])) as factory, \
             patch.object(lifecycle, 'GenerationRecovery', autospec=True) as recovery, \
             patch.object(lifecycle, 'CodeRepoSyncService', autospec=True) as repo_factory, \
             patch.object(lifecycle, 'DockerPullWorker', autospec=True) as pulls_factory:
            initialize_agent_tasks(self.test_uri)
            self.recovery = recovery
            self.model_factory = factory
            self.repo_factory = repo_factory
            self.pulls_factory = pulls_factory
            yield

    async def test_checkpoints_survive_restart_and_clients_close(self):
        await prepare_checkpoints(self.test_uri)
        captured = []

        def factory(**kwargs):
            captured.append(kwargs)
            return create_requirement_agent(model=DocumentModel(), checkpointer=kwargs['checkpointer'])

        async def design(prompt):
            agent = app.state.orchestrator_agent
            agent.model.responses = ['{"decision":"accept"}']
            return await agent.run(DesignTask("requirement", "product_design",
                                              prompt + '{"node_code":"product_design"}', "req:42:product"))

        app = create_app()
        self.assertFalse(hasattr(app.state, 'checkpointer'))
        with self.options(), patch.object(lifecycle, 'check_schema'), patch.object(lifecycle, 'create_requirement_agent', side_effect=factory):
            async with app.router.lifespan_context(app):
                agent = app.state.orchestrator_agent.documents
                saver = app.state.checkpointer
                request = Request({'type': 'http', 'app': app})
                self.assertIs(get_orchestrator_agent(request), app.state.orchestrator_agent)
                self.model_factory.assert_called_once()
                self.assertEqual(len(captured), 1)
                self.assertIs(captured[0]['model'], self.model_factory.return_value)
                self.assertIs(app.state.code_repo_sync, self.repo_factory.return_value)
                self.assertFalse(hasattr(app.state, 'cron_scheduler'))
                self.recovery.return_value.start.assert_awaited_once()
                self.pulls_factory.return_value.start.assert_called_once()
                self.repo_factory.return_value.recover_interrupted.assert_called_once()
                answer = await conversation(app.state.orchestrator_agent,
                    {'conversation_id': 1, 'history': [], 'question': '如何去重？'}, 'qa:general')
                self.assertEqual(answer['answer'], '问数回复')
                configs = [c.config['configurable'] async for c in saver.alist({'configurable': {'thread_id': 'qa:general'}})]
                self.assertEqual(sum(c["checkpoint_ns"].startswith("general:") for c in configs), 1)
                self.assertIs(app.state.agent_tasks.orchestrator, app.state.orchestrator_agent)
                self.assertIs(app.state.orchestrator_agent.checkpointer, saver)
                model = SimpleNamespace(limit=1, next=AsyncMock(return_value='{"action":"finish","summary":"secret-value"}'))
                with patch("app.agents.orchestrator_agent.dispatch.CodeModel", return_value=model):
                    await app.state.orchestrator_agent.run(
                        CodingTask("agent_task", "任务 secret-value", "code:task:demo:1"),
                        runtime=CodeRuntime(None, object(), cleaner("secret-value"), AsyncMock()))
                task = await conversation(app.state.orchestrator_agent, {
                    'conversation_id': 1, 'user_id': '17', 'history': [], 'question': '/code_agent get missing',
                }, 'qa:command')
                self.assertEqual(task['agent_name'], 'code_agent')
                self.assertIn('任务不存在', task['answer'])
                self.assertIs(get_checkpointer(request), saver)
                self.assertIs(captured[0]['checkpointer'], saver)
                self.assertIn('goals', await design('编写产品设计文档'))
                state = await agent.aget_state({'configurable': {'thread_id': 'req:42:product'}})
                self.assertEqual(len(state.values['messages']), 3)
                empty = await agent.aget_state({'configurable': {'thread_id': 'req:43:product'}})
                self.assertEqual(empty.values, {})
            self.assertTrue(saver.conn.closed)
            self.recovery.return_value.close.assert_awaited_once()
            self.repo_factory.return_value.close.assert_called_once()
            self.pulls_factory.return_value.close.assert_awaited_once()
            self.assertIsNone(app.state.docker_pulls)
            self.assertIsNone(app.state.code_repo_sync)
            self.assertTrue(self.model_factory.call_args.kwargs['http_client'].is_closed)
            self.assertTrue(self.model_factory.call_args.kwargs['http_async_client'].is_closed)
            self.assertIsNone(app.state.orchestrator_agent)
            self.assertIsNone(app.state.agent_tasks)
            self.assertIsNone(app.state.checkpointer)
            self.assertFalse(hasattr(app.state, 'requirement_agent'))
            with self.assertRaises(HTTPException) as unavailable:
                get_orchestrator_agent(request)
            self.assertEqual(unavailable.exception.status_code, 503)
            async with app.router.lifespan_context(app):
                checkpoint = app.state.checkpointer
                code = [c async for c in checkpoint.alist({'configurable': {'thread_id': 'code:task:demo:1'}})]
                self.assertEqual(len(code), 2)
                self.assertEqual(code[0].parent_config, code[1].config)
                self.assertNotIn("secret-value", str(code))
                self.assertIn("finish", code[0].checkpoint["channel_values"]["messages"][0].content)
                saved = await checkpoint.aget_tuple({'configurable': {'thread_id': 'qa:general'}})
                self.assertEqual([m.content for m in saved.checkpoint['channel_values']['messages']],
                                 ['如何去重？', '问数回复'])
                self.assertEqual(saved.checkpoint['channel_values']['agent_name'], 'general')
                await delete_conversation_threads(checkpoint, 'qa:general')
                self.assertIsNone(await checkpoint.aget_tuple({'configurable': {'thread_id': 'qa:general'}}))
                self.assertIsNotNone(await checkpoint.aget_tuple({'configurable': {'thread_id': 'qa:command'}}))
                restored = await app.state.orchestrator_agent.documents.aget_state({'configurable': {'thread_id': 'req:42:product'}})
                self.assertEqual(len(restored.values['messages']), 3)
                await design('补充范围')
                restored = await app.state.orchestrator_agent.documents.aget_state({'configurable': {'thread_id': 'req:42:product'}})
                self.assertEqual(len(restored.values['messages']), 6)

    async def test_missing_checkpoints_prevent_recovery(self):
        app = create_app()
        with self.options(), patch.object(lifecycle, 'check_schema'):
            with self.assertRaisesRegex(RuntimeError, '--scope checkpoints'):
                async with app.router.lifespan_context(app):
                    self.fail()
            self.recovery.assert_not_called()
            self.repo_factory.assert_not_called()
            self.model_factory.assert_not_called()

    async def test_invalid_checkpoint_versions_rejected(self):
        await prepare_checkpoints(self.test_uri)
        async with await AsyncConnection.connect(self.test_uri, autocommit=True) as db:
            for statement in ('INSERT INTO checkpoint_migrations VALUES (999)',
                              'DELETE FROM checkpoint_migrations WHERE v IN (1,999)'):
                await db.execute(statement)
                for check in (True, False):
                    with self.assertRaisesRegex(RuntimeError, '--scope checkpoints'):
                        await prepare_checkpoints(self.test_uri, check=check)

    async def test_concurrent_deploy_and_read_only_startups(self):
        await asyncio.wait_for(asyncio.gather(prepare_checkpoints(self.test_uri),
                                              prepare_checkpoints(self.test_uri)), timeout=10)
        self.enterContext(patch.object(lifecycle.AsyncPostgresSaver, 'setup', side_effect=AssertionError))
        def factory(**kwargs):
            return create_agent(model=FakeListChatModel(responses=['草稿']),tools=[],checkpointer=kwargs['checkpointer'])
        # 本用例验证检查点并发读取。代码任务的单实例恢复锁另有独立测试。
        self.enterContext(patch.object(lifecycle, 'AgentTaskService', autospec=True))
        first,second=create_app(),create_app()
        with self.options(), patch.object(lifecycle,'check_schema'), patch.object(lifecycle,'create_requirement_agent',side_effect=factory):
            async with AsyncExitStack() as stack:
                await asyncio.wait_for(asyncio.gather(
                    stack.enter_async_context(first.router.lifespan_context(first)),
                    stack.enter_async_context(second.router.lifespan_context(second)),
                ),timeout=10)
                self.assertIsNotNone(first.state.orchestrator_agent)
                self.assertIsNotNone(second.state.orchestrator_agent)
                self.assertIsNot(first.state.checkpointer,second.state.checkpointer)
            self.assertIsNone(first.state.checkpointer)
            self.assertIsNone(second.state.checkpointer)

    async def test_startup_failure_releases_resources(self):
        await prepare_checkpoints(self.test_uri)
        captured = []

        def fail(**kwargs):
            captured.append(kwargs)
            raise RuntimeError('模拟Agent构建失败')

        app = create_app()
        with self.options(), patch.object(lifecycle, 'check_schema'), patch.object(lifecycle, 'create_requirement_agent', side_effect=fail):
            with self.assertRaisesRegex(RuntimeError, '模拟Agent构建失败'):
                async with app.router.lifespan_context(app):
                    self.fail('启动失败时不能进入服务阶段')
        self.assertTrue(captured[0]['checkpointer'].conn.closed)
        self.assertTrue(self.model_factory.call_args.kwargs['http_client'].is_closed)
        self.assertTrue(self.model_factory.call_args.kwargs['http_async_client'].is_closed)
        self.assertIsNone(app.state.orchestrator_agent)
        self.assertIsNone(app.state.checkpointer)
        self.assertFalse(hasattr(app.state, 'requirement_agent'))

    async def test_thread_id_validated_and_forwarded(self):
        agent = SimpleNamespace(ainvoke=AsyncMock(return_value=product()))
        parent = Orchestrator(documents=agent, model=design_model())
        for content, thread_id in [(' ', 'req:1'), ('正文', ' ')]:
            with self.assertRaises(ValueError):
                await parent.run(DesignTask('requirement', 'product_design', content, thread_id))
        agent.ainvoke.assert_not_awaited()
        self.assertIn('goals', await parent.run(DesignTask('requirement', 'product_design', '正文', 'req:1:product')))
        self.assertEqual(agent.ainvoke.call_args.kwargs['config']['configurable']['thread_id'], 'req:1:product')
