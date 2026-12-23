from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from app.modules.project.scope import require_project
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import commit_on_success
from app.modules.code_repository.models import CodeRepo
from app.modules.environment.models import WorkspaceEnvironment
from app.modules.knowledge.models import GlossaryProjectLink, MetricProjectLink, StandardProjectLink
from app.modules.project.models import WorkspaceProject
from app.modules.warehouse.models import WarehouseModelProjectLink
from app.modules.project.repository import ProjectRepository
from app.modules.company.scope import require_company_id
from app.modules.history.service import HistoryService, format_history_description
from app.modules.project.schemas import WorkspaceProjectCreate, WorkspaceProjectRead, WorkspaceProjectUpdate


class ProjectService:
    def __init__(self) -> None:
        self.repo = ProjectRepository()
        self.history_service = HistoryService()

    def list_projects(self, db: Session) -> list[WorkspaceProjectRead]:
        return [self._to_read(db, item) for item in self.repo.list(db)]

    def create_project(self, db: Session, payload: WorkspaceProjectCreate) -> WorkspaceProjectRead:
        with commit_on_success(db):
            if db.get(WorkspaceProject, payload.id) is not None:
                raise HTTPException(status_code=400, detail="项目标识已存在")
            company_id = require_company_id(db, payload.companyName)
            self._validate_project_name(db, company_id, payload.name)
            access = db.info.get('access')
            if payload.environmentIds and access and not access.allows('environment.update'):
                raise HTTPException(403, '无权调整环境关联')
            self._validate_environments(db, company_id, payload.environmentIds)

            project = WorkspaceProject(
                id=payload.id, created_by=db.info.get("actor_id"),
                project_name=payload.name.strip(),
                company_id=company_id,
                description=(payload.description or "").strip() or None,
            )
            self._bind_repo(db, project, payload)
            self.repo.create(db, project)
            self.repo.sync_project_links(db, project.id, payload.environmentIds)
            self.history_service.log(
                db,
                entity_type="project",
                entity_key=project.id,
                action="create",
                title=project.project_name,
                description=format_history_description(action_label="创建", entity_label="项目", summary=f"所属公司：{project.company_name}"),
            )
            db.expire(project, ['environment_links'])
            return self._to_read(db, project)

    def update_project(self, db: Session, project_id: str, payload: WorkspaceProjectUpdate) -> WorkspaceProjectRead:
        with commit_on_success(db):
            project = self.repo.get(db, project_id)
            if project is None:
                raise HTTPException(status_code=404, detail="项目不存在")
            company_id = require_company_id(db, payload.companyName)
            access = db.info.get('access')
            restricted = access and not access.allows('environment.update')
            if restricted and company_id != project.company_id:
                raise HTTPException(403, '不能跨公司迁移项目')
            if restricted and set(payload.environmentIds) != {
                    link.environment_id for link in project.environment_links}:
                raise HTTPException(403, '调整环境关联需要全局管理权限')
            self._validate_project_name(db, company_id, payload.name, exclude_id=project_id)
            self._validate_environments(db, company_id, payload.environmentIds)

            self._bind_repo(db, project, payload)
            project.project_name = payload.name.strip()
            project.company_id = company_id
            project.description = (payload.description or "").strip() or None
            project.updated_at = datetime.utcnow()
            self.repo.update(db, project)
            self.repo.sync_project_links(db, project_id, payload.environmentIds)
            self.history_service.log(
                db,
                entity_type="project",
                entity_key=project_id,
                action="update",
                title=project.project_name,
                description=format_history_description(action_label="更新", entity_label="项目", summary=f"所属公司：{project.company_name}，关联环境数：{len(payload.environmentIds)}"),
            )
            db.expire(project, ['environment_links'])
            return self._to_read(db, project)

    def delete_project(self, db: Session, project_id: str) -> None:
        with commit_on_success(db):
            project = self.repo.get(db, project_id)
            if project is None:
                raise HTTPException(status_code=404, detail="项目不存在")
            links = (StandardProjectLink, GlossaryProjectLink, MetricProjectLink, WarehouseModelProjectLink)
            if any(db.query(link.project_id).filter(link.project_id == project_id).first() for link in links):
                raise HTTPException(status_code=400, detail="项目已被规范、业务口径、指标或模型引用，不能删除")
            self.history_service.log(
                db,
                entity_type="project",
                entity_key=project_id,
                action="delete",
                title=project.project_name,
                description=format_history_description(action_label="删除", entity_label="项目", summary=f"所属公司：{project.company_name}"),
            )
            db.delete(project)

    def _validate_project_name(
        self,
        db: Session,
        company_id: int,
        project_name: str,
        exclude_id: str | None = None,
    ) -> None:
        normalized = project_name.strip()
        if not normalized:
            raise HTTPException(status_code=400, detail="项目名称不能为空")
        # 唯一性是全公司约束，不能用当前用户可见的项目列表判断。
        stmt = select(WorkspaceProject.id).where(
            WorkspaceProject.company_id == company_id, WorkspaceProject.project_name == normalized)
        if exclude_id is not None:
            stmt = stmt.where(WorkspaceProject.id != exclude_id)
        if db.scalar(stmt) is not None:
            raise HTTPException(status_code=400, detail="同公司下项目名称已存在")

    def _validate_environments(self, db: Session, company_id: int, environment_ids: list[int]) -> None:
        if not environment_ids:
            return

        environments = list(
            db.query(WorkspaceEnvironment).filter(WorkspaceEnvironment.id.in_(environment_ids)).all()
        )
        if len(environments) != len(set(environment_ids)):
            raise HTTPException(status_code=400, detail="关联环境不存在")
        if any(environment.company_id != company_id for environment in environments):
            raise HTTPException(status_code=400, detail="关联环境与所属公司不一致")

    @staticmethod
    def _can_read_repos(db: Session) -> bool:
        access = db.info.get('access')
        return bool(access and access.allows('repo.read'))

    def _bind_repo(self, db: Session, project: WorkspaceProject,
                   payload: WorkspaceProjectCreate | WorkspaceProjectUpdate) -> None:
        # 旧客户端省略字段时保留绑定，显式 null 才代表解绑。
        if 'repoId' not in payload.model_fields_set:
            return
        if not self._can_read_repos(db):
            if payload.repoId is not None or project.repo_id is not None:
                raise HTTPException(403, '无权修改项目代码仓库')
            return
        if payload.repoId is not None:
            stmt = select(CodeRepo.id).where(CodeRepo.id == payload.repoId).with_for_update(read=True, key_share=True)
            if db.scalar(stmt) is None:
                raise HTTPException(400, '项目代码仓库不存在，请重新选择')
        project.repo_id = payload.repoId

    def _to_read(self, db: Session, project: WorkspaceProject) -> WorkspaceProjectRead:
        return WorkspaceProjectRead(
            id=project.id,
            name=project.project_name,
            companyName=project.company_name,
            description=project.description or "",
            environmentIds=[link.environment_id for link in project.environment_links],
            repoId=project.repo_id if self._can_read_repos(db) else None,
            updatedAt=project.updated_at,
        )

    def list_history(self, db: Session, project_id: str):
        require_project(db, project_id)
        return self.history_service.list(db, entity_type="project", entity_key=project_id)
