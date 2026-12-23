from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.knowledge.models import KnowledgeNote


class KnowledgeRepository:
    def list(self, db: Session) -> list[KnowledgeNote]:
        stmt = select(KnowledgeNote).order_by(KnowledgeNote.updated_at.desc())
        return list(db.scalars(stmt).all())
