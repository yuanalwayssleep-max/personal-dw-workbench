"""镜像管理与沙箱实例测试共享的 PostgreSQL 隔离环境和回环 SSH 服务。"""
import asyncio
import shlex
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
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import engine, get_db
from app.main import create_app
from app.modules.server.models import ExecutionServer
from app.modules.auth.router import require_user
from app.infrastructure.docker import client as container_docker

SECRET = 'test-only-password'


class TestServer(asyncssh.SSHServer):
    def __init__(self, public_key):
        self.public_key = public_key

    def public_key_auth_supported(self):
        return True

    def validate_public_key(self, username, key):
        return username == 'runner' and key == self.public_key

    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        return username == 'runner' and password == SECRET


class DockerServerCase(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        host_key = asyncssh.generate_private_key('ssh-ed25519')
        client_key = asyncssh.generate_private_key('ssh-ed25519')
        self.errors = {}
        self.commands = []
        self.slow = None
        listener = await asyncssh.listen('127.0.0.1', 0, server_host_keys=[host_key],
                                         server_factory=lambda: TestServer(client_key.convert_to_public()),
                                         process_factory=self.execute)
        self.addAsyncCleanup(listener.wait_closed)
        self.addCleanup(listener.close)
        known_hosts = Path(self.enterContext(TemporaryDirectory())) / 'known_hosts'
        known_hosts.write_bytes(f'[127.0.0.1]:{listener.get_port()} '.encode() + host_key.export_public_key())
        key = Fernet.generate_key()
        config = settings.model_copy(update={'code_dev_encryption_key': SecretStr(key.decode()),
                                             'ssh_known_hosts': known_hosts})
        self.enterContext(patch.object(container_docker, 'settings', config))
        self.conn = self.enterContext(engine.connect())
        self.addCleanup(self.conn.begin().rollback)
        schema = 'test_docker_' + uuid4().hex
        self.conn.exec_driver_sql(f'CREATE SCHEMA {schema}')
        self.conn.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
        ExecutionServer.__table__.create(self.conn)
        for pk in range(1, 5):
            password = 'invalid' if pk == 3 else SECRET
            if pk == 2:
                password = client_key.export_private_key().decode()
            self.conn.execute(ExecutionServer.__table__.insert().values(
                id=pk, name=f'节点{pk}', host='127.0.0.1', port=listener.get_port(), account='runner',
                credential=Fernet(key).encrypt(password.encode()).decode(), status=int(pk != 4)))

        def database():
            with Session(self.conn, join_transaction_mode='create_savepoint') as db:
                yield db

        self.app = create_app()
        self.app.dependency_overrides[get_db] = database
        self.app.dependency_overrides[require_user] = lambda: SimpleNamespace(id=42)
        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app=self.app),
                                                               base_url='http://test'))

    async def execute(self, process):
        args = shlex.split(process.command)
        self.commands.append(args)
        action = args[1]
        if self.slow and args[-1] == self.slow:
            await asyncio.sleep(0.3)
        error = self.errors.get(args[-1]) or self.errors.get(action)
        if error:
            process.stderr.write(error)
            process.exit(1)
            return
        process.exit(0)
