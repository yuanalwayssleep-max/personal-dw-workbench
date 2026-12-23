from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.database import commit_on_success
from app.modules.knowledge.models import MetricDefinition
from app.modules.knowledge.metric_repository import MetricDefinitionRepository
from app.modules.project.repository import linked_project_names
from app.modules.company.scope import knowledge_company_id
from app.modules.history.service import HistoryService, format_history_description
from app.modules.knowledge.metric_schemas import MetricDefinitionCreate, MetricDefinitionRead, MetricDefinitionUpdate


class MetricDefinitionService:
    def __init__(self) -> None:
        self.repo = MetricDefinitionRepository()
        self.history_service = HistoryService()

    def list_metrics(self, db: Session) -> list[MetricDefinitionRead]:
        items = self.repo.list(db)
        names = linked_project_names(db, items)
        return [self._to_read(item, names) for item in items]

    def get_metric(self, db: Session, metric_id: int) -> MetricDefinitionRead:
        metric = self.repo.get(db, metric_id)
        if metric is None:
            raise HTTPException(status_code=404, detail="指标定义不存在")
        return self._to_read(metric, linked_project_names(db, [metric]))

    def create_metric(self, db: Session, payload: MetricDefinitionCreate) -> MetricDefinitionRead:
        with commit_on_success(db):
            company_id = knowledge_company_id(db, payload.company_name, payload.project_ids)
            self._validate_duplicate(db, payload.metric_name, payload.metric_code, company_id)
            metric = MetricDefinition(
                metric_name=payload.metric_name.strip(),
                metric_code=payload.metric_code.strip(),
                field_type=payload.field_type.strip(),
                business_domain=payload.business_domain.strip(),
                metric_category=payload.metric_category.strip(),
                company_id=company_id,
                definition=payload.definition.strip(),
                calculation_rule=payload.calculation_rule.strip(),
                time_granularity=payload.time_granularity.strip(),
                unit=(payload.unit or "").strip() or None,
                note=(payload.note or "").strip() or None,
            )
            metric = self.repo.create(db, metric)
            self.repo.sync_project_links(db, metric.id, payload.project_ids)
            self.history_service.log(
                db,
                entity_type="metric_definition",
                entity_key=metric.id,
                action="create",
                title=metric.metric_name,
                description=format_history_description(action_label="创建", entity_label="指标定义", summary=f"指标编码：{metric.metric_code}"),
            )
            db.expire(metric, ['project_links'])
            return self._to_read(metric, linked_project_names(db, [metric]))

    def update_metric(self, db: Session, metric_id: int, payload: MetricDefinitionUpdate) -> MetricDefinitionRead:
        with commit_on_success(db):
            metric = self.repo.get(db, metric_id, lock=True)
            if metric is None:
                raise HTTPException(status_code=404, detail="指标定义不存在")
            company_id = knowledge_company_id(db, payload.company_name, payload.project_ids)
            self._validate_duplicate(db, payload.metric_name, payload.metric_code, company_id, exclude_id=metric_id)
            metric.metric_name = payload.metric_name.strip()
            metric.metric_code = payload.metric_code.strip()
            metric.field_type = payload.field_type.strip()
            metric.business_domain = payload.business_domain.strip()
            metric.metric_category = payload.metric_category.strip()
            metric.company_id = company_id
            metric.definition = payload.definition.strip()
            metric.calculation_rule = payload.calculation_rule.strip()
            metric.time_granularity = payload.time_granularity.strip()
            metric.unit = (payload.unit or "").strip() or None
            metric.note = (payload.note or "").strip() or None
            metric.updated_at = datetime.utcnow()
            self.repo.update(db, metric)
            self.repo.sync_project_links(db, metric_id, payload.project_ids)
            self.history_service.log(
                db,
                entity_type="metric_definition",
                entity_key=metric_id,
                action="update",
                title=metric.metric_name,
                description=format_history_description(action_label="更新", entity_label="指标定义", summary=f"指标编码：{metric.metric_code}"),
            )
            db.expire(metric, ['project_links'])
            return self._to_read(metric, linked_project_names(db, [metric]))

    def delete_metric(self, db: Session, metric_id: int) -> None:
        with commit_on_success(db):
            metric = self.repo.get(db, metric_id, lock=True)
            if metric is None:
                raise HTTPException(status_code=404, detail="指标定义不存在")
            self.history_service.log(
                db,
                entity_type="metric_definition",
                entity_key=metric_id,
                action="delete",
                title=metric.metric_name,
                description=format_history_description(action_label="删除", entity_label="指标定义", summary=f"指标编码：{metric.metric_code}"),
            )
            db.delete(metric)

    def _validate_duplicate(self, db: Session, metric_name: str, metric_code: str, company_id: int | None, exclude_id: int | None = None) -> None:
        normalized_name = metric_name.strip()
        normalized_code = metric_code.strip()
        if not normalized_name:
            raise HTTPException(status_code=400, detail="指标名称不能为空")
        if not normalized_code:
            raise HTTPException(status_code=400, detail="指标编码不能为空")
        duplicate = self.repo.duplicate_fields(db, company_id, normalized_name, normalized_code, exclude_id)
        if duplicate is not None:
            if duplicate.metric_code == normalized_code:
                raise HTTPException(status_code=400, detail="指标编码已存在")
            raise HTTPException(status_code=400, detail="同范围下指标名称已存在")

    def _to_read(self, metric: MetricDefinition, names: dict[str, str]) -> MetricDefinitionRead:
        project_ids = [link.project_id for link in metric.project_links]
        project_names = [names[pid] for pid in project_ids if pid in names]
        return MetricDefinitionRead(
            id=metric.id,
            metric_name=metric.metric_name,
            metric_code=metric.metric_code,
            field_type=metric.field_type,
            business_domain=metric.business_domain,
            metric_category=metric.metric_category,
            company_name=metric.company_name,
            definition=metric.definition,
            calculation_rule=metric.calculation_rule,
            time_granularity=metric.time_granularity,
            unit=metric.unit,
            note=metric.note,
            project_ids=project_ids,
            project_names=project_names,
            created_at=metric.created_at,
            updated_at=metric.updated_at,
        )

    def list_history(self, db: Session, metric_id: int):
        return self.history_service.list(db, entity_type="metric_definition", entity_key=str(metric_id))
