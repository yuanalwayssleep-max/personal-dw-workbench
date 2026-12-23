from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class EntityChangeLog(Base):
    __tablename__ = "t_audit_entity_change_log"
    __table_args__ = (
        Index("ix_history_entity_time", "entity_type", "entity_key", "created_at", "id"), {"comment": "业务实体变更历史"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, comment="发生变更的业务实体类型")
    entity_key: Mapped[str] = mapped_column(String(128), nullable=False, comment="业务实体标识，名称或主键的字符串形式")
    action: Mapped[str] = mapped_column(String(32), nullable=False, comment="变更动作，例如创建、更新、删除")
    title: Mapped[str] = mapped_column(String(256), nullable=False, comment="标题")
    description: Mapped[str] = mapped_column(Text(), nullable=False, comment="本次变更的详细说明")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
