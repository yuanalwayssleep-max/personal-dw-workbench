from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from app.modules.project.scope import project_scope, scoped
from sqlalchemy.orm import Session

from app.core.database import commit_on_success
from app.modules.company.models import Company
from app.modules.environment.models import WorkspaceEnvironment
from app.modules.knowledge.models import BusinessGlossary, KnowledgeStandard, MetricDefinition
from app.modules.project.models import WorkspaceProject, ProjectEnvironmentLink
from app.modules.warehouse.models import WarehouseModel
from app.modules.company.repository import CompanyRepository
from app.modules.history.service import HistoryService, format_history_description
from app.modules.company.schemas import CompanyRowRead, CompanyUpsert


class CompanyService:
    def __init__(self) -> None:
        self.repo = CompanyRepository()
        self.history_service = HistoryService()

    def list_companies(self, db: Session) -> list[CompanyRowRead]:
        companies = self.repo.list(db)
        return self._company_rows(db, companies)

    def _company_rows(self, db: Session, companies: list[Company]) -> list[CompanyRowRead]:
        if not companies:
            return []
        ids = [company.id for company in companies]
        names = {company_id: [] for company_id in ids}
        projects = select(WorkspaceProject.company_id, WorkspaceProject.project_name).where(
            WorkspaceProject.company_id.in_(ids))
        for company_id, project_name in db.execute(scoped(db, projects, WorkspaceProject.id)):
            names[company_id].append(project_name)
        counts = (select(WorkspaceEnvironment.company_id, func.count())
                  .where(WorkspaceEnvironment.company_id.in_(ids)).group_by(WorkspaceEnvironment.company_id))
        allowed = project_scope(db)
        if allowed is not None and not db.info['access'].allows('environment.read'):
            counts = counts.where(WorkspaceEnvironment.id.in_(
                select(ProjectEnvironmentLink.environment_id).where(ProjectEnvironmentLink.project_id.in_(allowed))))
        environments = dict(db.execute(counts).all())
        return [
            CompanyRowRead(
                companyName=company.company_name,
                projectCount=len(names[company.id]),
                environmentCount=environments.get(company.id, 0),
                networkModes=[company.network_mode],
                projectNames=names[company.id],
                note=company.note,
                updatedAt=company.updated_at,
            )
            for company in companies
        ]

    def create_company(self, db: Session, payload: CompanyUpsert) -> CompanyRowRead:
        with commit_on_success(db):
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
            return self._company_rows(db, [company])[0]

    def update_company(self, db: Session, previous_company_name: str, payload: CompanyUpsert) -> CompanyRowRead:
        with commit_on_success(db):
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

            self.repo.update(db, company)
            self.history_service.log(
                db,
                entity_type="company",
                entity_key=str(company.id),
                action="update",
                title=next_company_name,
                description=format_history_description(action_label="更新", entity_label="公司", summary=f"网络方式：{company.network_mode}"),
            )
            return self._company_rows(db, [company])[0]

    def delete_company(self, db: Session, company_name: str) -> None:
        with commit_on_success(db):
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

    def list_history(self, db: Session, company_name: str):
        access = db.info.get('access')
        if access and not access.allows('company.update'):
            raise HTTPException(403, '无权查看公司变更历史')
        company = self.repo.get_by_name(db, company_name)
        if company is None:
            return []
        return self.history_service.list(db, entity_type="company", entity_key=str(company.id))
