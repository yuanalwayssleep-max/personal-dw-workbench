from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.environment.models import WorkspaceEnvironment


class EnvironmentRepository:
    def list(self, db: Session) -> list[WorkspaceEnvironment]:
        stmt = select(WorkspaceEnvironment).order_by(WorkspaceEnvironment.id.asc())
        return list(db.scalars(stmt).all())

    def get(self, db: Session, environment_id: int) -> Optional[WorkspaceEnvironment]:
        return db.get(WorkspaceEnvironment, environment_id)

    def save(self, db: Session, environment: WorkspaceEnvironment) -> None:
        db.add(environment)
        db.flush()
        db.refresh(environment)
