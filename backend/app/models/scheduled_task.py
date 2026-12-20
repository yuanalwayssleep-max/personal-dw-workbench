"""任务配置与定时策略，仅保留各策略最近一次触发结果。"""
from datetime import datetime
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, SmallInteger, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class TaskConfig(Base):
    __tablename__ = 'task_config'
    __table_args__ = (
        UniqueConstraint('task_name', name='uk_task_name'),
        CheckConstraint("task_type IN ('SQL','FETCH')", name='ck_task_config_type'),
        CheckConstraint('status IN (0,1)', name='ck_task_config_status'),
        {'comment': 'SQL执行与HTTP数据抓取任务配置'},
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment='任务主键')
    task_name: Mapped[str] = mapped_column(String(64), nullable=False, comment='任务名称，全局唯一')
    task_type: Mapped[str] = mapped_column(String(16), nullable=False, comment='任务类型：SQL或FETCH')
    datasource_url: Mapped[str | None] = mapped_column(String(512), comment='PostgreSQL连接串，仅SQL任务使用，不记录到错误信息')
    sql_text: Mapped[str | None] = mapped_column(Text, comment='单条SELECT查询，仅SQL任务使用')
    fetch_url: Mapped[str | None] = mapped_column(String(512), comment='HTTP或HTTPS抓取地址，仅FETCH任务使用')
    http_method: Mapped[str] = mapped_column(String(8), default='GET', server_default='GET', nullable=False, comment='请求方式，当前只支持GET')
    description: Mapped[str | None] = mapped_column(String(512), comment='任务描述')
    status: Mapped[int] = mapped_column(SmallInteger, default=1, server_default='1', nullable=False, comment='任务开关：1启用、0停用')
    create_time: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, server_default=text("(now() AT TIME ZONE 'UTC')"), nullable=False, comment='创建时间，UTC')
    update_time: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, server_default=text("(now() AT TIME ZONE 'UTC')"), nullable=False, comment='修改时间，UTC')


class CronJob(Base):
    __tablename__ = 'cron_job'
    __table_args__ = (
        Index('idx_task_id', 'task_id'),
        CheckConstraint('status IN (0,1)', name='ck_cron_job_status'),
        CheckConstraint("last_exec_status IS NULL OR last_exec_status IN ('SUCCESS','FAIL','SKIP')", name='ck_cron_job_exec_status'),
        {'comment': '六段cron定时策略及最近一次触发结果'},
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment='定时策略主键')
    job_name: Mapped[str] = mapped_column(String(64), nullable=False, comment='定时策略名称')
    task_id: Mapped[int] = mapped_column(ForeignKey('task_config.id', ondelete='RESTRICT'), nullable=False, comment='关联任务主键，禁止删除被引用任务')
    cron_expr: Mapped[str] = mapped_column(String(64), nullable=False, comment='秒、分、时、日、月、周六段cron表达式')
    status: Mapped[int] = mapped_column(SmallInteger, default=0, server_default='0', nullable=False, comment='策略开关：1启用、0停用，默认停用')
    last_exec_time: Mapped[datetime | None] = mapped_column(DateTime, comment='最近触发时间，UTC')
    last_exec_status: Mapped[str | None] = mapped_column(String(16), comment='最近执行结果：SUCCESS成功、FAIL失败、SKIP重入跳过')
    last_error: Mapped[str | None] = mapped_column(String(1024), comment='最近错误或跳过原因，最多1000字符，不记录凭据')
    create_time: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, server_default=text("(now() AT TIME ZONE 'UTC')"), nullable=False, comment='创建时间，UTC')
    update_time: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, server_default=text("(now() AT TIME ZONE 'UTC')"), nullable=False, comment='修改时间，UTC')
