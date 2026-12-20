"""部署时显式初始化管理员；重复运行不会覆盖密码。"""
import os
from getpass import getpass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.core.passwords import hash_password
from app.models.auth import AuthUser
from app.schemas.auth import ResetPasswordRequest


def bootstrap(db, password):
    existing = db.scalar(select(AuthUser).where(AuthUser.username == 'admin'))
    if existing:
        if existing.role != 'admin':
            raise RuntimeError('admin 用户名已被非管理员占用，请先人工核查')
        return False
    payload = ResetPasswordRequest(new_password=password)
    db.add(AuthUser(username='admin', password_hash=hash_password(payload.new_password), role='admin', status='active'))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(AuthUser).where(AuthUser.username == 'admin'))
        if not existing or existing.role != 'admin':
            raise
        return False
    return True


if __name__ == '__main__':
    secret = os.environ.get('BOOTSTRAP_ADMIN_PASSWORD') or getpass('初始管理员密码（8-20位，含字母和数字）：')
    with SessionLocal() as db:
        created = bootstrap(db, secret)
    print('管理员已创建' if created else '管理员已存在，未修改密码或状态')
