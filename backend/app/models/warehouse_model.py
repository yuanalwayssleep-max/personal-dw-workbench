from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.company import CompanyReference


class WarehouseModel(CompanyReference, Base):
    __tablename__ = "warehouse_model"
    __table_args__ = (
        Index("ix_warehouse_model_company", "company_id"), {"comment": "数仓模型元数据"}
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment="记录主键")
    company_id: Mapped[int] = mapped_column(ForeignKey("company.id"), nullable=False, comment="所属公司主键，关联company.id")
    model_code: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, comment="模型英文编码，全局唯一")
    model_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="模型中文展示名称")
    model_database_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="模型所属数据库名称")
    model_table_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="模型表英文名称")
    model_business_domain: Mapped[Optional[str]] = mapped_column(String(64), comment="模型所属业务域")
    model_data_domain: Mapped[Optional[str]] = mapped_column(String(64), comment="模型所属数据域")
    layer: Mapped[str] = mapped_column(String(32), nullable=False, comment="数仓分层")
    subject_domain: Mapped[str] = mapped_column(String(64), nullable=False, comment="主题域")
    model_type: Mapped[str] = mapped_column(String(64), nullable=False, comment="模型类型")
    storage_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="存储类型")
    table_description: Mapped[str] = mapped_column(Text(), nullable=False, comment="模型表业务描述")
    partition_field: Mapped[Optional[str]] = mapped_column(String(64), comment="分区字段")
    owner: Mapped[str] = mapped_column(String(64), nullable=False, default="当前用户", comment="负责人")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="草稿", comment="业务状态")
    tags_text: Mapped[Optional[str]] = mapped_column(Text(), comment="模型标签序列化文本")
    schedule_cycle: Mapped[str] = mapped_column(String(32), nullable=False, default="天", comment="调度周期")
    refresh_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="增量", comment="数据刷新方式")
    core_metric: Mapped[Optional[str]] = mapped_column(Text(), comment="核心指标说明")
    remark: Mapped[Optional[str]] = mapped_column(Text(), comment="备注")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="最后更新时间，应用按UTC写入无时区时间戳")

    project_links: Mapped[list["WarehouseModelProjectLink"]] = relationship(
        back_populates="model",
        cascade="all, delete-orphan",
    )


class WarehouseModelProjectLink(Base):
    __tablename__ = "warehouse_model_project_link"
    __table_args__ = (
        Index("ix_warehouse_model_project_link_project_id", "project_id"), {"comment": "数仓模型与项目关联"}
    )

    model_id: Mapped[int] = mapped_column(ForeignKey("warehouse_model.id"), primary_key=True, comment="数仓模型主键，关联warehouse_model.id")
    project_id: Mapped[str] = mapped_column(ForeignKey("workspace_project.id"), primary_key=True, comment="所属项目标识，关联workspace_project.id")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")

    model: Mapped[WarehouseModel] = relationship(back_populates="project_links")
