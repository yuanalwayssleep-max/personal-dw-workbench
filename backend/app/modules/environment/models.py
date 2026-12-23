from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.company.models import CompanyReference


class WorkspaceEnvironment(CompanyReference, Base):
    __tablename__ = "t_env_workspace"
    __table_args__ = (
        UniqueConstraint("company_id", "environment_name", name="uq_environment_company_name"), {"comment": "工作环境与访问配置"}
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="记录主键")
    environment_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="环境唯一编码")
    company_id: Mapped[int] = mapped_column(ForeignKey("t_org_company.id"), nullable=False, comment="所属公司主键，关联company.id")
    environment_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="环境名称，同一公司内唯一")
    environment_type: Mapped[str] = mapped_column(String(32), nullable=False, default="系统", comment="环境类型，例如系统、数据库连接")
    query_portal_url: Mapped[Optional[str]] = mapped_column(Text(), comment="查询平台入口地址")
    account_name: Mapped[Optional[str]] = mapped_column(String(128), comment="环境访问账户名")
    account_password: Mapped[Optional[str]] = mapped_column(String(256), comment="历史环境密码，迁移后置空")
    account_password_ciphertext: Mapped[Optional[str]] = mapped_column(Text, comment="环境账户密码密文，含版本，禁止回显")
    network_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="intranet", comment="网络访问模式")
    dialect: Mapped[str] = mapped_column(String(32), nullable=False, comment="SQL方言")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Shanghai", comment="业务时区，例如Asia/Shanghai")
    description: Mapped[Optional[str]] = mapped_column(Text(), comment="描述信息")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, comment="是否启用")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="创建时间，应用按UTC写入无时区时间戳")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, comment="最后更新时间，应用按UTC写入无时区时间戳")

    @property
    def has_account_password(self) -> bool:
        return bool(self.account_password_ciphertext or self.account_password)

    @property
    def entrypoints(self) -> list[dict]:
        # 兼容原有环境详情和入口列表接口。
        if not self.query_portal_url:
            return []
        return [
            {
                "id": self.id,
                "entry_type": "query_portal",
                "entry_name": "查询页面",
                "entry_url": self.query_portal_url,
                "display_order": 1,
            }
        ]
