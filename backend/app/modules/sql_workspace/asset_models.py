from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class SqlAsset(Base):
    __tablename__ = "t_sql_asset"
    __table_args__ = (
        Index("ix_sql_asset_environment_updated", "environment_id", "updated_at"), {"comment": "SQL资产"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    environment_id: Mapped[int] = mapped_column(ForeignKey("t_env_workspace.id"), nullable=False, comment="所属环境主键，关联workspace_environment.id")
    title: Mapped[str] = mapped_column(String(256), nullable=False, comment="标题")
    sql_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="SQL资产分类")
    content: Mapped[str] = mapped_column(Text(), nullable=False, comment="保存的SQL完整正文，仅存储文本，不执行SQL")
    dialect: Mapped[str] = mapped_column(String(32), nullable=False, comment="SQL方言")
    summary: Mapped[Optional[str]] = mapped_column(Text(), comment="内容摘要")
    tags: Mapped[Optional[dict]] = mapped_column(JSON, comment="SQL标签JSON对象")
    is_favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否收藏")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft", comment="业务状态")
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="manual", comment="来源类型")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="最后更新时间，应用按UTC写入无时区时间戳")


class SqlSnapshot(Base):
    __tablename__ = "t_sql_asset_snapshot"
    __table_args__ = (
        UniqueConstraint("sql_asset_id", "version_no", name="uq_sql_snapshot_version"), {"comment": "SQL资产版本快照"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    sql_asset_id: Mapped[int] = mapped_column(ForeignKey("t_sql_asset.id"), nullable=False, comment="关联SQL资产主键，关联sql_asset.id")
    version_no: Mapped[int] = mapped_column(nullable=False, comment="所属对象内递增的版本号")
    content: Mapped[str] = mapped_column(Text(), nullable=False, comment="创建快照时冻结的SQL正文")
    change_note: Mapped[Optional[str]] = mapped_column(String(512), comment="版本变更说明")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")


class QueryRunRecord(Base):
    __tablename__ = "t_sql_query_run"
    __table_args__ = (
        Index("ix_run_asset_executed", "sql_asset_id", "executed_at"),
        Index("ix_run_environment_executed", "environment_id", "executed_at"), {"comment": "查询运行结果记录"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    environment_id: Mapped[int] = mapped_column(ForeignKey("t_env_workspace.id"), nullable=False, comment="所属环境主键，关联workspace_environment.id")
    sql_asset_id: Mapped[Optional[int]] = mapped_column(ForeignKey("t_sql_asset.id"), comment="关联SQL资产主键，关联sql_asset.id")
    run_mode: Mapped[str] = mapped_column(String(32), nullable=False, comment="查询执行方式，由调用方记录")
    run_status: Mapped[str] = mapped_column(String(32), nullable=False, comment="执行结果状态，由调用方提供")
    result_type: Mapped[Optional[str]] = mapped_column(String(32), comment="结果类型")
    result_ref: Mapped[Optional[str]] = mapped_column(Text(), comment="结果引用地址")
    result_summary: Mapped[Optional[str]] = mapped_column(Text(), comment="执行结果摘要")
    row_count: Mapped[Optional[int]] = mapped_column(comment="结果行数")
    error_message: Mapped[Optional[str]] = mapped_column(Text(), comment="执行错误信息")
    executed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="执行记录时间，应用按UTC写入")
