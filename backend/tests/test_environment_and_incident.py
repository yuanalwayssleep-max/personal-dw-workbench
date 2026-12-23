"""隔离 PostgreSQL schema，使用独立会话核对提交结果。"""
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base, engine, get_db
from app.modules.environment.credentials import open_password
from app.main import create_app
from app.modules.auth.models import AuthSession, AuthUser, Permission, Role, RolePermission
from app.modules.auth.service import token_digest
from app.modules.company.models import Company
from app.modules.environment.models import WorkspaceEnvironment
from app.modules.knowledge.models import KnowledgeNote
from app.modules.sql_workspace.asset_models import SqlAsset


class WorkspaceTest(TestCase):
    def setUp(self):
        schema = 'test_workspace_' + uuid4().hex
        with engine.begin() as conn:
            conn.exec_driver_sql(f'CREATE SCHEMA {schema}')

        def cleanup():
            with engine.begin() as conn:
                conn.exec_driver_sql(f'DROP SCHEMA {schema} CASCADE')

        self.addCleanup(cleanup)
        isolated = create_engine(engine.url, connect_args={'options': f'-csearch_path={schema}'})
        self.addCleanup(isolated.dispose)
        Base.metadata.create_all(isolated)
        self.sessions = sessionmaker(isolated, autoflush=False)
        with self.sessions.begin() as db:
            db.add(Company(id=1, company_name='测试公司'))
            for i, role in enumerate(('admin', 'user'), 1):
                db.add(AuthUser(id=i, username=role, role=role, status='active', password_hash='unused'))
                db.flush()
                db.add(AuthSession(token_hash=token_digest(role), user_id=i,
                                   expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)))

        def database():
            with self.sessions() as db:
                yield db

        app = create_app()
        app.dependency_overrides[get_db] = database
        self.client = TestClient(app, headers={'Authorization': 'Bearer user'})
        self.addCleanup(self.client.close)


class EnvironmentPasswordTest(WorkspaceTest):
    path = '/api/v1/environments'
    body = dict(company_name='测试公司', environment_type='系统', environment_name='交易',
                network_mode='intranet', dialect='SQL', timezone='Asia/Shanghai')

    def setUp(self):
        super().setUp()
        # 本组验证已授权用户的凭据处理，隔离库需显式授予环境读写权限。
        with self.sessions.begin() as db:
            permissions = ('environment.read', 'environment.create', 'environment.update')
            db.add(Role(code='user', name='测试用户'))
            db.add_all(Permission(code=key) for key in permissions)
            db.flush()
            db.add_all(RolePermission(role_code='user', permission=key) for key in permissions)
        self.enterContext(patch.object(settings, 'code_dev_encryption_key', SecretStr(Fernet.generate_key().decode())))

    def test_responses_history_and_validation_hide_password(self):
        secret = uuid4().hex
        with self.assertLogs(level='INFO') as logs:
            for role in ('user', 'admin'):
                self.client.headers['Authorization'] = 'Bearer ' + role
                body = self.body | dict(environment_name=role, account_password=secret)
                created = self.client.post(self.path, json=body | dict(environment_code=role))
                self.assertEqual(created.status_code, 200)
                url = self.path + '/' + str(created.json()['data']['id'])
                for response in (created, self.client.get(url), self.client.put(url, json=body),
                                 self.client.get(self.path), self.client.get(url + '/history')):
                    self.assertEqual(response.status_code, 200)
                    self.assertNotIn(secret, response.text)
                    data = response.json()['data']
                    for item in data.get('items', [data]):
                        if 'environment_code' in item:
                            self.assertIsNone(item['account_password'])
                            self.assertTrue(item['has_account_password'])
                invalid = self.client.put(url, json=body | dict(environment_type='无效'))
                self.assertEqual(invalid.status_code, 422)
                self.assertNotIn(secret, invalid.text)
        self.assertNotIn(secret, ''.join(logs.output))

    def test_database_error_cannot_echo_password_in_response_or_application_log(self):
        secret = uuid4().hex
        url = self.path
        created = self.client.post(url, json=self.body | dict(environment_code='first'))
        self.assertFalse(created.json()['data']['has_account_password'])
        detail = f"{url}/{created.json()['data']['id']}"
        with self.sessions.begin() as db:
            db.connection().exec_driver_sql("""
                CREATE FUNCTION reject_password() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN RAISE EXCEPTION USING MESSAGE = NEW.account_password_ciphertext; END $$""")
            db.connection().exec_driver_sql("""
                CREATE TRIGGER reject_password BEFORE INSERT OR UPDATE ON t_env_workspace
                FOR EACH ROW EXECUTE FUNCTION reject_password()""")
        body = self.body | dict(environment_code='second', environment_name='修改', account_password=secret)
        for method, path in [('POST', url), ('PUT', detail)]:
            with self.assertLogs('app.modules.environment.service', level='ERROR') as logs:
                result = self.client.request(method, path, json=body)
            self.assertEqual(result.status_code, 500)
            self.assertNotIn(secret, result.text)
            self.assertNotIn(secret, ''.join(logs.output))
        rows = self.client.get(url).json()['data']['items']
        self.assertEqual([row['environment_name'] for row in rows], ['交易'])
        self.assertFalse(rows[0]['has_account_password'])

    def test_preserve_replace_and_explicit_clear(self):
        original, replacement = uuid4().hex, uuid4().hex
        created = self.client.post(self.path, json=self.body | dict(environment_code='test', account_password=original))
        env_id = created.json()['data']['id']
        url = f'{self.path}/{env_id}'

        def stored():
            with self.sessions() as db:
                row = db.get(WorkspaceEnvironment, env_id)
                self.assertIsNone(row.account_password)
                if row.account_password_ciphertext is not None:
                    self.assertTrue(row.account_password_ciphertext.startswith('v1:'))
                    return open_password(row.account_password_ciphertext, None)
                return None

        for change in ({}, {'account_password': None}, {'account_password': ''}, {'account_password': '  '}):
            response = self.client.put(url, json=self.body | dict(environment_name='改名') | change)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(stored(), original)
        response = self.client.put(url, json=self.body | dict(account_password=replacement))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(replacement, response.text)
        self.assertEqual(stored(), replacement)
        conflict = self.client.put(url, json=self.body | dict(clear_account_password=True, account_password=original))
        self.assertEqual(conflict.status_code, 422)
        self.assertNotIn(original, conflict.text)
        self.assertEqual(stored(), replacement)
        cleared = self.client.put(url, json=self.body | dict(clear_account_password=True))
        self.assertFalse(cleared.json()['data']['has_account_password'])
        self.assertIsNone(stored())


