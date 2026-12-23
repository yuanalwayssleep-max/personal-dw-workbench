"""从已纳管服务器读取 Docker 元数据，采集完成后在短事务内更新本地清单。"""
import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone

import asyncssh
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.modules.image.models import DockerImage as Image, DockerImageLayerDetail as Layer
from app.infrastructure.docker import client as docker
from app.modules.server.docker_host import load_server

INSPECT = '{{.Id}}|{{.Size}}|{{.Created}}|{{json .RootFS.Layers}}'
HISTORY = '{{.Size}}|{{.CreatedAt}}'
LIST = '{{.Repository}}|{{.Tag}}|{{.ID}}'
CATALOG_WRITE_LOCK = text('SELECT pg_advisory_xact_lock(760031001)')


def try_server_lock(db: Session, server_id: int, *, deleting=False):
    """同一服务器删除期间，禁止新拉取和全量采集互相覆盖。"""
    key = func.hashtextextended(func.concat(func.current_schema(), ':docker-image:', server_id), 0)
    lock = func.pg_try_advisory_xact_lock if deleting else func.pg_try_advisory_xact_lock_shared
    return db.scalar(select(lock(key)))


@dataclass(frozen=True)
class Snapshot:
    image_id: str
    size: int
    created: datetime | None
    layers: list[dict]


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_time(value: str):
    try:
        dt = datetime.fromisoformat(value)
        if dt.year > 1 and dt.tzinfo:
            return dt.astimezone(timezone.utc).replace(tzinfo=None)
    except (ValueError, OverflowError):
        pass
    return None


def parse_layers(digests, history):
    layers = [dict(layer_order=i, layer_digest=digest, layer_size=None, create_time=None)
              for i, digest in enumerate(digests, 1)]
    # history 自顶向下且含 ENV、CMD 等元数据记录。仅在一一对应时关联大小和时间。
    records = []
    for line in history.splitlines():
        size, sep, created = line.partition('|')
        if not sep or not size.isascii() or not size.isdecimal():
            return layers
        if int(size) > 0:
            records.append((int(size), parse_time(created)))
    if len(records) == len(layers):
        for layer, (size, created) in zip(layers, reversed(records)):
            layer.update(layer_size=size, create_time=created)
    return layers


async def inspect_image(ssh, ref: str):
    async with asyncio.timeout(20):
        result = await docker.command(ssh, 'image', 'inspect', '--format', INSPECT, ref)
        if result.exit_status != 0:
            raise docker.DockerError('读取镜像信息失败')
        image_id, size, created, raw = result.stdout.strip().split('|', 3)
        digests = json.loads(raw)
        if digests is None:
            digests = []
        if (not docker.SHA256_ID.fullmatch(image_id) or not isinstance(digests, list)
                or any(not isinstance(d, str) or not docker.SHA256_ID.fullmatch(d) for d in digests)):
            raise docker.DockerError('镜像元数据格式无效')
        history = ''
        if digests:
            result = await docker.command(ssh, 'image', 'history', '--no-trunc', '--human=false',
                                          '--format', HISTORY, image_id)
            if result.exit_status == 0:
                history = result.stdout
        return Snapshot(image_id, int(size), parse_time(created), parse_layers(digests, history))


def store(db: Session, server_id: int, records: dict[tuple[str, str], Snapshot], started: datetime, *, full=False):
    try:
        # 一个摘要可被不同服务器同时拉取。写锁只覆盖数据库操作，不跨 SSH 等待。
        db.execute(CATALOG_WRITE_LOCK)
        synced = set()
        for (repo, tag), snap in records.items():
            attrs = dict(image_id=snap.image_id, size=snap.size, create_time=snap.created, update_time=started)
            stmt = pg_insert(Image).values(server_id=server_id, repository=repo, tag=tag, **attrs)
            written = db.scalar(stmt.on_conflict_do_update(
                constraint='uk_docker_image_ref', set_=attrs, where=Image.update_time <= started
            ).returning(Image.id))
            if written is None or snap.image_id in synced:
                continue
            synced.add(snap.image_id)
            db.execute(delete(Layer).where(Layer.image_id == snap.image_id))
            if snap.layers:
                db.execute(insert(Layer), [dict(image_id=snap.image_id, update_time=started, **row)
                                           for row in snap.layers])
        if full:
            # 完整采集成功后，仅移除本服务器未出现的旧引用，不影响同时到达的新拉取。
            db.execute(delete(Image).where(Image.server_id == server_id, Image.update_time < started))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise


async def sync_pulled(ssh, db: Session, server_id: int, ref: str):
    """拉取与元数据同步分别报告，单次采集失败不丢弃原有清单。"""
    try:
        started = utc_now()
        snap = await inspect_image(ssh, ref)
        repo, tag = ref.rsplit(':', 1)
        await run_in_threadpool(store, db, server_id, {(repo, tag): snap}, started)
        return True
    except (docker.DockerError, asyncssh.Error, OSError, ValueError, SQLAlchemyError):
        return False


async def refresh_catalog(db: Session, server_id: int) -> int:
    """全量同步只更新纳管清单，远端只执行镜像查询。"""
    try:
        server = await run_in_threadpool(load_server, db, server_id)
        async with asyncio.timeout(120), docker.connect(server) as ssh:
            return await sync_server(ssh, db, server_id)
    except (*docker.CONNECTION_ERRORS, SQLAlchemyError):
        raise docker.DockerError("镜像同步失败，请检查服务器连接和 Docker 状态") from None
    finally:
        if db.in_transaction():
            await run_in_threadpool(db.rollback)


async def sync_server(ssh, db: Session, server_id: int):
    """采集服务器现有带标签镜像。任一镜像读取失败即放弃整批更新。"""
    if not await run_in_threadpool(try_server_lock, db, server_id, deleting=True):
        raise docker.DockerError('该服务器正在同步或删除镜像，请稍后重试')
    started = utc_now()
    async with asyncio.timeout(30):
        result = await docker.command(ssh, 'image', 'ls', '--no-trunc', '--format', LIST)
    if result.exit_status != 0:
        raise docker.DockerError('读取镜像清单失败')
    snapshots, records = {}, {}
    for line in result.stdout.splitlines():
        repo, tag, image_id = line.split('|')
        if not docker.SHA256_ID.fullmatch(image_id):
            raise docker.DockerError('镜像编号格式无效')
        if '<none>' in (repo, tag):
            continue
        if image_id not in snapshots:
            snapshots[image_id] = await inspect_image(ssh, image_id)
            if snapshots[image_id].image_id != image_id:
                raise docker.DockerError('镜像编号与采集结果不一致')
        records[repo, tag] = snapshots[image_id]
    await run_in_threadpool(store, db, server_id, records, started, full=True)
    return len(records)
