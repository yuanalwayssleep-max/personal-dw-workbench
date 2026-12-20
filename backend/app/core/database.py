from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def initialize_schema() -> None:
    import app.models  # 在调用 create_all 前注册全部模型

    with engine.begin() as connection:
        inspector = inspect(connection)
        if inspector.has_table("workspace_environment"):
            columns = {c["name"] for c in inspector.get_columns("workspace_environment")}
            if "company_id" not in columns:
                raise RuntimeError("旧版数据库请先执行 sql/postgresql/migrate_24_to_20.sql")
        Base.metadata.create_all(bind=connection)
        migration = Path(__file__).resolve().parents[3] / 'sql/postgresql/add_requirement_proposal.sql'
        connection.exec_driver_sql(migration.with_name('migrate_requirement_automatic_execution.sql').read_text(encoding='utf-8'))
        connection.exec_driver_sql(migration.read_text(encoding='utf-8'))
        list_migration = migration.with_name('add_requirement_list_management.sql')
        connection.exec_driver_sql(list_migration.read_text(encoding='utf-8'))
        connection.exec_driver_sql(migration.with_name('migrate_requirement_archive_completion.sql').read_text(encoding='utf-8'))
