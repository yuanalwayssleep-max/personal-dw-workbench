"""工作环境下的数据库连接配置。"""
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class EnvDbConnection(Base):
    __tablename__ = 't_env_db_connection'
    __table_args__ = (
        UniqueConstraint('env_id', 'conn_name', name='uk_env_conn_name'),
        CheckConstraint("db_type IN ('hive', 'spark', 'mysql', 'postgre')", name='ck_env_db_type'),
        CheckConstraint('port BETWEEN 1 AND 65535', name='ck_env_db_port'),
        {'comment': '环境数据库连接配置'},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment='连接编号')
    env_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('t_env_workspace.id', ondelete='RESTRICT'),
                                        comment='所属工作环境编号')
    conn_name: Mapped[str] = mapped_column(String(128), comment='连接名称，同一环境内唯一')
    db_type: Mapped[str] = mapped_column(String(16), comment='数据库类型，hive、spark、mysql 或 postgre')
    host: Mapped[str] = mapped_column(String(255), comment='主机地址')
    port: Mapped[int] = mapped_column(comment='端口')
    database_name: Mapped[str | None] = mapped_column(String(128), comment='数据库名')
    username: Mapped[str | None] = mapped_column(String(128), comment='登录用户名')
    password: Mapped[str | None] = mapped_column(String(255), deferred=True, comment='历史连接密码，迁移后置空')
    password_ciphertext: Mapped[str | None] = mapped_column(Text, deferred=True, comment='数据库连接密码密文，含版本，禁止回显')
    extra_params: Mapped[str | None] = mapped_column(Text, comment='附加参数原文')
    created_by: Mapped[str] = mapped_column(String(64), comment='创建用户 ID')
    updated_by: Mapped[str] = mapped_column(String(64), comment='最后修改用户 ID')
    created_at: Mapped[datetime] = mapped_column(comment='创建时间，UTC')
    updated_at: Mapped[datetime] = mapped_column(comment='最后修改时间，UTC')
