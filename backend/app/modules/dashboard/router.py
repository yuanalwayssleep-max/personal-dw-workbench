"""首页个人概览，账号只从认证上下文取得。"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user_id
from app.core.response import ok
from .schemas import OverviewResponse, Period
from .service import overview

router = APIRouter(prefix="/dashboard", tags=["首页"])


@router.get("/ai-overview", response_model=OverviewResponse, summary="当前用户的 AI 交互概览")
def ai_overview(period: Period = "7d", user_id: str = Depends(get_current_user_id),
                db: Session = Depends(get_db)) -> dict:
    return ok(overview(db, user_id, period))
