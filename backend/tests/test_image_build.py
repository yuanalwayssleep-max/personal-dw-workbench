"""在隔离 PostgreSQL 和回环 SSH 上校验构建和清单回写。"""
import shlex

from sqlalchemy import select

from app.modules.auth.router import require_user
from app.modules.image.models import DockerImage, DockerImageLayerDetail
from app.modules.image.sync import utc_now
from tests.test_docker_image import PullApiCase

BUILD = '/api/v1/env/docker-image/build'
BASE = 'sha256:' + 'a' * 64
BUILT = 'sha256:' + 'b' * 64
BODY = dict(serverId=1, imageRecordId=1, imageId=BASE, repository='workbench/dev', tag='v1', tools=['python', 'git'])


class ImageBuildTest(PullApiCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        for model in (DockerImage, DockerImageLayerDetail):
            model.__table__.create(self.conn)
        self.conn.execute(DockerImage.__table__.insert().values(server_id=1, repository='node', tag='22',
                                                                image_id=BASE, update_time=utc_now()))
        self.recipe = ''
        self.conflict = False

    async def execute(self, process):
        cmd = shlex.split(process.command)
        self.commands.append(cmd)
        if cmd[1:3] == ['image', 'inspect']:
            if cmd[-1] == 'node:22':
                process.stdout.write(BASE)
            elif self.errors.get('sync'):
                process.exit(1)
                return
            else:
                process.stdout.write(f'{BUILT}|2048|2026-01-01T00:00:00Z|[]')
        elif cmd[1:3] == ['image', 'ls'] and self.conflict and self.recipe:
            process.stdout.write(BASE)
        elif cmd[1] == 'build':
            self.recipe = await process.stdin.read()
            if self.errors.get('build'):
                process.stderr.write('secret internal error')
                process.exit(1)
                return
            process.stdout.write(BUILT + '\n')
        process.exit(0)

    async def test_build_and_sync(self):
        preview = await self.client.post(BUILD + '/preview', json=BODY)
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertFalse(self.commands)
        result = await self.client.post(BUILD, json=BODY)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(result.json()['data'], dict(image='workbench/dev:v1', imageId=BUILT, syncWarning=''))
        self.assertEqual(self.recipe, preview.json()['data']['dockerfile'])
        self.assertTrue(self.recipe.startswith('FROM node:22\n'))
        self.assertIn('python3', self.recipe)
        self.assertIn('git', self.recipe)
        self.assertIn(['docker', 'image', 'tag', '--', BUILT, 'workbench/dev:v1'], self.commands)
        self.assertEqual(self.conn.scalar(select(DockerImage.image_id).where(DockerImage.tag == 'v1')), BUILT)
        self.assertEqual((await self.client.post(BUILD, json=BODY)).status_code, 409)

    async def test_reject_invalid_and_unauthenticated_build(self):
        for edit, status in [({'serverId': 4}, 400), ({'serverId': 2}, 409), ({'imageId': BUILT}, 409),
                             ({'tools': ['git;pwd']}, 400), ({'repository': 'app\nRUN id'}, 422),
                             ({'tag': '--no-cache'}, 422), ({'dockerfile': 'FROM node'}, 422)]:
            self.assertEqual((await self.client.post(BUILD, json=BODY | edit)).status_code, status)
        del self.app.dependency_overrides[require_user]
        self.assertEqual((await self.client.post(BUILD, json=BODY)).status_code, 401)
        self.assertFalse(self.commands)

    async def test_build_failure_and_late_tag_conflict(self):
        self.errors['build'] = True
        response = await self.client.post(BUILD, json=BODY)
        self.assertEqual(response.status_code, 502)
        self.assertNotIn('secret', response.text)
        self.errors.clear()
        self.recipe = ''
        self.conflict = True
        self.assertEqual((await self.client.post(BUILD, json=BODY)).status_code, 409)
        self.assertFalse(any('tag' in cmd for cmd in self.commands))
        self.assertEqual(self.conn.scalars(select(DockerImage.image_id)).all(), [BASE])

    async def test_tagged_image_sync_failure_warns_without_false_catalog_entry(self):
        self.errors['sync'] = True
        response = await self.client.post(BUILD, json=BODY)
        self.assertEqual(response.status_code, 201)
        self.assertIn('同步失败', response.json()['data']['syncWarning'])
        self.assertEqual(self.conn.scalars(select(DockerImage.image_id)).all(), [BASE])
