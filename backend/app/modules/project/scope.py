"""项目归属取自审计身份，与角色、授权配置无关。"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.project.models import WorkspaceProject


def project_scope(db: Session):
    actor = db.info.get('actor_id')
    if actor is None:  # 无请求的内部作业
        return None
    return select(WorkspaceProject.id).where(WorkspaceProject.created_by == actor).correlate(None)


def scoped(db: Session, stmt, column):
    ids = project_scope(db)
    return stmt if ids is None else stmt.where(column.in_(ids))


def require_project(db: Session, project_id: str | None):
    ids = project_scope(db)
    if ids is not None and db.scalar(ids.where(WorkspaceProject.id == project_id)) is None:
        raise HTTPException(403, '只能访问本人创建的项目')
