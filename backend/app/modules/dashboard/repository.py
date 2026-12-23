"""单条查询使用同一快照。按消息、执行、请求各自的发生时间分组，避免一对多连接放大计数。"""
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.schema import AGENT_USAGE_VERSION


_OVERVIEW = text("""
WITH questions AS (
    SELECT m.id, m.conversation_id, m.created_at, (m.created_at AT TIME ZONE 'Asia/Shanghai')::date AS day
    FROM t_qa_conversation c JOIN t_qa_message m ON m.conversation_id = c.id
    WHERE c.user_id = :owner AND m.role = 'user' AND m.status = 'completed'
      AND m.created_at >= :start AND m.created_at < :stop
), question_counts AS (
    SELECT day, count(DISTINCT conversation_id) AS active_sessions, count(*) AS turns
    FROM questions GROUP BY GROUPING SETS ((day), ())
), reply_times AS (
    -- 每个问题只有一条回复，按提问日归属。直接计算区间均值，避免按天或参与 Agent 重复加权。
    SELECT round(avg(extract(epoch FROM (a.updated_at - q.created_at))), 2) AS avg_reply_seconds
    FROM questions q JOIN t_qa_message a ON a.reply_to_id = q.id AND a.conversation_id = q.conversation_id
    WHERE a.role = 'assistant' AND a.status = 'completed' AND a.updated_at >= q.created_at
), owned_runs AS NOT MATERIALIZED (
    SELECT run_id, turn_id, agent_code, started_at FROM t_agent_run
    WHERE user_id = :owner AND source_type IN ('data_qa', 'requirement', 'agent_task', 'workbench', 'workbench_design')
), runs AS (
    SELECT agent_code, count(*) AS run_count FROM owned_runs
    WHERE started_at >= :start AND started_at < :stop GROUP BY agent_code
), participation AS (
    SELECT r.agent_code, count(DISTINCT q.id) AS participating_turns
    FROM owned_runs r JOIN questions q ON q.id = r.turn_id GROUP BY r.agent_code
), usage AS (
    SELECT r.agent_code, (m.started_at AT TIME ZONE 'Asia/Shanghai')::date AS day,
           count(*) AS model_calls,
           count(*) FILTER (WHERE m.status = 'failed') AS failed_model_calls,
           count(*) FILTER (WHERE input_tokens IS NULL OR output_tokens IS NULL) AS missing_usage,
           sum(input_tokens) FILTER (WHERE output_tokens IS NOT NULL) AS input_tokens,
           sum(output_tokens) FILTER (WHERE input_tokens IS NOT NULL) AS output_tokens
    FROM owned_runs r JOIN t_agent_model_call m ON m.run_id = r.run_id
    WHERE m.started_at >= :start AND m.started_at < :stop
    GROUP BY GROUPING SETS ((r.agent_code), (day), ())
), ranking AS (
    SELECT agent_code, coalesce(run_count, 0) AS run_count,
           coalesce(participating_turns, 0) AS participating_turns,
           model_calls, failed_model_calls, missing_usage, input_tokens, output_tokens
    FROM runs FULL JOIN participation USING (agent_code)
    FULL JOIN (SELECT * FROM usage WHERE agent_code IS NOT NULL) by_agent USING (agent_code)
)
SELECT (SELECT created_at FROM t_sys_schema_migration WHERE version = :version) AS collection_start,
       (SELECT avg_reply_seconds FROM reply_times) AS avg_reply_seconds,
       (SELECT count(*) FROM runs) AS active_agents,
       (SELECT jsonb_agg(q) FROM question_counts q) AS questions,
       (SELECT jsonb_agg(u) FROM usage u WHERE agent_code IS NULL) AS calls,
       (SELECT jsonb_agg(a ORDER BY participating_turns DESC, run_count DESC, agent_code) FROM ranking a) AS agents
""")


def aggregate(db: Session, owner: str, start: datetime, stop: datetime) -> dict:
    return dict(db.execute(_OVERVIEW, {
        "owner": owner, "start": start, "stop": stop, "version": AGENT_USAGE_VERSION,
    }).mappings().one())
