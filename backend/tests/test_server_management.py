"""REQ-000014：隔离 PostgreSQL schema 验证服务器配置与并发。"""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base, engine, get_db
from app.main import create_app
from app.modules.company.models import Company
from app.modules.project.models import WorkspaceProject
from app.modules.server.models import ExecutionServer
from app.modules.auth.router import require_user
from app.modules.server.router import servers
from app.modules.server.schemas import ServerCreate
from app.core.credentials import decrypt
from app.modules.server.service import ServerConfigService


class ServerManagementTest(TestCase):
    def setUp(self):
        self.schema = 'test_server_' + uuid4().hex
        with engine.begin() as connection:
            connection.exec_driver_sql(f'CREATE SCHEMA {self.schema}')
        self.addCleanup(self.drop_schema)
        self.engine = create_engine(settings.database_url, connect_args={'options': f'-csearch_path={self.schema}'})
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.actor = SimpleNamespace(id=42, role='user')
        self.config = settings.model_copy(update={'code_dev_encryption_key': SecretStr(Fernet.generate_key().decode())})
        config_patch = patch.object(servers, 'config', self.config)
        config_patch.start()
        self.addCleanup(config_patch.stop)
        self.app = create_app()
        self.app.dependency_overrides[require_user] = lambda: self.actor
        def database():
            with self.sessions() as db:
                yield db
        self.app.dependency_overrides[get_db] = database
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        with self.sessions() as db:
            company = Company(company_name='测试公司')
            db.add(company)
            db.flush()
            self.company_id = company.id
            db.add(WorkspaceProject(id='legacy', project_name='历史项目', company_id=company.id))
            db.commit()

    def drop_schema(self):
        with engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA {self.schema} CASCADE')

    def server(self, name='S1', **values):
        response = self.client.post('/api/v1/sandbox-servers', json=dict(name=name, host='127.0.0.1') | values)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()['data']

    def test_server_lists_pagination_filters_and_audit(self):
        self.assertEqual(self.client.get('/api/v1/sandbox-servers').json()['data']['total'], 0)
        first = self.server('  S_one  ')
        second = self.server('S_two', status=0)
        self.assertEqual((first['name'], first['port'], first['status'], first['createdBy']), ('S_one', 22, 1, 42))
        response = self.client.get('/api/v1/sandbox-servers', params={'pageSize': 1, 'page': 1}).json()['data']
        self.assertEqual((response['total'], response['items'][0]['id']), (2, first['id']))
        page_two = self.client.get('/api/v1/sandbox-servers', params={'pageSize': 1, 'page': 2}).json()['data']
        self.assertEqual([row['id'] for row in page_two['items']], [second['id']])
        self.assertEqual(self.client.get('/api/v1/sandbox-servers', params={'status': 0}).json()['data']['total'], 1)
        self.assertEqual(self.client.get('/api/v1/sandbox-servers', params={'keyword': 'S_one'}).json()['data']['total'], 1)
        self.assertEqual(self.client.get('/api/v1/sandbox-servers', params={'page': 100}).json()['data']['items'], [])
        self.assertEqual(self.client.get('/api/v1/sandbox-servers/options').json()['data']['items'][0]['id'], first['id'])
        self.assertEqual(self.client.get('/api/v1/sandbox-servers', params={'pageSize': 101}).status_code, 400)
        self.assertEqual(self.client.get('/api/v1/sandbox-servers', params={'status': 3}).status_code, 400)

    def test_server_names_sort_by_pinyin_before_pagination(self):
        for name in ('小鹰', '阿里', '小王'):
            self.server(name)
        path = '/api/v1/sandbox-servers'
        page = self.client.get(path, params={'pageSize': 2}).json()['data']
        self.assertEqual([row['name'] for row in page['items']], ['阿里', '小王'])
        filtered = self.client.get(path, params={'keyword': '小'}).json()['data']
        self.assertEqual([row['name'] for row in filtered['items']], ['小王', '小鹰'])

    def test_server_cloud_provider_round_trip(self):
        server = self.server('云主机', cloudProvider='腾讯云')
        self.assertEqual(server['cloudProvider'], '腾讯云')
        path = f"/api/v1/sandbox-servers/{server['id']}"
        body = {'name': server['name'], 'host': server['host']}
        updated = self.client.put(path, json=body | {'cloudProvider': '阿里云'})
        self.assertEqual(updated.json()['data']['cloudProvider'], '阿里云')
        self.assertEqual(self.client.put(path, json=body).json()['data']['cloudProvider'], '阿里云')
        for invalid in ('其他', ['腾讯云', '阿里云']):
            response = self.client.put(path, json=body | {'cloudProvider': invalid})
            self.assertEqual(response.status_code, 400)
            self.assertIn('cloudProvider', response.json()['detail']['fields'])
        listed = self.client.get('/api/v1/sandbox-servers').json()['data']['items']
        self.assertEqual(listed[0]['cloudProvider'], '阿里云')
        self.assertEqual(self.client.put(path, json=body | {'cloudProvider': None}).status_code, 200)
        self.assertIsNone(self.client.get('/api/v1/sandbox-servers').json()['data']['items'][0]['cloudProvider'])

    def test_server_credentials_never_echoed_keep_and_replace(self):
        token = 'unit-test-server-password'
        row = self.server(credential=token, account='runner')
        self.assertTrue(row['hasCredential'])
        self.assertNotIn('credential', row)
        with self.sessions() as db:
            original = db.get(ExecutionServer, row['id']).credential
            self.assertNotEqual(original, token)
            self.assertEqual(decrypt(self.config, original), token)
        for credential in ('', '   ', None):
            response = self.client.put(f"/api/v1/sandbox-servers/{row['id']}", json={
                'name': 'S1', 'host': 'host.internal', 'credential': credential})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertNotIn(token, response.text)
            with self.sessions() as db:
                self.assertEqual(db.get(ExecutionServer, row['id']).credential, original)
        response = self.client.put(f"/api/v1/sandbox-servers/{row['id']}", json={
            'name': 'S1', 'host': 'host.internal', 'credential': 'replacement-test-password'})
        self.assertEqual(response.status_code, 200)
        with self.sessions() as db:
            self.assertEqual(decrypt(self.config, db.get(ExecutionServer, row['id']).credential), 'replacement-test-password')
        self.assertNotIn('replacement-test-password', self.client.get('/api/v1/sandbox-servers').text)
        self.config.code_dev_encryption_key = None
        response = self.client.put(f"/api/v1/sandbox-servers/{row['id']}", json={
            'name': 'changed', 'host': 'host.internal', 'credential': 'new-test-password'})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.client.get('/api/v1/sandbox-servers').json()['data']['items'][0]['name'], 'S1')

    def test_server_credential_reveal_requires_admin_and_is_not_cached(self):
        value = 'test-line-one\ntest-line-two\n'
        row = self.server(credential=value)
        path = f"/sandbox-servers/{row['id']}"
        response = self.client.post('/api/v1' + path + '/credential/reveal')
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('test-line-one', response.text)
        self.actor.role = 'admin'
        for suffix in ('', '/options'):
            response = self.client.get('/api/v1/sandbox-servers' + suffix)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('test-line-one', response.text)
        reveal = '/api/v1' + path + '/credential/reveal'
        response = self.client.post(reveal)
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response.headers['cache-control'])
        self.assertEqual(response.json()['data']['credential'], value)
        self.assertEqual(self.client.get(reveal).status_code, 405)
        empty = self.server('empty')
        self.assertEqual(self.client.post(f"/api/v1/sandbox-servers/{empty['id']}/credential/reveal").json()['data']['credential'], '')
        self.config.code_dev_encryption_key = SecretStr(Fernet.generate_key().decode())
        response = self.client.post(reveal)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('test-line-one', response.text)
        del self.app.dependency_overrides[require_user]
        self.assertEqual(self.client.post(reveal).status_code, 401)

    def test_validation_duplicate_and_no_unexpected_writes(self):
        for body in ({'name': '', 'host': 'a'}, {'name': 'a', 'host': ''},
                     {'name': 'a', 'host': 'a', 'port': 0}, {'name': 'a', 'host': 'a', 'port': 65536},
                     {'name': 'a', 'host': 'a', 'status': True}):
            self.assertEqual(self.client.post('/api/v1/sandbox-servers', json=body).status_code, 400)
        server = self.server()
        duplicate = self.client.post('/api/v1/sandbox-servers', json={'name': ' S1 ', 'host': 'other'})
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn('name', duplicate.json()['detail']['fields'])

    def test_concurrent_same_server_name(self):
        service = ServerConfigService(self.config)
        def create(_):
            with self.sessions() as db:
                try:
                    service.save(db, ServerCreate(name='same', host='host.internal'), self.actor)
                    return 201
                except HTTPException as exc:
                    self.assertIn('name', exc.detail['fields'])
                    return exc.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(create, range(2))), [201, 400])

    def test_authentication_and_retired_routes(self):
        for path in ('/env/container/templates', '/env/container/list', '/sandbox/templates', '/sandbox/instances',
                     '/sandbox/instances/options', '/sandbox-envs', '/sandbox-envs/options', '/sandbox-envs/1'):
            self.assertEqual(self.client.get('/api/v1' + path).status_code, 404)
        self.assertEqual(self.client.get('/api/v1/sandbox-servers/99999').status_code, 405)
        self.app.dependency_overrides.pop(require_user)
        for path in ('/api/v1/sandbox-servers', '/api/v1/projects'):
            self.assertEqual(self.client.get(path).status_code, 401)
