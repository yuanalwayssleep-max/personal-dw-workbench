from __future__ import annotations

from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.sql_workspace.asset_models import QueryRunRecord, SqlAsset, SqlSnapshot


class SqlAssetRepository:
    def list(self, db: Session) -> list[SqlAsset]:
        stmt = select(SqlAsset).order_by(SqlAsset.updated_at.desc(), SqlAsset.id.desc())
        return list(db.scalars(stmt).all())

    def get(self, db: Session, sql_asset_id: int, *, lock: bool = False) -> Optional[SqlAsset]:
        stmt = select(SqlAsset).where(SqlAsset.id == sql_asset_id)
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return db.scalar(stmt)

    def exists(self, db: Session, sql_asset_id: int) -> bool:
        return db.scalar(select(SqlAsset.id).where(SqlAsset.id == sql_asset_id)) is not None

    def next_snapshot_version(self, db: Session, sql_asset_id: int) -> int:
        # 调用方已锁定资产并读取同一版本的正文。
        stmt = select(func.max(SqlSnapshot.version_no)).where(SqlSnapshot.sql_asset_id == sql_asset_id)
        current = db.scalar(stmt)
        return 1 if current is None else current + 1

    def list_snapshots(self, db: Session, sql_asset_id: int) -> list[SqlSnapshot]:
        stmt = (
            select(SqlSnapshot)
            .where(SqlSnapshot.sql_asset_id == sql_asset_id)
            .order_by(SqlSnapshot.version_no.desc())
        )
        return list(db.scalars(stmt).all())

    def list_runs(self, db: Session, sql_asset_id: int) -> list[QueryRunRecord]:
        stmt = (
            select(QueryRunRecord)
            .where(QueryRunRecord.sql_asset_id == sql_asset_id)
            .order_by(QueryRunRecord.executed_at.desc())
        )
        return list(db.scalars(stmt).all())