class RetiredFeatureTest(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.client.headers['Authorization'] = 'Bearer admin'

    def test_retired_routes_and_openapi(self):
        retired = {
            'task-config/list': 'GET', 'task-config/enabled-options': 'GET',
            'task-config/create': 'POST', 'task-config/update': 'PUT',
            'task-config/{task_id}': 'GET DELETE', 'task-config/{task_id}/status': 'PUT',
            'cron-job/list': 'GET', 'cron-job/create': 'POST', 'cron-job/update': 'PUT',
            'cron-job/{job_id}': 'GET DELETE', 'cron-job/{job_id}/status': 'PUT',
            'incidents': 'GET POST', 'incidents/{incident_id}': 'GET PUT',
            'incidents/{incident_id}/status': 'POST',
            'incidents/{incident_id}/trace-steps': 'POST GET',
            'incidents/{incident_id}/trace-steps/{step_id}': 'PUT',
            'incidents/{incident_id}/links': 'POST GET',
            'incidents/{incident_id}/generate-knowledge-note': 'POST',
            'sql-assets/{sql_asset_id}/create-incident': 'POST',
        }
        self.assertTrue({'schedule', 'incident'}.isdisjoint(self.client.app.state.resources.values()))
        paths = self.client.app.openapi()['paths']
        self.assertFalse(any(key in path for path in paths for key in ('/task-config', '/cron-job', 'incident')))
        for path, methods in retired.items():
            url = '/api/v1/' + path.format(task_id=1, job_id=1, incident_id=1, sql_asset_id=1, step_id=1)
            for method in methods.split():
                with self.subTest(method=method, url=url):
                    self.assertEqual(self.client.request(method, url).status_code, 404)

    def test_search_skips_retired_incidents(self):
        with self.sessions.begin() as db:
            db.add(WorkspaceEnvironment(id=1, company_id=1, environment_code='legacy',
                                        environment_name='旧环境', dialect='SQL'))
            db.flush()
            db.add(SqlAsset(environment_id=1, title='Report SQL', sql_type='查询', content='SELECT 1', dialect='SQL'))
            db.add(KnowledgeNote(environment_id=1, title='Report Note', note_type='review',
                                 content='旧笔记', source_type='incident_generated'))
        statements = []
        def record(conn, cursor, statement, *args):
            statements.append(statement.lower())
        bind = self.sessions.kw['bind']
        event.listen(bind, 'before_cursor_execute', record)
        self.addCleanup(event.remove, bind, 'before_cursor_execute', record)
        for keyword in ('', 'report'):
            data = self.client.get('/api/v1/search', params={'keyword': keyword}).json()['data']
            self.assertEqual(data['incidents'], [])
            self.assertEqual([a['title'] for a in data['sql_assets']], ['Report SQL'])
            self.assertEqual([n['content'] for n in data['knowledge_notes']], ['旧笔记'])
        self.assertFalse(any('t_audit_incident' in sql for sql in statements))
        notes = self.client.get('/api/v1/knowledge-notes').json()['data']['items']
        self.assertEqual(notes[0]['source_type'], 'incident_generated')
        self.assertEqual(self.client.get('/api/v1/sql-assets').status_code, 200)
        self.client.headers['Authorization'] = 'Bearer user'
        self.assertEqual(self.client.get('/api/v1/search').status_code, 403)
