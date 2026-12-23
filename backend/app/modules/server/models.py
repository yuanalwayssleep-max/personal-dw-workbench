"""REQ-000014：执行服务器配置，与原数仓查询环境独立。"""
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, SmallInteger, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ServerAudit:
    created_by: Mapped[int | None] = mapped_column(BigInteger, comment='创建用户主键')
    updated_by: Mapped[int | None] = mapped_column(BigInteger, comment='最近修改用户主键')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow,
        server_default=text("(now() AT TIME ZONE 'UTC')"), comment='创建时间UTC')
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow,
        server_default=text("(now() AT TIME ZONE 'UTC')"), comment='最近修改时间UTC')


class ExecutionServer(ServerAudit, Base):
    __tablename__ = 't_env_server'
    __table_args__ = (
        UniqueConstraint('name', name='uk_sandbox_server_name'),
        CheckConstraint("cloud_provider IN ('腾讯云', '阿里云')", name='ck_sandbox_server_cloud_provider'),
        CheckConstraint('status IN (0,1)', name='ck_sandbox_server_status'),
        CheckConstraint('port BETWEEN 1 AND 65535', name='ck_sandbox_server_port'),
        {'comment': '执行服务器配置'},
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment='服务器主键')
    name: Mapped[str] = mapped_column(String(64), comment='全局唯一服务器名称')
    cloud_provider: Mapped[str | None] = mapped_column(String(32), comment='云服务商')
    host: Mapped[str] = mapped_column(String(128), comment='主机地址')
    port: Mapped[int] = mapped_column(default=22, server_default='22', comment='连接端口')
    account: Mapped[str | None] = mapped_column(String(64), comment='连接账号')
    credential: Mapped[str | None] = mapped_column(Text, comment='连接密码或密钥的Fernet密文，不回显')
    status: Mapped[int] = mapped_column(SmallInteger, default=1, server_default='1', comment='1启用0停用')
    remark: Mapped[str | None] = mapped_column(String(255), comment='备注')
