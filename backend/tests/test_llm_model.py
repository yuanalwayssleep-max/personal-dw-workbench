"""模型管理接口使用真实登录、隔离 PostgreSQL 和模拟模型服务。"""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import settings
from app.core.credentials import decrypt
from app.core.database import SessionLocal, engine, get_db
from app.core.schema import _llm_model, _rbac
from app.main import create_app
from app.modules.auth.models import AuthSession, AuthUser, RolePermission, UserRole
from app.modules.auth.service import token_digest
from app.modules.company.models import Company
from app.modules.llm_model import connectivity
from app.modules.llm_model.models import ModelConfig
from app.modules.project.models import WorkspaceProject

ROOT = '/api/v1/setting/model'
BODY = dict(model_name='model-A', provider='Acme', base_url='https://API.example.com/v1/', api_key='test-only-key')


class ModelApiTest(TestCase):
    def setUp(self):
        self.enterContext(patch.object(settings, 'code_dev_encryption_key', SecretStr(Fernet.generate_key().decode())))
        self.conn = self.enterContext(engine.connect())
        self.addCleanup(self.conn.begin().rollback)
        schema = 'test_llm_' + uuid4().hex
        self.conn.exec_driver_sql(f'CREATE SCHEMA {schema}')
        self.conn.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
        for model in (AuthUser, AuthSession, Company, WorkspaceProject):
            model.__table__.create(self.conn)
        _rbac(self.conn)
        _llm_model(self.conn)

        def database():
            with SessionLocal(bind=self.conn, join_transaction_mode='create_savepoint') as db:
                yield db

        app = create_app()
        app.dependency_overrides[get_db] = database
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        with SessionLocal(bind=self.conn, join_transaction_mode='create_savepoint') as db:
            for uid, role in enumerate(('system_admin', 'user', 'developer'), 1):
                db.add(AuthUser(id=uid, username=role, role='user', status='active', password_hash='unused'))
                db.flush()
                db.add(UserRole(user_id=uid, role_code=role))
                db.add(AuthSession(token_hash=token_digest(role), user_id=uid,
                                   expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)))
            db.add(RolePermission(role_code='developer', permission='llm_model.read'))
            db.commit()
        self.client.headers['Authorization'] = 'Bearer system_admin'

    def create(self, **changes):
        response = self.client.post(ROOT, json=BODY | changes)
        self.assertEqual(response.status_code, 201, response.text)
        return f"{ROOT}/{response.json()['data']['id']}"

    def page(self, **params):
        response = self.client.get(ROOT + '/list', params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['data']

    def test_permissions(self):
        self.client.headers.pop('Authorization')
        self.assertEqual(self.client.get(ROOT + '/list').status_code, 401)
        self.client.headers['Authorization'] = 'Bearer user'
        self.assertEqual(self.client.get(ROOT + '/list').status_code, 403)
        self.client.headers['Authorization'] = 'Bearer developer'
        self.assertEqual(self.page()['total'], 0)
        for method, suffix in [('post', ''), ('put', '/1'), ('delete', '/1'), ('post', '/1/test')]:
            self.assertEqual(self.client.request(method, ROOT + suffix, json=BODY).status_code, 403)

    def test_validation_and_credentials(self):
        for field in BODY:
            response = self.client.post(ROOT, json=BODY | {field: ' '})
            self.assertEqual(response.status_code, 400, field)
            self.assertNotIn(BODY['api_key'], response.text)
        for url in ('https://127.0.0.1', 'https://u:p@example.org', 'https://api.example.com?key=x',
                    'https://[::1]', 'http://example.com', 'https://169.254.169.254'):
            self.assertEqual(self.client.post(ROOT, json=BODY | dict(base_url=url)).status_code, 400, url)
        with patch.object(settings, 'code_dev_encryption_key', None):
            self.assertEqual(self.client.post(ROOT, json=BODY).status_code, 503)
        self.assertEqual(self.page()['total'], 0)

    @patch.object(connectivity, 'probe')
    def test_crud_filters_audit_and_unique_key(self, probe):
        path = self.create()
        ciphertext, actor = self.conn.execute(select(ModelConfig.api_key_ciphertext, ModelConfig.created_by)).one()
        self.assertNotEqual(ciphertext, BODY['api_key'])
        self.assertEqual(decrypt(settings, ciphertext), BODY['api_key'])
        self.assertEqual(actor, '1')
        self.assertEqual(self.client.post(ROOT, json=BODY | dict(base_url='https://api.example.com/v1')).status_code, 409)
        self.create(model_name='model-B')
        result = self.page(model_name='MODEL-', provider='ac', status='untested', pageSize=1, pageNo=2)
        self.assertEqual(result['total'], 2)
        row, = result['records']
        self.assertEqual(row['model_name'], BODY['model_name'])
        self.assertNotIn('api_key', str(row))
        self.assertNotIn(ciphertext, str(row))
        self.assertEqual(self.page(model_name='%')['total'], 0)
        self.assertEqual(self.page(provider='other')['total'], 0)
        self.assertEqual(self.page(status='available')['total'], 0)
        self.assertEqual(self.client.put(path, json=BODY | dict(model_name='model-B')).status_code, 409)
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertEqual(self.client.delete(path).status_code, 404)
        self.assertEqual(self.page()['total'], 1)
        probe.assert_not_called()

    @patch.object(connectivity, 'probe')
    def test_probe_and_edits(self, probe):
        path = self.create()
        probe.side_effect = [('模型请求超时', 15000), (None, 42)]
        self.assertEqual(self.client.post(path + '/test').json()['data']['status'], 'unavailable')
        self.assertEqual(self.page()['records'][0]['last_test_error'], '模型请求超时')
        result = self.client.post(path + '/test').json()['data']
        self.assertEqual((result['status'], result['duration_ms'], result['last_test_error']), ('available', 42, None))
        probe.assert_awaited_with('https://api.example.com/v1', 'model-A', SecretStr(BODY['api_key']))
        edit = BODY | dict(api_key='', remark='已验证', provider='other')
        self.assertEqual(self.client.put(path, json=edit).status_code, 200)
        self.assertEqual(self.page()['records'][0]['last_test_at'], result['last_test_at'])
        edit['base_url'] = 'https://other.example.com'
        self.assertEqual(self.client.put(path, json=edit).status_code, 400)
        self.assertEqual(self.client.put(path, json=edit | dict(api_key='replaced')).status_code, 200)
        row, = self.page()['records']
        self.assertEqual((row['status'], row['last_test_at'], row['last_test_error']), ('untested', None, None))
        self.assertEqual(decrypt(settings, self.conn.scalar(select(ModelConfig.api_key_ciphertext))), 'replaced')

    def test_late_result_cannot_overwrite_edit_or_recreate_deleted_model(self):
        path = self.create()
        for statement, expected in [("UPDATE t_llm_model_config SET model_name='new'", 409),
                                    ('DELETE FROM t_llm_model_config', 404)]:
            async def during_test(*args):
                self.conn.exec_driver_sql(statement)
                return None, 11

            with patch.object(connectivity, 'probe', during_test):
                self.assertEqual(self.client.post(path + '/test').status_code, expected)
            if expected == 409:
                self.assertEqual(self.page()['records'][0]['status'], 'untested')
        self.assertEqual(self.page()['total'], 0)


class ConnectivityTest(IsolatedAsyncioTestCase):
    async def test_pinned_https_and_redacted_failures(self):
        address = '8.8.8.8'
        loop = asyncio.get_running_loop()
        dns = self.enterContext(patch.object(loop, 'getaddrinfo', return_value=[(2, 1, 6, '', (address, 443))]))
        send = self.enterContext(patch.object(httpx.AsyncHTTPTransport, 'handle_async_request', new_callable=AsyncMock))
        key = SecretStr('private-test-key')

        async def check():
            return (await connectivity.probe('https://model.example.org/v1', 'model-A', key))[0]

        reply = b'{"choices":[{"message":{"content":"OK"}}]}'
        send.return_value = httpx.Response(200, stream=httpx.ByteStream(reply))
        self.assertIsNone(await check())
        request, = send.await_args.args
        self.assertEqual(str(request.url), f'https://{address}/v1/chat/completions')
        self.assertEqual(request.extensions['sni_hostname'], 'model.example.org')
        self.assertEqual(request.headers['host'], 'model.example.org')
        self.assertEqual(request.headers['authorization'], 'Bearer ' + key.get_secret_value())
        self.assertEqual(json.loads(request.content)['model'], 'model-A')
        for code in (401, 403, 404, 429, 500, 302, 200):
            send.return_value = httpx.Response(code, headers={'Location': 'https://other.example.org'},
                                               stream=httpx.ByteStream(b'private-test-key'))
            error = await check()
            self.assertTrue(error)
            self.assertNotIn(key.get_secret_value(), error)
        self.assertEqual(send.await_count, 8)
        send.side_effect = httpx.ReadTimeout('private-test-key')
        self.assertEqual(await check(), '模型请求超时')
        dns.return_value.append((2, 1, 6, '', ('10.0.0.1', 443)))
        self.assertIn('已阻止', await check())
        self.assertEqual(send.await_count, 9)
