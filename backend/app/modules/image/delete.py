"""只按清单记录删除指定服务器的一个镜像标签。"""
import asyncio

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.modules.image.models import DockerImage as Image, DockerImageLayerDetail as Layer
from app.modules.image.pull_models import PullItem, PullTask
from app.infrastructure.docker import client as docker
from app.modules.server.docker_host import load_server
from app.modules.image.sync import CATALOG_WRITE_LOCK, try_server_lock

CHANGED = '镜像已变更，请刷新列表后重试'


def target(db: Session, record_id: int, image_id: str):
    row = db.get(Image, record_id)
    if row is None:
        raise HTTPException(404, '该镜像不存在或已被删除，请刷新列表后重试')
    if row.image_id != image_id:
        raise HTTPException(409, CHANGED)
    ref = f'{row.repository}:{row.tag}'
    return load_server(db, row.server_id), ref


def check_usage(db: Session, server_id: int, ref: str, record_id: int, image_id: str):
    # SSH 建连期间已归还数据库连接。拿到服务器锁后重新确认目标和依赖。
    if not try_server_lock(db, server_id, deleting=True):
        raise HTTPException(409, '该服务器的镜像正在操作中，请稍后重试')
    row = db.get(Image, record_id)
    if (not row or row.server_id != server_id or row.image_id != image_id
            or f'{row.repository}:{row.tag}' != ref):
        raise HTTPException(409, CHANGED)
    if db.scalar(select(PullItem.id).join(PullTask).where(
            PullTask.server_id == server_id, PullItem.image_name == ref,
            PullItem.status.in_(('queued', 'running'))).limit(1)):
        raise HTTPException(409, '该镜像正在排队或拉取中，请完成后重试')


async def remove_tag(ssh, ref: str, image_id: str):
    result = await docker.command(ssh, 'image', 'inspect', '--format', '{{.Id}}', '--', ref)
    if result.exit_status != 0:
        if 'no such image:' in result.stderr.lower():
            return  # 服务器上已手工移除，只清理失效清单。
        raise HTTPException(502, '无法核对服务器镜像，请检查 Docker 环境')
    if result.stdout.strip() != image_id:
        raise HTTPException(409, '服务器镜像已变更，请重新同步镜像清单')
    result = await docker.command(ssh, 'image', 'rm', '--', ref)
    if result.exit_status != 0:
        reason = result.stderr.lower()
        if 'no such image:' in reason:
            return
        if 'conflict' in reason or 'in use' in reason or 'being used' in reason:
            raise HTTPException(409, '镜像正被容器或其他资源使用，无法删除')
        raise HTTPException(502, '删除镜像失败，请检查 Docker 环境及权限')


def clear_catalog(db: Session, record_id: int, image_id: str):
    # 和同步共用短时写锁，最后一个跨服务器引用消失时才能清理共享层。
    db.execute(CATALOG_WRITE_LOCK)
    result = db.execute(delete(Image).where(Image.id == record_id, Image.image_id == image_id))
    if not result.rowcount:
        raise HTTPException(409, '镜像记录已变更，请重新同步镜像清单')
    if not db.scalar(select(Image.id).where(Image.image_id == image_id).limit(1)):
        db.execute(delete(Layer).where(Layer.image_id == image_id))
    db.commit()


async def remove(db: Session, record_id: int, image_id: str):
    try:
        server, ref = await run_in_threadpool(target, db, record_id, image_id)
        async with docker.connect(server) as ssh:
            await run_in_threadpool(check_usage, db, server.id, ref, record_id, image_id)
            async with asyncio.timeout(20):
                await remove_tag(ssh, ref, image_id)
            await run_in_threadpool(clear_catalog, db, record_id, image_id)
    except docker.DockerError as exc:
        raise HTTPException(502, str(exc)) from None
    except TimeoutError:
        raise HTTPException(504, '删除镜像超时，请核对服务器镜像并重新同步') from None
    except docker.CONNECTION_ERRORS:
        raise HTTPException(502, '服务器连接失败，请检查 SSH 配置并核对镜像状态') from None
    except SQLAlchemyError:
        raise HTTPException(503, '镜像清单读写失败，请重新同步镜像清单') from None
    finally:
        await run_in_threadpool(db.rollback)
