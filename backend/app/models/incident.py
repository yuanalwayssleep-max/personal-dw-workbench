from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class IncidentCard(Base):
    __tablename__ = "incident_card"
    __table_args__ = (
        Index("ix_incident_environment_updated", "environment_id", "updated_at"), {"comment": "问题卡片"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    environment_id: Mapped[int] = mapped_column(ForeignKey("workspace_environment.id"), nullable=False, comment="所属环境主键，关联workspace_environment.id")
    title: Mapped[str] = mapped_column(String(256), nullable=False, comment="标题")
    incident_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="问题分类")
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="medium", comment="问题严重程度")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open", comment="业务状态")
    symptom_desc: Mapped[Optional[str]] = mapped_column(Text(), comment="问题现象描述")
    impact_scope: Mapped[Optional[str]] = mapped_column(Text(), comment="影响范围")
    root_cause: Mapped[Optional[str]] = mapped_column(Text(), comment="问题根因")
    fix_action: Mapped[Optional[str]] = mapped_column(Text(), comment="修复措施")
    review_note: Mapped[Optional[str]] = mapped_column(Text(), comment="复盘结论")
    discovered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, comment="问题发现时间")
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, comment="问题解决时间")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="最后更新时间，应用按UTC写入无时区时间戳")


class TraceStep(Base):
    __tablename__ = "trace_step"
    __table_args__ = (
        UniqueConstraint("incident_id", "step_no", name="uq_trace_step_number"), {"comment": "问题排查步骤"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    incident_id: Mapped[int] = mapped_column(ForeignKey("incident_card.id"), nullable=False, comment="所属问题主键，关联incident_card.id")
    step_no: Mapped[int] = mapped_column(nullable=False, comment="问题内排查步骤序号")
    action_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="排查动作类型")
    action_desc: Mapped[str] = mapped_column(Text(), nullable=False, comment="排查动作描述")
    evidence_ref: Mapped[Optional[str]] = mapped_column(Text(), comment="证据链接或引用")
    intermediate_conclusion: Mapped[Optional[str]] = mapped_column(Text(), comment="本步骤中间结论")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")


class IncidentLink(Base):
    __tablename__ = "incident_link"
    __table_args__ = (
        Index("ix_incident_link_incident_id", "incident_id", "id"), {"comment": "问题与证据关联"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    incident_id: Mapped[int] = mapped_column(ForeignKey("incident_card.id"), nullable=False, comment="所属问题主键，关联incident_card.id")
    target_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="关联目标类型")
    target_id: Mapped[Optional[int]] = mapped_column(comment="关联目标标识，多态引用，不建立物理外键")
    target_ref: Mapped[Optional[str]] = mapped_column(Text(), comment="关联目标外部链接或引用")
    link_role: Mapped[Optional[str]] = mapped_column(String(32), comment="目标在问题中的关联角色")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
