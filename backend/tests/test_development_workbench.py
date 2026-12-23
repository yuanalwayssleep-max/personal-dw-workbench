"""隔离 PostgreSQL / Git / CLI 替身验证四节点流程，不调用模型、不执行真实发布。"""
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from fastapi import Depends, FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.core.deployment import initialize_workbench
from tests.workbench_postgres import complete_development, isolated_schema
from app.core.database import get_db
from app.core.dependencies import get_current_user_id
from app.modules.workbench.router import prompt_defaults, router, service
from app.modules.workbench.schemas import DevelopmentCreate, DevelopmentDeployment, DevelopmentPrompts, DevelopmentRun
from app.modules.workbench.execution_plan import analysis_input, prepare_attempt
from app.modules.workbench.service import DevelopmentWorkbench
from app.modules.workbench.execution_records import append_event, remember_event
from app.workflow.analysis import analysis_documents, analysis_filename
from app.infrastructure.docker.client import SandboxError
from app.modules.prompt.defaults import DEFAULT_PROMPTS


class DevelopmentWorkbenchTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.control = self.root / 'control.json'
        self.agent_calls = []
        self.control.write_text('{}')
        self.verify = self.enterContext(patch('app.modules.workbench.node_execution.verify_or_release',
                                              side_effect=self.verify_step))
        self.config = SimpleNamespace(workbench_schema=isolated_schema(self), development_root=self.root / 'tasks',
                                      development_timeout_seconds=5)
        initialize_workbench(self.config.workbench_schema)
        self.tasks = DevelopmentWorkbench(self.config, orchestrator=Mock(run=self.generate))
        self.addAsyncCleanup(self.tasks.close)
        self.repo = SimpleNamespace(id=1, repo_url='https://github.com/example/project.git', default_branch='main')
        self.input = DevelopmentCreate(name='开发任务', repo_id=1, dev_server_id=5, requirement='实现列表检索',
                                       deployment_target='isolated-test', deployment_instructions='run existing deploy and health check')
        self.task = self.tasks.create('alice', self.input.model_copy(update={'project_id': 'p1'}),
                                      self.repo, dev_server_name='dev-a')

    async def verify_step(self, task, context, index, attempt, clean, event, *, agent):
        if json.loads(self.control.read_text()).get('no_command'):
            raise SandboxError('项目未配置回归测试命令')
        if index == 2:
            attempt['tested_tree'] = 'modified'
        event('command', 'exit=0')
        return dict(status='completed', summary='node result', evidence=['exit=0'])

    async def generate(self, task):
        self.agent_calls.append(task.instruction)
        mode = json.loads(self.control.read_text())
        if mode.get('sleep'):
            self.control.with_suffix('.pid').touch()
            await asyncio.Event().wait()
        if mode.get('invalid'):
            raise ValueError('invalid')
        return dict(status=mode.get('status', 'completed'), summary='node result', evidence=['设计'],
                    document_markdown=mode.get('document', '# 设计文档\n完整设计正文'),
                    questions=mode.get('questions', []))

    async def test_agent_structured_documents_without_cli(self):
        from app.agents.orchestrator_agent.dispatch import Orchestrator
        from app.agents.requirement_analysis_agent.templates import TEMPLATES
        agent = Mock()
        from tests.test_controlled_dispatch import design_model
        self.tasks.orchestrator = Orchestrator(documents=agent, model=design_model())
        agent.ainvoke = AsyncMock(side_effect=[
            {'structured_response': {'node_code': t['code'], 'sections': {
                part['key']: part['title'] + '示例' for part in t['sections']}}}
            for t in TEMPLATES])
        with patch('app.infrastructure.git.client.git_capture') as git:
            result = await self.run_stage('analysis')
            git.assert_not_called()
        self.assertEqual(result['current_stage'], 'development')
        calls = agent.ainvoke.await_args_list
        self.assertEqual(len({c.kwargs['config']['configurable']['thread_id'] for c in calls}), 3)
        self.assertIn('需求目标示例', calls[2].args[0]['messages'][0]['content'])
        self.assertIn('实现方案示例', calls[2].args[0]['messages'][0]['content'])
        self.assertIsNone(result['session_id'])

    async def run_stage(self, code, analysis_step=None):
        task = self.tasks.get('alice', self.task['id'])
        if code == 'development':
            return await complete_development(self.tasks, 'alice', task['id'])
        steps = ([analysis_step] if analysis_step else ['product', 'technical', 'acceptance']) if code == 'analysis' else [None]
        for step in steps:
            await self.tasks.run('alice', task['id'], DevelopmentRun(stage=code, analysis_step=step, confirm_release=code == 'release',
                                                                   expected_revision=task['revision']), context=object())
            await self.tasks.jobs[task['id']]
            task = self.tasks.get('alice', task['id'])
            if task['status'] not in ('pending', 'completed'):
                break
        return task

    async def test_four_stage_execution_uses_native_session_and_release_gate(self):
        self.assertEqual(self.tasks.get('alice', self.task['id'])['stages'][0]['status'], 'pending')
        with self.assertRaises(HTTPException) as raised:
            await self.tasks.run('alice', self.task['id'], DevelopmentRun(stage='development', expected_revision=1))
        self.assertEqual(raised.exception.status_code, 409)
        for code in ('analysis', 'development', 'testing'):
            task = await self.run_stage(code)
        with self.assertRaises(HTTPException):
            await self.tasks.run('alice', task['id'], DevelopmentRun(stage='release', expected_revision=task['revision']))
        task = await self.run_stage('release')
        self.assertEqual(task['status'], 'completed')
        self.assertIsNone(task['session_id'])
        self.assertEqual(len(self.agent_calls), 3)
        self.assertEqual([call.args[2] for call in self.verify.await_args_list], [2, 3])
        self.assertEqual(task['stages'][1]['attempts'], [])
        self.assertTrue(task['stages'][1]['completed_at'])
        nodes = [*task['stages'][0]['steps'], *task['stages'][2:]]
        self.assertTrue(all(s['attempts'][0]['finished_at'] for s in nodes))

    async def test_redo_invalidates_downstream_but_keeps_history(self):
        for code in ('analysis', 'development', 'testing'):
            await self.run_stage(code)
        task = await self.run_stage('analysis')
        self.assertEqual([s['status'] for s in task['stages']], ['completed', 'pending', 'pending', 'pending'])
        self.assertNotIn('completed_at', task['stages'][1])
        self.assertNotIn('sub_stages', task['stages'][1])
        self.assertTrue(all(f['status'] == 'PENDING' for f in task['stages'][1]['dev_flows']))
        self.assertEqual(self.tasks.db.execute(
            'SELECT count(*) FROM t_dev_flow_run WHERE req_id=%s', (task['id'],)).fetchone()[0], 3)
        self.assertEqual(len(task['stages'][0]['steps'][0]['attempts']), 2)
        self.assertEqual(len(task['stages'][2]['attempts']), 1)

    async def test_missing_report_and_unexecuted_tests_never_pass(self):
        self.control.write_text('{"invalid":true}')
        task = await self.run_stage('analysis')
        self.assertEqual(task['status'], 'failed')
        self.control.write_text('{}')
        await self.run_stage('analysis')
        await self.run_stage('development')
        self.control.write_text('{"no_command":true}')
        task = await self.run_stage('testing')
        self.assertEqual(task['stages'][2]['status'], 'failed')
        with self.assertRaises(HTTPException):
            await self.run_stage('release')

    async def test_owner_search_revision_and_duplicate_submission(self):
        self.assertEqual(self.tasks.list('bob')['total'], 0)
        self.assertEqual(self.tasks.list('alice', '开发')['total'], 1)
        with self.assertRaises(HTTPException):
            self.tasks.get('bob', self.task['id'])
        with self.assertRaises(HTTPException):
            await self.tasks.run('alice', self.task['id'], DevelopmentRun(stage='analysis', expected_revision=999))
        request = DevelopmentRun(stage='analysis', expected_revision=self.task['revision'])
        await self.tasks.run('alice', self.task['id'], request)
        # 第二次请求读取快照期间，首个任务可能已经完成并从 jobs 移除。
        job = self.tasks.jobs[self.task['id']]
        with self.assertRaises(HTTPException):
            await self.tasks.run('alice', self.task['id'], request)
        await job

    async def test_paginated_task_headers_filter_before_loading_bodies(self):
        from app.modules.workbench import task_records

        def create(owner, name):
            payload = self.input.model_copy(update={'name': name})
            return self.tasks.create(owner, payload, self.repo, dev_server_name='dev-a')['id']

        first = create('alice', '中文 Straße 100%_A')
        second = create('alice', '中文 STRASSE 100%_B')
        create('alice', '中文 Strasse 10000B')
        create('bob', '中文 Straße 100%_B')
        with patch.object(task_records, 'task_header', wraps=task_records.task_header) as header:
            for page, expected in [(1, second), (2, first)]:
                result = self.tasks.list('alice', '中文 strasse 100%_', page=page, page_size=1)
                self.assertEqual(result['total'], 2)
                self.assertEqual([row['id'] for row in result['items']], [expected])
                self.assertNotIn('owner', result['items'][0])
            self.assertEqual(self.tasks.list('alice', page=2, page_size=1)['items'][0]['id'], second)
            self.assertEqual(self.tasks.list('alice', page=5, page_size=1), {'items': [], 'total': 4})
            self.assertEqual(header.call_count, 3)

    async def test_launch_failure_restores_plan_and_allows_same_revision_retry(self):
        await self.run_stage('analysis')
        before = await self.run_stage('development')
        key = before['id']
        request = DevelopmentRun(stage='analysis', analysis_step='product', expected_revision=before['revision'])
        with patch.object(self.tasks, '_launch', side_effect=RuntimeError('launch failed')):
            with self.assertRaises(HTTPException) as failure:
                await self.tasks.run('alice', key, request)
        self.assertEqual(failure.exception.status_code, 503)
        self.assertEqual(self.tasks.get('alice', key), before)
        self.assertNotIn(key, self.tasks.jobs)
        await self.tasks.run('alice', key, request)
        await self.tasks.jobs[key]
        result = self.tasks.get('alice', key)
        self.assertEqual(len(result['stages'][0]['steps'][0]['attempts']), 2)
        self.assertEqual(result['stages'][1]['status'], 'pending')

    async def test_cancel_agent_and_preserve_record(self):
        self.control.write_text('{"sleep":true}')
        await self.tasks.run('alice', self.task['id'], DevelopmentRun(stage='analysis', expected_revision=self.task['revision']))
        for _ in range(100):
            if self.control.with_suffix('.pid').exists():
                break
            await asyncio.sleep(0.02)
        task = await self.tasks.cancel('alice', self.task['id'])
        self.assertEqual(task['status'], 'cancelled')
        self.assertTrue(task['stages'][0]['steps'][0]['attempts'][0]['events'])
        self.assertEqual(self.tasks.jobs, {})

    async def test_missing_agent_and_deployment_configuration(self):
        self.tasks.orchestrator = None
        with self.assertRaises(HTTPException) as raised:
            await self.run_stage('analysis')
        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(self.tasks.get('alice', self.task['id'])['status'], 'pending')
        task = self.tasks.deployment('alice', self.task['id'], DevelopmentDeployment(
            deployment_target='staging', deployment_instructions='make deploy', expected_revision=self.task['revision']))
        self.assertEqual(task['deployment_target'], 'staging')

    async def test_timeout_and_restart_recovery(self):
        self.control.write_text('{"sleep":true}')
        self.config.development_timeout_seconds = 0.1
        task = await self.run_stage('analysis')
        self.assertEqual(task['status'], 'failed')
        self.assertIn('超时', task['stages'][0]['steps'][0]['attempts'][0]['summary'])
        raw = self.tasks._get('alice', task['id'])
        node = raw['stages'][0]['steps'][0]
        raw['status'] = raw['stages'][0]['status'] = node['status'] = node['attempts'][-1]['status'] = 'running'
        self.tasks._save(raw)
        await self.tasks.close()
        self.tasks = DevelopmentWorkbench(self.config, orchestrator=Mock(run=self.generate))
        # Cleanup uses latest instance after replacing the original.
        self.addAsyncCleanup(self.tasks.close)
        self.assertEqual(self.tasks.get('alice', task['id'])['status'], 'failed')

    async def test_api_contract_and_authentication(self):
        app = FastAPI()
        app.include_router(router, prefix='/api/v1')
        app.dependency_overrides[service] = lambda: self.tasks
        app.dependency_overrides[get_current_user_id] = lambda: 'alice'
        db = Mock()
        db.get.return_value = self.repo
        db.scalars.return_value = [self.input.dev_server_id]
        db.execute.return_value.one_or_none.return_value = SimpleNamespace(name='dev-a', host='10.0.0.1')
        app.dependency_overrides[prompt_defaults] = lambda: DEFAULT_PROMPTS
        app.dependency_overrides[get_db] = lambda: db
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            response = await client.get('/api/v1/development/tasks')
            self.assertEqual(response.json()['data']['total'], 1)
            response = await client.post('/api/v1/development/tasks', json=self.input.model_dump())
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(len(response.json()['data']['stages']), 4)
            self.assertNotIn('owner', response.json()['data'])
            self.assertEqual((await client.get('/api/v1/development/tasks?page=0')).status_code, 422)
            app.dependency_overrides.pop(get_current_user_id)
            self.assertEqual((await client.get('/api/v1/development/tasks')).status_code, 401)

    async def test_unavailable_sandbox_does_not_advance(self):
        await self.run_stage('analysis')
        task = await self.run_stage('development')
        with self.assertRaises(HTTPException) as exc:
            await self.tasks.run('alice', task['id'], DevelopmentRun(stage='testing', expected_revision=task['revision']))
        self.assertEqual(exc.exception.status_code, 409)
        self.verify.side_effect = SandboxError('项目沙箱不可用')
        result = await self.run_stage('testing')
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['stages'][3]['status'], 'pending')

    def test_analysis_filename_uses_title_as_a_single_safe_component(self):
        self.assertEqual(analysis_filename('测试任务', 'product'), '测试任务_产品文档.md')
        for title in ('../../a\\b:\n任务\x00', '🚀' * 128, '标题' * 64, '..'):
            name = analysis_filename(title, 'product')
            self.assertNotRegex(name, r'[\\/:*?"<>|\x00-\x1f\x7f]')
            self.assertFalse(name.startswith('.'))
            self.assertLessEqual(len(name.encode()), 255)
            self.assertTrue(name.endswith('_产品文档.md'))

    async def test_design_documents_chain_inputs_and_enable_development(self):
        with self.assertRaises(HTTPException):
            await self.run_stage('analysis', 'technical')
        documents = ['# 产品设计\n用户和功能范围', '# 技术方案\n接口与数据库', '# 验收标准\nAC-001 操作和预期']
        names = ['开发任务_产品文档.md', '开发任务_技术方案.md', '开发任务_验收标准.md']
        self.assertEqual([s['filename'] for s in self.task['stages'][0]['steps']], names)
        for index, code in enumerate(('product', 'technical', 'acceptance')):
            self.control.write_text(json.dumps({'document': documents[index]}, ensure_ascii=False))
            task = await self.run_stage('analysis', code)
            step = task['stages'][0]['steps'][index]
            record = step['attempts'][-1]
            filename, content = self.tasks.document('alice', task['id'], code, 1)
            self.assertEqual(filename, names[index])
            self.assertEqual(record['filename'], filename)
            self.assertIn('本阶段输出文件名：' + filename, record['prompt_snapshot']['rendered'])
            self.assertEqual(content, documents[index] + '\n')
            self.assertFalse((self.config.development_root / task['id']).exists())
            if index:
                self.assertEqual(record['input_document']['filename'], names[index - 1])
                self.assertEqual(record['input_document']['content'], documents[index - 1] + '\n')
                self.assertEqual(record['input_document']['source_attempt'], 1)
            else:
                self.assertEqual(record['input_document']['content'], self.input.requirement)
            if index < 2:
                self.assertEqual(task['current_stage'], 'analysis')
                self.assertEqual(task['stages'][0]['status'], 'pending')
                with self.assertRaises(HTTPException):
                    await self.run_stage('development')
        self.assertEqual(task['stages'][0]['status'], 'completed')
        self.assertEqual(task['current_stage'], 'development')
        await self.run_stage('development')
        await self.run_stage('testing')
        plan = self.verify.await_args.args[3]['prompt_snapshot']['rendered']
        self.assertIn(documents[0], self.agent_calls[1])
        self.assertNotIn(self.input.requirement, self.agent_calls[1])
        self.assertIn(documents[1], self.agent_calls[2])
        context = json.loads(plan.split('前置结果：', 1)[1].split('\n当前节点：', 1)[0])
        self.assertEqual([item['filename'] for item in context[:3]], names)
        self.assertEqual([item['document_markdown'] for item in context[:3]], [document + '\n' for document in documents])
        self.assertEqual(len(context), 4)
        self.assertEqual(context[3]['stage'], '代码开发')
        self.assertEqual(context[3]['selfCheck']['conclusion'], '联调通过')

    def test_design_inputs_skip_blank_and_failed_revisions(self):
        task = self.task
        product, technical, acceptance = task['stages'][0]['steps']
        product['attempts'] = [
            dict(number=1, status='completed', document_markdown='有效产品文档'),
            dict(number=2, status='completed', document_markdown='  \n'),
            dict(number=3, status='failed', document_markdown='未通过的草稿'),
        ]
        technical['attempts'] = [dict(number=1, status='completed', document_markdown='有效技术方案')]
        self.assertEqual(analysis_input(task, 1)['source_attempt'], 1)
        self.assertEqual(analysis_documents(task)[0]['document_markdown'], '有效产品文档')
        attempt = prepare_attempt(task, 0, 2, '', DEFAULT_PROMPTS, [])
        prompt = attempt['prompt_snapshot']['rendered']
        self.assertIn('产品设计（版本 1）\n有效产品文档', prompt)
        self.assertNotIn('未通过的草稿', prompt)
        self.assertEqual(acceptance['attempts'], [attempt])

    async def test_questions_and_empty_documents_block_design_chain(self):
        self.control.write_text(json.dumps({'questions': ['需要支持哪些用户角色？']}))
        task = await self.run_stage('analysis', 'product')
        record = task['stages'][0]['steps'][0]['attempts'][-1]
        self.assertEqual(record['status'], 'blocked')
        self.assertEqual(record['questions'], ['需要支持哪些用户角色？'])
        with self.assertRaises(HTTPException):
            await self.run_stage('analysis', 'technical')
        self.control.write_text('{"document":"   "}')
        task = await self.run_stage('analysis', 'product')
        self.assertEqual(task['status'], 'blocked')
        with self.assertRaises(HTTPException):
            self.tasks.document('alice', task['id'], 'product', 2)

    async def test_design_redo_invalidates_all_dependents_and_keeps_snapshots(self):
        task = await self.run_stage('analysis')
        await self.run_stage('development')
        previous_input = task['stages'][0]['steps'][1]['attempts'][0]['input_document']
        self.control.write_text(json.dumps({'document': '# 产品修订\n新的产品设计'}))
        task = await self.run_stage('analysis', 'product')
        self.assertEqual([step['status'] for step in task['stages'][0]['steps']], ['completed', 'pending', 'pending'])
        self.assertEqual([stage['status'] for stage in task['stages'][1:]], ['pending', 'pending', 'pending'])
        self.assertEqual(task['stages'][0]['steps'][1]['attempts'][0]['input_document'], previous_input)
        self.assertTrue(self.tasks.document('alice', task['id'], 'technical', 1)[1])
        task = await self.run_stage('analysis', 'technical')
        new_input = task['stages'][0]['steps'][1]['attempts'][-1]['input_document']
        self.assertEqual(new_input['source_attempt'], 2)
        self.assertIn('新的产品设计', new_input['content'])

    async def test_legacy_analysis_upgrade_is_repeatable_and_retains_history(self):
        task = self.tasks._get('alice', self.task['id'])
        task['stages'][0].pop('steps')
        task['stages'][0]['attempts'] = [dict(number=1, status='completed', summary='旧分析记录', events=[])]
        for stage in task['stages']:
            stage['status'] = 'completed'
        task.update(status='completed', current_stage='release')
        self.tasks._save(task)
        await self.tasks.close()
        initialize_workbench(self.config.workbench_schema)
        self.tasks = DevelopmentWorkbench(self.config, orchestrator=Mock(run=self.generate))
        self.addAsyncCleanup(self.tasks.close)
        upgraded = self.tasks.get('alice', task['id'])
        self.assertEqual(upgraded['stages'][0]['attempts'][0]['summary'], '旧分析记录')
        self.assertEqual(len(upgraded['stages'][0]['steps']), 3)
        self.assertTrue(all(stage['status'] == 'pending' for stage in upgraded['stages']))
        self.assertEqual(upgraded['current_stage'], 'analysis')
        revision = upgraded['revision']
        await self.tasks.close()
        initialize_workbench(self.config.workbench_schema)
        self.tasks = DevelopmentWorkbench(self.config, orchestrator=Mock(run=self.generate))
        self.addAsyncCleanup(self.tasks.close)
        self.assertEqual(self.tasks.get('alice', task['id'])['revision'], revision)

    async def test_document_download_api_enforces_owner_and_version(self):
        task = await self.run_stage('analysis', 'product')
        app = FastAPI()
        app.include_router(router, prefix='/api/v1')
        app.dependency_overrides[service] = lambda: self.tasks
        app.dependency_overrides[get_current_user_id] = lambda: 'alice'
        path = f'/api/v1/development/tasks/{task["id"]}/analysis/product/documents/1'
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            response = await client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.headers['content-type'].startswith('text/markdown'))
            self.assertIn('filename*=UTF-8', response.headers['content-disposition'])
            self.assertEqual(response.text, task['stages'][0]['steps'][0]['attempts'][0]['document_markdown'])
            self.assertEqual((await client.get(path[:-1] + '99')).status_code, 404)
            app.dependency_overrides[get_current_user_id] = lambda: 'bob'
            self.assertEqual((await client.get(path)).status_code, 404)

    async def test_analysis_run_sends_managed_templates_and_stops_on_lookup_failure(self):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[service] = lambda: self.tasks
        app.dependency_overrides[get_current_user_id] = lambda: 'alice'
        old_names = {'product': '任务名称_产品设计文档.md', 'technical': '任务标题_技术方案.md', 'acceptance': '文档标题_验收标准.md'}
        templates = {code: f'参考 README.md\n输出文件名固定为“{name}”，由系统保存。' for code, name in old_names.items()}
        db = Mock()
        db.get.return_value = self.repo
        db.scalars.return_value = [self.input.dev_server_id]
        db.execute.return_value = templates.items()
        app.dependency_overrides[get_db] = lambda: db
        task_id = self.task['id']
        path = f'/development/tasks/{task_id}'
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            request = dict(stage='analysis', expected_revision=self.task['revision'], instruction='本轮备注')
            db.execute.side_effect = SQLAlchemyError('private detail')
            failed = await client.post(path + '/run', json=request)
            self.assertEqual(failed.status_code, 503)
            self.assertNotIn('private detail', failed.text)
            self.assertEqual(self.tasks.get('alice', task_id), self.task)
            db.execute.side_effect = None
            for i, (code, content) in enumerate(templates.items()):
                result = await client.post(path + '/run', json=request)
                self.assertEqual(result.status_code, 200, result.text)
                if job := self.tasks.jobs.get(task_id):
                    await job
                task = (await client.get(path)).json()['data']
                self.assertEqual(task['default_prompts'], DEFAULT_PROMPTS | templates)
                self.assertEqual(task['prompt_templates'], task['default_prompts'])
                attempt = task['stages'][0]['steps'][i]['attempts'][0]
                self.assertEqual(attempt['status'], 'completed')
                snapshot = attempt['prompt_snapshot']
                resolved = content.replace(old_names[code], attempt['filename'])
                self.assertEqual((snapshot['node'], snapshot['source'], snapshot['template']), (code, 'default', resolved))
                stdin = self.agent_calls[i]
                self.assertEqual(stdin, snapshot['rendered'])
                self.assertNotIn(old_names[code], stdin)
                for text in (resolved, '本轮备注', attempt['input_document']['content'], 'sections'):
                    self.assertIn(text, stdin)
                self.assertNotIn(DEFAULT_PROMPTS[code], stdin)
                request['expected_revision'] = task['revision']

    async def test_custom_prompt_is_executed_snapshotted_and_resettable(self):
        task = self.tasks.prompts('alice', self.task['id'], DevelopmentPrompts(
            prompts={'product': '你是产品经理，必须列出用户角色、核心功能和异常流程。'}, expected_revision=self.task['revision']))
        self.assertEqual(task['prompt_templates']['technical'], DEFAULT_PROMPTS['technical'])
        task = await self.run_stage('analysis', 'product')
        first = task['stages'][0]['steps'][0]['attempts'][0]['prompt_snapshot']
        self.assertEqual(first['rendered'], self.agent_calls[0])
        self.assertIn('必须列出用户角色', first['rendered'])
        self.assertIn(self.input.requirement, first['rendered'])
        self.assertIn('sections', first['rendered'])
        self.assertEqual(first['source'], 'custom')
        task = self.tasks.prompts('alice', task['id'], DevelopmentPrompts(
            prompts={'product': '先明确范围，再编写产品设计。'}, expected_revision=task['revision']))
        self.assertEqual(task['stages'][0]['steps'][0]['status'], 'pending')
        self.assertEqual(task['stages'][0]['steps'][0]['attempts'][0]['prompt_snapshot'], first)
        task = await self.run_stage('analysis', 'product')
        self.assertEqual(task['stages'][0]['steps'][0]['attempts'][-1]['prompt_snapshot']['template'], '先明确范围，再编写产品设计。')
        task = self.tasks.prompts('alice', task['id'], DevelopmentPrompts(
            prompts={'product': DEFAULT_PROMPTS['product']}, expected_revision=task['revision']))
        self.assertNotIn('product', self.tasks._get('alice', task['id'])['prompt_templates'])
        task = await self.run_stage('analysis', 'product')
        self.assertEqual(task['stages'][0]['steps'][0]['attempts'][-1]['prompt_snapshot']['source'], 'default')

    async def test_executable_node_prompts_and_downstream_invalidation(self):
        custom = {code: '定制要求：' + code for code in DEFAULT_PROMPTS}
        task = self.tasks.prompts('alice', self.task['id'], DevelopmentPrompts(prompts=custom, expected_revision=self.task['revision']))
        for code in ('analysis', 'development', 'testing', 'release'):
            task = await self.run_stage(code)
        nodes = [*task['stages'][0]['steps'], *task['stages'][2:]]
        for node in nodes:
            snapshot = node['attempts'][-1]['prompt_snapshot']
            self.assertEqual(snapshot['template'], custom[node['code']])
            self.assertIn(custom[node['code']], snapshot['rendered'])
        task = self.tasks.prompts('alice', task['id'], DevelopmentPrompts(
            prompts={'testing': '补充接口失败分支验证'}, expected_revision=task['revision']))
        self.assertEqual([stage['status'] for stage in task['stages']], ['completed', 'completed', 'pending', 'pending'])
        self.assertEqual(task['current_stage'], 'testing')
        self.assertEqual(len(task['stages'][2]['attempts']), 1)
        task = await self.run_stage('testing')
        with self.assertRaises(HTTPException) as raised:
            await self.tasks.run('alice', task['id'], DevelopmentRun(stage='release', expected_revision=task['revision']))
        self.assertEqual(raised.exception.status_code, 400)

    async def test_prompt_config_owner_conflict_running_and_noop(self):
        request = DevelopmentPrompts(prompts={'product': '自定义'}, expected_revision=self.task['revision'])
        with self.assertRaises(HTTPException) as raised:
            self.tasks.prompts('bob', self.task['id'], request)
        self.assertEqual(raised.exception.status_code, 404)
        task = self.tasks.prompts('alice', self.task['id'], DevelopmentPrompts(
            prompts=DEFAULT_PROMPTS, expected_revision=self.task['revision']))
        self.assertEqual(task['revision'], self.task['revision'])
        await self.tasks.run('alice', task['id'], DevelopmentRun(stage='analysis', expected_revision=task['revision']))
        with self.assertRaises(HTTPException):
            self.tasks.prompts('alice', task['id'], request)
        await self.tasks.jobs[task['id']]
        with self.assertRaises(HTTPException) as raised:
            self.tasks.prompts('alice', task['id'], request)
        self.assertEqual(raised.exception.status_code, 409)
        other = self.tasks.create('alice', self.input, self.repo, dev_server_name='dev-a')
        self.assertEqual(other['prompt_templates'], DEFAULT_PROMPTS)
        self.assertNotIn('prompt_templates', self.tasks.list('alice')['items'][0])

    async def test_prompt_config_api_and_validation(self):
        for prompts in ({'unknown': 'prompt'}, {'product': '  '}, {'product': 'a' * 20001}):
            with self.assertRaises(ValidationError):
                DevelopmentPrompts(prompts=prompts, expected_revision=1)
        app = FastAPI()
        app.include_router(router, prefix='/api/v1')
        app.dependency_overrides[service] = lambda: self.tasks
        app.dependency_overrides[get_current_user_id] = lambda: 'alice'
        app.dependency_overrides[get_db] = lambda: SimpleNamespace(scalars=lambda statement: [5], execute=lambda _: [])
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            url = f'/api/v1/development/tasks/{self.task["id"]}/prompts'
            response = await client.put(url, json={'prompts': {'technical': '先列出接口和数据迁移'}, 'expected_revision': self.task['revision']})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(response.json()['data']['dev_server_exists'])
            self.assertEqual(response.json()['data']['prompt_templates']['technical'], '先列出接口和数据迁移')
            self.assertEqual((await client.put(url, json={'prompts': {'technical': ''}, 'expected_revision': 1})).status_code, 422)

    async def test_editing_later_prompt_does_not_erase_upstream_blocker(self):
        self.control.write_text(json.dumps({'status': 'blocked', 'questions': ['请确认产品范围']}))
        task = await self.run_stage('analysis', 'product')
        task = self.tasks.prompts('alice', task['id'], DevelopmentPrompts(
            prompts={'technical': '强调数据接口'}, expected_revision=task['revision']))
        self.assertEqual(task['status'], 'blocked')
        self.assertEqual(task['stages'][0]['status'], 'blocked')
        self.assertEqual(task['current_analysis_step'], 'product')
        self.assertEqual(task['stages'][0]['steps'][0]['attempts'][0]['questions'], ['请确认产品范围'])

    async def test_execution_reader_has_independent_read_only_transaction(self):
        key = self.task['id']
        original = self.tasks.execution_status('alice', key)
        with self.tasks.db.transaction(force_rollback=True):
            self.tasks.db.execute('UPDATE t_dev_task SET revision=revision+1 WHERE id=%s', (key,))
            self.assertEqual(await asyncio.to_thread(self.tasks.execution_status, 'alice', key), original)
        with self.tasks.reader() as db:
            self.assertEqual(db.execute('SELECT current_schema()').fetchone()[0], self.tasks.schema)
            self.assertEqual(db.execute('SHOW transaction_read_only').fetchone()[0], 'on')
            self.assertEqual(db.execute('SHOW transaction_isolation').fetchone()[0], 'repeatable read')
            self.tasks.db.execute('UPDATE t_dev_task SET revision=revision+1 WHERE id=%s', (key,))
            self.assertEqual(db.execute('SELECT revision FROM t_dev_task WHERE id=%s', (key,)).fetchone()[0],
                             original['revision'])
        with self.tasks.read_pool.connection() as db:
            self.assertNotEqual(db.execute('SELECT current_schema()').fetchone()[0], self.tasks.schema)
        self.assertEqual(self.tasks.execution_status('alice', key)['revision'], original['revision'] + 1)

    async def test_incremental_execution(self):
        task = await self.run_stage('analysis', 'product')
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[service] = lambda: self.tasks
        app.dependency_overrides[get_current_user_id] = lambda: 'alice'
        path = '/development/tasks/' + task['id']
        events = path + '/events?node=product&attempt=1'
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            status = (await client.get(path + '/status')).json()['data']
            self.assertEqual(status['revision'], task['revision'])
            first = (await client.get(events + '&limit=1')).json()['data']
            self.assertTrue(first['hasMore'])
            rest = (await client.get(events + '&afterId=' + str(first['nextAfterId']))).json()['data']
            self.assertGreater(rest['items'][0]['id'], first['nextAfterId'])
            self.assertEqual(rest['nextAfterId'], task['stages'][0]['steps'][0]['attempts'][0]['last_event_id'])
            end = (await client.get(events + '&afterId=' + str(rest['nextAfterId']))).json()['data']
            self.assertEqual(end, dict(items=[], hasMore=False, nextAfterId=rest['nextAfterId']))
            self.assertEqual((await client.get(events.replace('attempt=1', 'attempt=2'))).status_code, 404)
            app.dependency_overrides[get_current_user_id] = lambda: 'bob'
            for url in (events, path + '/status'):
                self.assertEqual((await client.get(url)).status_code, 404)

    async def test_event_preview_matches_reloaded_history_without_losing_paged_events(self):
        task = await self.run_stage('analysis', 'product')
        key = task['id']
        live = task['stages'][0]['steps'][0]['attempts'][0]
        start = live['last_event_id']
        with self.tasks.db.transaction():
            self.tasks.db.execute("""
                INSERT INTO t_dev_task_node_log(task_id,node_code,attempt_no,event_time,kind,content)
                SELECT %s,'product',1,'time','log',s.n::text
                FROM generate_series(1, 1001) AS s(n) ORDER BY s.n
            """, (key,))
        for number in range(1, 1002):
            remember_event(live, dict(time='time', kind='log', text=str(number)))
        saved = self.tasks.get('alice', key)['stages'][0]['steps'][0]['attempts'][0]
        self.assertTrue(saved['events_truncated'])
        self.assertEqual(len(live['events']), 1000)
        self.assertEqual(live['events'], saved['events'])
        self.assertEqual(saved['events'][-900]['text'], '102')
        items = []
        while True:
            page = self.tasks.execution_events('alice', key, 'product', 1, start, 500)
            items.extend(int(item['text']) for item in page['items'])
            if not page['hasMore']:
                break
            self.assertGreater(page['nextAfterId'], start)
            start = page['nextAfterId']
        self.assertEqual(items, list(range(1, 1002)))

    async def test_standalone_rerun_stream_follows_active_attempt(self):
        from app.modules.workbench.execution_stream import execution_stream

        task = await self.run_stage('analysis')
        key = task['id']
        self.control.write_text('{"sleep":true}')
        await self.tasks.reexecute('alice', key, 'product', None, instruction='重新设计')
        async with asyncio.timeout(2):
            while not self.control.with_suffix('.pid').exists():
                await asyncio.sleep(0.01)
        state = self.tasks.execution_status('alice', key)
        self.assertEqual(state['current_stage'], 'development')
        self.assertEqual(state['current_analysis_step'], task.get('current_analysis_step'))
        self.assertEqual((state['node'], state['attempt']), ('product', 2))
        self.assertGreater(state['lastEventId'], 0)
        for number, expected in ((1, 'refresh'), (2, 'events')):
            stream = execution_stream(self.tasks, 'alice', key, 'product', number, 0, state['revision'])
            try:
                page = json.loads((await anext(stream)).removeprefix('data: '))
                self.assertEqual(page['type'], expected)
                if number == 2:
                    self.assertEqual(page['nextAfterId'], state['lastEventId'])
            finally:
                await stream.aclose()
        with self.assertRaises(HTTPException) as denied:
            self.tasks.execution_status('bob', key)
        self.assertEqual(denied.exception.status_code, 404)
        self.assertEqual((await self.tasks.cancel('alice', key))['current_stage'], 'development')

    async def test_stream_execution_events(self):
        from app.modules.workbench.execution_stream import execution_stream

        self.control.write_text('{"sleep": true}')
        key = self.task['id']
        await self.tasks.run('alice', key, DevelopmentRun(stage='analysis', expected_revision=self.task['revision']))
        for _ in range(100):
            if self.control.with_suffix('.pid').exists():
                break
            await asyncio.sleep(0.01)
        state = self.tasks.execution_status('alice', key)
        cursor, revision = state['lastEventId'], state['revision']
        self.assertGreater(cursor, 0)
        stream = execution_stream(self.tasks, 'alice', key, 'product', 1, cursor, revision)
        self.assertTrue((await anext(stream)).startswith(':'))
        waiting = asyncio.create_task(anext(stream))
        await asyncio.sleep(0)
        with self.tasks.db.transaction():
            append_event(self.tasks.db, key, 'product', 1, dict(time='2026-01-01T00:00:00Z', kind='log', text='增量\n日志'))
        self.tasks.execution_signals.notify(key)
        page = json.loads((await asyncio.wait_for(waiting, 2)).removeprefix('data: '))
        self.assertEqual([item['text'] for item in page['items']], ['增量\n日志'])
        self.assertGreater(page['nextAfterId'], cursor)
        await stream.aclose()
        self.assertFalse(self.tasks.execution_signals.listeners)

        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[service] = lambda: self.tasks
        path = f'/development/tasks/{key}/events/stream?node=product&attempt=1&revision={revision}&afterId={cursor}'
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            self.assertEqual((await client.get(path)).status_code, 401)
            app.dependency_overrides[get_current_user_id] = lambda: 'bob'
            self.assertEqual((await client.get(path)).status_code, 404)
            app.dependency_overrides[get_current_user_id] = lambda: 'alice'
            self.assertEqual((await client.get(path.replace('attempt=1', 'attempt=2'))).status_code, 404)
            connected = asyncio.create_task(client.get(path))
            for _ in range(100):
                if self.tasks.execution_signals.listeners:
                    break
                await asyncio.sleep(0.01)
            await self.tasks.cancel('alice', key)
            response = await asyncio.wait_for(connected, 2)
            self.assertEqual(response.headers['x-accel-buffering'], 'no')
            self.assertIn('text/event-stream', response.headers['content-type'])
            frames = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
            self.assertEqual(frames[0], page)
            self.assertEqual(frames[-1], {'type': 'refresh'})
            self.assertFalse(self.tasks.execution_signals.listeners)
