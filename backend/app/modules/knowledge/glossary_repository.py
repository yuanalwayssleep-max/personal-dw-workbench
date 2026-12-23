from __future__ import annotations

from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.modules.knowledge.models import BusinessGlossary, GlossaryProjectLink


class BusinessGlossaryRepository:
    def list(self, db: Session) -> list[BusinessGlossary]:
        stmt = (
            select(BusinessGlossary)
            .options(selectinload(BusinessGlossary.project_links))
            .order_by(BusinessGlossary.updated_at.desc())
        )
        return list(db.scalars(stmt).all())

    def get(self, db: Session, glossary_id: int, *, lock: bool = False) -> Optional[BusinessGlossary]:
        stmt = (
            select(BusinessGlossary)
            .where(BusinessGlossary.id == glossary_id)
            .options(selectinload(BusinessGlossary.project_links))
        )
        if lock:
            stmt = stmt.with_for_update(of=BusinessGlossary).execution_options(populate_existing=True)
        return db.scalar(stmt)

    def duplicate(self, db, company_id, name, exclude_id):
        stmt = select(BusinessGlossary.id).where(
            BusinessGlossary.company_id == company_id, BusinessGlossary.glossary_name == name)
        if exclude_id is not None:
            stmt = stmt.where(BusinessGlossary.id != exclude_id)
        return db.scalar(stmt.limit(1)) is not None

    def create(self, db: Session, glossary: BusinessGlossary) -> BusinessGlossary:
        db.add(glossary)
        db.flush()
        db.refresh(glossary)
        return glossary

    def update(self, db: Session, glossary: BusinessGlossary) -> BusinessGlossary:
        db.add(glossary)
        db.flush()
        db.refresh(glossary)
        return glossary

    def sync_project_links(self, db: Session, glossary_id: int, project_ids: list[str]) -> None:
        db.execute(delete(GlossaryProjectLink).where(GlossaryProjectLink.glossary_id == glossary_id))
        if project_ids:
            db.add_all(
                [GlossaryProjectLink(glossary_id=glossary_id, project_id=project_id) for project_id in sorted(set(project_ids))]
            )
        db.flush()
