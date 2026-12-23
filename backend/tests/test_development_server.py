"""REQ-000024 开发服务器关联，隔离 PostgreSQL，真实 API，不启动执行器。"""
import asyncio
from datetime import datetime, timezone
from pathlib import Path
import sys
import threading
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import Request
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, insert, update
from sqlalchemy.orm import Session

from app.core.deployment import initialize_workbench
from tests.workbench_postgres import isolated_schema
from app.core.database import Base, engine, get_db
from app.main import create_app
from app.modules.code_repository.models import CodeRepo
from app.modules.prompt.models import Prompt
from app.modules.server.models import ExecutionServer
from app.modules.auth.router import require_user
from app.modules.prompt.defaults import DEFAULT_PROMPTS
from app.modules.workbench.service import DevelopmentWorkbench

ROOT = '/api/v1/development/tasks'
CARD = dict(name='示例任务', requirement='只记录服务器', repo_id=10)


class DevelopmentServerTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.conn = engine.connect()
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.begin().rollback)
        schema = 'test_development_server_' + uuid4().hex
        self.conn.exec_driver_sql(f'CREATE SCHEMA {schema}')
        self.conn.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
        Base.metadata.create_all(self.conn, tables=[
            model.__table__ for model in (CodeRepo, ExecutionServer, Prompt)])
        self.conn.execute(insert(CodeRepo).values(id=10, repo_url='https://github.com/example/test',
                                                  project_desc='示例仓库', default_branch='main'))

        def database():
            with Session(self.conn, join_transaction_mode='create_savepoint') as db:
                yield db

        def login(request: Request):
            request.state.user_id = self.user

        self.user = 'alice'
        self.app = create_app()
        self.app.dependency_overrides[get_db] = database
        self.app.dependency_overrides[require_user] = login
        self.config = SimpleNamespace(workbench_schema=isolated_schema(self), development_root=Path(self.enterContext(TemporaryDirectory())))
        initialize_workbench(self.config.workbench_schema)
        self.open_workbench()
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url='http://test')
        self.addAsyncCleanup(self.client.aclose)

    def open_workbench(self):
        self.tasks = self.app.state.development = DevelopmentWorkbench(self.config)
        self.addAsyncCleanup(self.tasks.close)

    def server(self, name='dev-a', host='10.0.0.1', status=1):
        return self.conn.scalar(insert(ExecutionServer).values(name=name, host=host, status=status,
                                account='test-user', credential='never-return-this').returning(ExecutionServer.id))

    async def test_creation_queries_run_outside_event_loop(self):
        server_id = self.server()
        threads = []

        def record(conn, cursor, statement, *args):
            if 't_git_repo' in statement or 't_env_server' in statement:
                threads.append(threading.get_ident())

        event.listen(self.conn, 'before_cursor_execute', record)
        try:
            await self.create(server_id)
        finally:
            event.remove(self.conn, 'before_cursor_execute', record)
        self.assertGreaterEqual(len(threads), 2)
        self.assertNotIn(threading.get_ident(), threads)

    async def create(self, server_id):
        response = await self.client.post(ROOT, json=CARD | {'dev_server_id': server_id})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertNotIn('never-return-this', response.text)
        self.assertNotIn('test-user', response.text)
        return response.json()['data']

    async def test_required_strict_integer_unknown_deleted_and_forged_fields(self):
        servers = await self.client.get('/api/v1/sandbox-servers')
        self.assertEqual(servers.json()['data']['items'], [])
        for body in [CARD] + [CARD | {'dev_server_id': v} for v in
                              (None, 0, -1, 1.0, True, '1', '10.0.0.1', 2**63, [1])]:
            result = await self.client.post(ROOT, json=body)
            self.assertEqual(result.status_code, 400, result.text)
            self.assertEqual(result.json()['detail']['fields']['dev_server_id'], '请选择开发服务器')
        server_id = self.server()
        for field in ('dev_server_name', 'dev_server_exists'):
            result = await self.client.post(ROOT, json=CARD | {'dev_server_id': server_id, field: 'fake'})
            self.assertEqual(result.status_code, 422)
        self.assertEqual((await self.client.delete(f'/api/v1/sandbox-servers/{server_id}')).status_code, 204)
        for missing in (server_id, 999999):
            result = await self.client.post(ROOT, json=CARD | {'dev_server_id': missing})
            self.assertEqual(result.status_code, 400)
            detail = result.json()['detail']
            self.assertEqual((detail['code'], detail['message']), ('SERVER_NOT_FOUND', '所选服务器已不存在，请重新选择'))
        self.assertEqual((await self.client.get(ROOT)).json()['data']['total'], 0)

    async def test_managed_defaults_are_live_and_only_task_overrides_are_saved(self):
        settings = '/api/v1/setting/prompt'
        product = dict(catL1Id='analysis', catL2Id='product')
        ids = []
        for step, text in [('product', '产品甲'), ('product', '产品乙'), ('technical', '技术设计'), ('acceptance', '验收设计')]:
            added = await self.client.post(settings, json=product | dict(catL2Id=step, content=text))
            self.assertEqual(added.status_code, 201, added.text)
            ids.append(added.json()['data']['id'])
        self.conn.execute(update(Prompt).values(update_time=datetime(2025, 1, 1)))
        card = await self.create(self.server())
        path = ROOT + '/' + card['id']
        defaults = DEFAULT_PROMPTS | dict(product='产品乙', technical='技术设计', acceptance='验收设计')
        self.assertEqual(card['default_prompts'], defaults)
        self.assertEqual(card['prompt_templates'], defaults)
        saved = (await self.client.put(path + '/prompts', json={
            'prompts': defaults | {'product': '任务专用'}, 'expected_revision': card['revision']})).json()['data']
        self.assertEqual(self.tasks._get(self.user, card['id'])['prompt_templates'], {'product': '任务专用'})
        updated = await self.client.put(f'{settings}/{ids[0]}', json=product | {'content': '新版产品'})
        self.assertEqual(updated.status_code, 200)
        detail = (await self.client.get(path)).json()['data']
        self.assertEqual(detail['default_prompts']['product'], '新版产品')
        self.assertEqual(detail['prompt_templates'], saved['prompt_templates'])
        reset = (await self.client.put(path + '/prompts', json={
            'prompts': detail['default_prompts'], 'expected_revision': detail['revision']})).json()['data']
        self.assertEqual(reset['prompt_templates'], detail['default_prompts'])
        self.assertEqual(self.tasks._get(self.user, card['id'])['prompt_templates'], {})
        for prompt_id in (ids[0], ids[2]):
            self.assertEqual((await self.client.delete(f'{settings}/{prompt_id}')).status_code, 200)
        detail = (await self.client.get(path)).json()['data']
        self.assertEqual(detail['prompt_templates'], defaults | {'technical': DEFAULT_PROMPTS['technical']})

    async def test_coding_defaults_follow_latest_valid_coding_record(self):
        settings = '/api/v1/setting/prompt'
        coding_ids = []
        for code, text in [('CODING', '编码甲'), ('CODING', '编码乙'), ('DEV_PREPARE', '准备'), ('SELF_CHECK', '联调')]:
            added = await self.client.post(settings, json=dict(catL1Id='development', catL2Id=code, content=text))
            self.assertEqual(added.status_code, 201, added.text)
            if code == 'CODING':
                coding_ids.append(added.json()['data']['id'])
        self.conn.execute(update(Prompt).values(update_time=datetime(2025, 1, 1)))
        card = await self.create(self.server())
        self.assertEqual(card['default_prompts'], DEFAULT_PROMPTS | {'development': '编码乙'})
        self.assertEqual(card['prompt_templates'], card['default_prompts'])
        for prompt_id in coding_ids:
            self.assertEqual((await self.client.delete(f'{settings}/{prompt_id}')).status_code, 200)
        detail = (await self.client.get(ROOT + '/' + card['id'])).json()['data']
        self.assertEqual(detail['prompt_templates'], DEFAULT_PROMPTS)

    async def test_snapshot_survives_rename_restart_and_server_deletion(self):
        server_id = self.server(status=0)
        other = self.server('dev-b', '10.0.0.2')
        listed = (await self.client.get('/api/v1/sandbox-servers?pageSize=100')).json()['data']['items']
        self.assertEqual({s['id'] for s in listed}, {server_id, other})
        card = await self.create(server_id)
        self.assertTrue(card['dev_server_exists'])
        self.assertEqual(card['dev_server_name'], 'dev-a')
        path = '/api/v1/development/tasks/' + card['id']
        self.conn.execute(update(ExecutionServer).where(ExecutionServer.id == server_id).values(name='dev-a2'))
        await self.tasks.close()
        self.open_workbench()
        saved = (await self.client.get(path)).json()['data']
        self.assertEqual(saved, card)
        self.assertEqual((await self.client.delete(f'/api/v1/sandbox-servers/{server_id}')).status_code, 204)
        detail = (await self.client.get(path)).json()['data']
        self.assertEqual(detail, card | {'dev_server_exists': False})
        row = (await self.client.get(ROOT)).json()['data']['items'][0]
        self.assertFalse(row['dev_server_exists'])
        self.assertEqual((row['dev_server_id'], row['dev_server_name']), (server_id, 'dev-a'))
        self.assertEqual(self.tasks.db.execute('SELECT dev_server_id,dev_server_name FROM t_dev_task').fetchone(),
                         (server_id, 'dev-a'))
        changed = await self.client.put(path + '/deployment', json={
            'deployment_target': 'test', 'deployment_instructions': 'test-only', 'expected_revision': card['revision']})
        self.assertFalse(changed.json()['data']['dev_server_exists'])
        self.assertEqual(changed.json()['data']['dev_server_name'], 'dev-a')

    async def test_update_checks_owner_revision_and_preserves_other_fields(self):
        card = await self.create(self.server())
        target = self.server('   ', '10.0.0.2', status=0)
        path = ROOT + '/' + card['id']
        url = path + '/dev-server'
        change = dict(dev_server_id=target, expected_revision=card['revision'])
        self.user = 'bob'
        self.assertEqual((await self.client.put(url, json=change)).status_code, 404)
        self.user = 'alice'
        invalid = await self.client.put(url, json=change | {'dev_server_id': 888888})
        self.assertEqual(invalid.json()['detail']['code'], 'SERVER_NOT_FOUND')
        self.assertEqual((await self.client.get(path)).json()['data'], card)
        updated = (await self.client.put(url, json=change)).json()['data']
        self.assertEqual(updated, card | dict(dev_server_id=target, dev_server_name='10.0.0.2',
                                             revision=card['revision'] + 1, updated_at=updated['updated_at']))
        self.assertEqual((await self.client.put(url, json=change)).status_code, 409)
        self.assertEqual((await self.client.get(path)).json()['data'], updated)
        self.app.dependency_overrides.pop(require_user)
        self.assertEqual((await self.client.put(url, json=change)).status_code, 401)

    async def test_running_task_rejects_change_and_cancel_returns_server_state(self):
        card = await self.create(self.server())
        path = ROOT + '/' + card['id']
        target = self.server('dev-b', '10.0.0.2')

        async def fake_process(*args, **kwargs):
            await asyncio.Event().wait()

        self.tasks.orchestrator = SimpleNamespace(run=fake_process)
        with patch('app.modules.workbench.flow_context.CodeRepoService.credential', return_value=''):
            running = await self.client.post(path + '/run', json={
                'stage': 'analysis', 'expected_revision': card['revision']})
            self.assertTrue(running.json()['data']['dev_server_exists'])
            current = (await self.client.get(path)).json()['data']
            response = await self.client.put(path + '/dev-server', json={
                'dev_server_id': target, 'expected_revision': current['revision']})
            self.assertEqual(response.status_code, 409)
            cancelled = (await self.client.post(path + '/cancel')).json()['data']
        self.assertEqual(cancelled['status'], 'cancelled')
        self.assertTrue(cancelled['dev_server_exists'])
        self.assertEqual(cancelled['dev_server_id'], card['dev_server_id'])

    async def test_unbound_card_backfill(self):
        card = await self.create(self.server())
        task_id = card['id']
        # 模拟没有服务器绑定的存量 PostgreSQL 任务，验证补录后能重开。
        updated, = self.tasks.db.execute(
            "UPDATE t_dev_task SET dev_server_id=NULL,dev_server_name=NULL WHERE id=%s RETURNING updated_at",
            (task_id,)).fetchone()
        card["updated_at"] = updated.astimezone(timezone.utc).isoformat()
        path = f'{ROOT}/{task_id}'
        legacy = (await self.client.get(path)).json()['data']
        self.assertEqual(legacy, card | dict(dev_server_id=None, dev_server_name=None, dev_server_exists=False))
        request = {'expected_revision': legacy['revision']}
        url = path + '/dev-server'
        self.assertEqual((await self.client.put(url, json=request)).status_code, 400)
        request['dev_server_id'] = self.server('', '10.0.0.2')
        fixed = (await self.client.put(url, json=request)).json()['data']
        self.assertEqual(fixed['dev_server_name'], '10.0.0.2')
        self.assertTrue(fixed['dev_server_exists'])
        await self.tasks.close()
        self.open_workbench()
        self.assertEqual((await self.client.get(path)).json()['data'], fixed)
