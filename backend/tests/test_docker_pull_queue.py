"""用独立 PostgreSQL schema 验证跨连接领取、查询、停机恢复和过期回写。"""
import asyncio
from threading import Event
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import sessionmaker

from app.core.database import engine, get_db
from app.main import create_app
from app.modules.image.pull_models import PullItem, PullTask
from app.modules.server.models import ExecutionServer
from app.modules.auth.router import require_user
from app.modules.image import service as docker_image_service
from app.modules.image.pull_queue import PullQueue
from app.workers.image_worker import DockerPullWorker

ROOT = '/api/v1/env/docker-image'


class QueueTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        schema = 'test_image_pull_' + uuid4().hex
        with engine.begin() as conn:
            conn.exec_driver_sql(f'CREATE SCHEMA {schema}')

        def drop():
            with engine.begin() as conn:
                conn.exec_driver_sql(f'DROP SCHEMA {schema} CASCADE')

        self.addCleanup(drop)
        self.engine = create_engine(engine.url, connect_args={'options': f'-c search_path={schema}'})
        self.addCleanup(self.engine.dispose)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        directory = Path(__file__).resolve().parents[2] / 'sql/postgresql'
        self.sql = (directory / 'schema/create_docker_image_pull.sql').read_text()
        self.assertIn(self.sql.strip(), (directory / 'init/schema.sql').read_text())
        with self.engine.begin() as conn:
            ExecutionServer.__table__.create(conn)
            conn.exec_driver_sql(self.sql)
            for i in (1, 2):
                conn.execute(ExecutionServer.__table__.insert().values(id=i, name=f'server-{i}', host='localhost'))
        self.app = create_app()

        def database():
            with self.sessions() as db:
                yield db

        self.app.dependency_overrides[get_db] = database
        self.app.dependency_overrides[require_user] = lambda: SimpleNamespace(id=15)
        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app=self.app),
                                                               base_url='http://queue'))

    async def submit(self, *keys, server=1):
        res = await self.client.post(ROOT + '/pull', json=dict(images=keys, serverId=server))
        self.assertEqual(res.status_code, 202, res.text)
        task = res.json()['data']
        self.assertEqual(task['status'], 'queued')
        return task['taskId']

    async def task(self, task_id):
        res = await self.client.get(f'{ROOT}/pull-tasks/{task_id}')
        return res.json()['data']

    async def test_two_workers_three_slots_reentry_and_partial_failure(self):
        reached, release = asyncio.Event(), asyncio.Event()
        executed, active = [], set()

        async def execute(sessions, claim):
            active.add(claim.item_id)
            executed.append((claim.item_id, len(active)))
            if len(active) == 3:
                reached.set()
            await release.wait()
            active.remove(claim.item_id)
            return dict(success=claim.key != 'redis', message='error' if claim.key == 'redis' else '')

        one, two = DockerPullWorker(self.sessions), DockerPullWorker(self.sessions)
        self.app.state.docker_pulls = one
        with patch.object(docker_image_service, 'execute', execute):
            first = await self.submit('nginx', 'redis', 'java', 'mysql', 'nodejs', 'python', 'postgresql')
            second = await self.submit('java', 'mysql', 'java', server=2)
            one.start()
            two.start()
            try:
                await asyncio.wait_for(reached.wait(), 5)
                # 新客户端无浏览器本地任务编号，从任务列表恢复进度。
                async with AsyncClient(transport=ASGITransport(app=self.app), base_url='http://again') as client:
                    data = (await client.get('/api/v1/env/docker-image/pull-tasks?activeOnly=true')).json()['data']
                    self.assertEqual(data['total'], 2)
                    self.assertEqual(sum(t['runningCount'] for t in data['list']), 3)
                    self.assertEqual(sum(t['queuedCount'] for t in data['list']), 6)
                    self.assertEqual(data['list'][0]['taskId'], second)
                release.set()
                async with asyncio.timeout(6):
                    while not (await self.task(second))['finishedAt'] or not (await self.task(first))['finishedAt']:
                        await asyncio.sleep(0.03)
            finally:
                await asyncio.gather(one.close(), two.close())
        self.assertEqual(max(n for _, n in executed), 3)
        self.assertEqual(len(executed), 9)
        self.assertEqual(len(set(i for i, _ in executed)), 9)
        result = await self.task(first)
        self.assertEqual((result['status'], result['successCount'], result['failCount']), ('partial_failed', 6, 1))
        self.assertEqual((await self.task(second))['status'], 'success')
        page = await self.client.get(ROOT + '/pull-tasks?serverId=1&status=partial_failed&pageSize=1')
        self.assertEqual(page.json()['data']['list'], [result])
        self.assertEqual((await self.client.get(ROOT + '/pull-tasks?activeOnly=true')).json()['data']['total'], 0)

    async def test_lease_expiry_and_idempotent_migration(self):
        task_id = await self.submit('python')
        with self.engine.begin() as conn:
            conn.exec_driver_sql(self.sql)
        first, second = PullQueue(self.sessions), PullQueue(self.sessions)
        claim = first.claim(1)
        self.assertTrue(first.renew(claim))
        self.assertIsNone(second.claim(1))
        self.assertIsNone(second.claim(2))
        with self.sessions.begin() as db:
            db.execute(update(PullItem).values(lease_until=func.timezone('UTC', func.now())))
        newer = second.claim(1)
        self.assertEqual(newer.item_id, claim.item_id)
        self.assertNotEqual(newer.token, claim.token)
        self.assertFalse(first.renew(claim))
        self.assertFalse(first.finish(claim, dict(success=False, message='expired')))
        self.assertTrue(second.finish(newer, dict(success=True, message='')))
        self.assertEqual((await self.task(task_id))['status'], 'success')
        self.assertEqual((await self.client.get(ROOT + '/pull-tasks/99999')).status_code, 404)

    async def test_shutdown_during_claim_returns_lease_without_starting_ssh(self):
        task_id = await self.submit('redis')
        worker = DockerPullWorker(self.sessions)
        loop = asyncio.get_running_loop()
        claimed, release = asyncio.Event(), Event()
        claim = worker.queue.claim

        def delayed_claim(slot):
            item = claim(slot)
            if item is not None:
                loop.call_soon_threadsafe(claimed.set)
                release.wait(5)
            return item

        with patch.object(worker.queue, 'claim', delayed_claim), patch.object(docker_image_service, 'execute') as run:
            worker.start()
            try:
                await asyncio.wait_for(claimed.wait(), 5)
            finally:
                # 领取事务已经提交，线程要等到 close 首次挂起后才能返回领取结果。
                loop.call_soon(release.set)
                await worker.close()
            run.assert_not_called()
        task = await self.task(task_id)
        self.assertEqual((task['status'], task['queuedCount'], task['runningCount']), ('queued', 1, 0))

    async def test_shutdown_waits_for_successful_writeback(self):
        task_id = await self.submit('redis')
        worker = DockerPullWorker(self.sessions)
        loop = asyncio.get_running_loop()
        writing, release = asyncio.Event(), Event()
        finish = worker.queue.finish
        result = dict(success=True, message='')

        def delayed_finish(claim, value):
            if value is not None:
                loop.call_soon_threadsafe(writing.set)
                release.wait(5)
            return finish(claim, value)

        with patch.object(worker.queue, 'finish', side_effect=delayed_finish) as save, \
                patch.object(docker_image_service, 'execute', return_value=result):
            worker.start()
            try:
                await asyncio.wait_for(writing.wait(), 5)
            finally:
                loop.call_soon(release.set)
                await worker.close()
            self.assertEqual(save.call_count, 1)
        self.assertEqual((await self.task(task_id))['status'], 'success')

    async def test_shutdown_requeues_without_replaying_completed_items(self):
        task_id = await self.submit('nodejs', 'mysql')
        queue = PullQueue(self.sessions)
        queue.finish(queue.claim(1), dict(success=True, message=''))
        started = asyncio.Event()

        async def block(*_):
            started.set()
            await asyncio.Event().wait()

        worker = DockerPullWorker(self.sessions)
        with patch.object(docker_image_service, 'execute', block):
            worker.start()
            try:
                await asyncio.wait_for(started.wait(), 5)
            finally:
                await worker.close()
        self.assertEqual([x['status'] for x in (await self.task(task_id))['items']], ['success', 'queued'])
        claim = PullQueue(self.sessions).claim(1)
        self.assertEqual(claim.key, 'mysql')
        queue.finish(claim, dict(success=True, message=''))
        self.assertEqual((await self.task(task_id))['status'], 'success')

    async def test_submission_rollback(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE t_env_image_pull_item ADD CHECK (image_key <> 'mysql')")
        res = await self.client.post(ROOT + '/pull', json=dict(serverId=1, images=['java', 'mysql']))
        self.assertEqual(res.status_code, 503)
        with self.sessions() as db:
            for model in (PullTask, PullItem):
                self.assertIsNone(db.scalar(select(model.id)))
