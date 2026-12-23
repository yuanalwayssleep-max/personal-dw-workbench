"""仓库管理与异步同步回归，数据库使用隔离schema，Git内容使用本地确定性夹具。"""
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from cryptography.fernet import Fernet
from pydantic import SecretStr
from uuid import uuid4
import subprocess
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from app.core.config import settings
from app.core.database import Base, engine, get_db
from app.main import create_app
from app.modules.code_repository.models import CodeRepo, CodeRepoNote
from app.modules.knowledge.models import KnowledgeNote
from app.modules.auth.router import require_user
from app.modules.code_repository.schemas import CodeRepoCreate
from app.modules.code_repository.sync import CodeRepoSyncService, SyncFailure
from app.core.credentials import decrypt


class CodeRepoTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.schema = 'test_code_repo_' + uuid4().hex
        with engine.begin() as conn:
            conn.exec_driver_sql(f'CREATE SCHEMA {self.schema}')
        self.engine = create_engine(settings.database_url, connect_args={'options': f'-csearch_path={self.schema}'})
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.manager = CodeRepoSyncService(self.sessions)
        self.credential_config = settings.model_copy(update={
            'code_dev_encryption_key': SecretStr(Fernet.generate_key().decode()), 'github_access_token': None})
        self.manager.service.config = self.credential_config
        from app.modules.code_repository.router import service
        config_patch = patch.object(service, 'config', self.credential_config)
        config_patch.start()
        self.addCleanup(config_patch.stop)
        self.app = create_app()
        self.app.state.code_repo_sync = self.manager
        self.app.dependency_overrides[require_user] = lambda: None
        def database():
            with self.sessions() as db:
                yield db
        self.app.dependency_overrides[get_db] = database
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url='http://test')

    async def asyncTearDown(self):
        self.manager.close()
        await self.client.aclose()
        self.engine.dispose()
        with engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA {self.schema} CASCADE')

    async def create(self, suffix='one'):
        response = await self.client.post('/api/v1/code-repo', json={
            'repoUrl': f'https://example.com/{suffix}/', 'projectDesc': '项目描述'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['data']

    @staticmethod
    def fake_clone(url, branch, root, token=''):
        root.mkdir()
        (root / 'main.py').write_text('print("example")')
        (root / 'README.md').write_text('# 仓库说明')
        (root / 'image.png').write_bytes(b'image')
        (root / 'large.sql').write_bytes(b'x' * (1024 * 1024 + 1))
        (root / 'binary.py').write_bytes(b'\x00invalid')
        (root / 'invalid.py').write_bytes(b'\xff\xfe')
        (root / 'link.py').symlink_to('/etc/passwd')
        for name in ['.git', 'node_modules', 'target', 'dist']:
            (root / name).mkdir()
            (root / name / 'ignored.py').write_text('ignored')

    async def sync_once(self, repo_id):
        with patch.object(self.manager, 'clone', side_effect=self.fake_clone):
            response = await self.client.post(f'/api/v1/code-repo/{repo_id}/sync')
            self.assertEqual(response.status_code, 202, response.text)
            self.assertEqual(response.json()['data']['syncStatus'], 'SYNCING')
            # 单线程屏障：前一个已提交任务执行完成之后才返回。
            self.manager.executor.submit(lambda: None).result(timeout=5)

    async def test_sync_trace_survives_executor_and_is_cleared(self):
        from app.core.logging import request_id
        row = await self.create('trace-secret')
        with self.assertLogs('uvicorn.error.workbench', 'INFO') as logs:
            await self.sync_once(row['id'])
        self.assertEqual(len({entry.request_id for entry in logs.records}), 1)
        self.assertNotEqual(logs.records[0].request_id, '-')
        self.assertIn('component=repository', str(logs.output))
        self.assertIn('status=success', str(logs.output))
        self.assertNotIn('trace-secret', str(logs.output))
        self.assertEqual(self.manager.executor.submit(request_id.get).result(timeout=5), '-')

    async def test_crud_normalization_validation_and_pagination(self):
        row = await self.create()
        self.assertEqual(row['repoUrl'], 'https://example.com/one')
        self.assertEqual((row['defaultBranch'], row['syncStatus']), ('main', 'WAITING'))
        duplicate = await self.client.post('/api/v1/code-repo', json={
            'repoUrl': ' https://EXAMPLE.com/one/ ', 'projectDesc': '重复'})
        self.assertEqual(duplicate.status_code, 409)
        for values in ({'repoUrl': 'file:///etc'}, {'repoUrl': 'https://user:password@example.com/repo'},
                {'projectDesc': '  '}, {'defaultBranch': '-invalid'}, {'defaultBranch': 'a..b'}):
            response = await self.client.post('/api/v1/code-repo', json={
                'repoUrl': 'https://example.com/two', 'projectDesc': '描述', **values})
            self.assertEqual(response.status_code, 400, response.text)
        await self.create('two')
        response = await self.client.get('/api/v1/code-repo', params={'keyword': 'example.com', 'size': 1})
        self.assertEqual(response.json()['data']['total'], 2)
        self.assertEqual(len(response.json()['data']['list']), 1)
        edited = await self.client.put(f"/api/v1/code-repo/{row['id']}", json={'projectDesc': '新描述', 'defaultBranch': 'dev'})
        self.assertEqual(edited.json()['data']['syncStatus'], 'WAITING')
        edited = await self.client.put(f"/api/v1/code-repo/{row['id']}", json={'projectDesc': '只改描述'})
        self.assertEqual(edited.json()['data']['defaultBranch'], 'dev')
        self.assertEqual((await self.client.delete('/api/v1/code-repo/999999')).status_code, 404)

    async def test_sync_replace_filter_and_delete_keep_unrelated_notes(self):
        row = await self.create()
        with self.sessions() as db:
            db.add(KnowledgeNote(title='手工笔记', note_type='manual', content='正文', source_type='manual'))
            db.commit()
        await self.sync_once(row['id'])
        with self.sessions() as db:
            self.assertEqual(db.get(CodeRepo, row['id']).sync_status, 'SUCCESS')
            self.assertIsNotNone(db.get(CodeRepo, row['id']).last_sync_time)
            paths = set(db.scalars(select(CodeRepoNote.file_path)))
            self.assertEqual(paths, {'', 'main.py', 'README.md'})
            self.assertEqual(db.scalar(select(func.count()).select_from(KnowledgeNote)), 4)
        await self.sync_once(row['id'])
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(KnowledgeNote)), 4)
        with patch.object(self.manager.service, 'clear_notes', side_effect=RuntimeError('storage')):
            with self.sessions() as db:
                with self.assertRaises(HTTPException) as error:
                    self.manager.service.remove(db, row['id'])
                self.assertEqual(error.exception.status_code, 500)
                self.assertIsNotNone(db.get(CodeRepo, row['id']))
        response = await self.client.delete(f"/api/v1/code-repo/{row['id']}")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b'')
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(KnowledgeNote)), 1)
            self.assertEqual(db.scalar(select(func.count()).select_from(CodeRepoNote)), 0)

    async def test_failure_rolls_back_old_note_cleanup_and_temp_is_removed(self):
        row = await self.create()
        await self.sync_once(row['id'])
        seen = []
        def clone(url, branch, root, token=''):
            seen.append(root.parent)
            self.fake_clone(url, branch, root)
        def fail_write(db, repo, files, now):
            self.manager.service.clear_notes(db, repo.id)
            raise RuntimeError('write failed')
        with patch.object(self.manager, 'clone', side_effect=clone), \
                patch.object(self.manager.service, 'replace_notes', side_effect=fail_write):
            response = await self.client.post(f"/api/v1/code-repo/{row['id']}/sync")
            self.assertEqual(response.status_code, 202)
            self.manager.executor.submit(lambda: None).result(timeout=5)
        self.assertFalse(seen[0].exists())
        with self.sessions() as db:
            self.assertEqual(db.get(CodeRepo, row['id']).sync_status, 'FAILED')
            self.assertEqual(db.scalar(select(func.count()).select_from(CodeRepoNote)), 3)
            self.assertEqual(db.scalar(select(func.count()).select_from(KnowledgeNote)), 3)

    async def test_recovery_skips_live_and_queued_sync_and_ignores_late_success(self):
        rows = [await self.create(str(i)) for i in range(2)]
        entered, release = Event(), Event()

        def clone(*args):
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test timed out')
            self.fake_clone(*args)

        other = CodeRepoSyncService(self.sessions)
        self.addCleanup(other.close)
        with patch.object(self.manager, 'clone', side_effect=clone):
            try:
                for row in rows:
                    response = await self.client.post(f"/api/v1/code-repo/{row['id']}/sync")
                    self.assertEqual(response.status_code, 202)
                self.assertTrue(entered.wait(2))
                other.recover_interrupted()
                with self.sessions.begin() as db:
                    self.assertEqual(list(db.scalars(select(CodeRepo.sync_status))), ['SYNCING'] * 2)
                    # 模拟旧执行丢失连接后出现一轮新同步。
                    first = db.get(CodeRepo, rows[0]['id'])
                    old = first.updated_time
                    first.updated_time += timedelta(seconds=1)
                self.manager._failed(rows[0]['id'], old, '迟到的失败')
            finally:
                release.set()
                self.manager.executor.submit(lambda: None).result(timeout=5)
        with self.sessions() as db:
            self.assertEqual(db.get(CodeRepo, rows[0]['id']).sync_status, 'SYNCING')
            self.assertEqual(db.get(CodeRepo, rows[1]['id']).sync_status, 'SUCCESS')
            self.assertIsNone(db.scalar(select(CodeRepoNote).where(CodeRepoNote.repo_id == rows[0]['id'])))
        other.recover_interrupted()
        with self.sessions() as db:
            self.assertEqual(db.get(CodeRepo, rows[0]['id']).sync_status, 'FAILED')
        await self.sync_once(rows[0]['id'])

    async def test_submission_failure_releases_owner_and_slot(self):
        row = await self.create()
        for _ in range(3):
            with self.sessions() as db, patch.object(self.manager.executor, 'submit', side_effect=RuntimeError('关闭')):
                with self.assertRaisesRegex(RuntimeError, '关闭'):
                    self.manager.start(db, row['id'])
                self.assertEqual(db.get(CodeRepo, row['id']).fail_reason, '同步任务启动失败')
        await self.sync_once(row['id'])

    async def test_bounded_queue_and_sync_conflicts(self):
        rows = [await self.create(str(i)) for i in range(3)]
        entered, release = Event(), Event()
        def clone(url, branch, root, token=''):
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test timed out')
            self.fake_clone(url, branch, root)
        with patch.object(self.manager, 'clone', side_effect=clone):
            try:
                self.assertEqual((await self.client.post(f"/api/v1/code-repo/{rows[0]['id']}/sync")).status_code, 202)
                self.assertTrue(entered.wait(2))
                self.assertEqual((await self.client.post(f"/api/v1/code-repo/{rows[0]['id']}/sync")).status_code, 409)
                self.assertEqual((await self.client.delete(f"/api/v1/code-repo/{rows[0]['id']}")).status_code, 409)
                self.assertEqual((await self.client.put(f"/api/v1/code-repo/{rows[0]['id']}", json={'projectDesc':'修改'})).status_code, 409)
                self.assertEqual((await self.client.post(f"/api/v1/code-repo/{rows[1]['id']}/sync")).status_code, 202)
                self.assertEqual((await self.client.post(f"/api/v1/code-repo/{rows[2]['id']}/sync")).status_code, 409)
            finally:
                release.set()
                self.manager.executor.submit(lambda: None).result(timeout=5)
        with self.sessions() as db:
            self.assertEqual(db.get(CodeRepo, rows[2]['id']).sync_status, 'WAITING')

    async def test_ddl_matches_models_and_is_repeatable(self):
        from sqlalchemy import inspect
        script = (Path(__file__).resolve().parents[2] / 'sql/postgresql/schema/create_code_repo.sql').read_text()
        script = script.replace('BEGIN;', '').replace('COMMIT;', '')
        with self.engine.begin() as conn:
            # 在隔离库模拟项目表尚未关联仓库的旧版本，再验证增量迁移。
            conn.exec_driver_sql('ALTER TABLE t_project_workspace DROP COLUMN repo_id')
            conn.exec_driver_sql('DROP TABLE t_git_repo_note_rel, t_git_repo')
            conn.exec_driver_sql(script)
            conn.exec_driver_sql(script)
            from app.core.schema import _project_repo
            _project_repo(conn)
            _project_repo(conn)
            inspector = inspect(conn)
            fk = next(k for k in inspector.get_foreign_keys('t_project_workspace')
                      if k['constrained_columns'] == ['repo_id'])
            self.assertEqual((fk['referred_table'], fk['options']['ondelete']), ('t_git_repo', 'SET NULL'))
            for cls in (CodeRepo, CodeRepoNote):
                columns = inspector.get_columns(cls.__tablename__)
                self.assertEqual({c['name'] for c in columns}, set(cls.__table__.c.keys()))
                self.assertTrue(all(c['comment'] for c in columns))

    async def test_repository_credentials_replace_keep_clear_and_sync(self):
        token = 'unit-test-repository-token'
        response = await self.client.post('/api/v1/code-repo', json={
            'repoUrl': 'https://github.com/example/private.git', 'projectDesc': '私有仓库',
            'defaultBranch': 'main', 'accessToken': token})
        self.assertEqual(response.status_code, 200, response.text)
        row = response.json()['data']
        self.assertTrue(row['hasAccessToken'])
        self.assertNotIn(token, response.text)
        with self.sessions() as db:
            ciphertext = db.get(CodeRepo, row['id']).access_token
            self.assertNotEqual(ciphertext, token)
            self.assertEqual(decrypt(self.credential_config, ciphertext), token)
        response = await self.client.put(f"/api/v1/code-repo/{row['id']}", json={'projectDesc': '保留凭据', 'accessToken': ''})
        self.assertTrue(response.json()['data']['hasAccessToken'])
        with patch.object(self.manager, 'clone', side_effect=self.fake_clone) as clone:
            await self.client.post(f"/api/v1/code-repo/{row['id']}/sync")
            self.manager.executor.submit(lambda: None).result(timeout=5)
            self.assertEqual(clone.call_args.args[3], token)
        with self.sessions() as db:
            self.assertEqual(db.get(CodeRepo, row['id']).sync_status, 'SUCCESS')
            self.assertEqual(db.get(CodeRepo, row['id']).access_token, ciphertext)
        response = await self.client.put(f"/api/v1/code-repo/{row['id']}", json={'projectDesc': '替换凭据', 'accessToken': 'new-test-token'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('new-test-token', response.text)
        with self.sessions() as db:
            self.assertEqual(decrypt(self.credential_config, db.get(CodeRepo, row['id']).access_token), 'new-test-token')
        response = await self.client.get('/api/v1/code-repo')
        self.assertNotIn('access_token', response.text)
        self.assertNotIn('new-test-token', response.text)
        response = await self.client.put(f"/api/v1/code-repo/{row['id']}", json={'projectDesc': '清除凭据', 'clearAccessToken': True})
        self.assertFalse(response.json()['data']['hasAccessToken'])
        with self.sessions() as db:
            self.assertIsNone(db.get(CodeRepo, row['id']).access_token)

    async def test_credential_validation_and_missing_key_do_not_create(self):
        for url, token, clear in [('https://github.com/test/repo', 'invalid token', False),
                ('http://github.com/test/repo', 'token', False),
                ('https://example.com/test/repo', 'token', False),
                ('https://github.com/test/repo', 'token', True)]:
            response = await self.client.post('/api/v1/code-repo', json={
                'repoUrl': url, 'projectDesc': 'test', 'accessToken': token, 'clearAccessToken': clear})
            self.assertEqual(response.status_code, 400, response.text)
        self.credential_config.code_dev_encryption_key = None
        response = await self.client.post('/api/v1/code-repo', json={
            'repoUrl': 'https://github.com/test/repo', 'projectDesc': 'test', 'accessToken': 'fake-test-token'})
        self.assertEqual(response.status_code, 503)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(CodeRepo)), 0)

    async def test_credentials_migration_preserves_legacy_repository(self):
        row = await self.create()
        migration = (Path(__file__).resolve().parents[2]/'sql/postgresql/migrations/add_code_repo_credentials.sql').read_text()
        with self.engine.begin() as connection:
            connection.exec_driver_sql('ALTER TABLE t_git_repo DROP COLUMN access_token')
            connection.exec_driver_sql(migration)
            connection.exec_driver_sql(migration)
        response = await self.client.get('/api/v1/code-repo')
        saved = response.json()['data']['list'][0]
        self.assertEqual(saved['id'], row['id'])
        self.assertFalse(saved['hasAccessToken'])

    async def test_recover_interrupted_and_clone_errors(self):
        row = await self.create()
        with self.sessions() as db:
            db.get(CodeRepo, row['id']).sync_status = 'SYNCING'
            db.commit()
        self.manager.recover_interrupted()
        with self.sessions() as db:
            self.assertEqual(db.get(CodeRepo, row['id']).fail_reason, '同步中断')
        for error, message in [(subprocess.TimeoutExpired('git', 600), '拉取超时'),
                (subprocess.CalledProcessError(1, 'git', stderr=b'fatal: Remote branch dev not found'), '分支不存在')]:
            with patch('app.modules.code_repository.sync.subprocess.run', side_effect=error):
                with self.assertRaises(SyncFailure) as failure:
                    self.manager.clone('https://example.com/repo', 'main', Path('/unused'))
                self.assertEqual(str(failure.exception), message)
