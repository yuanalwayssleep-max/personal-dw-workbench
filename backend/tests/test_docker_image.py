"""REQ-000030：真实回环 SSH，模拟远端 Docker 的输出和退出码。"""
from datetime import datetime
from unittest.mock import patch

from sqlalchemy.orm import sessionmaker

from app.modules.image.pull_models import PullTask, PullItem
from app.modules.auth.router import require_user
from app.modules.image import service
from app.workers.image_worker import DockerPullWorker
from tests.docker_server_case import DockerServerCase

ROOT = '/api/v1/env/docker-image'


class PullApiCase(DockerServerCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        PullTask.__table__.create(self.conn)
        PullItem.__table__.create(self.conn)
        self.worker = DockerPullWorker(sessionmaker(self.conn, join_transaction_mode='create_savepoint'))

    async def pull(self, images, server=1):
        response = await self.client.post(ROOT + '/pull', json={'serverId': server, 'images': images})
        self.assertEqual(response.json()['code'], 0)
        data = response.json()['data']
        if not data['success']:
            return data
        self.assertEqual(response.status_code, 202)
        self.assertEqual(data['status'], 'queued')
        # 单连接测试按序消费；多实例并发使用独立数据库连接测试。
        for _ in data['items']:
            claim = self.worker.queue.claim(1)
            self.assertIsNotNone(claim)
            await self.worker.run_claim(claim)
        return (await self.client.get(f"{ROOT}/pull-tasks/{data['taskId']}")).json()['data']


class DockerImageTest(PullApiCase):

    async def test_presets_and_auth(self):
        presets = (await self.client.get(ROOT + '/presets')).json()['data']['presets']
        self.assertEqual([item['label'] for item in presets],
                         ['Node.js', 'Python', 'Java', 'MySQL', 'PostgreSQL', 'Redis', 'Nginx', 'Git'])
        self.assertTrue(all(set(item) == {'key', 'label'} for item in presets))
        del self.app.dependency_overrides[require_user]
        self.assertEqual((await self.client.get(ROOT + '/presets')).status_code, 401)
        self.assertEqual((await self.client.post(ROOT + '/pull', json={})).status_code, 401)
        self.assertEqual((await self.client.get(ROOT + '/pull-tasks')).status_code, 401)
        self.assertEqual((await self.client.get(ROOT + '/pull-tasks/1')).status_code, 401)

    async def test_reject_invalid_request_before_any_command(self):
        for images, server, message in [([], 1, '请至少选择一个镜像'), (['redis'] * 9, 1, '最多'),
                                        (['redis', 'tomcat'], 1, '非法镜像项'), (['node:latest'], 1, '非法'),
                                        (['java;date'], 1, '非法'), (['redis'], True, '请选择服务器'),
                                        (['python'], 4, '停用'), (['nodejs'], 9999, '不存在')]:
            data = await self.pull(images, server)
            self.assertFalse(data['success'])
            self.assertIn(message, data['message'])
            self.assertEqual(data['items'], [])
        self.assertEqual(self.commands, [])

    async def test_ssh_or_docker_unavailable_does_not_pull(self):
        self.errors['version'] = 'private server detail'
        for server, reason in [(3, '服务器连接失败'), (2, 'Docker 环境不可用')]:
            data = await self.pull(['mysql', 'postgresql'], server)
            self.assertEqual(data['status'], 'failed')
            self.assertTrue(all(reason in item['message'] for item in data['items']))
            self.assertEqual((data['successCount'], data['failCount']), (0, 2))
        self.assertEqual(self.commands, [['docker', 'version']] * 2)

    async def test_pull_order_preset_tags_and_fresh_repeat(self):
        keys = ['nodejs', 'mysql', 'redis', 'nginx', 'java', 'python', 'postgresql', 'git']
        tags = ['node:latest', 'mysql:latest', 'redis:latest', 'nginx:latest',
                'eclipse-temurin:latest', 'python:latest', 'postgres:latest', 'alpine/git:latest']
        expected = [cmd for tag in tags for cmd in (['docker', 'version'], ['docker', 'pull', '--quiet', tag])]
        first = await self.pull(keys)
        self.assertEqual((first['serverId'], first['serverName']), (1, '节点1'))
        self.assertEqual((first['successCount'], first['failCount']), (len(keys), 0))
        self.assertEqual([row['key'] for row in first['items']], keys)
        self.assertEqual([row['image'] for row in first['items']], tags)
        for row in first['items']:
            self.assertTrue(row['success'])
            self.assertEqual(row['message'], '')
            self.assertGreaterEqual(row['durationMs'], 0)
            self.assertIsNotNone(datetime.fromisoformat(row['finishedAt']).tzinfo)
        second = await self.pull(keys)
        self.assertGreater(second['items'][0]['finishedAt'], first['items'][0]['finishedAt'])
        self.assertEqual([cmd for cmd in self.commands if cmd[1] != 'image'], expected * 2)

    async def test_failure_output_redacted_truncated_and_continues(self):
        self.errors['mysql:latest'] = ('denied https://me:private@site/image?token=private\n'
                                       'Authorization: Bearer private\n' + '错' * 600)
        data = await self.pull(['nodejs', 'mysql', 'redis'], 2)
        self.assertEqual(data['status'], 'partial_failed')
        self.assertEqual((data['successCount'], data['failCount']), (2, 1))
        self.assertEqual([item['success'] for item in data['items']], [True, False, True])
        reason = data['items'][1]['message']
        self.assertIn('denied', reason)
        self.assertNotIn('private', reason)
        self.assertEqual(len(reason), 500)

    async def test_timeout_continues_and_all_failed_is_accepted(self):
        self.slow = 'redis:latest'
        with patch.object(service, 'PULL_TIMEOUT', 0.12):
            data = await self.pull(['redis', 'nginx'])
        self.assertIn('超时', data['items'][0]['message'])
        self.assertTrue(data['items'][1]['success'])
        self.errors['pull'] = 'repository unavailable'
        data = await self.pull(['java', 'python'])
        self.assertEqual((data['status'], data['successCount'], data['failCount']), ('failed', 0, 2))
