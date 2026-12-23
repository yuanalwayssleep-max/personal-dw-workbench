from __future__ import annotations

from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.modules.knowledge.models import KnowledgeStandard, StandardProjectLink


class KnowledgeStandardRepository:
    def list(self, db: Session) -> list[KnowledgeStandard]:
        stmt = (
            select(KnowledgeStandard)
            .options(selectinload(KnowledgeStandard.project_links))
            .order_by(KnowledgeStandard.updated_at.desc())
        )
        return list(db.scalars(stmt).all())

    def get(self, db: Session, standard_id: int, *, lock: bool = False) -> Optional[KnowledgeStandard]:
        stmt = (
            select(KnowledgeStandard)
            .where(KnowledgeStandard.id == standard_id)
            .options(selectinload(KnowledgeStandard.project_links))
        )
        if lock:
            stmt = stmt.with_for_update(of=KnowledgeStandard).execution_options(populate_existing=True)
        return db.scalar(stmt)

    def duplicate(self, db, company_id, name, category, exclude_id):
        stmt = select(KnowledgeStandard.id).where(
            KnowledgeStandard.company_id == company_id, KnowledgeStandard.standard_name == name,
            KnowledgeStandard.standard_type == category)
        if exclude_id is not None:
            stmt = stmt.where(KnowledgeStandard.id != exclude_id)
        return db.scalar(stmt.limit(1)) is not None

    def create(self, db: Session, standard: KnowledgeStandard) -> KnowledgeStandard:
        db.add(standard)
        db.flush()
        db.refresh(standard)
        return standard

    def update(self, db: Session, standard: KnowledgeStandard) -> KnowledgeStandard:
        db.add(standard)
        db.flush()
        db.refresh(standard)
        return standard

    def sync_project_links(self, db: Session, standard_id: int, project_ids: list[str]) -> None:
        db.execute(delete(StandardProjectLink).where(StandardProjectLink.standard_id == standard_id))
        if project_ids:
            db.add_all(
                [StandardProjectLink(standard_id=standard_id, project_id=project_id) for project_id in sorted(set(project_ids))]
            )
        db.flush()
