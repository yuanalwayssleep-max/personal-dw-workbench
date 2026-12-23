from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


@event.listens_for(SessionLocal, "after_begin")
def set_actor_on_begin(session, transaction, connection):
    if actor := session.info.get("actor_id"):
        connection.execute(text("SELECT set_config('app.actor_id', :actor, true)"), {"actor": actor})


def bind_actor(db: Session, user_id: str):
    # 身份验证本身已打开事务。后续 commit 后新事务由 after_begin 重新设置。
    db.info["actor_id"] = user_id
    db.execute(text("SELECT set_config('app.actor_id', :actor, true)"), {"actor": user_id})


@contextmanager
def commit_on_success(db: Session) -> Generator[None, None, None]:
    """只用于服务最外层写操作，可接续鉴权已开启的事务。"""
    try:
        yield
        db.commit()
    except Exception:
        db.rollback()
        raise


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
