"""隔离 PostgreSQL 与临时 HOME。执行实际文件操作，Docker 和 SSH 均由测试替身提供。"""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import shlex
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

import yaml
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import ProjectCommands
from app.core.database import engine, get_db
from app.infrastructure.docker.client import SandboxError
from app.infrastructure.docker.project_workspace import ProjectBox
from app.modules.company.models import Company
from app.modules.project.models import WorkspaceProject
from app.modules.sandbox.project_workspace import project_sandbox
from app.core.schema import initialize_schema
from app.main import create_app
from app.modules.auth.router import require_user
from app.modules.auth.models import AuthUser
from app.modules.agent_tasks import service as tasks
from app.modules.agent_tasks.schemas import TaskRequest
from app.modules.code_repository.models import CodeRepo
from app.modules.image.models import DockerImage
from app.modules.image.sync import utc_now
from app.modules.sandbox import remote
from app.modules.sandbox.models import Sandbox, Service
from app.modules.server.models import ExecutionServer

ROOT = '/api/v1/env/sandboxes'
SECRET = 'test-$value;echo x'
BODY = dict(sandboxName='开发环境', serverId=1, services=[
    dict(serviceName='api', imageId=1, serviceType='development', ports=['18000:8000']),
    dict(serviceName='db', imageId=2, volumes=['pgdata:/var/lib/postgresql/data'],
         environment={'POSTGRES_PASSWORD': SECRET}),
])
FAKE = """#!/bin/sh
echo "$*" >> "$HOME/calls"
if test "$1" = inspect; then
    cat "$HOME/inspection"
    exit 0
fi
if test "$1" = exec; then
    touch "$HOME/executed"
    exit 0
fi
if test "$1" = volume; then
    if test "$2" = ls; then
        echo "$(basename "$PWD")_previous"
        echo "other_project_data"
    fi
    exit 0
fi
if test "$1" = ps; then
    if test -f "$HOME/active"; then echo abc; fi
    exit 0
fi
case " $* " in
 *" config -q "*) test -f compose.yaml && test -f .env && test ! -f "$HOME/fail" ;;
 *" up "*) touch "$HOME/active" ;;
 *" stop "*) rm -f "$HOME/active" ;;
 *" down "*) test ! -f "$HOME/fail" ;;
 *" ps --status running -q api "*) cat "$HOME/containers" ;;
 *" ps "*)
    state=exited
    if test -f "$HOME/active"; then state=running; fi
    for name in api db; do
        printf '{"Service":"%s","Name":"box","State":"%s"}\\n' "$name" "$state"
    done ;;
 *) exit 99 ;;
esac
"""


class ComposeTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        schema = 'compose_test_' + uuid4().hex
        with engine.begin() as conn:
            conn.exec_driver_sql(f'CREATE SCHEMA {schema}')

        def cleanup():
            with engine.begin() as conn:
                conn.exec_driver_sql(f'DROP SCHEMA {schema} CASCADE')

        self.addCleanup(cleanup)
        self.engine = create_engine(engine.url, connect_args={'options': f'-csearch_path={schema}'})
        self.addCleanup(self.engine.dispose)
        initialize_schema(self.engine)
        with Session(self.engine) as db, db.begin():
            db.add(ExecutionServer(id=1, name='server', host='test.invalid', account='dev_app'))
            db.flush()
            for i, name in enumerate(['python', 'postgres'], 1):
                db.add(DockerImage(id=i, server_id=1, repository=name, tag='latest',
                                   image_id='sha256:'+str(i)*64, update_time=utc_now()))
        self.home = Path(self.enterContext(TemporaryDirectory()))
        exe = self.home / 'docker'
        exe.write_text(FAKE)
        exe.chmod(0o700)

        @asynccontextmanager
        async def connect(host):
            yield SimpleNamespace(run=self.run_remote)

        self.enterContext(patch.object(remote.docker, 'connect', connect))
        self.user = SimpleNamespace(id=1, role='user')
        app = create_app()
        app.dependency_overrides[require_user] = lambda: self.user

        def database():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = database
        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app=app), base_url='http://test'))

    async def run_remote(self, command, *, input='', **kwargs):
        self.assertNotIn(SECRET, command)
        proc = await asyncio.create_subprocess_exec(*shlex.split(command), env=dict(
            HOME=str(self.home), PATH=f'{self.home}:/usr/bin:/bin:/sbin:/usr/sbin'),
            stdin=-1, stdout=-1, stderr=-1)
        stdout, stderr = await proc.communicate(input.encode() if isinstance(input, str) else input)
        return SimpleNamespace(exit_status=proc.returncode, stdout=stdout.decode(), stderr=stderr.decode())

    async def asyncTearDown(self):
        self.assertFalse((self.home/'x').exists())

    async def request(self, method, path='', status=200, body=None):
        response = await self.client.request(method, ROOT+path, json=body)
        self.assertNotIn(SECRET, response.text)
        self.assertEqual(response.status_code, status, response.text)
        if status < 300:
            return response.json()['data']

    async def test_image_selection(self):
        with Session(self.engine) as db, db.begin():
            for i, (repo, tag) in enumerate([('mysql', '8'), ('postgres', '16'), ('nginx', 'latest'),
                                             ('redis', '7'), ('alpine/git', 'latest')], 3):
                db.add(DockerImage(id=i, server_id=1, repository=repo, tag=tag,
                                   image_id='sha256:'+str(i)*64, update_time=utc_now()))
        selection = dict(serverId=1, imageIds=[1, 2, 3, 4, 5, 6, 7])
        await self.request('POST', status=400, body=selection)
        await self.request('POST', '/preview', 400, selection | dict(sandboxName='   '))
        body = selection | dict(sandboxName=' 数据分析开发 ')
        for ids, status in [([], 400), ([1, 1], 400), ([1, 99], 409)]:
            await self.request('POST', status=status, body=body | dict(imageIds=ids))
        preview = await self.request('POST', '/preview', body=body)
        self.assertFalse((self.home/'calls').exists())
        url = '/' + str((await self.request('POST', status=201, body=body))['id'])
        item = await self.request('GET', url)
        self.assertEqual(item['sandboxName'], '数据分析开发')
        self.assertTrue(all(s['serviceType'] == 'development' for s in item['services']))
        self.assertEqual(preview['composeContent'], item['composeContent'])
        services = yaml.safe_load(item['composeContent'])['services']
        self.assertEqual(services['python']['command'], ['sleep', 'infinity'])
        self.assertEqual(services['git']['entrypoint'], [])
        for name in ['postgres', 'postgres-2', 'mysql', 'redis', 'nginx']:
            self.assertNotIn('command', services[name])
        self.assertEqual(services['postgres-2']['volumes'], ['postgres-2:/var/lib/postgresql/data'])
        self.assertIn('POSTGRES_PASSWORD', services['postgres']['environment'])
        self.assertIn('MYSQL_ROOT_PASSWORD', services['mysql']['environment'])
        env = (self.home / item['composePath'][2:]).with_name('.env')
        values = [line.split('=', 1)[1].strip("'") for line in env.read_text().splitlines()]
        self.assertEqual(len(set(values)), 3)
        self.assertTrue(all(len(v) >= 32 and v not in str(item) for v in values))
        saved = env.read_bytes()
        await self.request('PUT', url, body=dict(serverId=1, sandboxName='重命名', updatedAt=item['updatedAt'],
                           services=[{k: v for k, v in s.items() if k != 'imageName'} for s in item['services']]))
        self.assertEqual(env.read_bytes(), saved)

    async def test_project_binding_uses_managed_compose_and_pins_container(self):
        pk = (await self.request('POST', status=201, body=BODY))['id']
        config = SimpleNamespace(code_agent_projects={'p1': ProjectCommands(
            repo_id=7, sandbox_id=pk, container='api')})
        with Session(self.engine) as db, db.begin():
            db.add(Company(id=999, company_name='测试项目公司'))
            db.flush()
            db.add(WorkspaceProject(id='p1', project_name='开发项目', company_id=999, created_by='1'))
            db.get(ExecutionServer, 1).credential = 'encrypted-test-only'
            db.flush()
            db.info['actor_id'] = '1'
            with self.assertRaises(HTTPException) as stopped:
                project_sandbox(db, 'p1', config)
            self.assertEqual(stopped.exception.status_code, 409)

        await self.request('POST', f'/{pk}/start', 202)
        with Session(self.engine) as db:
            db.info['actor_id'] = '2'
            with self.assertRaises(HTTPException) as denied:
                project_sandbox(db, 'p1', config)
            self.assertEqual(denied.exception.status_code, 403)
            db.info['actor_id'] = '1'
            binding = project_sandbox(db, 'p1', config)
            self.assertNotIn('encrypted-test-only', repr(binding))
            db.info['actor_id'] = '2'
            db.add(WorkspaceProject(id='p2', project_name='其他项目', company_id=999, created_by='2'))
            config.code_agent_projects['p2'] = config.code_agent_projects['p1']
            db.flush()
            with self.assertRaises(HTTPException) as hidden:
                project_sandbox(db, 'p2', config)
            self.assertEqual(hidden.exception.status_code, 404)

        cid = 'b' * 64
        ids = self.home / 'containers'
        inspected = self.home / 'inspection'
        executed = self.home / 'executed'
        ids.write_text(cid + '\n' + 'c' * 64)
        state = [cid, 'sha256:' + '1' * 64, binding.target.project, 'api', 'false', '', 'running']
        with self.assertRaisesRegex(SandboxError, '只有一个'):
            await ProjectBox(binding, uuid4().hex).create()
        ids.write_text(cid)
        with Session(self.engine) as db, db.begin():
            db.add_all(AuthUser(id=i, username=f'test{i}', status='active', role='admin', password_hash='unused')
                       for i in (1, 2))
            db.add(CodeRepo(id=7, repo_url='https://example.com/repo', default_branch='main', project_desc='test'))
        with patch.object(tasks, 'SessionLocal', lambda: Session(self.engine)), \
                patch.object(tasks.settings, 'code_agent_projects', config.code_agent_projects):
            manager = tasks.AgentTaskService('unused')
            payload = TaskRequest(requirement='test', repo_url='https://example.com/repo')
            chat_box, request, _ = await manager._box(uuid4().hex, '1', payload=payload)
            self.assertEqual((request.project_id, request.branch, chat_box.container_id), ('p1', 'main', cid))
            with self.assertRaises(HTTPException) as denied:
                await manager._box(uuid4().hex, '2', payload=request)
            self.assertEqual(denied.exception.status_code, 403)
            ids.write_text('d' * 64)
            with self.assertRaisesRegex(SandboxError, '容器已更换'):
                await chat_box.create()
            ids.write_text(cid)
        for index, value in [(1, 'sha256:' + 'e' * 64), (2, 'other'), (3, 'db'), (4, 'true'),
                             (5, 'bind'), (6, 'exited')]:
            inspected.write_text('|'.join(state[:index] + [value] + state[index+1:]))
            with self.assertRaisesRegex(SandboxError, '不匹配'):
                await ProjectBox(binding, uuid4().hex).create()
        self.assertFalse(executed.exists())
        inspected.write_text('|'.join(state))
        box = ProjectBox(binding, uuid4().hex)
        await box.create()
        self.assertEqual(box.container_id, cid)
        self.assertTrue(executed.exists())
        executed.unlink()
        path = self.home / 'workbench' / 'sandboxes' / binding.target.project / 'compose.yaml'
        path.write_text('services: {}')
        with self.assertRaisesRegex(SandboxError, 'Compose'):
            await ProjectBox(binding, uuid4().hex).create()
        self.assertFalse(executed.exists())

    async def test_lifecycle(self):
        preview = await self.request('POST', '/preview', body=BODY)
        self.assertFalse((self.home/'calls').exists())
        url = '/' + str((await self.request('POST', status=201, body=BODY))['id'])
        item = await self.request('GET', url)
        self.assertEqual(item['status'], 'new')
        path = self.home / item['composePath'][2:]
        self.assertEqual(path.read_text(), preview['composeContent'])
        spec = yaml.safe_load(path.read_text())
        self.assertEqual(spec['services']['api']['volumes'], ['workspace:/workspace'])
        self.assertEqual(spec['services']['db']['pull_policy'], 'never')
        env = path.with_name('.env')
        self.assertIn(SECRET, env.read_text())
        self.assertEqual(env.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(' up ', (self.home/'calls').read_text())
        self.assertEqual((await self.request('GET', '?serverId=1&status=new&keyword=开发'))['total'], 1)
        await self.request('POST', status=409, body=BODY)
        self.user.id = 2
        await self.request('GET', url, 404)
        self.assertEqual((await self.request('GET'))['total'], 0)
        self.user.id = 1
        await self.request('POST', url+'/start', 202)
        self.assertEqual((await self.request('GET', url))['status'], 'running')
        self.assertEqual(len((await self.request('GET', url+'/services'))['services']), 2)
        await self.request('DELETE', url, 409)
        await self.request('POST', url+'/stop', 202)
        await self.request('POST', url+'/refresh')
        item = await self.request('GET', url)
        self.assertEqual(item['status'], 'stopped')
        body = BODY | dict(sandboxName='修改名称', updatedAt=item['updatedAt'], services=[
            BODY['services'][0], BODY['services'][1] | dict(environment={'POSTGRES_PASSWORD': None})])
        await self.request('PUT', url, body=body)
        self.assertIn(SECRET, env.read_text())
        await self.request('PUT', url, 409, body)
        (self.home/'fail').touch()
        await self.request('DELETE', url, 502)
        self.assertTrue(path.exists())
        self.assertEqual((await self.request('GET', url))['status'], 'error')
        (self.home/'fail').unlink()
        await self.request('DELETE', url)
        self.assertFalse(path.parent.exists())
        calls = (self.home/'calls').read_text()
        self.assertIn('down --remove-orphans -v', calls)
        project = item['composeProjectName']
        self.assertIn(f'volume ls -q --filter label=com.docker.compose.project={project} --filter label=com.docker.compose.volume', calls)
        self.assertEqual([line for line in calls.splitlines() if line.startswith('volume rm ')],
                         [f'volume rm {project}_previous'])
        with Session(self.engine) as db:
            self.assertIsNone(db.scalar(select(Service.id)))
            self.assertEqual(len(db.scalars(select(DockerImage)).all()), 2)

    async def test_invalid_config_and_remote_failure(self):
        for value in (dict(volumes=['/etc:/foo']), dict(ports=['0:22']), dict(serviceName='..'), dict(privileged=True)):
            await self.request('POST', status=400, body=BODY | dict(services=[BODY['services'][0] | value]))
        await self.request('POST', status=409, body=BODY | dict(services=[dict(serviceName='api', imageId=5)]))
        (self.home/'fail').touch()
        await self.request('POST', status=502, body=BODY)
        with Session(self.engine) as db:
            self.assertIsNone(db.scalar(select(Sandbox.id)))
        (self.home/'fail').unlink()
        url = '/' + str((await self.request('POST', status=201, body=BODY))['id'])
        item = await self.request('GET', url)
        path = self.home / item['composePath'][2:]
        env = path.with_name('.env')
        original = (path.read_bytes(), env.read_bytes())
        (self.home/'fail').touch()
        await self.request('PUT', url, 502, BODY | dict(updatedAt=item['updatedAt'], services=BODY['services'][:1]))
        self.assertEqual((path.read_bytes(), env.read_bytes()), original)
        (self.home/'fail').unlink()
        path.with_name('.other').touch()
        await self.request('DELETE', url, 409)
        self.assertNotIn(' down ', (self.home/'calls').read_text())
        self.assertEqual((path.read_bytes(), env.read_bytes()), original)
        path.with_name('.other').unlink()
        path.write_text('changed')
        await self.request('POST', url+'/start', 202)
        self.assertEqual((await self.request('GET', url))['status'], 'error')
        self.assertNotIn(' up ', (self.home/'calls').read_text())

    async def test_conflicting_operations(self):
        url = '/' + str((await self.request('POST', status=201, body=BODY))['id'])
        item = await self.request('GET', url)
        entered, release = asyncio.Event(), asyncio.Event()
        original = remote.operate

        async def wait_for_start(*args):
            entered.set()
            await release.wait()
            return await original(*args)

        with patch.object(remote, 'operate', wait_for_start):
            start = asyncio.create_task(self.request('POST', url+'/start', 202))
            try:
                await asyncio.wait_for(entered.wait(), 5)
                self.assertEqual((await self.request('GET', url))['status'], 'starting')
                await self.request('POST', url+'/start', 409)
                await self.request('PUT', url, 409, BODY | dict(updatedAt=item['updatedAt']))
                await self.request('DELETE', url, 409)
            finally:
                release.set()
                await start
        self.assertEqual((await self.request('GET', url))['status'], 'running')
        self.assertEqual((self.home/'calls').read_text().count(' up '), 1)

    def test_status_formats(self):
        self.assertEqual(remote.parse_status('[]', ['api'])[0], 'new')
        failed = '[{"Service":"api","State":"exited","ExitCode":1}]'
        self.assertEqual(remote.parse_status(failed, ['api'])[0], 'error')
        self.assertEqual(remote.parse_status(failed, ['api'], 'stop')[0], 'stopped')
        stopped = failed.replace('Code":1', 'Code":143')
        self.assertEqual(remote.parse_status(stopped, ['api'])[0], 'stopped')
