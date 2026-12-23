from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AuthUser(Base):
    __tablename__ = 't_sys_user'
    __table_args__ = (
        CheckConstraint("role IN ('admin','user')", name='ck_auth_role'),
        CheckConstraint("status IN ('pending','active','disabled')", name='ck_auth_status'),
        CheckConstraint('failed_attempts >= 0', name='ck_auth_failed_attempts'),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(20), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), default='user')
    status: Mapped[str] = mapped_column(String(16), default='pending')
    failed_attempts: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AuthSession(Base):
    __tablename__ = 't_sys_user_session'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('t_sys_user.id', ondelete='CASCADE'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class Role(Base):
    __tablename__ = 't_sys_role'
    __table_args__ = {'comment': '系统授权角色'}
    code: Mapped[str] = mapped_column(String(48), primary_key=True, comment='角色代码')
    name: Mapped[str] = mapped_column(String(64), unique=True, comment='角色名称')


class Permission(Base):
    __tablename__ = 't_sys_permission'
    __table_args__ = {'comment': '菜单和接口使用的操作权限'}
    code: Mapped[str] = mapped_column(String(80), primary_key=True, comment='资源与动作代码')


class RolePermission(Base):
    __tablename__ = 't_sys_role_permission'
    __table_args__ = {'comment': '角色授予的权限'}
    role_code: Mapped[str] = mapped_column(ForeignKey('t_sys_role.code'), primary_key=True, comment='角色代码')
    permission: Mapped[str] = mapped_column(ForeignKey('t_sys_permission.code'), primary_key=True, comment='权限代码')


class UserRole(Base):
    __tablename__ = 't_sys_user_role'
    __table_args__ = {'comment': '用户附加角色'}
    user_id: Mapped[int] = mapped_column(ForeignKey('t_sys_user.id', ondelete='CASCADE'), primary_key=True, comment='用户编号')
    role_code: Mapped[str] = mapped_column(ForeignKey('t_sys_role.code'), primary_key=True, comment='角色代码')
