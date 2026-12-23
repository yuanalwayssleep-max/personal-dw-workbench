from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.response import ok
from app.modules.knowledge.schemas import KnowledgeNoteRead
from app.modules.sql_workspace.asset_schemas import SqlAssetRead
from app.modules.search.service import SearchService

router = APIRouter(tags=["search"])
service = SearchService()


@router.get("/search")
def global_search(keyword: Optional[str] = Query(default=None), db: Session = Depends(get_db)):
    result = service.global_search(db, keyword)
    return ok(
        {
            "sql_assets": [SqlAssetRead.model_validate(item).model_dump() for item in result["sql_assets"]],
            "incidents": [],  # 过渡期保留旧客户端依赖的键，不再查询问题表。
            "knowledge_notes": [KnowledgeNoteRead.model_validate(item).model_dump() for item in result["knowledge_notes"]],
        }
    )
