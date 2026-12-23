from __future__ import annotations

from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.modules.knowledge.models import MetricDefinition, MetricProjectLink


class MetricDefinitionRepository:
    def list(self, db: Session) -> list[MetricDefinition]:
        stmt = (
            select(MetricDefinition)
            .options(selectinload(MetricDefinition.project_links))
            .order_by(MetricDefinition.updated_at.desc())
        )
        return list(db.scalars(stmt).all())

    def get(self, db: Session, metric_id: int, *, lock: bool = False) -> Optional[MetricDefinition]:
        stmt = (
            select(MetricDefinition)
            .where(MetricDefinition.id == metric_id)
            .options(selectinload(MetricDefinition.project_links))
        )
        if lock:
            stmt = stmt.with_for_update(of=MetricDefinition).execution_options(populate_existing=True)
        return db.scalar(stmt)

    def duplicate_fields(self, db, company_id, name, code, exclude_id):
        # 名称和编码可能分别命中两条记录，沿用原来按更新时间判断的顺序。
        metric = MetricDefinition
        stmt = select(metric.metric_code, metric.metric_name).where(
            metric.company_id == company_id, (metric.metric_code == code) | (metric.metric_name == name))
        if exclude_id is not None:
            stmt = stmt.where(metric.id != exclude_id)
        return db.execute(stmt.order_by(metric.updated_at.desc(), metric.id.desc()).limit(1)).first()

    def create(self, db: Session, metric: MetricDefinition) -> MetricDefinition:
        db.add(metric)
        db.flush()
        db.refresh(metric)
        return metric

    def update(self, db: Session, metric: MetricDefinition) -> MetricDefinition:
        db.add(metric)
        db.flush()
        db.refresh(metric)
        return metric

    def sync_project_links(self, db: Session, metric_id: int, project_ids: list[str]) -> None:
        db.execute(delete(MetricProjectLink).where(MetricProjectLink.metric_id == metric_id))
        if project_ids:
            db.add_all([MetricProjectLink(metric_id=metric_id, project_id=project_id) for project_id in sorted(set(project_ids))])
        db.flush()
