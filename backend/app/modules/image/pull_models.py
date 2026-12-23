"""镜像拉取的持久化批次及执行队列。"""
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class PullTask(Base):
    __tablename__ = 't_env_image_pull_task'
    __table_args__ = (
        CheckConstraint("status IN ('queued','running','success','partial_failed','failed')", name='ck_pull_task_status'),
        Index('idx_pull_task_server', 'server_id', 'id'),
        Index('idx_pull_task_status', 'status', 'id'),
        {'comment': '镜像拉取批次，时间为 UTC'},
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    server_id: Mapped[int] = mapped_column(BigInteger, comment='提交时的服务器编号，删除服务器后仍保留历史')
    server_name: Mapped[str] = mapped_column(String(128))
    created_by: Mapped[int] = mapped_column(BigInteger, comment='提交用户编号')
    status: Mapped[str] = mapped_column(String(24), server_default='queued')
    created_at: Mapped[datetime]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    items: Mapped[list['PullItem']] = relationship(order_by='PullItem.id', cascade='all, delete-orphan')


class PullItem(Base):
    __tablename__ = 't_env_image_pull_item'
    __table_args__ = (
        UniqueConstraint('task_id', 'image_key', name='uk_pull_item_task_key'),
        UniqueConstraint('slot', name='uk_pull_item_slot'),
        CheckConstraint("status IN ('queued','running','success','failed')", name='ck_pull_item_status'),
        CheckConstraint(
            "(status = 'running' AND slot IS NOT NULL AND slot BETWEEN 1 AND 3 "
            "AND lease_token IS NOT NULL AND lease_until IS NOT NULL) OR "
            "(status <> 'running' AND slot IS NULL AND lease_token IS NULL AND lease_until IS NULL)",
            name='ck_pull_item_lease'),
        Index('idx_pull_item_queued', 'id', postgresql_where=text("status = 'queued'")),
        {'comment': '镜像拉取队列与逐项执行结果，时间为 UTC'},
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey('t_env_image_pull_task.id', ondelete='CASCADE'))
    image_key: Mapped[str] = mapped_column(String(32))
    image_name: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16), server_default='queued')
    message: Mapped[str] = mapped_column(String(500), server_default='')
    sync_warning: Mapped[str | None] = mapped_column(String(255))
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    slot: Mapped[int | None] = mapped_column(comment='全局执行位置 1 至 3，每个位置最多一个运行项')
    lease_token: Mapped[str | None] = mapped_column(String(32), comment='当前执行权标识，防止旧工作进程回写')
    lease_until: Mapped[datetime | None] = mapped_column(comment='执行权到期时间，UTC')
