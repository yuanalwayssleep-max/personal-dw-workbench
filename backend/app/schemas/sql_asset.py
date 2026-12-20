from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORMModel


class SqlAssetFields(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    sql_type: str = Field(min_length=1, max_length=32)
    content: str
    dialect: str = Field(min_length=1, max_length=32)
    summary: Optional[str] = None
    tags: Optional[dict] = None

    @field_validator("title", "sql_type", "dialect", mode="before")
    @classmethod
    def strip_label(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("SQL 正文不能为空")
        return value


class SqlAssetCreate(SqlAssetFields):
    environment_id: int = Field(gt=0)


class SqlAssetUpdate(SqlAssetFields):
    is_favorite: bool = False
    status: str = Field(default="draft", min_length=1, max_length=32)
    expected_updated_at: Optional[datetime] = None


class SqlAssetRead(ORMModel):
    id: int
    environment_id: int
    title: str
    sql_type: str
    content: str
    dialect: str
    summary: Optional[str] = None
    tags: Optional[dict] = None
    is_favorite: bool
    status: str
    source_type: str
    created_at: datetime
    updated_at: datetime


class SqlSnapshotCreate(BaseModel):
    change_note: Optional[str] = None


class SqlSnapshotRead(ORMModel):
    id: int
    sql_asset_id: int
    version_no: int
    content: str
    change_note: Optional[str] = None
    created_at: datetime


class QueryRunCreate(BaseModel):
    environment_id: int
    sql_asset_id: Optional[int] = None
    run_mode: str
    run_status: str
    result_type: Optional[str] = None
    result_ref: Optional[str] = None
    result_summary: Optional[str] = None
    row_count: Optional[int] = None
    error_message: Optional[str] = None


class QueryRunRead(ORMModel):
    id: int
    environment_id: int
    sql_asset_id: Optional[int] = None
    run_mode: str
    run_status: str
    result_type: Optional[str] = None
    result_ref: Optional[str] = None
    result_summary: Optional[str] = None
    row_count: Optional[int] = None
    error_message: Optional[str] = None
    executed_at: datetime


class FavoriteUpdate(BaseModel):
    is_favorite: bool


class CreateIncidentFromSql(BaseModel):
    title: str
    incident_type: str
    severity: str = "medium"
    symptom_desc: Optional[str] = None
    result_summary: Optional[str] = None
