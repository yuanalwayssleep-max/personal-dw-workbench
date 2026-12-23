from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from app.core.database import Base


class Company(Base):
    __tablename__ = "t_org_company"
    __table_args__ = {"comment": "公司基础信息"}

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    company_name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, comment="公司名称，全局唯一")
    network_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="内网访问", comment="公司支持的网络模式，存储为单值文本，由服务层转换接口数组")
    note: Mapped[Optional[str]] = mapped_column(Text(), comment="补充说明")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="最后更新时间，应用按UTC写入无时区时间戳")


class CompanyReference:
    """通过外键加载所属公司，保留接口使用的名称。"""

    @declared_attr
    def company(cls) -> Mapped[Optional[Company]]:
        return relationship(Company, lazy="joined")

    @property
    def company_name(self) -> Optional[str]:
        return self.company.company_name if self.company is not None else None
