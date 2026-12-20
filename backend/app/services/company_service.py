from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.environment import WorkspaceEnvironment
from app.models.knowledge import BusinessGlossary, KnowledgeStandard, MetricDefinition
from app.models.project import WorkspaceProject
from app.models.warehouse_model import WarehouseModel
from app.repositories.company_repo import CompanyRepository
from app.services.history_service import HistoryService, format_history_description
from app.schemas.company import CompanyRowRead, CompanyUpsert


class CompanyService:
    def __init__(self) -> None:
        self.repo = CompanyRepository()
        self.history_service = HistoryService()

    def list_companies(self, db: Session) -> list[CompanyRowRead]:
        companies = self.repo.list(db)
        projects = list(db.query(WorkspaceProject).all())
        environments = list(db.query(WorkspaceEnvironment).all())

        return [
            CompanyRowRead(
                companyName=company.company_name,
                projectCount=sum(1 for project in projects if project.company_id == company.id),
                environmentCount=sum(
                    1 for environment in environments if environment.company_id == company.id
                ),
                networkModes=[company.network_mode],
                projectNames=[
                    project.project_name for project in projects if project.company_id == company.id
                ],
                note=company.note,
                updatedAt=company.updated_at,
            )
            for company in companies
        ]

    def create_company(self, db: Session, payload: CompanyUpsert) -> CompanyRowRead:
        company_name = payload.companyName.strip()
        if not company_name:
            raise HTTPException(status_code=400, detail="公司名称不能为空")
        if self.repo.get_by_name(db, company_name) is not None:
            raise HTTPException(status_code=400, detail="公司名称已存在")

        company = Company(
            company_name=company_name,
            network_mode=(payload.networkModes[0] if payload.networkModes else "内网访问"),
            note=(payload.note or "").strip() or None,
        )
        self.repo.create(db, company)
        self.history_service.log(
            db,
            entity_type="company",
            entity_key=str(company.id),
            action="create",
            title=company_name,
            description=format_history_description(action_label="创建", entity_label="公司", summary=f"网络方式：{company.network_mode}"),
        )
        db.commit()
        return self._get_company_row(db, company_name)

    def update_company(self, db: Session, previous_company_name: str, payload: CompanyUpsert) -> CompanyRowRead:
        company = self.repo.get_by_name(db, previous_company_name)
        if company is None:
            raise HTTPException(status_code=404, detail="公司不存在")

        next_company_name = payload.companyName.strip()
        if not next_company_name:
            raise HTTPException(status_code=400, detail="公司名称不能为空")

        duplicate = self.repo.get_by_name(db, next_company_name)
        if duplicate is not None and duplicate.company_name != previous_company_name:
            raise HTTPException(status_code=400, detail="公司名称已存在")

        company.company_name = next_company_name
        company.network_mode = payload.networkModes[0] if payload.networkModes else "内网访问"
        company.note = (payload.note or "").strip() or None
        company.updated_at = datetime.utcnow()

        db.add(company)
        self.history_service.log(
            db,
            entity_type="company",
            entity_key=str(company.id),
            action="update",
            title=next_company_name,
            description=format_history_description(action_label="更新", entity_label="公司", summary=f"网络方式：{company.network_mode}"),
        )
        db.commit()
        return self._get_company_row(db, next_company_name)

    def delete_company(self, db: Session, company_name: str) -> None:
        company = self.repo.get_by_name(db, company_name)
        if company is None:
            raise HTTPException(status_code=404, detail="公司不存在")

        references = (
            WorkspaceProject, WorkspaceEnvironment, WarehouseModel,
            KnowledgeStandard, BusinessGlossary, MetricDefinition,
        )
        if any(db.query(model.id).filter(model.company_id == company.id).first() for model in references):
            raise HTTPException(status_code=400, detail="公司仍有关联项目、环境、模型、规范、业务口径或指标，不能删除")

        self.history_service.log(
            db,
            entity_type="company",
            entity_key=str(company.id),
            action="delete",
            title=company_name,
            description=format_history_description(action_label="删除", entity_label="公司"),
        )
        db.delete(company)
        db.commit()

    def _get_company_row(self, db: Session, company_name: str) -> CompanyRowRead:
        return next(item for item in self.list_companies(db) if item.companyName == company_name)

    def list_history(self, db: Session, company_name: str):
        company = self.repo.get_by_name(db, company_name)
        if company is None:
            return []
        return self.history_service.list(db, entity_type="company", entity_key=str(company.id))
