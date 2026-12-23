"""需求工作区 API。隔离 PostgreSQL，模拟沙箱执行，禁止真实发布。"""
import asyncio
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from urllib.parse import unquote

from fastapi import Request
from httpx import ASGITransport, AsyncClient

from app.core.deployment import initialize_workbench
from tests.workbench_postgres import complete_development, isolated_schema
from app.core.database import get_db
from app.main import create_app
from app.modules.auth.router import require_user
from app.modules.workbench.schemas import DevelopmentCreate, DevelopmentRun
from app.modules.workbench.execution_plan import analysis_input
from app.modules.workbench.service import DevelopmentWorkbench
from app.workflow.node import flow


class RequirementWorkspaceTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.config = SimpleNamespace(workbench_schema=isolated_schema(self), development_root=root,
                                      development_timeout_seconds=10)
        self.app = create_app()
        initialize_workbench(self.config.workbench_schema)
        self.open_service()
        self.actor = 'alice'
        self.repo = SimpleNamespace(id=7, repo_url='https://github.com/example/project.git',
                                    default_branch='main', access_token=None)
        self.enterContext(patch('app.modules.workbench.workspace_router.execution_context', return_value=object()))

        def login(request: Request):
            request.state.user_id = self.actor

        self.app.dependency_overrides[require_user] = login
        self.templates = {}
        self.app.dependency_overrides[get_db] = lambda: SimpleNamespace(
            get=lambda *args: self.repo, execute=lambda _: self.templates.items())
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url='http://test')
        self.addAsyncCleanup(self.client.aclose)
        self.payload = DevelopmentCreate(name='样例', repo_id=7, project_id='p1', dev_server_id=5, requirement='初始需求',
                                         deployment_target='test', deployment_instructions='test-only')
        self.task_id = self.tasks.create(self.actor, self.payload, self.repo, dev_server_name='dev-a')['id']
        self.path = f'/api/v1/requirement/{self.task_id}'
        self.folder = root / self.task_id / 'repo'
        self.folder.mkdir(parents=True)
        for args in (['init'], ['-c', 'user.name=test', '-c', 'user.email=test@example.com',
                                'commit', '--allow-empty', '-m', 'base']):
            subprocess.run(['git', *args], cwd=self.folder, capture_output=True, check=True)
        self.gate = asyncio.Event()
        self.gate.set()
        self.status = 'completed'
        self.calls = []
        self.enterContext(patch('app.modules.workbench.node_execution.verify_or_release', self.execute))

    async def generate(self, task):
        self.calls.append(task.instruction)
        await self.gate.wait()
        return dict(status=self.status, summary='报告', evidence=['验证记录'], document_markdown='# 设计', questions=[])

    def open_service(self):
        self.tasks = self.app.state.development = DevelopmentWorkbench(self.config, orchestrator=SimpleNamespace(run=self.generate))
        self.addAsyncCleanup(self.tasks.close)

    async def execute(self, task, context, index, attempt, clean, event, *, agent):
        self.calls.append(attempt['prompt_snapshot']['rendered'])
        await self.gate.wait()
        if index == 2:
            attempt['tested_tree'] = 'modified'
        return dict(status=self.status, summary='报告', evidence=['验证记录'])

    async def run_stage(self, stage, step=None):
        current = self.tasks.get('alice', self.task_id)
        if stage == 'development':
            return await complete_development(self.tasks, 'alice', self.task_id)
        await self.tasks.run('alice', self.task_id, DevelopmentRun(stage=stage, analysis_step=step,
                             expected_revision=current['revision'], confirm_release=stage == 'release'),
                             context=object())
        await self.tasks.jobs[self.task_id]

    async def prepare(self):
        for step in ('product', 'technical', 'acceptance'):
            await self.run_stage('analysis', step)

    async def get(self, suffix):
        result = await self.client.get(self.path + suffix)
        self.assertEqual(result.status_code, 200, result.text[:200])
        return result.json()['data']

    async def rerun(self, node, query=''):
        return await self.client.post(f'{self.path}/flow-nodes/{node}/reexecute{query}')

    async def test_messages_page_backwards_trim_validate_and_persist(self):
        self.assertEqual(await self.get('/messages'), {'total': 0, 'list': []})
        for content in (' \n ', None, '字' * 20001):
            res = await self.client.post(self.path + '/messages', json={'content': content})
            self.assertEqual(res.status_code, 400)
            if not content or not content.strip():
                self.assertEqual(res.json()['detail']['message'], '请输入内容')
        self.assertEqual((await self.client.post(self.path+'/messages',
                         json={'content': 'test', 'role': 'system'})).status_code, 422)
        for i in range(51):
            res = await self.client.post(self.path + '/messages', json={'content': f'  {i}\n'})
            self.assertEqual(res.json()['data']['content'], str(i))
        await self.tasks.close()
        self.open_service()
        page = await self.get('/messages')
        self.assertEqual(page['total'], 51)
        self.assertEqual([m['content'] for m in page['list']], list(map(str, range(1, 51))))
        self.assertTrue(all(m['role'] == 'user' for m in page['list']))
        older = await self.get('/messages?page=2')
        self.assertEqual([m['content'] for m in older['list']], ['0'])
        self.assertEqual((await self.client.get(self.path+'/messages?size=0')).status_code, 422)

    async def test_tree_initial_state(self):
        self.assertEqual(flow({'stages': []}), dict(nodeCount=0, runningCount=0, list=[]))
        result = await self.get('/flow-nodes')
        self.assertEqual((result['nodeCount'], result['runningCount']), (10, 0))
        self.assertEqual(len(result['list']), 4)
        self.assertEqual(len(result['list'][0]['children']), 3)
        self.assertEqual([node['nodeId'] for node in result['list'][1]['children']],
                         ['DEV_PREPARE', 'CODING', 'SELF_CHECK'])
        for node in result['list'] + result['list'][0]['children'] + result['list'][1]['children']:
            self.assertEqual(node['status'], 'NOT_STARTED')
            self.assertIsNone(node['startTime'])
            self.assertEqual(node['reexecuteFlag'], 0)
        for node in ('unknown', 'analysis', 'product'):
            self.assertEqual((await self.rerun(node)).json()['detail']['message'], '该节点当前状态不支持重新执行')
        self.assertEqual((await self.get('/messages'))['total'], 0)

    async def test_new_technical_plan_resets_flow_without_recreating_legacy_stages(self):
        await self.prepare()
        await self.run_stage('development')
        self.assertEqual((await self.rerun('technical')).status_code, 200)
        await self.tasks.jobs[self.task_id]
        current = self.tasks.get(self.actor, self.task_id)
        self.assertEqual(current['current_stage'], 'development')
        self.assertNotIn('completed_at', current['stages'][1])
        self.assertEqual([f['status'] for f in current['stages'][1]['dev_flows']], ['PENDING'] * 3)
        self.assertNotIn('sub_stages', current['stages'][1])
        await self.run_stage('development')
        self.assertEqual(self.tasks.db.execute(
            'SELECT count(*) FROM t_dev_flow_run WHERE req_id=%s', (self.task_id,)).fetchone()[0], 6)
        self.assertEqual(self.tasks.db.execute('SELECT count(*) FROM t_dev_sub_stage').fetchone()[0], 0)

    async def test_recheck_revision_after_repository_lookup(self):
        await self.prepare()
        await self.run_stage('development')
        await self.run_stage('testing')
        before = self.tasks.get(self.actor, self.task_id)
        entered = asyncio.Event()
        resume = asyncio.Event()

        async def credential(func, db, task, config):
            entered.set()
            await resume.wait()
            return 'local-only'

        with patch('app.modules.workbench.workspace_router.run_in_threadpool',
                   side_effect=credential):
            request = asyncio.create_task(self.rerun('testing'))
            await asyncio.wait_for(entered.wait(), 3)
            self.tasks.db.execute('UPDATE t_dev_task SET revision=revision+1 WHERE id=%s', (self.task_id,))
            resume.set()
            self.assertEqual((await request).status_code, 409)
        self.assertNotIn(self.task_id, self.tasks.jobs)
        self.assertEqual(self.tasks.get(self.actor, self.task_id)['stages'], before['stages'])

    async def test_two_simultaneous_requests_only_one_changes_one_node(self):
        await self.prepare()
        await self.run_stage('development')
        before = await self.get('/flow-nodes')
        await self.client.post(self.path+'/messages', json={'content': '补充空值处理'})
        self.gate.clear()
        responses = await asyncio.gather(self.rerun('product'), self.rerun('acceptance'))
        success, conflict = sorted(responses, key=lambda r: r.status_code)
        self.assertEqual([success.status_code, conflict.status_code], [200, 409])
        self.assertEqual(conflict.json()['detail']['message'], '节点正在执行中，请等待执行完成')
        record = success.json()['data']
        self.assertEqual(record['status'], 'RUNNING')
        self.assertEqual(record['message']['role'], 'system')
        self.assertEqual(record['reexecuteTime'], record['message']['createTime'])
        current = await self.get('/flow-nodes')
        self.assertEqual(current['runningCount'], 1)
        children = current['list'][0]['children']
        i = next(i for i, n in enumerate(children) if n['nodeId'] == record['nodeId'])
        self.assertEqual(record['message']['content'], '已发起重新执行：' + children[i]['nodeName'])
        self.assertEqual(children[i]['reexecuteFlag'], 1)
        self.assertIsNone(children[i]['endTime'])
        self.assertEqual((await self.rerun(record['nodeId'])).json()['detail']['code'], 'NODE_NOT_EXECUTABLE')
        self.assertEqual((await self.rerun('release')).json()['detail']['code'], 'NODE_NOT_EXECUTABLE')
        children[i] = before['list'][0]['children'][i]
        self.assertEqual(current['list'], before['list'])
        await self.client.post(self.path+'/messages', json={'content': '执行期间的新消息'})
        self.gate.set()
        await self.tasks.jobs[self.task_id]
        self.assertIn('补充空值处理', self.calls[-1])
        self.assertNotIn('执行期间的新消息', self.calls[-1])
        after = await self.get('/flow-nodes')
        node = after['list'][0]['children'][i]
        self.assertEqual((after['runningCount'], node['status'], node['reexecuteFlag']), (0, 'SUCCESS', 0))
        self.assertIsNotNone(node['endTime'])
        self.assertEqual(after['list'][1:], before['list'][1:])
        self.assertEqual([m['role'] for m in (await self.get('/messages'))['list']], ['user','system','user'])

    async def test_failure_parent_only_and_retry(self):
        self.status = 'failed'
        await self.run_stage('analysis', 'product')
        children = (await self.get('/flow-nodes'))['list'][0]['children']
        self.assertEqual(children[0]['status'], 'FAILED')
        self.assertEqual((await self.rerun('analysis')).status_code, 200)
        await self.tasks.jobs[self.task_id]
        parent = (await self.get('/flow-nodes'))['list'][0]
        self.assertEqual(parent['children'], children)
        self.assertEqual((parent['status'], parent['reexecuteFlag']), ('FAILED', 0))
        self.status = 'completed'
        self.assertEqual((await self.rerun('product')).status_code, 200)
        await self.tasks.jobs[self.task_id]
        self.assertEqual((await self.get('/flow-nodes'))['list'][0]['children'][0]['status'], 'SUCCESS')

    async def test_start_and_transaction_failure_restore_and_retry(self):
        await self.run_stage('analysis', 'product')
        before = self.tasks.get('alice', self.task_id)
        self.tasks.db.execute("""CREATE FUNCTION fail_write() RETURNS trigger LANGUAGE plpgsql AS
            $$ BEGIN RAISE EXCEPTION 'internal'; END $$;
            CREATE TRIGGER reject BEFORE INSERT ON t_dev_task_message
            FOR EACH ROW EXECUTE FUNCTION fail_write()""")
        self.assertEqual((await self.rerun('product')).status_code, 503)
        self.assertEqual(self.tasks.get('alice', self.task_id), before)
        self.assertEqual((await self.get('/messages'))['total'], 0)
        self.tasks.db.execute('DROP TRIGGER reject ON t_dev_task_message')
        with patch.object(self.tasks, '_launch', side_effect=RuntimeError('failed')):
            res = await self.rerun('product')
        self.assertEqual(res.json()['detail']['message'], '重新执行发起失败，请重试')
        self.assertEqual(self.tasks.get('alice', self.task_id), before)
        self.assertEqual((await self.get('/messages'))['total'], 1)
        self.assertEqual((await self.rerun('product')).status_code, 200)
        await self.tasks.jobs[self.task_id]

    async def test_design_retry_uses_edited_or_cleared_instruction_without_changing_chat(self):
        await self.run_stage('analysis', 'product')
        chat = '排查开发任务失败原因'
        await self.client.post(self.path + '/messages', json={'content': chat})
        url = self.path + '/flow-nodes/product/reexecute'
        for invalid in ('字' * 20001, '包含\0空字符'):
            self.assertEqual((await self.client.post(url, json={'instruction': invalid})).status_code, 422)
        edited = '增加导出功能\n说明权限要求'
        for value in (edited, ''):
            response = await self.client.post(url, json={'instruction': value})
            self.assertEqual(response.status_code, 200, response.text)
            await self.tasks.jobs[self.task_id]
            self.assertIn(f'本轮补充：{value}\n', self.calls[-1])
            self.assertNotIn(chat, self.calls[-1])
        self.assertEqual((await self.rerun('product')).status_code, 200)
        await self.tasks.jobs[self.task_id]
        attempts = self.tasks.get(self.actor, self.task_id)['stages'][0]['steps'][0]['attempts']
        self.assertEqual([a['instruction'] for a in attempts], ['', edited, '', chat])

    async def test_reexecute_reads_current_managed_template_and_preserves_previous_snapshots(self):
        await self.prepare()
        for i, code in enumerate(('product', 'technical', 'acceptance')):
            self.templates[code] = f'重跑要求 {code}'
            before = self.tasks.get('alice', self.task_id)['stages'][0]['steps'][i]['attempts'][0]
            self.assertEqual((await self.rerun(code)).status_code, 200)
            await self.tasks.jobs[self.task_id]
            original, retry = self.tasks.get('alice', self.task_id)['stages'][0]['steps'][i]['attempts']
            self.assertEqual(original, before)
            self.assertEqual(retry['prompt_snapshot']['template'], self.templates[code])
            self.assertIn(self.templates[code], self.calls[-1])

    async def test_retry_final_analysis_unlocks_first_development_step(self):
        await self.run_stage('analysis', 'product')
        await self.run_stage('analysis', 'technical')
        self.status = 'failed'
        await self.run_stage('analysis', 'acceptance')
        self.assertNotIn('sub_stages', self.tasks.get(self.actor, self.task_id)['stages'][1])
        self.status = 'completed'
        self.assertEqual((await self.rerun('acceptance')).status_code, 200)
        await self.tasks.jobs[self.task_id]
        task = self.tasks.get(self.actor, self.task_id)
        self.assertEqual(task['current_stage'], 'development')
        self.assertEqual(task['stages'][0]['status'], 'completed')
        self.assertNotIn('sub_stages', task['stages'][1])
        # 独立补跑完成后已无默认设计步骤，省略步骤不能意外重跑产品设计。
        response = await self.client.post(f'/api/v1/development/tasks/{self.task_id}/run',
                                          json={'stage': 'analysis', 'expected_revision': task['revision']})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.tasks.get(self.actor, self.task_id), task)
        await self.run_stage('development')
        self.assertEqual(self.tasks.get(self.actor, self.task_id)['current_stage'], 'testing')

    async def test_independent_retry_uses_last_valid_document_after_upstream_failure(self):
        await self.prepare()
        self.status = 'failed'
        await self.rerun('product')
        await self.tasks.jobs[self.task_id]
        self.status = 'completed'
        self.assertEqual((await self.rerun('technical')).status_code, 200)
        await self.tasks.jobs[self.task_id]
        task = self.tasks.get('alice', self.task_id)
        self.assertEqual(task['stages'][0]['steps'][1]['attempts'][-1]['input_document']['source_attempt'], 1)
        self.assertEqual(task['stages'][0]['steps'][2]['status'], 'completed')
        self.assertEqual(task['stages'][0]['steps'][0]['status'], 'failed')

    async def test_cancel_restart_and_release_gate(self):
        await self.prepare()
        await self.run_stage('development')
        await self.run_stage('testing')
        await self.run_stage('release')
        self.assertEqual((await self.rerun('release')).status_code, 400)
        self.assertEqual((await self.rerun('release', '?confirm_release=true')).status_code, 200)
        await self.tasks.jobs[self.task_id]
        self.assertEqual((await self.rerun('development')).status_code, 409)
        self.assertEqual((await self.rerun('dev_coding')).status_code, 409)
        # 即使存量记录显示测试完成，也不能发布测试之后才交付的版本。
        raw = self.tasks._get(self.actor, self.task_id)
        raw['stages'][2]['attempts'][-1]['started_at'] = '2020-01-01'
        self.tasks._save(raw)
        self.assertEqual((await self.rerun('release', '?confirm_release=true')).status_code, 409)
        self.gate.clear()
        await self.rerun('product')
        interrupted = self.tasks._get('alice', self.task_id)
        await self.tasks.cancel('alice', self.task_id)
        node = (await self.get('/flow-nodes'))['list'][0]['children'][0]
        self.assertEqual((node['status'], node['reexecuteFlag']), ('FAILED', 0))
        self.tasks._save(interrupted)
        await self.tasks.close()
        self.open_service()
        tree = await self.get('/flow-nodes')
        self.assertEqual(tree['runningCount'], 0)
        node = tree['list'][0]['children'][0]
        self.assertEqual((node['status'], node['reexecuteFlag']), ('FAILED', 0))
        self.assertEqual(tree['list'][0]['status'], 'SUCCESS')

    async def test_legacy_document_and_rerun_keep_distinct_names_and_downloads(self):
        old, new = '产品设计文档.md', '测试任务_产品文档.md'
        task = self.tasks._get(self.actor, self.task_id)
        task['name'] = '测试任务'
        step, technical, _ = task['stages'][0]['steps']
        first = dict(number=1, status='completed', document_markdown='# 旧版\n', finished_at='2025-01-01',
                     started_at='2025-01-01', events=[], prompt_snapshot={'rendered': '历史提示词'})
        step.update(filename=old, status='completed', attempts=[first])
        technical['filename'] = '技术方案.md'
        self.tasks._save(task)
        folder = self.config.development_root / self.task_id / 'documents' / 'product'
        (folder / '1').mkdir(parents=True)
        original = folder / '1' / old
        original.write_text(first['document_markdown'])
        before = self.tasks.get(self.actor, self.task_id)['stages'][0]['steps']
        self.assertEqual([s['filename'] for s in before[:2]], [old, '测试任务_技术方案.md'])
        self.assertEqual(analysis_input(task, 1)['filename'], old)
        self.assertEqual((await self.rerun('product')).status_code, 200)
        await self.tasks.jobs[self.task_id]
        self.assertIn('本阶段输出文件名：' + new, self.calls[-1])
        self.assertEqual(original.read_text(), first['document_markdown'])
        self.assertFalse((folder / '2').exists())
        await self.tasks.close()
        self.open_service()
        raw = self.tasks._get(self.actor, self.task_id)
        self.assertEqual(raw['stages'][0]['steps'][0]['attempts'][0], first)
        self.assertEqual(analysis_input(raw, 1)['filename'], new)
        step = self.tasks.get(self.actor, self.task_id)['stages'][0]['steps'][0]
        self.assertEqual(step['filename'], new)
        self.assertEqual([a['filename'] for a in step['attempts']], [old, new])
        for number, (name, text) in enumerate(((old, '# 旧版\n'), (new, '# 设计\n')), 1):
            url = f'/api/v1/development/tasks/{self.task_id}/analysis/product/documents/{number}'
            response = await self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(unquote(response.headers['content-disposition'].split("''")[1]), name)
            self.assertEqual(response.text, text)

    async def test_workspace_file_routes_removed(self):
        for suffix in ('/files', '/files/doc-product-1/download'):
            response = await self.client.get(self.path + suffix)
            self.assertEqual(response.status_code, 404)

    async def test_remote_execution_never_collects_backend_files(self):
        await self.prepare()
        (self.folder/'示例.bin').write_bytes(b'\x00\xffsample')
        (self.folder/'sensitive.txt').write_text('local-only')
        (self.folder/'link').symlink_to(self.config.development_root/'tasks.sqlite3')
        await self.run_stage('development')
        await self.run_stage('testing')
        rows = self.tasks.db.execute(
            'SELECT file_path, content FROM t_dev_task_file WHERE requirement_id=%s', (self.task_id,)
        ).fetchall()
        self.assertEqual(rows, [])

    async def test_workspace_access_denied(self):
        self.actor = 'bob'
        for method, suffix, data in [('GET', '/flow-nodes', None), ('GET', '/messages', None),
                                    ('POST', '/messages', {'content':'x'}),
                                    ('POST', '/flow-nodes/product/reexecute', None)]:
            response = await self.client.request(method, self.path + suffix, json=data)
            self.assertEqual(response.status_code, 404)
        self.app.dependency_overrides.pop(require_user)
        self.assertEqual((await self.client.get(self.path+'/messages')).status_code, 401)
