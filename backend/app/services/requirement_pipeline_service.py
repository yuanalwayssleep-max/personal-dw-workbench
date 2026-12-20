"""创建时填写提示词或更新节点正文后，自动执行后续设计节点。"""
import asyncio
import logging
from datetime import datetime
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from app.models.requirement import RequirementEvent
from app.schemas.requirement import RequirementCreate, RequirementGenerate, RequirementUpdate
from app.services.requirement_generation_service import RequirementGenerationService
from app.services.requirement_service import RequirementService
from app.services.requirement_templates import PROPOSAL_CODE, TEMPLATE_MAP

logger = logging.getLogger(__name__)


class RequirementPipelineService:
    def create_with_prompt(self, db, payload: RequirementCreate):
        service = RequirementService()
        req, created = service.get_or_create(db, payload)
        if not created:
            return service.detail(db, req.id), None
        # 创建事件已占用客户端幂等键，首次更新独立记账，和创建一起提交。
        proposal = RequirementUpdate(expected_revision=req.revision, operator=req.owner,
            idempotency_key=uuid4().hex, sections={'prompt': payload.idea})
        return self.start(db, req.id, PROPOSAL_CODE, proposal)

    def start(self, db, requirement_id, code, payload):
        service = RequirementService()
        try:
            req = service.get(db, requirement_id, lock=True)
            body = payload.model_dump(mode='json')
            previous = db.scalar(select(RequirementEvent).where(
                RequirementEvent.requirement_id == req.id,
                RequirementEvent.idempotency_key == payload.idempotency_key))
            if previous:
                if previous.event_type != 'pipeline' or previous.node_code != code or previous.request_payload != body:
                    raise HTTPException(409, '同一更新标识的节点或内容不一致')
                return service.detail(db, req.id), None
            following = service.update_node(db, req, code, payload)
            event = RequirementEvent(requirement_id=req.id, node_code=code, event_type='pipeline',
                operator=payload.operator, idempotency_key=payload.idempotency_key, request_payload=body,
                details={'status': 'running' if following else 'succeeded',
                    'current_node': following[0].node_code if following else code,
                    'following': [n.node_code for n in following],
                    'message': '正在执行' + TEMPLATE_MAP[following[0].node_code]['name'] if following else '全部节点已完成'})
            db.add(event)
            db.commit()
            return service.detail(db, req.id), event.id if following else None
        except Exception:
            db.rollback()
            raise

    async def run(self, sessions, agent, requirement_id, event_id):
        service = RequirementService()
        generation = RequirementGenerationService()
        with sessions() as db:
            try:
                event = db.get(RequirementEvent, event_id)
                for code in event.details['following']:
                    service.get(db, requirement_id, lock=True)
                    latest = db.scalar(select(RequirementEvent).where(
                        RequirementEvent.requirement_id == requirement_id, RequirementEvent.event_type == 'pipeline')
                        .order_by(RequirementEvent.id.desc()).limit(1))
                    if latest.id != event_id or latest.details['status'] != 'running':
                        raise HTTPException(409, '自动任务已被替代')
                    event = latest
                    event.details = {**event.details, 'current_node': code,
                        'message': '正在执行' + TEMPLATE_MAP[code]['name']}
                    db.commit()
                    current = service.detail(db, requirement_id)
                    result = await generation.generate(db, agent, requirement_id, code, RequirementGenerate(
                        expected_revision=current['revision'], idempotency_key=uuid4().hex,
                        operator='系统自动执行', instruction='根据最新上游节点文本完成本节点设计。'), event_id)
                    if result['generation']['status'] != 'succeeded':
                        raise RuntimeError(result['generation'].get('message', '节点生成失败'))
                req = service.get(db, requirement_id, lock=True)
                latest = db.scalar(select(RequirementEvent).where(
                    RequirementEvent.requirement_id == requirement_id, RequirementEvent.event_type == 'pipeline')
                    .order_by(RequirementEvent.id.desc()).limit(1))
                if latest.id != event_id:
                    raise HTTPException(409, '自动任务已被替代')
                req.status = 'idle'
                req.revision += 1
                req.updated_at = datetime.utcnow()
                latest.details = {**latest.details, 'status': 'succeeded', 'message': '全部节点已完成'}
                db.commit()
            except (Exception, asyncio.CancelledError) as exc:
                db.rollback()
                req = service.get(db, requirement_id, lock=True, include_deleted=True)
                event = db.get(RequirementEvent, event_id, populate_existing=True)
                latest = db.scalar(select(RequirementEvent).where(
                    RequirementEvent.requirement_id == requirement_id, RequirementEvent.event_type == 'pipeline')
                    .order_by(RequirementEvent.id.desc()).limit(1))
                message = str(exc.detail) if isinstance(exc, HTTPException) else str(exc) or '自动执行已中断'
                event.details = {**event.details, 'status': 'failed', 'message': message}
                if latest.id == event_id and not req.deleted_at:
                    req.status = 'failed'
                    for node in service.nodes(db, req.id):
                        if node.node_code == event.details['current_node'] and node.status != 'completed':
                            node.status = 'failed'
                        elif node.status == 'queued':
                            node.status = 'idle'
                db.commit()
                logger.warning('需求自动执行停止 requirement=%s error=%s', requirement_id, type(exc).__name__)
                if isinstance(exc, asyncio.CancelledError):
                    raise
