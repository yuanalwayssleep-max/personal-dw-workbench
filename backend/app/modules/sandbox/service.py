"""沙箱配置和状态流转。跨 SSH 互斥使用独立锁会话，不占用业务事务。"""
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from secrets import token_hex

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool as thread

from app.infrastructure.docker import client as docker
from app.core.database import bind_actor, commit_on_success
from app.core.task_lock import open_lock_session, try_task_lock
from app.modules.sandbox import remote
from app.modules.sandbox.compose import render
from app.modules.sandbox.models import Sandbox, Service
from app.modules.server.docker_host import server_snapshot
from app.modules.server.models import ExecutionServer

log = logging.getLogger(__name__)
BUSY = {'saving', 'starting', 'stopping'}


@dataclass(frozen=True)
class Actor:
    id: str
    admin: bool


def now():
    return datetime.now(timezone.utc)


def visible(actor):
    return True if actor.admin else Sandbox.created_by == actor.id


def find(db, actor, pk, *, lock=False):
    q = select(Sandbox).where(Sandbox.id == pk, visible(actor))
    row = db.scalar(q.with_for_update() if lock else q)
    if not row:
        raise HTTPException(404, '沙箱不存在或无权访问')
    return row


def server(db, pk):
    row = db.get(ExecutionServer, pk)
    if not row or row.status != 1:
        raise HTTPException(409, '服务器不存在或已停用')
    return server_snapshot(row)


def state(row):
    # 重启中断的操作只允许核查，不重放命令。
    if row.status in BUSY and row.updated_at < now() - timedelta(seconds=130):
        return 'error', '上次操作中断，请同步实际状态'
    return row.status, row.error_message


def summary(row, server_name):
    status, reason = state(row)
    return dict(id=row.id, sandboxName=row.sandbox_name, serverId=row.server_id, serverName=server_name,
                status=status, errorMessage=reason, createdAt=row.created_at, updatedAt=row.updated_at)


def listing(db, actor, keyword, server_id, status, page, size):
    q = select(Sandbox, ExecutionServer.name).join(ExecutionServer).where(visible(actor))
    if keyword.strip():
        q = q.where(Sandbox.sandbox_name.icontains(keyword.strip(), autoescape=True))
    if server_id:
        q = q.where(Sandbox.server_id == server_id)
    if status:
        stale = Sandbox.status.in_(BUSY) & (Sandbox.updated_at < now() - timedelta(seconds=130))
        q = q.where(((Sandbox.status == status) | stale) if status == 'error' else
                    ((Sandbox.status == status) & ~stale))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.execute(q.order_by(Sandbox.id.desc()).offset((page-1)*size).limit(size))
    return dict(list=[summary(row, name) for row, name in rows], total=total)


def services(db, pk):
    return db.scalars(select(Service).where(Service.sandbox_id == pk).order_by(Service.sort_order)).all()


def detail(db, actor, pk):
    row = find(db, actor, pk)
    data = summary(row, db.get(ExecutionServer, row.server_id).name)
    return data | dict(composeProjectName=row.compose_project_name, composePath=row.compose_path,
                       composeContent=row.compose_content, lastStartedAt=row.last_started_at,
                       lastStoppedAt=row.last_stopped_at, services=[
        dict(serviceName=s.service_name, serviceType=s.service_type, imageId=s.image_id, imageName=s.image_name,
             command=s.command, workingDir=s.working_dir, ports=s.ports, volumes=s.volumes,
             environment=dict.fromkeys(s.environment)) for s in services(db, pk)])


def preview(db, actor, body, pk):
    server(db, body.serverId)
    previous = {}
    if pk:
        find(db, actor, pk)
        previous = {s.service_name: s.environment for s in services(db, pk)}
    return dict(composeContent=render(db, body, previous, preview=True).content)


@asynccontextmanager
async def exclusive(engine, key):
    lock = await thread(open_lock_session, engine)
    try:
        if not await thread(try_task_lock, lock, 'compose-sandbox', key):
            raise HTTPException(409, '沙箱正在操作中，请稍后刷新')
        yield
    finally:
        await thread(lock.close)


def replace_services(db, actor, pk, recipe):
    db.execute(delete(Service).where(Service.sandbox_id == pk))
    db.add_all(Service(**item, sandbox_id=pk, created_by=actor.id, updated_by=actor.id) for item in recipe.services)


def prepare(db, actor, body, pk):
    with commit_on_success(db):
        host = server(db, body.serverId)
        previous = {}
        if pk:
            row = find(db, actor, pk, lock=True)
            if row.server_id != body.serverId:
                raise HTTPException(409, '不能切换已有沙箱的服务器')
            if state(row)[0] not in ('new', 'stopped') or row.updated_at.isoformat() != body.updatedAt:
                raise HTTPException(409, '沙箱状态或配置已变化，请刷新并重新编辑')
            previous = {s.service_name: s.environment for s in services(db, pk)}
        exists = select(Sandbox.id).where(Sandbox.server_id == body.serverId,
                                           Sandbox.sandbox_name == body.sandboxName, Sandbox.id != pk)
        if db.scalar(exists):
            raise HTTPException(409, '同一服务器下的沙箱名称已存在')
        recipe = render(db, body, previous)
        if pk:
            return host, pk, row.compose_project_name, row.compose_content, recipe
        # 预留名称和镜像关联。配置写入成功前禁止启动。
        project = 'pending_' + token_hex(16)
        row = Sandbox(sandbox_name=body.sandboxName, server_id=body.serverId, status='saving',
                      compose_project_name=project, compose_path='', compose_content=recipe.content,
                      created_by=actor.id, updated_by=actor.id)
        db.add(row)
        db.flush()
        project = row.compose_project_name = f'sandbox_{row.id}_{token_hex(4)}'
        row.compose_path = f'~/workbench/sandboxes/{project}/compose.yaml'
        replace_services(db, actor, row.id, recipe)
        return host, row.id, project, '', recipe


