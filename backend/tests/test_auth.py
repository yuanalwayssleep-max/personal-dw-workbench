"""账号体系回归：仅写隔离 PostgreSQL schema，不启动模型或 Agent。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import Base, engine, get_db
from app.main import create_app
from app.modules.auth.models import AuthSession, AuthUser
from app.modules.auth.schemas import LoginRequest, RegisterRequest
from app.modules.auth import administration, service
from app.modules.history.models import EntityChangeLog
from app.modules.history.service import HistoryService
from app.modules.auth.service import bootstrap


class AuthTest(TestCase):
    def setUp(self):
        self.connection = engine.connect()
        self.addCleanup(self.connection.close)
        self.transaction = self.connection.begin()
        self.addCleanup(self.transaction.rollback)
        self.schema = 'test_auth_' + uuid4().hex
        self.connection.exec_driver_sql(f'CREATE SCHEMA {self.schema}')
        self.connection.exec_driver_sql(f'SET LOCAL search_path TO {self.schema}')
        AuthUser.__table__.create(self.connection)
        AuthSession.__table__.create(self.connection)
        EntityChangeLog.__table__.create(self.connection)
        from app.modules.project.models import WorkspaceProject
        from app.modules.company.models import Company
        from app.core.schema import _rbac
        from app.modules.code_repository.models import CodeRepo
        Company.__table__.create(self.connection)
        CodeRepo.__table__.create(self.connection)
        WorkspaceProject.__table__.create(self.connection)
        _rbac(self.connection)
        self.db = Session(self.connection, join_transaction_mode='create_savepoint')
        self.addCleanup(self.db.close)
        bootstrap(self.db, 'AdminPass123')
        self.app = create_app()
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.admin = self.login('admin', 'AdminPass123').json()['data']['access_token']
        self.headers = {'Authorization': 'Bearer ' + self.admin}

    def login(self, username='test_user', password='TestPass123'):
        return self.client.post('/api/v1/auth/login', json=dict(username=username, password=password))

    def register(self, username='test_user'):
        return self.client.post('/api/v1/auth/register', json=dict(username=username, password='TestPass123', confirm_password='TestPass123'))

    def approved_user(self):
        user = self.register().json()['data']
        response = self.client.post(f"/api/v1/admin/users/{user['id']}/approve", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        return user['id']

    def test_grants_scope_and_revocation(self):
        from app.modules.company.models import Company
        from app.modules.project.models import WorkspaceProject, ProjectEnvironmentLink
        from app.modules.environment.models import WorkspaceEnvironment
        WorkspaceEnvironment.__table__.create(self.connection)
        ProjectEnvironmentLink.__table__.create(self.connection)
        self.db.add_all([Company(id=i, company_name=str(i)) for i in (1, 2)])
        self.db.flush()
        self.db.add_all([WorkspaceProject(id=str(i), project_name=str(i), company_id=i) for i in (1, 2)])
        self.db.commit()
        uid = self.approved_user()
        path = f'/api/v1/admin/users/{uid}/access'
        def login():
            data = self.login().json()['data']
            return {'Authorization': 'Bearer ' + data['access_token']}, data['user']

        headers, profile = login()
        self.assertEqual(profile['roles'], ['user'])
        self.assertNotIn('project_ids', profile)
        for url in ('sandbox-servers', 'docker/image/list', 'admin/users', 'development/tasks'):
            self.assertEqual(self.client.get('/api/v1/' + url, headers=headers).status_code, 403, url)
        self.assertEqual(self.client.get(path, headers=headers).status_code, 403)
        self.assertNotIn('projects', self.client.get(path, headers=self.headers).json()['data'])
        projects = '/api/v1/projects'
        body = dict(id='personal', name='我的项目', companyName='1', created_by='0')
        self.assertEqual(self.client.post(projects, headers=headers, json=body).status_code, 200)
        self.assertEqual(self.db.get(WorkspaceProject, 'personal').created_by, str(uid))
        self.assertEqual(self.client.get(projects, headers=self.headers).json()['data']['items'], [])
        for method in ('put', 'delete'):
            result = self.client.request(method, projects + '/personal', headers=self.headers, json=body)
            self.assertEqual(result.status_code, 404)
        self.assertEqual(self.client.get(projects + '/personal/history', headers=self.headers).status_code, 403)
        self.assertEqual(self.client.get(projects + '/personal/members', headers=headers).status_code, 404)
        self.assertEqual(self.client.put(path, headers=self.headers,
                                         json={'roles':['developer'], 'project_ids':['1']}).status_code, 422)

        def assign(role):
            return self.client.put(path, headers=self.headers, json={'roles': [role]})

        self.assertEqual(assign('super_admin').status_code, 422)
        self.assertEqual(assign('developer').status_code, 200)
        self.assertEqual(self.client.get('/api/v1/auth/me', headers=headers).status_code, 401)
        headers, profile = login()
        self.assertIn('agent.code', profile['permissions'])
        self.assertNotIn('workbench.deploy', profile['permissions'])
        items = self.client.get('/api/v1/projects', headers=headers).json()['data']['items']
        self.assertEqual([row['id'] for row in items], ['personal'])
        self.assertEqual(self.client.get('/api/v1/projects/2/history', headers=headers).status_code, 403)
        self.assertEqual(self.client.put('/api/v1/development/tasks/1/deployment', headers=headers, json={}).status_code, 403)
        self.assertEqual(assign('project_admin').status_code, 200)
        headers, profile = login()
        self.assertIn('workbench.deploy', profile['permissions'])
        self.assertEqual(assign('system_admin').status_code, 200)
        headers, profile = login()
        self.assertNotIn('project_ids', profile)
        items = self.client.get(projects, headers=headers).json()['data']['items']
        self.assertEqual([row['id'] for row in items], ['personal'])
        self.assertEqual(self.client.get('/api/v1/admin/users', headers=headers).status_code, 200)
        self.assertEqual(self.client.put(path, headers=headers, json={'roles':['developer']}).status_code, 403)
        admin = self.db.scalar(select(AuthUser.id).where(AuthUser.username == 'admin'))
        self.assertEqual(self.client.post(f'/api/v1/admin/users/{admin}/reset-password', headers=headers,
                                         json={'new_password':'NewPass123'}).status_code, 403)

    def test_registration_validation_and_unique(self):
        response = self.register(' Test_User ')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['data']['username'], 'test_user')
        self.assertEqual(response.json()['data']['status'], 'pending')
        self.assertEqual(self.register('TEST_USER').status_code, 409)
        for fields in [dict(username='a'), dict(password='abcdefgh'), dict(confirm_password='different'), dict(role='admin')]:
            payload = dict(username='other_user', password='Secret123', confirm_password='Secret123') | fields
            response = self.client.post('/api/v1/auth/register', json=payload)
            self.assertEqual(response.status_code, 422)
            self.assertNotIn('Secret123', response.text)
        self.assertEqual(self.login().status_code, 403)
        self.assertEqual(self.login('missing').status_code, 401)
        stored = self.db.scalar(select(AuthUser).where(AuthUser.username == 'test_user'))
        self.assertNotIn('TestPass123', stored.password_hash)

    def test_lockout_expiry_reset_and_session_revocation(self):
        user_id = self.approved_user()
        token = self.login().json()['data']['access_token']
        for remaining in (4, 3, 2, 1):
            response = self.login(password='wrong')
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json()['detail']['remaining_attempts'], remaining)
        self.assertEqual(self.login(password='wrong').status_code, 423)
        response = self.login()
        self.assertEqual(response.status_code, 423)
        self.assertEqual(response.json()['detail']['remaining_minutes'], 15)
        user = self.db.get(AuthUser, user_id)
        locked_until = user.locked_until
        self.login(password='wrong')
        self.assertEqual(user.locked_until, locked_until)
        user.locked_until = datetime.utcnow() - timedelta(seconds=1)
        self.db.commit()
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(user.failed_attempts, 0)
        for _ in range(5):
            self.login(password='wrong')
        response = self.client.post(f'/api/v1/admin/users/{user_id}/reset-password', headers=self.headers, json={'new_password': 'NewPass123'})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(user.locked_until)
        self.assertEqual(user.failed_attempts, 0)
        self.assertEqual(self.client.get('/api/v1/auth/me', headers={'Authorization': 'Bearer '+token}).status_code, 401)
        self.assertEqual(self.login(password='NewPass123').status_code, 200)
        self.assertEqual(self.login().status_code, 401)

    def test_permissions_states_logout_and_expiration(self):
        user_id = self.approved_user()
        headers = {'Authorization': 'Bearer ' + self.login().json()['data']['access_token']}
        self.assertEqual(self.client.get('/api/v1/admin/users', headers=headers).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/auth/me', headers=headers).status_code, 200)
        for action, expected in [('approve', 409), ('disable', 200)]:
            self.assertEqual(self.client.post(f'/api/v1/admin/users/{user_id}/{action}', headers=self.headers).status_code, expected)
        self.assertEqual(self.login().json()['detail']['code'], 'ACCOUNT_DISABLED')
        self.assertEqual(self.client.get('/api/v1/auth/me', headers=headers).status_code, 401)
        self.assertEqual(self.client.post(f'/api/v1/admin/users/{user_id}/enable', headers=self.headers).status_code, 200)
        headers = {'Authorization': 'Bearer ' + self.login().json()['data']['access_token']}
        self.assertEqual(self.client.post('/api/v1/auth/logout', headers=headers).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/auth/me', headers=headers).status_code, 401)
        headers = {'Authorization': 'Bearer ' + self.login().json()['data']['access_token']}
        session = self.db.get(AuthSession, service.token_digest(headers['Authorization'][7:]))
        session.expires_at = datetime.utcnow() - timedelta(seconds=1)
        self.db.commit()
        self.assertEqual(self.client.get('/api/v1/auth/me', headers=headers).status_code, 401)
        admin_id = self.db.scalar(select(AuthUser.id).where(AuthUser.username == 'admin'))
        self.assertEqual(self.client.post(f'/api/v1/admin/users/{admin_id}/disable', headers=self.headers).status_code, 409)
        self.assertEqual(self.client.post('/api/v1/admin/users/99999/approve', headers=self.headers).status_code, 404)

    def test_admin_changes_audit_and_atomic_revocation(self):
        user_id = self.approved_user()
        token = self.login().json()['data']['access_token']
        admin_id = self.db.scalar(select(AuthUser.id).where(AuthUser.username == 'admin'))
        with self.assertRaises(HTTPException) as denied:
            administration.change_user(self.db, user_id, admin_id, 'disable')
        self.assertEqual(denied.exception.status_code, 403)
        with patch.object(HistoryService, 'log', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaisesRegex(RuntimeError, 'audit unavailable'):
                administration.change_user(self.db, admin_id, user_id, 'disable')
        self.assertFalse(self.db.in_transaction())
        self.assertEqual(service.authenticate(self.db, token).id, user_id)
        for action in ('disable', 'enable', 'reset-password'):
            administration.change_user(self.db, admin_id, user_id, action, 'NewPass123')
        records = self.db.scalars(select(EntityChangeLog).order_by(EntityChangeLog.id)).all()
        self.assertEqual([r.action for r in records], ['approve', 'disable', 'enable', 'reset-password'])
        for record in records:
            self.assertEqual((record.entity_type, record.entity_key), ('auth_user', str(user_id)))
            self.assertIn(f'管理员 {admin_id} ', record.description)
            for value in ('NewPass123', token, self.db.get(AuthUser, user_id).password_hash):
                self.assertNotIn(value, record.title + record.description)

    def test_pagination_literal_search_and_bootstrap_idempotency(self):
        for name in ('test_user', 'testxuser', 'another_user'):
            self.register(name)
        self.assertFalse(bootstrap(self.db, 'Different123'))
        self.assertEqual(self.login('admin', 'AdminPass123').status_code, 200)
        result = self.client.get('/api/v1/admin/users', headers=self.headers).json()['data']
        self.assertEqual(result['total'], 3)
        result = self.client.get('/api/v1/admin/users', params={'status': 'all', 'page_size': 2, 'page': 2}, headers=self.headers).json()['data']
        self.assertEqual((result['total'], len(result['items'])), (4, 2))
        result = self.client.get('/api/v1/admin/users', params={'username': 'test_'}, headers=self.headers).json()['data']
        self.assertEqual(result['total'], 1)
        result = self.client.get('/api/v1/admin/users', params={'page': 100}, headers=self.headers).json()['data']
        self.assertEqual((result['total'], result['items']), (3, []))
        self.assertEqual(self.client.get('/api/v1/admin/users', params={'page': 0}, headers=self.headers).status_code, 422)

    def test_all_business_routes_require_auth_and_identity(self):
        from fastapi.routing import APIRoute
        from app.modules.auth.router import require_user
        business_count = 0
        for route in self.app.routes:
            if not isinstance(route, APIRoute) or not route.path.startswith('/api/v1/'):
                continue
            if route.path.startswith(('/api/v1/auth/', '/api/v1/admin/')):
                continue
            self.assertIn(route.endpoint, self.app.state.resources)
            business_count += 1
            self.assertTrue(any(dep.call is require_user for dep in route.dependant.dependencies), route.path)
        self.assertGreater(business_count, 10)
        self.assertEqual(self.client.get('/api/v1/companies').status_code, 401)
        self.assertEqual(self.client.get('/health').status_code, 200)
        self.assertEqual(self.client.get('/api/v1/auth/me', headers={'Authorization': 'Bearer fake'}).status_code, 401)
        # 现有问数依赖读取稳定用户主键，而非用户名或客户端自报身份。
        from app.core.dependencies import get_current_user_id
        from fastapi import Depends
        @self.app.get('/identity', dependencies=[Depends(require_user)])
        def identity(user_id=Depends(get_current_user_id)):
            return user_id
        self.assertEqual(self.client.get('/identity', headers=self.headers).json(), str(self.db.scalar(select(AuthUser.id).where(AuthUser.username == 'admin'))))

    def test_sql_creation_repeat_and_preserves_existing(self):
        sql = (Path(__file__).resolve().parents[2] / 'sql/postgresql/schema/create_auth.sql').read_text()
        for _ in range(2):
            self.connection.exec_driver_sql(sql)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(AuthUser)), 1)


class AuthConcurrencyTest(TestCase):
    def test_parallel_failed_logins_and_unique_registration(self):
        # 独立已提交 schema 供多个连接共享，finally 中删除整个测试 schema。
        schema = 'test_auth_parallel_' + uuid4().hex
        with engine.begin() as connection:
            connection.exec_driver_sql(f'CREATE SCHEMA {schema}')
            connection.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
            AuthUser.__table__.create(connection)
            AuthSession.__table__.create(connection)
            with Session(connection) as db:
                bootstrap(db, 'AdminPass123')
        try:
            def register_same(_):
                with engine.connect() as connection:
                    connection.exec_driver_sql(f'SET search_path TO {schema}')
                    connection.commit()
                    try:
                        with Session(connection) as db:
                            try:
                                service.register(db, RegisterRequest(username='same_user', password='TestPass123', confirm_password='TestPass123'))
                                return 201
                            except HTTPException as exc:
                                return exc.status_code
                    finally:
                        connection.rollback()
                        connection.exec_driver_sql('RESET search_path')
                        connection.commit()
            with ThreadPoolExecutor(max_workers=2) as executor:
                self.assertEqual(sorted(executor.map(register_same, range(2))), [201, 409])
            def attempt(_):
                with engine.connect() as connection:
                    connection.exec_driver_sql(f'SET search_path TO {schema}')
                    connection.commit()
                    try:
                        with Session(connection) as db:
                            try:
                                service.login(db, LoginRequest(username='admin', password='wrong'))
                            except HTTPException as exc:
                                return exc.status_code
                    finally:
                        connection.rollback()
                        connection.exec_driver_sql('RESET search_path')
                        connection.commit()
            with ThreadPoolExecutor(max_workers=5) as executor:
                results = list(executor.map(attempt, range(5)))
            self.assertEqual(sorted(results), [401, 401, 401, 401, 423])
            with engine.begin() as connection:
                connection.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
                with Session(connection) as db:
                    user = db.scalar(select(AuthUser).where(AuthUser.username == 'admin'))
                    self.assertEqual(user.failed_attempts, 5)
                    self.assertIsNotNone(user.locked_until)
        finally:
            with engine.begin() as connection:
                connection.exec_driver_sql(f'DROP SCHEMA {schema} CASCADE')
