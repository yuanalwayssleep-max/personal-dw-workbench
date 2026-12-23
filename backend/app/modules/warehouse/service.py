from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.database import commit_on_success
from app.modules.project.repository import linked_project_names
from app.modules.warehouse.models import WarehouseModel
from app.modules.warehouse.repository import WarehouseModelRepository
from app.modules.warehouse.schemas import WarehouseModelCreate, WarehouseModelRead, WarehouseModelUpdate
from app.modules.company.scope import require_company_id, validate_projects
from app.modules.history.service import HistoryService, format_history_description


class WarehouseModelService:
    def __init__(self) -> None:
        self.repo = WarehouseModelRepository()
        self.history_service = HistoryService()

    def list_models(self, db: Session) -> list[WarehouseModelRead]:
        items = self.repo.list(db)
        names = linked_project_names(db, items)
        return [self._to_read(item, names) for item in items]

    def get_model(self, db: Session, model_id: int) -> WarehouseModelRead:
        model = self.repo.get(db, model_id)
        if model is None:
            raise HTTPException(status_code=404, detail="模型不存在")
        return self._to_read(model, linked_project_names(db, [model]))

    def create_model(self, db: Session, payload: WarehouseModelCreate) -> WarehouseModelRead:
        with commit_on_success(db):
            if self.repo.get(db, payload.id) is not None:
                raise HTTPException(status_code=400, detail="模型标识已存在")
            company_id = require_company_id(db, payload.company_name)
            self._validate_model_payload(db, company_id, payload.project_ids, payload.model_code)

            model = WarehouseModel(
                id=payload.id,
                company_id=company_id,
                model_code=payload.model_code.strip(),
                model_name=payload.model_name.strip(),
                model_database_name=payload.model_database_name.strip(),
                model_table_name=payload.model_table_name.strip(),
                model_business_domain=payload.model_business_domain.strip(),
                model_data_domain=payload.model_data_domain.strip(),
                layer=payload.layer.strip(),
                subject_domain=payload.subject_domain.strip(),
                model_type=payload.model_type.strip(),
                storage_type=payload.storage_type.strip(),
                table_description=payload.table_description.strip(),
                partition_field=(payload.partition_field or "").strip() or None,
                owner=payload.owner.strip() or "当前用户",
                status=payload.status.strip(),
                tags_text=self._join_tags(payload.tags),
                schedule_cycle=payload.schedule_cycle.strip(),
                refresh_mode=payload.refresh_mode.strip(),
                core_metric=(payload.core_metric or "").strip() or None,
                remark=(payload.remark or "").strip() or None,
            )
            self.repo.create(db, model)
            self.repo.sync_project_links(db, model.id, payload.project_ids)
            self.history_service.log(
                db,
                entity_type="warehouse_model",
                entity_key=str(model.id),
                action="create",
                title=model.model_name,
                description=format_history_description(
                    action_label="创建",
                    entity_label="模型",
                    summary=f"模型编码：{model.model_code}，业务域：{model.model_business_domain}，数据域：{model.model_data_domain}",
                ),
            )
            db.expire(model, ['project_links'])
            return self._to_read(model, linked_project_names(db, [model]))

    def update_model(self, db: Session, model_id: int, payload: WarehouseModelUpdate) -> WarehouseModelRead:
        with commit_on_success(db):
            model = self.repo.get(db, model_id, lock=True)
            if model is None:
                raise HTTPException(status_code=404, detail="模型不存在")

            company_id = require_company_id(db, payload.company_name)
            self._validate_model_payload(db, company_id, payload.project_ids, payload.model_code, exclude_id=model_id)

            model.company_id = company_id
            model.model_code = payload.model_code.strip()
            model.model_name = payload.model_name.strip()
            model.model_database_name = payload.model_database_name.strip()
            model.model_table_name = payload.model_table_name.strip()
            model.model_business_domain = payload.model_business_domain.strip()
            model.model_data_domain = payload.model_data_domain.strip()
            model.layer = payload.layer.strip()
            model.subject_domain = payload.subject_domain.strip()
            model.model_type = payload.model_type.strip()
            model.storage_type = payload.storage_type.strip()
            model.table_description = payload.table_description.strip()
            model.partition_field = (payload.partition_field or "").strip() or None
            model.owner = payload.owner.strip() or "当前用户"
            model.status = payload.status.strip()
            model.tags_text = self._join_tags(payload.tags)
            model.schedule_cycle = payload.schedule_cycle.strip()
            model.refresh_mode = payload.refresh_mode.strip()
            model.core_metric = (payload.core_metric or "").strip() or None
            model.remark = (payload.remark or "").strip() or None
            model.updated_at = datetime.utcnow()

            self.repo.update(db, model)
            self.repo.sync_project_links(db, model.id, payload.project_ids)
            self.history_service.log(
                db,
                entity_type="warehouse_model",
                entity_key=str(model.id),
                action="update",
                title=model.model_name,
                description=format_history_description(
                    action_label="更新",
                    entity_label="模型",
                    summary=f"模型编码：{model.model_code}，业务域：{model.model_business_domain}，状态：{model.status}",
                ),
            )
            db.expire(model, ['project_links'])
            return self._to_read(model, linked_project_names(db, [model]))

    def delete_model(self, db: Session, model_id: int) -> None:
        with commit_on_success(db):
            model = self.repo.get(db, model_id, lock=True)
            if model is None:
                raise HTTPException(status_code=404, detail="模型不存在")

            self.history_service.log(
                db,
                entity_type="warehouse_model",
                entity_key=str(model.id),
                action="delete",
                title=model.model_name,
                description=format_history_description(
                    action_label="删除",
                    entity_label="模型",
                    summary=f"模型编码：{model.model_code}",
                ),
            )
            db.delete(model)

    def list_history(self, db: Session, model_id: int):
        return self.history_service.list(db, entity_type="warehouse_model", entity_key=str(model_id))

    def _validate_model_payload(
        self,
        db: Session,
        company_id: int,
        project_ids: list[str],
        model_code: str,
        exclude_id: int | None = None,
    ) -> None:
        normalized_code = model_code.strip()
        if not normalized_code:
            raise HTTPException(status_code=400, detail="模型英文名不能为空")
        duplicate = self.repo.id_by_code(db, normalized_code)
        if duplicate is not None and duplicate != exclude_id:
            raise HTTPException(status_code=400, detail="模型英文名已存在")
        if not project_ids:
            raise HTTPException(status_code=400, detail="至少选择一个所属项目")

        validate_projects(db, company_id, project_ids)

    def _to_read(self, model: WarehouseModel, names: dict[str, str]) -> WarehouseModelRead:
        project_ids = [link.project_id for link in model.project_links]
        project_names = [names[pid] for pid in project_ids if pid in names]
        return WarehouseModelRead(
            id=model.id,
            company_name=model.company_name,
            project_ids=project_ids,
            project_names=project_names,
            model_code=model.model_code,
            model_name=model.model_name,
            model_database_name=model.model_database_name,
            model_table_name=model.model_table_name,
            model_business_domain=model.model_business_domain or model.subject_domain,
            model_data_domain=model.model_data_domain or model.layer,
            model_layer=model.model_type,
            layer=model.layer,
            subject_domain=model.subject_domain,
            model_type=model.model_type,
            storage_type=model.storage_type,
            table_name=".".join(filter(None, (model.model_database_name, model.model_table_name))),
            table_description=model.table_description,
            partition_field=model.partition_field,
            owner=model.owner,
            status=model.status,
            tags=self._split_tags(model.tags_text),
            schedule_cycle=model.schedule_cycle,
            refresh_mode=model.refresh_mode,
            core_metric=model.core_metric,
            remark=model.remark,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    def _join_tags(self, tags: list[str]) -> str | None:
        normalized = [item.strip() for item in tags if item.strip()]
        return "、".join(normalized) if normalized else None

    def _split_tags(self, tags_text: str | None) -> list[str]:
        if not tags_text:
            return []
        return [item.strip() for item in tags_text.split("、") if item.strip()]