def commit_config(db, actor, pk, body, recipe, edited):
    with commit_on_success(db):
        row = find(db, actor, pk, lock=True)
        if edited:
            if row.updated_at.isoformat() != body.updatedAt:
                raise HTTPException(409, '沙箱配置已变化，请刷新后重试')
            replace_services(db, actor, pk, recipe)
        else:
            row.status = 'new'
        row.sandbox_name, row.compose_content = body.sandboxName, recipe.content
        row.updated_at, row.updated_by = now(), actor.id
        row.error_message = None


def discard(db, pk):
    with commit_on_success(db):
        db.execute(delete(Sandbox).where(Sandbox.id == pk, Sandbox.status == 'saving'))


async def save(db, actor, body, pk=None):
    # 新增时以服务器负编号串行化名称预留，编辑时与启停共用沙箱锁。
    async with exclusive(db.get_bind().engine, pk or -body.serverId):
        host, key, project, old, recipe = await thread(prepare, db, actor, body, pk)
        try:
            async with remote.connection(host) as ssh:
                await remote.upload(ssh, project, old, recipe)
                try:
                    await thread(commit_config, db, actor, key, body, recipe, bool(pk))
                except Exception:
                    await remote.finalize(ssh, project, recipe.content, rollback=True, edited=bool(pk))
                    raise
                if pk:
                    try:
                        await remote.finalize(ssh, project, recipe.content, edited=True)
                    except (HTTPException, *docker.REMOTE_ERRORS):
                        log.warning('旧版沙箱配置清理失败 sandbox=%s', key)
        except Exception:
            if not pk:
                await thread(discard, db, key)
            raise
        return dict(id=key)


def reserve(db, actor, pk, action):
    with commit_on_success(db):
        row = find(db, actor, pk, lock=True)
        status, _ = state(row)
        if status in BUSY:
            raise HTTPException(409, '沙箱正在执行操作，请稍后刷新')
        if action == 'delete' and status == 'running':
            raise HTTPException(409, '沙箱正在运行，请先停止')
        host = server(db, row.server_id)
        items = services(db, pk)
        if action == 'start' and any(not s.image_id for s in items):
            raise HTTPException(409, '镜像已从清单移除，请重新选择')
        if action in ('start', 'stop'):
            row.status = 'starting' if action == 'start' else 'stopping'
            row.updated_at, row.updated_by, row.error_message = now(), actor.id, None
        return host, row.compose_project_name, row.compose_content, [s.service_name for s in items], row.updated_at


def settle(db, actor, pk, version, action, status, reason):
    with commit_on_success(db):
        bind_actor(db, actor.id)
        row = find(db, actor, pk, lock=True)
        if row.updated_at != version:
            raise HTTPException(409, '沙箱状态已改变，请重新同步')
        if action in ('delete', 'destroy') and not reason:
            db.delete(row)
            return
        if status == 'new' and row.last_started_at:
            status = 'stopped'
        if status == 'running' and row.status != 'running':
            row.last_started_at = now()
        if status == 'stopped' and row.status != 'stopped':
            row.last_stopped_at = now()
        if row.status != status or row.error_message != reason:
            row.status, row.error_message, row.updated_at, row.updated_by = status, reason, now(), actor.id


async def execute(engine, actor, pk, action, target):
    host, project, content, names, version = target
    status, items, reason = 'error', [], None
    try:
        async with remote.connection(host) as ssh:
            if action in ('delete', 'destroy'):
                await remote.remove(ssh, project, content, stop_running=action == 'destroy')
            else:
                status, items = await remote.operate(ssh, project, content, names, action)
                if action == 'start' and status != 'running':
                    status, reason = 'error', '部分服务未运行，请检查镜像、命令和环境变量'
                elif action == 'stop' and status not in ('new', 'stopped'):
                    status, reason = 'error', '部分服务未能停止，请检查服务状态'
                elif action == 'refresh' and status == 'error' and items and all(
                        item['state'] in ('exited', 'created', 'missing') for item in items):
                    reason = '服务异常退出，请检查启动命令和环境变量，停止后可编辑配置'
                elif status == 'error':
                    reason = '部分服务异常，请查看服务列表'
    except HTTPException as exc:
        if action != 'services':
            await thread(finish, engine, actor, pk, version, action, 'error', exc.detail)
        raise
    if action != 'services':
        await thread(finish, engine, actor, pk, version, action, status, reason)
    return dict(services=items)


def finish(engine, *args):
    with Session(engine) as db:
        settle(db, *args)


async def background(engine, actor, pk, action, target):
    try:
        # 已提交的进行中状态阻止其他写入。无需在抢占锁的间隙再次尝试加锁。
        await execute(engine, actor, pk, action, target)
    except HTTPException:
        log.info('沙箱操作未完成 sandbox=%s action=%s', pk, action)


async def operate(db, actor, pk, action, tasks=None):
    engine = db.get_bind().engine
    async with exclusive(engine, pk):
        target = await thread(reserve, db, actor, pk, action)
        if tasks is None:
            return await execute(engine, actor, pk, action, target)
        tasks.add_task(background, engine, actor, pk, action, target)
        return dict(id=pk, status='starting' if action == 'start' else 'stopping')
