"""需求提出与三阶段设计、不可变版本及自动执行及历史审批记录。"""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class Requirement(Base):
    __tablename__ = "requirement"
    __table_args__ = (
        CheckConstraint("status IN ('idle','running','completed','failed','archived')", name="ck_requirement_status"),
        CheckConstraint("category IN ('business','data','technical')", name="ck_requirement_category"),
        Index("ix_requirement_scope_updated", "company_id", "project_id", "updated_at"), {"comment": "需求分析主信息"}
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment="记录主键")
    company_id: Mapped[int] = mapped_column(ForeignKey("company.id"), nullable=False, comment="所属公司主键，关联company.id")
    project_id: Mapped[str] = mapped_column(ForeignKey("workspace_project.id"), nullable=False, comment="所属项目标识，关联workspace_project.id")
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


class RequirementNode(Base):
    __tablename__ = "requirement_node"
    __table_args__ = (
        UniqueConstraint("requirement_id", "node_code", name="uq_requirement_node"),
        CheckConstraint("node_code IN ('requirement_proposal','product_design','technical_solution','acceptance_criteria')", name="ck_requirement_node_code"),
        CheckConstraint("status IN ('idle','queued','running','completed','failed')", name="ck_requirement_node_status"), {"comment": "需求分析四阶段流程节点"}
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment="记录主键")
    requirement_id: Mapped[int] = mapped_column(ForeignKey("requirement.id"), nullable=False, comment="所属需求主键，关联requirement.id")
    node_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="流程节点编码：requirement_proposal、product_design、technical_solution、acceptance_criteria")
    sort_order: Mapped[int] = mapped_column(nullable=False, comment="节点顺序，依次为1、2、3、4")
    status: Mapped[str] = mapped_column(String(24), nullable=False, comment="节点状态：idle未执行、queued待执行、running执行中、completed已完成、failed执行失败")
    draft_sections: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False, comment="当前可编辑章节JSON对象，以模板章节key索引正文")
    supplementary_materials: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="补充说明、参考链接或约束")
    input_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False, comment="使用时的输入快照，含需求想法或上游文档版本及正文")
    resource_snapshot: Mapped[list] = mapped_column(JSON, default=list, nullable=False, comment="辅助资源快照数组，含模型SQL、规范、口径或指标内容")
    current_output_version_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("requirement_output_version.id", use_alter=True, name="fk_requirement_node_current_version"), comment="当前提交版本主键，关联requirement_output_version.id"
    )
    approved_output_version_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("requirement_output_version.id", use_alter=True, name="fk_requirement_node_approved_version"), comment="历史审批版本指针，仅兼容旧数据，不参与当前流程"
    )


class RequirementOutputVersion(Base):
    __tablename__ = "requirement_output_version"
    __table_args__ = (UniqueConstraint("node_id", "version_no", name="uq_requirement_output_version"), {"comment": "需求文档不可变提交版本"})
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment="记录主键")
    node_id: Mapped[int] = mapped_column(ForeignKey("requirement_node.id"), nullable=False, comment="所属节点主键，关联requirement_node.id")
    version_no: Mapped[int] = mapped_column(nullable=False, comment="所属对象内递增的版本号")
    sections: Mapped[dict] = mapped_column(JSON, nullable=False, comment="提交时冻结的文档章节JSON对象")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="提交时生成的Markdown文档完整正文，历史版本不可变")
    input_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, comment="使用时的输入快照，含需求想法或上游文档版本及正文")
    resource_snapshot: Mapped[list] = mapped_column(JSON, nullable=False, comment="辅助资源快照数组，含模型SQL、规范、口径或指标内容")
    supplementary_materials: Mapped[str] = mapped_column(Text, nullable=False, comment="补充说明、参考链接或约束")
    created_by: Mapped[str] = mapped_column(String(100), nullable=False, comment="文档提交人，首版为人工填写")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, comment="创建时间，应用按UTC写入无时区时间戳")


class RequirementReview(Base):
    __tablename__ = "requirement_review"
    __table_args__ = {"comment": "历史需求审批记录，仅归档保留"}
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment="记录主键")
    node_id: Mapped[int] = mapped_column(ForeignKey("requirement_node.id"), nullable=False, comment="所属节点主键，关联requirement_node.id")
    output_version_id: Mapped[int] = mapped_column(ForeignKey("requirement_output_version.id"), nullable=False, comment="本次审批的输出文档版本主键")
    input_version_ids: Mapped[dict] = mapped_column(JSON, nullable=False, comment="审批依据版本映射，第3步同时记录产品和技术方案版本")
    decision: Mapped[str] = mapped_column(String(16), nullable=False, comment="审批结论：approve通过，reject退回")
    checklist: Mapped[dict] = mapped_column(JSON, nullable=False, comment="人工确认检查项及勾选结果快照")
    reviewer: Mapped[str] = mapped_column(String(100), nullable=False, comment="人工确认人，首版为人工填写")
    reviewer_source: Mapped[str] = mapped_column(String(32), default="manual_self_review", nullable=False, comment="确认来源：manual_self_review人工确认、automatic_pipeline系统自动确认")
    comment: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="审批意见，退回时必须填写原因")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, comment="创建时间，应用按UTC写入无时区时间戳")


class RequirementEvent(Base):
    __tablename__ = "requirement_event"
    __table_args__ = (
        UniqueConstraint("requirement_id", "idempotency_key", name="uq_requirement_event_request"),
        Index("ix_requirement_event_time", "requirement_id", "created_at"), {"comment": "需求流程操作事件与幂等记录"}
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment="记录主键")
    requirement_id: Mapped[int] = mapped_column(ForeignKey("requirement.id"), nullable=False, comment="所属需求主键，关联requirement.id")
    node_code: Mapped[Optional[str]] = mapped_column(String(32), comment="关联节点编码，需求级操作可为空")
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="事件类型：created、save、submit、withdraw、review、reopen、metadata、archive、generate")
    operator: Mapped[str] = mapped_column(String(100), nullable=False, comment="本次操作人，首版为人工填写")
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False, comment="事件详情JSON对象，记录版本、审批结论、原因或失效范围")
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False, comment="请求幂等键，同一需求内唯一")
    request_payload: Mapped[dict] = mapped_column(JSON, nullable=False, comment="请求参数快照，用于核对同一幂等键的操作与内容")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, comment="创建时间，应用按UTC写入无时区时间戳")
