"""模型调度日志只读接口，由统一鉴权校验 model_log.read。"""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.agent_engine.telemetry.entry import EntryType
from app.core.database import get_db
from app.core.response import ok
from . import query

router = APIRouter(prefix="/model-logs", tags=["模型调度日志"])


@router.get("")
def list_logs(response: Response, page: int = Query(1, ge=1, le=1000000),
              page_size: int = Query(20, ge=1, le=100),
              entry_type: EntryType | Literal[""] = "",
              call_stage: str = Query("", max_length=64), business_node: str = Query("", max_length=64),
              agent: str = Query("", max_length=128), model: str = Query("", max_length=128),
              status: Literal["running", "failed", "succeeded", "cancelled", ""] = "",
              request_id: str = Query("", max_length=36),
              start: AwareDatetime | None = None, end: AwareDatetime | None = None,
              db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    if start and end and start >= end:
        raise HTTPException(422, "结束时间须晚于开始时间")
    return ok(query.search(db, page, page_size, agent, model, status, request_id, start, end, entry_type,
                           call_stage, business_node))


@router.get("/{request_id}")
def get_log(request_id: UUID, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    record = query.detail(db, request_id)
    if record is None:
        raise HTTPException(404, "模型调用不存在")
    return ok(record)
