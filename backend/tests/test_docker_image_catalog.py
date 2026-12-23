"""REQ-000031：隔离 PostgreSQL、回环 SSH 和镜像清单的同步与查询。"""
import json
import shlex
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.image.models import DockerImage as Image, DockerImageLayerDetail as Layer
from app.modules.auth.router import require_user
from app.infrastructure.docker import client as docker
from app.modules.image import sync
from app.modules.server.docker_host import load_server
from tests.test_docker_image import PullApiCase

ROOT = '/api/v1/docker/image'
DETAIL = ROOT + '/layer-detail'
ID = 'sha256:' + 'a' * 64
TIME = '2026-01-01T10:00:00+08:00'


class CatalogTest(PullApiCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        Image.__table__.create(self.conn)
        Layer.__table__.create(self.conn)
        self.digests = ['sha256:' + f'{i:064x}' for i in range(1, 26)]
        self.refs = f'library/redis|7|{ID}'
        self.fail_inspect = False
        self.remote_id = ID

    async def execute(self, process):
        cmd = shlex.split(process.command)
        if cmd[1] != 'image':
            return await super().execute(process)
        self.commands.append(cmd)
        if cmd[2] in self.errors:
            process.stderr.write(self.errors[cmd[2]])
            process.exit(1)
            return
        if cmd[2] == 'ls':
            process.stdout.write(self.refs)
        elif cmd[2] == 'inspect' and '{{.Id}}' in cmd:
            process.stdout.write(self.remote_id)
        elif cmd[2] == 'inspect':
            if self.fail_inspect:
                process.exit(1)
                return
            process.stdout.write(f'{ID}|10000|{TIME}|' + json.dumps(self.digests))
        elif cmd[2] == 'history':
            process.stdout.write(''.join(f'{i}|{TIME}\n0|{TIME}\n' for i in range(len(self.digests), 0, -1)))
        process.exit(0)

    async def collect(self, server_id=1):
        with Session(self.conn, join_transaction_mode='create_savepoint') as db:
            server = load_server(db, server_id)
            async with docker.connect(server) as ssh:
                return await sync.sync_server(ssh, db, server_id)

    async def detail(self, **params):
        res = await self.client.get(DETAIL, params={'imageId': ID} | params)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    async def test_pull_populates_catalog_and_ordered_pages(self):
        result = await self.pull(['redis'])
        item = result['items'][0]
        self.assertTrue(item['success'])
        self.assertNotIn('syncWarning', item)
        page = (await self.client.get(ROOT + '/list', params={'serverId': 1, 'keyword': 'RED'})).json()['data']
        self.assertEqual(page['total'], 1)
        self.assertEqual(page['list'][0], dict(id=self.conn.scalar(select(Image.id)), serverId=1,
                         serverName='节点1', repository='redis', tag='latest',
                         imageId=ID, imageName='redis', size=10000, createTime='2026-01-01T02:00:00Z'))
        for filters in ({'serverId': 2}, {'keyword': '%'}):
            self.assertEqual((await self.client.get(ROOT + '/list', params=filters)).json()['data']['total'], 0)
        first = (await self.detail())['data']
        second = (await self.detail(pageNo=2))['data']
        self.assertEqual((first['pageNo'], first['pageSize'], first['total']), (1, 20, 25))
        self.assertEqual((second['pageNo'], second['total'], len(second['list'])), (2, 25, 5))
        rows = first['list'] + second['list']
        self.assertEqual([r['layerOrder'] for r in rows], list(range(1, 26)))
        self.assertEqual([r['layerDigest'] for r in rows], self.digests)
        self.assertEqual([r['layerSize'] for r in rows], list(range(1, 26)))
        self.assertEqual((await self.detail(pageNo=2))['data'], second)
        self.assertEqual((await self.detail(pageNo=3))['data']['list'], [])
        self.assertEqual((await self.detail(pageSize=200))['data']['list'], rows)

    async def test_preset_filter_by_display_name_across_tags_and_servers(self):
        self.refs = '\n'.join(f'{repo}|latest|{ID}' for repo in
                              ('node', 'mynode', 'registry:5000/tool/node', 'postgres', 'eclipse-temurin'))
        await self.collect()
        self.refs = f'node|20-alpine|{ID}'
        await self.collect(2)
        for key, total in [('', 6), ('nodejs', 3), ('java', 1), ('postgresql', 1), ('redis', 0)]:
            result = await self.client.get(ROOT + '/list', params={'imageName': key, 'pageSize': 1})
            self.assertEqual(result.json()['data']['total'], total)
            self.assertEqual(len(result.json()['data']['list']), min(total, 1))
        params = dict(imageName='nodejs', serverId=2, keyword='ALPINE')
        result = await self.client.get('/api/v1/docker/image/list', params=params)
        self.assertEqual([r['tag'] for r in result.json()['data']['list']], ['20-alpine'])
        invalid = await self.client.get(ROOT + '/list', params={'imageName': 'node:latest'})
        self.assertEqual(invalid.json()['code'], 40001)

    async def test_removed_preset_is_rejected(self):
        self.refs = f'docker/sandbox-templates|codex|{ID}\ndocker/sandbox-templates|other|{ID}'
        await self.collect()
        result = await self.client.get(ROOT + '/list', params={'imageName': 'codex-cli'})
        self.assertEqual(result.json()['code'], 40001)

    async def test_delete_one_reference_then_last_reference(self):
        self.refs += f'\nlibrary/redis|latest|{ID}'
        await self.collect()
        self.refs = f'library/redis|7|{ID}'
        await self.collect(2)
        rows = (await self.client.get(ROOT + '/list')).json()['data']['list']
        self.commands.clear()
        for remaining, row in zip((2, 1, 0), sorted(rows, key=lambda r: r['serverId'])):
            path = f"{ROOT}/{row['id']}"
            response = await self.client.delete(path, params={'imageId': row['imageId']})
            self.assertEqual(response.json(), dict(code=0, message='镜像删除成功', data=None))
            ref = f"{row['repository']}:{row['tag']}"
            self.assertEqual(self.commands[-1], ['docker', 'image', 'rm', '--', ref])
            self.assertEqual(len(self.conn.scalars(select(Image.id)).all()), remaining)
            self.assertEqual(len(self.conn.scalars(select(Layer.id)).all()), 25 if remaining else 0)
            repeated = await self.client.delete(path, params={'imageId': ID})
            self.assertEqual((repeated.status_code, repeated.json()['code']), (404, 40401))
        self.assertEqual(sum(cmd[2] == 'rm' for cmd in self.commands), 3)

    async def test_delete_stale_in_use_or_failed_keeps_record(self):
        await self.collect()
        pk = self.conn.scalar(select(Image.id))
        path = f'/api/v1/docker/image/{pk}'
        self.commands.clear()
        for params, code in [({}, 400), ({'imageId': 'short'}, 400), ({'imageId': self.digests[0]}, 409)]:
            response = await self.client.delete(path, params=params)
            self.assertEqual(response.status_code, code)
        self.assertEqual(self.commands, [])
        self.remote_id = self.digests[0]
        self.assertEqual((await self.client.delete(path, params={'imageId': ID})).status_code, 409)
        self.assertEqual([cmd[2] for cmd in self.commands], ['inspect'])
        self.remote_id = ID
        for action, reason, status in [('inspect', 'private connection', 502), ('rm', 'conflict: private', 409),
                                       ('rm', 'private credentials', 502)]:
            self.errors = {action: reason}
            res = await self.client.delete(path, params={'imageId': ID})
            self.assertEqual((res.status_code, res.json()['code']), (status, status * 100 + 1))
            self.assertNotIn('private', res.text)
            self.assertEqual(self.conn.scalar(select(Image.id)), pk)
            self.assertEqual((await self.detail())['data']['total'], 25)
        self.errors = {'inspect': 'Error response from daemon: No such image: library/redis:7'}
        self.assertEqual((await self.client.delete(path, params={'imageId': ID})).json()['code'], 0)
        self.assertEqual(self.commands[-1][2], 'inspect')
        self.assertIsNone(self.conn.scalar(select(Image.id)))

    async def test_delete_protects_queued_pull(self):
        self.refs = f'redis|latest|{ID}'
        await self.collect()
        path = f'{ROOT}/{self.conn.scalar(select(Image.id))}'
        self.commands.clear()
        submitted = await self.client.post('/api/v1/env/docker-image/pull', json={'serverId': 1, 'images': ['redis']})
        self.assertEqual(submitted.status_code, 202)
        for claim in (False, True):
            if claim:
                active = self.worker.queue.claim(1)
            response = await self.client.delete(path, params={'imageId': ID})
            self.assertEqual(response.status_code, 409)
            self.assertIn('拉取', response.json()['message'])
        self.worker.queue.finish(active, {'success': False, 'message': 'failed'})
        self.assertEqual(self.commands, [])

    async def test_delete_rolls_back_catalog_if_layer_cleanup_fails(self):
        await self.collect()
        pk = self.conn.scalar(select(Image.id))
        # 在隔离 schema 中阻止层删除，验证主记录不会单独提交。
        self.conn.exec_driver_sql('CREATE TABLE hold_layer (id bigint REFERENCES t_env_image_layer(id))')
        self.conn.exec_driver_sql('INSERT INTO hold_layer SELECT id FROM t_env_image_layer LIMIT 1')
        res = await self.client.delete(f'{ROOT}/{pk}', params={'imageId': ID})
        self.assertEqual((res.status_code, res.json()['code']), (503, 50301))
        self.assertIn('重新同步', res.json()['message'])
        self.assertEqual(self.conn.scalar(select(Image.id)), pk)
        self.assertEqual((await self.detail())['data']['total'], 25)

    async def test_empty_missing_and_orphans(self):
        self.digests = []
        await self.collect()
        self.assertEqual((await self.detail())['data'], dict(total=0, list=[], pageNo=1, pageSize=20))
        self.digests = [ID]
        await self.collect()
        self.conn.execute(delete(Image))
        self.assertIsNotNone(self.conn.scalar(select(Layer.id)))
        self.assertEqual(await self.detail(), dict(code=40401, data=None, message='该镜像不存在或已被删除，请刷新列表后重试'))

    async def test_sync_endpoint_and_failure_preserves_catalog(self):
        from fastapi import HTTPException
        from app.modules.auth.access import Access, check_endpoint

        endpoint = ROOT + "/sync"
        with self.assertRaises(HTTPException):
            check_endpoint(Access((), frozenset({"image.read", "image.create"})), "image", "sync_images", "POST")
        check_endpoint(Access((), frozenset({"image.update"})), "image", "sync_images", "POST")
        self.assertEqual((await self.client.post(endpoint, json={"serverId": 4})).status_code, 400)
        self.assertFalse(self.commands)
        response = await self.client.post(endpoint, json={"serverId": 1})
        self.assertEqual(response.json()["data"], {"serverId": 1, "count": 1}, response.text)
        self.fail_inspect = True
        self.assertEqual((await self.client.post(endpoint, json={"serverId": 1})).status_code, 400)
        self.assertEqual((await self.detail())["data"]["total"], 25)
        del self.app.dependency_overrides[require_user]
        self.assertEqual((await self.client.post(endpoint, json={"serverId": 1})).status_code, 401)

    async def test_refresh_multiple_servers_atomicity_and_cleanup(self):
        await self.collect()
        await self.collect(2)
        self.digests = self.digests[:2]
        await self.collect()
        self.assertEqual((await self.detail())['data']['total'], 2)
        self.fail_inspect = True
        with self.assertRaises(docker.DockerError):
            await self.collect()
        self.assertEqual((await self.detail())['data']['total'], 2)
        self.refs = ''
        await self.collect()
        self.assertEqual((await self.detail())['data']['total'], 2)
        await self.collect(2)
        self.assertEqual((await self.detail())['code'], 40401)

    async def test_invalid_and_unauthenticated(self):
        for params in ({}, {'imageId': ' '}, {'imageId': 'x'*129}, {'imageId': ID, 'pageNo': 0},
                       {'imageId': ID, 'pageSize': 201}, {'imageId': ID, 'pageSize': 0}):
            result = await self.client.get(DETAIL, params=params)
            self.assertEqual(result.json()['code'], 40001)
        del self.app.dependency_overrides[require_user]
        for path in ('/list', '/layer-detail'):
            self.assertEqual((await self.client.get(ROOT + path, params={'imageId': ID})).status_code, 401)
        self.assertEqual((await self.client.delete(ROOT + '/1', params={'imageId': ID})).status_code, 401)

    async def test_sql_upgrade_repeated_and_failed_replacement_rolls_back(self):
        directory = Path(__file__).resolve().parents[2] / 'sql/postgresql'
        sql = (directory / 'schema/create_docker_image.sql').read_text()
        self.assertIn(sql.strip(), (directory / 'init/schema.sql').read_text())
        Layer.__table__.drop(self.conn)
        Image.__table__.drop(self.conn)
        self.conn.exec_driver_sql(sql)
        await self.collect()
        self.conn.exec_driver_sql(sql)
        indexes = inspect(self.conn).get_indexes(Layer.__tablename__)
        self.assertEqual({idx['name'] for idx in indexes}, {'uk_image_layer', 'idx_image_id'})
        row = dict(layer_order=1, layer_digest=ID)
        snap = sync.Snapshot(ID, 1, datetime(2026, 1, 1), [row, row])
        with Session(self.conn, join_transaction_mode='create_savepoint') as db, self.assertRaises(IntegrityError):
            sync.store(db, 1, {('library/redis', '7'): snap}, sync.utc_now())
        self.assertEqual((await self.detail())['data']['total'], 25)
        self.assertEqual(self.conn.scalar(select(Image.size)), 10000)

    def test_unknown_layer_metadata_is_not_invented(self):
        rows = sync.parse_layers([ID, ID], '100|' + TIME)
        self.assertTrue(all(r['layer_size'] is None and r['create_time'] is None for r in rows))
