from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.database import commit_on_success
from app.modules.knowledge.models import KnowledgeNote
from app.modules.knowledge.repository import KnowledgeRepository
from app.modules.knowledge.schemas import KnowledgeNoteCreate


class KnowledgeService:
    def __init__(self) -> None:
        self.repo = KnowledgeRepository()

    def list_notes(self, db: Session):
        return self.repo.list(db)

    def create_note(self, db: Session, payload: KnowledgeNoteCreate):
        with commit_on_success(db):
            note = KnowledgeNote(**payload.model_dump())
            db.add(note)
            return note
