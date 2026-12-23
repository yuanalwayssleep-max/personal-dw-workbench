from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.company.models import CompanyReference


class WorkspaceProject(CompanyReference, Base):
    __tablename__ = "t_project_workspace"
    __table_args__ = (
        Index("ix_project_workspace_repo_id", "repo_id"),
        UniqueConstraint("company_id", "project_name", name="uq_project_company_name"),
        {"comment": "工作项目"}
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, comment="记录主键")
    created_by: Mapped[Optional[str]] = mapped_column(Text, comment="项目创建人账号编号")
    project_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="项目名称，同一公司内唯一")
    company_id: Mapped[int] = mapped_column(ForeignKey("t_org_company.id"), nullable=False, comment="所属公司主键，关联company.id")
    repo_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("t_git_repo.id", name="fk_project_workspace_repo", ondelete="SET NULL"),
        comment="项目代码仓库，关联 t_git_repo.id，空值表示未绑定",
    )
    description: Mapped[Optional[str]] = mapped_column(Text(), comment="描述信息")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="最后更新时间，应用按UTC写入无时区时间戳")

    environment_links: Mapped[list["ProjectEnvironmentLink"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )


class ProjectEnvironmentLink(Base):
    __tablename__ = "t_project_environment_rel"
    __table_args__ = (
        Index("ix_project_environment_link_environment_id", "environment_id"), {"comment": "项目与环境关联"}
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("t_project_workspace.id"), primary_key=True, comment="所属项目标识，关联workspace_project.id")
    environment_id: Mapped[int] = mapped_column(ForeignKey("t_env_workspace.id"), primary_key=True, comment="所属环境主键，关联workspace_environment.id")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")

    project: Mapped[WorkspaceProject] = relationship(back_populates="environment_links")
