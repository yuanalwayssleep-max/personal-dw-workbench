"""REQ-000027 真实临时 Git、工作台、容器命令和文件工具，模拟 SSH 和模型。"""
import asyncio
from contextlib import contextmanager, asynccontextmanager
import shlex
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from fastapi import Request
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
import psycopg
from sqlalchemy.exc import SQLAlchemyError

from app.core.deployment import initialize_workbench
from tests.workbench_postgres import isolated_schema
from app.agents.orchestrator_agent.dispatch import Orchestrator
from app.core.database import get_db
from app.core.config import ProjectCommands
from app.modules.workbench.flow_context import resolve_context
from app.infrastructure.docker.project_workspace import ProjectBox, ProjectSandbox, Target
from app.modules.sandbox.project_workspace import project_sandbox
from app.modules.workbench.schemas import DevelopmentRun
from fastapi import HTTPException
from app.main import create_app
from app.modules.code_repository.models import CodeRepo
from app.modules.project.models import WorkspaceProject
from app.modules.server.models import ExecutionServer
from app.modules.auth.router import require_user
from app.modules.workbench.schemas import DevelopmentCreate, DevelopmentServerUpdate
from app.infrastructure.git.client import git_credentials
from app.modules.workbench.service import DevelopmentWorkbench

ROOT = '/api/v1/dev-flow/task'
PREPARE, CODE, CHECK = 'DEV_PREPARE', 'CODING', 'SELF_CHECK'


class DevFlowTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        origin = base / 'origin'
        origin.mkdir()
        (origin / 'old.txt').write_text('旧版\n')
        for args in (['init', '-b', 'main'], ['add', '.'], ['-c', 'user.name=test', '-c',
                     'user.email=test@example.invalid', 'commit', '-m', 'base']):
            subprocess.run(['git', *args], cwd=origin, check=True, capture_output=True)
        self.repo = SimpleNamespace(id=7, repo_url='https://example.invalid/repo', default_branch='main', access_token=None)
        self.base = base
        self.item = SimpleNamespace(container_name='python', container_id='b'*64,
                                    image_id='c'*64, status='RUNNING')
        key = Fernet.generate_key()
        self.project = SimpleNamespace(id='p1', company_id=9)
        self.server = SimpleNamespace(id=1, name='B', status=1, account='tester', host='example.invalid', port=22,
                                      credential=Fernet(key).encrypt(b'server-secret').decode())
        self.mode = base / 'mode'
        self.mode.write_text('ok')
        self.marker = base / 'deployed'
        self.commands = ProjectCommands(
            unit=[sys.executable, '-c', f"from pathlib import Path; assert Path('new.txt').is_file(); "
                  f"assert Path({str(self.mode)!r}).read_text() != 'fail'"],
            regression=[sys.executable, '-c', "from pathlib import Path; assert Path('old.txt').read_text()=='修改'"],
            deploy=[sys.executable, '-c', f"from pathlib import Path; Path({str(self.marker)!r}).touch()"],
            health=[sys.executable, '-c', f"from pathlib import Path; assert Path({str(self.marker)!r}).is_file()"],
            target='test', repo_id=7)
        self.config = SimpleNamespace(workbench_schema=isolated_schema(self), development_root=base / 'work',
                                      development_timeout_seconds=30, code_agent_projects={'p1': self.commands},
                                      code_dev_encryption_key=SecretStr(key.decode()), github_access_token=None,
                                      deepseek_api_key=SecretStr('model-secret'), deepseek_thinking='disabled',
                                      deepseek_base_url='https://model.invalid', deepseek_model='test',
                                      code_agent_max_steps=8)

        @contextmanager
        def local_git(token):
            with git_credentials(token) as env:
                yield env | dict(GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='url.' + origin.as_uri() + '.insteadOf',
                                 GIT_CONFIG_VALUE_0=self.repo.repo_url, GIT_ALLOW_PROTOCOL='file')

        self.enterContext(patch('app.infrastructure.git.sandbox.git_credentials', local_git))
        self.enterContext(patch('app.modules.workbench.flow_context.project_sandbox', side_effect=self.binding))
        self.enterContext(patch('app.infrastructure.docker.project_workspace.inspect_container',
                                side_effect=self.inspect))
        self.enterContext(patch('app.infrastructure.docker.project_workspace.docker.connect', self.connect))
        self.next_action = self.enterContext(patch('app.agents.code_development_agent.agent.CodeModel.next',
                                                   side_effect=self.model))
        self.app = create_app()
        self.user = 'alice'

        def login(request: Request):
            request.state.user_id = self.user

        self.app.dependency_overrides[require_user] = login
        self.read_prompts = Mock(return_value=[])
        self.app.dependency_overrides[get_db] = lambda: SimpleNamespace(
            execute=self.read_prompts,
            get=lambda model, key: {CodeRepo: self.repo, ExecutionServer: self.server, WorkspaceProject: self.project}[model],
            scalars=lambda _: [1])
        initialize_workbench(self.config.workbench_schema)
        self.tasks = self.app.state.development = DevelopmentWorkbench(self.config, orchestrator=Orchestrator())
        self.addAsyncCleanup(self.tasks.close)
        body = DevelopmentCreate(name='测试', repo_id=7, project_id='p1', dev_server_id=1, requirement='需求 model-secret',
                                 deployment_target='test', deployment_instructions='仅测试')
        self.key = self.tasks.create(self.user, body, self.repo, dev_server_name='dev')['id']
        task = self.tasks._get(self.user, self.key)
        task.update(current_stage='development')
        task['stages'][0]['status'] = 'completed'
        for step in task['stages'][0]['steps']:
            step.update(status='completed', attempts=[dict(number=1, status='completed',
                        document_markdown='方案-' + step['code'])])
        self.tasks._save(task)
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url='http://test')
        self.addAsyncCleanup(self.client.aclose)

    async def model(self, messages):
        self.assertIn('方案-technical', messages[0]['content'])
        self.assertNotIn('model-secret', str(messages))
        actions = [dict(action='list'), dict(action='read', path='old.txt'),
                   dict(action='write', path='new.txt', text='新文件'),
                   dict(action='write', path='old.txt', text='修改'),
                   dict(action='finish', summary='完成 model-secret')]
        if self.mode.read_text() == 'exit':
            actions[-1] = dict(action='shell', text='exit 0')
        return json.dumps(actions[len(messages)//2])

    def binding(self, db, project_id, config):
        target = Target(self.item.image_id, self.item.container_name, 'sandbox_88_abcdef12', 'd'*64)
        return ProjectSandbox(88, self.server, target, config.code_agent_projects[project_id])

    async def inspect(self, ssh, ref, template):
        self.assertEqual(ref, self.item.container_id)
        self.assertIn('com.docker.compose.project', template)
        self.assertIn('com.docker.compose.service', template)
        return [ref, 'sha256:' + self.item.image_id, 'sandbox_88_abcdef12', self.item.container_name,
                'false', '', 'running']

    @asynccontextmanager
    async def connect(self, server):
        self.assertEqual(server.name, 'B')
        yield SimpleNamespace(run=self.remote)

    async def remote(self, command, *, input=None, encoding=None, check, errors=None):
        args = shlex.split(command)
        if args[:2] == ['sh', '-c']:
            self.assertIn('project=sandbox_88_abcdef12', args[2])
            self.assertIn('expected=' + 'd'*64, args[2])
            self.assertIn('compose ps --status running -q python', args[2])
            return SimpleNamespace(exit_status=0, stdout=self.item.container_id + '\n')
        self.assertEqual(args[:4], ['docker', 'exec', '-i', '--user'])
        self.assertNotEqual(args[4], '0:0')
        self.assertEqual(args[5:11], ['--workdir', '/tmp', self.item.container_id, 'python3', '-I', '-c'])
        self.assertNotIn(b'model-secret', input)
        self.assertNotIn(b'server-secret', input)
        root = self.base / Path(args[-3]).name
        self.remote_repo = root / 'repo'
        result = await asyncio.to_thread(subprocess.run, [sys.executable, '-I', '-c', args[-4], str(root), *args[-2:]],
                                         input=input, capture_output=True, timeout=20)
        return SimpleNamespace(exit_status=result.returncode, stdout=result.stdout, stderr=result.stderr)

    async def test_project_task_patch_and_scoped_release(self):
        from app.modules.agent_tasks.runner import Runner
        from app.modules.agent_tasks.schemas import TaskRequest
        from unittest.mock import AsyncMock
        binding = self.binding(self.app.dependency_overrides[get_db](), 'p1', self.config)
        first = ProjectBox(binding, '1'*32)
        second = ProjectBox(binding, '2'*32)
        await first.pin_container()
        self.assertEqual(first.container_id, self.item.container_id)
        await first.create()
        await second.create()
        request = TaskRequest(repo_url=self.repo.repo_url, branch='main', requirement='方案-technical')
        runner = Runner(first, request, AsyncMock())
        result = await runner.run(False, orchestrator=self.tasks.orchestrator)
        self.assertEqual(result['status'], 'success', result)
        self.assertEqual(result['deploy_result']['status'], 'skipped')
        self.assertFalse(self.marker.exists())
        self.assertEqual(len(await runner.changes()), 2)
        self.assertIn(b'diff --git', runner.patch)
        await first.destroy()
        self.assertFalse(await first.exists())
        self.assertTrue(await second.exists())

    async def test_sandbox_test_failure_reaches_agent_for_repair(self):
        await self.execute(PREPARE)
        actions = [
            dict(action="write", path="old.txt", text="修改"),
            dict(action="run_tests"),
            dict(action="write", path="new.txt", text="修复"),
            dict(action="run_tests"),
            dict(action="finish", summary="修复完成"),
        ]
        async def respond(messages):
            step = len(messages) // 2
            if step == 2:
                self.assertIn("AssertionError", messages[-1]["content"])
            if step == 4:
                self.assertIn("工具退出码 0", messages[-1]["content"])
            return json.dumps(actions[step])
        self.next_action.side_effect = respond
        await self.execute(CODE)
        self.assertEqual(self.next_action.await_count, 5)
        await self.execute(CHECK)
        self.assertFalse(self.marker.exists())

    async def test_container_replacement_rejects_coding_before_model(self):
        await self.execute(PREPARE)
        self.item.container_id = 'f' * 64
        result = await self.execute(CODE, 'FAILED')
        self.assertIn('容器已更换', result['failReason'])
        self.next_action.assert_not_called()

    async def test_wrong_server_or_repo_never_starts_workspace(self):
        with patch('app.infrastructure.docker.project_workspace.docker.connect') as connect:
            for server_id, repo_id in [(2, 7), (1, 9)]:
                self.server.id = server_id
                self.config.code_agent_projects['p1'] = self.commands.model_copy(update={'repo_id': repo_id})
                response = await self.trigger(PREPARE)
                self.assertEqual(response.status_code, 409)
                status = await self.get('status', reqId=self.key)
                self.assertFalse(status[PREPARE]['canTrigger'])
                self.assertEqual(status[PREPARE]['disabledReason'], response.json()['detail']['message'])
            connect.assert_not_called()

    async def test_project_execution_unavailable_without_provider(self):
        with patch('app.modules.workbench.flow_context.project_sandbox', project_sandbox):
            status = await self.get('status', reqId=self.key)
            response = await self.trigger(PREPARE)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['detail']['code'], 'SANDBOX_UNAVAILABLE')
        for item in status.values():
            self.assertFalse(item['canTrigger'])
            self.assertEqual(item['disabledReason'], response.json()['detail']['message'])
        self.assertEqual(self.tasks.db.execute('SELECT count(*) FROM t_dev_flow_run').fetchone()[0], 0)

    async def trigger(self, kind):
        return await self.client.post(ROOT + '/trigger', json=dict(reqId=self.key, taskType=kind))

    async def get(self, action, **params):
        result = await self.client.get(ROOT + '/' + action, params=params)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()['data']

    async def execute(self, kind, state='SUCCESS'):
        response = await self.trigger(kind)
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()['data']
        self.assertEqual(data['status'], 'RUNNING')
        if self.key in self.tasks.jobs:
            await self.tasks.jobs[self.key]
        latest = await self.get('latest', reqId=self.key, taskType=kind)
        self.assertEqual(latest['taskId'], data['taskId'])
        self.assertEqual(latest['status'], state, latest)
        return latest

    async def test_coding_uses_task_override_without_global_lookup(self):
        task = self.tasks._get(self.user, self.key)
        task['prompt_templates'] = {'development': '任务级编码要求'}
        self.tasks._save(task)
        self.read_prompts.side_effect = SQLAlchemyError('private detail')
        await self.execute(PREPARE)
        await self.execute(CODE)
        self.assertTrue(self.next_action.await_args.args[0][0]['content'].startswith('任务级编码要求\n'))
        self.read_prompts.assert_not_called()

    async def test_coding_lookup_failure_does_not_create_execution(self):
        await self.execute(PREPARE)
        self.read_prompts.side_effect = SQLAlchemyError('private detail')
        response = await self.trigger(CODE)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private detail', response.text)
        self.assertIsNone((await self.get('status', reqId=self.key))[CODE]['taskId'])
        self.assertNotIn(self.key, self.tasks.jobs)

    async def test_trigger_rechecks_revision_before_inserting_flow(self):
        stale = self.tasks.snapshot(self.user, self.key)
        current = self.tasks._get(self.user, self.key)
        current['requirement'] = '并发更新'
        self.tasks._save(current)
        with patch.object(self.tasks, 'snapshot', return_value=stale):
            response = await self.trigger(PREPARE)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['detail']['code'], 'TASK_CHANGED')
        self.assertEqual(self.tasks.get(self.user, self.key)['requirement'], '并发更新')
        self.assertEqual(self.tasks.db.execute('SELECT count(*) FROM t_dev_flow_run').fetchone()[0], 0)
        self.assertNotIn(self.key, self.tasks.jobs)

    async def test_executor_init_failure_rolls_back_before_retry(self):
        before = self.tasks.get(self.user, self.key)
        with patch.object(self.tasks.dev_flow, 'executor_factory', side_effect=RuntimeError('secret-marker')):
            response = await self.trigger(PREPARE)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['detail']['code'], 'START_FAILED')
        self.assertNotIn('secret-marker', response.text)
        self.assertEqual(self.tasks.get(self.user, self.key), before)
        self.assertEqual(self.tasks.db.execute('SELECT count(*) FROM t_dev_flow_run').fetchone()[0], 0)
        self.assertNotIn(self.key, self.tasks.jobs)
        self.assertNotIn(self.key, self.tasks.dev_flow.active)
        await self.execute(PREPARE)

    async def test_diff_and_summary_rollback_together(self):
        from app.modules.workbench.development_flow import encode

        def fail_summary(value):
            if isinstance(value, list) and value and 'path' in value[0]:
                raise psycopg.DataError('模拟文件摘要保存失败')
            return encode(value)

        await self.execute(PREPARE)
        with patch('app.modules.workbench.development_flow.encode', side_effect=fail_summary):
            failed = await self.execute(CODE, 'FAILED')
        self.assertEqual(failed['failReason'], '保存开发任务进度失败')
        self.assertIsNone(failed['diffSummary'])
        self.assertEqual((await self.get('diff', taskId=failed['taskId']))['diffText'], '')
        self.assertTrue((await self.get('log', taskId=failed['taskId']))['eof'])

    async def test_manual_sequence_diff_no_changes_delivery_and_rerun(self):
        from langgraph.checkpoint.memory import InMemorySaver
        self.tasks.orchestrator = Orchestrator(checkpointer=InMemorySaver())
        initial = await self.get('status', reqId=self.key)
        self.assertTrue(initial[PREPARE]['canTrigger'])
        self.assertFalse(initial[CODE]['canTrigger'])
        for kind, msg in ((CODE, '请先完成沙箱准备'), (CHECK, '请先完成代码开发')):
            self.assertEqual((await self.trigger(kind)).json()['detail']['message'], msg)
        self.assertEqual(self.tasks.db.execute('SELECT count(*) FROM t_dev_flow_run').fetchone()[0], 0)
        prep = await self.execute(PREPARE)
        self.assertEqual([s['status'] for s in prep['steps']], ['SUCCESS'] * 4)
        self.assertEqual(prep['configInfo']['branch'], 'main')
        self.assertTrue(prep['commitId'])
        self.assertEqual((await self.get('status', reqId=self.key))[CODE]['taskId'], None)
        self.read_prompts.return_value = [('CODING', '全局编码要求')]
        coding = await self.execute(CODE)
        thread = f"code:workbench:{self.key}:{coding['taskId']}"
        records = list(self.tasks.orchestrator.checkpointer.list({"configurable": {"thread_id": thread}}))
        messages = [m for row in reversed(records) for m in row.checkpoint["channel_values"]["messages"]]
        self.assertEqual([m.type for m in messages[:4]], ["system", "human", "ai", "tool"])
        self.assertTrue(messages[1].content.startswith("全局编码要求\n"))
        self.assertIn("finish", messages[-1].content)
        self.assertNotIn('model-secret', str(messages))
        self.assertEqual([f['path'] for f in coding['diffSummary']], ['new.txt', 'old.txt'])
        self.assertEqual(coding['diffSummary'][1]['deletions'], 1)
        diff = await self.get('diff', taskId=coding['taskId'])
        self.assertIn('+修改', diff['diffText'])
        self.assertFalse(diff['truncated'])
        self.assertFalse((self.tasks.root / self.key / 'repo').exists())
        for record in (prep, coding):
            log = await self.get('log', taskId=record['taskId'], offset=0)
            self.assertNotIn('model-secret', log['logText'])
        self.mode.write_text('fail')
        failure = await self.execute(CHECK, 'FAILED')
        self.assertEqual(failure['selfCheck']['failedItems'], ['单元测试'])
        self.assertIn('退出码 1', failure['failReason'])
        self.mode.write_text('ok')
        check = await self.execute(CHECK)
        self.assertEqual(check['selfCheck']['coverage'], ['单元测试'])
        self.assertEqual(self.tasks.get(self.user, self.key)['current_stage'], 'testing')
        again = await self.execute(CODE)
        self.assertTrue(again['noChanges'])
        self.assertEqual(again['diffSummary'], [])
        self.assertNotEqual(coding['taskId'], again['taskId'])
        status = await self.get('status', reqId=self.key)
        self.assertIsNone(status[CHECK]['taskId'])
        self.assertEqual(self.tasks.get(self.user, self.key)['current_stage'], 'development')
        await self.execute(PREPARE)
        self.assertIsNone((await self.get('status', reqId=self.key))[CODE]['taskId'])

    async def test_flow_polling_reads_only_the_owned_summary_off_loop(self):
        queries = []
        execute = psycopg.Connection.execute

        def record(db, sql, *args, **kwargs):
            if 't_dev_' in str(sql):
                queries.append((threading.get_ident(), db, str(sql)))
            return execute(db, sql, *args, **kwargs)

        with patch.object(psycopg.Connection, 'execute', record):
            status = await self.get('status', reqId=self.key)
            self.assertTrue(status[PREPARE]['canTrigger'])
            self.assertEqual(len(queries), 1)
            latest = await self.get('latest', reqId=self.key, taskType=CODE)
            self.assertEqual(latest['status'], 'PENDING')
            self.assertEqual(len(queries), 2)
            self.user = 'other'
            for path in ('/status', '/latest'):
                result = await self.client.get(ROOT + path, params=dict(reqId=self.key, taskType=CODE))
                self.assertEqual(result.status_code, 404)
        for thread, connection, sql in queries:
            self.assertNotEqual(thread, threading.get_ident())
            self.assertIsNot(connection, self.tasks.db)
            self.assertNotIn('t_dev_task_node_log', sql)
            self.assertNotIn('status,payload FROM', sql)

    async def test_flow_status_checks_latest_technical_version_and_blank_documents(self):
        task = self.tasks._get(self.user, self.key)
        technical = task['stages'][0]['steps'][1]
        technical['attempts'].append(dict(number=2, status='completed', document_markdown=' \n\t　'))
        self.tasks._save(task)
        status = await self.get('status', reqId=self.key)
        self.assertEqual(status[PREPARE]['disabledReason'], '需先关联技术方案与项目仓库')
        technical['attempts'][-1]['document_markdown'] = '新版'
        task['stages'][1].update(tech_doc_id='doc-technical-1', dev_flows=[
            dict(taskType=kind, status='SUCCESS', taskId=i) for i, kind in enumerate((PREPARE, CODE, CHECK), 1)])
        self.tasks._save(task)
        status = await self.get('status', reqId=self.key)
        self.assertTrue(status[PREPARE]['canTrigger'])
        self.assertFalse(status[CODE]['canTrigger'])
        task['stages'][0]['steps'][0]['attempts'][0]['document_markdown'] = '\n'
        self.tasks._save(task)
        self.assertFalse((await self.get('status', reqId=self.key))[PREPARE]['canTrigger'])

    async def test_technical_document_alone_does_not_unlock_development(self):
        task = self.tasks._get(self.user, self.key)
        task['stages'][0]['status'] = 'pending'
        task['stages'][0]['steps'][2].update(status='pending', attempts=[])
        self.tasks._save(task)
        status = await self.get('status', reqId=self.key)
        self.assertFalse(status[PREPARE]['canTrigger'])
        response = await self.trigger(PREPARE)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['detail']['code'], 'UPSTREAM_REQUIRED')
        self.assertEqual(self.tasks.db.execute('SELECT count(*) FROM t_dev_flow_run').fetchone()[0], 0)

    async def test_missing_links_and_failed_prepare_preserve_partial_results(self):
        raw = self.tasks._get(self.user, self.key)
        raw['stages'][0]['steps'][1]['status'] = 'pending'
        self.tasks._save(raw)
        result = await self.trigger(PREPARE)
        self.assertEqual(result.json()['detail']['message'], '需先关联技术方案与项目仓库')
        status = await self.get('status', reqId=self.key)
        self.assertTrue(all(not row['canTrigger'] for row in status.values()))
        raw['stages'][0]['steps'][1]['status'] = 'completed'
        self.tasks._save(raw)
        self.repo.default_branch = 'other'
        self.assertEqual((await self.trigger(PREPARE)).status_code, 409)
        self.repo.default_branch = 'main'
        self.config.code_agent_projects['p1'] = self.commands.model_copy(update={'prepare': ['false']})
        failed = await self.execute(PREPARE, 'FAILED')
        self.assertEqual(failed['failStep'], '准备依赖')
        self.assertFalse(self.remote_repo.parent.exists())
        self.assertEqual(failed['steps'][0]['status'], 'SUCCESS')
        self.assertEqual((await self.trigger(CODE)).status_code, 409)
        self.config.code_agent_projects['p1'] = self.commands
        await self.execute(PREPARE)
        await self.execute(CODE)
        self.config.code_agent_projects['p1'] = self.commands.model_copy(update={'unit': []})
        failed = await self.execute(CHECK, 'FAILED')
        self.assertIn('未配置单元测试', failed['failReason'])
        task = self.tasks.get(self.user, self.key)
        change = DevelopmentServerUpdate(dev_server_id=9, expected_revision=task['revision'])
        self.tasks.update_server(self.user, self.key, change, 'new-server')
        self.assertIsNone((await self.get('status', reqId=self.key))[PREPARE]['taskId'])
        self.assertEqual((await self.trigger(CODE)).status_code, 409)

    async def stage(self, code, confirmed=False):
        task = self.tasks._get(self.user, self.key)
        context = resolve_context(self.app.dependency_overrides[get_db](), task, self.config, check_only=True)
        await self.tasks.run(self.user, self.key, DevelopmentRun(
            stage=code, confirm_release=confirmed, expected_revision=task['revision']), context)
        await self.tasks.jobs[self.key]
        return self.tasks._get(self.user, self.key)['stages'][2 if code == 'testing' else 3]['attempts'][-1]

    async def test_regression_release_confirmation_version_and_health(self):
        for kind in (PREPARE, CODE, CHECK):
            await self.execute(kind)
        self.config.code_agent_projects['p1'] = self.commands.model_copy(update={'regression': ['false']})
        self.assertEqual((await self.stage('testing'))['status'], 'failed')
        self.config.code_agent_projects['p1'] = self.commands
        self.assertEqual((await self.stage('testing'))['status'], 'completed')
        with self.assertRaises(HTTPException):
            await self.stage('release')
        (self.remote_repo / 'old.txt').write_text('越过测试')
        self.assertEqual((await self.stage('release', True))['status'], 'failed')
        (self.remote_repo / 'old.txt').write_text('修改')
        self.config.code_agent_projects['p1'] = self.commands.model_copy(update={'target': 'other'})
        self.assertEqual((await self.stage('release', True))['status'], 'failed')
        self.assertFalse(self.marker.exists())
        self.config.code_agent_projects['p1'] = self.commands.model_copy(update={'health': ['false']})
        self.assertEqual((await self.stage('release', True))['status'], 'failed')
        self.assertTrue(self.marker.is_file())
        self.config.code_agent_projects['p1'] = self.commands
        self.assertEqual((await self.stage('release', True))['status'], 'completed')

    async def test_restart_recovers_interrupted_work_and_releases_running_lock(self):
        prep = await self.execute(PREPARE)
        task = self.tasks._get(self.user, self.key)
        parent = task['stages'][1]
        parent['dev_flows'][0]['status'] = 'RUNNING'
        parent['attempts'] = [dict(number=1, status='completed')]
        parent['status'] = task['status'] = 'running'
        steps = prep['steps']
        steps[-1]['status'] = 'RUNNING'
        with self.tasks.db.transaction():
            self.tasks._write(task)
            self.tasks.db.execute("""UPDATE t_dev_flow_run SET status='RUNNING',steps_json=%s WHERE id=%s""",
                                  (json.dumps(steps), prep['taskId']))
        state = self.tasks.execution_status(self.user, self.key)
        self.assertEqual((state['node'], state['attempt'], state['lastEventId']), (None, None, 0))
        await self.tasks.close()
        self.tasks = self.app.state.development = DevelopmentWorkbench(self.config, orchestrator=Orchestrator())
        self.addAsyncCleanup(self.tasks.close)
        failed = await self.get('latest', reqId=self.key, taskType=PREPARE)
        self.assertEqual((failed['status'], failed['failStep']), ('FAILED', '准备依赖'))
        self.assertIn('中断', failed['failReason'])
        await self.execute(PREPARE)

    async def test_duplicate_timeout_kills_process_group_and_unlocks_task(self):
        self.config.development_timeout_seconds = 4
        self.config.code_agent_projects['p1'] = self.commands.model_copy(update={'prepare': [
            sys.executable, '-c', f"import os,time,pathlib; pathlib.Path({str(self.mode)+'.pid'!r}).write_text(str(os.getpid())); time.sleep(12)"]})
        replies = await asyncio.gather(self.trigger(PREPARE), self.trigger(PREPARE))
        self.assertEqual(sorted(r.status_code for r in replies), [200, 409])
        self.assertEqual((await self.trigger(CODE)).status_code, 409)
        self.assertEqual(self.tasks.db.execute('SELECT count(*) FROM t_dev_flow_run').fetchone()[0], 1)
        await self.tasks.jobs[self.key]
        latest = await self.get('latest', reqId=self.key, taskType=PREPARE)
        self.assertEqual(latest['status'], 'TIMEOUT', latest)
        self.assertEqual(latest['failStep'], '准备依赖')
        self.assertIn('执行超过', latest['failReason'])
        pid = int(Path(str(self.mode)+'.pid').read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.config.code_agent_projects['p1'] = self.commands
        self.config.development_timeout_seconds = 30
        await self.execute(PREPARE)

    async def test_exit_missing_result_log_paging_diff_limit_and_ownership(self):
        await self.execute(PREPARE)
        self.mode.write_text('exit')
        failed = await self.execute(CODE, 'FAILED')
        self.assertIn('不支持', failed['failReason'])
        self.assertNotIn('model-secret', failed['failReason'])
        self.assertTrue(failed['diffSummary'])
        key = failed['taskId']
        content = '中文日志' * 10000
        self.tasks.db.execute('DELETE FROM t_dev_flow_log WHERE flow_id=%s', (key,))
        self.tasks.db.execute('INSERT INTO t_dev_flow_log VALUES (%s,0,%s)', (key, content.encode()))
        first = await self.get('log', taskId=key, offset=0)
        self.assertTrue(first['hasMore'])
        self.assertFalse(first['eof'])
        second = await self.get('log', taskId=key, offset=first['nextOffset'])
        self.assertFalse(second['hasMore'])
        self.assertTrue(second['eof'])
        self.assertEqual(first['logText'] + second['logText'], content)
        self.assertEqual(second['nextOffset'], len(content.encode()))
        self.tasks.db.execute('UPDATE t_dev_flow_run SET diff_content=%s WHERE id=%s',
                              (('大' * 400000).encode(), key))
        diff = await self.get('diff', taskId=key)
        self.assertTrue(diff['truncated'])
        self.assertLessEqual(len(diff['diffText'].encode()), 1024 * 1024)
        self.user = 'bob'
        self.assertEqual((await self.trigger(PREPARE)).status_code, 404)
        for action in ('log', 'diff'):
            self.assertEqual((await self.client.get(ROOT + '/' + action, params=dict(taskId=key))).status_code, 404)
        self.app.dependency_overrides.pop(require_user)
        self.assertEqual((await self.client.get(ROOT + '/status', params=dict(reqId=self.key))).status_code, 401)
