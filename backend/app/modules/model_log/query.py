"""列表只查元数据，单条详情与运维脚本共享解码逻辑。"""
from sqlalchemy import case, func, select

from app.agent_engine.telemetry.entry import DESIGN_SOURCES, ENTRY_NAMES, EntryType
from app.agent_engine.telemetry.stage import NODES, STAGES
from .models import ModelLog as Log

from app.modules.dashboard.models import AgentModelCall as Call, AgentRun as Run
from app.modules.dashboard.service import AGENTS
from .codec import unpack


# 旧工作台共用一个来源，仅通过实际设计子执行识别历史主执行。
_legacy_parents = select(Run.parent_run_id).where(
    Run.source_type == "workbench", Run.agent_code == "requirement_analysis_agent",
    Run.parent_run_id.is_not(None)).correlate(None)
_entry = case(
    ((Run.source_type == "data_qa") | Run.conversation_id.is_not(None), EntryType.QA.value),
    (Run.source_type.in_(DESIGN_SOURCES), EntryType.DESIGN.value),
    ((Run.source_type == "workbench") & ((Run.agent_code == "requirement_analysis_agent") |
                                        Run.run_id.in_(_legacy_parents)), EntryType.DESIGN.value),
    else_=EntryType.OTHER.value,
).label("entry_type")


def _describe(row):
    return dict(row, agent_name=AGENTS.get(row["agent_code"], row["agent_code"]),
                entry_name=ENTRY_NAMES[row["entry_type"]],
                call_stage_name=STAGES.get(row["call_stage"], row["call_stage"] or "未记录"),
                business_node_name=NODES.get(row["business_node"], row["business_node"] or
                                             ("—" if row["call_stage"] else "未记录")))


def search(db, page, size, agent, model, status, request_id, start, end, entry_type="", call_stage="", business_node=""):
    stmt = (select(Call.request_id, Call.model_name, Call.started_at, Call.duration_ms, Call.status,
                   Call.input_tokens, Call.output_tokens, Run.agent_code, _entry, Call.call_stage, Call.business_node)
            .join(Run, Run.run_id == Call.run_id))
    if entry_type:
        stmt = stmt.where(_entry == entry_type)
    if call_stage:
        stmt = stmt.where(Call.call_stage == call_stage)
    if business_node:
        stmt = stmt.where(Call.business_node == business_node)
    if agent:
        stmt = stmt.where(Run.agent_code == agent)
    if model:
        stmt = stmt.where(Call.model_name.icontains(model.strip(), autoescape=True))
    if status:
        stmt = stmt.where(Call.status == status)
    if request_id:
        stmt = stmt.where(Call.request_id == request_id.strip())
    if start:
        stmt = stmt.where(Call.started_at >= start)
    if end:
        stmt = stmt.where(Call.started_at < end)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(Call.started_at.desc(), Call.id.desc())
                      .offset((page - 1) * size).limit(size)).mappings()
    return dict(items=[_describe(r) for r in rows],
                total=total, entries=ENTRY_NAMES, agents=AGENTS, stages=STAGES, nodes=NODES,
                page=page, page_size=size)


def detail(conn, request_id):
    stmt = (select(Run.agent_code, Run.parent_run_id, _entry, Call.call_stage, Call.business_node, Call.run_id, Call.request_id,
                   Call.model_name, Call.status, Call.started_at, Call.duration_ms, Call.input_tokens,
                   Call.output_tokens, Log.provider_request_id, Log.http_status, Log.is_stream,
                   Log.compression, Log.format_version, Log.input_size, Log.output_size,
                   Log.compressed_size, Log.input_truncated, Log.output_truncated,
                   Log.error_message, Log.input_content, Log.output_content)
            .select_from(Call).join(Run, Run.run_id == Call.run_id)
            .outerjoin(Log, Log.request_id == Call.request_id).where(Call.request_id == str(request_id)))
    row = conn.execute(stmt).mappings().one_or_none()
    if not row:
        return None
    result = _describe(row)
    if row["format_version"] is not None:
        for field in ("input_content", "output_content"):
            result[field] = unpack(row[field], row["compression"], row["format_version"])
    return result
