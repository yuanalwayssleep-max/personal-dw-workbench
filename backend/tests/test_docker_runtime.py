"""远程 Docker 共用的连接与执行目标核验。"""
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from app.infrastructure.docker import client as docker
from app.infrastructure.docker import containers
from app.infrastructure.ssh import client as ssh
from app.modules.server.docker_host import load_server


class DockerRuntimeTest(IsolatedAsyncioTestCase):
    def test_snapshot_releases_query_session_and_keeps_credential_encrypted(self):
        db = Mock()
        db.get.return_value = SimpleNamespace(id=1, name='dev', host='dev.invalid', port=22,
                                              account='runner', credential='encrypted-value', status=1)
        with patch.object(docker, 'decrypt') as decrypt:
            host = load_server(db, 1)
            decrypt.assert_not_called()
        db.close.assert_called_once()
        self.assertEqual(host.credential, 'encrypted-value')
        self.assertNotIn(host.credential, repr(host))
        db.get.return_value.status = 0
        with self.assertRaisesRegex(docker.DockerError, '已停用'):
            load_server(db, 1)
        self.assertEqual(db.close.call_count, 2)

    def test_ssh_rejects_ambiguous_auth_and_disables_fallback(self):
        with patch('asyncssh.connect') as connect:
            for auth in ({}, dict(password='example', private_key='example')):
                with self.assertRaises(ValueError):
                    ssh.connect('dev.invalid', 22, 'runner', known_hosts=None, **auth)
            connect.assert_not_called()
            ssh.connect('dev.invalid', 22, 'runner', known_hosts=None, password='example')
            opts = connect.call_args.kwargs
            self.assertEqual(opts['known_hosts'], ())
            self.assertIsNone(opts['agent_path'])
            self.assertIsNone(opts['config'])
            self.assertIsNone(opts['client_keys'])
            self.assertFalse(opts['public_key_auth'])
            self.assertFalse(opts['kbdint_auth'])
            self.assertTrue(opts['password_auth'])

    async def test_only_explicit_missing_target_counts_as_absent(self):
        result = SimpleNamespace(exit_status=1, stderr='Error: No such object: box.1\n')
        connection = SimpleNamespace(run=AsyncMock(return_value=result))
        self.assertIsNone(await containers.inspect_container(connection, 'box.1', '{{.Id}}'))
        for detail in ('No such container: boxX1', 'No such container: BOX.1', 'private failure'):
            result.stderr = detail
            with self.assertRaises(containers.InspectionError) as raised:
                await containers.inspect_container(connection, 'box.1', '{{.Id}}')
            self.assertNotIn(detail, str(raised.exception))
