"""跨模块错误契约，覆盖相同 HTTP 状态下不同页面依赖的响应格式。"""
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase

from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import IntegrityError

from app.core.database import get_db
from app.core.dependencies import get_current_user_id
from app.main import create_app
from app.modules.auth.router import require_user
from app.modules.workbench.router import service, prompt_defaults


class ApiErrorsTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = create_app()
        self.app.dependency_overrides.update({
            require_user: lambda: SimpleNamespace(id=1),
            get_current_user_id: lambda: '1',
            get_db: lambda: SimpleNamespace(close=lambda: None),
            service: lambda: object(),
            prompt_defaults: lambda: {},
        })
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url='http://test/api/v1/')
        self.addAsyncCleanup(self.client.aclose)

    async def test_legacy_success_status_and_no_store(self):
        ssh = await self.client.post('server/sshTest', json={'password': 'private-marker'})
        self.assertEqual((ssh.status_code, ssh.json()), (200, {'code': 'INVALID_PARAM', 'success': False}))
        self.assertEqual(ssh.headers['cache-control'], 'no-store')
        pull = await self.client.post('env/docker-image/pull', json={'serverId': 1, 'images': []})
        self.assertEqual(pull.status_code, 200)
        self.assertEqual(pull.json()['data']['message'], '请至少选择一个镜像')
        self.assertFalse(pull.json()['data']['success'])
        for url, message in [('list?pageNo=0', '页码必须为正整数'),
                             ('layer-detail', '镜像 ID 不能为空且长度不能超过 128')]:
            response = await self.client.get('docker/image/' + url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {'code': 40001, 'message': message, 'data': None})
        deleted = await self.client.delete('docker/image/0')
        self.assertEqual(deleted.status_code, 400)
        self.assertEqual(deleted.json(), {'code': 40001, 'message': '镜像记录编号无效', 'data': None})

    async def test_forms_and_default_errors(self):
        for method, url, body, field, message in [
            ('POST', 'development/tasks', {'dev_server_id': 'private-marker'}, 'dev_server_id', '请选择开发服务器'),
            ('PUT', 'development/tasks/a/dev-server', {'dev_server_id': 0}, 'dev_server_id', '请选择开发服务器'),
            ('GET', 'setting/prompt/list?pageSize=101', None, 'pageSize', '每页条数应为 1 到 100'),
            ('GET', 'env/0/db-connections', None, 'envId', '环境编号无效'),
            ('GET', 'sandbox-servers?page=0', None, 'page', 'Input should be greater than or equal to 1'),
        ]:
            with self.subTest(url=url):
                response = await self.client.request(method, url, json=body)
                self.assertEqual(response.status_code, 400)
                self.assertNotIn('private-marker', response.text)
                detail = response.json()['detail']
                self.assertEqual(detail['code'], 'VALIDATION_ERROR')
                self.assertEqual(detail['fields'][field], message)
        for url, status in [('code-repo?page=0', 400), ('model-logs/private-marker', 422)]:
            response = await self.client.get(url)
            self.assertEqual(response.status_code, status)
            self.assertNotIn('private-marker', response.text)
            self.assertEqual(set(response.json()['detail'][0]), {'type', 'loc', 'msg'})

    async def test_database_constraints(self):
        @self.app.get('/api/v1/fault/{code}')
        def fail(code: str):
            raise IntegrityError('private-marker', {}, SimpleNamespace(pgcode=code))

        for code, text in [('23505', '记录已存在，请检查名称、编码或编号'), ('23503', '关联记录不存在或仍被引用')]:
            response = await self.client.get('fault/' + code)
            self.assertEqual((response.status_code, response.json()), (409, {'detail': text}))
