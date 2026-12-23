"""每个沙箱对应一个独立 Compose 项目，服务按用户配置顺序保存。"""
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, PrimaryKeyConstraint, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Audit:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment='创建时间')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment='修改时间')
    created_by: Mapped[str] = mapped_column(Text, comment='创建人')
    updated_by: Mapped[str] = mapped_column(Text, comment='修改人')


class Sandbox(Audit, Base):
    __tablename__ = 't_env_sandbox'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='pk_env_sandbox'),
        UniqueConstraint('server_id', 'sandbox_name', name='uk_env_sandbox_server_name'),
        UniqueConstraint('server_id', 'compose_project_name', name='uk_env_sandbox_server_project'),
        Index('idx_env_sandbox_server_status', 'server_id', 'status'),
        Index('idx_env_sandbox_creator_id', 'created_by', 'id'),
        CheckConstraint("status IN ('saving','new','starting','running','stopping','stopped','error')",
                        name='ck_env_sandbox_status'),
        {'comment': '沙箱环境配置及最近一次核实的运行状态'},
    )
    id: Mapped[int] = mapped_column(BigInteger, comment='沙箱主键')
    sandbox_name: Mapped[str] = mapped_column(String(128), comment='同一服务器下唯一的沙箱名称')
    server_id: Mapped[int] = mapped_column(ForeignKey('t_env_server.id', name='fk_env_sandbox_server_id', ondelete='RESTRICT'), comment='服务器编号')
    compose_project_name: Mapped[str] = mapped_column(String(128), comment='独立的 Compose 项目标识')
    compose_path: Mapped[str] = mapped_column(String(512), comment='服务器配置文件路径')
    compose_content: Mapped[str] = mapped_column(Text, comment='脱敏的 Compose 配置快照')
    status: Mapped[str] = mapped_column(String(32), comment='saving 保存中、new 未启动、starting 启动中、running 运行中、stopping 停止中、stopped 已停止、error 异常')
    error_message: Mapped[str | None] = mapped_column(Text, comment='最近一次失败原因')
    last_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), comment='最近启动时间')
    last_stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), comment='最近停止时间')


class Service(Audit, Base):
    __tablename__ = 't_env_sandbox_service'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='pk_env_sandbox_service'),
        UniqueConstraint('sandbox_id', 'service_name', name='uk_env_sandbox_service_name'),
        Index('idx_env_sandbox_service_image_id', 'image_id'),
        CheckConstraint("service_type IN ('development','normal')", name='ck_env_sandbox_service_type'),
        {'comment': '沙箱内各 Compose 服务与镜像配置'},
    )
    id: Mapped[int] = mapped_column(BigInteger, comment='服务配置主键')
    sandbox_id: Mapped[int] = mapped_column(ForeignKey('t_env_sandbox.id', name='fk_env_sandbox_service_sandbox_id', ondelete='CASCADE'), comment='所属沙箱')
    service_name: Mapped[str] = mapped_column(String(63), comment='服务名称')
    service_type: Mapped[str] = mapped_column(String(16), comment='development 开发环境、normal 普通服务')
    image_id: Mapped[int | None] = mapped_column(ForeignKey('t_env_image.id', name='fk_env_sandbox_service_image_id', ondelete='SET NULL'), comment='本机镜像清单编号，清单移除后保留名称快照')
    image_name: Mapped[str] = mapped_column(String(641), comment='仓库与标签快照')
    working_dir: Mapped[str] = mapped_column(String(512), comment='容器工作目录，空值沿用镜像默认值')
    command: Mapped[str] = mapped_column(Text, comment='容器启动命令，空值沿用默认值')
    ports: Mapped[list] = mapped_column(JSONB, comment='宿主端口与容器端口映射')
    environment: Mapped[dict] = mapped_column(JSONB, comment='环境变量名与服务器文件中的引用，不保存明文值')
    volumes: Mapped[list] = mapped_column(JSONB, comment='项目内命名卷与容器挂载目录')
    sort_order: Mapped[int] = mapped_column(comment='服务展示顺序')
