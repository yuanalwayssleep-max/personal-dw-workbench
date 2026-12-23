"""保留智能问答任务服务、PostgreSQL、Runner 和事件解析测试，Docker 使用测试替身。"""
import asyncio
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

import psycopg
from psycopg.conninfo import make_conninfo

from fastapi import HTTPException
from app.core.logging import request_id
from pydantic import SecretStr

from app.modules.agent_tasks import service
from app.agents.code_development_agent.chat_node import code_node
from app.agents.orchestrator_agent import build_orchestrator, conversation
from app.core.deployment import initialize_agent_tasks
from types import SimpleNamespace
from app.core.config import ProjectCommands
from app.infrastructure.docker.client import CommandResult, SandboxError
from app.core.config import settings
from app.modules.agent_tasks.schemas import TaskRequest

SECRET = "only-in-process-test-key"
BODY = {"requirement": "补齐解析器测试", "repo_url": "https://example.com/org/repo"}


class ProjectBindingTest(IsolatedAsyncioTestCase):
    async def test_unbound_project_cannot_fall_back_to_local(self):
        """离线检查正式项目入口未绑定时拒绝执行，不能据此判定远端可用。"""
        manager = service.AgentTaskService(service.settings.psycopg_database_url.get_secret_value())
        request = TaskRequest(project_id='unbound', repo_url='https://example.com/test', requirement='test')
        with patch.object(service, 'SessionLocal') as sessions, patch.object(service, 'resolve'), \
                patch('app.infrastructure.docker.client.connect') as connect:
            sessions.return_value.__enter__.return_value.get.return_value.status = 'active'
            with self.assertRaises(service.HTTPException) as error:
                await manager._box(uuid4().hex, '17', payload=request)
            self.assertEqual(error.exception.status_code, 409)
            connect.assert_not_called()


class AgentTaskTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.identity = "17"

        uri = settings.psycopg_database_url.get_secret_value()
        schema = 'test_agent_tasks_' + uuid4().hex
        admin = self.enterContext(psycopg.connect(uri, autocommit=True))
        admin.execute(f'CREATE SCHEMA {schema}')
        self.addCleanup(admin.execute, f'DROP SCHEMA {schema} CASCADE')
        self.uri = make_conninfo(uri, options=f'-c search_path={schema}')
        self.factory = self.enterContext(patch.object(service, "ProjectBox", autospec=True))
        self.enterContext(patch.object(settings, "deepseek_api_key", SecretStr(SECRET)))
        self.diff = b"diff --git a/test.py b/test.py\n+ok\n"
        self.box = self.factory.return_value
        self.box.exists.return_value = True
        self.box.exec.side_effect = self.execute
        self.enterContext(patch('app.agents.orchestrator_agent.dispatch._develop', self.develop))
        self.checkout = self.enterContext(patch('app.modules.agent_tasks.runner.checkout', return_value='a' * 40))
        self.box.binding = SimpleNamespace(identity='remote/instance/dev', commands=ProjectCommands(repo_id=7),
                                           target=SimpleNamespace(image_id='c'*64))
        self.box.container_id = 'a'*64
        self.box.root = '/tmp/test'
        self.db = self.enterContext(patch.object(service, 'SessionLocal')).return_value.__enter__.return_value
        self.db.get.side_effect = lambda model, key: (
            SimpleNamespace(status='active') if model is service.AuthUser else
            SimpleNamespace(repo_url=BODY['repo_url'], default_branch='main', access_token=None))
        self.db.scalar.return_value = 7
        self.db.scalars.return_value = ['project']
        self.db.info = {}
        self.enterContext(patch.object(settings, 'code_agent_projects', {'project': self.box.binding.commands}))
        self.access = self.enterContext(patch.object(service, 'resolve'))
        self.enterContext(patch.object(service, 'project_sandbox', return_value=self.box.binding))
        self.release = asyncio.Event()
        self.started = asyncio.Event()
        initialize_agent_tasks(self.uri)
        await self.start()
        self.addAsyncCleanup(self.shutdown)

    async def start(self):
        self.manager = service.AgentTaskService(self.uri)
        await self.manager.start()

    async def shutdown(self):
        await self.manager.close()

    async def develop(self, box, model, requirement, clean, record, *, journal=None):
        self.journal = journal
        await record("replace", "test.py", 3, getattr(self, "output", "err " + SECRET))
        self.started.set()
        await self.release.wait()
        await record("replace", "test.py", 0, "完成")
        return "完成", True

    async def execute(self, argv, *, env=None, **kwargs):
        if "rev-parse" in argv:
            return CommandResult(0, "a" * 40 + "\nmain\n", "")
        elif "--raw" in argv:
            kwargs["on_bytes"](b":100644 100644 abc 000 M\0test.py\0\0" + self.diff)
        return CommandResult(0, "", "")

    async def create(self, **updates):
        result = await self.manager.create(self.identity, TaskRequest(**(BODY | updates)))
        self.assertEqual(result["status"], "running")
        return result["task_id"]

    async def detail(self, task_id, *, wait=True):
        async with asyncio.timeout(3):
            while True:
                result = await self.manager.get(self.identity, task_id)
                if not wait or result["status"] != "running":
                    return result
                await asyncio.sleep(0.02)

    async def denied(self, operation, status=409):
        with self.assertRaises(HTTPException) as error:
            await operation
        self.assertEqual(error.exception.status_code, status)

    async def test_detached_task_logs_keep_the_submitting_request_id(self):
        with self.assertLogs('uvicorn.error.workbench', 'INFO') as logs:
            token = request_id.set('chat-request')
            try:
                task_id = await self.create(requirement='检查输入 ' + SECRET)
            finally:
                request_id.reset(token)
            await asyncio.wait_for(self.started.wait(), 2)
            self.release.set()
            await self.detail(task_id)
        records = [r for r in logs.records if 'component=agent ' in r.getMessage()]
        self.assertEqual([r.request_id for r in records], ['chat-request'] * 2)
        self.assertIn(f'task_id={task_id} run_id=1 node=code status=success', records[-1].getMessage())
        self.assertNotIn(SECRET, str(logs.output))

    async def test_chat_only_command_contract(self):
        agent = build_orchestrator(Mock(), Mock(), extra_nodes=[code_node(self.manager.command)])

        async def send(content, user_id="17"):
            state = {"conversation_id": 1, "history": [], "user_id": user_id, "question": "/code_agent " + content}
            return json.loads((await conversation(agent, state))["answer"])
        for field in ("llm", "repo_id", "idempotency_key"):
            with self.assertRaises(ValueError):
                await send(json.dumps(BODY | {field: SECRET}))
        tid = (await send(json.dumps(BODY)))["task_id"]
        await asyncio.wait_for(self.started.wait(), 2)
        for action in ("get", "cancel"):
            denied = await send(f"{action} {tid}", "other")
            self.assertEqual(denied, {"error": "任务不存在或无权查看", "status_code": 404})
        summary = await send("get " + tid)
        self.assertEqual(summary["status"], "running")
        self.assertGreater(summary["step_count"], 0)
        self.assertEqual(set(summary), {"task_id", "status", "summary", "test_result", "deploy_result",
                                        "changed_files", "step_count"})
        self.assertEqual((await send("cancel " + tid))["status"], "cancelled")
        self.assertEqual((await send("get " + tid))["changed_files"], ["test.py"])

    async def test_running_success_and_owner_scope(self):
        from langgraph.checkpoint.memory import InMemorySaver
        self.manager.orchestrator = service.Orchestrator(checkpointer=InMemorySaver())
        task_id = await self.create(requirement="检查输入 " + SECRET)
        self.assertEqual(UUID(task_id).version, 4)
        await asyncio.wait_for(self.started.wait(), 1)
        self.assertEqual(self.journal.config["configurable"]["thread_id"], f"code:task:{task_id}:1")
        row = self.manager.store.db.execute("SELECT * FROM t_agent_task").fetchone()
        self.assertEqual(row["created_by"], self.identity)
        self.assertEqual(row["updated_by"], "system")
        self.assertEqual(row["timeout_seconds"], 1800)
        self.assertEqual(row["sandbox_config"]["llm"], {"model": settings.deepseek_model})
        current = await self.detail(task_id, wait=False)
        self.assertIsNone(current["finished_at"])
        self.assertEqual(current["summary"], "replace test.py")
        self.assertEqual(current["steps"][0]["exit_code"], 3)
        self.identity = "18"
        await self.denied(self.manager.get(self.identity, task_id), 404)
        await self.denied(self.manager.cancel(self.identity, task_id), 404)
        await self.denied(self.create(task_id=task_id), 404)
        self.identity = "17"
        self.release.set()
        final = await self.detail(task_id)
        self.assertEqual(final["status"], "success")
        self.assertEqual([s["status"] for s in final["steps"]], ["failed", "success", "success", "success"])
        self.assertEqual(final["test_result"]["status"], "passed")
        self.assertEqual(final["changed_files"][0]["file_path"], "test.py")
        self.assertIsNone(final["codex_version"])
        self.assertNotIn(SECRET, str(final))
        for table in ('t_agent_task', 't_agent_task_run', 't_agent_task_step', 't_agent_task_file_change'):
            self.assertNotIn(SECRET, str(self.manager.store.db.execute(f"SELECT * FROM {table}").fetchall()))
        self.box.destroy.assert_awaited_once()
        await self.denied(self.create(task_id=task_id))

    async def test_concurrent_resume_only_one_reuses_workspace_and_continues_sequence(self):
        self.release.set()
        keep = {"keep_alive": True}
        tid = await self.create(sandbox=keep)
        first = await self.detail(tid)
        workspace_id = self.factory.call_args.args[1]
        body = BODY | {"task_id": tid, "sandbox": keep}
        wrong = body | {"project_id": "another"}
        await self.denied(self.create(**wrong))
        self.box.exists.return_value = False
        await self.denied(self.create(**body))
        self.assertEqual(await self.detail(tid), first | {"workspace_status": "released", "can_resume": False})
        self.box.exists.return_value = True
        self.release.clear()
        responses = await asyncio.gather(self.create(**body), self.create(**body), return_exceptions=True)
        self.assertIn(tid, responses)
        self.assertEqual([r.status_code for r in responses if isinstance(r, HTTPException)], [409])
        self.release.set()
        second = await self.detail(tid)
        self.assertEqual(self.factory.call_args.args[1], workspace_id)
        self.assertEqual([s["seq"] for s in second["steps"]], [1, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual(len(second["changed_files"]), 1)
        self.checkout.assert_awaited_once()
        self.box.create.assert_awaited_once()
        self.box.destroy.assert_not_awaited()

    async def test_cancel_and_timeout_stop_before_returning_partial_results(self):
        for status in ("cancelled", "timeout"):
            self.started.clear()
            tid = await self.create(timeout_seconds=1 if status == "timeout" else 30)
            await asyncio.wait_for(self.started.wait(), 1)
            if status == "cancelled":
                response = await self.manager.cancel(self.identity, tid)
                self.assertEqual(response, {"task_id": tid, "status": "cancelled"})
            final = await self.detail(tid)
            self.assertEqual(final["status"], status)
            self.assertIsNotNone(final["finished_at"])
            self.assertIn("replace test.py", final["summary"])
            self.assertEqual(len(final["steps"]), 1)
            self.assertIn("+ok", final["changed_files"][0]["diff"])
            await self.denied(self.manager.cancel(self.identity, tid))
            self.assertEqual(final, await self.detail(tid))
        self.assertEqual(self.box.interrupt.await_count, 2)
        self.assertEqual(self.box.destroy.await_count, 2)

    async def test_cancel_before_worker_starts(self):
        created = await self.manager.create("17", TaskRequest(**BODY))
        await self.manager.cancel("17", created["task_id"])
        final = await self.detail(created["task_id"])
        self.assertEqual(final["status"], "cancelled")
        self.box.create.assert_not_awaited()
        self.box.exec.assert_not_awaited()
        self.box.interrupt.assert_not_awaited()
        self.box.destroy.assert_not_awaited()

    async def test_failed_snapshot_transaction_keeps_previous_diff(self):
        self.release.set()
        tid = await self.create(sandbox={"keep_alive": True})
        original = await self.detail(tid)
        self.manager.store.db.execute("""
            ALTER TABLE t_agent_task_file_change ADD CONSTRAINT reject_snapshot CHECK (run_id < 2)
        """)
        await self.create(task_id=tid)
        final = await self.detail(tid)
        self.assertEqual(final["status"], "failed")
        self.assertIn("结果保存失败", final["summary"])
        self.assertEqual(final["changed_files"], original["changed_files"])
        self.assertEqual(final["snapshot_run_id"], 1)
        self.assertFalse(final["patch_available"])
        self.assertEqual(len(final["steps"]), 8)

    async def test_enqueue_failure_settles_without_starting_container(self):
        self.box.close.side_effect = RuntimeError(SECRET)
        with patch.object(service.asyncio, 'create_task', side_effect=RuntimeError(SECRET)):
            await self.denied(self.create(task_id='enqueue'), 503)
        self.assertFalse(self.manager._runs)
        result = await self.detail('enqueue', wait=False)
        self.assertEqual(result['status'], 'failed')
        self.assertNotIn(SECRET, result['summary'])
        self.assertFalse(result['can_resume'])
        self.box.close.assert_awaited_once()
        self.box.create.assert_not_awaited()
        self.box.destroy.assert_not_awaited()

    async def test_failed_resume_keeps_workspace_and_ignores_late_finish(self):
        self.release.set()
        tid = await self.create(sandbox={'keep_alive': True})
        first = await self.detail(tid)
        with patch.object(service.asyncio, 'create_task', side_effect=RuntimeError(SECRET)):
            await self.denied(self.create(task_id=tid), 503)
        failed = await self.detail(tid, wait=False)
        self.assertEqual([r['status'] for r in failed['runs']], ['success', 'failed'])
        self.assertEqual(failed['changed_files'], first['changed_files'])
        self.assertTrue(failed['can_resume'])
        self.box.destroy.assert_not_awaited()
        self.release.clear()
        await self.create(task_id=tid)
        self.manager.store.finish(tid, 2, service.failure('迟到结果'), False, True)
        self.assertEqual(self.manager.store.lookup(tid)['status'], 'running')
        self.release.set()
        final = await self.detail(tid)
        self.manager.store.finish(tid, 3, service.failure('重复结算'), False, True)
        self.assertEqual(final['status'], 'success')
        self.assertEqual(await self.detail(tid), final)

    async def test_cleanup_pending_retries_once_per_start_until_released(self):
        self.release.set()
        kept = await self.create(sandbox={'keep_alive': True})
        await self.detail(kept)
        self.box.destroy.side_effect = SandboxError('Docker 不可用')
        tid = await self.create()
        failed = await self.detail(tid)
        for count, pending in ((2, 1), (3, 0), (3, 0)):
            if not pending:
                self.box.destroy.side_effect = None
            await self.manager.close()
            await self.start()
            self.assertEqual(self.box.destroy.await_count, count)
            self.assertEqual(self.manager.store.lookup(tid)['cleanup_pending'], pending)
            result = await self.detail(tid)
            self.assertEqual(result['summary'].count('释放失败'), 1)
            self.assertEqual(result['workspace_status'], 'retained' if pending else 'released')
            self.assertEqual(result['changed_files'], failed['changed_files'])
            self.assertTrue((await self.detail(kept))['can_resume'])

    async def test_recovery_never_switches_an_unknown_project_workspace_to_local(self):
        self.release.set()
        tid = await self.create(sandbox={'keep_alive': True})
        await self.detail(tid)
        self.factory.reset_mock()
        for project, binding in ((None, 'previous'), ('project', None), ('project', 'previous')):
            db = self.manager.store.db
            with db.transaction():
                db.execute("""UPDATE t_agent_task SET status='running',project_id=%s,sandbox_config=%s
                              WHERE task_id=%s""", (project, json.dumps({'binding': binding}), tid))
            await self.manager.close()
            await self.start()
            row = self.manager.store.lookup(tid)
            self.assertEqual((row['status'], row['cleanup_pending'], row['reusable']), ('failed', 1, 0))
            self.factory.assert_not_called()
            self.box.destroy.assert_not_awaited()

    async def test_startup_preserves_snapshots_and_closes_orphan_workspace(self):
        self.release.set()
        tid = await self.create(sandbox={"keep_alive": True})
        final = await self.detail(tid)
        db = self.manager.store.db
        with db.transaction():
            db.execute("UPDATE t_agent_task SET status='running', finished_at=NULL")
        await self.manager.close()
        await self.start()
        recovered = await self.detail(tid)
        self.assertEqual(recovered["status"], "failed")
        self.assertIn("服务重启", recovered["summary"])
        self.assertEqual(recovered["steps"], final["steps"])
        self.assertEqual(recovered["changed_files"], final["changed_files"])
        self.box.destroy.assert_awaited_once()

    async def test_prepare_failure_and_cleanup_failure_converge(self):
        self.box.create.side_effect = SandboxError("Docker 不可用")
        self.box.destroy.side_effect = SandboxError("Docker 不可用")
        final = await self.detail(await self.create())
        self.assertEqual(final["status"], "failed")
        self.assertIn("工作区创建失败", final["summary"])
        self.assertIn("释放失败", final["summary"])
        self.assertEqual(final["workspace_status"], "retained")
        self.assertFalse(final["can_resume"])
        self.assertEqual(final["steps"], [])
        self.box.exec.assert_not_awaited()

    async def test_binding_required_and_no_client_image(self):
        with patch.object(settings, 'code_agent_projects', {}):
            await self.denied(self.create())
        with patch.dict(settings.code_agent_projects, other=self.box.binding.commands):
            self.db.scalars.return_value = ['project', 'other']
            await self.denied(self.create())
        await self.denied(self.create(project_id='project', repo_url='https://example.com/other'))
        await self.denied(self.create(branch='other'))
        with self.assertRaises(ValueError):
            TaskRequest(**BODY, sandbox={'image': 'custom'})
        self.access.return_value.allows.return_value = False
        await self.denied(self.create(), 403)
        self.factory.assert_not_called()

    async def test_project_container_identity_is_persisted(self):
        self.release.set()
        tid = await self.create(project_id='project', sandbox={'keep_alive': True})
        await self.detail(tid)
        row = self.manager.store.lookup(tid)
        self.assertEqual((row['project_id'], row['repo_id'], row['branch']), ('project', 7, 'main'))
        self.assertEqual(row['sandbox_config']['container_id'], 'a'*64)
        self.assertEqual(self.factory.call_args.kwargs['container_id'], 'a'*64)
        self.assertEqual(self.db.info['actor_id'], '17')
        self.box.pin_container.assert_awaited_once()

    async def test_repeated_upgrade_preserves_task_and_exclusive_lock(self):
        self.release.set()
        tid = await self.create()
        first = await self.detail(tid)
        await self.manager.close()
        initialize_agent_tasks(self.uri)
        await self.start()
        self.assertEqual(first, await self.detail(tid))
        with self.assertRaisesRegex(RuntimeError, '已运行'):
            service.TaskStore(self.uri)
