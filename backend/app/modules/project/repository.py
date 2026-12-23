from __future__ import annotations

from typing import Optional

from sqlalchemy import delete, select
from app.modules.project.scope import scoped
from sqlalchemy.orm import Session, selectinload

from app.modules.project.models import ProjectEnvironmentLink, WorkspaceProject


def linked_project_names(db: Session, items) -> dict[str, str]:
    """批量解析关联项目，只读取显示所需字段，顺序由各记录的关联列表决定。"""
    ids = {link.project_id for item in items for link in item.project_links}
    if not ids:
        return {}
    stmt = select(WorkspaceProject.id, WorkspaceProject.project_name).where(WorkspaceProject.id.in_(ids))
    return dict(db.execute(scoped(db, stmt, WorkspaceProject.id)).all())


class ProjectRepository:
    def list(self, db: Session) -> list[WorkspaceProject]:
        stmt = (
            select(WorkspaceProject)
            .options(selectinload(WorkspaceProject.environment_links))
            .order_by(WorkspaceProject.project_name.asc())
        )
        return list(db.scalars(scoped(db, stmt, WorkspaceProject.id)).all())

    def get(self, db: Session, project_id: str) -> Optional[WorkspaceProject]:
        stmt = (
            select(WorkspaceProject)
            .where(WorkspaceProject.id == project_id)
            .options(selectinload(WorkspaceProject.environment_links))
        )
        return db.scalar(scoped(db, stmt, WorkspaceProject.id))

    def create(self, db: Session, project: WorkspaceProject) -> WorkspaceProject:
        db.add(project)
        db.flush()
        db.refresh(project)
        return project

    def update(self, db: Session, project: WorkspaceProject) -> WorkspaceProject:
        db.add(project)
        db.flush()
        db.refresh(project)
        return project

    def sync_project_links(self, db: Session, project_id: str, environment_ids: list[int]) -> None:
        db.execute(delete(ProjectEnvironmentLink).where(ProjectEnvironmentLink.project_id == project_id))
        for environment_id in sorted(set(environment_ids)):
            db.add(ProjectEnvironmentLink(project_id=project_id, environment_id=environment_id))
        db.flush()

    def sync_environment_links(self, db: Session, environment_id: int, project_ids: list[str]) -> None:
        db.execute(
            scoped(db, delete(ProjectEnvironmentLink).where(ProjectEnvironmentLink.environment_id == environment_id),
                   ProjectEnvironmentLink.project_id)
        )
        for project_id in sorted(set(project_ids)):
            db.add(ProjectEnvironmentLink(project_id=project_id, environment_id=environment_id))
        db.flush()
