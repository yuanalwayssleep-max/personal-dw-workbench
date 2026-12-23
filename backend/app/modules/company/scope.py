"""把接口中的公司名称解析为稳定的 ID，检查项目是否归属该公司。"""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.company.models import Company
from app.modules.project.models import WorkspaceProject
from app.modules.project.scope import scoped


def require_company_id(db: Session, name: str) -> int:
    company_id = db.scalar(select(Company.id).where(Company.company_name == name.strip()))
    if company_id is None:
        raise HTTPException(status_code=400, detail="所属公司不存在")
    return company_id


def validate_projects(db: Session, company_id: int | None, project_ids: list[str]) -> None:
    if not project_ids:
        return
    if company_id is None:
        raise HTTPException(status_code=400, detail="选择项目时必须先选择所属公司")
    stmt = select(WorkspaceProject.company_id).where(WorkspaceProject.id.in_(project_ids))
    owners = db.scalars(scoped(db, stmt, WorkspaceProject.id)).all()
    if len(owners) != len(set(project_ids)):
        raise HTTPException(status_code=400, detail="关联项目不存在")
    if any(owner != company_id for owner in owners):
        raise HTTPException(status_code=400, detail="关联项目与所属公司不一致")


def knowledge_company_id(db: Session, name: str | None, project_ids: list[str]) -> int | None:
    name = (name or "").strip()
    company_id = require_company_id(db, name) if name else None
    validate_projects(db, company_id, project_ids)
    return company_id
