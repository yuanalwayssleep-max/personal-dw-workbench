"""提交与查询镜像拉取批次。HTTP 请求内只读写 PostgreSQL。"""
from collections import Counter

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.modules.image.pull_models import PullItem, PullTask
from app.modules.server.models import ExecutionServer
from app.modules.image.schemas import PRESETS, PullRequest
from app.modules.image.service import rejected
from app.modules.image.sync import try_server_lock, utc_now
from app.modules.server.service import timestamp


def serialize(task: PullTask):
    counts = Counter(item.status for item in task.items)
    items = []
    for item in task.items:
        preset = PRESETS.get(item.image_key)
        result = dict(key=item.image_key, label=preset.label if preset else item.image_key,
                      image=item.image_name, status=item.status, message=item.message,
                      success=item.status == 'success' if item.finished_at else None,
                      startedAt=timestamp(item.started_at) if item.started_at else None,
                      finishedAt=timestamp(item.finished_at) if item.finished_at else None,
                      durationMs=item.duration_ms)
        if item.sync_warning:
            result['syncWarning'] = item.sync_warning
        items.append(result)
    return dict(taskId=task.id, serverId=task.server_id, serverName=task.server_name,
                status=task.status, createdBy=task.created_by, createdAt=timestamp(task.created_at),
                startedAt=timestamp(task.started_at) if task.started_at else None,
                finishedAt=timestamp(task.finished_at) if task.finished_at else None,
                totalCount=len(items), queuedCount=counts['queued'], runningCount=counts['running'],
                successCount=counts['success'], failCount=counts['failed'], items=items)


def submit(db: Session, body: PullRequest, actor_id: int):
    try:
        server = db.get(ExecutionServer, body.serverId)
        if server is None or server.status != 1:
            return rejected('服务器不存在' if server is None else '服务器已停用', body.serverId)
        if not try_server_lock(db, server.id):
            return rejected('该服务器正在删除镜像，请稍后再提交', server.id, server.name)
        task = PullTask(server_id=server.id, server_name=server.name, created_by=actor_id, created_at=utc_now(),
                        items=[PullItem(image_key=k, image_name=PRESETS[k].image) for k in dict.fromkeys(body.images)])
        db.add(task)
        db.flush()
        response = serialize(task)
        db.commit()
        return dict(success=True, message='', **response)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, '提交拉取任务失败，请稍后重试') from None


def detail(db: Session, task_id: int):
    query = select(PullTask).options(joinedload(PullTask.items)).where(PullTask.id == task_id)
    task = db.execute(query).unique().scalar_one_or_none()
    if task is None:
        raise HTTPException(404, '拉取任务不存在')
    return serialize(task)


def list_tasks(db: Session, server_id, status, active_only, page, size):
    query = select(PullTask)
    if server_id is not None:
        query = query.where(PullTask.server_id == server_id)
    if status:
        query = query.where(PullTask.status == status)
    if active_only:
        query = query.where(PullTask.status.in_(('queued', 'running')))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    query = (query.options(joinedload(PullTask.items)).order_by(PullTask.id.desc())
             .limit(size).offset((page - 1) * size))
    rows = db.scalars(query).unique()
    return dict(total=total, pageNo=page, pageSize=size, list=[serialize(task) for task in rows])
