"""REQ-000018。使用临时 PostgreSQL schema 和仅监听回环地址的 SSH 服务。"""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

import asyncssh
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import engine, get_db
from app.main import create_app
from app.modules.server.models import ExecutionServer
from app.modules.auth.router import require_user
from app.modules.server.router import servers
from app.infrastructure.ssh import client as server_ssh


class LocalServer(asyncssh.SSHServer):
    def __init__(self, events):
        self.events = events

    def begin_auth(self, username):
        return username != 'anonymous'

    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        self.events.append('password')
        return username == 'runner' and password == '  temporary-test-password  '

    def session_requested(self):
        self.events.append('session')
        return False

    def connection_lost(self, exc):
        self.events.append('closed')


class ServerSshTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        key = asyncssh.generate_private_key('ssh-ed25519')
        listener = await asyncssh.listen('127.0.0.1', 0, server_host_keys=[key],
                                         server_factory=lambda: LocalServer(self.events))
        self.addAsyncCleanup(listener.wait_closed)
        self.addCleanup(listener.close)
        self.port = listener.get_port()
        self.form = dict(host='127.0.0.1', port=self.port, username='runner', password='  temporary-test-password  ')
        known_hosts = Path(self.enterContext(TemporaryDirectory())) / 'known_hosts'
        known_hosts.write_bytes(f'[127.0.0.1]:{self.port} '.encode() + key.export_public_key())
        secret = SecretStr(Fernet.generate_key().decode())
        self.cipher = Fernet(secret.get_secret_value().encode())
        config = settings.model_copy(update={'ssh_known_hosts': known_hosts, 'code_dev_encryption_key': secret})
        self.enterContext(patch.object(server_ssh, 'settings', config))
        self.enterContext(patch.object(servers, 'config', config))
        self.connection = self.enterContext(engine.connect())
        transaction = self.connection.begin()
        self.addCleanup(transaction.rollback)
        schema = 'ssh_test_' + uuid4().hex
        self.connection.exec_driver_sql(f'CREATE SCHEMA {schema}')
        self.connection.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
        ExecutionServer.__table__.create(self.connection)
        self.app = create_app()
        self.app.dependency_overrides[require_user] = lambda: SimpleNamespace(id=42, role='user')

        def database():
            with Session(self.connection, join_transaction_mode='create_savepoint') as db:
                yield db

        self.app.dependency_overrides[get_db] = database
        self.client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=self.app), base_url='http://test',
        ))

    def saved(self, password, **overrides):
        values = dict(name=uuid4().hex, host='127.0.0.1', port=self.port, account='runner', status=0,
                      credential=self.cipher.encrypt(password.encode()).decode())
        return self.connection.scalar(ExecutionServer.__table__.insert().values(values | overrides)
                                      .returning(ExecutionServer.id))

    def snapshot(self):
        return self.connection.execute(select(ExecutionServer.__table__).order_by(ExecutionServer.id)).all()

    async def check(self, body, code):
        response = await self.client.post('/api/v1/server/sshTest', json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        result = response.json()
        self.assertEqual(result['code'], code, result)
        self.assertIs(result['success'], code == 'SUCCESS')
        self.assertNotIn('temporary-test-password', response.text)
        self.assertNotIn('wrong-password', response.text)
        return result

    async def test_saved_and_unsaved_password_login_is_read_only(self):
        first = self.saved(self.form['password'])
        second = self.saved('wrong-password')
        snapshot = self.snapshot()
        with self.assertLogs(level='INFO') as logs:
            await self.check({'id': first, 'host': 'invalid host', 'port': -1, 'password': 'wrong-password'}, 'SUCCESS')
            await self.check({'id': second}, 'AUTH_FAILED')
            await self.check(self.form | {'password': 'wrong-password'}, 'AUTH_FAILED')
            await self.check(self.form, 'SUCCESS')
        self.assertEqual(self.events.count('password'), 4)
        self.assertNotIn('session', self.events)
        self.assertEqual(self.events.count('closed'), 4)
        self.assertNotIn('temporary-test-password', str(logs.output))
        self.assertNotIn('wrong-password', str(logs.output))
        self.assertEqual(self.snapshot(), snapshot)

    async def test_validation_and_missing_credentials_do_not_connect(self):
        with patch.object(asyncssh, 'connect') as connect:
            for body in ({}, {'id': 0}, {'id': True}, {'id': -1}, {'id': 2**63},
                         self.form | {'host': ' '}, self.form | {'username': ' '},
                         self.form | {'password': ' '}, self.form | {'password': '-----BEGIN OPENSSH PRIVATE KEY-----'},
                         self.form | {'host': 'ssh://bad-host'}, self.form | {'port': 0},
                         self.form | {'port': True}, self.form | {'port': 65536}, self.form | {'port': '22'}):
                await self.check(body, 'INVALID_PARAM')
            await self.check({'id': self.saved('')}, 'INVALID_PARAM')
            await self.check({'id': self.saved('bad', account=None)}, 'INVALID_PARAM')
            await self.check({'id': self.saved('bad', credential='broken-ciphertext')}, 'INTERNAL')
            missing = await self.check({'id': 99999}, 'INTERNAL')
            self.assertEqual(missing['message'], '服务器不存在')
            connect.assert_not_called()

    async def test_default_port_and_internal_failure_are_sanitized(self):
        with patch.object(asyncssh, 'connect', side_effect=RuntimeError(self.form['password'])) as connect:
            body = {'host': 'server.example', 'account': 'runner', 'credential': self.form['password']}
            for params in ({}, {'port': None}, {'port': ''}, {'port': 65535}):
                await self.check(body | params, 'INTERNAL')
                self.assertEqual(connect.call_args.kwargs['port'], params.get('port') or 22)
                self.assertEqual(connect.call_args.kwargs['preferred_auth'], 'password')

    async def test_untrusted_server_never_receives_password(self):
        server_ssh.settings.ssh_known_hosts.write_bytes(b'')
        result = await self.check(self.form, 'INTERNAL')
        self.assertEqual(result['reason'], 'HOST_KEY_UNVERIFIED')
        self.assertIn('主机密钥', result['message'])
        self.assertNotIn('password', self.events)

    async def test_changed_host_key_blocks_saved_password_and_preserves_trust(self):
        known_hosts = server_ssh.settings.ssh_known_hosts
        old_key = asyncssh.generate_private_key('ssh-ed25519')
        original = f'[127.0.0.1]:{self.port} '.encode() + old_key.export_public_key()
        known_hosts.write_bytes(original)
        result = await self.check({'id': self.saved(self.form['password'])}, 'INTERNAL')
        self.assertEqual(result['reason'], 'HOST_KEY_UNVERIFIED')
        self.assertNotIn('password', self.events)
        self.assertEqual(known_hosts.read_bytes(), original)

    async def test_no_auth_server_does_not_count_as_password_success(self):
        await self.check(self.form | {'username': 'anonymous'}, 'AUTH_FAILED')
        self.assertNotIn('password', self.events)

    async def test_timeout_closes_stalled_handshake_and_refused_port(self):
        closed = asyncio.Event()

        async def stalled(reader, writer):
            try:
                await reader.read()
            finally:
                writer.close()
                closed.set()

        async with await asyncio.start_server(stalled, '127.0.0.1', 0) as listener:
            port = listener.sockets[0].getsockname()[1]
            with patch.object(server_ssh, 'SSH_TIMEOUT', 0.25):
                await self.check(self.form | {'port': port}, 'TIMEOUT')
            await asyncio.wait_for(closed.wait(), 2)
        await self.check({'id': self.saved(self.form['password'], port=port)}, 'UNREACHABLE')

    async def test_requires_existing_login(self):
        del self.app.dependency_overrides[require_user]
        response = await self.client.post('/api/v1/server/sshTest', json=self.form)
        self.assertEqual(response.status_code, 401)
        self.assertNotIn('temporary-test-password', response.text)
        self.assertEqual(self.events, [])
