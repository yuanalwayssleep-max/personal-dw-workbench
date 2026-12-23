"""个人 AI 交互概览只返回汇总值，不暴露会话内容、任务编号或模型请求原文。"""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

Period = Literal["today", "yesterday", "7d", "30d"]


class Usage(BaseModel):
    model_calls: int
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    missing_usage: int


class Summary(Usage):
    active_sessions: int
    turns: int
    active_agents: int
    avg_reply_seconds: float | None


class DailyTrend(Usage):
    date: date
    active_sessions: int
    turns: int


class AgentRanking(Usage):
    agent_code: str
    agent_name: str
    participating_turns: int
    run_count: int
    failed_model_calls: int


class Metadata(BaseModel):
    period: Period
    start_date: date
    end_date: date
    updated_at: datetime
    timezone: str
    collection_started_at: datetime
    partial_history: bool


class AiOverview(BaseModel):
    summary: Summary
    daily_trend: list[DailyTrend]
    agent_ranking: list[AgentRanking]
    metadata: Metadata


class OverviewResponse(BaseModel):
    code: Literal[0]
    message: str
    data: AiOverview
