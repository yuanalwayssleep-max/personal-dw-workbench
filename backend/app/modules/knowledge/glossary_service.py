from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.database import commit_on_success
from app.modules.knowledge.models import BusinessGlossary
from app.modules.knowledge.glossary_repository import BusinessGlossaryRepository
from app.modules.project.repository import linked_project_names
from app.modules.company.scope import knowledge_company_id
from app.modules.history.service import HistoryService, format_history_description
from app.modules.knowledge.glossary_schemas import (
    BusinessGlossaryCreate,
    BusinessGlossaryRead,
    BusinessGlossaryUpdate,
)


class BusinessGlossaryService:
    def __init__(self) -> None:
        self.repo = BusinessGlossaryRepository()
        self.history_service = HistoryService()

    def list_glossaries(self, db: Session) -> list[BusinessGlossaryRead]:
        items = self.repo.list(db)
        names = linked_project_names(db, items)
        return [self._to_read(item, names) for item in items]

    def get_glossary(self, db: Session, glossary_id: int) -> BusinessGlossaryRead:
        glossary = self.repo.get(db, glossary_id)
        if glossary is None:
            raise HTTPException(status_code=404, detail="业务口径不存在")
        return self._to_read(glossary, linked_project_names(db, [glossary]))

    def create_glossary(self, db: Session, payload: BusinessGlossaryCreate) -> BusinessGlossaryRead:
        with commit_on_success(db):
            company_id = knowledge_company_id(db, payload.company_name, payload.project_ids)
            self._validate_duplicate(db, payload.glossary_name, company_id)
            glossary = BusinessGlossary(
                glossary_name=payload.glossary_name.strip(),
                business_domain=payload.business_domain.strip(),
                company_id=company_id,
                definition=payload.definition.strip(),
                statistical_scope=(payload.statistical_scope or "").strip() or None,
                data_source=(payload.data_source or "").strip() or None,
                note=(payload.note or "").strip() or None,
            )
            glossary = self.repo.create(db, glossary)
            self.repo.sync_project_links(db, glossary.id, payload.project_ids)
            self.history_service.log(
                db,
                entity_type="business_glossary",
                entity_key=glossary.id,
                action="create",
                title=glossary.glossary_name,
                description=format_history_description(action_label="创建", entity_label="业务口径", summary=f"业务域：{glossary.business_domain}"),
            )
            db.expire(glossary, ['project_links'])
            return self._to_read(glossary, linked_project_names(db, [glossary]))

    def update_glossary(self, db: Session, glossary_id: int, payload: BusinessGlossaryUpdate) -> BusinessGlossaryRead:
        with commit_on_success(db):
            glossary = self.repo.get(db, glossary_id, lock=True)
            if glossary is None:
                raise HTTPException(status_code=404, detail="业务口径不存在")
            company_id = knowledge_company_id(db, payload.company_name, payload.project_ids)
            self._validate_duplicate(db, payload.glossary_name, company_id, exclude_id=glossary_id)
            glossary.glossary_name = payload.glossary_name.strip()
            glossary.business_domain = payload.business_domain.strip()
            glossary.company_id = company_id
            glossary.definition = payload.definition.strip()
            glossary.statistical_scope = (payload.statistical_scope or "").strip() or None
            glossary.data_source = (payload.data_source or "").strip() or None
            glossary.note = (payload.note or "").strip() or None
            glossary.updated_at = datetime.utcnow()
            self.repo.update(db, glossary)
            self.repo.sync_project_links(db, glossary_id, payload.project_ids)
            self.history_service.log(
                db,
                entity_type="business_glossary",
                entity_key=glossary_id,
                action="update",
                title=glossary.glossary_name,
                description=format_history_description(action_label="更新", entity_label="业务口径", summary=f"业务域：{glossary.business_domain}"),
            )
            db.expire(glossary, ['project_links'])
            return self._to_read(glossary, linked_project_names(db, [glossary]))

    def delete_glossary(self, db: Session, glossary_id: int) -> None:
        with commit_on_success(db):
            glossary = self.repo.get(db, glossary_id, lock=True)
            if glossary is None:
                raise HTTPException(status_code=404, detail="业务口径不存在")
            self.history_service.log(
                db,
                entity_type="business_glossary",
                entity_key=glossary_id,
                action="delete",
                title=glossary.glossary_name,
                description=format_history_description(action_label="删除", entity_label="业务口径", summary=f"业务域：{glossary.business_domain}"),
            )
            db.delete(glossary)

    def _validate_duplicate(self, db: Session, glossary_name: str, company_id: int | None, exclude_id: int | None = None) -> None:
        normalized_name = glossary_name.strip()
        if not normalized_name:
            raise HTTPException(status_code=400, detail="口径名称不能为空")
        if self.repo.duplicate(db, company_id, normalized_name, exclude_id):
            raise HTTPException(status_code=400, detail="同范围下口径名称已存在")

    def _to_read(self, glossary: BusinessGlossary, names: dict[str, str]) -> BusinessGlossaryRead:
        project_ids = [link.project_id for link in glossary.project_links]
        project_names = [names[pid] for pid in project_ids if pid in names]
        return BusinessGlossaryRead(
            id=glossary.id,
            glossary_name=glossary.glossary_name,
            business_domain=glossary.business_domain,
            company_name=glossary.company_name,
            definition=glossary.definition,
            statistical_scope=glossary.statistical_scope,
            data_source=glossary.data_source,
            note=glossary.note,
            project_ids=project_ids,
            project_names=project_names,
            created_at=glossary.created_at,
            updated_at=glossary.updated_at,
        )

    def list_history(self, db: Session, glossary_id: int):
        return self.history_service.list(db, entity_type="business_glossary", entity_key=str(glossary_id))
