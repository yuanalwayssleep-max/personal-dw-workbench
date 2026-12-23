"""按北京时间统计自然日。没有模型请求记零，有请求但用量全部缺失时保留空值。"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from .repository import aggregate
from .schemas import AgentRanking, AiOverview, DailyTrend, Metadata, Period, Summary

BEIJING = ZoneInfo("Asia/Shanghai")
AGENTS = {
    "orchestrator_agent": "主 Agent",
    "chat_agent": "对话agent",
    "requirement_analysis_agent": "需求分析agent",
    "code_development_agent": "代码开发agent",
    "release_agent": "回归与发布 Agent",
}


def _usage(row: dict) -> dict:
    calls = row.get("model_calls") or 0
    inputs = row["input_tokens"] if calls else 0
    outputs = row["output_tokens"] if calls else 0
    return {
        "model_calls": calls, "missing_usage": row.get("missing_usage") or 0,
        "input_tokens": inputs, "output_tokens": outputs,
        "total_tokens": None if inputs is None or outputs is None else inputs + outputs,
    }


def overview(db: Session, owner: str, period: Period, *, now: datetime | None = None) -> AiOverview:
    stamp = (now or datetime.now(BEIJING)).astimezone(BEIJING)
    end = stamp.date() - timedelta(days=1 if period == "yesterday" else 0)
    days = {"today": 1, "yesterday": 1, "7d": 7, "30d": 30}[period]
    start = datetime.combine(end - timedelta(days=days - 1), time.min, BEIJING)
    rows = aggregate(db, owner, start, start + timedelta(days=days))
    # GROUPING SETS 返回的空日期代表整个区间，不能累加每日去重数。
    questions = {item["day"]: item for item in rows["questions"]}
    calls = {item["day"]: item for item in rows["calls"]}

    def activity(day: str | None) -> dict:
        item = questions.get(day, {})
        return {"active_sessions": item.get("active_sessions", 0), "turns": item.get("turns", 0),
                **_usage(calls.get(day, {}))}

    trend = []
    for offset in range(days):
        day = start.date() + timedelta(days=offset)
        trend.append(DailyTrend(date=day, **activity(day.isoformat())))
    ranking = [
        AgentRanking(
            agent_code=row["agent_code"], agent_name=AGENTS.get(row["agent_code"], row["agent_code"]),
            participating_turns=row["participating_turns"], run_count=row["run_count"],
            failed_model_calls=row["failed_model_calls"] or 0, **_usage(row),
        )
        for row in rows["agents"] or []
    ]
    collected = rows["collection_start"].astimezone(BEIJING)
    return AiOverview(
        summary=Summary(active_agents=rows["active_agents"], avg_reply_seconds=rows["avg_reply_seconds"],
                        **activity(None)),
        daily_trend=trend,
        agent_ranking=ranking,
        metadata=Metadata(period=period, start_date=start.date(), end_date=end, updated_at=stamp,
                          timezone=BEIJING.key, collection_started_at=collected, partial_history=start < collected),
    )
