"""任务配置、定时策略和执行回写回归。所有测试数据位于隔离PostgreSQL schema。"""
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Thread
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch
from uuid import uuid4
import httpx
import psycopg
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from app.core.config import settings
from app.core.database import Base, engine, get_db
from app.main import create_app
from app.models.scheduled_task import TaskConfig, CronJob
from app.routers.auth import require_user
from app.services.cron_job_scheduler import CronJobScheduler
from app.services.task_cron import cron_trigger
from app.services.task_executor import TaskExecutor, ExecutionFailure


class ScheduledTaskTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.schema = 'test_scheduled_task_' + uuid4().hex
        with engine.begin() as conn:
            conn.exec_driver_sql(f'CREATE SCHEMA {self.schema}')
        self.engine = create_engine(settings.database_url, connect_args={'options': f'-csearch_path={self.schema}'})
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.executor = Mock(spec=TaskExecutor)
        self.manager = CronJobScheduler(self.sessions, executor=self.executor)
        self.app = create_app()
        self.app.state.cron_scheduler = self.manager
        self.app.dependency_overrides[require_user] = lambda: None
        def database():
            with self.sessions() as db:
                yield db
        self.app.dependency_overrides[get_db] = database
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url='http://test')

    async def asyncTearDown(self):
        await asyncio.to_thread(self.manager.close)
        await self.client.aclose()
        self.engine.dispose()
        with engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA {self.schema} CASCADE')

    async def task(self, **overrides):
        payload = {'taskName': uuid4().hex, 'taskType': 'SQL',
            'datasourceUrl': 'postgresql://example:password@localhost/test', 'sqlText': 'select 1', **overrides}
        response = await self.client.post('/api/task-config/create', json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['data']['id'], payload

    async def job(self, task_id, **overrides):
        payload = {'jobName': '测试策略', 'taskId': task_id, 'cronExpr': '0/5 * * * * *', **overrides}
        response = await self.client.post('/api/cron-job/create', json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['data']['id'], payload

    async def enable(self, job_id):
        response = await self.client.put(f'/api/cron-job/{job_id}/status', json={'status': 1})
        self.assertEqual(response.status_code, 200, response.text)

    async def test_task_crud_validation_options_and_reference_protection(self):
        task_id, payload = await self.task(taskName='订单SQL')
        response = await self.client.post('/api/task-config/create', json=payload)
        self.assertEqual(response.status_code, 409)
        for changes in ({'taskName': ''}, {'taskType': 'OTHER'}, {'sqlText': 'delete from task_config'},
                {'sqlText': 'select 1; select 2'}, {'sqlText': 'selective'}, {'datasourceUrl': ''},
                {'taskType': 'FETCH', 'fetchUrl': 'file:///etc/passwd'},
                {'taskType': 'FETCH', 'fetchUrl': 'https://example.com', 'httpMethod': 'POST'}):
            invalid = await self.client.post('/api/task-config/create', json={**payload, 'taskName': uuid4().hex, **changes})
            self.assertEqual(invalid.status_code, 422, invalid.text)
        edited = await self.client.put('/api/task-config/update', json={'id': task_id, **payload, 'description': '新描述'})
        self.assertEqual(edited.status_code, 200, edited.text)
        detail = await self.client.get(f'/api/task-config/{task_id}')
        self.assertEqual(detail.json()['data']['description'], '新描述')
        self.assertIsNone(detail.json()['data']['lastExecTime'])
        options = await self.client.get('/api/task-config/enabled-options')
        self.assertEqual(len(options.json()['data']), 1)
        job_id, _ = await self.job(task_id)
        self.assertEqual((await self.client.delete(f'/api/task-config/{task_id}')).status_code, 409)
        await self.client.put(f'/api/task-config/{task_id}/status', json={'status': 0})
        options = await self.client.get('/api/task-config/enabled-options')
        self.assertEqual(options.json()['data'], [])
        await self.enable(job_id)  # 已关联任务被停用后，仍允许启用策略。
        await self.client.delete(f'/api/cron-job/{job_id}')
        self.assertEqual((await self.client.delete(f'/api/task-config/{task_id}')).status_code, 200)
        self.assertEqual((await self.client.get(f'/api/task-config/{task_id}')).status_code, 404)

    async def test_cron_validation_and_registration_follows_edit_status_delete(self):
        task_id, _ = await self.task()
        for expression in ('abc', '* * * * *', '61 * * * * *', '0 0 0 * * 8'):
            response = await self.client.post('/api/cron-job/create', json={
                'jobName': '非法策略', 'taskId': task_id, 'cronExpr': expression})
            self.assertEqual(response.status_code, 422, response.text)
            self.assertIn('cron 表达式格式不正确', response.text)
        job_id, payload = await self.job(task_id)
        self.assertIsNone(self.manager.scheduler.get_job(str(job_id)))
        await self.enable(job_id)
        before = self.manager.scheduler.get_job(str(job_id))
        self.assertIsNotNone(before)
        response = await self.client.put('/api/cron-job/update', json={
            **payload, 'id': job_id, 'cronExpr': '0/10 * * * * *'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNot(before, self.manager.scheduler.get_job(str(job_id)))
        await self.client.put(f'/api/cron-job/{job_id}/status', json={'status': 0})
        self.assertIsNone(self.manager.scheduler.get_job(str(job_id)))
        await self.enable(job_id)
        await self.client.delete(f'/api/cron-job/{job_id}')
        self.assertIsNone(self.manager.scheduler.get_job(str(job_id)))

    async def test_success_failure_latest_result_and_disabled_task_skips_silently(self):
        task_id, _ = await self.task()
        first, _ = await self.job(task_id)
        second, _ = await self.job(task_id)
        await self.enable(first)
        await self.enable(second)
        self.manager.fire(first)
        self.executor.execute.assert_called_once()
        self.executor.execute.side_effect = ExecutionFailure('SQL失败' + 'x' * 1500)
        self.manager.fire(second)
        response = await self.client.get('/api/task-config/list', params={'size': 1})
        row = response.json()['data']['list'][0]
        self.assertEqual(row['lastExecStatus'], 'FAIL')
        self.assertEqual(len(row['lastError']), 1000)
        self.assertNotIn('datasourceUrl', row)
        before = (await self.client.get(f'/api/cron-job/{second}')).json()['data']
        await self.client.put(f'/api/task-config/{task_id}/status', json={'status': 0})
        self.manager.fire(second)
        after = (await self.client.get(f'/api/cron-job/{second}')).json()['data']
        self.assertEqual(after['status'], 1)
        self.assertEqual(after['lastExecTime'], before['lastExecTime'])
        self.assertEqual(self.executor.execute.call_count, 2)

    async def test_overlap_across_two_jobs_records_skip_and_releases_task_lock(self):
        task_id, _ = await self.task()
        first, _ = await self.job(task_id)
        second, _ = await self.job(task_id)
        await self.enable(first)
        await self.enable(second)
        entered, release = Event(), Event()
        def execute(task):
            entered.set()
            release.wait(5)
        self.executor.execute.side_effect = execute
        worker = Thread(target=self.manager.fire, args=(first,))
        worker.start()
        try:
            self.assertTrue(entered.wait(2))
            self.manager.fire(second)
            # 同一策略的后续触发也必须留下SKIP，旧执行结束不能覆盖它。
            self.manager.fire(first)
        finally:
            release.set()
            worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.executor.execute.call_count, 1)
        for job_id in (first, second):
            result = (await self.client.get(f'/api/cron-job/{job_id}')).json()['data']
            self.assertEqual(result['lastExecStatus'], 'SKIP')
            self.assertEqual(result['lastError'], '上次执行尚未结束，本次已跳过')
        self.executor.execute.side_effect = None
        self.manager.fire(first)
        self.assertEqual(self.executor.execute.call_count, 2)

    async def test_restart_loads_enabled_jobs_and_really_triggers(self):
        task_id, _ = await self.task(taskType='FETCH', fetchUrl='https://example.com/')
        job_id, _ = await self.job(task_id, cronExpr='* * * * * *')
        await self.enable(job_id)
        executed = Event()
        self.executor.execute.side_effect = lambda snapshot: executed.set()
        await asyncio.to_thread(self.manager.start)
        self.assertIsNotNone(self.manager.scheduler.get_job(str(job_id)))
        self.assertTrue(await asyncio.to_thread(executed.wait, 3))
        await asyncio.to_thread(self.manager.close)
        with self.sessions() as db:
            self.assertEqual(db.get(CronJob, job_id).last_exec_status, 'SUCCESS')
        restored = CronJobScheduler(self.sessions, executor=Mock(spec=TaskExecutor))
        try:
            await asyncio.to_thread(restored.start)
            self.assertIsNotNone(restored.scheduler.get_job(str(job_id)))
        finally:
            await asyncio.to_thread(restored.close)

    async def test_real_postgres_select_syntax_failure_and_read_only(self):
        executor = TaskExecutor()
        uri = settings.psycopg_database_url.get_secret_value()
        await asyncio.to_thread(executor.execute_sql, uri, 'select 1')
        with self.assertRaises(ExecutionFailure) as invalid:
            await asyncio.to_thread(executor.execute_sql, uri, 'select from')
        self.assertIn('42601', str(invalid.exception))
        with self.engine.begin() as conn:
            conn.exec_driver_sql('CREATE SEQUENCE test_no_write')
        with self.assertRaises(ExecutionFailure):
            await asyncio.to_thread(executor.execute_sql, uri, f"select nextval('{self.schema}.test_no_write')")

    async def test_http_results_and_timeout_errors_hide_sensitive_urls(self):
        executor = TaskExecutor()
        client_type = httpx.Client
        for status in (200, 404):
            transport = httpx.MockTransport(lambda request: httpx.Response(status, text='response'))
            with patch('app.services.task_executor.httpx.Client', return_value=client_type(transport=transport)):
                if status == 200:
                    executor.execute_fetch('https://example.com/?token=private')
                else:
                    with self.assertRaises(ExecutionFailure) as failure:
                        executor.execute_fetch('https://example.com/?token=private')
                    self.assertEqual(str(failure.exception), 'HTTP状态码：404')
        with patch('app.services.task_executor.httpx.Client', side_effect=httpx.ReadTimeout('private-token')):
            with self.assertRaises(ExecutionFailure) as failure:
                executor.execute_fetch('https://example.com/?token=private')
            self.assertNotIn('private', str(failure.exception))

    async def test_cron_weekdays_and_timezone(self):
        # 2026-12-14是周一；Spring的1表示周一，而APScheduler的0表示周一。
        trigger = cron_trigger('0 0 9 * * 1')
        next_time = trigger.get_next_fire_time(None, datetime(2026, 12, 13, tzinfo=timezone.utc))
        self.assertEqual((next_time.day, next_time.hour, next_time.weekday()), (14, 9, 0))
        for expression in ('0 0 9 * * 0', '0 0 9 * * 7', '0 0 9 * * SUN'):
            next_time = cron_trigger(expression).get_next_fire_time(None, datetime(2026, 12, 14, tzinfo=timezone.utc))
            self.assertEqual(next_time.weekday(), 6)

    async def test_both_api_prefixes_require_login(self):
        self.app.dependency_overrides.pop(require_user)
        for prefix in ('/api', '/api/v1'):
            for path in ('/task-config/list', '/cron-job/list'):
                response = await self.client.get(prefix + path)
                self.assertEqual(response.status_code, 401)

    async def test_ddl_is_repeatable_matches_columns_and_comments(self):
        from sqlalchemy import inspect
        script = (Path(__file__).resolve().parents[2] / 'sql/postgresql/create_scheduled_task.sql').read_text()
        script = script.replace('BEGIN;', '').replace('COMMIT;', '')
        with self.engine.begin() as conn:
            conn.exec_driver_sql('DROP TABLE cron_job, task_config')
            conn.exec_driver_sql(script)
            conn.exec_driver_sql(script)
            inspector = inspect(conn)
            for model in (TaskConfig, CronJob):
                columns = inspector.get_columns(model.__tablename__)
                self.assertEqual({column['name'] for column in columns}, set(model.__table__.c.keys()))
                self.assertTrue(all(column['comment'] for column in columns))
