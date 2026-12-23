from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.database import commit_on_success
from app.modules.environment.models import WorkspaceEnvironment
from app.modules.sql_workspace.asset_models import QueryRunRecord, SqlAsset, SqlSnapshot
from app.modules.sql_workspace.asset_repository import SqlAssetRepository
from app.modules.sql_workspace.asset_schemas import QueryRunCreate, SqlAssetCreate, SqlAssetUpdate


class SqlWorkspaceService:
    def __init__(self) -> None:
        self.repo = SqlAssetRepository()

    def list_sql_assets(self, db: Session):
        return self.repo.list(db)

    def get_sql_asset(self, db: Session, sql_asset_id: int, *, lock: bool = False):
        sql_asset = self.repo.get(db, sql_asset_id, lock=lock)
        if sql_asset is None:
            raise HTTPException(status_code=404, detail="SQL asset not found")
        return sql_asset

    def create_sql_asset(self, db: Session, payload: SqlAssetCreate):
        with commit_on_success(db):
            if db.get(WorkspaceEnvironment, payload.environment_id) is None:
                raise HTTPException(status_code=404, detail="工作环境不存在，请重新选择")
            sql_asset = SqlAsset(**payload.model_dump())
            db.add(sql_asset)
            return sql_asset

    def update_sql_asset(self, db: Session, sql_asset_id: int, payload: SqlAssetUpdate):
        with commit_on_success(db):
            sql_asset = self.get_sql_asset(db, sql_asset_id, lock=True)
            if payload.expected_updated_at is not None and payload.expected_updated_at != sql_asset.updated_at:
                raise HTTPException(status_code=409, detail="该 SQL 已在其他页面更新，请另存为副本或重新加载")
            for key, value in payload.model_dump(exclude_unset=True, exclude={"expected_updated_at"}).items():
                setattr(sql_asset, key, value)
            sql_asset.updated_at = datetime.utcnow()
            return sql_asset

    def update_favorite(self, db: Session, sql_asset_id: int, is_favorite: bool):
        with commit_on_success(db):
            sql_asset = self.get_sql_asset(db, sql_asset_id, lock=True)
            sql_asset.is_favorite = is_favorite
            sql_asset.updated_at = datetime.utcnow()
            return sql_asset

    def create_snapshot(self, db: Session, sql_asset_id: int, change_note: Optional[str]):
        with commit_on_success(db):
            sql_asset = self.get_sql_asset(db, sql_asset_id, lock=True)
            version_no = self.repo.next_snapshot_version(db, sql_asset_id)
            snapshot = SqlSnapshot(
                sql_asset_id=sql_asset_id,
                version_no=version_no,
                content=sql_asset.content,
                change_note=change_note,
            )
            db.add(snapshot)
            return snapshot

    def list_snapshots(self, db: Session, sql_asset_id: int):
        if not self.repo.exists(db, sql_asset_id):
            raise HTTPException(status_code=404, detail="SQL asset not found")
        return self.repo.list_snapshots(db, sql_asset_id)

    def create_query_run(self, db: Session, payload: QueryRunCreate):
        with commit_on_success(db):
            run = QueryRunRecord(**payload.model_dump())
            db.add(run)
            return run

    def list_query_runs(self, db: Session, sql_asset_id: int):
        if not self.repo.exists(db, sql_asset_id):
            raise HTTPException(status_code=404, detail="SQL asset not found")
        return self.repo.list_runs(db, sql_asset_id)
