from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.company.models import CompanyReference


class KnowledgeNote(Base):
    __tablename__ = "t_kb_note"
    __table_args__ = (
        Index("ix_knowledge_note_environment", "environment_id"), {"comment": "知识笔记"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    environment_id: Mapped[Optional[int]] = mapped_column(ForeignKey("t_env_workspace.id"), comment="所属环境主键，关联workspace_environment.id")
    title: Mapped[str] = mapped_column(String(256), nullable=False, comment="标题")
    note_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="知识笔记分类")
    content: Mapped[str] = mapped_column(Text(), nullable=False, comment="知识笔记正文")
    summary: Mapped[Optional[str]] = mapped_column(Text(), comment="内容摘要")
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="manual", comment="来源类型")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="最后更新时间，应用按UTC写入无时区时间戳")


class KnowledgeStandard(CompanyReference, Base):
    __tablename__ = "t_kb_standard"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "standard_type", "standard_name",
            name="uq_company_standard_type_name",
            postgresql_nulls_not_distinct=True,
        ), {"comment": "规范标准"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    standard_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="规范名称")
    standard_type: Mapped[str] = mapped_column(String(64), nullable=False, comment="规范分类")
    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("t_org_company.id"), comment="所属公司主键，关联company.id")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="生效中", comment="业务状态")
    rule_content: Mapped[str] = mapped_column(Text(), nullable=False, comment="规范规则正文")
    positive_example: Mapped[Optional[str]] = mapped_column(Text(), comment="符合规范的正向示例")
    negative_example: Mapped[Optional[str]] = mapped_column(Text(), comment="不符合规范的反向示例")
    note: Mapped[Optional[str]] = mapped_column(Text(), comment="补充说明")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="最后更新时间，应用按UTC写入无时区时间戳")

    project_links: Mapped[list["StandardProjectLink"]] = relationship(
        back_populates="standard",
        cascade="all, delete-orphan",
    )


class StandardProjectLink(Base):
    __tablename__ = "t_kb_standard_project_rel"
    __table_args__ = (
        Index("ix_standard_project_link_project_id", "project_id"), {"comment": "规范与项目关联"}
    )

    standard_id: Mapped[int] = mapped_column(ForeignKey("t_kb_standard.id"), primary_key=True, comment="规范主键，关联knowledge_standard.id")
    project_id: Mapped[str] = mapped_column(ForeignKey("t_project_workspace.id"), primary_key=True, comment="所属项目标识，关联workspace_project.id")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")

    standard: Mapped[KnowledgeStandard] = relationship(back_populates="project_links")


class BusinessGlossary(CompanyReference, Base):
    __tablename__ = "t_kb_business_glossary"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "glossary_name",
            name="uq_company_glossary_name",
            postgresql_nulls_not_distinct=True,
        ), {"comment": "业务口径"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    glossary_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="业务口径名称")
    business_domain: Mapped[str] = mapped_column(String(64), nullable=False, comment="业务域")
    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("t_org_company.id"), comment="所属公司主键，关联company.id")
    definition: Mapped[str] = mapped_column(Text(), nullable=False, comment="业务定义")
    statistical_scope: Mapped[Optional[str]] = mapped_column(Text(), comment="统计范围与口径")
    data_source: Mapped[Optional[str]] = mapped_column(Text(), comment="数据来源")
    note: Mapped[Optional[str]] = mapped_column(Text(), comment="补充说明")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="最后更新时间，应用按UTC写入无时区时间戳")

    project_links: Mapped[list["GlossaryProjectLink"]] = relationship(
        back_populates="glossary",
        cascade="all, delete-orphan",
    )


class GlossaryProjectLink(Base):
    __tablename__ = "t_kb_glossary_project_rel"
    __table_args__ = (
        Index("ix_glossary_project_link_project_id", "project_id"), {"comment": "业务口径与项目关联"}
    )

    glossary_id: Mapped[int] = mapped_column(ForeignKey("t_kb_business_glossary.id"), primary_key=True, comment="业务口径主键，关联business_glossary.id")
    project_id: Mapped[str] = mapped_column(ForeignKey("t_project_workspace.id"), primary_key=True, comment="所属项目标识，关联workspace_project.id")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")

    glossary: Mapped[BusinessGlossary] = relationship(back_populates="project_links")


class MetricDefinition(CompanyReference, Base):
    __tablename__ = "t_dw_metric"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "metric_code",
            name="uq_company_metric_code",
            postgresql_nulls_not_distinct=True,
        ),
        UniqueConstraint(
            "company_id", "metric_name",
            name="uq_company_metric_name",
            postgresql_nulls_not_distinct=True,
        ), {"comment": "指标定义"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    metric_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="指标名称")
    metric_code: Mapped[str] = mapped_column(String(64), nullable=False, comment="指标编码")
    field_type: Mapped[str] = mapped_column(String(32), nullable=False, default="string", comment="指标字段数据类型")
    business_domain: Mapped[str] = mapped_column(String(64), nullable=False, comment="业务域")
    metric_category: Mapped[str] = mapped_column(String(64), nullable=False, comment="指标分类")
    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("t_org_company.id"), comment="所属公司主键，关联company.id")
    definition: Mapped[str] = mapped_column(Text(), nullable=False, comment="业务定义")
    calculation_rule: Mapped[str] = mapped_column(Text(), nullable=False, comment="指标计算规则")
    time_granularity: Mapped[str] = mapped_column(String(32), nullable=False, comment="统计时间粒度")
    unit: Mapped[Optional[str]] = mapped_column(String(32), comment="计量单位")
    note: Mapped[Optional[str]] = mapped_column(Text(), comment="补充说明")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="最后更新时间，应用按UTC写入无时区时间戳")

    project_links: Mapped[list["MetricProjectLink"]] = relationship(
        back_populates="metric",
        cascade="all, delete-orphan",
    )


class MetricProjectLink(Base):
    __tablename__ = "t_dw_metric_project_rel"
    __table_args__ = (
        Index("ix_metric_project_link_project_id", "project_id"), {"comment": "指标与项目关联"}
    )

    metric_id: Mapped[int] = mapped_column(ForeignKey("t_dw_metric.id"), primary_key=True, comment="指标主键，关联metric_definition.id")
    project_id: Mapped[str] = mapped_column(ForeignKey("t_project_workspace.id"), primary_key=True, comment="所属项目标识，关联workspace_project.id")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")

    metric: Mapped[MetricDefinition] = relationship(back_populates="project_links")
