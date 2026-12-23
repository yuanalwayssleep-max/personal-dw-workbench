from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.database import commit_on_success
from app.modules.knowledge.models import KnowledgeStandard
from app.modules.knowledge.standard_repository import KnowledgeStandardRepository
from app.modules.project.repository import linked_project_names
from app.modules.company.scope import knowledge_company_id
from app.modules.history.service import HistoryService, format_history_description
from app.modules.knowledge.standard_schemas import (
    KnowledgeStandardCreate,
    KnowledgeStandardRead,
    KnowledgeStandardUpdate,
)


class KnowledgeStandardService:
    def __init__(self) -> None:
        self.repo = KnowledgeStandardRepository()
        self.history_service = HistoryService()

    def list_standards(self, db: Session) -> list[KnowledgeStandardRead]:
        items = self.repo.list(db)
        names = linked_project_names(db, items)
        return [self._to_read(item, names) for item in items]

    def get_standard(self, db: Session, standard_id: int) -> KnowledgeStandardRead:
        standard = self.repo.get(db, standard_id)
        if standard is None:
            raise HTTPException(status_code=404, detail="规范标准不存在")
        return self._to_read(standard, linked_project_names(db, [standard]))

    def create_standard(self, db: Session, payload: KnowledgeStandardCreate) -> KnowledgeStandardRead:
        with commit_on_success(db):
            company_id = knowledge_company_id(db, payload.company_name, payload.project_ids)
            self._validate_duplicate(db, payload.standard_name, payload.standard_type, company_id)

            standard = KnowledgeStandard(
                standard_name=payload.standard_name.strip(),
                standard_type=payload.standard_type.strip(),
                company_id=company_id,
                status=payload.status.strip(),
                rule_content=payload.rule_content.strip(),
                positive_example=(payload.positive_example or "").strip() or None,
                negative_example=(payload.negative_example or "").strip() or None,
                note=(payload.note or "").strip() or None,
            )
            standard = self.repo.create(db, standard)
            self.repo.sync_project_links(db, standard.id, payload.project_ids)
            self.history_service.log(
                db,
                entity_type="knowledge_standard",
                entity_key=standard.id,
                action="create",
                title=standard.standard_name,
                description=format_history_description(action_label="创建", entity_label="规范标准", summary=f"规范类型：{standard.standard_type}"),
            )
            db.expire(standard, ['project_links'])
            return self._to_read(standard, linked_project_names(db, [standard]))

    def update_standard(self, db: Session, standard_id: int, payload: KnowledgeStandardUpdate) -> KnowledgeStandardRead:
        with commit_on_success(db):
            standard = self.repo.get(db, standard_id, lock=True)
            if standard is None:
                raise HTTPException(status_code=404, detail="规范标准不存在")

            company_id = knowledge_company_id(db, payload.company_name, payload.project_ids)
            self._validate_duplicate(db, payload.standard_name, payload.standard_type, company_id, exclude_id=standard_id)

            standard.standard_name = payload.standard_name.strip()
            standard.standard_type = payload.standard_type.strip()
            standard.company_id = company_id
            standard.status = payload.status.strip()
            standard.rule_content = payload.rule_content.strip()
            standard.positive_example = (payload.positive_example or "").strip() or None
            standard.negative_example = (payload.negative_example or "").strip() or None
            standard.note = (payload.note or "").strip() or None
            standard.updated_at = datetime.utcnow()
            self.repo.update(db, standard)
            self.repo.sync_project_links(db, standard_id, payload.project_ids)
            self.history_service.log(
                db,
                entity_type="knowledge_standard",
                entity_key=standard_id,
                action="update",
                title=standard.standard_name,
                description=format_history_description(action_label="更新", entity_label="规范标准", summary=f"规范类型：{standard.standard_type}，状态：{standard.status}"),
            )
            db.expire(standard, ['project_links'])
            return self._to_read(standard, linked_project_names(db, [standard]))

    def delete_standard(self, db: Session, standard_id: int) -> None:
        with commit_on_success(db):
            standard = self.repo.get(db, standard_id, lock=True)
            if standard is None:
                raise HTTPException(status_code=404, detail="规范标准不存在")
            self.history_service.log(
                db,
                entity_type="knowledge_standard",
                entity_key=standard_id,
                action="delete",
                title=standard.standard_name,
                description=format_history_description(action_label="删除", entity_label="规范标准", summary=f"规范类型：{standard.standard_type}"),
            )
            db.delete(standard)

    def _validate_duplicate(
        self,
        db: Session,
        standard_name: str,
        standard_type: str,
        company_id: int | None,
        exclude_id: int | None = None,
    ) -> None:
        normalized_name = standard_name.strip()
        normalized_type = standard_type.strip()
        if not normalized_name:
            raise HTTPException(status_code=400, detail="标准名称不能为空")
        if not normalized_type:
            raise HTTPException(status_code=400, detail="规范类型不能为空")
        if self.repo.duplicate(db, company_id, normalized_name, normalized_type, exclude_id):
            raise HTTPException(status_code=400, detail="同范围下标准名称和规范类型已存在")

    def _to_read(self, standard: KnowledgeStandard, names: dict[str, str]) -> KnowledgeStandardRead:
        project_ids = [link.project_id for link in standard.project_links]
        project_names = [names[pid] for pid in project_ids if pid in names]
        return KnowledgeStandardRead(
            id=standard.id,
            standard_name=standard.standard_name,
            standard_type=standard.standard_type,
            company_name=standard.company_name,
            status=standard.status,
            rule_content=standard.rule_content,
            positive_example=standard.positive_example,
            negative_example=standard.negative_example,
            note=standard.note,
            project_ids=project_ids,
            project_names=project_names,
            created_at=standard.created_at,
            updated_at=standard.updated_at,
        )

    def list_history(self, db: Session, standard_id: int):
        return self.history_service.list(db, entity_type="knowledge_standard", entity_key=str(standard_id))
