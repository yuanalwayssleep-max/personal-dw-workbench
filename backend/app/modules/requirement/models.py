"""独立需求页面下线后保留的原始需求主表。"""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class Requirement(Base):
    __tablename__ = "t_req_requirement"
    __table_args__ = (
        CheckConstraint("status IN ('idle','running','completed','failed','archived')", name="ck_requirement_status"),
        CheckConstraint("category IN ('business','data','technical')", name="ck_requirement_category"),
        Index("ix_requirement_scope_updated", "company_id", "project_id", "updated_at"), {"comment": "需求分析主信息"}
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment="记录主键")
    company_id: Mapped[int] = mapped_column(ForeignKey("t_org_company.id"), nullable=False, comment="所属公司主键，关联company.id")
    project_id: Mapped[str] = mapped_column(ForeignKey("t_project_workspace.id"), nullable=False, comment="所属项目标识，关联workspace_project.id")
    title: Mapped[str] = mapped_column(String(200), nullable=False, comment="标题")
    category: Mapped[str] = mapped_column(String(16), default='business', server_default='business', nullable=False, comment="需求分类：business业务需求、data数据需求、technical技术需求")
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, comment="软删除时间，非空表示已从需求列表移除")
    owner: Mapped[str] = mapped_column(String(100), nullable=False, comment="负责人")
    background: Mapped[str] = mapped_column(Text, nullable=False, comment="需求业务背景")
    idea: Mapped[str] = mapped_column(Text, nullable=False, comment="原始需求想法")
    due_date: Mapped[Optional[str]] = mapped_column(String(10), comment="期望文档完成日期，格式YYYY-MM-DD")
    status: Mapped[str] = mapped_column(String(24), default="idle", nullable=False, comment="需求状态：idle未完成、running执行中、completed归档完成、failed执行失败、archived历史归档")
    current_node: Mapped[str] = mapped_column(String(32), default="requirement_proposal", nullable=False, comment="当前节点编码：requirement_proposal、product_design、technical_solution、acceptance_criteria")
    revision: Mapped[int] = mapped_column(default=1, nullable=False, comment="需求修订号，用于写操作乐观并发校验")
    create_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, comment="创建需求的全局唯一幂等键")
    create_payload: Mapped[dict] = mapped_column(JSON, nullable=False, comment="首次创建请求快照，用于核对幂等请求内容")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, comment="最后更新时间，应用按UTC写入无时区时间戳")
